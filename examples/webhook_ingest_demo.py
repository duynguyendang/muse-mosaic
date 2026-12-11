#!/usr/bin/env python3
"""HMAC-signed webhook intake against a running mosaic-api.

Signs a BuildRequest with the raw lowercase hex HMAC-SHA256 of the exact
body bytes (header ``X-Mosaic-Signature``, no ``sha256=`` prefix — the
format `mosaic-api/notify.sign_payload` verifies), posts it to
``POST /ingest/webhook`` (202), polls ``GET /jobs/{job_id}`` until a
terminal status, then reads the published golden.

Prerequisites: mosaic-api running with ENABLE_BACKGROUND_TASKS=true (the
worker executes the job) and INGEST_WEBHOOK_SECRET set to --secret.
Pass --token when MOSAIC_API_TOKEN is configured.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import sys
import time
from typing import Any

import httpx

TERMINAL_STATUSES = ("published", "escalated", "denied", "failed", "cancelled")


def sign_body(secret: str, body: bytes) -> str:
    """Raw lowercase hex HMAC-SHA256 — the exact format the server verifies."""
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def build_payload(key: str = "demo-webhook-1") -> dict[str, Any]:
    field = {
        "value": "+84933333333",
        "authority_rank": 1,
        "event_time": "2026-10-27T09:00:00+07:00",
        "verified": True,
        "ttl_seconds": 31536000,
    }
    email_field = {**field, "value": "webhook@example.com", "authority_rank": 3}
    return {
        "work_id": "demo-webhook-work",
        "idempotency_key": key,
        "dataset": {
            "documents": [
                {
                    "document_id": "demo-user-1",
                    "entity_type": "user",
                    "source": "sap-like",
                    "synthetic": True,
                    "fields": {
                        "phone": dict(field),
                        "email": email_field,
                    },
                }
            ]
        },
    }


def run_demo(base_url: str, secret: str, token: str, timeout: float) -> int:
    body = json.dumps(build_payload(), ensure_ascii=False).encode()
    post_headers = {
        "Content-Type": "application/json",
        "X-Mosaic-Signature": sign_body(secret, body),
    }
    # Client-level auth: every request (webhook POST, job polls, golden
    # fetch) carries the Bearer token, not just the signed POST.
    auth_headers = {"Authorization": f"Bearer {token}"} if token else {}

    with httpx.Client(base_url=base_url.rstrip("/"), headers=auth_headers, timeout=30.0) as client:
        started = time.perf_counter()
        response = client.post("/ingest/webhook", content=body, headers=post_headers)
        print(f"POST /ingest/webhook -> HTTP {response.status_code}")
        if response.status_code != 202:
            raise SystemExit(f"webhook rejected: {response.text[:500]}")
        job_id = response.json()["job_id"]

        deadline = time.time() + timeout
        job: dict[str, Any] = {}
        while time.time() < deadline:
            job_resp = client.get(f"/jobs/{job_id}")
            if job_resp.status_code != 200:
                raise SystemExit(
                    f"job poll failed: HTTP {job_resp.status_code}: {job_resp.text[:500]}"
                )
            job = job_resp.json()
            print(f"  job {job_id}: status={job.get('status')}")
            if job.get("status") in TERMINAL_STATUSES:
                break
            time.sleep(0.5)
        else:
            raise SystemExit(f"job {job_id} did not reach a terminal status within {timeout}s")
        elapsed_ms = (time.perf_counter() - started) * 1000
        print(f"job finished: status={job.get('status')} ({elapsed_ms:.0f} ms)")

        goldens = (job.get("result") or {}).get("goldens") or []
        if job.get("status") != "published" or not goldens:
            raise SystemExit(f"job did not publish a golden: status={job.get('status')}")
        entity_id = goldens[0]["entity_id"]
        entity_type = goldens[0].get("entity_type", "user")
        golden = client.get(f"/golden/{entity_type}/{entity_id}")
        print(f"GET /golden/{entity_type}/{entity_id} -> HTTP {golden.status_code}")
        if golden.status_code != 200:
            raise SystemExit(f"golden fetch failed: {golden.text[:500]}")
        print("   golden:", json.dumps(golden.json(), ensure_ascii=False)[:400])
    print("demo OK")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--secret", default="", help="INGEST_WEBHOOK_SECRET value")
    parser.add_argument("--token", default="", help="MOSAIC_API_TOKEN when configured")
    parser.add_argument("--timeout", type=float, default=60.0)
    args = parser.parse_args()
    if not args.secret:
        parser.error("--secret (the server's INGEST_WEBHOOK_SECRET) is required")
    return run_demo(args.base_url, args.secret, args.token, args.timeout)


if __name__ == "__main__":
    sys.exit(main())
