"""Endpoint allowlist and SSRF protection for externally configured AI providers."""

from __future__ import annotations

import ipaddress
import socket
from typing import Literal
from urllib.parse import urlparse

from axiom.core.config import Settings
from axiom.core.errors import ValidationError

_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _host_matches_allowlist(hostname: str, allowlist: list[str]) -> bool:
    lowered = hostname.lower().strip("[]")
    for pattern in allowlist:
        p = pattern.lower().strip().strip("[]")
        if not p:
            continue
        if p.startswith("*."):
            suffix = p[1:]  # '.domain.tld'
            if lowered.endswith(suffix) and len(lowered) > len(suffix):
                return True
        elif lowered == p:
            return True
    return False


def _is_forbidden_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address, *, allow_loopback: bool) -> str | None:
    if ip_obj.is_link_local:
        return f"Link-local/metadata IP address '{ip_obj}' is forbidden."
    if ip_obj.is_multicast:
        return f"Multicast IP address '{ip_obj}' is forbidden."
    if ip_obj.is_unspecified:
        return f"Unspecified IP address '{ip_obj}' is forbidden."
    if ip_obj.is_loopback:
        if allow_loopback:
            return None
        return f"Loopback IP address '{ip_obj}' is forbidden for external cloud provider."
    if ip_obj.is_private or ip_obj.is_reserved:
        return f"Private/reserved network address '{ip_obj}' is forbidden by SSRF protection."
    return None


def validate_provider_endpoint(
    url: str,
    *,
    provider_kind: Literal[
        "ollama",
        "ollama_local",
        "ollama_cloud",
        "openai",
        "openai_compatible",
        "gemini",
        "openrouter",
        "opencode_zen",
    ],
    settings: Settings,
    resolve_dns: bool = True,
) -> str:
    """Validate URL syntax, allowlisted hostnames, scheme, and resolved IP safety against SSRF."""
    raw = url.strip().rstrip("/")
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValidationError(
            f"Invalid URL provided for {provider_kind} endpoint. Only http/https URLs are permitted.",
            details={"provider": provider_kind},
        )
    if parsed.username or parsed.password:
        raise ValidationError(
            "Credential-embedded endpoint URLs are rejected.",
            details={"provider": provider_kind},
        )
    if parsed.query or parsed.fragment:
        raise ValidationError(
            "Endpoint base URL must not contain query parameters or fragments.",
            details={"provider": provider_kind},
        )

    hostname = parsed.hostname.lower().strip("[]")

    if provider_kind in {"ollama", "ollama_local"}:
        if not _host_matches_allowlist(hostname, settings.allowed_ollama_hosts):
            raise ValidationError(
                f"Ollama host '{hostname}' is not in AXIOM_ALLOWED_OLLAMA_HOSTS allowlist.",
                details={"hostname": hostname, "allowed_hosts": settings.allowed_ollama_hosts},
            )
        allow_loopback = True
    else:
        if parsed.scheme != "https":
            is_explicit_local = hostname in _LOOPBACK_HOSTS and _host_matches_allowlist(
                hostname, settings.allowed_external_ai_hosts
            )
            if not is_explicit_local:
                raise ValidationError(
                    f"External AI provider endpoint '{provider_kind}' requires HTTPS.",
                    details={"provider": provider_kind, "hostname": hostname},
                )
        if not _host_matches_allowlist(hostname, settings.allowed_external_ai_hosts):
            raise ValidationError(
                f"External AI host '{hostname}' is not in AXIOM_ALLOWED_EXTERNAL_AI_HOSTS allowlist.",
                details={"hostname": hostname, "allowed_hosts": settings.allowed_external_ai_hosts},
            )
        allow_loopback = hostname in _LOOPBACK_HOSTS

    # Direct IP literal check
    try:
        ip_literal = ipaddress.ip_address(hostname)
    except ValueError:
        ip_literal = None

    if ip_literal is not None:
        reason = _is_forbidden_ip(ip_literal, allow_loopback=allow_loopback)
        if reason:
            raise ValidationError(reason, details={"hostname": hostname})
        return raw

    # DNS resolution check (if resolvable and not explicitly mock/localhost)
    if resolve_dns and hostname not in _LOOPBACK_HOSTS:
        try:
            infos = socket.getaddrinfo(hostname, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
            for info in infos:
                addr = info[4][0]
                ip_obj = ipaddress.ip_address(addr.split("%")[0])
                reason = _is_forbidden_ip(ip_obj, allow_loopback=allow_loopback)
                if reason:
                    raise ValidationError(
                        f"Resolved address for '{hostname}' violates SSRF policy: {reason}",
                        details={"hostname": hostname},
                    )
        except ValidationError:
            raise
        except socket.gaierror:
            # Allow offline allowlisted DNS hosts (e.g. api.openai.com in offline tests); runtime transport will fail cleanly
            pass

    return raw
