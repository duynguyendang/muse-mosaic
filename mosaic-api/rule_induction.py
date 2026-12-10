"""G5 rule induction: learn closed-vocabulary drafts from human labels.

Inputs are already-collected evidence, never new guessing:

* candidate facts whose categorical value the taxonomy does not map
  (``canonical_term`` == unmapped) but which a deterministic relation rule
  (same word / unique prefix / one typo — see taxonomy_proposals.relation)
  ties to exactly one existing term;
* G4 merge-proposal labels (accepted = support, rejected = counterexamples)
  whose documents mention the value;
* human-resolved steward items per attribute (context counts).

A model may propose the same mappings in live mode, but every proposal is
re-validated against the observed patterns before it becomes a draft.
Each draft is Shadow-Replayed against the trust-engine ``/metrics``
endpoint over ledger clusters to estimate how many quarantined clusters
the mapping would flip. Drafts are inert rows in ``induction_drafts``:
only a human promotion (routes/induction.py) writes a new taxonomy
version, and promotion is refused when support does not exceed
counterexamples or the shadow replay was unavailable.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx
import ledger
from config import Settings
from policies import active_version
from taxonomies import canonical_term, default_version, load_taxonomies, taxonomies_dir
from taxonomy_proposals import Proposal, Verdict, relation, write_version

CATEGORICAL_ATTRIBUTES = ("category", "product_category", "venue")
DEFAULT_MIN_SUPPORT_ENTITIES = 2

ModelCaller = Callable[[dict[str, Any]], Awaitable[list[dict[str, Any]]]]

_SYSTEM = (
    "You mine repeated labelling patterns and propose taxonomy synonym "
    "mappings. Each pattern gives an unmapped raw categorical value, the "
    "existing term it skeleton-relates to, support and counterexample "
    "counts. Propose ONLY mappings already present in the patterns: copy "
    "from_value and to_value verbatim. Never invent terms or values."
)
_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "proposals": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "entity_type": {"type": "string"},
                    "attribute": {"type": "string"},
                    "from_value": {"type": "string"},
                    "to_value": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["entity_type", "attribute", "from_value", "to_value", "reason"],
            },
        }
    },
    "required": ["proposals"],
}


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _taxonomy_for(taxonomies: dict, entity_type: str):
    try:
        return taxonomies[default_version(taxonomies, entity_type)]
    except Exception:  # noqa: BLE001 - entity without taxonomy yields no patterns
        return None


def gather_patterns(settings: Settings, taxonomies: dict) -> list[dict[str, Any]]:
    """Unmapped categorical values that relate to exactly one existing term."""
    db = settings.database_path
    connection = ledger.connect(db)
    try:
        fact_rows = connection.execute(
            "SELECT entity_type, entity_id, attribute, value FROM candidate_facts "
            "WHERE attribute IN ('category', 'product_category', 'venue')"
        ).fetchall()
        proposals = connection.execute(
            "SELECT status, left_docs, right_docs FROM merge_proposals "
            "WHERE status IN ('accepted', 'rejected')"
        ).fetchall()
        steward_counts = connection.execute("""
            SELECT entity_type, attribute, COUNT(*) AS n FROM steward_queue
            WHERE status IN ('approved', 'accepted', 'rejected', 'ai_resolved', 'split')
            GROUP BY entity_type, attribute
            """).fetchall()
    finally:
        connection.close()

    steward_by_key = {(r["entity_type"], r["attribute"]): int(r["n"]) for r in steward_counts}
    # value occurrences per (entity_type, attribute, value)
    occurrences: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in fact_rows:
        key = (row["entity_type"], row["attribute"], str(row["value"]).strip())
        entry = occurrences.setdefault(key, {"entities": set(), "records": 0})
        entry["entities"].add(row["entity_id"])
        entry["records"] += 1

    patterns: list[dict[str, Any]] = []
    taxonomies_by_entity: dict[str, Any] = {}
    for (entity_type, attribute, value), entry in sorted(occurrences.items()):
        if entity_type not in taxonomies_by_entity:
            taxonomies_by_entity[entity_type] = _taxonomy_for(taxonomies, entity_type)
        taxonomy = taxonomies_by_entity[entity_type]
        if taxonomy is None:
            continue
        if canonical_term(taxonomy, attribute, value)[1] != "unmapped":
            continue
        terms = [t.term for t in taxonomy.terms]
        matched = [t for t in terms if relation(value, t, terms)]
        if len(matched) != 1:
            continue
        accepted = rejected = 0
        # Token-boundary match, case-insensitive: "men" must not count
        # proposals about "women" or "amendment".
        value_token = re.compile(rf"(?<!\w){re.escape(value)}(?!\w)", re.IGNORECASE)
        for proposal in proposals:
            blob = f"{proposal['left_docs'] or ''} {proposal['right_docs'] or ''}"
            if value_token.search(blob):
                if proposal["status"] == "accepted":
                    accepted += 1
                else:
                    rejected += 1
        patterns.append(
            {
                "entity_type": entity_type,
                "attribute": attribute,
                "from_value": value,
                "to_value": matched[0],
                "support_entities": len(entry["entities"]),
                "records": entry["records"],
                "accepted_proposals": accepted,
                "rejected_proposals": rejected,
                "steward_resolved": steward_by_key.get((entity_type, attribute), 0),
                "relation": relation(value, matched[0], terms),
            }
        )
    return patterns


async def _propose(
    settings: Settings, patterns: list[dict[str, Any]], model_caller: ModelCaller | None
) -> list[dict[str, Any]]:
    """Return validated synonym mappings (rules baseline or model proposal)."""
    by_key = {
        (p["entity_type"], p["attribute"], p["from_value"], p["to_value"]): p for p in patterns
    }
    if model_caller is not None:
        raw = await model_caller({"patterns": patterns})
        proposals, proposer = raw, "model-injected"
    elif settings.use_mock_muse or not (settings.muse_model_id or "").strip():
        proposals, proposer = patterns, "rules"
    else:
        from meta_client import chat_json

        parsed, _usage = await chat_json(
            settings,
            model=settings.muse_model_id,
            system=_SYSTEM,
            user=json.dumps({"patterns": patterns}, ensure_ascii=False, default=str),
            schema_name="mosaic_induction_proposals",
            schema=_SCHEMA,
            reasoning_effort="low",
            prompt_cache_key="mosaic-rule-induction-v1",
        )
        proposals, proposer = parsed.get("proposals", []), "muse"

    validated: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, str]] = set()
    for item in proposals:
        if not isinstance(item, dict):
            continue
        key = (
            str(item.get("entity_type", "")),
            str(item.get("attribute", "")),
            str(item.get("from_value", "")),
            str(item.get("to_value", "")),
        )
        # The model may only repackage evidence the counters already found.
        if key in seen or key not in by_key:
            continue
        seen.add(key)
        pattern = by_key[key]
        validated.append(
            {
                **pattern,
                "proposer": proposer,
                "rationale": str(item.get("reason") or f"relation={pattern['relation']}"),
            }
        )
    return validated


def _clusters_for_entity(settings: Settings, entity_type: str) -> list[dict[str, Any]]:
    db = settings.database_path
    connection = ledger.connect(db)
    try:
        rows = connection.execute(
            "SELECT * FROM candidate_facts WHERE entity_type = ? ORDER BY entity_id",
            (entity_type,),
        ).fetchall()
    finally:
        connection.close()
    by_entity: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        fact = {
            "fact_id": row["fact_id"],
            "entity_type": row["entity_type"],
            "entity_id": row["entity_id"],
            "attribute": row["attribute"],
            "value": row["value"],
            "source": row["source"],
            "source_id": row["source_id"],
            "authority_rank": row["authority_rank"],
            "event_time": row["event_time"],
            "verified": bool(row["verified"]),
            "ttl_seconds": row["ttl_seconds"],
        }
        by_entity.setdefault(row["entity_id"], []).append(fact)
    return [
        {"entity_type": entity_type, "entity_id": eid, "candidate_facts": facts, "links": []}
        for eid, facts in sorted(by_entity.items())
    ]


async def shadow_replay(
    settings: Settings, policies: dict, taxonomies: dict, draft: dict[str, Any]
) -> dict[str, Any]:
    """Replay ledger clusters through the live policy via /metrics.

    Estimates flips: clusters currently escalated on the drafted attribute
    whose facts carry the unmapped from_value.
    """
    clusters = _clusters_for_entity(settings, draft["entity_type"])
    if not clusters:
        return {"available": False, "reason": "no ledger clusters for entity_type"}
    try:
        policy = active_version(policies, draft["entity_type"])
        taxonomy_version = default_version(taxonomies, draft["entity_type"])
    except Exception as exc:  # noqa: BLE001 - reported, never guessed
        return {"available": False, "reason": f"no active policy/taxonomy: {exc}"}
    parts = urlsplit(settings.trust_engine_url)
    url = urlunsplit((parts.scheme, parts.netloc, "/metrics", "", ""))
    payload = {
        "policy_version": policy.policy_version,
        "taxonomy_version": taxonomy_version,
        "clusters": clusters,
        "concurrency": 4,
    }
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(url, json=payload)
        if response.status_code != 200:
            return {"available": False, "reason": f"metrics HTTP {response.status_code}"}
        metrics = response.json()
    except Exception as exc:  # noqa: BLE001 - shadow unavailable is a reported fact
        return {"available": False, "reason": f"trust-engine unreachable: {exc}"}

    values_by_entity = {
        c["entity_id"]: {f["value"] for f in c["candidate_facts"]} for c in clusters
    }
    affected = [
        c["entity_id"]
        for c in metrics.get("clusters", [])
        if draft["attribute"] in (c.get("escalated_attrs") or [])
        and draft["from_value"] in values_by_entity.get(c["entity_id"], set())
    ]
    # Some shipped policies predate the metric() union predicate, so /metrics
    # can report no escalated attrs for them. The authoritative flip check
    # is a real /derive on clusters carrying the unmapped value: affected =
    # currently escalated on this attribute (and therefore unblocked once
    # the synonym lands in the taxonomy).
    derive_checked = 0
    derive_url = urlunsplit((parts.scheme, parts.netloc, "/derive", "", ""))
    for cluster in clusters:
        if draft["from_value"] not in values_by_entity.get(cluster["entity_id"], set()):
            continue
        if cluster["entity_id"] in affected:
            continue
        derive_checked += 1
        payload = {
            "decision_id": f"shadow-{cluster['entity_id']}",
            "entity_type": draft["entity_type"],
            "entity_id": cluster["entity_id"],
            "idempotency_key": f"shadow-{cluster['entity_id']}",
            "payload_hash": hashlib.sha256(
                f"{cluster['entity_id']}:{draft['from_value']}".encode()
            ).hexdigest(),
            "policy_version": policy.policy_version,
            "taxonomy_version": taxonomy_version,
            "candidate_facts": cluster["candidate_facts"],
            "links": [],
        }
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                derived = await client.post(derive_url, json=payload)
            if derived.status_code == 200:
                body = derived.json()
                if body.get("verdict") == "escalated" and any(
                    c.get("attribute") == draft["attribute"] for c in body.get("conflicts") or []
                ):
                    affected.append(cluster["entity_id"])
        except Exception:  # noqa: BLE001 - metrics estimate stands on its own
            continue
    return {
        "available": True,
        "policy_version": policy.policy_version,
        "taxonomy_version": taxonomy_version,
        "clusters_evaluated": metrics.get("clusters_evaluated"),
        "certified": metrics.get("certified_goldens_count"),
        "quarantined": metrics.get("quarantined_clusters_count"),
        "denied": metrics.get("denied_clusters_count"),
        "affected_clusters": sorted(affected),
        "estimated_flips": len(set(affected)),
        "derive_checked": derive_checked,
    }


def _draft_id(pattern: dict[str, Any]) -> str:
    key = (
        f"{pattern['entity_type']}|{pattern['attribute']}|"
        f"{pattern['from_value']}|{pattern['to_value']}"
    )
    return f"ind-{hashlib.sha256(key.encode()).hexdigest()[:16]}"


async def run_induction(
    settings: Settings,
    policies: dict,
    taxonomies: dict | None = None,
    *,
    model_caller: ModelCaller | None = None,
    min_support_entities: int = DEFAULT_MIN_SUPPORT_ENTITIES,
) -> dict[str, Any]:
    """Gather patterns, propose mappings, shadow-replay, persist drafts."""
    current_taxonomies = taxonomies or load_taxonomies()
    patterns = [
        p
        for p in gather_patterns(settings, current_taxonomies)
        if p["support_entities"] >= min_support_entities
    ]
    proposals = await _propose(settings, patterns, model_caller)
    created: list[dict[str, Any]] = []
    skipped: list[str] = []
    for proposal in proposals:
        existing = ledger.find_live_induction_draft(
            settings.database_path,
            proposal["entity_type"],
            proposal["from_value"],
            proposal["to_value"],
        )
        if existing is not None:
            skipped.append(existing["draft_id"])
            continue
        draft = {
            "kind": "taxonomy_synonym",
            "entity_type": proposal["entity_type"],
            "attribute": proposal["attribute"],
            "from_value": proposal["from_value"],
            "to_value": proposal["to_value"],
            "support": proposal["accepted_proposals"] + proposal["support_entities"],
            "counterexamples": proposal["rejected_proposals"],
            "proposer": proposal["proposer"],
            "rationale": proposal.get("rationale") or "",
        }
        draft["shadow"] = await shadow_replay(settings, policies, current_taxonomies, draft)
        draft_id = _draft_id(proposal)
        ledger.create_induction_draft(
            settings.database_path, {**draft, "draft_id": draft_id, "created_at": _now()}
        )
        created.append({"draft_id": draft_id, **draft})
    return {
        "patterns": len(patterns),
        "drafts_created": len(created),
        "drafts": created,
        "skipped_existing": skipped,
    }


async def promote_draft(
    settings: Settings,
    taxonomies: dict | None,
    draft_id: str,
    promoted_by: str,
) -> dict[str, Any]:
    """Promote a draft: write a new taxonomy version carrying the synonym.

    Gates (fail closed): draft must exist and still be a draft; its shadow
    replay must have been available; support must exceed counterexamples.
    """
    draft = ledger.fetch_induction_draft(settings.database_path, draft_id)
    if draft is None:
        raise ValueError(f"induction draft {draft_id} not found")
    if draft["status"] != "draft":
        raise ValueError(f"draft {draft_id} is {draft['status']}, not draft")
    shadow = draft.get("shadow") or {}
    if not shadow.get("available"):
        raise ValueError("shadow replay unavailable for this draft; refusing to promote")
    if int(draft["support"]) <= int(draft["counterexamples"]):
        raise ValueError(
            "support does not exceed counterexamples "
            f"({draft['support']} <= {draft['counterexamples']}); refusing to promote"
        )
    current_taxonomies = taxonomies or load_taxonomies()
    base = current_taxonomies[default_version(current_taxonomies, draft["entity_type"])]
    verdict = Verdict(
        term=draft["to_value"],
        proposer=draft["proposer"],
        term_ok=True,
        accepted=[(draft["from_value"], "g5_induction_promoted")],
        support=int(draft["support"]),
    )
    version = write_version(base, [verdict], taxonomies_dir())
    final_version = version or base.taxonomy_version
    if not ledger.update_induction_draft_promotion(
        settings.database_path,
        draft_id,
        taxonomy_version=final_version,
        promoted_by=promoted_by,
        promoted_at=_now(),
    ):
        raise ValueError(f"draft {draft_id} changed state during promotion")
    from steward_service import _notify_trust_taxonomy_reload

    await _notify_trust_taxonomy_reload(settings)
    return {
        "draft_id": draft_id,
        "status": "promoted",
        "taxonomy_version": final_version,
        "promoted_by": promoted_by,
        "shadow": shadow,
        "already_mapped": version is None,
    }


# Proposal is re-exported for callers that build drafts by hand in tests.
__all__ = [
    "Proposal",
    "gather_patterns",
    "promote_draft",
    "run_induction",
    "shadow_replay",
]
