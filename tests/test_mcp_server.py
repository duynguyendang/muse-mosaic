"""MCP trust gate (T12): tool cores against a mocked mosaic-api + protocol smoke."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp-server"))

import server as mcp_server  # noqa: E402

GOLDEN = {
    "entity_id": "P-001",
    "decision_id": "dec-1",
    "policy_version": "pol-2026-10-27-v1",
    "taxonomy_version": "tax-user-2026-10-27-v1",
    "attributes": {
        "email": {
            "value": "an@example.com",
            "winner_fact_id": "f1",
            "rule_fired": "R1",
            "policy_version": "pol-2026-10-27-v1",
            "lineage": "ciam-like/src-1 -> R1 -> published",
        }
    },
}


def _transport(handler):
    return httpx.MockTransport(handler)


def test_check_permission_allows_verified_attribute(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("authorization") == "Bearer tok-1"
        if request.url.path == "/golden/user/P-001":
            return httpx.Response(200, json=GOLDEN)
        return httpx.Response(404)

    monkeypatch.setattr(mcp_server, "_TRANSPORT", _transport(handler))
    monkeypatch.setattr(mcp_server, "TOKEN", "tok-1")
    out = asyncio.run(
        mcp_server.check_action_permission("user", "P-001", "email", downstream_hint="notify")
    )
    assert out["allowed"] is True
    assert out["value"] == "an@example.com"
    assert out["proof"]["rule_fired"] == "R1"
    assert out["proof"]["decision_id"] == "dec-1"


def test_check_permission_no_trusted_value_without_golden(monkeypatch):
    monkeypatch.setattr(
        mcp_server,
        "_TRANSPORT",
        _transport(lambda req: httpx.Response(404, json={"detail": "nope"})),
    )
    out = asyncio.run(
        mcp_server.check_action_permission("user", "P-404", "phone", downstream_hint="send_otp")
    )
    assert out["allowed"] is False
    assert out["answer"] == "No trusted value"
    assert out["value"] is None


def test_check_permission_pending_steward_hint(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/golden/user/P-001":
            return httpx.Response(200, json=GOLDEN)
        if request.url.path == "/steward/pending":
            return httpx.Response(
                200,
                json={
                    "pending": [
                        {
                            "steward_id": "st-9",
                            "entity_type": "user",
                            "entity_id": "P-001",
                            "attribute": "phone",
                            "status": "pending_human",
                            "fallback": "do not send OTP",
                        }
                    ]
                },
            )
        return httpx.Response(404)

    monkeypatch.setattr(mcp_server, "_TRANSPORT", _transport(handler))
    out = asyncio.run(mcp_server.check_action_permission("user", "P-001", "phone"))
    assert out["allowed"] is False
    assert out["answer"] == "No trusted value"
    assert out["pending_steward_id"] == "st-9"
    assert out["fallback"] == "do not send OTP"


def test_explain_decision_passthrough(monkeypatch):
    monkeypatch.setattr(
        mcp_server,
        "_TRANSPORT",
        _transport(
            lambda req: httpx.Response(200, json={"decision_id": "dec-1", "verdict": "published"})
        ),
    )
    out = asyncio.run(mcp_server.explain_decision("dec-1"))
    assert out["found"] is True
    assert out["explanation"]["verdict"] == "published"


def test_mcp_protocol_lists_tools():
    async def run_client():
        from mcp.client.session import ClientSession
        from mcp.client.stdio import StdioServerParameters, stdio_client

        params = StdioServerParameters(
            command=sys.executable,
            args=[str(ROOT / "mcp-server" / "server.py")],
            env={
                "MOSAIC_API_BASE_URL": "http://127.0.0.1:9",
                "PATH": "/usr/bin:/bin:/usr/local/bin",
            },
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                return {t.name for t in tools.tools}

    names = asyncio.run(run_client())
    assert names == {"get_verified_golden", "check_action_permission", "explain_decision"}


def test_path_traversal_rejected_without_http_request(monkeypatch):
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(200, json=GOLDEN)

    monkeypatch.setattr(mcp_server, "_TRANSPORT", _transport(handler))

    golden = asyncio.run(mcp_server.get_verified_golden("user", "../steward/pending"))
    assert golden["found"] is False
    golden = asyncio.run(mcp_server.get_verified_golden("user/../../admin", "P-001"))
    assert golden["found"] is False
    explained = asyncio.run(mcp_server.explain_decision("../export"))
    assert explained["found"] is False
    permission = asyncio.run(mcp_server.check_action_permission("user", "..%2fexport", "phone"))
    assert permission["allowed"] is False
    assert permission["answer"] == "No trusted value"
    # Trailing newline must be rejected too ($ would match before a final \n).
    newline = asyncio.run(mcp_server.get_verified_golden("user", "P-001\n"))
    assert newline["found"] is False
    assert seen == [], f"traversal reached the transport: {seen}"


def test_upstream_http_error_fails_closed(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    monkeypatch.setattr(mcp_server, "_TRANSPORT", _transport(handler))
    golden = asyncio.run(mcp_server.get_verified_golden("user", "P-001"))
    assert golden["found"] is False
    assert "unavailable" in golden["detail"]
    permission = asyncio.run(mcp_server.check_action_permission("user", "P-001", "phone"))
    assert permission["allowed"] is False
    assert permission["answer"] == "No trusted value"
    assert permission["value"] is None
    explained = asyncio.run(mcp_server.explain_decision("dec-1"))
    assert explained["found"] is False


def test_pending_steward_hint_filters_by_entity(monkeypatch):
    seen_params: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/golden/user/P-001":
            return httpx.Response(200, json=GOLDEN)
        if request.url.path == "/steward/pending":
            seen_params.append(dict(request.url.params))
            # Server-side filtering is authoritative; the mock honors it.
            if request.url.params.get("entity_id") != "P-001":
                return httpx.Response(200, json={"pending": []})
            return httpx.Response(
                200,
                json={
                    "pending": [
                        {
                            "steward_id": "st-9",
                            "entity_type": "user",
                            "entity_id": "P-001",
                            "attribute": "phone",
                            "status": "pending_human",
                            "fallback": "do not send OTP",
                        }
                    ]
                },
            )
        return httpx.Response(404)

    monkeypatch.setattr(mcp_server, "_TRANSPORT", _transport(handler))
    out = asyncio.run(mcp_server.check_action_permission("user", "P-001", "phone"))
    assert out["pending_steward_id"] == "st-9"
    assert seen_params and seen_params[0].get("entity_type") == "user"
    assert seen_params[0].get("entity_id") == "P-001"


def test_steward_pending_filters_by_entity(api_client):
    import ledger

    db = api_client.app.state.settings.database_path
    for sid, eid in (("st-f-1", "P-001"), ("st-f-2", "P-002")):
        ledger.upsert_steward_items(
            db,
            [
                {
                    "steward_id": sid,
                    "entity_type": "user",
                    "entity_id": eid,
                    "attribute": "phone",
                    "owner": "steward-001",
                    "deadline": "2026-12-31T00:00:00+07:00",
                    "fallback": "do not use",
                    "status": "pending_human",
                    "decision_id": f"dec-{sid}",
                }
            ],
        )

    all_items = api_client.get("/steward/pending").json()["pending"]
    assert {p["steward_id"] for p in all_items} == {"st-f-1", "st-f-2"}
    filtered = api_client.get(
        "/steward/pending", params={"entity_type": "user", "entity_id": "P-001"}
    ).json()["pending"]
    assert [p["steward_id"] for p in filtered] == ["st-f-1"]
    by_status = api_client.get(
        "/steward/pending",
        params={"status": "pending_human", "entity_id": "P-002"},
    ).json()["pending"]
    assert [p["steward_id"] for p in by_status] == ["st-f-2"]
