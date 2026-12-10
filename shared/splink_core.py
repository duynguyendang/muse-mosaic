"""Splink matching core — deterministic linkage + best-effort EM weights.

Single source of truth for the match computation. Both transports import
this module: the `matching-engine` service (`matching-engine/splink_engine.py`
re-exports it over HTTP) and the mosaic-api in-process fallback
(`mosaic-api/splink_local.py`, same interface behind a function call).
There is exactly one implementation to fix; the Liskov parity test pins
service-vs-fallback agreement on the hidden fixtures.
"""

from __future__ import annotations

import logging
import time
from typing import Any

logger = logging.getLogger("matching-engine")

BLOCKING_COLUMNS = ("email", "phone", "order_id", "category", "name")
SUPPORTED_COMPARISONS = ("exact", "jaro_winkler")
STATUS_OK = "ok"
STATUS_UNAVAILABLE = "unavailable"


def blocking_rules(blocking: list[str]) -> list[str]:
    columns = blocking or ["email", "phone", "order_id"]
    return [f"l.{column} = r.{column}" for column in columns]


def comparisons():
    import splink.comparison_library as cl

    return [
        cl.ExactMatch("email"),
        cl.ExactMatch("phone"),
        cl.ExactMatch("order_id"),
        cl.JaroWinklerAtThresholds("name", [0.9, 0.7]),
        cl.JaroWinklerAtThresholds("address", [0.9, 0.7]),
    ]


def connected_components(nodes: list[str], pairs: set[tuple[str, str]]) -> list[dict[str, Any]]:
    """Deterministic connected components over linked pairs."""
    parent = {node: node for node in nodes}

    def find(node: str) -> str:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for left, right in pairs:
        if left in parent and right in parent:
            parent[find(left)] = find(right)
    groups: dict[str, list[str]] = {}
    for node in nodes:
        groups.setdefault(find(node), []).append(node)
    ordered = sorted(
        (sorted(members) for members in groups.values()), key=lambda members: members[0]
    )
    return [
        {"cluster_id": f"splink-cluster-{index + 1}", "member_ids": members}
        for index, members in enumerate(ordered)
    ]


def blocking_rule_for(rows_by_id: dict[str, dict[str, Any]], left: str, right: str) -> str:
    """Which identifier(s) actually join this pair (evidence, not proof)."""
    left_row = rows_by_id.get(left, {})
    right_row = rows_by_id.get(right, {})
    shared = [
        column
        for column in ("email", "phone", "order_id")
        if left_row.get(column) and left_row.get(column) == right_row.get(column)
    ]
    return "+".join(shared)


def run_incremental(
    new_rows: list[dict[str, Any]],
    existing_rows: list[dict[str, Any]],
    *,
    threshold: float,
    blocking: list[str],
    unique_id: str = "fragment_id",
    max_candidates_per_row: int = 200,
) -> dict[str, Any]:
    """Score new records against existing ones; report only affected clusters.

    Matching-engine stays stateless (no persisted Splink model across
    requests), so the incremental equivalent of the batch path is:
    prefilter existing rows sharing an exact blocking-column value with a
    new row (the same deterministic rules `run_match` links on), then
    report the connected components that touch a new row. EM training on a
    1-record increment is degenerate and is deliberately skipped; pairs
    carry `match_probability=None` / `meets_threshold=True` per the batch
    convention (exact proof proposed, gate decides). Candidates per new
    row are capped deterministically so a pathological block (e.g. a
    shared phone number on thousands of rows) cannot fan out unbounded.
    """
    if not new_rows:
        return {
            "status": STATUS_OK,
            "affected_clusters": [],
            "pairs": [],
            "detail": "no new rows",
            "candidates_considered": 0,
        }
    columns = blocking or ["email", "phone", "order_id"]
    new_ids = {row.get(unique_id) for row in new_rows}
    existing_by_id = {row.get(unique_id): row for row in existing_rows if row.get(unique_id)}
    pair_keys: set[tuple[str, str]] = set()
    candidates: set[Any] = set()
    for new_row in new_rows:
        matched: list[Any] = []
        for existing_id in sorted(existing_by_id):
            existing = existing_by_id[existing_id]
            if existing_id in new_ids:
                continue
            if any(new_row.get(col) and new_row.get(col) == existing.get(col) for col in columns):
                matched.append(existing_id)
        for existing_id in matched[:max_candidates_per_row]:
            candidates.add(existing_id)
            pair_keys.add(
                (
                    min(str(new_row.get(unique_id)), str(existing_id)),
                    max(str(new_row.get(unique_id)), str(existing_id)),
                )
            )
    rows_by_id = {row.get(unique_id): row for row in new_rows + existing_rows}
    subset_ids = sorted(new_ids | candidates)
    components = connected_components(subset_ids, pair_keys)
    affected = []
    for component in components:
        members = component["member_ids"]
        new_members = [m for m in members if m in new_ids]
        existing_members = [m for m in members if m not in new_ids]
        if not new_members or not existing_members:
            continue
        affected.append(
            {
                "cluster_id": component["cluster_id"],
                "member_ids": members,
                "new_member_ids": sorted(new_members),
            }
        )
    pairs = [
        {
            "left": left,
            "right": right,
            "match_weight": None,
            "match_probability": None,
            "meets_threshold": True,
            "blocking_rule": blocking_rule_for(rows_by_id, left, right),
            "proposer": "SplinkIncremental",
        }
        for left, right in sorted(pair_keys)
    ]
    return {
        "status": STATUS_OK,
        "affected_clusters": affected,
        "pairs": pairs,
        "detail": (
            f"{len(affected)} affected clusters, {len(pairs)} pairs "
            f"({len(candidates)} existing candidates in scope)"
        ),
        "candidates_considered": len(candidates),
    }


