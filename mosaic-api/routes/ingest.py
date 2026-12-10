"""POST /ingest/webhook — authenticated unattended intake.

HMAC-SHA256 over the raw body (header X-Mosaic-Signature) with the configured
INGEST_WEBHOOK_SECRET. Missing secret = endpoint disabled (503, fail closed);
bad signature = 401. The signature is verified BEFORE the body is parsed, and
oversize bodies are refused (413) before either — the body is read as a
stream under a running byte counter (never ``request.body()`` whole), so a
multi-gigabyte payload is rejected after at most ``MAX_INGEST_BODY_BYTES``
have been pulled, not after being buffered in RAM. A valid body is a
BuildRequest; it is enqueued as a job (202) and processed by the worker —
never derived inline, so a slow caller cannot hold the request open and a
crash loses nothing.
"""

from __future__ import annotations

import json as _json
from typing import Any

from config import Settings
from fastapi import APIRouter, HTTPException, Request
from jobs import JobConflictError, submit_build_job
from notify import SIGNATURE_HEADER
from schemas import BuildRequest
from worker import verify_ingest_signature

router = APIRouter()

MAX_INGEST_BODY_BYTES = 20 * 1024 * 1024


async def _read_body_within_limit(request: Request, limit: int = MAX_INGEST_BODY_BYTES) -> bytes:
    """Read the request body as a stream, refusing anything over ``limit``.

    A declared Content-Length over the limit is refused up front without
    touching the stream; otherwise chunks are accumulated under a running
    counter and the stream is abandoned (413) the moment the limit is
    crossed — the remaining bytes are never pulled into memory.
    """
    declared = request.headers.get("content-length")
    if declared:
        try:
            if int(declared) > limit:
                raise HTTPException(status_code=413, detail="ingest body too large")
        except ValueError:
            pass  # malformed header: the streaming counter below still bounds us
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > limit:
            raise HTTPException(status_code=413, detail="ingest body too large")
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("/ingest/webhook", status_code=202)
async def ingest_webhook(request: Request) -> dict[str, Any]:
    current: Settings = request.app.state.settings
    raw = await _read_body_within_limit(request)
    verify_ingest_signature(current, raw, request.headers.get(SIGNATURE_HEADER, ""))
    try:
        payload = _json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="invalid JSON body") from exc
    try:
        build_request = BuildRequest.model_validate(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        job = submit_build_job(current.database_path, build_request)
    except JobConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"job_id": job["job_id"], "status": job["status"]}
