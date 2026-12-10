#!/usr/bin/env python3
"""Zero-network v0.2.0 matching benchmark: batch vs incremental (T11).

Times the matching-engine app in-process (FastAPI TestClient, no sockets):
a full batch ``POST /match`` rebuild over synthetic customer shards vs
``POST /match/incremental`` scoring one new record against the existing
set. Deterministic synthetic data, no LLM calls, no network.

    python3 scripts/bench_v020.py --output docs/runs/20261210-incremental-match-bench.json

Exit 0 only when both paths answer status=ok and the incremental path
reports exactly the expected affected cluster.
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "matching-engine"))
sys.path.insert(0, str(ROOT))


def _records(count: int) -> list[dict[str, Any]]:
    return [
        {
            "fragment_id": f"rec-{i:04d}",
            "entity_type": "user",
            "name": f"Customer Number {i}",
            "email": f"customer{i}@example.com",
            "phone": f"090{i:07d}",
            "address": f"{i} Synthetic Street",
            "order_id": f"order-{i}",
        }
        for i in range(count)
    ]


def _percentiles(samples_ms: list[float]) -> dict[str, float]:
    ordered = sorted(samples_ms)
    p50 = statistics.median(ordered)
    p95 = ordered[min(len(ordered) - 1, int(0.95 * len(ordered)))]
    return {
        "p50_ms": round(p50, 3),
        "p95_ms": round(p95, 3),
        "runs_ms": [round(x, 3) for x in samples_ms],
    }


def _git_sha() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:  # noqa: BLE001 - a missing sha is a logged unknown, not a crash
        return "unknown"


def bench_incremental_vs_batch(
    records: int = 300, batch_runs: int = 3, incremental_runs: int = 20
) -> dict[str, Any]:
    from fastapi.testclient import TestClient
    from main import app

    existing = _records(records)
    new_record = {
        "fragment_id": "rec-new-0001",
        "entity_type": "user",
        "name": "Customer Number 7",
        "email": "customer7@example.com",
        "phone": "0909999999",
        "address": "7 Synthetic Street",
        "order_id": "order-new",
    }
    payload_common = {
        "policy_version": "pol-2026-10-27-v1",
        "blocking": ["email", "phone", "order_id"],
        "threshold": 0.9,
        "work_id": "bench-v020",
    }

    with TestClient(app) as client:
        health = client.get("/health").json()

        batch_ms: list[float] = []
        batch_clusters = batch_pairs = 0
        for _ in range(batch_runs):
            started = time.perf_counter()
            response = client.post(
                "/match",
                json={**payload_common, "fragments": [*existing, new_record]},
                timeout=300,
            )
            batch_ms.append((time.perf_counter() - started) * 1000)
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["status"] == "ok", body
            batch_clusters = len(body["clusters"])
            batch_pairs = len(body["pairs"])

        incremental_ms: list[float] = []
        affected = 0
        candidates = 0
        for _ in range(incremental_runs):
            started = time.perf_counter()
            response = client.post(
                "/match/incremental",
                json={
                    **payload_common,
                    "new_fragments": [new_record],
                    "existing_fragments": existing,
                },
                timeout=60,
            )
            incremental_ms.append((time.perf_counter() - started) * 1000)
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["status"] == "ok", body
            affected = len(body["affected_clusters"])
            candidates = body["candidates_considered"]
            members = body["affected_clusters"][0]["member_ids"] if affected else []
            assert "rec-new-0001" in members and "rec-0007" in members, body

    generated_at = datetime.now(UTC).isoformat()
    return {
        "benchmark": "match_incremental_vs_batch",
        "harness": "scripts/bench_v020.py",
        "date_utc": generated_at,
        "git_sha": _git_sha(),
        "model_id": "none (deterministic matching, zero LLM calls)",
        "generated_at": generated_at,
        "records": records,
        "splink_version": health.get("splink_version"),
        "duckdb_version": health.get("duckdb_version"),
        "batch": {
            **_percentiles(batch_ms),
            "runs": batch_runs,
            "clusters": batch_clusters,
            "pairs": batch_pairs,
        },
        "incremental": {
            **_percentiles(incremental_ms),
            "runs": incremental_runs,
            "affected_clusters": affected,
            "candidates_considered": candidates,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=int, default=300)
    parser.add_argument("--batch-runs", type=int, default=3)
    parser.add_argument("--incremental-runs", type=int, default=20)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    result = bench_incremental_vs_batch(args.records, args.batch_runs, args.incremental_runs)
    rendered = json.dumps(result, indent=2, ensure_ascii=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
