"""Content-addressed disk cache keyed by file SHA-256, parser version, and config."""

from __future__ import annotations

import hashlib
import json
import uuid
from pathlib import Path
from typing import Any

from axiom.documents.fragments import CanonicalFragment
from axiom.documents.models import IngestionWarning
from axiom.documents.table_models import CanonicalTable
from axiom.security.files import resolve_confined_path


class IngestionCache:
    """Persistent JSON artifact cache avoiding redundant parsing & OCR of unchanged files."""

    def __init__(self, cache_root: Path) -> None:
        self._root = cache_root / "ingestion"
        self._root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def compute_cache_key(
        *,
        file_sha256: str,
        parser_version: str,
        config_params: dict[str, Any],
        workspace_id: str | None = None,
    ) -> str:
        canonical_cfg = json.dumps(config_params, sort_keys=True, separators=(",", ":"))
        ws_prefix = f"{workspace_id}|" if workspace_id else ""
        payload = f"{ws_prefix}{file_sha256}|{parser_version}|{canonical_cfg}".encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def get(
        self,
        cache_key: str,
        *,
        target_document_id: str,
        target_tender_pack_id: str,
        target_workspace_id: str,
    ) -> dict[str, Any] | None:
        path = resolve_confined_path(self._root, f"{cache_key}.json")
        if not path.exists():
            return None
        raw = None
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
        if not isinstance(raw, dict) or raw.get("status") == "failed":
            return None
        if raw.get("workspace_id") and raw.get("workspace_id") != target_workspace_id:
            return None

        # Rebind cached immutable fragments/tables to the target document/pack/workspace IDs cleanly
        id_map: dict[str, str] = {}
        raw_frags = raw.get("fragments", [])
        for f in raw_frags:
            old_id = f["fragment_id"]
            id_map[old_id] = str(uuid.uuid4())

        rebound_frags: list[CanonicalFragment] = []
        for f in raw_frags:
            data = dict(f)
            data["fragment_id"] = id_map[data["fragment_id"]]
            data["document_id"] = target_document_id
            data["tender_pack_id"] = target_tender_pack_id
            data["workspace_id"] = target_workspace_id
            nrefs = dict(data.get("neighbor_refs") or {})
            if nrefs.get("prev_fragment_id") in id_map:
                nrefs["prev_fragment_id"] = id_map[nrefs["prev_fragment_id"]]
            if nrefs.get("next_fragment_id") in id_map:
                nrefs["next_fragment_id"] = id_map[nrefs["next_fragment_id"]]
            data["neighbor_refs"] = nrefs
            rebound_frags.append(CanonicalFragment.model_validate(data))

        rebound_tables: list[CanonicalTable] = []
        for t in raw.get("tables", []):
            tdata = dict(t)
            tdata["table_id"] = str(uuid.uuid4())
            tdata["document_id"] = target_document_id
            tdata["tender_pack_id"] = target_tender_pack_id
            rebound_tables.append(CanonicalTable.model_validate(tdata))

        warnings = [IngestionWarning.model_validate(w) for w in raw.get("warnings", [])]
        return {
            "page_or_sheet_count": int(raw.get("page_or_sheet_count", 0)),
            "sheet_names": list(raw.get("sheet_names", [])),
            "fragments": rebound_frags,
            "tables": rebound_tables,
            "coverage": list(raw.get("coverage", [])),
            "warnings": warnings,
            "sample_text": str(raw.get("sample_text", "")),
            "detected_role": str(raw.get("detected_role", "unknown")),
            "authority_rank": int(raw.get("authority_rank", 50)),
        }

    def put(
        self,
        cache_key: str,
        *,
        page_or_sheet_count: int,
        sheet_names: list[str],
        fragments: list[CanonicalFragment],
        tables: list[CanonicalTable],
        coverage: list[dict[str, Any]],
        warnings: list[IngestionWarning],
        sample_text: str,
        detected_role: str,
        authority_rank: int,
        workspace_id: str | None = None,
        status: str = "ok",
    ) -> None:
        if status != "ok":
            return
        path = resolve_confined_path(self._root, f"{cache_key}.json")
        payload = {
            "status": status,
            "workspace_id": workspace_id,
            "page_or_sheet_count": page_or_sheet_count,
            "sheet_names": sheet_names,
            "fragments": [f.model_dump(mode="json") for f in fragments],
            "tables": [t.model_dump(mode="json") for t in tables],
            "coverage": coverage,
            "warnings": [w.model_dump(mode="json") for w in warnings],
            "sample_text": sample_text,
            "detected_role": detected_role,
            "authority_rank": authority_rank,
        }
        tmp_path = path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(payload), encoding="utf-8")
        tmp_path.replace(path)
