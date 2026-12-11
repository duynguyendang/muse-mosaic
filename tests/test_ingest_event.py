"""POST /ingest/event: synchronous real-time single-event ingest.

Covers the fail-closed contract: clean publish + downstream allow, conflict
quarantine + downstream stop, incremental linking without entity_id,
ambiguous multi-entity 409 with zero golden writes, matcher-unavailable
isolation, Bearer auth, and the frozen response contract + validation.
"""

from __future__ import annotations

import pytest


@pytest.fixture()
def matching_client(te_url, matching_engine, tmp_path):
    from conftest import make_api_client

    with make_api_client(te_url, tmp_path, matching_service_url=matching_engine) as client:
        yield client


def _event(**overrides):
    payload = {
        "entity_type": "user",
        "entity_id": "P-001",
        "source": "sap-like",
        "source_id": "evt-1",
        "authority_rank": 1,
        "event_time": "2026-10-27T09:00:00+07:00",
        "verified": True,
        "ttl_seconds": 31536000,
        "attributes": {"phone": "+84911111111", "email": "an@example.com"},
    }
    payload.update(overrides)
    return payload


def test_ingest_event_clean_publishes_golden_and_downstream_allows(api_client):
    response = api_client.post("/ingest/event", json=_event())
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["entity_id"] == "P-001"
    assert body["verdict"] == "published", body
    assert body["golden"]["attributes"]["phone"]["value"] == "+84911111111"

    downstream = api_client.get(
        "/downstream/otp", params={"entity_type": "user", "entity_id": "P-001", "field": "phone"}
    )
    assert downstream.status_code == 200, downstream.text
    answer = downstream.json()
    assert answer["answer"] == "golden"
    assert answer["value"] == "+84911111111"
    assert answer["lineage"]


def test_ingest_event_conflict_quarantines_and_downstream_stops(api_client):
    first = api_client.post("/ingest/event", json=_event())
    assert first.json()["verdict"] == "published"

    conflict = api_client.post(
        "/ingest/event",
        json=_event(
            source_id="evt-2",
            idempotency_key="evt-conflict-2",
            attributes={"phone": "+84922222222"},
        ),
    )
    assert conflict.status_code == 200, conflict.text
    body = conflict.json()
    assert body["verdict"] == "escalated", body
    assert body["steward_queue"]

    downstream = api_client.get(
        "/downstream/otp", params={"entity_type": "user", "entity_id": "P-001", "field": "phone"}
    )
    answer = downstream.json()
    assert answer["answer"] == "no_trusted_value"
    assert answer["reason"] == "FIELD_WITHHELD"

    # Clean attributes from the first event remain in the golden.
    import ledger

    db = api_client.app.state.settings.database_path
    golden = ledger.fetch_latest_golden(db, "user", "P-001")
    assert golden is not None
    assert golden["attributes"]["email"]["value"] == "an@example.com"


def test_ingest_event_incremental_match_links_existing_entity(matching_client):
    first = matching_client.post(
        "/ingest/event",
        json=_event(
            entity_id="P-100",
            attributes={"email": "shared@example.com", "phone": "+84900000001"},
        ),
    )
    assert first.status_code == 200, first.text

    payload = _event(
        entity_id=None,
        source_id="evt-link-2",
        idempotency_key="evt-link-2",
        attributes={"email": "shared@example.com"},
    )
    del payload["entity_id"]
    linked = matching_client.post("/ingest/event", json=payload)
    assert linked.status_code == 200, linked.text
    body = linked.json()
    assert body["entity_id"] == "P-100", body
    assert body["incremental_match"]["status"] == "ok"


