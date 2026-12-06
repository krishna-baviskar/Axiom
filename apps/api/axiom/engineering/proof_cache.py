"""Thread-safe deterministic hash-keyed cache for engineering proofs and calculations."""

from __future__ import annotations

import hashlib
import json
import threading
from typing import Any

from axiom.engineering.engineering_models import EngineeringValidationReport


def compute_engineering_cache_key(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ProofResultCache:
    """In-memory deterministic cache keyed by normalized requirement & rule-version fingerprint."""

    def __init__(self, max_entries: int = 128) -> None:
        self._lock = threading.Lock()
        self._max_entries = max(8, max_entries)
        self._store: dict[str, EngineeringValidationReport] = {}

    def get(self, cache_key: str) -> EngineeringValidationReport | None:
        with self._lock:
            return self._store.get(cache_key)

    def put(self, cache_key: str, report: EngineeringValidationReport) -> None:
        with self._lock:
            if len(self._store) >= self._max_entries:
                oldest_key = next(iter(self._store))
                self._store.pop(oldest_key, None)
            self._store[cache_key] = report
