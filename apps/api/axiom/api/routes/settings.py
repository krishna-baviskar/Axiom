"""Secret-safe runtime settings, encrypted credential management, and SSRF-safe Ollama checks."""

from __future__ import annotations

from typing import Literal

import httpx
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from axiom.api.deps import get_app_settings, get_db
from axiom.api.schemas import (
    CredentialDeleteResponse,
    OllamaTestRequest,
    OllamaTestResponse,
    RuntimeSettingsResponse,
    RuntimeSettingsUpdateRequest,
)
from axiom.core.config import Settings
from axiom.core.errors import ValidationError
from axiom.core.runtime_settings import (
    RuntimePreferences,
    apply_runtime_overrides,
    delete_provider_secret,
    load_runtime_preferences,
    save_runtime_preferences,
    secrets_configured_flags,
    update_runtime_secrets,
)
from axiom.security.audit import record_audit_event
from axiom.security.auth import AuthPrincipal, require_admin_or_local
from axiom.security.network import validate_provider_endpoint

router = APIRouter(prefix="/api/v1/settings", tags=["settings"])


def _build_response(base_settings: Settings) -> RuntimeSettingsResponse:
    effective = apply_runtime_overrides(base_settings)
    prefs = load_runtime_preferences(base_settings)
    flags = secrets_configured_flags(base_settings)
    return RuntimeSettingsResponse(
        deployment_mode=effective.deployment_mode,
        auth_mode=effective.auth_mode,
        ai_provider=effective.ai_provider,
        ai_model=effective.ai_model,
        ollama_endpoint=effective.ollama_endpoint,
        openai_base_url=effective.openai_base_url,
        openai_api_key_configured=flags["openai_api_key_configured"],
        gemini_api_key_configured=flags["gemini_api_key_configured"],
        ai_token_budget=effective.ai_token_budget,
        worker_concurrency=effective.worker_concurrency,
        processing_timeout_seconds=effective.processing_timeout_seconds,
        ocr_enabled=effective.ocr_enabled,
        ocr_languages=effective.ocr_languages,
        ocr_dpi_base=effective.ocr_dpi_base,
        ocr_dpi_forensic=effective.ocr_dpi_forensic,
        default_profile=effective.default_profile,
        retention_days=prefs.retention_days,
        privacy_mode=prefs.privacy_mode,
        external_data_authorized_default=prefs.external_data_authorized_default,
        theme_preference=prefs.theme_preference,
        export_default_format=prefs.export_default_format,
    )


@router.get("", response_model=RuntimeSettingsResponse, operation_id="getRuntimeSettings")
def get_runtime_settings(
    request: Request,
    _admin: AuthPrincipal = Depends(require_admin_or_local),
) -> RuntimeSettingsResponse:
    """Return effective runtime configuration without ever returning raw credentials."""
    return _build_response(request.app.state.settings)


