"""Lightweight in-memory rolling-window API latency and error-rate tracker.

Zero database writes per request. Excludes long-lived SSE stream endpoints so
open connections do not skew p50/p95 HTTP latency.
"""

from __future__ import annotations

import time
from collections import deque
from typing import Any

_MAX_SAMPLES = 2000
_samples: deque[tuple[float, float, int]] = deque(maxlen=_MAX_SAMPLES)


def record_api_request(duration_ms: float, status_code: int) -> None:
    """Record a single completed HTTP request."""
    _samples.append((time.monotonic(), max(0.0, float(duration_ms)), int(status_code)))


def clear_api_metrics() -> None:
    """Reset counters (used by tests)."""
    _samples.clear()


def _percentile(sorted_vals: list[float], pct: float) -> float | None:
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 2)
    idx = (len(sorted_vals) - 1) * (pct / 100.0)
    lo = int(idx)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = idx - lo
    val = sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac
    return round(val, 2)


def snapshot_api_metrics(*, window_seconds: int = 300) -> dict[str, Any]:
    """Return rolling-window request rate, latency percentiles, and error counts."""
    now = time.monotonic()
    cutoff = now - max(1, window_seconds)
    durations: list[float] = []
    err_4xx = 0
    err_5xx = 0
    for ts, dur, code in list(_samples):
        if ts < cutoff:
            continue
        durations.append(dur)
        if 400 <= code < 500:
            err_4xx += 1
        elif code >= 500:
            err_5xx += 1

    durations.sort()
    count = len(durations)
    rpm = round(count / (max(1, window_seconds) / 60.0), 2) if count else 0.0
    err_rate = round((err_5xx / count) * 100.0, 2) if count else 0.0
    return {
        "window_seconds": window_seconds,
        "request_count": count,
        "requests_per_min": rpm,
        "p50_ms": _percentile(durations, 50.0),
        "p95_ms": _percentile(durations, 95.0),
        "error_4xx": err_4xx,
        "error_5xx": err_5xx,
        "error_rate_percent": err_rate,
    }
