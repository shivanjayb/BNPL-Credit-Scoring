"""In-process operational metrics for the admin dashboard.

Ring buffer of recent request latencies plus running counters. Percentiles
are computed on read, which keeps the hot scoring path to O(1) appends.
"""

from __future__ import annotations

import time
from collections import Counter, deque


class Metrics:
    def __init__(self, window: int = 10_000) -> None:
        self.started_at = time.time()
        self.latencies_ms: deque[float] = deque(maxlen=window)
        self.timestamps: deque[float] = deque(maxlen=window)
        self.total_requests = 0
        self.approved = 0
        self.declined = 0
        self.score_sum = 0
        self.limit_sum = 0.0
        self.limit_count = 0
        self.score_buckets: Counter[int] = Counter()   # bucketed by 50
        self.daily: Counter[str] = Counter()

    def record(self, latency_ms: float, approved: bool, score: int,
               limit: float) -> None:
        now = time.time()
        self.latencies_ms.append(latency_ms)
        self.timestamps.append(now)
        self.total_requests += 1
        self.approved += approved
        self.declined += not approved
        self.score_sum += score
        if limit > 0:
            self.limit_sum += limit
            self.limit_count += 1
        self.score_buckets[(score // 50) * 50] += 1
        self.daily[time.strftime("%Y-%m-%d", time.localtime(now))] += 1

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
            "sample_size": len(vals),
            "avg_ms": round(sum(vals) / len(vals), 2) if vals else 0.0,
            "p50_ms": round(self._pct(vals, 50), 2),
            "p95_ms": round(self._pct(vals, 95), 2),
            "p99_ms": round(self._pct(vals, 99), 2),
            "max_ms": round(vals[-1], 2) if vals else 0.0,
            "requests_per_second_1m": round(recent / 60, 2),
        }

    def summary(self) -> dict:
        total = self.total_requests
        return {
            "uptime_seconds": round(time.time() - self.started_at, 1),
            "total_requests": total,
            "approved": self.approved,
            "declined": self.declined,
            "approval_rate": round(self.approved / total, 4) if total else 0.0,
            "decline_rate": round(self.declined / total, 4) if total else 0.0,
            "avg_credit_score": round(self.score_sum / total, 1) if total else 0.0,
            "avg_credit_limit": (round(self.limit_sum / self.limit_count, 0)
                                 if self.limit_count else 0.0),
            "daily_traffic": [{"date": d, "requests": c}
                              for d, c in sorted(self.daily.items())],
        }

    def distribution(self) -> dict:
        buckets = [{"bucket": f"{b}-{b + 49}", "from": b, "count": c}
                   for b, c in sorted(self.score_buckets.items())]
        risk = {"high_risk_below_620": 0, "medium_620_719": 0,
                "low_720_789": 0, "prime_790_plus": 0}
        for b, c in self.score_buckets.items():
            if b < 620:
                risk["high_risk_below_620"] += c
            elif b < 720:
                risk["medium_620_719"] += c
            elif b < 790:
                risk["low_720_789"] += c
            else:
                risk["prime_790_plus"] += c
        return {"histogram": buckets, "risk_categories": risk,
                "approval": {"approved": self.approved, "declined": self.declined}}
