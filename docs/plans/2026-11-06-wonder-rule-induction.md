# Wonder Rule Induction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn steward and suggestion labels into Wonder-proposed, closed-vocabulary policy candidates that a deterministic gate (engine compile, trap suite, ledger replay) must pass before a human promotes them to the active policy.

**Architecture:** Wonder (or a deterministic mock) emits a `RuleInductionSpec`. A template compiler rewrites the active policy's `.json` and `.mg` into a candidate version stored in a shared policy overlay directory under `_candidates/`. The trust-engine loads candidates by exact version only (never as active), so `/metrics` can replay the ledger under baseline and candidate. Promotion moves files out of `_candidates/` and reloads the engine over HTTP.

**Tech Stack:** Python 3.12 (FastAPI, Pydantic, SQLite, httpx, pytest), Go (trust-engine), Manglekit `mkit`, Docker Compose.

**Spec:** `docs/specs/2026-11-06-wonder-rule-induction-design.md`

## Global Constraints

- Proposers never publish: Wonder never writes Datalog text; only fixed templates in `rule_compiler.py` produce `.mg` text.
- Closed vocabulary ops: `set_auth_rank`, `add_semantic_guard`, `add_multivalued`, `map_taxonomy_alias`.
- Gate acceptance (spec section 4): `regressions == 0 and flips == 0 and lift > 0`. Anything the gate cannot decide (engine missing, cluster errors, traps not run) is a failure, never a pass.
- Fail closed: no overlay configured means the rules API answers 503.
- Verification commands: `python3 -m pytest -q`, `python3 -m ruff check mosaic-api matching-engine scripts tests shared`, `python3 -m black --check mosaic-api matching-engine scripts tests shared`, `cd trust-engine && go vet ./... && go test -count=1 ./...`.
- Evidence discipline (`tests/test_run_logs.py`): no measured claim in docs without a run log under `docs/runs/`.

## Spec Review: Findings and Decisions

The spec was checked against the code. These findings change the design; each is resolved in the tasks below.

| # | Finding (evidence) | Decision |
|---|---|---|
| F1 | `mosaic-api/policies.py:load_policies` and the engine's `activeVersion` both pick the lexicographically latest version. Any file dropped in the policy directory becomes active immediately, so a `draft`/`shadow` rule cannot live there. | Candidates live in `<overlay>/_candidates/<entity>/`. Loaders skip `_`-prefixed directories for activation (the slug regex already excludes them). State equals file location. REQ-505. |
| F2 | The trust-engine is a separate container; SIGHUP cannot be sent from mosaic-api. | Add `POST /admin/reload` to the engine and a shared `mosaic-policy` volume mounted in both services. REQ-505, REQ-509. |
| F3 | `metric/5` (needed by `/metrics`) exists only in `data/<profile>/policies/*.mg`, not in `trust-engine/policies/*.mg`. | Compiler always appends the two `metric` lines; replay stages a "baseline twin" of the active policy with the same lines. REQ-504, REQ-506. |
| F4 | `checkRankCoherence` (`trust-engine/derive.go:222`) rejects a fact whose `authority_rank` contradicts the matrix, and ingest takes ranks from caller data. A changed matrix would turn every old fact into `INVALID_RANK_MISMATCH`. | The compiler records overrides in policy JSON `thresholds.induced_ranks`. Replay and the single intake point (`publisher._resolve_policy`) re-rank only those (attribute, source) pairs. Existing coherence traps stay valid. REQ-504, REQ-506, REQ-508. |
| F5 | `/metrics` returns published attribute names but not winning fact ids, so "flips" cannot be computed. | Add `published_facts` (attribute to winning fact id) to `ClusterMetrics`. REQ-505. |
| F6 | The spec's regression rule (golden must stay golden) contradicts its own "blocked false merges" lift: a guard that blocks a published false merge turns a golden into a quarantine. | Regressions and flips are measured on protected records only (steward-approved facts and clusters in accepted proposals). Tightening elsewhere is reported as `tightened`; it counts toward lift only for clusters in rejected proposals. REQ-506. |
| F7 | `publisher._enforce_golden_gate` refuses any write whose `policy_version` is not the active one (trap 5). The spec's canary slice would be refused at the write gate. | Canary is out of scope here (see Deferred). Lifecycle is `draft`, `shadow`, `active`, `rolled_back`, `rejected`. |
| F8 | `multivalued` has no consumer in the repo `.mg` policies. | Template edits `winners_disagree` to exclude `multivalued(A)` and adds a closed-program base fact. Compile verified with `mkit`. REQ-504. |
| F9 | `add_semantic_guard` has no existing predicate. | Templates `guard_exact`/`guard_null` over `same_fragment` neighbourhoods, wired into the two exact-hop clauses. Verified with `mkit` against a probe: exact mismatch blocks the hop, equal values pass, one-sided null blocks. REQ-504. |
| F10 | Taxonomy aliases are versioned data in `taxonomies.py`, not Horn clauses. | `map_taxonomy_alias` is accepted by the schema and recorded as `rejected` with reason `deferred: taxonomy aliases go through taxonomy proposals`. REQ-501, REQ-507. |

**Deferred (separate plans):** canary slice (needs the publisher write gate to accept a second version, F7); `map_taxonomy_alias` compilation; worker-driven auto-trigger at 20 labels (this plan ships `GET /api/v1/rules/signals` so the worker can poll it).

**Deviation from spec section 7:** one module is split into four (`rule_induction.py`, `rule_compiler.py`, `rule_replay.py`, `rule_lifecycle.py`) so each stays focused.

## Requirements

| ID | Requirement | Spec |
|---|---|---|
| REQ-501 | Closed-vocabulary `RuleInductionSpec` validation | 2, 3 |
| REQ-502 | Evidence from steward decisions and suggestion labels | 1 |
| REQ-503 | Ledger tables and legal lifecycle transitions | 5, 7 |
| REQ-504 | Deterministic compiler from spec to `.json` + `.mg` | 2 |
| REQ-505 | Engine overlay, candidates, `/admin/reload`, `published_facts` | 5 |
| REQ-506 | Three-stage gate with ledger replay | 4 |
| REQ-507 | Induction orchestration (Wonder and mock) | 2 |
| REQ-508 | Lifecycle API, promote, rollback, freeze, intake re-rank | 5, 6 |
| REQ-509 | Deployment wiring and docs | 5 |

## File Structure

| File | Responsibility |
|---|---|
| `mosaic-api/rule_induction.py` | Spec models, JSON schema, evidence, mock and live proposers, `induce()` orchestration |
| `mosaic-api/rule_compiler.py` | Pure functions: spec rule plus base policy to candidate policy |
| `mosaic-api/rule_replay.py` | Stage 1-3 gate, cluster re-rank, comparison metrics |
| `mosaic-api/rule_lifecycle.py` | Overlay file operations, promote, rollback, engine reload |
| `mosaic-api/routes/rules.py` | HTTP surface |
| `mosaic-api/schema.sql`, `mosaic-api/ledger.py` | Tables and helpers |
| `mosaic-api/policies.py` | Overlay-aware loading |
| `trust-engine/adapter.go`, `derive.go`, `metrics.go`, `main.go` | Overlay, candidates, reload, `published_facts` |
| `tests/test_rule_induction.py` | Python tests for every task |

---

### Task 1: Closed-vocabulary spec models

**Requirement:** REQ-501

**Files:**
- Create: `mosaic-api/rule_induction.py`
- Create: `tests/test_rule_induction.py`

**Interfaces:**
- Produces: `InducedRule`, `RuleInductionSpec` (Pydantic), `SPEC_JSON_SCHEMA: dict`, `SYSTEM_PROMPT: str`, `MIN_SUPPORT = 3`, `MAX_COUNTEREXAMPLES = 0`, `partition_by_evidence(spec) -> tuple[list[InducedRule], list[dict]]`.

- [ ] **Step 1: Write the failing tests**

```python
"""Wonder rule induction: vocabulary, evidence, compiler, gate, lifecycle."""

from __future__ import annotations

import pytest
from pydantic import ValidationError
from rule_induction import (
    MIN_SUPPORT,
    InducedRule,
    RuleInductionSpec,
    partition_by_evidence,
)


def _rule(**over):
    base = dict(
        op="set_auth_rank",
        entity_type="user",
        attribute="phone",
        source="ciam-like",
        rank=1,
        guard_type=None,
        support_count=5,
        counterexamples=0,
        rationale="stewards chose ciam-like 5 of 5 times",
    )
    base.update(over)
    return base


def test_valid_spec_parses():
    spec = RuleInductionSpec.model_validate({"induced_rules": [_rule()]})
    assert spec.induced_rules[0].rank == 1


def test_unknown_field_and_unknown_op_are_refused():
    with pytest.raises(ValidationError):
        RuleInductionSpec.model_validate({"induced_rules": [_rule(raw_datalog="x.")]})
    with pytest.raises(ValidationError):
        RuleInductionSpec.model_validate({"induced_rules": [_rule(op="delete_rule")]})


@pytest.mark.parametrize(
    "over",
    [
        {"rank": None},
        {"rank": 9},
        {"source": None},
        {"source": 'x"); evil('},
        {"attribute": 'a"); b('},
        {"op": "add_semantic_guard", "guard_type": None},
    ],
)
def test_incoherent_rules_are_refused(over):
    with pytest.raises(ValidationError):
        RuleInductionSpec.model_validate({"induced_rules": [_rule(**over)]})


def test_partition_by_evidence_drops_weak_and_contradicted_rules():
    spec = RuleInductionSpec.model_validate(
        {
            "induced_rules": [
                _rule(),
                _rule(support_count=MIN_SUPPORT - 1),
                _rule(counterexamples=1),
                _rule(op="map_taxonomy_alias", source=None, rank=None),
            ]
        }
    )
    kept, dropped = partition_by_evidence(spec)
    assert len(kept) == 1
    reasons = " | ".join(d["reason"] for d in dropped)
    assert "support" in reasons and "counterexample" in reasons and "deferred" in reasons
```

- [ ] **Step 2: Run to verify failure**

Run: `python3 -m pytest tests/test_rule_induction.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'rule_induction'`

- [ ] **Step 3: Write the implementation**

```python
"""Wonder-powered rule induction: closed vocabulary, evidence, orchestration.

Model proposes, deterministic gate decides. Wonder never writes Datalog: its
only output is a ``RuleInductionSpec`` validated here, compiled by fixed
templates in ``rule_compiler`` and graded by ``rule_replay``. Nothing in this
module publishes a golden.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ENTITY = re.compile(r"^[a-z][a-z0-9_]*$")
ATTRIBUTE = re.compile(r"^[a-z][a-z0-9_]{0,40}$")
SOURCE = re.compile(r"^[a-z][a-z0-9_-]{0,40}$")

MIN_SUPPORT = 3
MAX_COUNTEREXAMPLES = 0
MAX_RULES_PER_RUN = 10

Op = Literal["set_auth_rank", "add_semantic_guard", "add_multivalued", "map_taxonomy_alias"]
GuardType = Literal["exact_mismatch_blocks_link", "null_blocks_link"]

SYSTEM_PROMPT = (
    "You are a data-governance analyst for a Datalog trust engine. From the evidence "
    "you may propose ONLY these operations: set_auth_rank (source, rank 1..3 for an "
    "attribute; 1 is most trusted), add_semantic_guard (guard_type "
    "exact_mismatch_blocks_link or null_blocks_link on an attribute), add_multivalued "
    "(attribute may repeat), map_taxonomy_alias. Never write Datalog. Only propose a "
    "rule the evidence supports: support_count is the number of agreeing observations, "
    "counterexamples the number of contradicting ones. Use names exactly as they "
    "appear in the evidence. If nothing is supported, return an empty list."
)


class InducedRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op: Op
    entity_type: str
    attribute: str
    source: str | None = None
    rank: int | None = None
    guard_type: GuardType | None = None
    support_count: int = Field(ge=1)
    counterexamples: int = Field(ge=0)
    rationale: str = Field(max_length=500)

    @model_validator(mode="after")
    def _coherent(self) -> InducedRule:
        if not ENTITY.match(self.entity_type):
            raise ValueError(f"entity_type {self.entity_type!r} is not an identifier")
        if not ATTRIBUTE.match(self.attribute):
            raise ValueError(f"attribute {self.attribute!r} is not an identifier")
        if self.op == "set_auth_rank":
            if not self.source or not SOURCE.match(self.source):
                raise ValueError("set_auth_rank needs an identifier-shaped source")
            if self.rank is None or not 1 <= self.rank <= 3:
                raise ValueError("set_auth_rank needs rank 1..3")
        if self.op == "add_semantic_guard" and self.guard_type is None:
            raise ValueError("add_semantic_guard needs guard_type")
        return self


class RuleInductionSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    induced_rules: list[InducedRule] = Field(max_length=MAX_RULES_PER_RUN)


def _nullable(kind: str) -> dict[str, Any]:
    return {"type": [kind, "null"]}


# Strict structured-output mode requires every property to be listed in `required`.
SPEC_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "induced_rules": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "op": {
                        "type": "string",
                        "enum": [
                            "set_auth_rank",
                            "add_semantic_guard",
                            "add_multivalued",
                            "map_taxonomy_alias",
                        ],
                    },
                    "entity_type": {"type": "string"},
                    "attribute": {"type": "string"},
                    "source": _nullable("string"),
                    "rank": _nullable("integer"),
                    "guard_type": {
                        "type": ["string", "null"],
                        "enum": ["exact_mismatch_blocks_link", "null_blocks_link", None],
                    },
                    "support_count": {"type": "integer"},
                    "counterexamples": {"type": "integer"},
                    "rationale": {"type": "string"},
                },
                "required": [
                    "op",
                    "entity_type",
                    "attribute",
                    "source",
                    "rank",
                    "guard_type",
                    "support_count",
                    "counterexamples",
                    "rationale",
                ],
            },
        }
    },
    "required": ["induced_rules"],
}


def partition_by_evidence(spec: RuleInductionSpec) -> tuple[list[InducedRule], list[dict[str, Any]]]:
    """Split rules into (kept, dropped-with-reason). Weak evidence is dropped, not guessed."""
    kept: list[InducedRule] = []
    dropped: list[dict[str, Any]] = []
    for rule in spec.induced_rules:
        reason = None
        if rule.op == "map_taxonomy_alias":
            reason = "deferred: taxonomy aliases go through taxonomy proposals"
        elif rule.support_count < MIN_SUPPORT:
            reason = f"support {rule.support_count} below minimum {MIN_SUPPORT}"
        elif rule.counterexamples > MAX_COUNTEREXAMPLES:
            reason = f"{rule.counterexamples} counterexample(s); maximum is {MAX_COUNTEREXAMPLES}"
        if reason:
            dropped.append({"rule": rule.model_dump(), "reason": reason})
        else:
            kept.append(rule)
    return kept, dropped
```

