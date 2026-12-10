"""Hardening regressions: read-path auth, demo gating, persistent freeze,
ingest/upload limits, CSV injection, G1 AI-steward authority, 2030 dates."""

from __future__ import annotations

import httpx
from config import Settings
from fastapi.testclient import TestClient
from main import create_app


def _settings(tmp_path, **overrides):
    base = {
        "database_path": str(tmp_path / "a.db"),
        "enable_background_tasks": False,
    }
    base.update(overrides)
    return Settings(**base)


def _client(tmp_path, **overrides):
    return TestClient(create_app(_settings(tmp_path, **overrides)))


# --- read-path auth -------------------------------------------------------


def test_reads_with_pii_require_token_when_configured(tmp_path):
    c = _client(tmp_path, api_token="s3cret")
    assert c.get("/health").status_code == 200
    assert c.get("/export/user").status_code == 401
    assert c.get("/golden/user/P-001").status_code == 401
    assert c.get("/steward/pending").status_code == 401
    # static shell stays loadable so the cockpit can prompt for a token
    assert c.get("/").status_code == 200


def test_reads_pass_with_token(tmp_path):
    with _client(tmp_path, api_token="s3cret") as c:
        headers = {"Authorization": "Bearer s3cret"}
        assert c.get("/export/user", headers=headers).status_code != 401
        assert c.get("/golden/user/P-001", headers=headers).status_code != 401


# --- demo routes ----------------------------------------------------------


def test_demo_routes_off_by_default(tmp_path):
    c = _client(tmp_path)
    # Unmounted: the request never reaches the demo handler (404/405 from
    # the static mount fallthrough, but never 200).
    assert c.post("/demo/engine/stop").status_code != 200
    assert c.get("/health").status_code == 200


def test_demo_routes_on_when_enabled(tmp_path):
    c = _client(tmp_path, enable_demo_routes=True)
    assert c.post("/demo/engine/stop").status_code == 200


# --- persistent autonomy freeze ------------------------------------------


def test_autonomy_freeze_survives_restart(tmp_path):
    db = str(tmp_path / "freeze.db")
    s1 = _settings(tmp_path, database_path=db)
    with TestClient(create_app(s1)) as c1:
        assert c1.post("/api/v1/autonomy/freeze").json()["frozen"] is True
    s2 = _settings(tmp_path, database_path=db)
    with TestClient(create_app(s2)) as c2:
        assert c2.get("/api/v1/autonomy/status").json()["frozen"] is True
        assert c2.post("/api/v1/autonomy/unfreeze").json()["frozen"] is False
    s3 = _settings(tmp_path, database_path=db)
    with TestClient(create_app(s3)) as c3:
        assert c3.get("/api/v1/autonomy/status").json()["frozen"] is False


# --- ingest: signature before parse, size cap -----------------------------


def test_ingest_bad_signature_rejected_before_json_parse(tmp_path):
    c = _client(tmp_path, ingest_webhook_secret="s3cret")
    r = c.post(
        "/ingest/webhook",
        content=b"not json at all",
        headers={"Content-Type": "application/json", "X-Mosaic-Signature": "bad"},
    )
    assert r.status_code == 401


def test_ingest_oversize_body_is_413(tmp_path):
    c = _client(tmp_path, ingest_webhook_secret="s3cret")
    big = b"x" * (20 * 1024 * 1024 + 1)
    r = c.post(
        "/ingest/webhook",
        content=big,
        headers={"Content-Type": "application/json", "X-Mosaic-Signature": "bad"},
    )
    assert r.status_code == 413


# --- upload size cap --------------------------------------------------------


def test_upload_oversize_is_413(api_client):
    big = b"x" * (20 * 1024 * 1024 + 1)
    r = api_client.post("/upload", files={"file": ("big.json", big, "application/json")})
    assert r.status_code == 413


# --- CSV injection ----------------------------------------------------------


def test_csv_cell_escape():
    from routes.export import _csv_safe

    assert _csv_safe("=1+1") == "'=1+1"
    assert _csv_safe("+SUM(A1)") == "'+SUM(A1)"
    assert _csv_safe("-2+3") == "'-2+3"
    assert _csv_safe("@cmd") == "'@cmd"
    assert _csv_safe("\t=1+1") == "'\t=1+1"
    assert _csv_safe("ordinary") == "ordinary"
    assert _csv_safe(None) == ""
    assert _csv_safe(42) == "42"


# --- G1 + 2030 through the live trust-engine --------------------------------


def _fact(fact_id, attribute, value, source="ai-steward", rank=1, when="2026-10-27T09:00:00+07:00"):
    return {
        "fact_id": fact_id,
        "entity_type": "user",
        "entity_id": "P-001",
        "attribute": attribute,
        "value": value,
        "source": source,
        "source_id": f"{fact_id}-src",
        "authority_rank": rank,
        "event_time": when,
        "verified": True,
        "ttl_seconds": 31536000,
    }


def _derive(te_url, facts, policy, key):
    r = httpx.post(
        te_url,
        json={
            "decision_id": f"dec-{key}",
            "entity_type": "user",
            "entity_id": "P-001",
            "idempotency_key": f"idem-{key}",
            "payload_hash": f"hash-{key}",
            "policy_version": policy,
            "taxonomy_version": "tax-user-2026-10-27-v1",
            "candidate_facts": facts,
        },
        timeout=30,
    )
    return r.status_code, r.json()


def test_g1_retail_allows_address_but_blocks_phone(te_url):
    status, out = _derive(
        te_url,
        [_fact("faddr", "address", "1 Retail Road")],
        "pol-retail-balanced-v1",
        "g1-addr",
    )
    assert status == 200, out
    assert out["verdict"] == "published", out

    status, out = _derive(
        te_url,
        [_fact("fphone", "phone", "+84900000000")],
        "pol-retail-balanced-v1",
        "g1-phone",
    )
    assert status == 200, out
    assert out["verdict"] == "escalated", out
    conflicts = out.get("conflicts") or []
    assert any(
        c["reason_code"] == "AI_STEWARD_EXCEEDS_AUTHORITY" and c["rule_fired"] == "G1"
        for c in conflicts
    ), out
    assert out.get("golden_facts") == []


def test_g1_strict_blocks_every_ai_steward_attribute(te_url):
    status, out = _derive(
        te_url,
        [_fact("faddr", "address", "1 Strict Road")],
        "pol-strict-bcbs239-v1",
        "g1-strict",
    )
    assert status == 200, out
    assert out["verdict"] == "escalated", out
    assert any(c["rule_fired"] == "G1" for c in out.get("conflicts") or []), out


def test_derive_year_2030_is_not_out_of_range(te_url):
    status, out = _derive(
        te_url,
        [
            _fact(
                "f2030",
                "phone",
                "+84900000001",
                source="sap-like",
                when="2030-06-15T09:00:00+07:00",
            )
        ],
        "pol-2026-10-27-v1",
        "y2030",
    )
    assert status == 200, out
    assert out["verdict"] == "published", out
