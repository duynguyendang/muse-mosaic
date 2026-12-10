"""Tier-1 AI steward (T8): approval, G1 gate, strict profile, breaker, migration.

The model is faked through the injectable model_caller; the trust-engine is
real (in-process manglekit behind the live te_url fixture).
"""

from __future__ import annotations

import asyncio

import ledger


def _policies(*versions: str) -> dict:
    from conftest import _composed_policy_dir
    from policies import Policy

    base = _composed_policy_dir() / "user"
    policies = {}
    for version in versions:
        policies[version] = Policy.model_validate_json((base / f"{version}.json").read_text())
    # steward_service/ai_steward consume the flat entity->active-policy map;
    # each test pins exactly one active version per entity.
    assert len(policies) == 1
    return {"user": next(iter(policies.values()))}


def _insert_item(api_client, steward_id: str, attribute: str, status: str = "pending_ai"):
    db = api_client.app.state.settings.database_path
    ledger.upsert_steward_items(
        db,
        [
            {
                "steward_id": steward_id,
                "entity_type": "user",
                "entity_id": "P-001",
                "attribute": attribute,
                "owner": "steward-001",
                "deadline": "2026-12-31T00:00:00+07:00",
                "fallback": "do not use downstream",
                "status": status,
                "decision_id": f"dec-{steward_id}",
                "tier": "ai",
            }
        ],
    )
    item = ledger.fetch_steward(db, steward_id)
    assert item is not None
    return item


def _approve_caller(value: str):
    async def caller(context):
        return {
            "action": "approve",
            "value": value,
            "evidence_fact_ids": [],
            "rationale": "Evidence supports this value.",
            "recommended_action_for_human": None,
        }

    return caller


def _steward(api_client, policies, caller):
    from ai_steward import AiSteward

    settings = api_client.app.state.settings
    return AiSteward(
        settings,
        policies,
        getattr(api_client.app.state, "taxonomies", None),
        getattr(api_client.app.state, "expected_structures", None),
        model_caller=caller,
    )


def test_ai_approves_address_under_retail(api_client):
    item = _insert_item(api_client, "st-ai-addr", "address")
    steward = _steward(
        api_client, _policies("pol-retail-balanced-v1"), _approve_caller("1 Retail Road")
    )
    result = asyncio.run(steward.run_item(item, "auto"))
    assert result["status"] == "ai_resolved", result
    db = api_client.app.state.settings.database_path
    stored = ledger.fetch_steward(db, "st-ai-addr")
    assert stored["status"] == "ai_resolved"
    assert stored["ai_verdict"] == "approve"
    golden = ledger.fetch_latest_golden(db, "user", "P-001")
    assert golden is not None
    assert golden["attributes"]["address"]["value"] == "1 Retail Road"


def test_ai_phone_blocked_by_g1_under_retail(api_client):
    item = _insert_item(api_client, "st-ai-phone", "phone")
    steward = _steward(
        api_client, _policies("pol-retail-balanced-v1"), _approve_caller("+84900000000")
    )
    result = asyncio.run(steward.run_item(item, "auto"))
    assert result["status"] == "pending_human", result
    db = api_client.app.state.settings.database_path
    stored = ledger.fetch_steward(db, "st-ai-phone")
    assert stored["status"] == "pending_human"
    assert stored["ai_verdict"] == "escalate_to_human"
    assert "G1" in (stored["ai_rationale"] or "")
    assert ledger.fetch_latest_golden(db, "user", "P-001") is None


def test_ai_always_escalates_under_strict(api_client):
    item = _insert_item(api_client, "st-ai-strict", "address")
    steward = _steward(
        api_client, _policies("pol-strict-bcbs239-v1"), _approve_caller("1 Strict Road")
    )
    result = asyncio.run(steward.run_item(item, "auto"))
    assert result["status"] == "pending_human", result
    db = api_client.app.state.settings.database_path
    stored = ledger.fetch_steward(db, "st-ai-strict")
    assert stored["status"] == "pending_human"
    assert "G1" in (stored["ai_rationale"] or "")


def test_ai_suggest_records_verdict_without_publishing(api_client):
    item = _insert_item(api_client, "st-ai-suggest", "address")
    steward = _steward(
        api_client, _policies("pol-retail-balanced-v1"), _approve_caller("2 Suggest Ave")
    )
    result = asyncio.run(steward.run_item(item, "suggest"))
    assert result["status"] == "pending_human", result
    db = api_client.app.state.settings.database_path
    stored = ledger.fetch_steward(db, "st-ai-suggest")
    assert stored["ai_verdict"] == "approve"
    assert ledger.fetch_latest_golden(db, "user", "P-001") is None


