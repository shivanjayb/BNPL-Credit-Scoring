"""In-process latency metrics for the admin dashboard.

Ring buffer of recent request latencies. Percentiles are computed on read,
which keeps the hot scoring path to O(1) appends. Business counters live in
the database (see store.py) so they survive restarts.
"""

from __future__ import annotations

import time
from collections import deque


class Metrics:
    def __init__(self, window: int = 10_000) -> None:
        self.started_at = time.time()
        self.latencies_ms: deque[float] = deque(maxlen=window)
        self.timestamps: deque[float] = deque(maxlen=window)

    def record(self, latency_ms: float) -> None:
        self.latencies_ms.append(latency_ms)
        self.timestamps.append(time.time())

    @staticmethod
    def _pct(sorted_vals: list[float], p: float) -> float:
        if not sorted_vals:
            return 0.0
        idx = min(len(sorted_vals) - 1, int(round(p / 100 * (len(sorted_vals) - 1))))
        return sorted_vals[idx]

    def latency_summary(self) -> dict:
        vals = sorted(self.latencies_ms)
        now = time.time()
        recent = sum(1 for t in self.timestamps if now - t <= 60)
        return {
            "uptime_seconds": round(now - self.started_at, 1),
            "sample_size": len(vals),
            "avg_ms": round(sum(vals) / len(vals), 2) if vals else 0.0,
            "p50_ms": round(self._pct(vals, 50), 2),
            "p95_ms": round(self._pct(vals, 95), 2),
            "p99_ms": round(self._pct(vals, 99), 2),
            "max_ms": round(vals[-1], 2) if vals else 0.0,
            "requests_per_second_1m": round(recent / 60, 2),
        }