@router.put("", response_model=RuntimeSettingsResponse, operation_id="updateRuntimeSettings")
def update_runtime_settings(
    request: Request,
    body: RuntimeSettingsUpdateRequest,
    principal: AuthPrincipal = Depends(require_admin_or_local),
    db: Session = Depends(get_db),
) -> RuntimeSettingsResponse:
    """Persist runtime preferences and write-only encrypted server-side API credentials."""
    base_settings: Settings = request.app.state.settings
    current = load_runtime_preferences(base_settings)
    data = current.model_dump()

    for key in (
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
        "retention_days",
        "privacy_mode",
        "external_data_authorized_default",
        "theme_preference",
        "export_default_format",
    ):
        val = getattr(body, key)
        if val is not None:
            data[key] = val

    base_dpi = int(data.get("ocr_dpi_base") or base_settings.ocr_dpi_base)
    forensic_dpi = int(data.get("ocr_dpi_forensic") or base_settings.ocr_dpi_forensic)
    if forensic_dpi < base_dpi:
        raise ValidationError(
            "Forensic OCR DPI must be greater than or equal to Base OCR DPI.",
            details={"ocr_dpi_base": base_dpi, "ocr_dpi_forensic": forensic_dpi},
        )

    if data.get("ollama_endpoint"):
        data["ollama_endpoint"] = validate_provider_endpoint(
            str(data["ollama_endpoint"]), provider_kind="ollama", settings=base_settings
        )
    if data.get("openai_base_url"):
        data["openai_base_url"] = validate_provider_endpoint(
            str(data["openai_base_url"]), provider_kind="openai", settings=base_settings
        )

    next_prefs = RuntimePreferences.model_validate(data)
    save_runtime_preferences(base_settings, next_prefs)

    secrets_touched = bool(
        body.openai_api_key is not None
        or body.gemini_api_key is not None
        or body.clear_openai_api_key
        or body.clear_gemini_api_key
    )
    if secrets_touched:
        update_runtime_secrets(
            base_settings,
            openai_api_key=body.openai_api_key,
            gemini_api_key=body.gemini_api_key,
            clear_openai_api_key=body.clear_openai_api_key,
            clear_gemini_api_key=body.clear_gemini_api_key,
        )

    record_audit_event(
        db,
        event_type="settings.updated",
        outcome="success",
        actor=principal,
        resource_type="runtime_settings",
        resource_id="global",
        request=request,
        metadata={
            "ai_provider": next_prefs.ai_provider,
            "privacy_mode": next_prefs.privacy_mode,
            "retention_days": next_prefs.retention_days,
            "secrets_updated": secrets_touched,
        },
    )
    return _build_response(base_settings)


@router.delete(
    "/credentials/{provider}",
    response_model=CredentialDeleteResponse,
    operation_id="deleteProviderCredential",
)
def delete_runtime_credential(
    provider: Literal["openai", "gemini"],
    request: Request,
    principal: AuthPrincipal = Depends(require_admin_or_local),
    db: Session = Depends(get_db),
) -> CredentialDeleteResponse:
    """Explicitly remove a stored server-side provider API credential."""
    base_settings: Settings = request.app.state.settings
    flags = delete_provider_secret(base_settings, provider)
    record_audit_event(
        db,
        event_type="credentials.deleted",
        outcome="success",
        actor=principal,
        resource_type="credential",
        resource_id=provider,
        request=request,
        metadata={"provider": provider},
    )
    return CredentialDeleteResponse(
        provider=provider,
        openai_api_key_configured=flags["openai_api_key_configured"],
        gemini_api_key_configured=flags["gemini_api_key_configured"],
    )


@router.post("/test-ollama", response_model=OllamaTestResponse, operation_id="testOllamaConnection")
def test_ollama_connection(
    request: Request,
    body: OllamaTestRequest | None = None,
    principal: AuthPrincipal = Depends(require_admin_or_local),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> OllamaTestResponse:
    """Safely probe an allowlisted Ollama HTTP endpoint with redirects disabled (anti-SSRF)."""
    raw_endpoint = body.endpoint if (body and body.endpoint) else settings.ollama_endpoint
    endpoint = validate_provider_endpoint(raw_endpoint, provider_kind="ollama", settings=settings)

    try:
        with httpx.Client(timeout=2.5, follow_redirects=False) as client:
            resp = client.get(f"{endpoint}/api/tags")
            resp.raise_for_status()
            payload = resp.json()
            models = [
                str(m.get("name"))
                for m in (payload.get("models") or [])
                if isinstance(m, dict) and m.get("name")
            ]
        record_audit_event(
            db,
            event_type="settings.test_ollama",
            outcome="success",
            actor=principal,
            resource_type="ollama",
            resource_id=endpoint,
            request=request,
            metadata={"reachable": True, "model_count": len(models)},
        )
        return OllamaTestResponse(
            endpoint=endpoint,
            reachable=True,
            detail=(
                f"Connected to Ollama ({len(models)} local model(s) discovered)."
                if models
                else "Connected to Ollama, but no models are currently pulled."
            ),
            discovered_models=models,
        )
    except Exception as exc:
        return OllamaTestResponse(
            endpoint=endpoint,
            reachable=False,
            detail=f"Ollama connection unavailable ({type(exc).__name__}).",
            discovered_models=[],
        )
