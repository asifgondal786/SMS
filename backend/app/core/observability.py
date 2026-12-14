"""In-process request metrics for operational visibility.

The registry is deliberately small and dependency-free. It is not a
replacement for Prometheus: an instance only reports requests it handled, the
latency reservoir is a bounded recent sample, and counters reset on restart.
Multi-instance deployments must aggregate per-instance snapshots themselves.
The response never includes headers, bodies, query strings, user ids or tenant
ids, so scraping it cannot leak school data.
"""

import threading
import time
from collections import deque
from datetime import datetime, timezone

from starlette.middleware.base import BaseHTTPMiddleware

METRICS_PATH = "/api/v1/system/metrics"
MAX_ROUTES = 200
LATENCY_SAMPLES = 2048
STATUS_CLASSES = ("2xx", "3xx", "4xx", "5xx")


def _percentile(sorted_values: list[float], ratio: float) -> float:
    if not sorted_values:
        return 0.0
    index = int(round(ratio * (len(sorted_values) - 1)))
    return round(sorted_values[index], 2)


def status_class(status_code: int) -> str:
    bucket = status_code // 100
    if bucket in (2, 3, 4, 5):
        return f"{bucket}xx"
    return "other"


class MetricsRegistry:
    """Lock-protected, bounded counters for one API process."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._started_at = time.time()
        self._in_flight = 0
        self._total = 0
        self._server_errors = 0
        self._latencies: deque[float] = deque(maxlen=LATENCY_SAMPLES)
        self._routes: dict[str, dict] = {}

    def request_started(self) -> None:
        with self._lock:
            self._in_flight += 1

    def request_finished(self, label: str, status_code: int, elapsed_ms: float) -> None:
        with self._lock:
            self._in_flight = max(self._in_flight - 1, 0)
            self._total += 1
            if status_code >= 500:
                self._server_errors += 1
            self._latencies.append(elapsed_ms)

            route = self._routes.get(label)
            if route is None:
                if len(self._routes) >= MAX_ROUTES:
                    label = "other"
                    route = self._routes.get(label)
                if route is None:
                    route = {
                        "route": label,
                        "count": 0,
                        "server_errors": 0,
                        "total_ms": 0.0,
                        "status_classes": {item: 0 for item in STATUS_CLASSES},
                    }
                    self._routes[label] = route
            route["count"] += 1
            route["total_ms"] += elapsed_ms
            if status_code >= 500:
                route["server_errors"] += 1
            bucket = status_class(status_code)
            if bucket in route["status_classes"]:
                route["status_classes"][bucket] += 1

    def snapshot(self) -> dict:
        with self._lock:
            latencies = sorted(self._latencies)
            routes = [
                {
                    "route": item["route"],
                    "count": item["count"],
                    "server_errors": item["server_errors"],
                    "avg_ms": round(item["total_ms"] / item["count"], 2)
                    if item["count"]
                    else 0.0,
                    "status_classes": dict(item["status_classes"]),
                }
                for item in self._routes.values()
            ]
            in_flight = self._in_flight
            total = self._total
            server_errors = self._server_errors
            started_at = self._started_at
        routes.sort(key=lambda item: item["count"], reverse=True)
        return {
            "service": "unified-school-api",
            "started_at": datetime.fromtimestamp(
                started_at, tz=timezone.utc
            ).isoformat(),
            "uptime_seconds": round(time.time() - started_at, 1),
            "requests": {
                "total": total,
                "in_flight": in_flight,
                "server_errors": server_errors,
            },
            "latency_ms": {
                "samples": len(latencies),
                "p50": _percentile(latencies, 0.50),
                "p95": _percentile(latencies, 0.95),
                "p99": _percentile(latencies, 0.99),
            },
            "routes": routes[:50],
            "limitations": [
                "Per-process counters reset when the API instance restarts",
                "Latency percentiles cover the most recent "
                f"{LATENCY_SAMPLES} requests in this process",
                "Multi-instance deployments must aggregate snapshots externally",
            ],
        }


metrics_registry = MetricsRegistry()


def metrics_snapshot() -> dict:
    return metrics_registry.snapshot()


class MetricsMiddleware(BaseHTTPMiddleware):
    """Record route-template metrics for every API request except the scrape."""

    def __init__(self, app, registry: MetricsRegistry | None = None):
        super().__init__(app)
        self.registry = registry or metrics_registry

    async def dispatch(self, request, call_next):
        if request.url.path == METRICS_PATH:
            return await call_next(request)

        self.registry.request_started()
        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            elapsed_ms = (time.perf_counter() - started) * 1000
            route = request.scope.get("route")
            path = getattr(route, "path", None) or "unmatched"
            self.registry.request_finished(
                f"{request.method} {path}", status_code, elapsed_ms
            )