- [ ] **Step 4: Run to verify pass**

Run: `python3 -m pytest tests/test_rule_induction.py -q`
Expected: PASS (4 tests)

- [ ] **Step 5: Commit**

```bash
git add mosaic-api/rule_induction.py tests/test_rule_induction.py
git commit -m "feat(rules): closed-vocabulary RuleInductionSpec (REQ-501)"
```

---

### Task 2: Evidence from steward decisions and labels

**Requirement:** REQ-502

**Files:**
- Modify: `mosaic-api/rule_induction.py` (append)
- Modify: `tests/test_rule_induction.py` (append)

**Interfaces:**
- Consumes: `ledger.connect(path)` (`mosaic-api/ledger.py:19`), tables `candidate_facts`, `merge_proposals` (`mosaic-api/schema.sql`).
- Produces: `collect_evidence(database_path, entity_type, *, example_limit=20) -> dict` with keys `entity_type`, `attribute_sources` (list of `{attribute, source, agree, disagree}`), `labels` (`{accepted, rejected}`), `rejected_examples`; `label_count(database_path, entity_type) -> int` (resolved proposals).

- [ ] **Step 1: Write the failing test**

```python
def _seed(db):
    import ledger

    ledger.init_db(db)
    conn = ledger.connect(db)
    rows = [
        ("f1", "e1", "phone", "111", "steward-approved"),
        ("f2", "e1", "phone", "111", "ciam-like"),
        ("f3", "e1", "phone", "222", "sap-like"),
        ("f4", "e2", "phone", "333", "steward-approved"),
        ("f5", "e2", "phone", "333", "ciam-like"),
        ("f6", "e2", "phone", "444", "sap-like"),
    ]
    for fid, eid, attr, val, src in rows:
        conn.execute(
            "INSERT INTO candidate_facts (fact_id, entity_type, entity_id, attribute, value, "
            "source, source_id, authority_rank, event_time, verified, ttl_seconds) "
            "VALUES (?, 'user', ?, ?, ?, ?, ?, 1, '2026-11-06T00:00:00+00:00', 1, 3600)",
            (fid, eid, attr, val, src, fid),
        )
    conn.commit()
    conn.close()


def test_collect_evidence_tallies_agreement_with_steward_choice(tmp_path):
    from rule_induction import collect_evidence

    db = tmp_path / "m.db"
    _seed(db)
    ev = collect_evidence(db, "user")
    tally = {(r["attribute"], r["source"]): (r["agree"], r["disagree"]) for r in ev["attribute_sources"]}
    assert tally[("phone", "ciam-like")] == (2, 0)
    assert tally[("phone", "sap-like")] == (0, 2)
    assert ev["labels"] == {"accepted": 0, "rejected": 0}
```

- [ ] **Step 2: Run to verify failure**

Run: `python3 -m pytest tests/test_rule_induction.py::test_collect_evidence_tallies_agreement_with_steward_choice -v`
Expected: FAIL with `ImportError: cannot import name 'collect_evidence'`

- [ ] **Step 3: Write the implementation** (append; add `import ledger` and `from pathlib import Path` to the imports)

```python
def collect_evidence(
    database_path: str | Path, entity_type: str, *, example_limit: int = 20
) -> dict[str, Any]:
    """Deterministic evidence digest. No model involved."""
    connection = ledger.connect(database_path)
    try:
        approved = connection.execute(
            "SELECT entity_id, attribute, value FROM candidate_facts "
            "WHERE entity_type = ? AND source = 'steward-approved'",
            (entity_type,),
        ).fetchall()
        tally: dict[tuple[str, str], list[int]] = {}
        for row in approved:
            others = connection.execute(
                "SELECT source, value FROM candidate_facts WHERE entity_type = ? "
                "AND entity_id = ? AND attribute = ? AND source != 'steward-approved'",
                (entity_type, row["entity_id"], row["attribute"]),
            ).fetchall()
            for other in others:
                cell = tally.setdefault((row["attribute"], other["source"]), [0, 0])
                cell[0 if other["value"] == row["value"] else 1] += 1
        counts = {"accepted": 0, "rejected": 0}
        for row in connection.execute(
            "SELECT status, COUNT(*) AS n FROM merge_proposals "
            "WHERE entity_type = ? AND status != 'pending' GROUP BY status",
            (entity_type,),
        ).fetchall():
            counts[row["status"]] = row["n"]
        examples = [
            {
                "tier": r["tier"],
                "name_score": r["name_score"],
                "address_score": r["address_score"],
                "reason": r["reason"],
                "left_docs": str(r["left_docs"])[:400],
                "right_docs": str(r["right_docs"])[:400],
            }
            for r in connection.execute(
                "SELECT tier, name_score, address_score, reason, left_docs, right_docs "
                "FROM merge_proposals WHERE entity_type = ? AND status = 'rejected' "
                "ORDER BY resolved_at DESC LIMIT ?",
                (entity_type, example_limit),
            ).fetchall()
        ]
    finally:
        connection.close()
    return {
        "entity_type": entity_type,
        "attribute_sources": [
            {"attribute": a, "source": s, "agree": v[0], "disagree": v[1]}
            for (a, s), v in sorted(tally.items())
        ],
        "labels": counts,
        "rejected_examples": examples,
    }


def label_count(database_path: str | Path, entity_type: str) -> int:
    """Resolved suggestion labels plus steward-approved facts for an entity type."""
    connection = ledger.connect(database_path)
    try:
        proposals = connection.execute(
            "SELECT COUNT(*) FROM merge_proposals WHERE entity_type = ? AND status != 'pending'",
            (entity_type,),
        ).fetchone()[0]
        approvals = connection.execute(
            "SELECT COUNT(*) FROM candidate_facts WHERE entity_type = ? "
            "AND source = 'steward-approved'",
            (entity_type,),
        ).fetchone()[0]
    finally:
        connection.close()
    return int(proposals) + int(approvals)
```

- [ ] **Step 4: Run to verify pass**

Run: `python3 -m pytest tests/test_rule_induction.py -q`
Expected: PASS (5 tests)

- [ ] **Step 5: Commit**

```bash
git add mosaic-api/rule_induction.py tests/test_rule_induction.py
git commit -m "feat(rules): evidence digest from steward and suggestion labels (REQ-502)"
```

---

### Task 3: Ledger tables and lifecycle transitions

**Requirement:** REQ-503

**Files:**
- Modify: `mosaic-api/schema.sql` (append)
- Modify: `mosaic-api/ledger.py` (append)
- Modify: `tests/test_rule_induction.py` (append)

**Interfaces:**
- Produces in `ledger.py`:
  - `LEGAL_TRANSITIONS: dict[str, set[str]]`
  - `insert_induced_rule(db, *, rule_id, entity_type, op, spec, base_version, candidate_version, policy_hash, support_count, proposer, now_iso, state="draft") -> None` (raises `ValueError` on duplicate id)
  - `fetch_induced_rule(db, rule_id) -> dict | None`
  - `list_induced_rules(db, *, state=None, entity_type=None) -> list[dict]`
  - `transition_induced_rule(db, rule_id, to_state, *, actor, reason, now_iso, replay=None) -> dict` (raises `ValueError` on illegal transition or unknown rule)
  - `fetch_rule_events(db, rule_id) -> list[dict]`

- [ ] **Step 1: Write the failing tests**

```python
def _insert(db, rule_id="rule-1", version="pol-2026-11-06-i0001"):
    import ledger

    ledger.init_db(db)
    ledger.insert_induced_rule(
        db,
        rule_id=rule_id,
        entity_type="user",
        op="set_auth_rank",
        spec={"op": "set_auth_rank"},
        base_version="pol-2026-11-02-v1",
        candidate_version=version,
        policy_hash="abc",
        support_count=5,
        proposer="mock",
        now_iso="2026-11-06T00:00:00+00:00",
    )


def test_lifecycle_legal_path_and_event_log(tmp_path):
    import ledger

    db = tmp_path / "m.db"
    _insert(db)
    ledger.transition_induced_rule(
        db, "rule-1", "shadow", actor="gate", reason="passed", now_iso="t1", replay={"lift": 2}
    )
    ledger.transition_induced_rule(db, "rule-1", "active", actor="alice", reason="ok", now_iso="t2")
    ledger.transition_induced_rule(
        db, "rule-1", "rolled_back", actor="alice", reason="bad", now_iso="t3"
    )
    events = ledger.fetch_rule_events(db, "rule-1")
    assert [e["to_state"] for e in events] == ["draft", "shadow", "active", "rolled_back"]
    assert ledger.fetch_induced_rule(db, "rule-1")["replay"] == {"lift": 2}


def test_illegal_transitions_and_duplicates_raise(tmp_path):
    import ledger

    db = tmp_path / "m.db"
    _insert(db)
    with pytest.raises(ValueError):
        ledger.transition_induced_rule(db, "rule-1", "active", actor="a", reason="r", now_iso="t")
    with pytest.raises(ValueError):
        _insert(db)
    with pytest.raises(ValueError):
        ledger.transition_induced_rule(db, "nope", "shadow", actor="a", reason="r", now_iso="t")
```

- [ ] **Step 2: Run to verify failure**

Run: `python3 -m pytest tests/test_rule_induction.py -k lifecycle_legal -v`
Expected: FAIL with `AttributeError: module 'ledger' has no attribute 'insert_induced_rule'`

- [ ] **Step 3: Implement.** Append to `mosaic-api/schema.sql`:

```sql
-- Wonder rule induction (G5). induced_rules holds the current state of each
-- candidate; rule_lifecycle_events is the append-only audit trail.
CREATE TABLE IF NOT EXISTS induced_rules (
  rule_id TEXT PRIMARY KEY,
  entity_type TEXT NOT NULL,
  op TEXT NOT NULL,
  spec JSON NOT NULL,
  base_version TEXT NOT NULL,
  candidate_version TEXT NOT NULL UNIQUE,
  policy_hash TEXT NOT NULL,
  state TEXT NOT NULL
    CHECK (state IN ('draft', 'shadow', 'active', 'rolled_back', 'rejected')),
  support_count INTEGER NOT NULL,
  replay JSON,
  proposer TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rule_lifecycle_events (
  event_id INTEGER PRIMARY KEY AUTOINCREMENT,
  rule_id TEXT NOT NULL,
  from_state TEXT,
  to_state TEXT NOT NULL,
  actor TEXT NOT NULL,
  reason TEXT,
  created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_induced_rules_state ON induced_rules(state, entity_type);
CREATE INDEX IF NOT EXISTS idx_rule_events_rule ON rule_lifecycle_events(rule_id, event_id);
```

Append to `mosaic-api/ledger.py`:

