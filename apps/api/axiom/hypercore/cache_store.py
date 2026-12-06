"""Tenant-isolated multi-namespace content-addressed cache store with bounds and failure rejection."""

from __future__ import annotations

import json
import threading
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from axiom.hypercore.cache_keys import ALL_CACHE_NAMESPACES, CacheNamespace
from axiom.security.files import resolve_confined_path


class HyperCoreCacheStore:
    """Thread-safe disk + LRU memory cache separated by workspace_id and namespace."""

    def __init__(
        self,
        cache_root: Path,
        *,
        max_entries_per_namespace: int = 512,
        max_total_bytes: int = 128 * 1024 * 1024,
    ) -> None:
        self._root = cache_root / "hypercore"
        self._root.mkdir(parents=True, exist_ok=True)
        self._max_entries = max(8, max_entries_per_namespace)
        self._max_total_bytes = max(1024 * 1024, max_total_bytes)
        self._lock = threading.Lock()
        self._mem: dict[tuple[str, str], OrderedDict[str, dict[str, Any]]] = {}

    @staticmethod
    def _safe_tenant_segment(workspace_id: str) -> str:
        clean = "".join(c if c.isalnum() or c in "-_" else "_" for c in workspace_id.strip())
        if not clean:
            raise ValueError("Invalid workspace_id for cache path.")
        return clean

    def _entry_path(self, workspace_id: str, namespace: CacheNamespace, cache_key: str) -> Path:
        ws_seg = self._safe_tenant_segment(workspace_id)
        ns_dir = resolve_confined_path(self._root, f"{ws_seg}/{namespace}")
        ns_dir.mkdir(parents=True, exist_ok=True)
        return resolve_confined_path(ns_dir, f"{cache_key}.json")

    def get(
        self,
        *,
        workspace_id: str,
        namespace: CacheNamespace,
        cache_key: str,
    ) -> Any | None:
        bucket = (workspace_id.strip(), namespace)
        with self._lock:
            lru = self._mem.setdefault(bucket, OrderedDict())
            if cache_key in lru:
                envelope = lru[cache_key]
                lru.move_to_end(cache_key)
                if envelope.get("workspace_id") == workspace_id and envelope.get("status") == "ok":
                    return envelope.get("payload")

        path = self._entry_path(workspace_id, namespace, cache_key)
        if not path.exists():
            return None
        try:
            envelope = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None

        # Double-check tenant boundary & never return non-ok / failed entries
        if envelope.get("workspace_id") != workspace_id or envelope.get("status") != "ok":
            return None

        with self._lock:
            lru = self._mem.setdefault(bucket, OrderedDict())
            lru[cache_key] = envelope
            lru.move_to_end(cache_key)
            while len(lru) > self._max_entries:
                lru.popitem(last=False)
        return envelope.get("payload")

    def put(
        self,
        *,
        workspace_id: str,
        namespace: CacheNamespace,
        cache_key: str,
        payload: Any,
        status: str = "ok",
        metadata: dict[str, Any] | None = None,
    ) -> bool:
        """Persist successful payload only; failed/error results are strictly rejected."""
        if status != "ok" or payload is None:
            return False
        if isinstance(payload, dict) and (
            payload.get("error") or payload.get("status") in {"failed", "error", "degraded_provider_unavailable"}
        ):
            return False

        envelope = {
            "workspace_id": workspace_id,
            "namespace": namespace,
            "cache_key": cache_key,
            "status": "ok",
            "cached_at": datetime.now(timezone.utc).isoformat(),
            "metadata": metadata or {},
            "payload": payload,
        }
        serialized = json.dumps(envelope, sort_keys=True, default=str)
        if len(serialized.encode("utf-8")) > self._max_total_bytes:
            return False

        path = self._entry_path(workspace_id, namespace, cache_key)
        path.write_text(serialized, encoding="utf-8")

        bucket = (workspace_id.strip(), namespace)
        with self._lock:
            lru = self._mem.setdefault(bucket, OrderedDict())
            lru[cache_key] = envelope
            lru.move_to_end(cache_key)
            while len(lru) > self._max_entries:
                lru.popitem(last=False)
            self._enforce_disk_bounds_locked()
        return True

    def _enforce_disk_bounds_locked(self) -> None:
        files = sorted(
            (p for p in self._root.rglob("*.json") if p.is_file()),
            key=lambda p: p.stat().st_mtime,
        )
        total_bytes = sum(p.stat().st_size for p in files)
        idx = 0
        while total_bytes > self._max_total_bytes and idx < len(files):
            victim = files[idx]
            sz = victim.stat().st_size
            victim.unlink(missing_ok=True)
            total_bytes -= sz
            idx += 1

    def invalidate_key(
        self,
        *,
        workspace_id: str,
        namespace: CacheNamespace,
        cache_key: str,
    ) -> bool:
        removed = False
        bucket = (workspace_id.strip(), namespace)
        with self._lock:
            lru = self._mem.get(bucket)
            if lru and cache_key in lru:
                lru.pop(cache_key, None)
                removed = True
            path = self._entry_path(workspace_id, namespace, cache_key)
            if path.exists():
                path.unlink(missing_ok=True)
                removed = True
        return removed

    def invalidate_namespace(
        self,
        *,
        workspace_id: str,
        namespace: CacheNamespace | None = None,
    ) -> int:
        targets = (namespace,) if namespace else ALL_CACHE_NAMESPACES
        count = 0
        ws_seg = self._safe_tenant_segment(workspace_id)
        with self._lock:
            for ns in targets:
                bucket = (workspace_id.strip(), ns)
                lru = self._mem.pop(bucket, None)
                if lru:
                    count += len(lru)
                ns_dir = resolve_confined_path(self._root, f"{ws_seg}/{ns}")
                if ns_dir.exists():
                    for p in ns_dir.glob("*.json"):
                        p.unlink(missing_ok=True)
                        count += 1
        return count

    def stats(self, *, workspace_id: str | None = None) -> dict[str, Any]:
        with self._lock:
            mem_counts: dict[str, int] = {}
            disk_counts: dict[str, int] = {}
            disk_bytes = 0
            ws_filter = self._safe_tenant_segment(workspace_id) if workspace_id else None
            for (ws, ns), lru in self._mem.items():
                if workspace_id and ws != workspace_id:
                    continue
                mem_counts[ns] = mem_counts.get(ns, 0) + len(lru)
            search_root = (
                resolve_confined_path(self._root, ws_filter)
                if ws_filter
                else self._root
            )
            if search_root.exists():
                for p in search_root.rglob("*.json"):
                    if p.is_file():
                        ns_name = p.parent.name
                        disk_counts[ns_name] = disk_counts.get(ns_name, 0) + 1
                        disk_bytes += p.stat().st_size
            return {
                "memory_entries_by_namespace": mem_counts,
                "disk_entries_by_namespace": disk_counts,
                "disk_bytes": disk_bytes,
                "max_total_bytes": self._max_total_bytes,
            }
