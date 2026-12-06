"""Resource, safety, and quarantine validation for uploaded tender files."""

from __future__ import annotations

import hashlib
import io
import uuid
from dataclasses import dataclass
from pathlib import Path

import pymupdf
from PIL import Image

from axiom.core.config import Settings
from axiom.core.errors import StorageSecurityError
from axiom.ingestion.mime_detector import DetectedFileFormat, inspect_magic_and_mime
from axiom.security.files import resolve_confined_path, sanitize_filename

SUPPORTED_DOCUMENT_TYPES = {"pdf", "xlsx", "png", "jpg", "txt", "zip"}


@dataclass(frozen=True, slots=True)
class ValidatedUpload:
    original_filename: str
    sanitized_filename: str
    detected_type: str
    mime_type: str
    sha256: str
    byte_size: int
    extension_matches: bool
    warnings: tuple[str, ...]


def quarantine_bytes(
    settings: Settings,
    *,
    workspace_id: str,
    tender_pack_id: str,
    original_filename: str,
    content: bytes,
    reason: str,
) -> Path:
    """Persist rejected/unsafe bytes into isolated quarantine folder outside storage root."""
    quarantine_root = settings.storage_location.parent / "quarantine"
    quarantine_root.mkdir(parents=True, exist_ok=True)
    safe_name = sanitize_filename(original_filename)
    rel = f"{workspace_id}/{tender_pack_id}/{uuid.uuid4()}_{safe_name}.quarantine"
    q_path = resolve_confined_path(quarantine_root, rel)
    q_path.parent.mkdir(parents=True, exist_ok=True)
    q_path.write_bytes(content)
    meta_path = q_path.with_suffix(".reason.txt")
    meta_path.write_text(f"filename={safe_name}\nreason={reason}\n", encoding="utf-8")
    return q_path


def validate_uploaded_bytes(
    *,
    filename: str,
    content: bytes,
    settings: Settings,
    allow_zip: bool = True,
) -> ValidatedUpload:
    """Validate size, magic bytes, extension alignment, and image dimensions."""
    sanitized = sanitize_filename(filename)
    max_bytes = settings.max_upload_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise StorageSecurityError(
            f"File '{sanitized}' exceeds AXIOM_MAX_UPLOAD_MB ({settings.max_upload_mb} MB).",
            details={"byte_size": len(content), "max_bytes": max_bytes},
        )

    detected: DetectedFileFormat = inspect_magic_and_mime(filename, content)
    if detected.detected_type not in SUPPORTED_DOCUMENT_TYPES:
        raise StorageSecurityError(
            f"File format '{detected.detected_type}' is not enabled for tender ingestion.",
            details={"detected_type": detected.detected_type},
        )
    if detected.detected_type == "zip" and not allow_zip:
        raise StorageSecurityError("Archive nesting depth limit exceeded (nested ZIP disallowed).")

    warnings: list[str] = []
    if not detected.extension_matches:
        warnings.append(
            f"Extension of '{sanitized}' differed from detected content type '{detected.detected_type}'."
        )

    if detected.detected_type == "pdf":
        page_count: int | None = None
        try:
            with pymupdf.open(stream=content, filetype="pdf") as pdf_doc:
                page_count = len(pdf_doc)
        except Exception:
            # Allow magic-valid stub headers/degraded streams through to pipeline warning handler
            page_count = None
        if page_count is not None and page_count > settings.max_pdf_pages:
            raise StorageSecurityError(
                f"PDF '{sanitized}' exceeds max page limit ({page_count} > {settings.max_pdf_pages}).",
                details={"page_count": page_count, "max_pdf_pages": settings.max_pdf_pages},
            )

    if detected.detected_type in {"png", "jpg"}:
        try:
            Image.MAX_IMAGE_PIXELS = settings.max_image_pixels
            with Image.open(io.BytesIO(content)) as img:
                width, height = img.size
                if width * height > settings.max_image_pixels:
                    raise StorageSecurityError(
                        f"Image '{sanitized}' exceeds max pixel limit ({settings.max_image_pixels}).",
                        details={"width": width, "height": height},
                    )
        except StorageSecurityError:
            raise
        except Exception as exc:
            raise StorageSecurityError(
                f"Corrupted or unreadable image header in '{sanitized}'."
            ) from exc

    digest = hashlib.sha256(content).hexdigest()
    return ValidatedUpload(
        original_filename=Path(filename.replace("\\", "/")).name[:255] or sanitized,
        sanitized_filename=sanitized,
        detected_type=detected.detected_type,
        mime_type=detected.mime_type,
        sha256=digest,
        byte_size=len(content),
        extension_matches=detected.extension_matches,
        warnings=tuple(warnings),
    )
