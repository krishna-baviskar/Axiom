"""Filename sanitization and storage path confinement utilities."""

from __future__ import annotations

import re
from pathlib import Path

from axiom.core.errors import StorageSecurityError

_SAFE_CHARS_RE = re.compile(r"[^A-Za-z0-9._-]+")
_WINDOWS_RESERVED = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def sanitize_filename(filename: str, max_length: int = 160) -> str:
    """Return a safe basename stripped of traversal sequences and unsafe characters."""
    raw = filename.replace("\x00", "").strip()
    basename = Path(raw.replace("\\", "/")).name
    if not basename or basename in {".", ".."}:
        return "unnamed_document"

    stem = Path(basename).stem
    suffix = Path(basename).suffix.lower()
    clean_stem = _SAFE_CHARS_RE.sub("_", stem).strip("._-") or "document"
    clean_suffix = _SAFE_CHARS_RE.sub("", suffix)[:16]

    if clean_stem.upper() in _WINDOWS_RESERVED:
        clean_stem = f"file_{clean_stem}"

    allowed_stem_len = max(1, max_length - len(clean_suffix))
    return f"{clean_stem[:allowed_stem_len]}{clean_suffix}"


def resolve_confined_path(root: Path, *relative_parts: str) -> Path:
    """Resolve a path strictly inside `root`, rejecting any traversal escape."""
    resolved_root = root.resolve()
    candidate = resolved_root.joinpath(*relative_parts).resolve()
    if candidate != resolved_root and not candidate.is_relative_to(resolved_root):
        raise StorageSecurityError(
            "Requested storage path escapes configured storage boundary.",
            details={"relative_parts": list(relative_parts)},
        )
    return candidate
