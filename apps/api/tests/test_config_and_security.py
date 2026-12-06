"""Tests for environment validation, secret redaction, and path confinement."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError as PydanticValidationError

from axiom.core.config import Settings
from axiom.core.errors import StorageSecurityError
from axiom.core.logging import RedactingJsonFormatter, request_id_ctx
from axiom.security.files import resolve_confined_path, sanitize_filename
from axiom.security.redaction import redact_mapping, redact_sensitive_text


def test_settings_defaults_bind_loopback() -> None:
    cfg = Settings(_env_file=None)
    assert cfg.deployment_mode == "local"
    assert cfg.bind_host == "127.0.0.1"
    assert cfg.auth_mode == "disabled"
    assert cfg.ai_provider == "rules_only"


def test_settings_validation_rejects_unsafe_combinations() -> None:
    with pytest.raises(PydanticValidationError):
        Settings(_env_file=None, ocr_dpi_base=300, ocr_dpi_forensic=150)

    with pytest.raises(PydanticValidationError):
        Settings(_env_file=None, deployment_mode="production", auth_mode="disabled")

    with pytest.raises(PydanticValidationError):
        Settings(_env_file=None, auth_mode="bearer_token", auth_token_secret=SecretStr(""))

    with pytest.raises(PydanticValidationError):
        Settings(_env_file=None, ai_provider="openai", openai_api_key=SecretStr(""))


def test_settings_parses_comma_separated_origins() -> None:
    cfg = Settings(
        _env_file=None,
        allowed_origins="http://127.0.0.1:3000, https://axiom.local",
    )
    assert cfg.allowed_origins == ["http://127.0.0.1:3000", "https://axiom.local"]


def test_redaction_scrubs_secrets_and_logs() -> None:
    sample = "Failed calling https://user:supersecret@db.host/app with Bearer tok_abc123 and sk-1234567890abcdef"
    redacted = redact_sensitive_text(sample)
    assert "supersecret" not in redacted
    assert "tok_abc123" not in redacted
    assert "sk-1234567890abcdef" not in redacted
    assert "[REDACTED]" in redacted

    mapped = redact_mapping(
        {
            "api_key": SecretStr("top-secret"),
            "nested": {"password": "pw", "safe": "value"},
        }
    )
    assert mapped["api_key"] == "[REDACTED]"
    assert mapped["nested"]["password"] == "[REDACTED]"
    assert mapped["nested"]["safe"] == "value"

    formatter = RedactingJsonFormatter()
    token = request_id_ctx.set("req-123")
    try:
        record = logging.LogRecord(
            name="axiom.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="Header Authorization Bearer xyz987654321",
            args=(),
            exc_info=None,
        )
        parsed = json.loads(formatter.format(record))
        assert parsed["request_id"] == "req-123"
        assert "xyz987654321" not in parsed["message"]
        assert "[REDACTED]" in parsed["message"]
    finally:
        request_id_ctx.reset(token)


def test_filename_sanitization_and_path_confinement(tmp_path: Path) -> None:
    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert sanitize_filename("CON.pdf") == "file_CON.pdf"
    assert sanitize_filename("pump spec (rev 2)!!.PDF") == "pump_spec_rev_2.pdf"

    safe_path = resolve_confined_path(tmp_path, "ws-1", "doc.pdf")
    assert safe_path.is_relative_to(tmp_path.resolve())

    with pytest.raises(StorageSecurityError):
        resolve_confined_path(tmp_path, "..", "..", "outside.txt")
