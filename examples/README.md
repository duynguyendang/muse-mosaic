# Runnable integration examples

Two self-contained scripts (stdlib + `httpx` only) demonstrating the
v0.2.1 REST surface against a **running** mosaic-api stack. No LLM keys are
needed when the server runs in mock mode (`USE_MOCK_MUSE=true`).

## Prerequisites

Start the three services (see the Quick Start in the top-level `README.md`):

```bash
# trust-engine
cd trust-engine && POLICY_DIR=./policies TAXONOMY_DIR=../data/mock/taxonomy go run .
# matching-engine
cd matching-engine && uvicorn main:app --port 8081
# mosaic-api (webhook demo needs background tasks + the ingest secret)
cd mosaic-api && USE_MOCK_MUSE=true INGEST_WEBHOOK_SECRET=demo-secret \
  ENABLE_BACKGROUND_TASKS=true uvicorn main:app --port 8000
```

Notes:

- If the server sets `MOSAIC_API_TOKEN`, pass `--token` to both scripts
  (every API route, reads included, is Bearer-gated).
- `webhook_ingest_demo.py` requires the worker to be running
  (`ENABLE_BACKGROUND_TASKS=true`) — otherwise the job stays `queued`.
- Re-running the demos is safe: idempotency keys replay the same decisions.

## 1. Real-time REST loop

```bash
pip install httpx   # or: pip install -r mosaic-api/requirements-dev.txt
python3 examples/realtime_rest_demo.py --base-url http://127.0.0.1:8000
python3 examples/realtime_rest_demo.py --base-url http://127.0.0.1:8000 --token "$MOSAIC_API_TOKEN"
```

Walkthrough: clean event publishes → downstream allows OTP → conflicting
event quarantines `phone` → downstream stops (`FIELD_WITHHELD`) → steward
approves → downstream allows again → `/explain` prints the proof.

## 2. HMAC-signed webhook intake

```bash
python3 examples/webhook_ingest_demo.py --base-url http://127.0.0.1:8000 --secret demo-secret
```

The signature is the raw lowercase hex of
`hmac_sha256(secret, exact_body_bytes)` in the `X-Mosaic-Signature` header
(no `sha256=` prefix). The script polls `GET /jobs/{id}` until a terminal
status (`published` / `escalated` / `denied` / `failed` / `cancelled`) and
then reads the golden.

## curl equivalents

Real-time ingest (clean event):

```bash
curl -s -X POST http://127.0.0.1:8000/ingest/event \
  -H 'Content-Type: application/json' \
  -d '{"entity_type":"user","entity_id":"P-001","source":"sap-like","source_id":"evt-1",
       "authority_rank":1,"event_time":"2026-10-27T09:00:00+07:00","verified":true,
       "ttl_seconds":31536000,
       "attributes":{"phone":"+84911111111","email":"an@example.com"},
       "idempotency_key":"evt-1"}'
```

Omit `entity_id` to let incremental matching link the event to an existing
entity (ambiguous multi-entity matches fail closed with `409`).

Downstream gate (all three query params required):

```bash
curl -s 'http://127.0.0.1:8000/downstream/otp?entity_type=user&entity_id=P-001&field=phone'
```

Steward approval (id from the ingest response's `steward_queue`):

```bash
curl -s -X POST http://127.0.0.1:8000/steward/<steward_id>/approve \
  -H 'Content-Type: application/json' -d '{"value":"+84911111111"}'
```

Proof replay:

```bash
curl -s http://127.0.0.1:8000/explain/<decision_id>
```

Webhook intake (compute the signature over the exact bytes you send):

```bash
BODY='{"work_id":"w1","idempotency_key":"wh-1","dataset":{"documents":[]}}'  # fill in a real document
SIG=$(python3 -c "import hmac,hashlib,sys;print(hmac.new(b'demo-secret', sys.argv[1].encode(), hashlib.sha256).hexdigest())" "$BODY")
curl -s -X POST http://127.0.0.1:8000/ingest/webhook \
  -H 'Content-Type: application/json' -H "X-Mosaic-Signature: $SIG" \
  -d "$BODY"
curl -s http://127.0.0.1:8000/jobs/<job_id>
```
