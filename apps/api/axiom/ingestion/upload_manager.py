"""Controlled upload orchestration, deduplication, and quarantine handling."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from axiom.core.config import Settings
from axiom.core.errors import StorageSecurityError, ValidationError
from axiom.ingestion.archive_handler import extract_safe_tender_archive
from axiom.ingestion.file_validator import quarantine_bytes, validate_uploaded_bytes
from axiom.persistence.models import Document, TenderPack
from axiom.persistence.repositories import TenderDataRepository
from axiom.security.files import resolve_confined_path, sanitize_filename


@dataclass(frozen=True, slots=True)
class UploadOutcome:
    created_documents: list[Document]
    deduplicated_document_ids: list[str]
    skipped_entries: list[dict[str, str]]
    warnings: list[str]


class UploadManager:
    """Handles single, multi-file, and ZIP tender pack uploads within authorized workspace boundaries."""

    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._repo = TenderDataRepository(session)

    def _find_workspace_duplicate(self, workspace_id: str, tender_pack_id: str, sha256: str) -> Document | None:
        # Look up identical hash strictly within the same workspace & tender pack first
        stmt = select(Document).where(
            Document.workspace_id == workspace_id,
            Document.tender_pack_id == tender_pack_id,
            Document.sha256 == sha256,
        )
        return self._session.scalar(stmt)

    def _find_workspace_storage_key(self, workspace_id: str, sha256: str) -> str | None:
        stmt = select(Document.storage_key).where(
            Document.workspace_id == workspace_id,
            Document.sha256 == sha256,
        )
        return self._session.scalar(stmt)

    def _persist_single_member(
        self,
        pack: TenderPack,
        *,
        original_filename: str,
        content: bytes,
        detected_type: str,
        mime_type: str,
        sha256: str,
        document_role: str,
        version_label: str,
        warnings: tuple[str, ...],
        archive_member_path: str | None = None,
    ) -> tuple[Document, bool]:
        existing = self._find_workspace_duplicate(pack.workspace_id, pack.id, sha256)
        if existing is not None:
            return existing, True

        current_count = self._repo.count_pack_documents(pack.id)
        if current_count >= self._settings.max_files_per_pack:
            raise ValidationError(
                f"Tender pack reached max file limit ({self._settings.max_files_per_pack}).",
                details={"max_files_per_pack": self._settings.max_files_per_pack},
            )

        sanitized = sanitize_filename(original_filename)
        # Deduplicate physical blob within same workspace if already stored
        reused_key = self._find_workspace_storage_key(pack.workspace_id, sha256)
        if reused_key:
            reused_path = resolve_confined_path(self._settings.storage_location, reused_key)
            if reused_path.exists():
                storage_key = f"{pack.workspace_id}/{pack.id}/{uuid.uuid4()}_{sanitized}"
                target_path = resolve_confined_path(self._settings.storage_location, storage_key)
                target_path.parent.mkdir(parents=True, exist_ok=True)
                target_path.write_bytes(reused_path.read_bytes())
                dedup_note = {"deduplicated_from_workspace_blob": reused_key}
            else:
                storage_key = f"{pack.workspace_id}/{pack.id}/{uuid.uuid4()}_{sanitized}"
                target_path = resolve_confined_path(self._settings.storage_location, storage_key)
                target_path.parent.mkdir(parents=True, exist_ok=True)
                target_path.write_bytes(content)
                dedup_note = {}
        else:
            storage_key = f"{pack.workspace_id}/{pack.id}/{uuid.uuid4()}_{sanitized}"
            target_path = resolve_confined_path(self._settings.storage_location, storage_key)
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_bytes(content)
            dedup_note = {}

        metadata = {
            "ingestion_warnings": list(warnings),
            **({"archive_member_path": archive_member_path} if archive_member_path else {}),
            **dedup_note,
        }
        doc = self._repo.add_document(
            workspace_id=pack.workspace_id,
            tender_pack_id=pack.id,
            original_filename=original_filename[:255],
            sanitized_filename=sanitized,
            storage_key=storage_key,
            sha256=sha256,
            mime_type=mime_type,
            detected_type=detected_type,
            byte_size=len(content),
            document_role=document_role,
            version_label=version_label,
            metadata_json=metadata,
        )
        return doc, False

    def ingest_upload(
        self,
        pack: TenderPack,
        *,
        filename: str,
        content: bytes,
        document_role: str = "unknown",
        version_label: str = "base",
    ) -> UploadOutcome:
        """Validate, quarantine on threat, expand ZIP archives safely, and persist documents."""
        try:
            validated = validate_uploaded_bytes(
                filename=filename,
                content=content,
                settings=self._settings,
                allow_zip=True,
            )
        except StorageSecurityError as exc:
            quarantine_bytes(
                self._settings,
                workspace_id=pack.workspace_id,
                tender_pack_id=pack.id,
                original_filename=filename,
                content=content,
                reason=exc.message,
            )
            raise

        if validated.detected_type != "zip":
            doc, was_dup = self._persist_single_member(
                pack,
                original_filename=validated.original_filename,
                content=content,
                detected_type=validated.detected_type,
                mime_type=validated.mime_type,
                sha256=validated.sha256,
                document_role=document_role,
                version_label=version_label,
                warnings=validated.warnings,
            )
            warn_list = list(validated.warnings)
            if was_dup:
                warn_list.append(
                    f"Duplicate content skipped for '{validated.sanitized_filename}' (matched existing document {doc.id})."
                )
            return UploadOutcome(
                created_documents=[] if was_dup else [doc],
                deduplicated_document_ids=[doc.id] if was_dup else [],
                skipped_entries=[],
                warnings=warn_list,
            )

        try:
            archive_result = extract_safe_tender_archive(content, settings=self._settings)
        except StorageSecurityError as exc:
            quarantine_bytes(
                self._settings,
                workspace_id=pack.workspace_id,
                tender_pack_id=pack.id,
                original_filename=filename,
                content=content,
                reason=exc.message,
            )
            raise

        created: list[Document] = []
        deduped: list[str] = []
        warnings: list[str] = []

        for member in archive_result.members:
            doc, was_dup = self._persist_single_member(
                pack,
                original_filename=member.filename,
                content=member.content,
                detected_type=member.detected_type,
                mime_type=member.mime_type,
                sha256=member.sha256,
                document_role=document_role,
                version_label=version_label,
                warnings=member.warnings,
                archive_member_path=member.archive_member_path,
            )
            warnings.extend(member.warnings)
            if was_dup:
                deduped.append(doc.id)
                warnings.append(
                    f"Duplicate archive entry '{member.archive_member_path}' matched existing document {doc.id}."
                )
            else:
                created.append(doc)

        return UploadOutcome(
            created_documents=created,
            deduplicated_document_ids=deduped,
            skipped_entries=archive_result.skipped_entries,
            warnings=warnings,
        )
