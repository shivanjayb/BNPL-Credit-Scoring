"""Async load test for the /score endpoint.

Measures end-to-end HTTP latency (client-observed), reports avg/p50/p95/p99
and throughput. Mix of repeat customers (cache hits) and new phones.

Every request is saved as a decision, so run the API with a throwaway
BNPL_DB_PATH while benchmarking.

Usage: python benchmarks/loadtest.py [--requests 2000] [--concurrency 20]
"""

from __future__ import annotations

import argparse
import asyncio
import os
import random
import time

import httpx

BASE = "http://127.0.0.1:8000"


async def worker(client: httpx.AsyncClient, phones: list[str],
                 n: int, latencies: list[float], errors: list[str]) -> None:
    for _ in range(n):
        payload = {
            "phone_number": random.choice(phones),
            "purchase_amount": round(random.uniform(100, 15000), 2),
        }
        t0 = time.perf_counter()
        try:
            r = await client.post(f"{BASE}/score", json=payload)
            r.raise_for_status()
            latencies.append((time.perf_counter() - t0) * 1000)
        except Exception as e:  # noqa: BLE001
            errors.append(str(e))


def pct(vals: list[float], p: float) -> float:
    return vals[min(len(vals) - 1, int(round(p / 100 * (len(vals) - 1))))]


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--requests", type=int, default=2000)
    ap.add_argument("--concurrency", type=int, default=20)
    args = ap.parse_args()

    # 500 distinct customers -> heavy repeat traffic, realistic cache hits
    phones = [f"9{random.randint(100000000, 999999999)}" for _ in range(500)]
    latencies: list[float] = []
    errors: list[str] = []
    per_worker = args.requests // args.concurrency

    limits = httpx.Limits(max_connections=args.concurrency,
                          max_keepalive_connections=args.concurrency)
    async with httpx.AsyncClient(limits=limits, timeout=10.0,
                                 headers={"X-API-Key": os.environ.get("BNPL_API_KEY", "")}) as client:
        await client.post(f"{BASE}/score", json={  # warm-up
            "phone_number": phones[0], "purchase_amount": 500})
        t0 = time.perf_counter()
        await asyncio.gather(*[
            worker(client, phones, per_worker, latencies, errors)
            for _ in range(args.concurrency)
        ])
        wall = time.perf_counter() - t0

    latencies.sort()
    n = len(latencies)
    print(f"\n=== Load test: {n} requests, concurrency {args.concurrency} ===")
    print(f"errors        : {len(errors)}")
    print(f"throughput    : {n / wall:,.0f} req/s")
    print(f"avg latency   : {sum(latencies) / n:.2f} ms")
    print(f"p50 latency   : {pct(latencies, 50):.2f} ms")
    print(f"p95 latency   : {pct(latencies, 95):.2f} ms")
    print(f"p99 latency   : {pct(latencies, 99):.2f} ms")
    print(f"max latency   : {latencies[-1]:.2f} ms")
    target = pct(latencies, 99)
    print(f"\np99 target <100ms: {'PASS' if target < 100 else 'FAIL'}"
          f"  |  stretch <80ms: {'PASS' if target < 80 else 'FAIL'}")


if __name__ == "__main__":
    asyncio.run(main())
