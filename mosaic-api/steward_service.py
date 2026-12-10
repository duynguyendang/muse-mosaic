"""Steward business logic, extracted from the HTTP routes (T5).

Everything here is transport-free: functions take ``(settings, policies,
taxonomies, expected_structures)`` instead of a FastAPI ``Request``, so the
human route, the Tier-1 AI steward and tests all drive the exact same code
path. HTTP-layer validation stays in ``routes/steward.py``.

Human-actionable statuses are 'pending' (legacy human tickets) and
'pending_human' (Tier-1 AI escalations). 'ai_resolved' items may additionally
be overturned by a human via reject/split, which feeds the audit breaker.
"""

from __future__ import annotations

import hashlib
import json as jsonlib
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import ledger
from config import Settings
from fastapi import HTTPException
from ingest import normalize_value
from policies import PolicyError, active_version
from publisher import (
    EngineUnavailableError,
    IdempotencyConflictError,
    decision_id_for,
    resolve_flow,
    utcnow_iso,
)
from routes.deps import _row_to_fact, _write_taxonomy_version
from schemas import Fragment, ResolveRequest, StewardSplitRequest
from taxonomies import default_version, load_taxonomies

HUMAN_ACTIONABLE_STATUSES = ("pending", "pending_human")

logger = logging.getLogger("mosaic-api")


async def _notify_trust_taxonomy_reload(settings: Settings) -> None:
    """Tell the trust-engine to pick up the just-written taxonomy version.

    Best-effort: the engine's ticker/throttled recheck is the backstop, so a
    missed notification degrades to a <=2s delay, never incorrectness.
    """
    import httpx

    parts = urlsplit(settings.trust_engine_url)
    url = urlunsplit((parts.scheme, parts.netloc, "/reload-taxonomies", "", ""))
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            await client.post(url)
    except Exception as exc:  # noqa: BLE001 - backstop reload covers this
        logger.warning("taxonomy reload notification failed: %s", exc)


def require_human_actionable(item: dict[str, Any], steward_id: str) -> None:
    if item["status"] not in HUMAN_ACTIONABLE_STATUSES:
        raise HTTPException(
            status_code=409,
            detail=f"steward item {steward_id} is {item['status']}, not pending",
        )


def _maybe_trip_breaker(settings: Settings, was_ai_resolved: bool) -> bool:
    """After a human overturn, freeze autonomy if sampled AI decisions fail."""
    if not was_ai_resolved:
        return False
    return ledger.check_ai_overturn_breaker(settings.database_path)


