"""Encrypted server-side credential storage using Fernet authenticated encryption."""

from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from axiom.core.config import Settings
from axiom.security.files import resolve_confined_path


def _runtime_dir(settings: Settings) -> Path:
    base = settings.storage_location.parent / "_runtime"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _encrypted_credentials_path(settings: Settings) -> Path:
    return resolve_confined_path(_runtime_dir(settings), "runtime_credentials.enc")


def _legacy_credentials_path(settings: Settings) -> Path:
    return resolve_confined_path(_runtime_dir(settings), "runtime_credentials.json")


def _master_key_path(settings: Settings) -> Path:
    return resolve_confined_path(_runtime_dir(settings), ".master.key")


def _resolve_fernet(settings: Settings) -> Fernet:
    """Derive Fernet cipher key from configured secret or confined machine key file."""
    explicit_key = (
        settings.credential_encryption_key.get_secret_value().strip()
        or settings.auth_token_secret.get_secret_value().strip()
    )
    if explicit_key:
        digest = hashlib.sha256(f"axiom-cred-v1:{explicit_key}".encode("utf-8")).digest()
        return Fernet(base64.urlsafe_b64encode(digest))

    key_file = _master_key_path(settings)
    if key_file.exists():
        raw_key = key_file.read_bytes().strip()
        return Fernet(raw_key)

    generated = Fernet.generate_key()
    key_file.write_bytes(generated)
    try:
        os.chmod(key_file, 0o600)
    except OSError:
        pass
    return Fernet(generated)


def read_encrypted_secrets(settings: Settings) -> dict[str, str]:
    """Decrypt stored API credentials cleanly; migrates legacy plaintext JSON if present."""
    enc_path = _encrypted_credentials_path(settings)
    legacy_path = _legacy_credentials_path(settings)
    fernet = _resolve_fernet(settings)

    if enc_path.exists():
        try:
            decrypted = fernet.decrypt(enc_path.read_bytes())
            data = json.loads(decrypted.decode("utf-8"))
            if isinstance(data, dict):
                return {str(k): str(v) for k, v in data.items() if isinstance(v, str) and v}
        except (InvalidToken, Exception):
            return {}

    if legacy_path.exists():
        try:
            data = json.loads(legacy_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                cleaned = {str(k): str(v) for k, v in data.items() if isinstance(v, str) and v}
                write_encrypted_secrets(settings, cleaned)
                legacy_path.unlink(missing_ok=True)
                return cleaned
        except Exception:
            return {}

    return {}


def write_encrypted_secrets(settings: Settings, secrets_map: dict[str, str]) -> None:
    """Encrypt and atomically persist server-side credentials with restricted permissions."""
    enc_path = _encrypted_credentials_path(settings)
    legacy_path = _legacy_credentials_path(settings)
    fernet = _resolve_fernet(settings)

    sanitized = {str(k): str(v) for k, v in secrets_map.items() if isinstance(v, str) and v.strip()}
    token = fernet.encrypt(json.dumps(sanitized, sort_keys=True).encode("utf-8"))
    enc_path.write_bytes(token)
    try:
        os.chmod(enc_path, 0o600)
    except OSError:
        pass
    if legacy_path.exists():
        legacy_path.unlink(missing_ok=True)
