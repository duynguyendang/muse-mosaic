# Wonder-Powered Datalog Rule Induction Design Spec

- **Date:** 2026-11-06
- **Status:** Approved (Brainstorming Phase completed)
- **Workstream:** G5 (Rule induction and lifecycle, Roadmap M4/A4)
- **Primary Proposer:** `muse-wonder-1.0` (Governance position B)
- **Decision Engine:** Manglekit Datalog Trust Engine (`trust-engine/`)

---

## 1. Problem Statement & Motivation

In Muse Mosaic's fail-closed architecture, traditional rules and policies are written manually by developers or stewards.
While the system successfully gathers human feedback:
1. **Steward Conflict Resolutions (`POST /steward/{id}/approve|reject`):** Field authority conflicts when ties or missing rules occur.
2. **Merge Suggestions Feedback (`POST /api/v1/suggestions/{id}/accept|reject`):** Human labels for borderline/suggested candidate merges.

Currently, these valuable signals remain passive logs in the SQLite ledger. They do not directly feed back into enhancing the deterministic Datalog Horn clauses.

Furthermore, on dirty benchmarks like DBLP-ACM and Amazon-Google, Muse precision is currently below the 99.5% auto-floor required by `MUSE_AUTO_WITNESS` due to repetitive over-merging on specific conflicting attributes (e.g. publication `year` mismatch, product `model_number` discrepancy).

This spec defines an autonomous feedback loop where **Wonder (`muse-wonder-1.0`)** acts as a governance reasoning agent to induce closed-vocabulary policy modifications, compiles them via deterministic templates into Datalog, proves zero-regression via a ledger replay gate, and safely promotes rules through a canary lifecycle.

---

## 2. Architecture & Invariants

```text
 ┌────────────────────────────────────────────────────────┐
 │                   Feedback Signals                     │
 │  - Steward Decisions (Attribute preference)            │
 │  - Suggestion Labels (Accept / Reject pairs)           │
 └───────────────────────────┬────────────────────────────┘
                             │
                             ▼ (Threshold: >= 20 new labels or manual API)
 ┌────────────────────────────────────────────────────────┐
 │                 Wonder Rule Inducer                    │
 │               (muse-wonder-1.0 agent)                  │
 │  - Analyzes conflict distributions & negative patterns │
 │  - Emits strictly validated RuleInductionSpec JSON     │
 └───────────────────────────┬────────────────────────────┘
                             │
                             ▼ (Deterministic Python templates)
 ┌────────────────────────────────────────────────────────┐
 │               Datalog Horn Compiler                    │
 │  - Translates Spec into Horn Clauses (.mg)             │
 │  - Closed vocabulary: auth_rank, semantic_guard,       │
 │    multivalued, taxonomy_alias                         │
 └───────────────────────────┬────────────────────────────┘
                             │
                             ▼
 ┌────────────────────────────────────────────────────────┐
 │              3-Stage Verification Gate                 │
 │  1. Engine Syntax & Stratification (mkit eval)         │
 │  2. Release Traps Suite (test_traps.py)                │
 │  3. Historical Ledger Replay (Zero-Regression + Lift)  │
 └───────────────────────────┬────────────────────────────┘
                             │ (PASS)
                             ▼
 ┌────────────────────────────────────────────────────────┐
 │           Canary Promotion Lifecycle                   │
 │  Draft ➔ Canary (1-5% cluster hash) ➔ Active (Hot reload)
 │  (Auto-rollback on new conflict / kill switch freeze)  │
 └────────────────────────────────────────────────────────┘
```

### Safety Invariants
1. **Model Proposes, Deterministic Gate Decides:** Wonder never writes raw Datalog Horn text and never publishes directly.
2. **Closed Vocabulary:** Wonder output is restricted by JSON Schema to authorized policy modifications: `set_auth_rank`, `add_semantic_guard`, `add_multivalued`, `map_taxonomy_alias`.
3. **Zero-Regression Replay Gate:** A candidate policy is rejected immediately if it reverses any previously approved steward decision or violates baseline trap tests.
4. **Instant Rollback & Kill-Switch:** Rules in Canary or Active state can be rolled back to the previous version with a single API call or via the `/api/v1/autonomy/freeze` circuit breaker.

