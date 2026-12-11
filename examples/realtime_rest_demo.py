#!/usr/bin/env python3
"""Real-time REST loop against a running mosaic-api (v0.2.1+).

Walkthrough (all synchronous, per-step latency printed):
  1. Clean verified event  -> POST /ingest/event publishes a golden
     -> GET /downstream/otp returns answer=golden with lineage.
  2. Conflicting phone event -> POST /ingest/event escalates `phone`
     -> GET /downstream/otp returns no_trusted_value (FIELD_WITHHELD),
     while the clean email attribute stays in the golden.
  3. Human steward approval -> POST /steward/{id}/approve
     -> GET /downstream/otp flips back to golden.
  4. GET /explain/{decision_id} prints the derivation proof.

Prerequisites: the local stack is running (trust-engine, matching-engine,
mosaic-api). With MOSAIC_API_TOKEN configured, pass --token.
Exit code is non-zero on the first failed expectation.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Any

import httpx


def _call(
    client: httpx.Client, method: str, path: str, **kwargs: Any
) -> tuple[dict[str, Any], float]:
    started = time.perf_counter()
    response = client.request(method, path, **kwargs)
    elapsed_ms = (time.perf_counter() - started) * 1000
    try:
        payload = response.json()
    except ValueError:
        payload = {"raw": response.text}
    print(f"{method} {path} -> HTTP {response.status_code} ({elapsed_ms:.1f} ms)")
    if response.status_code >= 400:
        raise SystemExit(f"step failed: HTTP {response.status_code}: {response.text[:500]}")
    return payload, elapsed_ms


def _event(
    source: str,
    source_id: str,
    phone: str,
    *,
    key: str,
    entity_id: str = "P-001",
    verified: bool = True,
    rank: int = 1,
    event_time: str = "2026-10-26T09:00:00+07:00",
    ttl_seconds: int = 172800,
    attributes: dict[str, str] | None = None,
) -> dict[str, Any]:
    return {
        "entity_type": "user",
        "entity_id": entity_id,
        "source": source,
        "source_id": source_id,
        "authority_rank": rank,
        "event_time": event_time,
        "verified": verified,
        "ttl_seconds": ttl_seconds,
        "attributes": attributes or {"phone": phone},
        "idempotency_key": key,
    }


def run_demo(base_url: str, token: str) -> int:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    with httpx.Client(base_url=base_url.rstrip("/"), headers=headers, timeout=60.0) as client:
        print("== 1. Clean verified events publish synchronously ==")
        published, _ = _call(
            client,
            "POST",
            "/ingest/event",
            json=_event("sap-like", "demo-sap-1", "+84911111111", key="demo-evt-1"),
        )
        assert published["verdict"] == "published", published
        decision_id = published["decision_id"]
        _call(
            client,
            "POST",
            "/ingest/event",
            json=_event(
                "ciam-like",
                "demo-ciam-1",
                "+84911111111",
                key="demo-evt-1b",
                verified=True,
                event_time="2026-10-27T08:30:00+07:00",
                ttl_seconds=7200,
                attributes={"email": "an@example.com"},
            ),
        )

        answer, _ = _call(
            client,
            "GET",
            "/downstream/otp",
            params={"entity_type": "user", "entity_id": "P-001", "field": "phone"},
        )
        print("   downstream:", json.dumps(answer, ensure_ascii=False))
        assert answer["answer"] == "golden" and answer["lineage"], answer

        print("== 2. Conflicting ticket claim quarantines the field ==")
        conflicted, _ = _call(
            client,
            "POST",
            "/ingest/event",
            json=_event(
                "ticket",
                "demo-ticket-1",
                "+84999999999",
                key="demo-evt-2",
                verified=False,
                rank=3,
                event_time="2026-10-27T09:05:00+07:00",
                ttl_seconds=3600,
            ),
        )
        assert conflicted["verdict"] == "escalated", conflicted
        steward_item = next(s for s in conflicted["steward_queue"] if s["attribute"] == "phone")

        answer, _ = _call(
            client,
            "GET",
            "/downstream/otp",
            params={"entity_type": "user", "entity_id": "P-001", "field": "phone"},
        )
        print("   downstream:", json.dumps(answer, ensure_ascii=False))
        assert answer["answer"] == "no_trusted_value", answer
        assert answer["reason"] == "FIELD_WITHHELD", answer

        print("== 3. Human steward approval flips the gate back ==")
        _call(
            client,
            "POST",
            f"/steward/{steward_item['steward_id']}/approve",
            json={"value": "+84911111111"},
        )
        answer, _ = _call(
            client,
            "GET",
            "/downstream/otp",
            params={"entity_type": "user", "entity_id": "P-001", "field": "phone"},
        )
        print("   downstream:", json.dumps(answer, ensure_ascii=False))
        assert answer["answer"] == "golden", answer

        print("== 4. Derivation proof for the first decision ==")
        proof, _ = _call(client, "GET", f"/explain/{decision_id}")
        print(
            "   verdict={} winner={} rule={}".format(
                proof.get("verdict"), proof.get("winner_fact_id"), proof.get("rule_fired")
            )
        )
    print("demo OK")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--token", default="")
    args = parser.parse_args()
    return run_demo(args.base_url, args.token)


if __name__ == "__main__":
    sys.exit(main())
