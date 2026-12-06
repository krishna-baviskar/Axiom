"""Safe tender ZIP archive expansion guarding against traversal, symlinks, nesting, and ZIP bombs."""

from __future__ import annotations

import io
import stat
import zipfile
from dataclasses import dataclass
from pathlib import PurePosixPath

from axiom.core.config import Settings
from axiom.core.errors import StorageSecurityError
from axiom.ingestion.file_validator import validate_uploaded_bytes


@dataclass(frozen=True, slots=True)
class ExtractedArchiveMember:
    archive_member_path: str
    filename: str
    content: bytes
    detected_type: str
    mime_type: str
    sha256: str
    warnings: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ArchiveExtractionResult:
    members: list[ExtractedArchiveMember]
    skipped_entries: list[dict[str, str]]


def _is_unsafe_archive_path(member_name: str) -> str | None:
    if "\x00" in member_name:
        return "Null byte in archive member path"
    normalized = member_name.replace("\\", "/")
    if normalized.startswith("/") or (len(normalized) >= 2 and normalized[1] == ":"):
        return f"Absolute path disallowed in archive: {member_name}"
    parts = PurePosixPath(normalized).parts
    if any(part == ".." for part in parts):
        return f"Path traversal ('..') disallowed in archive: {member_name}"
    return None


def _is_symlink_info(info: zipfile.ZipInfo) -> bool:
    unix_mode = (info.external_attr >> 16) & 0xFFFF
    return stat.S_ISLNK(unix_mode)


def extract_safe_tender_archive(
    archive_bytes: bytes,
    *,
    settings: Settings,
    max_depth: int = 2,
    max_total_uncompressed_bytes: int | None = None,
    max_compression_ratio: float = 100.0,
) -> ArchiveExtractionResult:
    """Safely expand a tender ZIP archive into validated memory members."""
    uncompressed_cap = max_total_uncompressed_bytes or (settings.max_upload_mb * 1024 * 1024 * 2)
    collected: list[ExtractedArchiveMember] = []
    skipped: list[dict[str, str]] = []
    running_total_bytes = 0

    def _walk(raw_bytes: bytes, depth: int, prefix: str) -> None:
        nonlocal running_total_bytes
        if depth > max_depth:
            raise StorageSecurityError(
                f"Archive nesting depth {depth} exceeds limit ({max_depth})."
            )

        try:
            zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
        except zipfile.BadZipFile as exc:
            raise StorageSecurityError("Invalid or corrupted ZIP archive.") from exc

        with zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                if info.filename.startswith("__MACOSX/") or info.filename.endswith("/.DS_Store"):
                    continue

                unsafe_reason = _is_unsafe_archive_path(info.filename)
                if unsafe_reason:
                    raise StorageSecurityError(
                        unsafe_reason,
                        details={"member": info.filename},
                    )

                if _is_symlink_info(info):
                    raise StorageSecurityError(
                        f"Symbolic link disallowed inside tender archive: {info.filename}",
                        details={"member": info.filename},
                    )

                if info.file_size > settings.max_upload_mb * 1024 * 1024:
                    raise StorageSecurityError(
                        f"Archive member '{info.filename}' exceeds single-file size limit.",
                        details={"member": info.filename, "file_size": info.file_size},
                    )

                if info.compress_size > 0 and info.file_size > 1_048_576:
                    ratio = info.file_size / info.compress_size
                    if ratio > max_compression_ratio:
                        raise StorageSecurityError(
                            f"Suspected ZIP bomb in '{info.filename}' (ratio {ratio:.1f}x).",
                            details={"member": info.filename, "ratio": round(ratio, 1)},
                        )

                running_total_bytes += info.file_size
                if running_total_bytes > uncompressed_cap:
                    raise StorageSecurityError(
                        "Total uncompressed archive bytes exceed safety limit.",
                        details={"running_total_bytes": running_total_bytes, "limit": uncompressed_cap},
                    )

                if len(collected) >= settings.max_files_per_pack:
                    raise StorageSecurityError(
                        f"Archive exceeds maximum files per pack ({settings.max_files_per_pack})."
                    )

                member_bytes = zf.read(info)
                if len(member_bytes) != info.file_size and len(member_bytes) > settings.max_upload_mb * 1024 * 1024:
                    raise StorageSecurityError("Archive member size mismatch exceeded upload limit.")

                member_label = f"{prefix}{info.filename}"
                try:
                    validated = validate_uploaded_bytes(
                        filename=info.filename,
                        content=member_bytes,
                        settings=settings,
                        allow_zip=(depth < max_depth),
                    )
                except StorageSecurityError as exc:
                    lowered_msg = exc.message.lower()
                    if (
                        "nesting" in lowered_msg
                        or "nested" in lowered_msg
                        or "depth" in lowered_msg
                        or "executable" in lowered_msg
                    ):
                        raise
                    skipped.append({"member": member_label, "reason": exc.message})
                    continue

                if validated.detected_type == "zip":
                    _walk(member_bytes, depth + 1, f"{member_label}!/")
                else:
                    collected.append(
                        ExtractedArchiveMember(
                            archive_member_path=member_label,
                            filename=validated.original_filename,
                            content=member_bytes,
                            detected_type=validated.detected_type,
                            mime_type=validated.mime_type,
                            sha256=validated.sha256,
                            warnings=validated.warnings,
                        )
                    )

    _walk(archive_bytes, 0, "")
    return ArchiveExtractionResult(members=collected, skipped_entries=skipped)