```python
LEGAL_TRANSITIONS: dict[str, set[str]] = {
    "draft": {"shadow", "rejected"},
    "shadow": {"active", "rejected"},
    "active": {"rolled_back"},
    "rolled_back": set(),
    "rejected": set(),
}


def _rule_row(row: Any) -> dict[str, Any] | None:
    if row is None:
        return None
    out = dict(row)
    for key in ("spec", "replay"):
        if isinstance(out.get(key), str):
            out[key] = json.loads(out[key])
    return out


def insert_induced_rule(
    database_path: str | Path,
    *,
    rule_id: str,
    entity_type: str,
    op: str,
    spec: dict[str, Any],
    base_version: str,
    candidate_version: str,
    policy_hash: str,
    support_count: int,
    proposer: str,
    now_iso: str,
    state: str = "draft",
) -> None:
    connection = connect(database_path)
    try:
        try:
            connection.execute(
                "INSERT INTO induced_rules (rule_id, entity_type, op, spec, base_version, "
                "candidate_version, policy_hash, state, support_count, proposer, created_at, "
                "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (rule_id, entity_type, op, json.dumps(spec, sort_keys=True), base_version,
                 candidate_version, policy_hash, state, support_count, proposer, now_iso,
                 now_iso),
            )
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"induced rule {rule_id} or version {candidate_version} exists") from exc
        connection.execute(
            "INSERT INTO rule_lifecycle_events (rule_id, from_state, to_state, actor, reason, "
            "created_at) VALUES (?, NULL, ?, ?, ?, ?)",
            (rule_id, state, proposer, "induced", now_iso),
        )
        connection.commit()
    finally:
        connection.close()


def fetch_induced_rule(database_path: str | Path, rule_id: str) -> dict[str, Any] | None:
    connection = connect(database_path)
    try:
        return _rule_row(
            connection.execute("SELECT * FROM induced_rules WHERE rule_id = ?", (rule_id,)).fetchone()
        )
    finally:
        connection.close()


def list_induced_rules(
    database_path: str | Path, *, state: str | None = None, entity_type: str | None = None
) -> list[dict[str, Any]]:
    clauses, params = [], []
    if state:
        clauses.append("state = ?")
        params.append(state)
    if entity_type:
        clauses.append("entity_type = ?")
        params.append(entity_type)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    connection = connect(database_path)
    try:
        rows = connection.execute(
            f"SELECT * FROM induced_rules {where} ORDER BY created_at, rule_id", params
        ).fetchall()
    finally:
        connection.close()
    return [_rule_row(r) for r in rows]


def transition_induced_rule(
    database_path: str | Path,
    rule_id: str,
    to_state: str,
    *,
    actor: str,
    reason: str,
    now_iso: str,
    replay: dict[str, Any] | None = None,
) -> dict[str, Any]:
    connection = connect(database_path)
    try:
        row = connection.execute(
            "SELECT state FROM induced_rules WHERE rule_id = ?", (rule_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"induced rule {rule_id} not found")
        from_state = row["state"]
        if to_state not in LEGAL_TRANSITIONS.get(from_state, set()):
            raise ValueError(f"illegal transition {from_state} -> {to_state} for {rule_id}")
        if replay is not None:
            connection.execute(
                "UPDATE induced_rules SET state = ?, updated_at = ?, replay = ? WHERE rule_id = ?",
                (to_state, now_iso, json.dumps(replay, sort_keys=True), rule_id),
            )
        else:
            connection.execute(
                "UPDATE induced_rules SET state = ?, updated_at = ? WHERE rule_id = ?",
                (to_state, now_iso, rule_id),
            )
        connection.execute(
            "INSERT INTO rule_lifecycle_events (rule_id, from_state, to_state, actor, reason, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (rule_id, from_state, to_state, actor, reason, now_iso),
        )
        connection.commit()
    finally:
        connection.close()
    return fetch_induced_rule(database_path, rule_id) or {}


def fetch_rule_events(database_path: str | Path, rule_id: str) -> list[dict[str, Any]]:
    connection = connect(database_path)
    try:
        rows = connection.execute(
            "SELECT * FROM rule_lifecycle_events WHERE rule_id = ? ORDER BY event_id", (rule_id,)
        ).fetchall()
    finally:
        connection.close()
    return [dict(r) for r in rows]
```

- [ ] **Step 4: Run to verify pass**

Run: `python3 -m pytest tests/test_rule_induction.py tests/test_schema_contract.py -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add mosaic-api/schema.sql mosaic-api/ledger.py tests/test_rule_induction.py
git commit -m "feat(ledger): induced_rules and lifecycle events (REQ-503)"
```

---

### Task 4: Deterministic compiler

**Requirement:** REQ-504

**Files:**
- Create: `mosaic-api/rule_compiler.py`
- Modify: `tests/test_rule_induction.py` (append)

**Interfaces:**
- Consumes: `InducedRule` (Task 1), `policy_copilot.verify_with_engine(horn) -> dict` with key `compiles: bool | None`.
- Produces: `compile_rule(rule, policy_json: dict, horn: str, *, version: str) -> CompileResult` where `CompileResult` is a dataclass `(policy_json: dict, horn: str, reasons: list[str])`; `METRIC_LINES: str`; `with_metric_lines(horn) -> str`; `policy_hash(horn) -> str` (sha256 hex of the text).

Template facts (verified against `mkit` during the spec review):
- Exact-hop clauses are the two lines in the user, product and publication policies starting `hop(F, T) :- link(F, T, P), sole_proof(P), verified_hop(F, T, P).` and `hop(F, T) :- link(T, F, P), sole_proof(P), verified_hop(T, F, P).`
- The disagreement clause is `winners_disagree(A) :- win(F1), win(F2), F1 != F2, live(F1, A, V1, _, _, _, _), live(F2, A, V2, _, _, _, _), V1 != V2.`
- A compile refuses (reason, no output) if the expected anchor line is absent.

- [ ] **Step 1: Write the failing tests**

```python
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
USER_V3 = REPO / "trust-engine" / "policies" / "user" / "pol-2026-11-02-v1"


def _base():
    import json

    return json.loads(USER_V3.with_suffix(".json").read_text()), USER_V3.with_suffix(".mg").read_text()


def test_set_auth_rank_rewrites_matrix_and_fact_line():
    from rule_compiler import compile_rule

    pj, horn = _base()
    rule = InducedRule.model_validate(_rule(source="sap-like", rank=3, attribute="phone"))
    res = compile_rule(rule, pj, horn, version="pol-2026-11-06-i0001")
    assert not res.reasons
    assert res.policy_json["policy_version"] == "pol-2026-11-06-i0001"
    assert res.policy_json["authority_matrix"]["phone"]["sap-like"] == 3
    assert res.policy_json["thresholds"]["induced_ranks"] == {"phone": {"sap-like": 3}}
    assert 'auth_rank("phone", "sap-like", 3).' in res.horn
    assert 'auth_rank("phone", "sap-like", 1).' not in res.horn
    assert 'metric("out", A, V, X, R)' in res.horn


def test_set_auth_rank_refuses_ungoverned_attribute():
    from rule_compiler import compile_rule

    pj, horn = _base()
    rule = InducedRule.model_validate(_rule(attribute="shoe_size"))
    res = compile_rule(rule, pj, horn, version="v")
    assert res.reasons and "not governed" in res.reasons[0]


def test_compiler_is_deterministic():
    from rule_compiler import compile_rule

    pj, horn = _base()
    rule = InducedRule.model_validate(_rule())
    a = compile_rule(rule, pj, horn, version="v1")
    b = compile_rule(rule, pj, horn, version="v1")
    assert a.horn == b.horn and a.policy_json == b.policy_json


@pytest.mark.parametrize(
    "over",
    [
        dict(op="add_multivalued", source=None, rank=None, attribute="order_id"),
        dict(
            op="add_semantic_guard",
            source=None,
            rank=None,
            attribute="year",
            guard_type="exact_mismatch_blocks_link",
        ),
        dict(
            op="add_semantic_guard",
            source=None,
            rank=None,
            attribute="year",
            guard_type="null_blocks_link",
        ),
    ],
)
def test_every_template_compiles_under_the_engine(over, mkit_bin, monkeypatch):
    from policy_copilot import verify_with_engine
    from rule_compiler import compile_rule

    monkeypatch.setenv("MANGLEKIT_BIN", str(mkit_bin))
    pj, horn = _base()
    res = compile_rule(InducedRule.model_validate(_rule(**over)), pj, horn, version="v")
    assert not res.reasons
    assert verify_with_engine(res.horn)["compiles"] is True


def test_guard_templates_are_idempotent_and_stack():
    from rule_compiler import compile_rule

    pj, horn = _base()
    g1 = InducedRule.model_validate(
        _rule(op="add_semantic_guard", source=None, rank=None, attribute="year",
              guard_type="exact_mismatch_blocks_link")
    )
    first = compile_rule(g1, pj, horn, version="v1")
    again = compile_rule(g1, first.policy_json, first.horn, version="v2")
    assert again.horn.count("!guard_blocked(F, T)") == 1
    assert again.horn.count('guard_exact("year").') == 1


def test_refuses_when_anchor_line_missing():
    from rule_compiler import compile_rule

    pj, _ = _base()
    g = InducedRule.model_validate(
        _rule(op="add_semantic_guard", source=None, rank=None, attribute="year",
              guard_type="exact_mismatch_blocks_link")
    )
    res = compile_rule(g, pj, "outcome(A, V, X, R) :- a(A, V, X, R).\n", version="v")
    assert res.reasons and "anchor" in res.reasons[0]
```

- [ ] **Step 2: Run to verify failure**

Run: `python3 -m pytest tests/test_rule_induction.py -k "compiler or template or auth_rank_rewrites or anchor" -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'rule_compiler'`

- [ ] **Step 3: Write the implementation**

```python
"""Deterministic compiler: InducedRule + base policy -> candidate policy.

Fixed templates only. The model's output never becomes Datalog text; it picks
a template and fills identifier-validated slots. Every refusal returns a reason
and no output, so a rule the templates cannot express fails closed.
"""

from __future__ import annotations

import copy
import hashlib
import re
from dataclasses import dataclass, field
from typing import Any

from rule_induction import InducedRule

METRIC_LINES = (
    'metric("out", A, V, X, R) :- outcome(A, V, X, R).\n'
    'metric("lnk", F, T, P, "L1") :- vlink(F, T, P).\n'
)

HOP_A = "hop(F, T) :- link(F, T, P), sole_proof(P), verified_hop(F, T, P)."
HOP_B = "hop(F, T) :- link(T, F, P), sole_proof(P), verified_hop(T, F, P)."
WINNERS = (
    "winners_disagree(A) :- win(F1), win(F2), F1 != F2, live(F1, A, V1, _, _, _, _), "
    "live(F2, A, V2, _, _, _, _), V1 != V2."
)

GUARD_BLOCK = """
% >>> RULE-INDUCTION GUARD v1 (managed by rule_compiler.py)
guard_exact("__none__").
guard_null("__none__").
same_frag(F, G) :- link(F, G, "same_fragment").
same_frag(F, G) :- link(G, F, "same_fragment").
attr_of(F, A, V) :- live(F, A, V, _, _, _, _).
attr_of(F, A, V) :- same_frag(F, G), live(G, A, V, _, _, _, _).
has_attr_of(F, A) :- attr_of(F, A, _).
guard_blocked(F, T) :- guard_exact(A), link(F, T, P), P != "same_fragment", attr_of(F, A, V1), attr_of(T, A, V2), V1 != V2.
guard_blocked(F, T) :- guard_null(A), link(F, T, P), P != "same_fragment", attr_of(F, A, _), !has_attr_of(T, A).
guard_blocked(F, T) :- guard_null(A), link(F, T, P), P != "same_fragment", attr_of(T, A, _), !has_attr_of(F, A).
% <<< RULE-INDUCTION GUARD v1
"""

MULTI_BLOCK = '\n% rule-induction multivalued base\nmultivalued("__none__").\n'


@dataclass
class CompileResult:
    policy_json: dict[str, Any]
    horn: str
    reasons: list[str] = field(default_factory=list)


def policy_hash(horn: str) -> str:
    return hashlib.sha256(horn.encode("utf-8")).hexdigest()


def with_metric_lines(horn: str) -> str:
    if 'metric("out"' in horn:
        return horn
    return horn.rstrip("\n") + "\n\n" + METRIC_LINES


def _refuse(policy_json: dict[str, Any], horn: str, reason: str) -> CompileResult:
    return CompileResult(policy_json, horn, [reason])


def _set_auth_rank(rule: InducedRule, pj: dict[str, Any], horn: str) -> CompileResult:
    matrix = pj.get("authority_matrix", {})
    if rule.attribute not in matrix:
        return _refuse(pj, horn, f"attribute {rule.attribute!r} is not governed by this policy")
    matrix[rule.attribute][rule.source] = rule.rank
    pj.setdefault("thresholds", {}).setdefault("induced_ranks", {}).setdefault(
        rule.attribute, {}
    )[rule.source] = rule.rank
    lines = horn.splitlines()
    exact = re.compile(rf'^auth_rank\("{re.escape(rule.attribute)}", "{re.escape(rule.source)}", \d+\)\.\s*$')
    attr_lines = [i for i, ln in enumerate(lines) if ln.startswith(f'auth_rank("{rule.attribute}", ')]
    if not attr_lines:
        return _refuse(pj, horn, f"no auth_rank facts for {rule.attribute!r}; anchor missing")
    new_line = f'auth_rank("{rule.attribute}", "{rule.source}", {rule.rank}).'
    hit = next((i for i in attr_lines if exact.match(lines[i])), None)
    if hit is not None:
        lines[hit] = new_line
    else:
        lines.insert(attr_lines[-1] + 1, new_line)
    return CompileResult(pj, "\n".join(lines) + "\n")


def _add_multivalued(rule: InducedRule, pj: dict[str, Any], horn: str) -> CompileResult:
    if WINNERS not in horn and ", !multivalued(A)." not in horn:
        return _refuse(pj, horn, "winners_disagree anchor line not found")
    if ", !multivalued(A)." not in horn:
        horn = horn.replace(WINNERS, WINNERS[:-1] + ", !multivalued(A).")
    if 'multivalued("__none__")' not in horn:
        horn = horn.rstrip("\n") + "\n" + MULTI_BLOCK
    fact = f'multivalued("{rule.attribute}").'
    if fact not in horn:
        horn = horn.rstrip("\n") + "\n" + fact + "\n"
    return CompileResult(pj, horn)


def _add_guard(rule: InducedRule, pj: dict[str, Any], horn: str) -> CompileResult:
    if "!guard_blocked(F, T)" not in horn:
        if HOP_A not in horn or HOP_B not in horn:
            return _refuse(pj, horn, "exact-hop anchor lines not found")
        horn = horn.replace(HOP_A, HOP_A[:-1] + ", !guard_blocked(F, T).")
        horn = horn.replace(HOP_B, HOP_B[:-1] + ", !guard_blocked(T, F).")
        horn = horn.rstrip("\n") + "\n" + GUARD_BLOCK
    predicate = "guard_exact" if rule.guard_type == "exact_mismatch_blocks_link" else "guard_null"
    fact = f'{predicate}("{rule.attribute}").'
    if fact not in horn:
        horn = horn.replace(f'{predicate}("__none__").', f'{predicate}("__none__").\n{fact}', 1)
    return CompileResult(pj, horn)


def compile_rule(
    rule: InducedRule, policy_json: dict[str, Any], horn: str, *, version: str
) -> CompileResult:
    pj = copy.deepcopy(policy_json)
    pj["policy_version"] = version
    if rule.op == "set_auth_rank":
        result = _set_auth_rank(rule, pj, horn)
    elif rule.op == "add_multivalued":
        result = _add_multivalued(rule, pj, horn)
    elif rule.op == "add_semantic_guard":
        result = _add_guard(rule, pj, horn)
    else:
        return _refuse(pj, horn, f"{rule.op} has no template")
    if result.reasons:
        return result
    result.horn = with_metric_lines(result.horn)
    header = f"% policy_version: {version}"
    body = [ln for ln in result.horn.splitlines() if not ln.startswith("% policy_version:")]
    result.horn = "\n".join([header] + body) + "\n"
    return result
```