---

## 3. Data Contract: `RuleInductionSpec`

The model output schema is strictly enforced via Pydantic:

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "RuleInductionSpec",
  "type": "object",
  "properties": {
    "induced_rules": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "op": {
            "type": "string",
            "enum": ["set_auth_rank", "add_semantic_guard", "add_multivalued", "map_taxonomy_alias"]
          },
          "entity_type": { "type": "string" },
          "attribute": { "type": "string" },
          "source": { "type": ["string", "null"] },
          "rank": { "type": ["integer", "null"] },
          "guard_type": {
            "type": ["string", "null"],
            "enum": ["exact_mismatch_blocks_link", "null_blocks_link"]
          },
          "support_count": { "type": "integer", "minimum": 1 },
          "counterexamples": { "type": "integer", "minimum": 0 },
          "rationale": { "type": "string" }
        },
        "required": ["op", "entity_type", "attribute", "support_count", "counterexamples", "rationale"],
        "additionalProperties": false
      }
    }
  },
  "required": ["induced_rules"],
  "additionalProperties": false
}
```

---

## 4. Replay Backtest & Zero-Regression Gate

Before any drafted rule moves to Canary:
1. **Compilation Check:** Hand compiled `.mg` text to `mkit eval` with probe data to confirm stratified negation and valid syntax.
2. **Regression Check on History:**
   - Retrieve all historical resolved decisions from the SQLite ledger.
   - Run the Trust Engine with the candidate policy draft.
   - Calculate:
     $$\text{Regressions} = \sum [\text{old\_verdict} == \text{'golden'} \land \text{new\_verdict} \neq \text{'golden'}]$$
     $$\text{Flips} = \sum [\text{winning\_source changed on previously approved record}]$$
     $$\text{Lift} = \text{Resolved disputes previously escalated} + \text{Blocked false merges}$$
   - **Acceptance Condition:** $\text{Regressions} == 0 \land \text{Flips} == 0 \land \text{Lift} > 0$.

---

## 5. Promotion Lifecycle & Canary Deployment

Rules advance through four distinct states:
1. `draft`: Emitted by Wonder and compiled into candidate Horn text.
2. `shadow`: Replayed against historical ledger data; evaluated against incoming batches without affecting published goldens.
3. `canary`: Applied only to a deterministic slice of clusters (e.g. `sha256(cluster_id) % 100 < CANARY_PERCENTAGE`).
4. `active`: Promoted to the active policy version, saved into the policy volume, and reloaded in `trust-engine` via `SIGHUP`.
5. `rolled_back`: If a steward rejects an auto-derived decision under the rule, the rule automatically rolls back to the prior stable policy snapshot.

---

## 6. API Endpoints

- `POST /api/v1/rules/induce`: Trigger rule induction on demand or from worker batch events.
- `GET /api/v1/rules/lifecycle`: List all candidate and active induced rules, their state, support counts, and replay lift metrics.
- `POST /api/v1/rules/{rule_id}/promote`: Manually promote a shadow rule to canary or active.
- `POST /api/v1/rules/{rule_id}/rollback`: Demote an active or canary rule back to retired/rolled_back state and reload the previous policy version.

---

## 7. Implementation Plan & Touchpoints

- **`mosaic-api/rule_induction.py`**: Wonder prompt compiler, closed vocabulary parser, Datalog template generator, and replay test harness.
- **`mosaic-api/ledger.py`**: Tables `induced_rules` and `rule_lifecycle_events` for deterministic auditability.
- **`mosaic-api/routes/rules.py`**: FastAPI routing for rule induction and lifecycle operations.
- **`tests/test_rule_induction.py`**: Comprehensive pytest coverage for mock & live channels, compilation, replay gates, and rollback behavior.