def run_match(
    rows: list[dict[str, Any]],
    *,
    threshold: float,
    blocking: list[str],
    unique_id: str = "fragment_id",
    timeout_seconds: float = 120.0,
    max_pairs_u: int = 10000,
) -> dict[str, Any]:
    """Run Splink; always return a status-tagged result, never raise.

    Deterministic exact-identifier pairs are always reported as candidates:
    on demo-scale data EM estimation is degenerate (probabilities ~1e-4 for
    exact matches), so gating exact-proof pairs on the policy threshold would
    delete the cluster proposal the threshold is meant to score. Each pair
    therefore carries `meets_threshold` (probability unknown or at/above the
    policy threshold) alongside the raw EM numbers — the gate, not Splink,
    decides what publishes. A low score never rejects an exact proof (§3.3).
    """
    if not rows:
        return {"status": STATUS_OK, "clusters": [], "pairs": [], "detail": "no input rows"}
    started = time.time()
    try:
        from splink import Linker
        from splink.internals.duckdb.database_api import DuckDBAPI

        rules = blocking_rules(blocking)
        settings = {
            "link_type": "dedupe_only",
            "unique_id_column_name": unique_id,
            "comparisons": comparisons(),
            "blocking_rules_to_generate_predictions": rules,
            "em_convergence": 0.001,
            "max_iterations": 20,
        }
        db_api = DuckDBAPI()
        sdf = db_api.register(rows)
        linker = Linker(sdf, settings, log_level=40)

        # Deterministic exact-identifier linkage: the cluster proposal.
        deterministic = linker.inference.deterministic_link()
        id_left, id_right = f"{unique_id}_l", f"{unique_id}_r"
        pair_keys: set[tuple[str, str]] = set()
        for record in deterministic.as_record_list():
            left, right = record.get(id_left), record.get(id_right)
            if left and right:
                pair_keys.add((min(left, right), max(left, right)))

        # EM weights best-effort, as candidate signals only.
        weights: dict[tuple[str, str], dict[str, Any]] = {}
        try:
            linker.training.estimate_u_using_random_sampling(max_pairs=max_pairs_u)
            linker.training.estimate_parameters_using_expectation_maximisation(rules[0])
            scored = linker.inference.predict(threshold_match_probability=0.0)
            id_left, id_right = f"{unique_id}_l", f"{unique_id}_r"
            for record in scored.as_record_list():
                left, right = record.get(id_left), record.get(id_right)
                if left and right:
                    weights[(min(left, right), max(left, right))] = {
                        "match_weight": record.get("match_weight"),
                        "match_probability": record.get("match_probability"),
                    }
        except Exception as exc:
            # EM is best-effort: degenerate demo-scale data, DuckDB errors and
            # Splink config errors all land here. Log the cause so the three
            # look different in the demo log; deterministic pairs below are
            # unaffected either way.
            logger.warning(
                "EM weights unavailable (%s: %s); reporting deterministic pairs only",
                type(exc).__name__,
                exc,
            )
            weights = {}

        # Threshold evaluation (policy demo parameter): each pair records
        # whether its EM probability is unknown or at/above threshold.
        # Deterministic exact pairs are always reported — on demo-scale data
        # EM is degenerate, so gating on it would delete the very clusters
        # the threshold is meant to score. The gate decides; Splink proposes.
        rows_by_id = {row["fragment_id"]: row for row in rows}
        clusters = connected_components([row["fragment_id"] for row in rows], pair_keys)
        pairs = []
        for left, right in sorted(pair_keys):
            prob = (weights.get((left, right)) or {}).get("match_probability")
            pairs.append(
                {
                    "left": left,
                    "right": right,
                    "match_weight": (weights.get((left, right)) or {}).get("match_weight"),
                    "match_probability": prob,
                    "meets_threshold": prob is None or prob >= threshold,
                    "blocking_rule": blocking_rule_for(rows_by_id, left, right),
                    "proposer": "Splink",
                }
            )
        elapsed = time.time() - started
        if elapsed > timeout_seconds:
            return {
                "status": STATUS_UNAVAILABLE,
                "clusters": [],
                "pairs": [],
                "detail": f"Splink timed out after {elapsed:.1f}s — fallback to Muse + fuzzy",
            }
        return {
            "status": STATUS_OK,
            "clusters": clusters,
            "pairs": pairs,
            "detail": f"{len(clusters)} clusters, {len(pairs)} pairs (deterministic exact linkage; EM weights best-effort)",
        }
    except Exception as exc:
        return {
            "status": STATUS_UNAVAILABLE,
            "clusters": [],
            "pairs": [],
            "detail": f"Splink failed ({type(exc).__name__}: {exc}) — fallback to Muse + fuzzy",
        }
