"""Privacy deletion, retention enforcement, temp directory safety, and cache cleanup."""

from __future__ import annotations

import shutil
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from axiom.core.config import Settings
from axiom.hypercore import HyperCoreCacheStore
from axiom.persistence.models import (
    Document,
    ExportArtifact,
    ProcessingJob,
    TenderPack,
    UserSession,
)
from axiom.security.files import resolve_confined_path


def _tmp_root(settings: Settings) -> Path:
    root = settings.storage_location.parent / "_tmp"
    root.mkdir(parents=True, exist_ok=True)
    return root


@contextmanager
def managed_temp_dir(settings: Settings, prefix: str = "axiom_work_") -> Iterator[Path]:
    """Allocate a confined temporary directory under storage parent and wipe on exit."""
    root = _tmp_root(settings)
    sub = resolve_confined_path(root, f"{prefix}{uuid.uuid4().hex[:12]}")
    sub.mkdir(parents=True, exist_ok=True)
    try:
        yield sub
    finally:
        shutil.rmtree(sub, ignore_errors=True)


def delete_tender_pack_and_assets(
    db: Session,
    *,
    settings: Settings,
    pack: TenderPack,
) -> dict[str, int]:
    """Delete a tender pack alongside its storage binaries, export artifacts, and DB children."""
    tender_id = pack.id
    workspace_id = pack.workspace_id

    docs = list(db.scalars(select(Document).where(Document.tender_pack_id == tender_id)).all())
    doc_keys = [d.storage_key for d in docs]

    exports = list(
        db.scalars(select(ExportArtifact).where(ExportArtifact.tender_pack_id == tender_id)).all()
    )
    export_keys = [e.storage_key for e in exports]

    db.delete(pack)
    db.commit()

    removed_doc_blobs = 0
    for key in doc_keys:
        remaining = int(
            db.scalar(select(func.count()).select_from(Document).where(Document.storage_key == key))
            or 0
        )
        if remaining == 0:
            try:
                blob = resolve_confined_path(settings.storage_location, key)
                if blob.exists() and blob.is_file():
                    blob.unlink()
                    removed_doc_blobs += 1
            except Exception:
                pass

    removed_export_files = 0
    for ekey in export_keys:
        try:
            epath = resolve_confined_path(settings.export_location, ekey)
            if epath.exists() and epath.is_file():
                epath.unlink()
                removed_export_files += 1
        except Exception:
            pass

    # Clean empty pack directory under storage & exports
    for root in (settings.storage_location, settings.export_location):
        try:
            pack_dir = resolve_confined_path(root, f"{workspace_id}/{tender_id}")
            if pack_dir.exists() and pack_dir.is_dir():
                shutil.rmtree(pack_dir, ignore_errors=True)
        except Exception:
            pass

    return {
        "deleted_documents": len(doc_keys),
        "deleted_document_blobs": removed_doc_blobs,
        "deleted_export_files": removed_export_files,
    }


