"""Confined runtime settings and write-only credential store for local AXIOM instances."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, SecretStr

from axiom.core.config import Settings
from axiom.security.credentials import read_encrypted_secrets, write_encrypted_secrets
from axiom.security.files import resolve_confined_path


class RuntimePreferences(BaseModel):
    """Non-secret user-configurable runtime overrides persisted server-side."""

    ai_provider: Literal[
        "rules_only",
        "ollama",
        "ollama_local",
        "ollama_cloud",
        "openrouter",
        "opencode_zen",
        "openai",
        "openai_compatible",
        "gemini",
    ] | None = None
    ai_model: str | None = Field(default=None, max_length=160)
    ollama_endpoint: str | None = Field(default=None, max_length=256)
    openai_base_url: str | None = Field(default=None, max_length=256)
    ai_token_budget: int | None = Field(default=None, ge=1000, le=5_000_000)
    worker_concurrency: int | None = Field(default=None, ge=1, le=64)
    processing_timeout_seconds: int | None = Field(default=None, ge=10, le=7200)
    ocr_enabled: bool | None = None
    ocr_languages: str | None = Field(default=None, max_length=64)
    ocr_dpi_base: int | None = Field(default=None, ge=72, le=600)
    ocr_dpi_forensic: int | None = Field(default=None, ge=72, le=1200)
    default_profile: Literal["fast", "balanced", "forensic"] | None = None
    retention_days: int = Field(default=90, ge=1, le=3650)
    privacy_mode: Literal["local_strict", "authorized_escalation"] = "local_strict"
    external_data_authorized_default: bool = False
    theme_preference: Literal["dark", "light", "system"] = "dark"
    export_default_format: Literal["excel", "pdf", "json"] = "excel"


def _runtime_dir(settings: Settings) -> Path:
    base = settings.storage_location.parent / "_runtime"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _prefs_path(settings: Settings) -> Path:
    return resolve_confined_path(_runtime_dir(settings), "runtime_preferences.json")


def load_runtime_preferences(settings: Settings) -> RuntimePreferences:
    path = _prefs_path(settings)
    if not path.exists():
        return RuntimePreferences()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return RuntimePreferences.model_validate(raw)
    except Exception:
        return RuntimePreferences()


def save_runtime_preferences(settings: Settings, prefs: RuntimePreferences) -> None:
    path = _prefs_path(settings)
    path.write_text(json.dumps(prefs.model_dump(mode="json"), indent=2), encoding="utf-8")


def update_runtime_secrets(
    settings: Settings,
    *,
    openai_api_key: str | None = None,
    gemini_api_key: str | None = None,
    clear_openai_api_key: bool = False,
    clear_gemini_api_key: bool = False,
) -> dict[str, bool]:
    secrets_map = read_encrypted_secrets(settings)
    if clear_openai_api_key:
        secrets_map.pop("openai_api_key", None)
    elif openai_api_key is not None and openai_api_key.strip():
        secrets_map["openai_api_key"] = openai_api_key.strip()

    if clear_gemini_api_key:
        secrets_map.pop("gemini_api_key", None)
    elif gemini_api_key is not None and gemini_api_key.strip():
        secrets_map["gemini_api_key"] = gemini_api_key.strip()

    write_encrypted_secrets(settings, secrets_map)
    return {
        "openai_api_key_configured": bool(
            secrets_map.get("openai_api_key") or settings.openai_api_key.get_secret_value().strip()
        ),
        "gemini_api_key_configured": bool(
            secrets_map.get("gemini_api_key") or settings.gemini_api_key.get_secret_value().strip()
        ),
    }


def delete_provider_secret(settings: Settings, provider: Literal["openai", "gemini"]) -> dict[str, bool]:
    """Delete a stored runtime credential from the encrypted store."""
    if provider == "openai":
        return update_runtime_secrets(settings, clear_openai_api_key=True)
    return update_runtime_secrets(settings, clear_gemini_api_key=True)


def secrets_configured_flags(settings: Settings) -> dict[str, bool]:
    secrets_map = read_encrypted_secrets(settings)
    return {
        "openai_api_key_configured": bool(
            secrets_map.get("openai_api_key") or settings.openai_api_key.get_secret_value().strip()
        ),
        "gemini_api_key_configured": bool(
            secrets_map.get("gemini_api_key") or settings.gemini_api_key.get_secret_value().strip()
        ),
    }


def apply_runtime_overrides(base_settings: Settings) -> Settings:
    """Return a validated Settings view with persisted non-secret and encrypted credential overrides."""
    prefs = load_runtime_preferences(base_settings)
    secrets_map = read_encrypted_secrets(base_settings)

    updates: dict[str, Any] = {}
    for field_name in (
        "ai_provider",
        "ai_model",
        "ollama_endpoint",
        "openai_base_url",
        "ai_token_budget",
        "worker_concurrency",
        "processing_timeout_seconds",
        "ocr_enabled",
        "ocr_languages",
        "ocr_dpi_base",
        "ocr_dpi_forensic",
        "default_profile",
    ):
        val = getattr(prefs, field_name)
        if val is not None:
            updates[field_name] = val

    if "openai_api_key" in secrets_map:
        updates["openai_api_key"] = SecretStr(secrets_map["openai_api_key"])
    if "gemini_api_key" in secrets_map:
        updates["gemini_api_key"] = SecretStr(secrets_map["gemini_api_key"])

    if not updates:
        return base_settings

    # Ensure OCR DPI consistency when only one field is updated
    merged_base_dpi = int(updates.get("ocr_dpi_base", base_settings.ocr_dpi_base))
    merged_forensic_dpi = int(updates.get("ocr_dpi_forensic", base_settings.ocr_dpi_forensic))
    if merged_forensic_dpi < merged_base_dpi:
        updates["ocr_dpi_forensic"] = merged_base_dpi

    return base_settings.model_copy(update=updates)
