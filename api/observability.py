"""Request metrics, tracing helpers and structured logging support."""

from __future__ import annotations

import threading
import time
import uuid
from collections import Counter, defaultdict
from collections.abc import Sequence
from typing import Any

from engine.evaluator import latency_summary


def new_trace_id() -> str:
    return uuid.uuid4().hex


def new_request_id() -> str:
    return uuid.uuid4().hex[:16]


class MetricsCollector:
    """Thread-safe in-process request metrics for the ``/api/v1/metrics`` endpoint."""

    def __init__(self, *, max_samples: int = 5000) -> None:
        self._lock = threading.RLock()
        self._started_monotonic = time.monotonic()
        self._started_wall = time.time()
        self._max_samples = max_samples
        self._latencies: list[float] = []
        self._total_requests = 0
        self._status_classes: Counter[str] = Counter()
        self._status_codes: Counter[str] = Counter()
        self._methods: Counter[str] = Counter()
        self._endpoints: dict[str, dict[str, float]] = defaultdict(
            lambda: {"count": 0, "errors": 0, "total_ms": 0.0, "max_ms": 0.0}
        )
        self._error_count = 0
        self._unmatched_404_total = 0

    def record(
        self,
        *,
        method: str,
        route: str,
        status_code: int,
        duration_ms: float,
        unmatched: bool = False,
    ) -> None:
        duration_ms = max(0.0, float(duration_ms))
        if unmatched:
            # Unknown-route 404 probes (e.g. /v1/models) are tracked apart from
            # registered API traffic so they do not distort error rate/latency.
            with self._lock:
                if status_code == 404:
                    self._unmatched_404_total += 1
                return
        endpoint = f"{method.upper()} {route}"
        status_class = f"{status_code // 100}xx"
        with self._lock:
            self._total_requests += 1
            self._status_classes[status_class] += 1
            self._status_codes[str(status_code)] += 1
            self._methods[method.upper()] += 1
            if status_code >= 400:
                self._error_count += 1
            bucket = self._endpoints[endpoint]
            bucket["count"] += 1
            bucket["total_ms"] += duration_ms
            bucket["max_ms"] = max(bucket["max_ms"], duration_ms)
            if status_code >= 500:
                bucket["errors"] += 1
            elif status_code >= 400:
                bucket["errors"] += 1
            self._latencies.append(duration_ms)
            if len(self._latencies) > self._max_samples:
                self._latencies = self._latencies[-self._max_samples :]

    def reset(self) -> None:
        with self._lock:
            self._started_monotonic = time.monotonic()
            self._started_wall = time.time()
            self._latencies.clear()
            self._total_requests = 0
            self._status_classes.clear()
            self._status_codes.clear()
            self._methods.clear()
            self._endpoints.clear()
            self._error_count = 0
            self._unmatched_404_total = 0

    def snapshot(self, *, extra: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._lock:
            uptime = max(0.0, time.monotonic() - self._started_monotonic)
            latencies = list(self._latencies)
            total = self._total_requests
            endpoints = {
                name: {
                    "count": int(values["count"]),
                    "errors": int(values["errors"]),
                    "avg_ms": round(values["total_ms"] / values["count"], 3) if values["count"] else 0.0,
                    "max_ms": round(values["max_ms"], 3),
                }
                for name, values in sorted(self._endpoints.items())
            }
            snapshot: dict[str, Any] = {
                "uptime_seconds": round(uptime, 3),
                "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self._started_wall)),
                "snapshot_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "unmatched_404_total": self._unmatched_404_total,
                "requests": {
                    "total": total,
                    "errors": self._error_count,
                    "error_rate": round(self._error_count / total, 4) if total else 0.0,
                    "requests_per_minute": round(total / (uptime / 60.0), 2) if uptime > 0 else 0.0,
                    "by_status_class": dict(sorted(self._status_classes.items())),
                    "by_status_code": dict(sorted(self._status_codes.items())),
                    "by_method": dict(sorted(self._methods.items())),
                },
                "latency_ms": latency_summary(latencies),
                "endpoints": endpoints,
            }
        if extra:
            snapshot.update(extra)
        return snapshot


def format_request_log(
    *,
    request_id: str,
    trace_id: str,
    method: str,
    path: str,
    route: str,
    status_code: int,
    duration_ms: float,
    client: str | None = None,
) -> str:
    import json

    return json.dumps(
        {
            "event": "http_request",
            "request_id": request_id,
            "trace_id": trace_id,
            "method": method,
            "path": path,
            "route": route,
            "status_code": status_code,
            "duration_ms": round(duration_ms, 3),
            "client": client,
        },
        separators=(",", ":"),
    )
