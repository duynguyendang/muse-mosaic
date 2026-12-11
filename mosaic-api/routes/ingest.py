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

import asyncio
import hashlib
import json as _json
import time
from typing import Any

import ledger
from config import Settings
from fastapi import APIRouter, HTTPException, Request
from ingest import normalize_value
from jobs import JobConflictError, submit_build_job
from notify import SIGNATURE_HEADER
from policies import PolicyError
from publisher import EngineUnavailableError, IdempotencyConflictError, resolve_flow
from schemas import BuildRequest, Fragment, IngestEventRequest, ResolveRequest
from splink_adapter import run_splink_incremental
from worker import verify_ingest_signature

from routes.deps import _check_entity, _row_to_fact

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


# ---------------------------------------------------------------------------
# POST /ingest/event — synchronous real-time single-event intake.
#
# Hot path: incremental matching (deterministic blocking, no EM) followed by
# the same resolve_flow the /resolve route uses. In mock mode that performs
# zero network/LLM calls; in live mode resolve_flow's proposer phase uses
# the existing bounded budgets — this endpoint adds no LLM call of its own
# and never waits on one beyond resolve_flow. Unresolved disputes enqueue
# to steward_queue through the normal publisher gate. When the caller
# supplies entity_id explicitly, the scan+match is skipped entirely and
# incremental_match.status reports "skipped" with 0.0 ms latency.
#
# v1 limitation: existing matching rows are loaded by scanning every
# candidate fact of the entity type (O(N) per event), which is fine at
# demo/MVP scale and must be replaced by a blocking index before
# production-scale real-time traffic.
# ---------------------------------------------------------------------------

_INCREMENTAL_ATTR_MAP = {
    "email": "email",
    "phone": "phone",
    "address": "address",
    "order_id": "order_id",
    "order": "order_id",
    "category": "category",
    "display_name": "name",
    "name": "name",
    "full_name": "name",
}


def _build_match_row(
    entity_type: str, fragment_id: str, attributes: dict[str, str], *, strict: bool = True
) -> dict[str, Any]:
    """Map event attributes onto one flat MatchFragment-shaped row.

    Missing columns stay None (never "" — two empty strings must not match).
    `display_name` wins the `name` column over its aliases when present.
    """
    row: dict[str, Any] = {
        "fragment_id": fragment_id,
        "entity_type": entity_type,
        "name": None,
        "email": None,
        "phone": None,
        "address": None,
        "order_id": None,
        "category": None,
    }
    for attr in sorted(attributes):
        column = _INCREMENTAL_ATTR_MAP.get(attr)
        if column is None:
            if strict:
                raise HTTPException(
                    status_code=422,
                    detail=f"unknown attribute {attr!r} for incremental matching",
                )
            continue
        value = normalize_value(attr, attributes[attr]).strip() or None
        if column == "name" and row["name"] is not None and attr != "display_name":
            continue
        row[column] = value
    return row


