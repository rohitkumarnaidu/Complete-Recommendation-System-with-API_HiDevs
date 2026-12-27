"""Small thread-safe in-memory TTL + LRU cache.

The recommendation engine uses this for response caching. The implementation
has no third-party dependencies and is safe for FastAPI's worker thread pool.
"""

from __future__ import annotations

import copy
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any

_MISSING = object()


@dataclass
class _Entry:
    value: Any
    created_at: float
    expires_at: float


class TTLCache:
    """Bounded cache with per-entry time-to-live and LRU eviction."""

    def __init__(self, *, maxsize: int = 1024, default_ttl: float = 300.0) -> None:
        if maxsize <= 0:
            raise ValueError("maxsize must be positive")
        if default_ttl < 0:
            raise ValueError("default_ttl must be non-negative")
        self.maxsize = maxsize
        self.default_ttl = float(default_ttl)
        self._data: OrderedDict[str, _Entry] = OrderedDict()
        self._lock = threading.RLock()
        self._hits = 0
        self._misses = 0
        self._evictions = 0
        self._expirations = 0
        self._invalidations = 0

    def _purge_expired_unlocked(self, now: float) -> None:
        expired_keys = [key for key, entry in self._data.items() if entry.expires_at <= now]
        for key in expired_keys:
            del self._data[key]
            self._expirations += 1

    def get(self, key: str, default: Any = None) -> Any:
        """Return a deep copy of the cached value or ``default`` on miss."""
        now = time.monotonic()
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                self._misses += 1
                return default
            if entry.expires_at <= now:
                del self._data[key]
                self._expirations += 1
                self._misses += 1
                return default
            self._data.move_to_end(key)
            self._hits += 1
            return copy.deepcopy(entry.value)

    def set(self, key: str, value: Any, *, ttl: float | None = None) -> None:
        now = time.monotonic()
        lifetime = self.default_ttl if ttl is None else float(ttl)
        with self._lock:
            self._purge_expired_unlocked(now)
            if key in self._data:
                del self._data[key]
            elif len(self._data) >= self.maxsize:
                self._data.popitem(last=False)
                self._evictions += 1
            self._data[key] = _Entry(
                value=copy.deepcopy(value),
                created_at=now,
                expires_at=now + lifetime,
            )

    def delete(self, key: str) -> bool:
        with self._lock:
            return self._data.pop(key, None) is not None

    def invalidate_prefix(self, prefix: str) -> int:
        """Remove all keys starting with ``prefix`` and return the count."""
        with self._lock:
            keys = [key for key in self._data if key.startswith(prefix)]
            for key in keys:
                del self._data[key]
                self._invalidations += 1
            return len(keys)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()

    def stats(self) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            self._purge_expired_unlocked(now)
            total = self._hits + self._misses
            return {
                "backend": "in-memory-ttl-lru",
                "size": len(self._data),
                "maxsize": self.maxsize,
                "default_ttl_seconds": self.default_ttl,
                "hits": self._hits,
                "misses": self._misses,
                "hit_rate": round(self._hits / total, 4) if total else 0.0,
                "evictions": self._evictions,
                "expirations": self._expirations,
                "invalidations": self._invalidations,
            }