- [ ] **Step 4: Run to verify pass**

Run: `python3 -m pytest tests/test_rule_induction.py -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add mosaic-api/rule_compiler.py tests/test_rule_induction.py
git commit -m "feat(rules): template compiler for set_auth_rank, guard, multivalued (REQ-504)"
```

---

### Task 5: Engine overlay, candidates, reload, published_facts

**Requirement:** REQ-505

**Files:**
- Modify: `trust-engine/adapter.go` (struct `Engine`, `loadPolicies`, `NewEngine`, `ReloadPolicies`)
- Modify: `trust-engine/derive.go` (`resolvePolicyFile`)
- Modify: `trust-engine/metrics.go` (`ClusterMetrics`, outcomes loop)
- Modify: `trust-engine/main.go` (route, handler, env)
- Modify: `trust-engine/engine_test.go` (append)
- Modify: `mosaic-api/policies.py`
- Modify: `tests/test_rule_induction.py` (append)

**Interfaces:**
- Produces (Go): `const candidateDirName = "_candidates"`, `NewEngineWithOverlay(policyDir, overlayDir, taxonomyDir string) (*Engine, error)`, `loadPolicies(policyDir, overlayDir string)`, `POST /admin/reload` returning `{"status":"reloaded","policy_versions":{...}}`, `ClusterMetrics.PublishedFacts map[string]string` (JSON `published_facts`).
- Produces (Python): `policies.overlay_dir() -> Path | None` reading env `POLICY_OVERLAY_DIR`.

- [ ] **Step 1: Write the failing Go test** (append to `trust-engine/engine_test.go`; add `"encoding/json"` to its imports)

```go
func writePolicyFile(t *testing.T, dir string, p Policy) {
	t.Helper()
	if err := os.MkdirAll(dir, 0o755); err != nil {
		t.Fatal(err)
	}
	raw, err := json.Marshal(p)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, p.PolicyVersion+".json"), raw, 0o644); err != nil {
		t.Fatal(err)
	}
}

func TestOverlayCandidatesAreLoadedButNeverActive(t *testing.T) {
	base, overlay := t.TempDir(), t.TempDir()
	p := validPolicy()
	writePolicyFile(t, filepath.Join(base, "user"), p)

	cand := validPolicy()
	cand.PolicyVersion = "pol-test-v9"
	writePolicyFile(t, filepath.Join(overlay, candidateDirName, "user"), cand)

	policies, active, err := loadPolicies(base, overlay)
	if err != nil {
		t.Fatal(err)
	}
	if _, ok := policies["user"]["pol-test-v9"]; !ok {
		t.Fatal("candidate must be loaded so /metrics can pin it by exact version")
	}
	if active["user"] != "pol-test-v1" {
		t.Fatalf("candidate must never be active; active = %q", active["user"])
	}

	promoted := validPolicy()
	promoted.PolicyVersion = "pol-test-v2"
	writePolicyFile(t, filepath.Join(overlay, "user"), promoted)
	_, active, err = loadPolicies(base, overlay)
	if err != nil {
		t.Fatal(err)
	}
	if active["user"] != "pol-test-v2" {
		t.Fatalf("promoted overlay version must be active; active = %q", active["user"])
	}
}
```

- [ ] **Step 2: Run to verify failure**

Run: `cd trust-engine && go test -count=1 -run TestOverlayCandidates ./...`
Expected: FAIL (`too many arguments in call to loadPolicies` / `undefined: candidateDirName`)

- [ ] **Step 3: Implement the Go changes.**

In `adapter.go`, add the constant and struct field, replace `loadPolicies`, `NewEngine` and `ReloadPolicies`:

```go
// candidateDirName holds staged-but-inactive policies inside the overlay. The
// leading underscore keeps it out of entityDirs, so nothing scans it for
// activation; candidates are reachable only by exact version.
const candidateDirName = "_candidates"

type policyFile struct {
	path      string
	candidate bool
}

func collectPolicyFiles(policyDir, overlayDir, entityType string) ([]policyFile, error) {
	var out []policyFile
	add := func(dir string, candidate bool) error {
		files, err := filepath.Glob(filepath.Join(dir, "*.json"))
		if err != nil {
			return fmt.Errorf("glob policies in %s: %w", dir, err)
		}
		sort.Strings(files)
		for _, f := range files {
			out = append(out, policyFile{path: f, candidate: candidate})
		}
		return nil
	}
	if err := add(filepath.Join(policyDir, entityType), false); err != nil {
		return nil, err
	}
	if overlayDir != "" {
		if err := add(filepath.Join(overlayDir, entityType), false); err != nil {
			return nil, err
		}
		if err := add(filepath.Join(overlayDir, candidateDirName, entityType), true); err != nil {
			return nil, err
		}
	}
	return out, nil
}

func loadPolicies(policyDir, overlayDir string) (map[string]map[string]Policy, map[string]string, error) {
	policies := make(map[string]map[string]Policy)
	activeVersion := make(map[string]string)

	entityTypes, err := entityDirs(policyDir)
	if err != nil {
		return nil, nil, err
	}
	if len(entityTypes) == 0 {
		return nil, nil, fmt.Errorf("no policy JSON for any entity type under %s", policyDir)
	}
	for _, entityType := range entityTypes {
		files, err := collectPolicyFiles(policyDir, overlayDir, entityType)
		if err != nil {
			return nil, nil, err
		}
		if len(files) == 0 {
			continue
		}
		policies[entityType] = make(map[string]Policy)
		versions := make([]string, 0, len(files))
		for _, pf := range files {
			raw, err := os.ReadFile(pf.path)
			if err != nil {
				return nil, nil, fmt.Errorf("read policy %s: %w", pf.path, err)
			}
			decoder := json.NewDecoder(bytes.NewReader(raw))
			decoder.DisallowUnknownFields()
			var policy Policy
			if err := decoder.Decode(&policy); err != nil {
				return nil, nil, fmt.Errorf("parse policy %s: %w", pf.path, err)
			}
			if err := validatePolicy(entityType, policy); err != nil {
				return nil, nil, fmt.Errorf("invalid policy %s: %w", pf.path, err)
			}
			if _, exists := policies[entityType][policy.PolicyVersion]; exists {
				return nil, nil, fmt.Errorf("duplicate policy version %q for %s", policy.PolicyVersion, entityType)
			}
			policies[entityType][policy.PolicyVersion] = policy
			if !pf.candidate {
				versions = append(versions, policy.PolicyVersion)
			}
		}
		sort.Strings(versions)
		activeVersion[entityType] = versions[len(versions)-1]
	}
	return policies, activeVersion, nil
}

func NewEngine(policyDir, taxonomyDir string) (*Engine, error) {
	return NewEngineWithOverlay(policyDir, "", taxonomyDir)
}

// NewEngineWithOverlay adds a writable overlay (promoted policies plus
// _candidates/) on top of the baked policy directory.
func NewEngineWithOverlay(policyDir, overlayDir, taxonomyDir string) (*Engine, error) {
	policies, activeVersion, err := loadPolicies(policyDir, overlayDir)
	if err != nil {
		return nil, err
	}
	engine := &Engine{
		policyDir:     policyDir,
		overlayDir:    overlayDir,
		taxonomyDir:   taxonomyDir,
		policies:      policies,
		activeVersion: activeVersion,
		taxonomies:    make(map[string]Taxonomy),
	}
	if err := engine.reloadTaxonomies(); err != nil {
		return nil, err
	}
	return engine, nil
}

func (e *Engine) ReloadPolicies() error {
	policies, activeVersion, err := loadPolicies(e.policyDir, e.overlayDir)
	if err != nil {
		return err
	}
	e.mu.Lock()
	e.policies = policies
	e.activeVersion = activeVersion
	e.mu.Unlock()
	return nil
}
```

Add `overlayDir string` to the `Engine` struct (after `policyDir string`) and delete the old `NewEngine` body and old `ReloadPolicies` body.

In `derive.go`, inside `resolvePolicyFile`, directly after the first `if _, err := os.Stat(policyFile); err == nil { return policyFile, nil }` block, insert:

```go
	if e.overlayDir != "" {
		for _, dir := range []string{
			filepath.Join(e.overlayDir, entityType),
			filepath.Join(e.overlayDir, candidateDirName, entityType),
		} {
			overlayFile := filepath.Join(dir, policyVersion+".mg")
			if _, err := os.Stat(overlayFile); err == nil {
				return overlayFile, nil
			}
		}
	}
```

In `metrics.go`, add to `ClusterMetrics` after `PublishedAttrs`:

```go
	// PublishedFacts maps each published attribute to the winning fact id, so a
	// replay can tell "still published" from "published, but a different winner".
	PublishedFacts map[string]string `json:"published_facts,omitempty"`
```

and replace the outcomes loop head so it records winners:

```go
	published := map[string]bool{}
	publishedFacts := map[string]string{}
	escalated := map[string]bool{}
	rules := map[string]bool{}
	ruleCounts := map[string]int{}
	for _, row := range outcomes {
		switch row.V {
		case "published":
			published[row.A] = true
			publishedFacts[row.A] = row.X
```

then after `cm.PublishedAttrs = sortedKeys(published)` add `cm.PublishedFacts = publishedFacts`.

In `main.go`: change line 27 to `engine, err := NewEngineWithOverlay(policyDir, os.Getenv("POLICY_OVERLAY_DIR"), taxonomyDir)`, register `mux.HandleFunc("POST /admin/reload", engine.handleReload)` beside the other routes, and add:

```go
// handleReload re-reads the policy directories. mosaic-api calls it after it
// promotes or retires an overlay policy; SIGHUP cannot cross containers. A
// failed reload keeps the previous policies in force.
func (e *Engine) handleReload(w http.ResponseWriter, _ *http.Request) {
	if err := e.ReloadPolicies(); err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]string{"status": "error", "error": err.Error()})
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"status": "reloaded", "policy_versions": e.PolicyVersions()})
}
```

