"""Password hashing (scrypt), session token digests, and CSRF token derivation."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets

MIN_PASSWORD_LENGTH = 10
_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32


def validate_password_strength(password: str) -> str | None:
    """Validate password complexity without leaking the password in errors."""
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"Password must be at least {MIN_PASSWORD_LENGTH} characters long."
    if len(password) > 256:
        return "Password exceeds maximum supported length."
    has_letter = any(ch.isalpha() for ch in password)
    has_digit_or_symbol = any(not ch.isalpha() for ch in password)
    if not (has_letter and has_digit_or_symbol):
        return "Password must include letters plus at least one number or symbol."
    return None


def hash_password(password: str) -> str:
    """Hash a password using memory-hard scrypt with per-user 16-byte random salt."""
    salt = os.urandom(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    salt_b64 = base64.urlsafe_b64encode(salt).decode("ascii")
    dk_b64 = base64.urlsafe_b64encode(derived).decode("ascii")
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt_b64}${dk_b64}"


def verify_password(password: str, stored_hash: str | None) -> bool:
    """Verify a password against stored scrypt hash in constant time."""
    if not password or not stored_hash:
        return False
    try:
        scheme, n_s, r_s, p_s, salt_b64, expected_b64 = stored_hash.split("$", 5)
        if scheme != "scrypt":
            return False
        n = int(n_s)
        r = int(r_s)
        p = int(p_s)
        salt = base64.urlsafe_b64decode(salt_b64.encode("ascii"))
        expected = base64.urlsafe_b64decode(expected_b64.encode("ascii"))
    except Exception:
        return False

    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=len(expected),
    )
    return hmac.compare_digest(derived, expected)


def generate_opaque_token(num_bytes: int = 32) -> str:
    """Generate a URL-safe cryptographic token."""
    return secrets.token_urlsafe(num_bytes)


def hash_session_token(raw_token: str) -> str:
    """Hash raw session/bearer tokens with SHA-256 before database lookup or storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def derive_csrf_token(session_token_hash: str, server_secret: str) -> str:
    """Derive a deterministic per-session CSRF token bound to server secret."""
    key = server_secret.encode("utf-8") or b"axiom-ephemeral-csrf-key"
    mac = hmac.new(key, f"csrf:{session_token_hash}".encode("utf-8"), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).decode("ascii").rstrip("=")
