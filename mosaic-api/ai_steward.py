"""Tier-1 AI steward: a governed investigator, never a publisher.

The AI steward works the escalations the extraction layer queued as
``pending_ai``. It may read the ledger through four read-only tools, must
return a verdict in one closed JSON schema, and — in ``auto`` mode — acts
only through :mod:`steward_service`, whose ``ai-steward`` fact the
trust-engine still gates with rule G1 (``AI_STEWARD_EXCEEDS_AUTHORITY``).
Every approve is dry-run against the real engine first; a blocked dry-run
(G1 or any escalation) downgrades the verdict to ``escalate_to_human``
with the investigation attached, so a human sees why. In ``suggest`` /
``shadow`` the verdict is recorded and the item moves to ``pending_human``
untouched. Terminal actions (``reject``, ``split``) ALWAYS escalate to a
human regardless of ``AUTONOMY_MODE`` — the AI steward never writes a
terminal status itself. Nothing here ever writes a golden directly.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import httpx
import ledger
import steward_service
from config import Settings
from ingest import normalize_value
from policies import active_version
from schemas import AiStewardVerdict
from taxonomies import default_version, load_taxonomies

MAX_TOOL_CALLS = 4
AUDIT_SAMPLE_RATE_PERCENT = 5

SYSTEM_PROMPT = """You are the Tier-1 AI steward for escalated entity conflicts.
Investigate using the evidence provided. You never publish and never override
the trust engine. Decide ONE action:
- approve: the proposed value should become the golden value (must set value)
- reject: the disputed new value should be rejected
- split: a human should split/restore a prior version
- escalate_to_human: you cannot decide safely
Cite evidence_fact_ids from the evidence. Critical attributes (phone) require
extra caution. Output JSON only, matching the schema."""

VERDICT_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "action": {"type": "string", "enum": ["approve", "reject", "split", "escalate_to_human"]},
        "value": {"type": ["string", "null"]},
        "evidence_fact_ids": {"type": "array", "items": {"type": "string"}},
        "rationale": {"type": "string"},
        "recommended_action_for_human": {"type": ["string", "null"]},
    },
    "required": [
        "action",
        "value",
        "evidence_fact_ids",
        "rationale",
        "recommended_action_for_human",
    ],
}

ModelCaller = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


def _strip_blobs(row: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in row.items() if not isinstance(v, (bytes, bytearray))}


def deterministic_audit_sample(steward_id: str) -> bool:
    """5% deterministic audit sample over steward ids (stable across restarts)."""
    digest = hashlib.sha256(steward_id.encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % 100 < AUDIT_SAMPLE_RATE_PERCENT


class AiSteward:
    """One Tier-1 steward bound to an app's settings/policies/taxonomies."""

    def __init__(
        self,
        settings: Settings,
        policies: dict,
        taxonomies: dict | None = None,
        expected_structures: dict | None = None,
        *,
        model_caller: ModelCaller | None = None,
        engine_killed: bool = False,
    ) -> None:
        self.settings = settings
        self.policies = policies
        self.taxonomies = taxonomies
        self.expected_structures = expected_structures
        self.model_caller = model_caller
        self.engine_killed = engine_killed
        self.tool_calls = 0

    # -- read-only tools -----------------------------------------------------

    def _count_tool(self) -> None:
        self.tool_calls += 1
        if self.tool_calls > MAX_TOOL_CALLS:
            raise RuntimeError(f"AI steward exceeded its {MAX_TOOL_CALLS} tool-call budget")

    def get_golden_history(self, entity_type: str, entity_id: str) -> dict[str, Any]:
        self._count_tool()
        db = self.settings.database_path
        latest = ledger.fetch_latest_golden(db, entity_type, entity_id)
        history = ledger.fetch_golden_history(db, entity_type, entity_id)
        return {"latest": _strip_blobs(latest) if latest else None, "history": history}

    def get_entity_evidence(self, entity_type: str, entity_id: str) -> dict[str, Any]:
        self._count_tool()
        db = self.settings.database_path
        facts = [_strip_blobs(r) for r in ledger.fetch_candidate_facts(db, entity_type, entity_id)]
        latest = ledger.fetch_latest_golden(db, entity_type, entity_id)
        conflicts: list[dict[str, Any]] = []
        tombstones: list[dict[str, Any]] = []
        if latest:
            conflicts = _strip_blobs_list(
                ledger.fetch_conflicts_by_decision(db, latest.get("decision_id", ""))
            )
            tombstones = _strip_blobs_list(
                ledger.fetch_tombstones_for_golden(db, latest["golden_id"])
            )
        return {
            "candidate_facts": facts,
            "conflicts": conflicts,
            "tombstones": tombstones,
        }

    def get_cluster_graph(self, entity_type: str, entity_id: str) -> dict[str, Any]:
        self._count_tool()
        db = self.settings.database_path
        connection = ledger.connect(db)
        try:
            nodes = [
                dict(r)
                for r in connection.execute(
                    "SELECT * FROM graph_nodes WHERE entity_type = ? AND entity_id = ?",
                    (entity_type, entity_id),
                ).fetchall()
            ]
            node_ids = [n["node_id"] for n in nodes]
            edges: list[dict[str, Any]] = []
            if node_ids:
                placeholders = ",".join("?" for _ in node_ids)
                edges = [
                    dict(r)
                    for r in connection.execute(
                        f"SELECT * FROM graph_edges WHERE from_node_id IN ({placeholders}) "
                        f"OR to_node_id IN ({placeholders})",
                        tuple(node_ids) + tuple(node_ids),
                    ).fetchall()
                ]
        finally:
            connection.close()
        return {"nodes": nodes, "edges": edges}

    async def dry_run_derive(self, item: dict[str, Any], proposed_value: str) -> dict[str, Any]:
        """Ask the trust-engine what an ai-steward approval WOULD do. No writes.

        Fact-set parity with ``steward_service.steward_derive``: the stored
        candidate facts plus the normalized proposed ``ai-steward`` fact,
        minus unverified contradicting claims on the same attribute that
        the live path would overrule. A single-fact dry-run could publish
        where the full set escalates (G1, C1, C2, ...), so parity is what
        makes the pre-check trustworthy. Still strictly read-only: nothing
        here touches SQLite.
        """
        self._count_tool()
        taxonomies = self.taxonomies or load_taxonomies()
        policy = active_version(self.policies, item["entity_type"])
        approved_value = normalize_value(item["attribute"], proposed_value)
        stored_rows = ledger.fetch_candidate_facts(
            self.settings.database_path, item["entity_type"], item["entity_id"]
        )
        candidate_facts: list[dict[str, Any]] = []
        for row in stored_rows:
            if (
                row["attribute"] == item["attribute"]
                and not row["verified"]
                and str(row["value"]) != str(approved_value)
            ):
                continue  # overruled by the adjudication, as in steward_derive
            candidate_facts.append(
                {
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
            )
        candidate_facts.append(
            {
                "fact_id": f"ai-{item['steward_id']}",
                "entity_type": item["entity_type"],
                "entity_id": item["entity_id"],
                "attribute": item["attribute"],
                "value": approved_value,
                "source": "ai-steward",
                "source_id": item["steward_id"],
                "authority_rank": 1,
                "event_time": datetime.now(UTC).isoformat(),
                "verified": True,
                "ttl_seconds": 86400,
            }
        )
        payload = {
            "decision_id": f"ai-dry-{item['steward_id']}",
            "entity_type": item["entity_type"],
            "entity_id": item["entity_id"],
            "idempotency_key": f"ai-dry-{item['steward_id']}",
            "payload_hash": hashlib.sha256(
                f"{item['steward_id']}:{approved_value}".encode()
            ).hexdigest(),
            "policy_version": policy.policy_version,
            "taxonomy_version": default_version(taxonomies, item["entity_type"]),
            "candidate_facts": candidate_facts,
        }
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(self.settings.trust_engine_url, json=payload)
        if response.status_code != 200:
            return {"verdict": "denied", "error": response.text[:400], "conflicts": []}
        return response.json()

    # -- model ---------------------------------------------------------------

    async def _model_verdict(self, context: dict[str, Any]) -> AiStewardVerdict:
        if self.model_caller is not None:
            raw = await self.model_caller(context)
            return AiStewardVerdict.model_validate(raw)
        if self.settings.use_mock_muse or not (self.settings.muse_model_id or "").strip():
            return AiStewardVerdict(
                action="escalate_to_human",
                rationale="Mock/no live model configured: AI steward does not adjudicate.",
                recommended_action_for_human="Review the evidence and decide manually.",
            )
        from meta_client import chat_json

        parsed, _usage = await chat_json(
            self.settings,
            model=self.settings.muse_model_id,
            system=SYSTEM_PROMPT,
            user=json.dumps(context, ensure_ascii=False, default=str),
            schema_name="ai_steward_verdict",
            schema=VERDICT_JSON_SCHEMA,
            reasoning_effort="low",
            prompt_cache_key="mosaic-ai-steward-v1",
        )
        return AiStewardVerdict.model_validate(parsed)

    # -- main loop -------------------------------------------------------------

    async def run_item(self, item: dict[str, Any], mode: str) -> dict[str, Any]:
        """Adjudicate one pending_ai item under ``mode``; returns a summary."""
        steward_id = item["steward_id"]
        db = self.settings.database_path
        if mode == "off":
            ledger.record_ai_verdict(
                db,
                steward_id,
                verdict="escalate_to_human",
                rationale="Autonomy off: routed to a human without AI adjudication.",
                evidence_ids=[],
                status="pending_human",
            )
            return {
                "steward_id": steward_id,
                "status": "pending_human",
                "action": "escalate_to_human",
            }

        entity_type, entity_id = item["entity_type"], item["entity_id"]
        context = {
            "item": _strip_blobs(item),
            "golden_history": self.get_golden_history(entity_type, entity_id),
            "evidence": self.get_entity_evidence(entity_type, entity_id),
            "cluster_graph": self.get_cluster_graph(entity_type, entity_id),
        }
        verdict = await self._model_verdict(context)

        async def escalate(
            reason: str, *, keep_action: str = "escalate_to_human"
        ) -> dict[str, Any]:
            ledger.record_ai_verdict(
                db,
                steward_id,
                verdict=keep_action,
                rationale=f"{verdict.rationale} {reason}".strip(),
                evidence_ids=list(verdict.evidence_fact_ids),
                status="pending_human",
            )
            return {
                "steward_id": steward_id,
                "status": "pending_human",
                "action": keep_action,
                "rationale": f"{verdict.rationale} {reason}".strip(),
            }

        if verdict.action == "approve":
            if not verdict.value:
                return await escalate("Approve verdict carried no value; escalating.")
            dry = await self.dry_run_derive(item, verdict.value)
            conflicts = dry.get("conflicts") or []
            g1_blocked = any(
                c.get("reason_code") == "AI_STEWARD_EXCEEDS_AUTHORITY" for c in conflicts
            )
            if dry.get("verdict") != "published":
                why = (
                    "dry-run blocked by G1 (AI_STEWARD_EXCEEDS_AUTHORITY)"
                    if g1_blocked
                    else f"dry-run verdict={dry.get('verdict')} did not publish"
                )
                return await escalate(f"[{why}] Escalated with investigation attached.")
            if mode != "auto":
                ledger.record_ai_verdict(
                    db,
                    steward_id,
                    verdict="approve",
                    rationale=verdict.rationale,
                    evidence_ids=list(verdict.evidence_fact_ids),
                    status="pending_human",
                )
                return {
                    "steward_id": steward_id,
                    "status": "pending_human",
                    "action": "approve",
                    "rationale": verdict.rationale,
                    "dry_run_verdict": "published",
                }
            payload = await steward_service.steward_derive(
                self.settings,
                self.policies,
                self.taxonomies,
                self.expected_structures,
                item,
                verdict.value,
                "ai_resolved",
                source="ai-steward",
                source_id=f"ai-steward-{steward_id}",
                engine_killed=self.engine_killed,
            )
            if payload.get("verdict") != "published":
                ledger.record_ai_verdict(
                    db,
                    steward_id,
                    verdict="escalate_to_human",
                    rationale=(
                        f"{verdict.rationale} Live derive verdict="
                        f"{payload.get('verdict')} did not publish; escalated."
                    ).strip(),
                    evidence_ids=list(verdict.evidence_fact_ids),
                    status="pending_human",
                )
                return {
                    "steward_id": steward_id,
                    "status": "pending_human",
                    "action": "escalate_to_human",
                }
            sampled = deterministic_audit_sample(steward_id)
            ledger.record_ai_verdict(
                db,
                steward_id,
                verdict="approve",
                rationale=verdict.rationale,
                evidence_ids=list(verdict.evidence_fact_ids),
                status="ai_resolved",
                audit_sampled=sampled,
            )
            return {
                "steward_id": steward_id,
                "status": "ai_resolved",
                "action": "approve",
                "audit_sampled": sampled,
                "golden": payload.get("golden"),
            }

        if verdict.action == "reject":
            # Terminal actions always escalate: an autonomous reject would
            # bypass the Datalog G1 authority boundary on critical/strict
            # attributes and pollute the sampled-overturn breaker stats
            # (status='rejected' on tier='ai' counts as a human overturn).
            # A human confirms every reject.
            return await escalate(
                "AI recommends reject; human confirmation required.", keep_action="reject"
            )

        if verdict.action == "split":
            return await escalate(
                "AI recommends a split; a human must choose the restore version.",
                keep_action="split",
            )

        return await escalate("")


def _strip_blobs_list(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [_strip_blobs(r) for r in rows]
