"""Autonomy controller endpoints (M3).

GET  /api/v1/autonomy/status   — current freeze state, per-entity modes, breaker config
POST /api/v1/autonomy/freeze   — freeze every auto-apply without stopping reads
POST /api/v1/autonomy/unfreeze — release the freeze

The freeze is persisted in the ledger (runtime_flags.autonomy_frozen) so a
restart does NOT silently unfreeze auto-apply; AUTONOMY_KILL_SWITCH=true
also starts frozen. Unfreeze is an explicit, authenticated act.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import ledger
from config import Settings
from fastapi import APIRouter, Request

router = APIRouter()

FREEZE_FLAG_KEY = "autonomy_frozen"


def _persist_frozen(settings: Settings, frozen: bool) -> None:
    ledger.set_runtime_flag(
        settings.database_path,
        FREEZE_FLAG_KEY,
        "true" if frozen else "false",
        datetime.now(UTC).isoformat(),
    )


def _status(settings: Settings, app_state: Any) -> dict[str, Any]:
    return {
        "frozen": bool(getattr(app_state, "autonomy_frozen", False)),
        "env_kill_switch": bool(getattr(settings, "autonomy_kill_switch", False)),
        "modes": dict(getattr(settings, "autonomy_modes", {}) or {}),
        "default_mode": getattr(settings, "autonomy_mode", "off"),
        "breakers": [
            "zero_candidates_at_scale (>=200 clusters, 0 candidates)",
            "judge_failure_rate (>10% of judge calls)",
            "entity_run_failed (outage / output rejected)",
        ],
        "audit_rate": getattr(settings, "autonomy_audit_rate", 0.01),
        "note": "freeze demotes auto -> shadow; persisted across restarts",
    }


@router.get("/api/v1/autonomy/status")
def autonomy_status(request: Request) -> dict[str, Any]:
    current: Settings = request.app.state.settings
    return _status(current, request.app.state)


@router.post("/api/v1/autonomy/freeze")
def autonomy_freeze(request: Request) -> dict[str, Any]:
    current: Settings = request.app.state.settings
    request.app.state.autonomy_frozen = True
    _persist_frozen(current, True)
    return {**_status(current, request.app.state), "frozen": True}


@router.post("/api/v1/autonomy/unfreeze")
def autonomy_unfreeze(request: Request) -> dict[str, Any]:
    current: Settings = request.app.state.settings
    request.app.state.autonomy_frozen = False
    _persist_frozen(current, False)
    return {**_status(current, request.app.state), "frozen": False}