Update the existing callers of `loadPolicies(` in `engine_test.go`, if any, to pass `""` as the second argument.

- [ ] **Step 4: Python overlay loading.** In `mosaic-api/policies.py` add after `policies_dir()`:

```python
def overlay_dir() -> Path | None:
    """Writable overlay holding promoted induced policies (env POLICY_OVERLAY_DIR)."""
    raw = os.environ.get("POLICY_OVERLAY_DIR", "").strip()
    return Path(raw) if raw else None
```

and in `load_policies`, replace the inner `for path in sorted(entity_dir.glob("*.json")):` loop with:

```python
        paths = sorted(entity_dir.glob("*.json"))
        overlay = overlay_dir()
        if overlay is not None:
            # `_candidates/` is deliberately not read here: a candidate is never active.
            paths += sorted((overlay / entity_dir.name).glob("*.json"))
        for path in paths:
            versions.append(Policy.model_validate_json(path.read_text(encoding="utf-8")))
```

Test (append to `tests/test_rule_induction.py`):

```python
def test_overlay_promoted_policy_wins_and_candidates_are_ignored(tmp_path, monkeypatch):
    import json

    import policies

    overlay = tmp_path / "overlay"
    pj, _ = _base()
    promoted = dict(pj, policy_version="pol-2026-11-06-i0001")
    cand = dict(pj, policy_version="pol-2026-12-31-i0009")
    (overlay / "user").mkdir(parents=True)
    (overlay / "_candidates" / "user").mkdir(parents=True)
    (overlay / "user" / "pol-2026-11-06-i0001.json").write_text(json.dumps(promoted))
    (overlay / "_candidates" / "user" / "pol-2026-12-31-i0009.json").write_text(json.dumps(cand))
    monkeypatch.setenv("POLICY_OVERLAY_DIR", str(overlay))
    assert policies.load_policies()["user"].policy_version == "pol-2026-11-06-i0001"
```

- [ ] **Step 5: Run to verify pass**

Run: `cd trust-engine && go vet ./... && go test -count=1 ./... && cd .. && python3 -m pytest tests/test_rule_induction.py tests/test_rules_user.py -q`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add trust-engine mosaic-api/policies.py tests/test_rule_induction.py
git commit -m "feat(engine): policy overlay, inactive candidates, /admin/reload, published_facts (REQ-505)"
```

---

### Task 6: Three-stage gate with ledger replay

**Requirement:** REQ-506

**Files:**
- Create: `mosaic-api/rule_replay.py`
- Modify: `tests/conftest.py` (`_composed_policy_dir`)
- Modify: `tests/test_rule_induction.py` (append)

**Interfaces:**
- Consumes: `compile_rule`/`with_metric_lines` (Task 4), `policy_copilot.verify_with_engine`, `routes.pipeline._clusters_from_ledger(settings) -> (clusters, fingerprint)`, engine `POST /metrics` (`trust_engine_url` with `/derive` replaced).
- Produces:
  - `apply_overrides(clusters, overrides: dict[str, dict[str, int]]) -> list[dict]` (deep copy; sets `authority_rank` for listed (attribute, source) pairs)
  - `protected_sets(database_path, entity_type) -> tuple[set[tuple[str, str]], set[str], set[str]]` returning `(protected_attrs {(entity_id, attribute)}, protected_clusters, rejected_clusters)`
  - `compare(baseline, candidate, protected_attrs, protected_clusters, rejected_clusters) -> dict` with keys `regressions, flips, lift, tightened, errors, clusters, passed`
  - `async evaluate(settings, clusters, entity_type, version, overrides, taxonomy_version) -> dict[str, dict]` (entity_id to `ClusterMetrics` JSON)
  - `run_traps(composed_dir: Path) -> tuple[str, str]` returning `("pass"|"fail"|"skipped", output_tail)`; env `RULE_INDUCTION_TRAPS=off` yields `"skipped"`.
  - `gate_passes(stage1: dict, traps: str, replay: dict) -> bool`
- conftest hook: env `TRAPS_POLICY_DIR` makes `_composed_policy_dir()` return that directory verbatim.

- [ ] **Step 1: Write the failing tests**

```python
def _cm(eid, pub=(), esc=(), facts=None):
    return {
        "entity_id": eid,
        "published_attrs": list(pub),
        "escalated_attrs": list(esc),
        "published_facts": facts or {a: f"{eid}-{a}" for a in pub},
    }


def test_compare_counts_protected_regressions_flips_and_lift():
    from rule_replay import compare

    base = {"e1": _cm("e1", pub=["phone"]), "e2": _cm("e2", esc=["phone"]), "e3": _cm("e3", pub=["phone"])}
    cand = {"e1": _cm("e1", pub=["phone"], facts={"phone": "other"}), "e2": _cm("e2", pub=["phone"]),
            "e3": _cm("e3", esc=["phone"])}
    out = compare(base, cand, {("e1", "phone")}, set(), set())
    assert out["flips"] == 1 and out["regressions"] == 0
    assert out["lift"] == 1 and out["tightened"] == 1
    assert out["passed"] is False  # a flip on a protected record fails the gate


def test_compare_protected_regression_fails_and_clean_lift_passes():
    from rule_replay import compare

    base = {"e1": _cm("e1", pub=["phone"]), "e2": _cm("e2", esc=["phone"])}
    bad = {"e1": _cm("e1", esc=["phone"]), "e2": _cm("e2", pub=["phone"])}
    assert compare(base, bad, {("e1", "phone")}, set(), set())["regressions"] == 1
    good = {"e1": _cm("e1", pub=["phone"]), "e2": _cm("e2", pub=["phone"])}
    out = compare(base, good, {("e1", "phone")}, set(), set())
    assert out["passed"] is True and out["lift"] == 1


def test_missing_candidate_cluster_is_an_error_not_a_pass():
    from rule_replay import compare

    out = compare({"e1": _cm("e1", pub=["phone"])}, {}, set(), set(), set())
    assert out["errors"] == 1 and out["passed"] is False


def test_apply_overrides_reranks_only_listed_pairs():
    from rule_replay import apply_overrides

    clusters = [{"entity_id": "e", "candidate_facts": [
        {"attribute": "phone", "source": "sap-like", "authority_rank": 1},
        {"attribute": "phone", "source": "ciam-like", "authority_rank": 3},
    ]}]
    out = apply_overrides(clusters, {"phone": {"sap-like": 3}})
    assert [f["authority_rank"] for f in out[0]["candidate_facts"]] == [3, 3]
    assert clusters[0]["candidate_facts"][0]["authority_rank"] == 1  # input untouched


def test_traps_off_is_skipped_and_gate_requires_explicitness(monkeypatch):
    from rule_replay import gate_passes, run_traps

    monkeypatch.setenv("RULE_INDUCTION_TRAPS", "off")
    status, _ = run_traps(tmp_dir := Path("."))
    assert status == "skipped"
    replay = {"passed": True}
    assert gate_passes({"compiles": True}, "skipped", replay) is True
    assert gate_passes({"compiles": None}, "pass", replay) is False  # engine undecided
    assert gate_passes({"compiles": True}, "fail", replay) is False
    assert gate_passes({"compiles": True}, "pass", {"passed": False}) is False
```

- [ ] **Step 2: Run to verify failure**

Run: `python3 -m pytest tests/test_rule_induction.py -k "compare or overrides or traps_off or missing_candidate" -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'rule_replay'`

- [ ] **Step 3: Write the implementation**

```python
"""Verification gate for induced rules: engine compile, trap suite, ledger replay.

Anything the gate cannot decide is a failure. The baseline and candidate are
evaluated by the same engine endpoint over the same ledger clusters, so a
difference is attributable to the policy alone.
"""

from __future__ import annotations

import copy
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx
import ledger
from config import Settings


class ReplayError(RuntimeError):
    """The replay could not be completed; the gate treats this as a failure."""


def apply_overrides(
    clusters: list[dict[str, Any]], overrides: dict[str, dict[str, int]]
) -> list[dict[str, Any]]:
    out = copy.deepcopy(clusters)
    if not overrides:
        return out
    for cluster in out:
        for fact in cluster.get("candidate_facts", []):
            rank = overrides.get(fact.get("attribute"), {}).get(fact.get("source"))
            if rank is not None:
                fact["authority_rank"] = rank
    return out


def protected_sets(
    database_path: str | Path, entity_type: str
) -> tuple[set[tuple[str, str]], set[str], set[str]]:
    connection = ledger.connect(database_path)
    try:
        approved = {
            (r["entity_id"], r["attribute"])
            for r in connection.execute(
                "SELECT entity_id, attribute FROM candidate_facts "
                "WHERE entity_type = ? AND source = 'steward-approved'",
                (entity_type,),
            ).fetchall()
        }
        accepted: set[str] = set()
        rejected: set[str] = set()
        for r in connection.execute(
            "SELECT left_cluster, right_cluster, status FROM merge_proposals "
            "WHERE entity_type = ? AND status IN ('accepted', 'rejected')",
            (entity_type,),
        ).fetchall():
            (accepted if r["status"] == "accepted" else rejected).update(
                (r["left_cluster"], r["right_cluster"])
            )
    finally:
        connection.close()
    return approved, accepted, rejected - accepted


def compare(
    baseline: dict[str, dict[str, Any]],
    candidate: dict[str, dict[str, Any]],
    protected_attrs: set[tuple[str, str]],
    protected_clusters: set[str],
    rejected_clusters: set[str],
) -> dict[str, Any]:
    regressions = flips = lift = tightened = errors = 0
    for eid, base in baseline.items():
        cand = candidate.get(eid)
        if cand is None:
            errors += 1
            continue
        base_pub, cand_pub = set(base["published_attrs"]), set(cand["published_attrs"])
        for attr in base_pub:
            protected = (eid, attr) in protected_attrs or eid in protected_clusters
            if attr not in cand_pub:
                if protected:
                    regressions += 1
                else:
                    tightened += 1
                    if eid in rejected_clusters:
                        lift += 1
            elif protected and base.get("published_facts", {}).get(attr) != cand.get(
                "published_facts", {}
            ).get(attr):
                flips += 1
        lift += len(set(base["escalated_attrs"]) & cand_pub)
    return {
        "regressions": regressions,
        "flips": flips,
        "lift": lift,
        "tightened": tightened,
        "errors": errors,
        "clusters": len(baseline),
        "passed": errors == 0 and regressions == 0 and flips == 0 and lift > 0,
    }


async def evaluate(
    settings: Settings,
    clusters: list[dict[str, Any]],
    entity_type: str,
    version: str,
    overrides: dict[str, dict[str, int]],
    taxonomy_version: str,
) -> dict[str, dict[str, Any]]:
    subset = [c for c in clusters if c.get("entity_type") == entity_type]
    payload = {
        "policy_version": version,
        "policy_versions": {entity_type: version},
        "taxonomy_version": taxonomy_version,
        "clusters": apply_overrides(subset, overrides),
        "concurrency": 4,
    }
    url = settings.trust_engine_url.rsplit("/", 1)[0] + "/metrics"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(300.0)) as client:
            response = await client.post(url, json=payload)
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPError as exc:
        raise ReplayError(f"metrics call failed for {version}: {exc}") from exc
    if data.get("errors"):
        raise ReplayError(f"{len(data['errors'])} cluster error(s) under {version}")
    return {c["entity_id"]: c for c in data["clusters"]}


def run_traps(composed_dir: Path) -> tuple[str, str]:
    if os.environ.get("RULE_INDUCTION_TRAPS", "run").strip().lower() == "off":
        return "skipped", "RULE_INDUCTION_TRAPS=off"
    root = Path(__file__).resolve().parents[1]
    suite = root / "tests" / "test_traps.py"
    if not suite.exists():
        return "fail", "trap suite not present in this runtime"
    env = dict(os.environ, POLICY_DIR=str(composed_dir), TRAPS_POLICY_DIR=str(composed_dir))
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-x", str(suite)],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
    )
    return ("pass" if proc.returncode == 0 else "fail"), (proc.stdout + proc.stderr)[-800:]


def gate_passes(stage1: dict[str, Any], traps: str, replay: dict[str, Any]) -> bool:
    return stage1.get("compiles") is True and traps in ("pass", "skipped") and bool(replay.get("passed"))
```

In `tests/conftest.py`, at the top of `_composed_policy_dir()` immediately after the `if _COMPOSED_DIR is not None: return _COMPOSED_DIR` lines, insert:

```python
    only = os.environ.get("TRAPS_POLICY_DIR", "").strip()
    if only:
        _COMPOSED_DIR = Path(only)
        return _COMPOSED_DIR
