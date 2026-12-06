"""Universal multi-modal document ingestion engine."""

from axiom.ingestion.archive_handler import (
    ArchiveExtractionResult,
    ExtractedArchiveMember,
    extract_safe_tender_archive,
)
from axiom.ingestion.cache import IngestionCache
from axiom.ingestion.document_classifier import classify_document_role
from axiom.ingestion.file_validator import ValidatedUpload, quarantine_bytes, validate_uploaded_bytes
from axiom.ingestion.mime_detector import DetectedFileFormat, inspect_magic_and_mime
from axiom.ingestion.ocr_adapter import AdaptiveOcrRunner, OcrEngineProtocol, PaddleOcrEngine
from axiom.ingestion.pipeline import DocumentIngestionResult, IngestionPipeline, PackIngestionResult
from axiom.ingestion.upload_manager import UploadManager, UploadOutcome

__all__ = [
    "AdaptiveOcrRunner",
    "ArchiveExtractionResult",
    "DetectedFileFormat",
    "DocumentIngestionResult",
    "ExtractedArchiveMember",
    "IngestionCache",
    "IngestionPipeline",
    "OcrEngineProtocol",
    "PackIngestionResult",
    "PaddleOcrEngine",
    "UploadManager",
    "UploadOutcome",
    "ValidatedUpload",
    "classify_document_role",
    "extract_safe_tender_archive",
    "inspect_magic_and_mime",
    "quarantine_bytes",
    "validate_uploaded_bytes",
]