def test_human_overturn_trips_breaker_and_persists_freeze(api_client):
    db = api_client.app.state.settings.database_path
    for i in range(20):
        sid = f"st-ai-sample-{i:02d}"
        _insert_item(api_client, sid, "address")
        ledger.record_ai_verdict(
            db,
            sid,
            verdict="approve",
            rationale="sampled",
            evidence_ids=[],
            status="ai_resolved",
            audit_sampled=True,
        )
    stats = ledger.ai_overturn_stats(db)
    assert stats == {"overturned": 0, "sampled_total": 20}

    response = api_client.post("/steward/st-ai-sample-00/reject")
    assert response.status_code == 200, response.text
    assert response.json()["breaker_tripped"] is True
    assert api_client.app.state.autonomy_frozen is True
    assert ledger.get_runtime_flag(db, "autonomy_frozen") == "true"


def test_auto_mode_reject_escalates_to_human(api_client):
    """Terminal AI actions never self-execute: reject escalates even in auto.

    Guards two invariants: (a) Datalog G1 authority cannot be bypassed by an
    autonomous reject on critical/strict attributes, and (b) the sampled
    overturn breaker stats (status in rejected/split) are never polluted by
    AI self-rejections.
    """

    async def reject_caller(context):
        return {
            "action": "reject",
            "value": None,
            "evidence_fact_ids": [],
            "rationale": "The disputed value should be rejected.",
            "recommended_action_for_human": "Reject.",
        }

    for sid, attribute, version in (
        ("st-ai-rej-phone", "phone", "pol-retail-balanced-v1"),
        ("st-ai-rej-strict", "address", "pol-strict-bcbs239-v1"),
    ):
        item = _insert_item(api_client, sid, attribute)
        steward = _steward(api_client, _policies(version), reject_caller)
        result = asyncio.run(steward.run_item(item, "auto"))
        assert result["status"] == "pending_human", result
        db = api_client.app.state.settings.database_path
        stored = ledger.fetch_steward(db, sid)
        assert stored["status"] == "pending_human"
        assert stored["ai_verdict"] == "reject"


def test_dry_run_derive_includes_stored_facts(api_client):
    """Dry-run must see the same stored fact set the live derive will see.

    A stored rank-1 verified phone is already on file; the AI proposes a
    different phone. A single-fact dry-run would wrongly publish — the
    full fact-set parity dry-run must surface the C1 cluster conflict.
    """
    item = _insert_item(api_client, "st-ai-dry", "phone")
    db = api_client.app.state.settings.database_path
    from datetime import UTC, datetime

    now_iso = datetime.now(UTC).isoformat()
    connection = ledger.connect(db)
    try:
        with connection:
            connection.execute(
                """
                INSERT INTO candidate_facts
                  (fact_id, entity_type, entity_id, attribute, value, source,
                   source_id, authority_rank, event_time, verified, ttl_seconds)
                VALUES (?, 'user', 'P-001', 'phone', '+84911111111', 'crm',
                        'seed-1', 1, ?, 1, 86400)
                """,
                ("fact-stored-1", now_iso),
            )
    finally:
        connection.close()

    steward = _steward(
        api_client, _policies("pol-retail-balanced-v1"), _approve_caller("+84922222222")
    )
    dry = asyncio.run(steward.dry_run_derive(item, "+84922222222"))
    assert dry["verdict"] == "escalated", dry
    assert any(c.get("rule_fired") == "C1" for c in dry.get("conflicts") or []), dry


def test_steward_queue_migration_preserves_old_rows(tmp_path):
    db = str(tmp_path / "old.db")
    connection = ledger.connect(db)
    try:
        with connection:
            connection.execute("""
                CREATE TABLE steward_queue (
                  steward_id TEXT PRIMARY KEY, entity_type TEXT NOT NULL,
                  entity_id TEXT NOT NULL, attribute TEXT NOT NULL,
                  owner TEXT NOT NULL, deputy TEXT, deadline TEXT NOT NULL,
                  fallback TEXT NOT NULL, status TEXT NOT NULL,
                  decision_id TEXT NOT NULL, suggested_action TEXT
                )
                """)
            connection.execute(
                "INSERT INTO steward_queue VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    "st-old",
                    "user",
                    "P-9",
                    "phone",
                    "steward-001",
                    None,
                    "2026-12-31T00:00:00+07:00",
                    "fallback",
                    "pending",
                    "dec-old",
                    None,
                ),
            )
    finally:
        connection.close()

    ledger.init_db(db)  # idempotent upgrade
    ledger.init_db(db)  # second run is a no-op

    item = ledger.fetch_steward(db, "st-old")
    assert item is not None and item["status"] == "pending"
    assert item["tier"] == "human"
    assert item["audit_sampled"] == 0
    pending = ledger.fetch_pending_stewards(db)
    assert [p["steward_id"] for p in pending] == ["st-old"]
    ai_pending = ledger.fetch_pending_stewards(db, tier="ai")
    assert ai_pending == []
