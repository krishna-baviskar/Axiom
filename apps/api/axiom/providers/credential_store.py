"""Workspace-scoped Fernet-encrypted server-side provider credentials & masking helpers."""

from __future__ import annotations

from pathlib import Path

from pydantic import SecretStr

from axiom.core.config import Settings
from axiom.providers.contracts import ProviderId
from axiom.security.credentials import read_encrypted_secrets, write_encrypted_secrets


def _cred_key(provider_id: ProviderId, workspace_id: str | None = None) -> str:
    clean_ws = (workspace_id or "global").strip() or "global"
    return f"gw:{clean_ws}:{provider_id}:api_key"


def mask_secret_display(raw_secret: str | None) -> str | None:
    """Return a non-reversible masked preview (e.g. 'sk-***89ab'); never returns full keys."""
    if not raw_secret:
        return None
    val = raw_secret.strip()
    if not val:
        return None
    if len(val) <= 8:
        return "****"
    return f"{val[:4]}...{val[-4:]}"


def _env_secret_for_provider(settings: Settings, provider_id: ProviderId) -> str:
    mapping: dict[ProviderId, SecretStr] = {
        "openrouter": settings.openrouter_api_key,
        "ollama_cloud": settings.ollama_cloud_api_key,
        "opencode_zen": settings.opencode_zen_api_key,
        "gemini": settings.gemini_api_key,
        "openai_compatible": (
            settings.custom_ai_api_key
            if settings.custom_ai_api_key.get_secret_value().strip()
            else settings.openai_api_key
        ),
        "ollama_local": SecretStr(""),
    }
    return mapping[provider_id].get_secret_value().strip()


def _legacy_secret_for_provider(secrets_map: dict[str, str], provider_id: ProviderId) -> str:
    if provider_id == "gemini":
        return secrets_map.get("gemini_api_key", "").strip()
    if provider_id == "openai_compatible":
        return secrets_map.get("openai_api_key", "").strip()
    return ""


def get_provider_secret(
    settings: Settings,
    provider_id: ProviderId,
    *,
    workspace_id: str | None = None,
) -> SecretStr:
    """Resolve provider credential: workspace encrypted store -> global encrypted store -> env fallback."""
    if provider_id == "ollama_local":
        return SecretStr("")

    secrets_map = read_encrypted_secrets(settings)
    if workspace_id:
        ws_val = secrets_map.get(_cred_key(provider_id, workspace_id), "").strip()
        if ws_val:
            return SecretStr(ws_val)

    global_val = secrets_map.get(_cred_key(provider_id, "global"), "").strip()
    if global_val:
        return SecretStr(global_val)

    legacy_val = _legacy_secret_for_provider(secrets_map, provider_id)
    if legacy_val:
        return SecretStr(legacy_val)

    return SecretStr(_env_secret_for_provider(settings, provider_id))


def get_provider_credential_status(
    settings: Settings,
    provider_id: ProviderId,
    *,
    workspace_id: str | None = None,
) -> tuple[bool, str | None, str]:
    """Return (configured, masked_value, source) without exposing secret characters."""
    if provider_id == "ollama_local":
        return (True, None, "local_runtime_no_key")

    secrets_map = read_encrypted_secrets(settings)
    if workspace_id:
        ws_val = secrets_map.get(_cred_key(provider_id, workspace_id), "").strip()
        if ws_val:
            return (True, mask_secret_display(ws_val), "workspace_encrypted_store")

    global_val = secrets_map.get(_cred_key(provider_id, "global"), "").strip()
    if global_val:
        return (True, mask_secret_display(global_val), "encrypted_store")

    legacy_val = _legacy_secret_for_provider(secrets_map, provider_id)
    if legacy_val:
        return (True, mask_secret_display(legacy_val), "encrypted_store")

    env_val = _env_secret_for_provider(settings, provider_id)
    if env_val:
        return (True, mask_secret_display(env_val), "environment")

    return (False, None, "unconfigured")


def set_provider_secret(
    settings: Settings,
    provider_id: ProviderId,
    api_key: str,
    *,
    workspace_id: str | None = None,
) -> tuple[bool, str | None]:
    """Encrypt and store a provider API key server-side."""
    clean = api_key.strip()
    if not clean:
        raise ValueError("API key must not be blank.")
    secrets_map = read_encrypted_secrets(settings)
    secrets_map[_cred_key(provider_id, workspace_id)] = clean
    if provider_id == "gemini" and not workspace_id:
        secrets_map["gemini_api_key"] = clean
    elif provider_id == "openai_compatible" and not workspace_id:
        secrets_map["openai_api_key"] = clean
    write_encrypted_secrets(settings, secrets_map)
    return (True, mask_secret_display(clean))


def delete_provider_credential(
    settings: Settings,
    provider_id: ProviderId,
    *,
    workspace_id: str | None = None,
) -> None:
    """Remove stored encrypted credential for the provider (keeping Ollama Cloud and Local isolated)."""
    secrets_map = read_encrypted_secrets(settings)
    secrets_map.pop(_cred_key(provider_id, workspace_id), None)
    if not workspace_id:
        secrets_map.pop(_cred_key(provider_id, "global"), None)
        if provider_id == "gemini":
            secrets_map.pop("gemini_api_key", None)
        elif provider_id == "openai_compatible":
            secrets_map.pop("openai_api_key", None)
    write_encrypted_secrets(settings, secrets_map)
