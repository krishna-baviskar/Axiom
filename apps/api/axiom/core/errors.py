"""Typed domain and HTTP error hierarchy for AXIOM."""

from __future__ import annotations

from typing import Any


class AxiomError(Exception):
    """Base application exception yielding a structured, redacted API payload."""

    error_code: str = "axiom_error"
    status_code: int = 500

    def __init__(
        self,
        message: str,
        *,
        error_code: str | None = None,
        status_code: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        from axiom.security.redaction import redact_mapping, redact_sensitive_text

        safe_message = redact_sensitive_text(message)
        super().__init__(safe_message)
        self.message = safe_message
        if error_code is not None:
            self.error_code = error_code
        if status_code is not None:
            self.status_code = status_code
        self.details = redact_mapping(details) if details else {}


class ConfigurationError(AxiomError):
    error_code = "configuration_error"
    status_code = 500


class ValidationError(AxiomError):
    error_code = "validation_error"
    status_code = 422


class NotFoundError(AxiomError):
    error_code = "not_found"
    status_code = 404


class ConflictError(AxiomError):
    error_code = "conflict"
    status_code = 409


class StorageSecurityError(AxiomError):
    error_code = "storage_security_violation"
    status_code = 400


class AuthenticationError(AxiomError):
    error_code = "authentication_required"
    status_code = 401


class AuthorizationError(AxiomError):
    error_code = "workspace_access_denied"
    status_code = 403


class CsrfError(AxiomError):
    error_code = "csrf_validation_failed"
    status_code = 403


class PayloadTooLargeError(AxiomError):
    error_code = "payload_too_large"
    status_code = 413


class RateLimitError(AxiomError):
    error_code = "rate_limit_exceeded"
    status_code = 429


class JobConcurrencyLimitError(AxiomError):
    error_code = "job_concurrency_limit_exceeded"
    status_code = 429


class DatabaseUnavailableError(AxiomError):
    error_code = "database_unavailable"
    status_code = 503


class ExternalDependencyUnavailableError(AxiomError):
    error_code = "external_dependency_unavailable"
    status_code = 503
