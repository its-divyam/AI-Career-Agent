"""In-process metrics: counters + latency histograms (Phase 4.5).

Zero dependencies — plain dicts guarded by a lock, rendered in Prometheus
text exposition format at GET /metrics. Single-process accurate; with
multiple workers each process reports its own slice (documented behavior).
"""

import threading
from collections import defaultdict

_lock = threading.Lock()

# (method, route, status) -> request count
_request_counts: dict[tuple[str, str, str], int] = defaultdict(int)
# route -> {count, sum_seconds, buckets: le -> count}
_latency: dict[str, dict] = defaultdict(
    lambda: {"count": 0, "sum": 0.0, "buckets": defaultdict(int)}
)

# Histogram bucket upper bounds, in seconds.
BUCKETS = (0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


def observe_request(method: str, route: str, status: int, duration_s: float) -> None:
    """Record one request. `route` should be the URL *pattern* (e.g. the
    route path), not the raw URL, to keep cardinality bounded."""
    with _lock:
        _request_counts[(method, route, str(status))] += 1
        entry = _latency[route]
        entry["count"] += 1
        entry["sum"] += duration_s
        for le in BUCKETS:
            if duration_s <= le:
                entry["buckets"][le] += 1
        entry["buckets"][float("inf")] += 1


def reset() -> None:
    """Test helper."""
    with _lock:
        _request_counts.clear()
        _latency.clear()


def render_prometheus() -> str:
    """Prometheus text exposition format (v0.0.4)."""
    lines = [
        "# HELP skillgraph_requests_total Total HTTP requests by method, route and status.",
        "# TYPE skillgraph_requests_total counter",
    ]
    with _lock:
        for (method, route, status), count in sorted(_request_counts.items()):
            lines.append(
                f'skillgraph_requests_total{{method="{method}",route="{route}",status="{status}"}} {count}'
            )
        lines += [
            "# HELP skillgraph_request_duration_seconds HTTP request latency by route.",
            "# TYPE skillgraph_request_duration_seconds histogram",
        ]
        for route in sorted(_latency):
            entry = _latency[route]
            for le in BUCKETS:
                lines.append(
                    f'skillgraph_request_duration_seconds_bucket{{route="{route}",le="{le}"}} '
                    f'{entry["buckets"][le]}'
                )
            lines.append(
                f'skillgraph_request_duration_seconds_bucket{{route="{route}",le="+Inf"}} '
                f'{entry["buckets"][float("inf")]}'
            )
            lines.append(
                f'skillgraph_request_duration_seconds_sum{{route="{route}"}} {entry["sum"]:.6f}'
            )
            lines.append(
                f'skillgraph_request_duration_seconds_count{{route="{route}"}} {entry["count"]}'
            )
    return "\n".join(lines) + "\n"