```

- [ ] **Step 4: Run to verify pass**

Run: `python3 -m pytest tests/test_rule_induction.py tests/test_traps.py -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add mosaic-api/rule_replay.py tests/conftest.py tests/test_rule_induction.py
git commit -m "feat(rules): three-stage gate with protected-record replay (REQ-506)"
```

---

### Task 7: Induction orchestration (mock and Wonder)

**Requirement:** REQ-507

**Files:**
- Create: `mosaic-api/rule_lifecycle.py` (overlay file operations only in this task)
- Modify: `mosaic-api/rule_induction.py` (append)
- Modify: `tests/test_rule_induction.py` (append)

**Interfaces:**
- Consumes: Tasks 1-6, `policy_copilot.propose_channel(settings) -> (model_id, channel)`, `meta_client.chat_json(...) -> (parsed, usage)`, `policies.policies_dir()`, `taxonomies.default_version(taxonomies, entity_type)`.
- Produces in `rule_lifecycle.py`:
  - `read_policy_files(entity_type, version, overlay) -> tuple[dict, str]` (searches base dir, overlay, `_candidates`)
  - `stage_candidate(overlay, entity_type, version, policy_json, horn) -> None`
  - `unstage_candidate(overlay, entity_type, version) -> None`
  - `async reload_engine(settings) -> None` (raises `RuntimeError` on non-200)
  - `next_version(active: str, today: str, existing: set[str]) -> str`
- Produces in `rule_induction.py`: `mock_induce(evidence) -> RuleInductionSpec`, `async live_induce(settings, evidence, current_matrix) -> tuple[RuleInductionSpec, dict]`, `rule_id_for(rule, base_version) -> str`, `async induce(settings, *, entity_type, policies, taxonomies, overlay, now_iso, today) -> dict` returning `{"entity_type", "proposer", "rules": [{"rule_id", "state", "reason", "replay"}], "dropped": [...]}`.

Behaviour of `induce`, in order: collect evidence; propose; `partition_by_evidence`; for each kept rule compute `rule_id`, skip duplicates already in the ledger (reported as `duplicate`); compile against the active base files (refusal goes to `dropped`); allocate a version; `verify_with_engine` (stage 1); stage the candidate and a baseline twin (`<active>-base`, same JSON with that version, horn through `with_metric_lines`); reload the engine; replay with `evaluate` for baseline and candidate; compose the traps directory (base policies, overlay-active, plus the candidate files); `run_traps`; record the rule as `shadow` if `gate_passes` else `rejected` (rejected rules have their candidate files removed); always remove the baseline twin and reload.

- [ ] **Step 1: Write the failing tests**

```python
def test_mock_induce_demotes_sources_stewards_keep_overruling():
    from rule_induction import mock_induce

    ev = {"attribute_sources": [
        {"attribute": "phone", "source": "ciam-like", "agree": 4, "disagree": 0},
        {"attribute": "phone", "source": "sap-like", "agree": 0, "disagree": 5},
        {"attribute": "phone", "source": "salesforce-like", "agree": 1, "disagree": 1},
    ]}
    spec = mock_induce(ev)
    got = {(r.source, r.rank) for r in spec.induced_rules}
    assert got == {("ciam-like", 1), ("sap-like", 3)}


def test_next_version_sorts_after_active_and_skips_taken():
    from rule_lifecycle import next_version

    assert next_version("pol-2026-11-02-v1", "2026-11-06", set()) == "pol-2026-11-06-i0001"
    taken = {"pol-2026-11-06-i0001"}
    assert next_version("pol-2026-11-06-i0001", "2026-11-06", taken) == "pol-2026-11-06-i0002"


def test_stage_and_unstage_candidate_files(tmp_path):
    from rule_lifecycle import read_policy_files, stage_candidate, unstage_candidate

    pj, horn = _base()
    stage_candidate(tmp_path, "user", "pol-x", dict(pj, policy_version="pol-x"), horn)
    got_json, got_horn = read_policy_files("user", "pol-x", tmp_path)
    assert got_json["policy_version"] == "pol-x" and got_horn == horn
    unstage_candidate(tmp_path, "user", "pol-x")
    assert not (tmp_path / "_candidates" / "user" / "pol-x.json").exists()


def test_rule_id_is_deterministic():
    from rule_induction import rule_id_for

    r = InducedRule.model_validate(_rule())
    assert rule_id_for(r, "pol-a") == rule_id_for(r, "pol-a")
    assert rule_id_for(r, "pol-a") != rule_id_for(r, "pol-b")
```

An end-to-end test against a live engine (uses the overlay engine fixture defined in this step in the test file):

```python
@pytest.fixture()
def overlay_stack(trust_engine_binary, mkit_bin, tmp_path, monkeypatch):
    """Engine + API sharing one overlay directory, TRAPS off (suite is run by CI directly)."""
    import dataclasses

    from conftest import TrustEngine
    from config import Settings
    from fastapi.testclient import TestClient
    from main import create_app

    overlay = tmp_path / "overlay"
    overlay.mkdir()
    monkeypatch.setenv("POLICY_OVERLAY_DIR", str(overlay))
    monkeypatch.setenv("RULE_INDUCTION_TRAPS", "off")
    monkeypatch.setenv("MANGLEKIT_BIN", str(mkit_bin))
    engine = TrustEngine(trust_engine_binary, mkit_bin, policy_dir=REPO / "trust-engine" / "policies").start()
    settings = Settings(
        use_mock_muse=True, meta_model_api_key="", muse_model_id="", embedding_model="",
        embedding_version="", embedding_dim=None, trust_engine_url=engine.url, manglekit_bin="",
        database_path=str(tmp_path / "m.db"), enable_background_tasks=False,
    )
    with TestClient(create_app(settings)) as client:
        yield client, settings, overlay
    engine.stop()


def test_induce_end_to_end_records_shadow_or_rejected_and_never_activates(overlay_stack):
    import asyncio

    import ledger
    from rule_induction import induce

    client, settings, overlay = overlay_stack
    app = client.app
    _seed(settings.database_path)
    out = asyncio.run(
        induce(
            settings,
            entity_type="user",
            policies=app.state.policies,
            taxonomies=app.state.taxonomies,
            overlay=overlay,
            now_iso="2026-11-06T00:00:00+00:00",
            today="2026-11-06",
        )
    )
    assert out["rules"], out
    for r in out["rules"]:
        assert r["state"] in ("shadow", "rejected")
    rows = ledger.list_induced_rules(settings.database_path)
    assert all(r["state"] in ("shadow", "rejected") for r in rows)
    from policies import load_policies

    assert load_policies()["user"].policy_version == app.state.policies["user"].policy_version
    assert not list((overlay / "user").glob("*.json"))  # nothing promoted