async def steward_derive(
    settings: Settings,
    policies: dict,
    taxonomies: dict | None,
    expected_structures: dict | None,
    item: dict[str, Any],
    value: str,
    new_status: str,
    *,
    source: str,
    source_id: str,
    engine_killed: bool = False,
) -> dict[str, Any]:
    """A steward decision is a new fact, triggering re-derivation."""
    entity_type, entity_id = item["entity_type"], item["entity_id"]
    stored_facts = ledger.fetch_candidate_facts(settings.database_path, entity_type, entity_id)
    fragments = [Fragment.model_validate(_row_to_fact(row)) for row in stored_facts]
    approved_value = normalize_value(item["attribute"], value)
    fragments.append(
        Fragment(
            source=source,
            source_id=source_id,
            attribute=item["attribute"],
            value=approved_value,
            authority_rank=1,
            event_time=datetime.now(UTC).isoformat(),
            verified=True,
            ttl_seconds=86400,
        )
    )
    # The steward just adjudicated this attribute: unverified claims that
    # contradict the approved value were reviewed and overruled. Carrying
    # them into this re-derivation would re-escalate the exact question just
    # answered (an infinite approve loop with the gap never clearing), so
    # they are set aside for this derivation only. Nothing is deleted: the
    # fragments stay in the ledger, and the exclusion is reported on the
    # response so the decision trail stays complete.
    overruled = [
        f
        for f in fragments
        if f.attribute == item["attribute"]
        and not f.verified
        and str(f.value) != str(approved_value)
    ]
    overruled_ids = {(f.source, f.source_id) for f in overruled}
    if overruled_ids:
        fragments = [f for f in fragments if (f.source, f.source_id) not in overruled_ids]
    steward_request = ResolveRequest(
        work_id=f"steward-{item['steward_id']}",
        entity_type=entity_type,
        entity_id=entity_id,
        idempotency_key=f"{item['decision_id']}-{new_status}-{item['steward_id']}",
        fragments=fragments,
    )
    # Flat re-derive like /resolve (no expected structure): the approve path
    # republishes what the engine derives; whole-document validation lives
    # on /build, which supplies an explicit structure. (expected_structures
    # is accepted for signature symmetry with the accept-taxonomy flow and
    # deliberately not applied here, matching the historical human path.)
    expected_structure = None
    try:
        response, proposal = await resolve_flow(
            steward_request,
            settings,
            policies,
            taxonomies,
            expected_structure=expected_structure,
            engine_killed=engine_killed,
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
                "fail_closed": True,
            },
        ) from exc
    ledger.update_steward_status(settings.database_path, item["steward_id"], new_status)
    superseded = ledger.supersede_sibling_stewards(
        settings.database_path,
        item["entity_type"],
        item["entity_id"],
        item["attribute"],
        item["steward_id"],
    )
    payload = response.model_dump(mode="json")
    payload["proposal"] = proposal.model_dump(mode="json")
    payload["steward_item"] = item["steward_id"]
    payload["superseded_stewards"] = superseded
    payload["overruled_claims"] = [
        {"source": src, "source_id": sid, "attribute": item["attribute"]}
        for src, sid in sorted(overruled_ids)
    ]
    return payload


def reject_steward(settings: Settings, steward_id: str) -> dict[str, Any]:
    """Reject one human-actionable item, or overturn an AI-resolved one."""
    item = ledger.fetch_steward(settings.database_path, steward_id)
    if item is None:
        raise HTTPException(status_code=404, detail=f"steward item {steward_id} not found")
    was_ai_resolved = item["status"] == "ai_resolved"
    if not was_ai_resolved:
        require_human_actionable(item, steward_id)
    ledger.update_steward_status(settings.database_path, steward_id, "rejected")
    item = ledger.fetch_steward(settings.database_path, steward_id) or {}
    superseded = ledger.supersede_sibling_stewards(
        settings.database_path,
        item.get("entity_type", ""),
        item.get("entity_id", ""),
        item.get("attribute", ""),
        steward_id,
    )
    breaker_tripped = _maybe_trip_breaker(settings, was_ai_resolved)
    return {
        "steward_id": steward_id,
        "status": "rejected",
        "superseded_stewards": superseded,
        "breaker_tripped": breaker_tripped,
    }


