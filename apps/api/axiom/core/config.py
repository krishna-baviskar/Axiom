"""Typed environment settings and validation for AXIOM."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[4]
API_ROOT = Path(__file__).resolve().parents[2]


def _resolve_repo_path(raw: str | Path) -> Path:
    path = Path(raw)
    if path.is_absolute():
        return path
    return (REPO_ROOT / path).resolve()


class Settings(BaseSettings):
    """Environment-validated configuration for AXIOM Core and HyperCore."""

    model_config = SettingsConfigDict(
        env_prefix="AXIOM_",
        env_file=(str(REPO_ROOT / ".env"), str(API_ROOT / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "AXIOM"
    app_subtitle: str = "Zero-Loss Industrial Tender Intelligence"
    api_version: str = "0.1.0"

    deployment_mode: Literal["local", "docker", "hosted", "production"] = "local"
    bind_host: str = "127.0.0.1"
    bind_port: int = Field(default=8000, ge=1, le=65535)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    database_url: str = "sqlite:///./var/data/axiom.db"
    storage_location: Path = Path("./var/storage")
    cache_location: Path = Path("./var/cache")
    export_location: Path = Path("./var/exports")

    allowed_origins: list[str] = Field(
        default_factory=lambda: ["http://127.0.0.1:3000", "http://localhost:3000"]
    )
    auth_mode: Literal["disabled", "local_session", "bearer_token"] = "disabled"
    auth_token_secret: SecretStr = SecretStr("")
    credential_encryption_key: SecretStr = SecretStr("")
    session_ttl_minutes: int = Field(default=480, ge=5, le=43200)
    session_cookie_name: str = "axiom_session"
    session_cookie_secure: bool = False
    allow_self_registration: bool = True

    rate_limit_requests_per_minute: int = Field(default=240, ge=10, le=100_000)
    auth_rate_limit_per_minute: int = Field(default=20, ge=3, le=10_000)
    max_concurrent_jobs: int = Field(default=4, ge=1, le=64)
    max_request_body_mb: int = Field(default=120, ge=1, le=2048)
    abandoned_upload_ttl_hours: int = Field(default=24, ge=1, le=720)

    max_upload_mb: int = Field(default=100, ge=1, le=1024)
    max_files_per_pack: int = Field(default=50, ge=1, le=500)
    max_pdf_pages: int = Field(default=500, ge=1, le=5000)
    max_xlsx_cells_per_sheet: int = Field(default=250_000, ge=100, le=5_000_000)
    max_image_pixels: int = Field(default=80_000_000, ge=10_000, le=500_000_000)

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
    ] = "rules_only"
    ai_model: str = "qwen2.5:7b-instruct"
    ollama_endpoint: str = "http://127.0.0.1:11434"
    ollama_local_base_url: str = Field(
        default="http://localhost:11434",
        validation_alias=AliasChoices("ollama_local_base_url", "OLLAMA_LOCAL_BASE_URL", "AXIOM_OLLAMA_LOCAL_BASE_URL"),
    )
    ollama_cloud_base_url: str = Field(
        default="https://ollama.com",
        validation_alias=AliasChoices("ollama_cloud_base_url", "OLLAMA_CLOUD_BASE_URL", "AXIOM_OLLAMA_CLOUD_BASE_URL"),
    )
    ollama_cloud_api_key: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices("ollama_cloud_api_key", "OLLAMA_CLOUD_API_KEY", "AXIOM_OLLAMA_CLOUD_API_KEY"),
    )
    openrouter_base_url: str = Field(
        default="https://openrouter.ai/api/v1",
        validation_alias=AliasChoices("openrouter_base_url", "OPENROUTER_BASE_URL", "AXIOM_OPENROUTER_BASE_URL"),
    )
    openrouter_api_key: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices("openrouter_api_key", "OPENROUTER_API_KEY", "AXIOM_OPENROUTER_API_KEY"),
    )
    opencode_zen_base_url: str = Field(
        default="https://opencode.ai/zen/v1",
        validation_alias=AliasChoices("opencode_zen_base_url", "OPENCODE_ZEN_BASE_URL", "AXIOM_OPENCODE_ZEN_BASE_URL"),
    )
    opencode_zen_api_key: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices("opencode_zen_api_key", "OPENCODE_ZEN_API_KEY", "AXIOM_OPENCODE_ZEN_API_KEY"),
    )
    ai_token_budget: int = Field(default=120_000, ge=1000, le=5_000_000)
    openai_base_url: str = "https://api.openai.com/v1"
    openai_api_key: SecretStr = SecretStr("")
    custom_ai_base_url: str = Field(
        default="",
        validation_alias=AliasChoices("custom_ai_base_url", "CUSTOM_AI_BASE_URL", "AXIOM_CUSTOM_AI_BASE_URL"),
    )
    custom_ai_api_key: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices("custom_ai_api_key", "CUSTOM_AI_API_KEY", "AXIOM_CUSTOM_AI_API_KEY"),
    )
    gemini_api_key: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices("gemini_api_key", "AXIOM_GEMINI_API_KEY", "GEMINI_API_KEY"),
    )
    ai_mode: Literal["local_only", "free_only", "cost_aware", "quality_first", "manual"] = "local_only"
    allow_paid_models: bool = False
    allow_cloud_processing: bool = False
    ai_max_retries: int = Field(default=2, ge=0, le=8)
    ai_timeout_seconds: float = Field(default=120.0, ge=2.0, le=600.0)
    ai_max_concurrent_requests: int = Field(default=2, ge=1, le=32)
    ai_max_cost_per_tender: float = Field(default=0.0, ge=0.0, le=10_000.0)
    copilot_max_tool_calls: int = Field(default=8, ge=1, le=24)
    copilot_max_iterations: int = Field(default=4, ge=1, le=10)
    copilot_max_history_messages: int = Field(default=16, ge=2, le=64)
    copilot_history_token_budget: int = Field(default=6000, ge=500, le=64_000)
    copilot_timeout_seconds: float = Field(default=90.0, ge=5.0, le=600.0)
    allowed_external_ai_hosts: list[str] = Field(
        default_factory=lambda: [
            "api.openai.com",
            "generativelanguage.googleapis.com",
            "openrouter.ai",
            "ollama.com",
            "opencode.ai",
        ]
    )
    allowed_ollama_hosts: list[str] = Field(
        default_factory=lambda: ["127.0.0.1", "localhost", "::1"]
    )

    default_profile: Literal["fast", "balanced", "forensic"] = "balanced"
    worker_concurrency: int = Field(default=4, ge=1, le=64)
    processing_timeout_seconds: int = Field(default=300, ge=10, le=7200)

    ocr_enabled: bool = True
    ocr_languages: str = "en"
    ocr_dpi_base: int = Field(default=150, ge=72, le=600)
    ocr_dpi_forensic: int = Field(default=300, ge=72, le=1200)

    @field_validator(
        "allowed_origins",
        "allowed_external_ai_hosts",
        "allowed_ollama_hosts",
        mode="before",
    )
    @classmethod
    def _parse_origins(cls, value: Any) -> list[str]:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                parsed = json.loads(stripped)
                if isinstance(parsed, list):
                    return [str(item).strip() for item in parsed if str(item).strip()]
            return [item.strip() for item in stripped.split(",") if item.strip()]
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        raise ValueError("list configuration value must be a list or comma-separated string")

    @model_validator(mode="after")
    def _validate_consistency(self) -> "Settings":
        self.storage_location = _resolve_repo_path(self.storage_location)
        self.cache_location = _resolve_repo_path(self.cache_location)
        self.export_location = _resolve_repo_path(self.export_location)

        if self.database_url.startswith("sqlite:///./"):
            rel_part = self.database_url.removeprefix("sqlite:///./")
            self.database_url = f"sqlite:///{(REPO_ROOT / rel_part).resolve().as_posix()}"

        if "*" in self.allowed_origins:
            raise ValueError("Wildcard '*' in AXIOM_ALLOWED_ORIGINS is disallowed with credentials.")

        if self.ocr_dpi_forensic < self.ocr_dpi_base:
            raise ValueError("AXIOM_OCR_DPI_FORENSIC must be >= AXIOM_OCR_DPI_BASE")

        if self.deployment_mode in {"hosted", "production"} and self.auth_mode == "disabled":
            raise ValueError(
                f"{self.deployment_mode.title()} mode cannot disable authentication (AXIOM_AUTH_MODE)."
            )

        if (
            self.deployment_mode == "local"
            and self.bind_host not in {"127.0.0.1", "localhost", "::1"}
            and self.auth_mode == "disabled"
        ):
            raise ValueError(
                "Local deployment bound to a non-loopback host requires authentication (AXIOM_AUTH_MODE)."
            )

        secret_val = self.auth_token_secret.get_secret_value().strip()
        if self.auth_mode != "disabled" and not secret_val:
            raise ValueError(
                "AXIOM_AUTH_TOKEN_SECRET must be set when AXIOM_AUTH_MODE is enabled"
            )
        if self.deployment_mode in {"hosted", "production"} and len(secret_val) < 16:
            raise ValueError(
                "AXIOM_AUTH_TOKEN_SECRET must be at least 16 characters in hosted/production mode."
            )

        if self.custom_ai_base_url.strip() and self.openai_base_url == "https://api.openai.com/v1":
            self.openai_base_url = self.custom_ai_base_url.strip()
        if (
            self.custom_ai_api_key.get_secret_value().strip()
            and not self.openai_api_key.get_secret_value().strip()
        ):
            self.openai_api_key = self.custom_ai_api_key

        if self.ai_provider == "openai" and not self.openai_api_key.get_secret_value().strip():
            raise ValueError("AXIOM_OPENAI_API_KEY is required when AXIOM_AI_PROVIDER=openai")

        if self.ai_provider == "openai_compatible" and not (
            self.custom_ai_api_key.get_secret_value().strip() or self.openai_api_key.get_secret_value().strip()
        ):
            raise ValueError("CUSTOM_AI_API_KEY or AXIOM_OPENAI_API_KEY is required when AXIOM_AI_PROVIDER=openai_compatible")

        if self.ai_provider == "gemini" and not self.gemini_api_key.get_secret_value().strip():
            raise ValueError("AXIOM_GEMINI_API_KEY is required when AXIOM_AI_PROVIDER=gemini")

        if self.ai_provider == "openrouter" and not self.openrouter_api_key.get_secret_value().strip():
            raise ValueError("OPENROUTER_API_KEY is required when AXIOM_AI_PROVIDER=openrouter")

        if self.ai_provider == "ollama_cloud" and not self.ollama_cloud_api_key.get_secret_value().strip():
            raise ValueError("OLLAMA_CLOUD_API_KEY is required when AXIOM_AI_PROVIDER=ollama_cloud")

        if self.ai_provider == "opencode_zen" and not self.opencode_zen_api_key.get_secret_value().strip():
            raise ValueError("OPENCODE_ZEN_API_KEY is required when AXIOM_AI_PROVIDER=opencode_zen")

        return self

    def ensure_runtime_directories(self) -> None:
        """Create externalized runtime storage, cache, export, and SQLite directories."""
        for directory in (self.storage_location, self.cache_location, self.export_location):
            directory.mkdir(parents=True, exist_ok=True)
        if self.database_url.startswith("sqlite:///"):
            raw_db = self.database_url.removeprefix("sqlite:///")
            if raw_db != ":memory:":
                Path(raw_db).parent.mkdir(parents=True, exist_ok=True)

    def safe_summary(self) -> dict[str, Any]:
        """Return strictly non-secret configuration diagnostics for API consumers."""
        return {
            "app_name": self.app_name,
            "app_subtitle": self.app_subtitle,
            "api_version": self.api_version,
            "deployment_mode": self.deployment_mode,
            "auth_mode": self.auth_mode,
            "ai_provider": self.ai_provider,
            "ai_model": self.ai_model,
            "ai_mode": self.ai_mode,
            "allow_cloud_processing": self.allow_cloud_processing,
            "allow_paid_models": self.allow_paid_models,
            "default_profile": self.default_profile,
            "worker_concurrency": self.worker_concurrency,
            "processing_timeout_seconds": self.processing_timeout_seconds,
            "ocr_enabled": self.ocr_enabled,
            "ocr_languages": self.ocr_languages,
            "max_upload_mb": self.max_upload_mb,
            "max_files_per_pack": self.max_files_per_pack,
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached runtime Settings instance."""
    return Settings()
