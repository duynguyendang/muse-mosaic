"""Muse Mosaic MCP trust gate (T12).

A thin Model Context Protocol server that exposes three read-only tools over
mosaic-api, so an external AI agent can ask "what is the verified value,
may I act on it, and why" without ever touching the ledger directly:

- ``get_verified_golden(entity_type, entity_id)``
- ``check_action_permission(entity_type, entity_id, attribute)`` — returns
  the gated value + proof, or ``No trusted value`` (never a guess).
- ``explain_decision(decision_id)``

Auth: every call carries ``Authorization: Bearer $MOSAIC_API_TOKEN`` when
set (mosaic-api gates PII reads too). Base URL from ``MOSAIC_API_BASE_URL``
(default http://127.0.0.1:8000). Transport is stdio by default.

Hardening: every identifier interpolated into a request path is validated
by ``_validate_segment`` (strict allowlist, URL-quoted) before any HTTP
call, and every upstream ``httpx.HTTPError`` fails closed — the gate
answers ``No trusted value`` / ``found=false`` rather than raising or,
worse, guessing.
"""

from __future__ import annotations

import os
import re
from typing import Any
from urllib.parse import quote

import httpx

try:
    from mcp.server.mcpserver import MCPServer
except ImportError:  # mcp 1.x name
    from mcp.server.fastmcp import FastMCP as MCPServer  # type: ignore[no-redef]

BASE_URL = os.environ.get("MOSAIC_API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
TOKEN = os.environ.get("MOSAIC_API_TOKEN", "")

# Injectable httpx transport for tests (kept out of the tool signatures so
# MCP clients never see it).
_TRANSPORT: httpx.BaseTransport | None = None

mcp = MCPServer(
    "muse-mosaic",
    instructions=(
        "Read-only trust gate over Muse Mosaic golden records. "
        "check_action_permission is the gate: if it does not return "
        "allowed=true with a value, treat the attribute as having "
        "No trusted value and do not act on any candidate value."
    ),
)


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}


_SEGMENT_ALLOWLIST = re.compile(r"\A[A-Za-z0-9._:@-]+\Z")


def _validate_segment(name: str, value: str) -> str:
    """Validate one URL path segment and return it URL-quoted.

    Rejects empty/whitespace/control-character values, path separators,
    ``..`` traversals and query/fragment smuggling (``?``, ``#``) — the
    allowlist admits only identifier characters, so anything else (spaces,
    ``%``, ``/``, ``?``, ...) fails closed before any HTTP call is made.
    """
    if not isinstance(value, str) or not _SEGMENT_ALLOWLIST.match(value):
        raise ValueError(f"invalid {name}: {value!r}")
    if value in (".", "..") or ".." in value:
        raise ValueError(f"invalid {name}: {value!r}")
    return quote(value, safe="")


async def _get(path: str, params: dict[str, str] | None = None) -> httpx.Response:
    async with httpx.AsyncClient(
        base_url=BASE_URL, headers=_headers(), timeout=10.0, transport=_TRANSPORT
    ) as client:
        return await client.get(path, params=params)


async def get_verified_golden(
    entity_type: str,
    entity_id: str,
) -> dict[str, Any]:
    """Latest verified golden record for an entity, or found=false.

    Invalid identifiers and upstream network errors fail closed
    (``found=false``) — this function never raises for transport trouble.
    """
    try:
        entity_type = _validate_segment("entity_type", entity_type)
        entity_id = _validate_segment("entity_id", entity_id)
    except ValueError as exc:
        return {"found": False, "golden": None, "detail": str(exc)}
    try:
        response = await _get(f"/golden/{entity_type}/{entity_id}")
    except httpx.HTTPError as exc:
        return {
            "found": False,
            "golden": None,
            "detail": f"mosaic-api unavailable: {exc}",
        }
    if response.status_code == 200:
        return {"found": True, "golden": response.json()}
    if response.status_code == 404:
        return {
            "found": False,
            "golden": None,
            "detail": f"no golden record for {entity_type}/{entity_id}",
        }
    return {
        "found": False,
        "golden": None,
        "detail": f"mosaic-api returned HTTP {response.status_code}",
    }


async def check_action_permission(
    entity_type: str,
    entity_id: str,
    attribute: str,
    *,
    downstream_hint: str | None = None,
) -> dict[str, Any]:
    """Gate an action on one attribute: value+proof, or No trusted value.

    ``downstream_hint`` (e.g. "send_otp") is echoed for the caller's audit
    trail; the decision itself depends only on the verified golden.
    """
    result = await get_verified_golden(entity_type, entity_id)
    base: dict[str, Any] = {
        "entity_type": entity_type,
        "entity_id": entity_id,
        "attribute": attribute,
        "action_hint": downstream_hint,
    }
    if not result["found"]:
        return {
            **base,
            "allowed": False,
            "answer": "No trusted value",
            "value": None,
            "reason": result.get("detail"),
        }
    golden = result["golden"] or {}
    field = (golden.get("attributes") or {}).get(attribute)
    if field is None:
        pending_hint = await _pending_steward_hint(entity_type, entity_id, attribute)
        return {
            **base,
            "allowed": False,
            "answer": "No trusted value",
            "value": None,
            "reason": f"attribute {attribute!r} is not in the verified golden",
            **pending_hint,
        }
    if isinstance(field, dict):
        value, proof = field.get("value"), field
    else:
        value, proof = field, {}
    return {
        **base,
        "allowed": True,
        "answer": "trusted",
        "value": value,
        "proof": {
            "winner_fact_id": proof.get("winner_fact_id"),
            "rule_fired": proof.get("rule_fired"),
            "policy_version": proof.get("policy_version") or golden.get("policy_version"),
            "taxonomy_version": proof.get("taxonomy_version") or golden.get("taxonomy_version"),
            "decision_id": golden.get("decision_id"),
            "lineage": proof.get("lineage"),
        },
    }


async def _pending_steward_hint(entity_type: str, entity_id: str, attribute: str) -> dict[str, Any]:
    try:
        response = await _get(
            "/steward/pending",
            params={"entity_type": entity_type, "entity_id": entity_id},
        )
    except Exception:  # noqa: BLE001 - hint only; the gate stays closed regardless
        return {}
    if response.status_code != 200:
        return {}
    for item in response.json().get("pending", []):
        if (
            item.get("entity_type") == entity_type
            and item.get("entity_id") == entity_id
            and item.get("attribute") == attribute
        ):
            return {
                "pending_steward_id": item.get("steward_id"),
                "pending_status": item.get("status"),
                "fallback": item.get("fallback"),
            }
    return {}


async def explain_decision(
    decision_id: str,
) -> dict[str, Any]:
    """Replay one derivation decision (inputs, tree, traces) by decision id.

    Invalid identifiers and upstream network errors fail closed.
    """
    try:
        decision_id = _validate_segment("decision_id", decision_id)
    except ValueError as exc:
        return {"found": False, "explanation": None, "detail": str(exc)}
    try:
        response = await _get(f"/explain/{decision_id}")
    except httpx.HTTPError as exc:
        return {
            "found": False,
            "explanation": None,
            "detail": f"mosaic-api unavailable: {exc}",
        }
    if response.status_code == 200:
        return {"found": True, "explanation": response.json()}
    if response.status_code == 404:
        return {"found": False, "explanation": None, "detail": f"no decision {decision_id}"}
    return {
        "found": False,
        "explanation": None,
        "detail": f"mosaic-api returned HTTP {response.status_code}",
    }


mcp.tool()(get_verified_golden)
mcp.tool()(check_action_permission)
mcp.tool()(explain_decision)


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