```

- [ ] **Step 2: Run to verify failure**

Run: `python3 -m pytest tests/test_rule_induction.py -k "mock_induce or next_version or stage_and_unstage or rule_id_is or end_to_end" -v`
Expected: FAIL with `ImportError`/`ModuleNotFoundError` for `rule_lifecycle` and `mock_induce`

- [ ] **Step 3: Implement `rule_lifecycle.py` (file operations)**

```python
"""Overlay file operations and engine reload for induced policies.

State is location: `<overlay>/_candidates/<entity>/` is staged but inactive,
`<overlay>/<entity>/` is active. Both loaders ignore `_candidates` for
activation, so staging can never change what publishes.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import httpx
from config import Settings
from policies import policies_dir

CANDIDATES = "_candidates"


def _dirs(overlay: Path, entity_type: str) -> list[Path]:
    return [policies_dir() / entity_type, overlay / entity_type, overlay / CANDIDATES / entity_type]


def read_policy_files(entity_type: str, version: str, overlay: Path) -> tuple[dict[str, Any], str]:
    for directory in _dirs(overlay, entity_type):
        j, m = directory / f"{version}.json", directory / f"{version}.mg"
        if j.exists() and m.exists():
            return json.loads(j.read_text(encoding="utf-8")), m.read_text(encoding="utf-8")
    raise FileNotFoundError(f"policy {entity_type}/{version} not found in base or overlay")


def stage_candidate(
    overlay: Path, entity_type: str, version: str, policy_json: dict[str, Any], horn: str
) -> None:
    target = overlay / CANDIDATES / entity_type
    target.mkdir(parents=True, exist_ok=True)
    (target / f"{version}.mg").write_text(horn, encoding="utf-8")
    (target / f"{version}.json").write_text(
        json.dumps(policy_json, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def unstage_candidate(overlay: Path, entity_type: str, version: str) -> None:
    target = overlay / CANDIDATES / entity_type
    for suffix in (".json", ".mg"):
        (target / f"{version}{suffix}").unlink(missing_ok=True)


def activate_files(overlay: Path, entity_type: str, version: str) -> None:
    src = overlay / CANDIDATES / entity_type
    dest = overlay / entity_type
    dest.mkdir(parents=True, exist_ok=True)
    for suffix in (".mg", ".json"):  # .json last: the loaders key off it
        shutil.move(str(src / f"{version}{suffix}"), str(dest / f"{version}{suffix}"))


def deactivate_files(overlay: Path, entity_type: str, version: str) -> None:
    src = overlay / entity_type
    dest = overlay / CANDIDATES / entity_type
    dest.mkdir(parents=True, exist_ok=True)
    for suffix in (".json", ".mg"):  # .json first: stops being active immediately
        shutil.move(str(src / f"{version}{suffix}"), str(dest / f"{version}{suffix}"))


async def reload_engine(settings: Settings) -> None:
    url = settings.trust_engine_url.rsplit("/", 1)[0] + "/admin/reload"
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(url)
    if response.status_code != 200:
        raise RuntimeError(f"engine reload failed (HTTP {response.status_code}): {response.text[:300]}")


def next_version(active: str, today: str, existing: set[str]) -> str:
    for n in range(1, 10000):
        candidate = f"pol-{today}-i{n:04d}"
        if candidate > active and candidate not in existing:
            return candidate
    raise RuntimeError(f"no free induced version after {active!r} for {today}")
```

- [ ] **Step 4: Implement the orchestration** (append to `mosaic-api/rule_induction.py`; add `import hashlib`, `import tempfile`, `import shutil`, `from policy_copilot import propose_channel, verify_with_engine` to the imports)

```python
def rule_id_for(rule: InducedRule, base_version: str) -> str:
    key = "|".join(
        str(x)
        for x in (rule.entity_type, rule.op, rule.attribute, rule.source, rule.rank,
                  rule.guard_type, base_version)
    )
    return "rule-" + hashlib.sha256(key.encode()).hexdigest()[:12]


def mock_induce(evidence: dict[str, Any]) -> RuleInductionSpec:
    """Deterministic offline proposer: promote sources stewards always side with,
    demote sources they always overrule. Guards need a model and are not guessed."""
    rules: list[dict[str, Any]] = []
    for row in evidence.get("attribute_sources", []):
        agree, disagree = row["agree"], row["disagree"]
        if agree >= MIN_SUPPORT and disagree == 0:
            rank, support = 1, agree
        elif disagree >= MIN_SUPPORT and agree == 0:
            rank, support = 3, disagree
        else:
            continue
        rules.append(
            {
                "op": "set_auth_rank",
                "entity_type": evidence.get("entity_type", "user"),
                "attribute": row["attribute"],
                "source": row["source"],
                "rank": rank,
                "guard_type": None,
                "support_count": support,
                "counterexamples": 0,
                "rationale": f"stewards agreed {agree} and disagreed {disagree} times",
            }
        )
    return RuleInductionSpec.model_validate({"induced_rules": rules})


async def live_induce(
    settings: Any, evidence: dict[str, Any], current_matrix: dict[str, Any]
) -> tuple[RuleInductionSpec, dict[str, Any]]:
    from meta_client import chat_json

    model_id, _channel = propose_channel(settings)
    parsed, usage = await chat_json(
        settings,
        model=model_id,
        system=SYSTEM_PROMPT,
        user=json.dumps({"evidence": evidence, "authority_matrix": current_matrix}, sort_keys=True),
        schema_name="mosaic_rule_induction",
        schema=SPEC_JSON_SCHEMA,
        reasoning_effort="medium",
        prompt_cache_key="mosaic-rule-induction-v1",
    )
    return RuleInductionSpec.model_validate(parsed), usage


async def induce(
    settings: Any,
    *,
    entity_type: str,
    policies: dict[str, Any],
    taxonomies: dict[str, Any],
    overlay: Path,
    now_iso: str,
    today: str,
) -> dict[str, Any]:
    """Propose, compile, gate and record candidates. Never activates anything."""
    import rule_lifecycle as lifecycle
    import rule_replay as replay
    from policies import policies_dir
    from rule_compiler import compile_rule, policy_hash, with_metric_lines
    from routes.pipeline import _clusters_from_ledger
    from taxonomies import default_version

    active = policies[entity_type]
    base_json, base_horn = lifecycle.read_policy_files(entity_type, active.policy_version, overlay)
    evidence = collect_evidence(settings.database_path, entity_type)
    model_id, channel = propose_channel(settings)
    usage: dict[str, Any] | None = None
    try:
        if settings.use_mock_muse:
            spec = mock_induce(evidence)
        else:
            spec, usage = await live_induce(settings, evidence, base_json["authority_matrix"])
    except Exception as exc:  # noqa: BLE001 - proposer failure must fail closed
        return {"entity_type": entity_type, "proposer": channel, "rules": [], "dropped": [],
                "error": f"proposer unavailable or left the vocabulary: {exc}"}

    kept, dropped = partition_by_evidence(spec)
    clusters, _fp = _clusters_from_ledger(settings)
    protected_attrs, protected_clusters, rejected_clusters = replay.protected_sets(
        settings.database_path, entity_type
    )
    taxonomy_version = default_version(taxonomies, entity_type)
    existing = {r["candidate_version"] for r in ledger.list_induced_rules(settings.database_path)}
    results: list[dict[str, Any]] = []

    for rule in kept:
        rule_id = rule_id_for(rule, active.policy_version)
        if ledger.fetch_induced_rule(settings.database_path, rule_id):
            results.append({"rule_id": rule_id, "state": "duplicate", "reason": "already induced"})
            continue
        version = lifecycle.next_version(active.policy_version, today, existing)
        compiled = compile_rule(rule, base_json, base_horn, version=version)
        if compiled.reasons:
            dropped.append({"rule": rule.model_dump(), "reason": "; ".join(compiled.reasons)})
            continue
        existing.add(version)
        stage1 = verify_with_engine(compiled.horn)
        twin = f"{active.policy_version}-base"
        lifecycle.stage_candidate(overlay, entity_type, version, compiled.policy_json, compiled.horn)
        lifecycle.stage_candidate(
            overlay, entity_type, twin, dict(base_json, policy_version=twin),
            with_metric_lines(base_horn),
        )
        replay_report: dict[str, Any] = {"passed": False}
        traps, traps_tail = "fail", "not run"
        try:
            await lifecycle.reload_engine(settings)
            base_rows = await replay.evaluate(
                settings, clusters, entity_type, twin,
                base_json.get("thresholds", {}).get("induced_ranks", {}), taxonomy_version,
            )
            cand_rows = await replay.evaluate(
                settings, clusters, entity_type, version,
                compiled.policy_json.get("thresholds", {}).get("induced_ranks", {}),
                taxonomy_version,
            )
            replay_report = replay.compare(
                base_rows, cand_rows, protected_attrs, protected_clusters, rejected_clusters
            )
            composed = Path(tempfile.mkdtemp(prefix="mosaic-gate-"))
            shutil.copytree(policies_dir(), composed, dirs_exist_ok=True)
            for src in (overlay / entity_type).glob("*"):
                shutil.copy(src, composed / entity_type / src.name)
            for suffix in (".json", ".mg"):
                shutil.copy(
                    overlay / "_candidates" / entity_type / f"{version}{suffix}",
                    composed / entity_type / f"{version}{suffix}",
                )
            traps, traps_tail = replay.run_traps(composed)
        except Exception as exc:  # noqa: BLE001 - an undecided gate is a failed gate
            replay_report = {"passed": False, "error": str(exc)}
        passed = replay.gate_passes(stage1, traps, replay_report)
        report = {"stage1": stage1, "traps": traps, "traps_tail": traps_tail, "replay": replay_report}
        ledger.insert_induced_rule(
            settings.database_path, rule_id=rule_id, entity_type=entity_type, op=rule.op,
            spec=rule.model_dump(), base_version=active.policy_version,
            candidate_version=version, policy_hash=policy_hash(compiled.horn),
            support_count=rule.support_count, proposer=model_id or channel, now_iso=now_iso,
        )
        state = "shadow" if passed else "rejected"
        ledger.transition_induced_rule(
            settings.database_path, rule_id, state, actor="gate",
            reason="gate passed" if passed else "gate failed", now_iso=now_iso, replay=report,
        )
        if not passed:
            lifecycle.unstage_candidate(overlay, entity_type, version)
        lifecycle.unstage_candidate(overlay, entity_type, twin)
        try:
            await lifecycle.reload_engine(settings)
        except RuntimeError:
            pass  # the next promote or induce reloads again; candidates are inert either way
        results.append({"rule_id": rule_id, "state": state, "version": version, "report": report})

    return {"entity_type": entity_type, "proposer": model_id or channel, "usage": usage,
            "rules": results, "dropped": dropped}
```

Also add `import json` and `from pathlib import Path` and `import ledger` to the imports of `rule_induction.py` if not already present.

- [ ] **Step 5: Run to verify pass**

Run: `python3 -m pytest tests/test_rule_induction.py -q`
Expected: PASS (the end-to-end test records `shadow` or `rejected`; either is valid, activation must not have happened)

- [ ] **Step 6: Commit**

```bash
git add mosaic-api/rule_lifecycle.py mosaic-api/rule_induction.py tests/test_rule_induction.py
git commit -m "feat(rules): induction orchestration with mock and Wonder proposers (REQ-507)"
```

---

### Task 8: Lifecycle API, promote, rollback, freeze, intake re-rank

**Requirement:** REQ-508

**Files:**
- Create: `mosaic-api/routes/rules.py`
- Modify: `mosaic-api/rule_lifecycle.py` (append `promote`, `rollback`)
- Modify: `mosaic-api/main.py` (import and router tuple)
- Modify: `mosaic-api/publisher.py` (`_resolve_policy`, intake re-rank)
- Modify: `mosaic-api/routes/steward.py` (`steward_reject`, auto-rollback hook)
- Modify: `tests/test_rule_induction.py` (append)

**Interfaces:**
- Produces in `rule_lifecycle.py`:
  - `async promote(app, rule_id, *, actor, now_iso) -> dict` raising `LifecycleError(status_code, message)`
  - `async rollback(app, rule_id, *, actor, reason, now_iso) -> dict`
  - `class LifecycleError(Exception)` with `.status_code` and `.message`
  - `async maybe_auto_rollback(app, decision_id) -> str | None`
- Routes:
  - `POST /api/v1/rules/induce` body `{"entity_type": str}`
  - `GET /api/v1/rules/lifecycle?state=&entity_type=`
  - `GET /api/v1/rules/signals?entity_type=` returns `{"entity_type", "resolved_labels", "threshold": 20}`
  - `POST /api/v1/rules/{rule_id}/promote` body `{"by": str}`
  - `POST /api/v1/rules/{rule_id}/rollback` body `{"by": str, "reason": str}`

Rules of the lifecycle:
- Promote requires state `shadow`; refused with 409 while `app.state.autonomy_frozen` is true or `AUTONOMY_KILL_SWITCH` is set; refused with 409 when the rule's `base_version` is no longer the entity's active version (stale; re-induce); on any reload failure the files move back and the answer is 502.
- Rollback requires state `active` and that the rule's version is the entity's current active version (409 otherwise, since later versions were compiled on top of it).
- After either, `app.state.policies = policies.load_policies()` so the write gate and `/resolve` see the new active version.
- Without `POLICY_OVERLAY_DIR`, every route answers 503.

- [ ] **Step 1: Write the failing tests**

```python
def _stage_shadow_rule(client, settings, overlay):
    """Insert a shadow rule backed by real candidate files for the active user policy."""
    import ledger
    from rule_compiler import compile_rule, policy_hash
    from rule_lifecycle import read_policy_files, stage_candidate

    active = client.app.state.policies["user"]
    pj, horn = read_policy_files("user", active.policy_version, overlay)
    rule = InducedRule.model_validate(_rule(source="sap-like", rank=3))
    version = "pol-2026-11-06-i0001"
    res = compile_rule(rule, pj, horn, version=version)
    stage_candidate(overlay, "user", version, res.policy_json, res.horn)
    ledger.insert_induced_rule(
        settings.database_path, rule_id="rule-t", entity_type="user", op="set_auth_rank",
        spec=rule.model_dump(), base_version=active.policy_version, candidate_version=version,
        policy_hash=policy_hash(res.horn), support_count=5, proposer="mock",
        now_iso="2026-11-06T00:00:00+00:00",
    )
    ledger.transition_induced_rule(
        settings.database_path, "rule-t", "shadow", actor="gate", reason="ok",
        now_iso="2026-11-06T00:00:01+00:00", replay={"passed": True},
    )
    return version


def test_promote_activates_and_rollback_restores(overlay_stack):
    client, settings, overlay = overlay_stack
    before = client.app.state.policies["user"].policy_version
    version = _stage_shadow_rule(client, settings, overlay)
    r = client.post("/api/v1/rules/rule-t/promote", json={"by": "alice"})
    assert r.status_code == 200, r.text
    assert client.app.state.policies["user"].policy_version == version
    r = client.post("/api/v1/rules/rule-t/rollback", json={"by": "alice", "reason": "test"})
    assert r.status_code == 200, r.text
    assert client.app.state.policies["user"].policy_version == before
    states = [e["to_state"] for e in client.get("/api/v1/rules/lifecycle").json()["rules"][0]["events"]]
    assert states == ["draft", "shadow", "active", "rolled_back"]


def test_frozen_blocks_promotion_and_non_shadow_is_refused(overlay_stack):
    client, settings, overlay = overlay_stack
    _stage_shadow_rule(client, settings, overlay)
    client.post("/api/v1/autonomy/freeze")
    assert client.post("/api/v1/rules/rule-t/promote", json={"by": "alice"}).status_code == 409
    client.post("/api/v1/autonomy/unfreeze")
    assert client.post("/api/v1/rules/rule-t/rollback", json={"by": "a", "reason": "r"}).status_code == 409


def test_rules_api_is_503_without_overlay(api_client, monkeypatch):
    monkeypatch.delenv("POLICY_OVERLAY_DIR", raising=False)
    assert api_client.get("/api/v1/rules/lifecycle").status_code == 503


def test_induced_rank_override_is_applied_at_intake(overlay_stack):
    client, settings, overlay = overlay_stack
    _stage_shadow_rule(client, settings, overlay)
    assert client.post("/api/v1/rules/rule-t/promote", json={"by": "alice"}).status_code == 200
    from publisher import apply_induced_ranks
    from schemas import Fragment

    frag = Fragment(source="sap-like", source_id="s1", attribute="phone", value="+84 900 000 001",
                    authority_rank=1, event_time="2026-11-06T00:00:00+00:00", verified=True,
                    ttl_seconds=3600)
    other = frag.model_copy(update={"source": "ciam-like", "source_id": "s2", "authority_rank": 3})
    out = apply_induced_ranks(client.app.state.policies["user"], [frag, other])
    assert [f.authority_rank for f in out] == [3, 3]
```

- [ ] **Step 2: Run to verify failure**

Run: `python3 -m pytest tests/test_rule_induction.py -k "promote or frozen or 503 or induced_rank" -v`
Expected: FAIL (`404` on `/api/v1/rules/...`, `ImportError: apply_induced_ranks`)

- [ ] **Step 3: Implement `promote`/`rollback`** (append to `rule_lifecycle.py`; add `import ledger` and `from policies import load_policies, overlay_dir` to its imports)

```python
class LifecycleError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _frozen(app: Any) -> bool:
    return bool(getattr(app.state, "autonomy_frozen", False)) or bool(
        getattr(app.state.settings, "autonomy_kill_switch", False)
    )


async def promote(app: Any, rule_id: str, *, actor: str, now_iso: str) -> dict[str, Any]:
    settings: Settings = app.state.settings
    overlay = overlay_dir()
    rule = ledger.fetch_induced_rule(settings.database_path, rule_id)
    if rule is None:
        raise LifecycleError(404, f"rule {rule_id} not found")
    if rule["state"] != "shadow":
        raise LifecycleError(409, f"rule is {rule['state']}; only shadow rules can be promoted")
    if _frozen(app):
        raise LifecycleError(409, "autonomy is frozen; promotion refused")
    entity = rule["entity_type"]
    if app.state.policies[entity].policy_version != rule["base_version"]:
        raise LifecycleError(409, "stale: the active policy moved since induction; induce again")
    activate_files(overlay, entity, rule["candidate_version"])
    try:
        await reload_engine(settings)
        app.state.policies = load_policies()
    except Exception as exc:  # noqa: BLE001 - restore the previous state, then report
        deactivate_files(overlay, entity, rule["candidate_version"])
        try:
            await reload_engine(settings)
        except Exception:  # noqa: BLE001
            pass
        app.state.policies = load_policies()
        raise LifecycleError(502, f"engine reload failed, promotion undone: {exc}") from exc
    return ledger.transition_induced_rule(
        settings.database_path, rule_id, "active", actor=actor, reason="promoted", now_iso=now_iso
    )


async def rollback(app: Any, rule_id: str, *, actor: str, reason: str, now_iso: str) -> dict[str, Any]:
    settings: Settings = app.state.settings
    overlay = overlay_dir()
    rule = ledger.fetch_induced_rule(settings.database_path, rule_id)
    if rule is None:
        raise LifecycleError(404, f"rule {rule_id} not found")
    if rule["state"] != "active":
        raise LifecycleError(409, f"rule is {rule['state']}; only active rules can be rolled back")
    entity = rule["entity_type"]
    if app.state.policies[entity].policy_version != rule["candidate_version"]:
        raise LifecycleError(409, "a later policy is active; roll that one back first")
    deactivate_files(overlay, entity, rule["candidate_version"])
    try:
        await reload_engine(settings)
    except Exception as exc:  # noqa: BLE001
        activate_files(overlay, entity, rule["candidate_version"])
        raise LifecycleError(502, f"engine reload failed, rollback undone: {exc}") from exc
    app.state.policies = load_policies()
    return ledger.transition_induced_rule(
        settings.database_path, rule_id, "rolled_back", actor=actor, reason=reason, now_iso=now_iso
    )


async def maybe_auto_rollback(app: Any, decision_id: str, now_iso: str) -> str | None:
    """A steward overruling a decision made under an active induced rule retires it."""
    if overlay_dir() is None:
        return None
    settings: Settings = app.state.settings
    decision = ledger.fetch_decision(settings.database_path, decision_id)
    if not decision:
        return None
    for rule in ledger.list_induced_rules(settings.database_path, state="active"):
        if rule["candidate_version"] == decision["policy_version"]:
            try:
                await rollback(
                    app, rule["rule_id"], actor="auto",
                    reason=f"steward rejected decision {decision_id} made under this rule",
                    now_iso=now_iso,
                )
            except LifecycleError:
                return None
            return rule["rule_id"]
    return None
```

- [ ] **Step 4: Implement the routes** — `mosaic-api/routes/rules.py`:

```python
"""Rule induction lifecycle (G5).

  POST /api/v1/rules/induce            run induction for an entity type (gate included)
  GET  /api/v1/rules/lifecycle         rules with state, replay metrics and event trail
  GET  /api/v1/rules/signals           resolved label count vs the induction threshold
  POST /api/v1/rules/{id}/promote      shadow -> active (blocked while frozen)
  POST /api/v1/rules/{id}/rollback     active -> rolled_back, previous policy restored

