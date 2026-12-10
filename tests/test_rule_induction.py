"""G5 induction loop (T10): conflict -> labels -> draft -> promote -> publish.

Seeded ledger facts carry the unmapped category "Smartphones" (one-typo
variant of the taxonomy term "Smartphone"); accepted merge proposals boost
support, a rejected one is a counterexample. Promotion writes a new
taxonomy version (synonym), after which the same resolve publishes — all
in mock mode, i.e. zero LLM calls.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import ledger


def _seed_ledger(db: str) -> None:
    connection = ledger.connect(db)
    try:
        with connection:
            for i, eid in enumerate(("prod-a", "prod-b")):
                connection.execute(
                    """
                    INSERT INTO candidate_facts
                      (fact_id, entity_type, entity_id, attribute, value, source,
                       source_id, authority_rank, event_time, verified, ttl_seconds)
                    VALUES (?, 'product', ?, 'category', 'Smartphones', 'pim-like',
                            ?, 1, '2026-10-27T09:00:00+07:00', 1, 3600)
                    """,
                    (f"fact-seed-{i}", eid, f"seed-{i}"),
                )
    finally:
        connection.close()
    # Human labels: two accepted mentions (support), one rejected (counterexample).
    for pid, status in (
        ("mp-acc-1", "accepted"),
        ("mp-acc-2", "accepted"),
        ("mp-rej-1", "rejected"),
    ):
        ledger.record_merge_proposal(
            db,
            proposal_id=pid,
            entity_type="product",
            left_cluster=f"L-{pid}",
            right_cluster=f"R-{pid}",
            left_docs=[{"document_id": pid, "fields": {"category": {"value": "Smartphones"}}}],
            right_docs=[],
            confidence="high",
            tier="semantic_only",
            name_score=None,
            address_score=None,
            reason="seed",
            model="mock",
            policy_version="pol-product-2026-10-27-v1",
            created_at="2026-10-27T09:00:00+07:00",
        )
        if status == "accepted":
            ledger.decide_merge_proposal(db, pid, decision="accepted", resolved_by="seed")
        else:
            ledger.decide_merge_proposal(db, pid, decision="rejected", resolved_by="seed")


def test_induction_loop_promotes_and_publishes(
    trust_engine_binary, mkit_bin, tmp_path, monkeypatch
):
    from conftest import TrustEngine, make_api_client

    tax_dir = tmp_path / "taxonomy"
    tax_dir.mkdir()
    src = Path(__file__).resolve().parents[1] / "data" / "mock" / "taxonomy"
    for path in src.glob("*.json"):
        shutil.copy(path, tax_dir / path.name)
    monkeypatch.setenv("TAXONOMY_DIR", str(tax_dir))

    engine = TrustEngine(trust_engine_binary, mkit_bin).start()
    try:
        with make_api_client(engine.url, tmp_path) as client:
            db = client.app.state.settings.database_path
            _seed_ledger(db)

            run = client.post("/api/v1/induction/run")
            assert run.status_code == 200, run.text
            payload = run.json()
            assert payload["drafts_created"] >= 1, payload
            draft = payload["drafts"][0]
            assert draft["from_value"] == "Smartphones"
            assert draft["to_value"] == "Smartphone"
            assert draft["support"] > draft["counterexamples"], draft
            assert draft["shadow"]["available"] is True, draft
            assert draft["shadow"]["estimated_flips"] >= 1, draft

            promoted = client.post(
                f"/api/v1/induction/{draft['draft_id']}/promote", json={"by": "tester"}
            )
            assert promoted.status_code == 200, promoted.text
            assert promoted.json()["status"] == "promoted"
            new_version = promoted.json()["taxonomy_version"]
            assert (tax_dir / f"{new_version}.json").exists()

            # The same raw value now canonicalizes through the new synonym and
            # publishes in mock mode (zero LLM calls), as canonical term.
            resolved = client.post(
                "/resolve",
                json={
                    "work_id": "w-induction",
                    "entity_type": "product",
                    "entity_id": "prod-a",
                    "idempotency_key": "induction-resolve-1",
                    "fragments": [
                        {
                            "source": "pim-like",
                            "source_id": "pim-ind-1",
                            "attribute": "category",
                            "value": "Smartphones",
                            "authority_rank": 1,
                            "event_time": "2026-10-27T09:00:00+07:00",
                            "verified": True,
                            "ttl_seconds": 3600,
                        }
                    ],
                },
            )
            assert resolved.status_code == 200, resolved.text
            out = resolved.json()
            assert out["verdict"] == "published", out
            assert out["golden"]["attributes"]["category"]["value"] == "Smartphone"
    finally:
        engine.stop()


def test_promote_refuses_when_counterexamples_dominate(api_client):
    """Seeded only with rejections: the draft is created but promotion is gated."""
    db = api_client.app.state.settings.database_path
    _seed_ledger(db)
    # Flip the ledger to rejection-heavy for product/Smartphones.
    connection = ledger.connect(db)
    try:
        with connection:
            connection.execute(
                "UPDATE merge_proposals SET status = 'rejected' WHERE proposal_id LIKE 'mp-acc%'"
            )
    finally:
        connection.close()

    run = api_client.post("/api/v1/induction/run")
    assert run.status_code == 200, run.text
    drafts = run.json()["drafts"]
    assert drafts, run.json()
    refused = api_client.post(
        f"/api/v1/induction/{drafts[0]['draft_id']}/promote", json={"by": "tester"}
    )
    assert refused.status_code == 409


def test_gather_patterns_token_boundary_no_false_substring(api_client):
    """ "men" must not count proposals about "women"/"amendment"; exact token counts."""
    import rule_induction
    from schemas import Taxonomy

    db = api_client.app.state.settings.database_path
    connection = ledger.connect(db)
    try:
        with connection:
            for i, eid in enumerate(("prod-m1", "prod-m2")):
                connection.execute(
                    """
                    INSERT INTO candidate_facts
                      (fact_id, entity_type, entity_id, attribute, value, source,
                       source_id, authority_rank, event_time, verified, ttl_seconds)
                    VALUES (?, 'product', ?, 'category', 'men', 'pim-like',
                            ?, 1, '2026-10-27T09:00:00+07:00', 1, 3600)
                    """,
                    (f"fact-men-{i}", eid, f"seed-men-{i}"),
                )
    finally:
        connection.close()

    def _proposal(pid, docs):
        ledger.record_merge_proposal(
            db,
            proposal_id=pid,
            entity_type="product",
            left_cluster=f"L-{pid}",
            right_cluster=f"R-{pid}",
            left_docs=docs,
            right_docs=[],
            confidence="high",
            tier="semantic_only",
            name_score=None,
            address_score=None,
            reason="seed",
            model="mock",
            policy_version="pol-product-2026-10-27-v1",
            created_at="2026-10-27T09:00:00+07:00",
        )

    _proposal("mp-men-women", [{"fields": {"category": {"value": "women"}}}])
    _proposal("mp-men-amend", [{"fields": {"category": {"value": "amendment"}}}])
    _proposal("mp-men-exact-acc", [{"fields": {"category": {"value": "Men"}}}])
    _proposal("mp-men-exact-rej", [{"fields": {"category": {"value": "men"}}}])
    ledger.decide_merge_proposal(db, "mp-men-women", decision="accepted", resolved_by="seed")
    ledger.decide_merge_proposal(db, "mp-men-amend", decision="accepted", resolved_by="seed")
    ledger.decide_merge_proposal(db, "mp-men-exact-acc", decision="accepted", resolved_by="seed")
    ledger.decide_merge_proposal(db, "mp-men-exact-rej", decision="rejected", resolved_by="seed")

    taxonomy = Taxonomy(
        taxonomy_version="tax-test-men",
        entity_type="product",
        terms=[{"term": "Mens", "synonyms": []}],
    )
    patterns = rule_induction.gather_patterns(
        api_client.app.state.settings, {"tax-test-men": taxonomy}
    )
    men = [p for p in patterns if p["from_value"] == "men"]
    assert men, patterns
    assert men[0]["accepted_proposals"] == 1  # only the exact-token "Men" proposal
    assert men[0]["rejected_proposals"] == 1