def run_privacy_cleanup(
    db: Session,
    *,
    settings: Settings,
    workspace_ids: list[str] | None,
    retention_days: int = 90,
    purge_caches: bool = True,
    purge_expired_sessions: bool = True,
    purge_abandoned_uploads: bool = True,
    enforce_retention: bool = False,
    purge_quarantine: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Clean expired sessions, stale tmp directories, abandoned drafts, caches, and retention-expired tenders."""
    now = datetime.now(timezone.utc)
    removed_sessions = 0
    removed_temp_dirs = 0
    removed_abandoned_tenders = 0
    removed_expired_tenders = 0
    removed_cache_entries = 0
    removed_quarantine_files = 0

    if purge_expired_sessions:
        expired_sessions = list(
            db.scalars(
                select(UserSession).where(
                    (UserSession.expires_at < now) | (UserSession.revoked_at.is_not(None))
                )
            ).all()
        )
        removed_sessions = len(expired_sessions)
        if not dry_run and expired_sessions:
            for s in expired_sessions:
                db.delete(s)
            db.commit()

    # Stale temp folders older than 1 hour
    tmp_root = _tmp_root(settings)
    cutoff_tmp = now.timestamp() - 3600
    for child in tmp_root.iterdir():
        try:
            if child.stat().st_mtime < cutoff_tmp:
                removed_temp_dirs += 1
                if not dry_run:
                    if child.is_dir():
                        shutil.rmtree(child, ignore_errors=True)
                    else:
                        child.unlink(missing_ok=True)
        except OSError:
            pass

    # Abandoned draft tenders with zero processing jobs older than TTL
    if purge_abandoned_uploads:
        abandoned_cutoff = now - timedelta(hours=settings.abandoned_upload_ttl_hours)
        draft_stmt = select(TenderPack).where(
            TenderPack.status == "draft",
            TenderPack.updated_at < abandoned_cutoff,
        )
        if workspace_ids is not None:
            draft_stmt = draft_stmt.where(TenderPack.workspace_id.in_(workspace_ids or ["__none__"]))
        for pack in list(db.scalars(draft_stmt).all()):
            job_cnt = int(
                db.scalar(
                    select(func.count())
                    .select_from(ProcessingJob)
                    .where(ProcessingJob.tender_pack_id == pack.id)
                )
                or 0
            )
            if job_cnt == 0:
                removed_abandoned_tenders += 1
                if not dry_run:
                    delete_tender_pack_and_assets(db, settings=settings, pack=pack)

    # Retention policy enforcement
    if enforce_retention:
        ret_cutoff = now - timedelta(days=max(1, retention_days))
        ret_stmt = select(TenderPack).where(TenderPack.updated_at < ret_cutoff)
        if workspace_ids is not None:
            ret_stmt = ret_stmt.where(TenderPack.workspace_id.in_(workspace_ids or ["__none__"]))
        for pack in list(db.scalars(ret_stmt).all()):
            removed_expired_tenders += 1
            if not dry_run:
                delete_tender_pack_and_assets(db, settings=settings, pack=pack)

    # HyperCore + ingestion caches
    if purge_caches:
        cstore = HyperCoreCacheStore(settings.cache_location)
        if workspace_ids is None:
            stats = cstore.stats()
            removed_cache_entries = int(stats.get("entry_count", 0))
            if not dry_run:
                removed_cache_entries = cstore.invalidate_namespace()
                ing_dir = settings.cache_location / "ingestion"
                if ing_dir.exists():
                    shutil.rmtree(ing_dir, ignore_errors=True)
        else:
            for ws_id in workspace_ids:
                stats = cstore.stats(workspace_id=ws_id)
                cnt = int(stats.get("entry_count", 0))
                if not dry_run:
                    cnt = cstore.invalidate_namespace(workspace_id=ws_id)
                removed_cache_entries += cnt

    if purge_quarantine:
        q_root = settings.storage_location.parent / "quarantine"
        if q_root.exists():
            targets = (
                [q_root / ws_id for ws_id in workspace_ids if (q_root / ws_id).exists()]
                if workspace_ids is not None
                else list(q_root.iterdir())
            )
            for item in targets:
                if item.is_dir():
                    removed_quarantine_files += sum(1 for f in item.rglob("*") if f.is_file())
                    if not dry_run:
                        shutil.rmtree(item, ignore_errors=True)
                elif item.is_file():
                    removed_quarantine_files += 1
                    if not dry_run:
                        item.unlink(missing_ok=True)

    return {
        "dry_run": dry_run,
        "retention_days": retention_days,
        "removed_sessions": removed_sessions,
        "removed_temp_dirs": removed_temp_dirs,
        "removed_abandoned_tenders": removed_abandoned_tenders,
        "removed_expired_tenders": removed_expired_tenders,
        "removed_cache_entries": removed_cache_entries,
        "removed_quarantine_files": removed_quarantine_files,
    }