def _load_existing_match_rows(
    settings: Settings, entity_type: str
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """One matching row per stored candidate fact + fact_id -> entity_id map."""
    rows: list[dict[str, Any]] = []
    fact_to_entity: dict[str, str] = {}
    for row_entity_type, entity_id in ledger.fetch_entities(settings.database_path):
        if row_entity_type != entity_type:
            continue
        for fact in ledger.fetch_candidate_facts(settings.database_path, entity_type, entity_id):
            fact_to_entity[fact["fact_id"]] = entity_id
            rows.append(
                _build_match_row(
                    entity_type,
                    fact["fact_id"],
                    {fact["attribute"]: str(fact["value"])},
                    strict=False,
                )
            )
    return rows, fact_to_entity


def _event_sha12(req: IngestEventRequest) -> tuple[str, str]:
    material = f"{req.entity_type}|{req.source}|{req.source_id}|" + "&".join(
        f"{k}={v}" for k, v in sorted(req.attributes.items())
    )
    full = hashlib.sha256(material.encode()).hexdigest()
    return full[:12], full


def _allocate_event_entity_id(sha_full: str, known_ids: set[str]) -> str:
    """Allocate a fresh ``ev-`` entity id from the event digest, bounded.

    Tries 12..64 hex chars in steps of 4; if every prefix collides, falls
    back to ``ev-{sha12}-{counter}`` with an increasing counter. Always
    terminates (the counter suffix space is unbounded) — unlike a naive
    extend-until-unique loop over a fixed 12-char digest.
    """
    for n in range(12, len(sha_full) + 1, 4):
        candidate = f"ev-{sha_full[:n]}"
        if candidate not in known_ids:
            return candidate
    counter = 1
    while f"ev-{sha_full[:12]}-{counter}" in known_ids:
        counter += 1
    return f"ev-{sha_full[:12]}-{counter}"


@router.post("/ingest/event")
async def ingest_event(request: Request) -> dict[str, Any]:
    started = time.perf_counter()
    current: Settings = request.app.state.settings
    raw = await _read_body_within_limit(request)
    try:
        req = IngestEventRequest.model_validate(_json.loads(raw.decode("utf-8")))
    except (UnicodeDecodeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"invalid event: {exc}") from exc
    _check_entity(req.entity_type)

    policies = request.app.state.policies
    policy = policies.get(req.entity_type)
    if policy is None:
        raise HTTPException(
            status_code=422, detail=f"no policy for entity_type {req.entity_type!r}; fail closed"
        )
    if req.policy_version is not None and req.policy_version != policy.policy_version:
        raise HTTPException(
            status_code=422,
            detail=f"policy_version {req.policy_version!r} is not the active "
            f"{policy.policy_version!r}; historical versions are not routed in v1",
        )

    sha12, sha_full = _event_sha12(req)
    new_fragment_id = f"ev-{sha12}"
    # Attribute validation runs on every path (422 on unknown attributes),
    # even when the incremental scan itself is skipped below.
    new_row = _build_match_row(req.entity_type, new_fragment_id, req.attributes)

    if req.entity_id is not None:
        # Keyed fast path: the caller already named the entity, so the
        # O(N) existing-row scan and incremental match would only waste
        # latency. Stored-fact carry-forward below still applies.
        target_entity_id = req.entity_id
        match_out: dict[str, Any] = {
            "status": "skipped",
            "affected_clusters": [],
            "candidates_considered": 0,
        }
        match_latency_ms = 0.0
    else:
        existing_rows, fact_to_entity = _load_existing_match_rows(current, req.entity_type)
        threshold = float(getattr(policy.splink, "threshold", 0.9) or 0.9)
        blocking = list(getattr(policy.splink, "blocking", None) or ["email", "phone", "order_id"])
        match_started = time.perf_counter()
        match_out = await asyncio.to_thread(
            run_splink_incremental,
            [new_row],
            existing_rows,
            enabled=current.splink_enabled,
            threshold=threshold,
            blocking=blocking,
            service_url=current.matching_service_url,
            policy_version=policy.policy_version,
            work_id=f"ingest-event-{sha12}",
            known_policy_versions=sorted({p.policy_version for p in policies.values()}),
        )
        match_latency_ms = round((time.perf_counter() - match_started) * 1000, 3)

        # Resolve the target entity fail-closed, before any derivation writes.
        matched_entities: list[str] = []
        for cluster in match_out.get("affected_clusters", []):
            for member_id in cluster.get("member_ids", []):
                if member_id == new_fragment_id:
                    continue
                entity_id = fact_to_entity.get(str(member_id))
                if entity_id is not None and entity_id not in matched_entities:
                    matched_entities.append(entity_id)
        if len(matched_entities) > 1:
            raise HTTPException(
                status_code=409,
                detail="ambiguous incremental match — submit via /build or specify entity_id",
            )
        if matched_entities:
            target_entity_id = matched_entities[0]
        else:
            target_entity_id = _allocate_event_entity_id(sha_full, set(fact_to_entity.values()))

    # Carry stored facts forward so prior attributes survive the event and
    # conflicting values properly trigger disputes in the engine.
    stored_facts = ledger.fetch_candidate_facts(
        current.database_path, req.entity_type, target_entity_id
    )
    merged: dict[tuple[str, str], Fragment] = {}
    for row in stored_facts:
        fragment = Fragment.model_validate(_row_to_fact(row))
        merged[(fragment.source, fragment.source_id)] = fragment
    for attr in sorted(req.attributes):
        # Rank semantics: an event carries one claimed rank, but the policy
        # matrix pins ranks per (attribute, source). When the matrix lists
        # this source for the attribute, the matrix rank is authoritative
        # (the trust-engine rejects mismatches); the claimed rank applies
        # only to sources the matrix does not list.
        matrix_rank = (policy.authority_matrix.get(attr) or {}).get(req.source)
        fragment = Fragment(
            source=req.source,
            source_id=f"{req.source_id}:{attr}",
            attribute=attr,
            value=req.attributes[attr],
            authority_rank=matrix_rank if matrix_rank is not None else req.authority_rank,
            event_time=req.event_time,
            verified=req.verified,
            ttl_seconds=req.ttl_seconds,
        )
        merged[(fragment.source, fragment.source_id)] = fragment

    resolve_request = ResolveRequest(
        work_id=f"ingest-event-{sha12}",
        entity_type=req.entity_type,
        entity_id=target_entity_id,
        idempotency_key=req.idempotency_key or f"ev-{sha12}",
        fragments=list(merged.values()),
    )
    try:
        response, _proposal = await resolve_flow(
            resolve_request,
            current,
            policies,
            getattr(request.app.state, "taxonomies", None),
            engine_killed=getattr(request.app.state, "engine_killed", False),
        )
    except PolicyError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except IdempotencyConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except EngineUnavailableError as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "verdict": "escalated",
                "decision_id": exc.decision_id,
                "reason_code": exc.reason_code,
                "message": str(exc),
                "steward_queue": exc.steward_items,
                "fail_closed": True,
            },
        ) from exc

    payload = response.model_dump(mode="json")
    return {
        "entity_id": target_entity_id,
        "decision_id": payload["decision_id"],
        "verdict": payload["verdict"],
        "golden": payload.get("golden"),
        "conflicts": payload.get("conflicts", []),
        "steward_queue": payload.get("steward_queue", []),
        "incremental_match": {
            "status": match_out.get("status", "unavailable"),
            "affected_clusters": match_out.get("affected_clusters", []),
            "candidates_considered": match_out.get("candidates_considered", 0),
            "latency_ms": match_latency_ms,
        },
        "total_latency_ms": round((time.perf_counter() - started) * 1000, 3),
    }