def test_ingest_event_ambiguous_multi_cluster_fails_closed(matching_client):
    for entity_id, phone in (("P-200", "+84900000001"), ("P-201", "+84900000002")):
        seeded = matching_client.post(
            "/ingest/event",
            json=_event(
                entity_id=entity_id,
                source_id=f"seed-{entity_id}",
                idempotency_key=f"seed-{entity_id}",
                attributes={"email": "shared@example.com", "phone": phone},
            ),
        )
        assert seeded.status_code == 200, seeded.text

    payload = _event(
        source_id="evt-amb",
        idempotency_key="evt-amb",
        attributes={"email": "shared@example.com"},
    )
    del payload["entity_id"]
    response = matching_client.post("/ingest/event", json=payload)
    assert response.status_code == 409, response.text

    import hashlib

    import ledger

    sha12 = hashlib.sha256(b"user|sap-like|evt-amb|email=shared@example.com").hexdigest()[:12]
    db = matching_client.app.state.settings.database_path
    assert ledger.fetch_latest_golden(db, "user", f"ev-{sha12}") is None


def test_ingest_event_matcher_unavailable_isolates_new_entity(api_client):
    # api_client has no reachable matching-engine: incremental is unavailable,
    # so the event must isolate under a fresh ev- entity instead of merging.
    first = api_client.post(
        "/ingest/event",
        json=_event(
            entity_id="P-300",
            attributes={"email": "iso@example.com", "phone": "+84900000001"},
        ),
    )
    assert first.status_code == 200, first.text

    payload = _event(
        source_id="evt-iso-2",
        idempotency_key="evt-iso-2",
        attributes={"email": "iso@example.com", "phone": "+84900000009"},
    )
    del payload["entity_id"]
    isolated = api_client.post("/ingest/event", json=payload)
    assert isolated.status_code == 200, isolated.text
    body = isolated.json()
    assert body["incremental_match"]["status"] == "unavailable", body
    assert body["entity_id"].startswith("ev-")
    assert body["entity_id"] != "P-300"

    import ledger

    db = api_client.app.state.settings.database_path
    golden = ledger.fetch_latest_golden(db, "user", "P-300")
    assert golden is not None
    assert golden["attributes"]["phone"]["value"] == "+84900000001"


def test_ingest_event_requires_bearer_token_when_configured(te_url, tmp_path):
    from config import Settings
    from fastapi.testclient import TestClient
    from main import create_app

    settings = Settings(
        database_path=str(tmp_path / "auth.db"),
        api_token="s3cret",
        trust_engine_url=te_url,
        enable_background_tasks=False,
    )
    client = TestClient(create_app(settings))
    assert client.post("/ingest/event", json=_event()).status_code == 401
    with client:
        ok = client.post("/ingest/event", json=_event(), headers={"Authorization": "Bearer s3cret"})
    assert ok.status_code == 200, ok.text


def test_ingest_event_response_contract_and_validation(api_client):
    response = api_client.post("/ingest/event", json=_event())
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {
        "entity_id",
        "decision_id",
        "verdict",
        "golden",
        "conflicts",
        "steward_queue",
        "incremental_match",
        "total_latency_ms",
    }
    assert set(body["incremental_match"]) == {
        "status",
        "affected_clusters",
        "candidates_considered",
        "latency_ms",
    }
    assert isinstance(body["total_latency_ms"], (int, float))

    # Unknown attribute (outside the incremental map) -> 422.
    unknown = api_client.post(
        "/ingest/event",
        json=_event(
            entity_id="P-400",
            idempotency_key="evt-bad-attr",
            attributes={"nickname": "An"},
        ),
    )
    assert unknown.status_code == 422

    # Non-active policy_version -> 422.
    wrong_policy = api_client.post(
        "/ingest/event",
        json=_event(entity_id="P-401", idempotency_key="evt-bad-pol", policy_version="pol-nope-v9"),
    )
    assert wrong_policy.status_code == 422

    # Naive event_time (no timezone) -> 422.
    naive = api_client.post(
        "/ingest/event",
        json=_event(
            entity_id="P-402", idempotency_key="evt-bad-time", event_time="2026-10-27T09:00:00"
        ),
    )
    assert naive.status_code == 422
