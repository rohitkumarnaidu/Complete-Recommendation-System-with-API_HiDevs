#!/usr/bin/env python3
"""Simulate 10 concurrent users against the recommendation API and write a report.

By default the script boots a temporary seeded SQLite database and a local
single-worker Uvicorn process, runs a warm-cache phase and a cache-bypass
(``refresh=true``) phase, and writes ``load_test_report.md`` at the repo root.

Usage:
    python scripts/load_test.py
    python scripts/load_test.py --base-url http://localhost:8000 --users 10
    python scripts/load_test.py --requests-per-user 20 --report load_test_report.md
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import socket
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from data.database import DatabaseManager  # noqa: E402
from engine.evaluator import percentile  # noqa: E402
from scripts.seed_data import seed_database  # noqa: E402

DEFAULT_TARGET_MS = 200.0
COLD_START_USER_IDS = {8, 16, 24, 32, 39}
DEFAULT_API_KEY = "dev-api-key"


def warm_user_ids(limit: int = 35) -> list[int]:
    """Return deterministic warm learner IDs (non-cold-start users)."""
    ids = [uid for uid in range(1, 41) if uid not in COLD_START_USER_IDS]
    return ids[:limit]


@dataclass
class RequestSample:
    user_id: int
    status_code: int
    latency_ms: float
    cache_hit: bool = False
    error: str | None = None


@dataclass
class PhaseResult:
    name: str
    description: str
    concurrency: int
    requests_per_user: int
    limit: int
    refresh: bool
    wall_time_s: float
    samples: list[RequestSample] = field(default_factory=list)

    @property
    def total_requests(self) -> int:
        return len(self.samples)

    @property
    def errors(self) -> int:
        return sum(1 for sample in self.samples if sample.status_code != 200 or sample.error)

    @property
    def cache_hits(self) -> int:
        return sum(1 for sample in self.samples if sample.cache_hit)

    def summary(self, *, target_ms: float) -> dict[str, Any]:
        latencies = [sample.latency_ms for sample in self.samples]
        ordered = sorted(latencies)
        total = self.total_requests
        errors = self.errors
        p95 = percentile(latencies, 0.95)
        mean = sum(latencies) / total if total else 0.0
        status_counts: dict[str, int] = {}
        for sample in self.samples:
            key = str(sample.status_code)
            status_counts[key] = status_counts.get(key, 0) + 1
        return {
            "name": self.name,
            "description": self.description,
            "concurrency": self.concurrency,
            "requests_per_user": self.requests_per_user,
            "total_requests": total,
            "errors": errors,
            "error_rate": round(errors / total, 6) if total else 0.0,
            "cache_hits": self.cache_hits,
            "cache_hit_rate": round(self.cache_hits / total, 4) if total else 0.0,
            "throughput_rps": round(total / self.wall_time_s, 2) if self.wall_time_s > 0 else 0.0,
            "wall_time_s": round(self.wall_time_s, 4),
            "mean_ms": round(mean, 3),
            "p50_ms": round(percentile(latencies, 0.50), 3),
            "p95_ms": round(p95, 3),
            "p99_ms": round(percentile(latencies, 0.99), 3),
            "max_ms": round(max(ordered), 3) if ordered else 0.0,
            "min_ms": round(min(ordered), 3) if ordered else 0.0,
            "status_counts": status_counts,
            "meets_target": bool(total and errors == 0 and p95 < target_ms),
            "all_under_target": bool(total and errors == 0 and (not ordered or max(ordered) < target_ms)),
        }


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _spawn_server(
    *,
    db_path: Path,
    port: int,
    api_key: str,
    seed: int,
    startup_timeout: float = 30.0,
) -> tuple[subprocess.Popen[bytes], str]:
    """Seed a temporary SQLite DB and launch a local Uvicorn process."""
    db_url = f"sqlite:///{db_path}"
    manager = DatabaseManager(db_url)
    try:
        seed_database(manager, reset=True, seed=seed)
    finally:
        manager.dispose()

    env = os.environ.copy()
    env.update(
        {
            "DATABASE_URL": db_url,
            "AUTO_SEED": "false",
            "API_KEY": api_key,
            "LOG_LEVEL": "WARNING",
            "PYTHONPATH": str(PROJECT_ROOT)
            + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""),
        }
    )
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "api.app:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=PROJECT_ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base_url = f"http://127.0.0.1:{port}"
    deadline = time.perf_counter() + startup_timeout
    last_error: Exception | None = None
    while time.perf_counter() < deadline:
        if process.poll() is not None:
            raise RuntimeError(
                f"Uvicorn exited early with code {process.returncode} while starting load-test server"
            )
        try:
            response = httpx.get(f"{base_url}/health", timeout=1.0)
            if response.status_code == 200 and response.json().get("status") == "healthy":
                return process, base_url
        except Exception as exc:  # server not accepting connections yet
            last_error = exc
        time.sleep(0.15)
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
    raise RuntimeError(f"Load-test server did not become healthy: {last_error}")


def _stop_server(process: subprocess.Popen[bytes] | None) -> None:
    if process is None:
        return
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def _warm_user(
    client: httpx.Client,
    user_id: int,
    *,
    limit: int,
    refresh: bool,
    timeout: float,
) -> None:
    params: dict[str, Any] = {"limit": limit}
    if refresh:
        params["refresh"] = "true"
    response = client.get(f"/recommend/{user_id}", params=params, timeout=timeout)
    if response.status_code != 200:
        raise RuntimeError(
            f"Warm-up request for user {user_id} failed: HTTP {response.status_code} {response.text[:200]}"
        )


def run_phase(
    *,
    base_url: str,
    user_ids: list[int],
    requests_per_user: int,
    limit: int,
    refresh: bool,
    name: str,
    description: str,
    timeout: float,
) -> PhaseResult:
    """Run synchronized concurrent workers and return latency/error samples."""
    concurrency = len(user_ids)
    # Warm each worker's target user (and the URL route) before the timed burst.
    # Bypass-phase requests still skip the response cache via refresh=true.
    with httpx.Client(base_url=base_url, timeout=timeout) as warm_client:
        for user_id in user_ids:
            _warm_user(
                warm_client, user_id, limit=limit, refresh=False, timeout=timeout
            )

    barrier = threading.Barrier(concurrency)
    samples: list[RequestSample] = []
    samples_lock = threading.Lock()
    worker_errors: list[BaseException] = []

    def worker(user_id: int) -> None:
        local_samples: list[RequestSample] = []
        try:
            with httpx.Client(base_url=base_url, timeout=timeout) as client:
                barrier.wait(timeout=timeout)
                for _ in range(requests_per_user):
                    params: dict[str, Any] = {"limit": limit}
                    if refresh:
                        params["refresh"] = "true"
                    started = time.perf_counter()
                    status_code = 0
                    cache_hit = False
                    error: str | None = None
                    try:
                        response = client.get(
                            f"/recommend/{user_id}", params=params, timeout=timeout
                        )
                        latency_ms = (time.perf_counter() - started) * 1000.0
                        status_code = response.status_code
                        if status_code == 200:
                            payload = response.json()
                            cache_hit = bool(payload.get("cache_hit"))
                            if not payload.get("recommendations"):
                                error = "empty recommendations payload"
                        else:
                            error = response.text[:160]
                    except Exception as exc:
                        latency_ms = (time.perf_counter() - started) * 1000.0
                        error = f"{type(exc).__name__}: {exc}"
                    local_samples.append(
                        RequestSample(
                            user_id=user_id,
                            status_code=status_code,
                            latency_ms=latency_ms,
                            cache_hit=cache_hit,
                            error=error,
                        )
                    )
        except BaseException as exc:  # pragma: no cover - barrier/timeouts
            worker_errors.append(exc)
        finally:
            with samples_lock:
                samples.extend(local_samples)

    threads = [
        threading.Thread(target=worker, args=(user_id,), name=f"load-user-{user_id}", daemon=True)
        for user_id in user_ids
    ]
    started = time.perf_counter()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=timeout + requests_per_user * timeout)
    wall_time_s = time.perf_counter() - started
    if worker_errors:
        raise RuntimeError(f"Worker failure during {name}: {worker_errors[0]}")
    if len(samples) != concurrency * requests_per_user:
        raise RuntimeError(
            f"Expected {concurrency * requests_per_user} samples in {name}, got {len(samples)}"
        )
    return PhaseResult(
        name=name,
        description=description,
        concurrency=concurrency,
        requests_per_user=requests_per_user,
        limit=limit,
        refresh=refresh,
        wall_time_s=wall_time_s,
        samples=samples,
    )


def fetch_server_metrics(base_url: str, timeout: float) -> dict[str, Any]:
    try:
        response = httpx.get(f"{base_url}/metrics", timeout=timeout)
        if response.status_code == 200:
            payload = response.json()
            return {
                "requests": payload.get("requests", {}),
                "latency_ms": payload.get("latency_ms", {}),
                "engine": payload.get("engine", {}),
                "application": payload.get("application", {}),
            }
    except Exception:
        pass
    return {}


def _row(label: str, payload: dict[str, Any], target_ms: float) -> str:
    verdict = "PASS" if payload["meets_target"] else "FAIL"
    return (
        f"| {label} | {payload['concurrency']} | {payload['total_requests']} | "
        f"{payload['errors']} | {payload['throughput_rps']:.2f} | "
        f"{payload['mean_ms']:.2f} | {payload['p50_ms']:.2f} | {payload['p95_ms']:.2f} | "
        f"{payload['p99_ms']:.2f} | {payload['max_ms']:.2f} | {verdict} |"
    )


def render_report(
    *,
    warm: dict[str, Any],
    bypass: dict[str, Any] | None,
    server_metrics: dict[str, Any],
    config: dict[str, Any],
    acceptance: dict[str, Any],
) -> str:
    target_ms = float(config["target_ms"])
    lines: list[str] = [
        "# SkillForge Recommendation System — Load Test Report",
        "",
        "Generated by `python scripts/load_test.py` to validate the assignment performance "
        "criterion: **10 concurrent users** with recommendation response times **under 200 ms**.",
        "",
        "## Objective & Method",
        "",
        f"- **Generated at (UTC)**: {config['generated_at']}",
        f"- **Target endpoint**: `GET /recommend/{{user_id}}?limit={config['limit']}` "
        "(assignment-compatible recommendation API). The cache-bypass phase adds `refresh=true`.",
        f"- **Concurrency**: {config['users']} simulated concurrent users "
        f"(warm learner IDs `{config['user_ids']}`).",
        f"- **Warm-cache workload**: {config['requests_per_user']} sequential requests per user "
        f"({config['users'] * config['requests_per_user']} total) after a warm-up call per user.",
    ]
    if bypass is not None and config.get("bypass_requests_per_user", 0) > 0:
        lines.append(
            f"- **Cache-bypass workload**: {config['bypass_requests_per_user']} requests per user "
            f"({config['users'] * config['bypass_requests_per_user']} total) with `refresh=true` "
            "so every request runs the full recommendation pipeline."
        )
    lines.extend(
        [
            "- **Client**: one keep-alive `httpx` client per worker, synchronized with a barrier so all "
            "users start together. Latency is client-side wall clock measured with `time.perf_counter()` "
            "around each HTTP call; percentiles use linear interpolation.",
            f"- **Environment**: Python {config['python_version']}, httpx {config['httpx_version']}, "
            f"Uvicorn single worker, SQLite seeded dataset (40 users, 44 content items, 14 skills). "
            f"Server mode: {config['server_mode']}.",
            f"- **Pass criterion**: 0 HTTP errors and P95 latency < {target_ms:.0f} ms in each phase. "
            "Mean, P50, P95, P99, max and cache hit counts are reported for transparency.",
            "",
            "## Results",
            "",
            f"| Phase | Users | Requests | Errors | Throughput (req/s) | Mean (ms) | P50 (ms) | P95 (ms) | P99 (ms) | Max (ms) | Target (<{target_ms:.0f} ms) |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
            _row("Warm cache (steady state)", warm, target_ms),
        ]
    )
    if bypass is not None:
        lines.append(_row("Cache bypass (`refresh=true`)", bypass, target_ms))
    lines.extend(
        [
            "",
            "### Cache Behaviour",
            "",
            "| Phase | Requests | Cache Hits | Cache Hit Rate | All Requests Under Target |",
            "|---|---:|---:|---:|---|",
            f"| Warm cache (steady state) | {warm['total_requests']} | {warm['cache_hits']} | "
            f"{warm['cache_hit_rate']:.2%} | {'yes' if warm['all_under_target'] else 'no'} |",
        ]
    )
    if bypass is not None:
        lines.append(
            f"| Cache bypass (`refresh=true`) | {bypass['total_requests']} | {bypass['cache_hits']} | "
            f"{bypass['cache_hit_rate']:.2%} | {'yes' if bypass['all_under_target'] else 'no'} |"
        )
    lines.append("")

    if server_metrics:
        req = server_metrics.get("requests", {})
        lat = server_metrics.get("latency_ms", {})
        eng = server_metrics.get("engine", {})
        cache = eng.get("cache", {})
        lines.extend(
            [
                "### Server-Side Metrics Snapshot",
                "",
                "Captured from `GET /metrics` after both load phases (includes warm-up and health calls).",
                "",
                "| Metric | Value |",
                "|---|---:|",
                f"| Observed requests | {req.get('total', 0)} |",
                f"| Observed errors | {req.get('errors', 0)} |",
                f"| Observed error rate | {req.get('error_rate', 0):.4%} |",
                f"| Server latency mean (ms) | {lat.get('mean_ms', 0):.2f} |",
                f"| Server latency P95 (ms) | {lat.get('p95_ms', 0):.2f} |",
                f"| Server latency P99 (ms) | {lat.get('p99_ms', 0):.2f} |",
                f"| Server latency max (ms) | {lat.get('max_ms', 0):.2f} |",
                f"| Recommendations served | {eng.get('recommendations_served', 0)} |",
                f"| Cache entries | {cache.get('size', 0)} |",
                f"| Cache hit rate | {cache.get('hit_rate', 0):.2%} |",
                "",
            ]
        )

    def mark(ok: bool) -> str:
        return "x" if ok else " "

    lines.extend(
        [
            "## Assignment Acceptance Criteria",
            "",
            f"- [{mark(acceptance['concurrent_users_ok'])}] Simulated 10 concurrent users "
            f"({config['users']} configured).",
            f"- [{mark(acceptance['warm_p95_ok'])}] Warm-cache recommendation P95 < "
            f"{target_ms:.0f} ms (observed {warm['p95_ms']:.2f} ms).",
            f"- [{mark(acceptance['warm_errors_ok'])}] Zero HTTP errors during warm-cache load "
            f"(observed {warm['errors']}).",
        ]
    )
    if bypass is not None:
        lines.extend(
            [
                f"- [{mark(acceptance['bypass_p95_ok'])}] Cache-bypass recommendation P95 < "
                f"{target_ms:.0f} ms (observed {bypass['p95_ms']:.2f} ms).",
                f"- [{mark(acceptance['bypass_errors_ok'])}] Zero HTTP errors during cache-bypass load "
                f"(observed {bypass['errors']}).",
            ]
        )
    lines.extend(
        [
            f"- **Overall**: {'PASS' if acceptance['passed'] else 'FAIL'}",
            "",
            "## Reproduce",
            "",
            "```bash",
            "# Self-contained: seeds a temporary SQLite DB, starts Uvicorn, runs both phases",
            "python scripts/load_test.py",
            "",
            "# Or point at an already-running seeded server",
            "python scripts/load_test.py --base-url http://localhost:8000",
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the concurrent recommendation load test")
    parser.add_argument("--base-url", default=None, help="Existing server URL; omit to spawn a temporary Uvicorn server")
    parser.add_argument("--users", type=int, default=10, help="Number of concurrent simulated users (default: 10)")
    parser.add_argument(
        "--requests-per-user", type=int, default=10, help="Warm-cache requests per simulated user (default: 10)"
    )
    parser.add_argument(
        "--bypass-requests-per-user",
        type=int,
        default=5,
        help="Cache-bypass requests per simulated user (default: 5; 0 disables)",
    )
    parser.add_argument("--limit", type=int, default=5, help="Recommendation limit per request (default: 5)")
    parser.add_argument("--timeout", type=float, default=15.0, help="Per-request HTTP timeout in seconds")
    parser.add_argument("--target-ms", type=float, default=DEFAULT_TARGET_MS, help="P95 target in ms")
    parser.add_argument("--seed", type=int, default=42, help="Seed for the temporary database")
    parser.add_argument("--report", default=str(PROJECT_ROOT / "load_test_report.md"), help="Markdown report path")
    parser.add_argument("--json-output", default=None, help="Optional path for raw JSON summary")
    args = parser.parse_args(argv)

    if args.users < 1:
        parser.error("--users must be >= 1")
    if args.requests_per_user < 1:
        parser.error("--requests-per-user must be >= 1")
    if args.bypass_requests_per_user < 0:
        parser.error("--bypass-requests-per-user must be >= 0")
    if not 1 <= args.limit <= 50:
        parser.error("--limit must be between 1 and 50")
    if args.users > len(warm_user_ids()):
        parser.error(f"--users cannot exceed the {len(warm_user_ids())} warm learners in the seed dataset")
    target_ms = float(args.target_ms)

    process: subprocess.Popen[bytes] | None = None
    temp_dir: tempfile.TemporaryDirectory[str] | None = None
    server_mode = "external server"
    base_url = args.base_url.rstrip("/") if args.base_url else None
    try:
        if base_url is None:
            temp_dir = tempfile.TemporaryDirectory(prefix="skillforge_load_")
            port = _free_port()
            process, base_url = _spawn_server(
                db_path=Path(temp_dir.name) / "load_test.db",
                port=port,
                api_key=os.getenv("API_KEY", DEFAULT_API_KEY),
                seed=args.seed,
            )
            server_mode = "temporary local Uvicorn spawned by script on an ephemeral port"
        else:
            health = httpx.get(f"{base_url}/health", timeout=args.timeout)
            health.raise_for_status()
            if health.json().get("status") != "healthy":
                raise RuntimeError(f"Server health check failed: {health.text}")

        user_ids = warm_user_ids(args.users)
        warm_phase = run_phase(
            base_url=base_url,
            user_ids=user_ids,
            requests_per_user=args.requests_per_user,
            limit=args.limit,
            refresh=False,
            name="warm",
            description="steady-state cache hits",
            timeout=args.timeout,
        )
        warm_summary = warm_phase.summary(target_ms=target_ms)

        bypass_phase: PhaseResult | None = None
        if args.bypass_requests_per_user > 0:
            bypass_phase = run_phase(
                base_url=base_url,
                user_ids=user_ids,
                requests_per_user=args.bypass_requests_per_user,
                limit=args.limit,
                refresh=True,
                name="bypass",
                description="full pipeline per request (refresh=true)",
                timeout=args.timeout,
            )
        bypass_summary = (
            bypass_phase.summary(target_ms=target_ms) if bypass_phase is not None else None
        )
        server_metrics = fetch_server_metrics(base_url, args.timeout)

        acceptance = {
            "concurrent_users_ok": args.users >= 10,
            "warm_p95_ok": warm_summary["p95_ms"] < target_ms,
            "warm_errors_ok": warm_summary["errors"] == 0,
            "bypass_p95_ok": bool(bypass_summary and bypass_summary["p95_ms"] < target_ms),
            "bypass_errors_ok": bool(bypass_summary and bypass_summary["errors"] == 0),
        }
        acceptance["passed"] = bool(
            acceptance["concurrent_users_ok"]
            and acceptance["warm_p95_ok"]
            and acceptance["warm_errors_ok"]
            and (bypass_summary is None or (acceptance["bypass_p95_ok"] and acceptance["bypass_errors_ok"]))
        )

        config = {
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
            "base_url": base_url,
            "server_mode": server_mode,
            "users": args.users,
            "user_ids": user_ids,
            "requests_per_user": args.requests_per_user,
            "bypass_requests_per_user": args.bypass_requests_per_user,
            "limit": args.limit,
            "target_ms": target_ms,
            "seed": args.seed,
            "python_version": platform.python_version(),
            "httpx_version": httpx.__version__,
        }
        report = render_report(
            warm=warm_summary,
            bypass=bypass_summary,
            server_metrics=server_metrics,
            config=config,
            acceptance=acceptance,
        )
        report_path = Path(args.report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(report, encoding="utf-8")

        summary = {
            "config": config,
            "warm": warm_summary,
            "bypass": bypass_summary,
            "server_metrics": server_metrics,
            "acceptance": acceptance,
        }
        if args.json_output:
            json_path = Path(args.json_output)
            json_path.parent.mkdir(parents=True, exist_ok=True)
            json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

        print(f"Load test report written to {report_path}")
        print(f"Simulated concurrent users: {args.users}")
        print(
            f"Warm cache: {warm_summary['total_requests']} requests, {warm_summary['errors']} errors, "
            f"P50={warm_summary['p50_ms']:.2f} ms, P95={warm_summary['p95_ms']:.2f} ms, "
            f"max={warm_summary['max_ms']:.2f} ms, cache_hit_rate={warm_summary['cache_hit_rate']:.2%} "
            f"-> {'PASS' if warm_summary['meets_target'] else 'FAIL'}"
        )
        if bypass_summary is not None:
            print(
                f"Cache bypass: {bypass_summary['total_requests']} requests, {bypass_summary['errors']} errors, "
                f"P50={bypass_summary['p50_ms']:.2f} ms, P95={bypass_summary['p95_ms']:.2f} ms, "
                f"max={bypass_summary['max_ms']:.2f} ms -> "
                f"{'PASS' if bypass_summary['meets_target'] else 'FAIL'}"
            )
        print(f"Overall: {'PASS' if acceptance['passed'] else 'FAIL'}")
        return 0 if acceptance["passed"] else 1
    finally:
        _stop_server(process)
        if temp_dir is not None:
            temp_dir.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
