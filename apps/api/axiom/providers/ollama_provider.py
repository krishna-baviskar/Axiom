"""Compatibility alias module exposing OllamaLocalProvider cleanly as OllamaProvider."""

from __future__ import annotations

from axiom.providers.ollama_local_provider import OllamaLocalProvider


class OllamaProvider(OllamaLocalProvider):
    """Legacy import alias for local Ollama structured extraction provider."""

    provider_name = "ollama_local"


__all__ = ["OllamaProvider", "OllamaLocalProvider"]