async def steward_accept_taxonomy(
    settings: Settings,
    policies: dict,
    taxonomies: dict | None,
    expected_structures: dict | None,
    steward_id: str,
    acceptance: Any,
    *,
    engine_killed: bool = False,
    on_taxonomies_refreshed: Callable[[dict], None] | None = None,
) -> dict[str, Any]:
    """Accept a suggested taxonomy term (steward-only, single-use).

    Bound to one exact suggested action and one taxonomy version. Creates the
    new taxonomy version file, then runs an explicit re-derive under it.
    AI may propose but never accepts its own suggestion; a missing or
    mismatched binding fails closed.
    """
    item = ledger.fetch_steward(settings.database_path, steward_id)
    if item is None:
        raise HTTPException(status_code=404, detail=f"steward item {steward_id} not found")
    require_human_actionable(item, steward_id)
    if not item.get("suggested_action") or item["suggested_action"] != acceptance.action:
        raise HTTPException(
            status_code=422,
            detail="acceptance is not bound to this item's exact suggested action",
        )

    current_taxonomies = taxonomies or load_taxonomies()
    base = current_taxonomies.get(default_version(current_taxonomies, item["entity_type"]))
    if base is None:
        raise HTTPException(status_code=422, detail="no taxonomy to extend")
    try:
        new_version = _write_taxonomy_version(
            current_taxonomies, base, acceptance.action, acceptance.taxonomy_version
        )
    except (ValueError, OSError) as exc:
        raise HTTPException(
            status_code=422, detail=f"cannot create taxonomy version: {exc}"
        ) from exc
    # Refresh the in-memory store so the re-derive sees the new version.
    refreshed = load_taxonomies()
    if on_taxonomies_refreshed is not None:
        on_taxonomies_refreshed(refreshed)
    await _notify_trust_taxonomy_reload(settings)

    stored_facts = ledger.fetch_candidate_facts(
        settings.database_path, item["entity_type"], item["entity_id"]
    )
    fragments = [Fragment.model_validate(_row_to_fact(row)) for row in stored_facts]
    entity_type, entity_id = item["entity_type"], item["entity_id"]
    re_request = ResolveRequest(
        work_id=f"steward-{steward_id}-accept",
        entity_type=entity_type,
        entity_id=entity_id,
        idempotency_key=f"{item['decision_id']}-accept-{steward_id}",
        fragments=fragments,
    )
    try:
        response, _proposal = await resolve_flow(
            re_request,
            settings,
            policies,
            refreshed,
            taxonomy_version=new_version,
            expected_structure=(expected_structures or {}).get(entity_type),
            engine_killed=engine_killed,
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"re-derive failed: {exc}") from exc
    ledger.update_steward_status(settings.database_path, steward_id, "accepted")
    payload = response.model_dump(mode="json")
    payload["taxonomy_version"] = new_version
    payload["accepted_action"] = acceptance.action
    return payload


def _fetch_split_source(
    settings: Settings, steward_id: str, body: dict[str, Any]
) -> tuple[dict[str, Any], Any, str, str, dict[str, Any], dict[str, Any]]:
    """Validate the split request and load the steward item + golden versions."""
    try:
        split_request = StewardSplitRequest.model_validate(body)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    item = ledger.fetch_steward(settings.database_path, steward_id)
    if item is None:
        raise HTTPException(status_code=404, detail=f"steward item {steward_id} not found")
    if item["status"] not in ("pending", "pending_human", "approved", "ai_resolved"):
        raise HTTPException(
            status_code=409,
            detail=f"steward item {steward_id} is {item['status']}; "
            "split requires a pending, approved, or AI-resolved item",
        )
    entity_type, entity_id = item["entity_type"], item["entity_id"]
    target = ledger.fetch_latest_golden(settings.database_path, entity_type, entity_id)
    versions: list[dict[str, Any]] = []
    connection = ledger.connect(settings.database_path)
    try:
        rows = connection.execute(
            """
            SELECT * FROM golden_records
            WHERE entity_type = ? AND entity_id = ? ORDER BY version
            """,
            (entity_type, entity_id),
        ).fetchall()
        versions = [dict(row) for row in rows]
    finally:
        connection.close()
    wanted = [row for row in versions if row["version"] == split_request.restore_version]
    if not wanted:
        raise HTTPException(
            status_code=404,
            detail=f"version {split_request.restore_version} not found for "
            f"{entity_type}/{entity_id}",
        )
    restored_attrs = wanted[0]["attributes"]
    if isinstance(restored_attrs, str):
        restored_attrs = jsonlib.loads(restored_attrs)
    target_attrs = target["attributes"] if target else {}
    if isinstance(target_attrs, str):
        target_attrs = jsonlib.loads(target_attrs)
    return (
        item,
        split_request,
        entity_type,
        entity_id,
        target or {},
        {"restored": restored_attrs, "latest": target_attrs},
    )


def _build_split_restored(
    steward_id: str,
    split_request,
    policy,
    taxonomy_version: str,
    restored_attrs: dict[str, Any],
) -> dict[str, Any]:
    """Re-stamp one restored version as new winner facts (rule SPLIT)."""
    restored: dict[str, Any] = {}
    for attribute, value in restored_attrs.items():
        restored[attribute] = {
            "value": value["value"],
            "winner_fact_id": f"split-{steward_id}",
            "loser_fact_ids": [],
            "rule_fired": "SPLIT",
            "policy_version": policy.policy_version,
            "taxonomy_version": taxonomy_version,
            "lineage": (f"split restore v{split_request.restore_version} " f"via {steward_id}"),
        }
    return restored


