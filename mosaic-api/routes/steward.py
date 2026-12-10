"""Steward queue — the only human path (approve/reject/split/Accept).

HTTP validation only: all business logic lives in ``steward_service`` so the
Tier-1 AI steward drives the identical code path. Human decisions are
recorded with source ``steward-approved`` (the historical alias the ledger,
UI badges and replay tooling key on).
"""

from __future__ import annotations

from typing import Any

import ledger
import steward_service
from config import Settings
from fastapi import APIRouter, HTTPException, Request
from schemas import StewardAcceptRequest, StewardApproveRequest

router = APIRouter()


def _apply_breaker(request: Request, payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("breaker_tripped"):
        request.app.state.autonomy_frozen = True
    return payload


@router.get("/steward/pending")
def steward_pending(
    request: Request,
    status: str | None = None,
    tier: str | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
) -> dict[str, Any]:
    """Human-actionable queue by default; ?status=ai_resolved&tier=ai lists Tier-1 resolutions.

    Optional ``entity_type`` / ``entity_id`` filters narrow either listing
    server-side (used by the MCP pending hint); omitted params preserve the
    historical unfiltered behavior.
    """
    current: Settings = request.app.state.settings
    if status:
        statuses = tuple(s.strip() for s in status.split(",") if s.strip())
        return {
            "pending": ledger.fetch_stewards_by_status(
                current.database_path,
                statuses,
                tier=tier,
                limit=200,
                entity_type=entity_type,
                entity_id=entity_id,
            )
        }
    return {
        "pending": ledger.fetch_pending_stewards(
            current.database_path, entity_type=entity_type, entity_id=entity_id, tier=tier
        ),
    }


@router.post("/steward/{steward_id}/approve")
async def steward_approve(steward_id: str, request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="invalid JSON body") from exc
    try:
        approval = StewardApproveRequest.model_validate(body)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    current: Settings = request.app.state.settings
    item = ledger.fetch_steward(current.database_path, steward_id)
    if item is None:
        raise HTTPException(status_code=404, detail=f"steward item {steward_id} not found")
    steward_service.require_human_actionable(item, steward_id)
    return await steward_service.steward_derive(
        current,
        request.app.state.policies,
        getattr(request.app.state, "taxonomies", None),
        None,
        item,
        approval.value,
        "approved",
        source="steward-approved",
        source_id=f"steward-{steward_id}",
        engine_killed=getattr(request.app.state, "engine_killed", False),
    )


@router.post("/steward/{steward_id}/reject")
def steward_reject(steward_id: str, request: Request) -> dict[str, Any]:
    current: Settings = request.app.state.settings
    return _apply_breaker(request, steward_service.reject_steward(current, steward_id))


@router.post("/steward/{steward_id}/split")
async def steward_split(steward_id: str, request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except ValueError:
        body = {}
    if not isinstance(body, dict):
        raise HTTPException(status_code=422, detail="invalid JSON body")
    current: Settings = request.app.state.settings
    payload = steward_service.do_split(
        current,
        request.app.state.policies,
        getattr(request.app.state, "taxonomies", None),
        steward_id,
        body,
    )
    return _apply_breaker(request, payload)


@router.post("/steward/{steward_id}/accept")
async def steward_accept(steward_id: str, request: Request) -> dict[str, Any]:
    """Accept a suggested taxonomy action (steward-only, single-use)."""
    try:
        body = await request.json()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="invalid JSON body") from exc
    try:
        acceptance = StewardAcceptRequest.model_validate(body)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    current: Settings = request.app.state.settings
    return await steward_service.steward_accept_taxonomy(
        current,
        request.app.state.policies,
        getattr(request.app.state, "taxonomies", None),
        getattr(request.app.state, "expected_structures", None),
        steward_id,
        acceptance,
        engine_killed=getattr(request.app.state, "engine_killed", False),
        on_taxonomies_refreshed=lambda refreshed: setattr(
            request.app.state, "taxonomies", refreshed
        ),
    )
