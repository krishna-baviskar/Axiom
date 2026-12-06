"""Content-based MIME and format sniffing (never trusts file extensions alone)."""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass
from pathlib import Path

from axiom.core.errors import StorageSecurityError

_EXECUTABLE_SIGNATURES: tuple[tuple[bytes, str], ...] = (
    (b"MZ", "Windows PE/MZ executable"),
    (b"\x7fELF", "ELF binary executable"),
    (b"\xfe\xed\xfa\xce", "Mach-O 32-bit binary"),
    (b"\xfe\xed\xfa\xcf", "Mach-O 64-bit binary"),
    (b"\xcf\xfa\xed\xfe", "Mach-O LE binary"),
    (b"\xca\xfe\xba\xbe", "Mach-O universal / Java class"),
    (b"#!", "Shebang script"),
)


@dataclass(frozen=True, slots=True)
class DetectedFileFormat:
    detected_type: str  # pdf | xlsx | png | jpg | zip | txt | docx
    mime_type: str
    extension_matches: bool


def inspect_magic_and_mime(filename: str, content: bytes) -> DetectedFileFormat:
    """Detect real file format from magic bytes and archive contents, rejecting executables."""
    if not content:
        raise StorageSecurityError("Uploaded file is empty.")

    head = content[:64]
    for sig, label in _EXECUTABLE_SIGNATURES:
        if head.startswith(sig):
            raise StorageSecurityError(
                f"Rejected unsafe executable payload ({label}).",
                details={"detected_signature": label},
            )

    suffix = Path(filename).suffix.lower()

    if content.lstrip()[:5].startswith(b"%PDF-"):
        return DetectedFileFormat(
            detected_type="pdf",
            mime_type="application/pdf",
            extension_matches=(suffix == ".pdf"),
        )

    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return DetectedFileFormat(
            detected_type="png",
            mime_type="image/png",
            extension_matches=(suffix == ".png"),
        )

    if content.startswith(b"\xff\xd8\xff"):
        return DetectedFileFormat(
            detected_type="jpg",
            mime_type="image/jpeg",
            extension_matches=(suffix in {".jpg", ".jpeg"}),
        )

    if content.startswith((b"PK\x03\x04", b"PK\x05\x06")):
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as zf:
                names = set(zf.namelist())
        except zipfile.BadZipFile as exc:
            raise StorageSecurityError("Corrupted ZIP/OOXML container.") from exc

        if any(name.startswith("xl/") for name in names) and "[Content_Types].xml" in names:
            lowered_names = [n.lower() for n in names]
            if any(
                "vbaproject.bin" in n
                or n.startswith("xl/activex/")
                or n.startswith("xl/macrosheets/")
                or n.endswith((".exe", ".dll", ".bat", ".cmd", ".ps1", ".vbs", ".js"))
                for n in lowered_names
            ):
                raise StorageSecurityError(
                    "Rejected workbook containing embedded macros, ActiveX controls, or executable scripts.",
                    details={"detected_type": "xlsm_or_macro_ooxml"},
                )
            return DetectedFileFormat(
                detected_type="xlsx",
                mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                extension_matches=(suffix == ".xlsx"),
            )
        if any(name.startswith("word/") for name in names) and "[Content_Types].xml" in names:
            return DetectedFileFormat(
                detected_type="docx",
                mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                extension_matches=(suffix == ".docx"),
            )
        return DetectedFileFormat(
            detected_type="zip",
            mime_type="application/zip",
            extension_matches=(suffix == ".zip"),
        )

    # Allow clean UTF-8 plain text only when explicitly .txt (avoid arbitrary HTML/JS/XML disguised)
    if suffix == ".txt":
        if b"\x00" in content[:4096]:
            raise StorageSecurityError("Binary null bytes detected inside .txt file.")
        try:
            content[:16384].decode("utf-8")
        except UnicodeDecodeError as exc:
            raise StorageSecurityError("Text document must be valid UTF-8.") from exc
        return DetectedFileFormat(
            detected_type="txt",
            mime_type="text/plain",
            extension_matches=True,
        )

    raise StorageSecurityError(
        f"Unsupported or unrecognized file content for '{Path(filename).name}'.",
        details={"extension": suffix or "(none)"},
    )
