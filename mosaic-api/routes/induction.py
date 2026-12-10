"""G5 rule-induction endpoints: run mining, list drafts, promote (T10).

Promotion is the only mutating step and it is human-only: it writes a new
taxonomy version (synonym mapping) after the draft's Shadow Replay and
support/counterexample gates pass. The token middleware gates non-GET calls.
"""

from __future__ import annotations

from typing import Any

import ledger
import rule_induction
from config import Settings
from fastapi import APIRouter, HTTPException, Request
from taxonomies import load_taxonomies

router = APIRouter()


def _settings(request: Request) -> Settings:
    return request.app.state.settings


@router.post("/api/v1/induction/run")
async def induction_run(request: Request) -> dict[str, Any]:
    current = _settings(request)
    return await rule_induction.run_induction(
        current,
        request.app.state.policies,
        getattr(request.app.state, "taxonomies", None),
    )


@router.get("/api/v1/induction/drafts")
def induction_drafts(
    request: Request, status: str | None = None, limit: int = 50
) -> dict[str, Any]:
    if status is not None and status not in ("draft", "promoted", "rejected"):
        raise HTTPException(status_code=422, detail="status must be draft, promoted or rejected")
    current = _settings(request)
    return {
        "drafts": ledger.fetch_induction_drafts(
            current.database_path, status=status, limit=max(1, min(200, int(limit or 50)))
        )
    }


@router.post("/api/v1/induction/{draft_id}/promote")
async def induction_promote(draft_id: str, request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except ValueError:
        body = {}
    by = str((body or {}).get("by") or "").strip()
    if not by:
        raise HTTPException(status_code=422, detail="'by' must name the person promoting")
    current = _settings(request)
    try:
        result = await rule_induction.promote_draft(
            current,
            getattr(request.app.state, "taxonomies", None),
            draft_id,
            promoted_by=by,
        )
    except ValueError as exc:
        detail = str(exc)
        status = 404 if "not found" in detail else 409
        raise HTTPException(status_code=status, detail=detail) from exc
    # Refresh the in-memory taxonomy store so later derives use the new version.
    request.app.state.taxonomies = load_taxonomies()
    return result
