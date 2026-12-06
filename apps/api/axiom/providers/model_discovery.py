"""Dynamic model discovery, filtering, and short-TTL catalog caching without hardcoded free lists."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

from axiom.providers.base import AIProvider
from axiom.providers.contracts import DiscoveredModel, ProviderId


@dataclass(slots=True)
class ModelFilter:
    free_only: bool = False
    paid_only: bool = False
    supports_vision: bool | None = None
    supports_json_schema: bool | None = None
    min_context_window: int | None = None
    truly_local_only: bool = False
    search: str | None = None


def filter_discovered_models(models: list[DiscoveredModel], flt: ModelFilter) -> list[DiscoveredModel]:
    """Filter discovered models dynamically using live metadata & pricing."""
    out: list[DiscoveredModel] = []
    q = (flt.search or "").strip().lower()

    for m in models:
        if flt.truly_local_only and not m.is_truly_local:
            continue
        if flt.free_only and m.pricing.is_free is not True:
            continue
        if flt.paid_only and m.pricing.pricing_status != "paid":
            continue
        if flt.supports_vision is True and not m.capabilities.supports_vision:
            continue
        if flt.supports_vision is False and m.capabilities.supports_vision:
            continue
        if flt.supports_json_schema is True and not m.capabilities.supports_json_schema:
            continue
        if flt.min_context_window is not None:
            ctx = m.capabilities.context_window or 0
            if ctx < flt.min_context_window:
                continue
        if q:
            haystack = f"{m.model_id} {m.display_name} {' '.join(m.tags)} {m.protocol}".lower()
            if q not in haystack:
                continue
        out.append(m)
    return out


class ModelCatalogCache:
    """Thread-safe short-TTL catalog cache keyed by (workspace_id, provider_id, base_url)."""

    def __init__(self, *, ttl_seconds: float = 120.0) -> None:
        self._ttl = max(5.0, ttl_seconds)
        self._lock = threading.Lock()
        self._entries: dict[tuple[str, ProviderId, str], tuple[float, list[DiscoveredModel]]] = {}

    def discover(
        self,
        *,
        workspace_id: str,
        provider_id: ProviderId,
        base_url: str,
        adapter: AIProvider,
        refresh: bool = False,
        flt: ModelFilter | None = None,
    ) -> list[DiscoveredModel]:
        key = (workspace_id, provider_id, base_url.rstrip("/"))
        now = time.monotonic()
        models: list[DiscoveredModel] | None = None

        if not refresh:
            with self._lock:
                cached = self._entries.get(key)
                if cached and (now - cached[0]) < self._ttl:
                    models = list(cached[1])

        if models is None:
            models = adapter.list_models(refresh=refresh)
            with self._lock:
                self._entries[key] = (now, list(models))

        return filter_discovered_models(models, flt) if flt else models

    def invalidate(self, *, workspace_id: str | None = None, provider_id: ProviderId | None = None) -> None:
        with self._lock:
            keys = [
                k
                for k in self._entries
                if (workspace_id is None or k[0] == workspace_id)
                and (provider_id is None or k[1] == provider_id)
            ]
            for k in keys:
                self._entries.pop(k, None)


_GLOBAL_CATALOG_CACHE = ModelCatalogCache()


def get_global_catalog_cache() -> ModelCatalogCache:
    return _GLOBAL_CATALOG_CACHE