Mutating calls ride the same bearer-token middleware as every other write route.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import ledger
import rule_induction
import rule_lifecycle
from config import Settings
from fastapi import APIRouter, HTTPException, Request
from policies import overlay_dir

router = APIRouter()
LABEL_THRESHOLD = 20


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _require_overlay():
    overlay = overlay_dir()
    if overlay is None:
        raise HTTPException(status_code=503, detail="POLICY_OVERLAY_DIR is not configured")
    return overlay


async def _body(request: Request) -> dict[str, Any]:
    try:
        data = await request.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _by(body: dict[str, Any]) -> str:
    by = str(body.get("by") or "").strip()
    if not by:
        raise HTTPException(status_code=422, detail="'by' must name the person acting")
    return by


@router.post("/api/v1/rules/induce")
async def induce(request: Request) -> dict[str, Any]:
    overlay = _require_overlay()
    body = await _body(request)
    entity_type = str(body.get("entity_type") or "").strip()
    state = request.app.state
    if entity_type not in state.policies:
        raise HTTPException(status_code=422, detail=f"unknown entity_type {entity_type!r}")
    return await rule_induction.induce(
        state.settings,
        entity_type=entity_type,
        policies=state.policies,
        taxonomies=state.taxonomies,
        overlay=overlay,
        now_iso=_now(),
        today=_now()[:10],
    )


@router.get("/api/v1/rules/lifecycle")
def lifecycle(request: Request, state: str | None = None, entity_type: str | None = None) -> dict[str, Any]:
    _require_overlay()
    settings: Settings = request.app.state.settings
    rules = ledger.list_induced_rules(settings.database_path, state=state, entity_type=entity_type)
    for rule in rules:
        rule["events"] = ledger.fetch_rule_events(settings.database_path, rule["rule_id"])
    return {"rules": rules}


@router.get("/api/v1/rules/signals")
def signals(request: Request, entity_type: str) -> dict[str, Any]:
    _require_overlay()
    settings: Settings = request.app.state.settings
    return {
        "entity_type": entity_type,
        "resolved_labels": rule_induction.label_count(settings.database_path, entity_type),
        "threshold": LABEL_THRESHOLD,
    }


@router.post("/api/v1/rules/{rule_id}/promote")
async def promote(rule_id: str, request: Request) -> dict[str, Any]:
    _require_overlay()
    by = _by(await _body(request))
    try:
        return await rule_lifecycle.promote(request.app, rule_id, actor=by, now_iso=_now())
    except rule_lifecycle.LifecycleError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/api/v1/rules/{rule_id}/rollback")
async def rollback(rule_id: str, request: Request) -> dict[str, Any]:
    _require_overlay()
    body = await _body(request)
    by = _by(body)
    reason = str(body.get("reason") or "manual rollback").strip()[:500]
    try:
        return await rule_lifecycle.rollback(
            request.app, rule_id, actor=by, reason=reason, now_iso=_now()
        )
    except rule_lifecycle.LifecycleError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
```

In `mosaic-api/main.py`: add `from routes import rules as rules_routes` to the import block (alphabetical, after `resolve`) and `rules_routes,` to the router tuple after `autonomy_routes,`.

- [ ] **Step 5: Intake re-rank and auto-rollback hook.** In `mosaic-api/publisher.py`, add above `_resolve_policy`:

```python
def apply_induced_ranks(policy: Any, fragments: list[Any]) -> list[Any]:
    """Re-rank only (attribute, source) pairs an induced rule changed.

    Ingest takes ranks from caller data while the engine pins listed sources to
    the matrix (checkRankCoherence). Without this, an induced rank change would
    reject every fragment still carrying the old rank. Pairs not named in
    `thresholds.induced_ranks` are untouched, so the coherence traps still hold.
    """
    overrides = (getattr(policy, "thresholds", None) or {}).get("induced_ranks") or {}
    if not overrides:
        return fragments
    out = []
    for fragment in fragments:
        rank = overrides.get(fragment.attribute, {}).get(fragment.source)
        out.append(fragment.model_copy(update={"authority_rank": rank}) if rank is not None else fragment)
    return out
```

and in `_resolve_policy`, directly after `check_attributes(policy, ...)`:

```python
    request.fragments[:] = apply_induced_ranks(policy, request.fragments)
```

In `mosaic-api/routes/steward.py`, in `steward_reject`, make the function `async def`, and insert before its final `return`:

```python
    if item.get("decision_id"):
        from datetime import UTC, datetime

        import rule_lifecycle

        await rule_lifecycle.maybe_auto_rollback(
            request.app, item["decision_id"], datetime.now(UTC).isoformat()
        )
```

Test (append):

```python
def test_steward_reject_under_active_rule_rolls_it_back(overlay_stack):
    import ledger

    client, settings, overlay = overlay_stack
    version = _stage_shadow_rule(client, settings, overlay)
    client.post("/api/v1/rules/rule-t/promote", json={"by": "alice"})
    conn = ledger.connect(settings.database_path)
    conn.execute(
        "INSERT INTO decisions (decision_id, work_id, idempotency_key, payload_hash, verdict, "
        "policy_version, created_at) VALUES ('d1', 'w', 'k', 'h', 'escalated', ?, 't')",
        (version,),
    )
    conn.execute(
        "INSERT INTO steward_queue (steward_id, entity_type, entity_id, attribute, owner, deadline, "
        "fallback, status, decision_id) VALUES ('s1', 'user', 'e1', 'phone', 'o', 'd', 'f', 'pending', 'd1')"
    )
    conn.commit()
    conn.close()
    assert client.post("/steward/s1/reject").status_code == 200
    assert ledger.fetch_induced_rule(settings.database_path, "rule-t")["state"] == "rolled_back"
```

- [ ] **Step 6: Run to verify pass**

Run: `python3 -m pytest tests/test_rule_induction.py tests/test_traps.py tests/test_flows.py tests/test_rules_user.py -q`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add mosaic-api tests/test_rule_induction.py
git commit -m "feat(rules): lifecycle API, promote/rollback, freeze, intake re-rank (REQ-508)"
```

---

### Task 9: Deployment wiring and documentation

**Requirement:** REQ-509

**Files:**
- Modify: `docker-compose.yml`
- Modify: `trust-engine/entrypoint.sh`
- Modify: `mosaic-api/entrypoint.sh`
- Modify: `.env.example`
- Modify: `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`
- Modify: `STATE.md`

- [ ] **Step 1: Compose wiring.** Add a named volume `mosaic-policy` and mount it at `/app/policy-overlay` in both `trust-engine` and `mosaic-api`; set `POLICY_OVERLAY_DIR: /app/policy-overlay` in both services' `environment`; add `RULE_INDUCTION_TRAPS: "off"` to `mosaic-api` (the trap suite is not shipped in the runtime image; CI runs it). Declare `mosaic-policy:` under the top-level `volumes:`.

- [ ] **Step 2: Entrypoint ownership.** In `trust-engine/entrypoint.sh` add, before the final `exec`: `chown -R app:app /app/policy-overlay 2>/dev/null || true`. Apply the same line to `mosaic-api/entrypoint.sh` before its final `exec`. Both run as root first, as the existing `chown` lines show.

- [ ] **Step 3: Configuration docs.** Append to `.env.example`:

```
# Wonder rule induction (G5). Shared writable overlay for promoted/candidate policies.
POLICY_OVERLAY_DIR=
# run (default) executes tests/test_traps.py in the gate; off records the stage as skipped.
RULE_INDUCTION_TRAPS=run
```

- [ ] **Step 4: Architecture and roadmap.** In `docs/ARCHITECTURE.md` add a section "Rule induction (G5)" stating: Wonder proposes a closed-vocabulary spec; templates compile; three-stage gate; candidates are inert until promoted; promotion and rollback are human actions through `/api/v1/rules/*`; canary is not implemented. In `docs/ROADMAP.md` mark G5 as "implemented through shadow/active; canary and worker auto-trigger open". State no measured result: the plan produces none until a live run is logged under `docs/runs/`.

- [ ] **Step 5: Update `STATE.md`** `next action` to: "Canary slice (needs publisher write-gate change), `map_taxonomy_alias`, worker auto-trigger at 20 labels".

- [ ] **Step 6: Full verification**

Run, in order:
```bash
python3 -m pytest -q
python3 -m ruff check mosaic-api matching-engine scripts tests shared
python3 -m black --check mosaic-api matching-engine scripts tests shared
(cd trust-engine && go vet ./... && go test -count=1 ./...)
docker compose config -q
python3 .agents/scripts/code_gate.py . --strict --run-baseline
```
Expected: all exit 0. If `docker compose` is unavailable, record that as unverified in the commit message rather than claiming it passed.

- [ ] **Step 7: Commit**

```bash
git add docker-compose.yml trust-engine/entrypoint.sh mosaic-api/entrypoint.sh .env.example docs STATE.md
git commit -m "feat(rules): shared policy overlay wiring and docs (REQ-509)"
```

---

## Self-Review

**Spec coverage**

| Spec section | Task |
|---|---|
| 2 safety invariants 1-2 (model proposes, closed vocabulary) | 1, 4 |
| 2 invariant 3 (zero-regression replay) | 6, 7 |
| 2 invariant 4 (rollback, kill switch) | 8 (rollback; freeze blocks promotion) |
| 3 data contract | 1 |
| 4 replay gate (compile, traps, replay) | 6, 7 |
| 5 lifecycle | 3, 8 (canary deferred, F7) |
| 5 rolled_back on steward rejection | 8 (`maybe_auto_rollback`) |
| 6 endpoints | 8 (+ `signals`) |
| 7 touchpoints | 1-8 (module split noted) |
| 1 trigger at >= 20 labels | 8 `signals` only; worker auto-trigger deferred |
| `map_taxonomy_alias` | schema only; recorded as dropped (F10) |

**Placeholder scan:** no deferred-work markers inside tasks; every code step carries code. Deferred items are named in "Spec Review" with reasons.

**Type consistency:** `InducedRule`/`RuleInductionSpec` (Task 1) are consumed unchanged in 4 and 7. `compile_rule(...) -> CompileResult(policy_json, horn, reasons)` is used with those names in 7 and in the Task 8 test helper. `ledger.insert_induced_rule`/`transition_induced_rule` signatures in Task 3 match their calls in 7 and 8. `read_policy_files(entity_type, version, overlay)`, `stage_candidate(overlay, entity_type, version, policy_json, horn)` and `next_version(active, today, existing)` match between Task 7 definitions and uses. `replay.compare` keys (`regressions, flips, lift, tightened, errors, clusters, passed`) match `gate_passes`. `ClusterMetrics.published_facts` (Task 5) is read as `published_facts` in `compare`.

**Known risks to watch during execution**
- `overlay_stack` starts a second engine per test; if the suite gets slow, share it at module scope.
- `induce` runs the trap suite as a subprocess (up to 900 s per candidate). CI should set `RULE_INDUCTION_TRAPS=run`; local iteration can use `off`, which the report records as `skipped`.
- Task 7's end-to-end test accepts `shadow` or `rejected`: it proves nothing activates, not that the mock evidence yields a passing rule. A passing-rule fixture belongs with the first live run log.