def latest_version_of(settings: Settings, entity_type: str, entity_id: str) -> int:
    """Latest golden version number, 0 when no golden exists yet."""
    target = ledger.fetch_latest_golden(settings.database_path, entity_type, entity_id)
    return target["version"] if target else 0


def _insert_split_golden(
    settings: Settings,
    entity_type: str,
    entity_id: str,
    steward_id: str,
    decision_id: str,
    policy_version: str,
    taxonomy_version: str | None,
    created_at: str,
    restored: dict[str, Any],
    latest_attrs: dict[str, Any],
    restore_version: int,
) -> tuple[str, int]:
    """INSERT the restored golden version + superseded-prev tombstones."""
    withdrawn = [attr for attr in latest_attrs if attr not in restored]
    connection = ledger.connect(settings.database_path)
    try:
        with connection:
            latest_version = latest_version_of(settings, entity_type, entity_id)
            golden_id = f"golden-{decision_id}"
            restored_json = jsonlib.dumps(restored, sort_keys=True, ensure_ascii=False)
            connection.execute(
                """
                INSERT INTO golden_records
                  (golden_id, entity_type, entity_id, version, attributes,
                   decision_id, policy_version, taxonomy_version,
                   content_sha256, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    golden_id,
                    entity_type,
                    entity_id,
                    latest_version + 1,
                    restored_json,
                    decision_id,
                    policy_version,
                    taxonomy_version or None,
                    hashlib.sha256(restored_json.encode("utf-8")).hexdigest(),
                    created_at,
                    created_at,
                ),
            )
            for attribute, value in latest_attrs.items():
                prev_winner = (value or {}).get("winner_fact_id")
                if not prev_winner:
                    continue
                current_winner = (restored.get(attribute) or {}).get("winner_fact_id")
                if current_winner != prev_winner or attribute in withdrawn:
                    ledger.insert_tombstone(
                        connection,
                        f"tb-{decision_id}-{prev_winner}-split",
                        prev_winner,
                        golden_id,
                        decision_id,
                        "superseded-by-split",
                    )
            return golden_id, latest_version + 1
    finally:
        connection.close()


def do_split(
    settings: Settings,
    policies: dict,
    taxonomies: dict | None,
    steward_id: str,
    body: dict[str, Any],
) -> dict[str, Any]:
    item, split_request, entity_type, entity_id, target, attrs = _fetch_split_source(
        settings, steward_id, body
    )
    was_ai_resolved = item["status"] == "ai_resolved"
    created_at = utcnow_iso()
    decision_seq = f"split-{steward_id}-v{split_request.restore_version}"
    decision_id = decision_id_for(decision_seq, decision_seq)
    policy = active_version(policies, entity_type)
    taxonomy_version = target.get("taxonomy_version") or ""
    if not taxonomy_version and taxonomies:
        try:
            taxonomy_version = default_version(taxonomies, entity_type)
        except Exception:  # noqa: BLE001 - split still stamps the policy version
            taxonomy_version = ""
    restored = _build_split_restored(
        steward_id, split_request, policy, taxonomy_version, attrs["restored"]
    )
    golden_id, golden_version = _insert_split_golden(
        settings,
        entity_type,
        entity_id,
        steward_id,
        decision_id,
        policy.policy_version,
        taxonomy_version,
        created_at,
        restored,
        attrs["latest"],
        split_request.restore_version,
    )
    ledger.update_steward_status(settings.database_path, steward_id, "split")
    return {
        "decision_id": decision_id,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "verdict": "published",
        "golden_version": golden_version,
        "restored_version": split_request.restore_version,
        "steward_id": steward_id,
        "policy_version": policy.policy_version,
        "taxonomy_version": taxonomy_version,
        "breaker_tripped": _maybe_trip_breaker(settings, was_ai_resolved),
    }
