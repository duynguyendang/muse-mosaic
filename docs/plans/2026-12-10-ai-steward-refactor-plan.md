# AI Steward Refactor Plan — 2026-12-10

Continuation plan from commit `028156f` on `dev`, sequenced by dependency.
Status is updated as blocks land; each block only merges when the full test
suite stays green (one pre-existing environment failure excluded: the Olist
raw dataset at `/tmp/opencode/olist` is absent in this environment).

## Block A — In-Process Manglekit & Single Model `muse-spark` ✅ DONE (`d410bfa`)

- [x] **T1. Manglekit in-process** — `trust-engine/eval.go` evaluates through
  the manglekit SDK (`Client.Engine()` → `LoadPolicy`/`LoadFacts`/`Query`)
  with a fresh engine per evaluation and a local flattener formatting
  integers with `%d` (lifts the old `%g` 1e6 ``mangleNumberBound``).
  `TRUST_EVAL_MODE=cli` keeps the subprocess fallback. Dockerfile drops the
  `mkitbuild` stage. Indicative latency ~7ms/eval in Go tests; a 4-year-span
  cluster derives `published` (`TestInProcessDeriveLongSpanPublishes`).
- [x] **T2. Taxonomy hot-reload off the hot path** — `Taxonomy()` is
  read-lock only; a 2s ticker + SIGHUP reload in `main.go`, plus a throttled
  (250ms) access-path recheck and `POST /reload-taxonomies` so the steward
  Accept flow sees its new version immediately. Directory stats are no
  longer proportional to request count.
- [x] **T3. Single model** — `WONDER_MODEL_ID` removed from config (still
  read → warning, ignored); `proposer_channel()` and
  `adjudicate_escalation()` use `settings.muse_model_id` (`LLM_MODEL`)
  everywhere. `scripts/verify_wonder.py` → `scripts/verify_model.py`.

## Block B — AI Steward Tier-1 Governed by Datalog ✅ DONE (`e4c1e4f`, `9e5889b`)

- [x] **T4. Two-tier `steward_queue` migration** — idempotent `init_db()`
  upgrade adds `tier`, `ai_verdict`, `ai_rationale`, `ai_evidence_ids`,
  `audit_sampled`; statuses `pending_ai → ai_resolved | pending_human →
  approved/rejected/superseded` (legacy `pending` rows stay human-actionable).
  Publisher routes suggest/auto escalations to `pending_ai` (tier `ai`).
- [x] **T5. `steward_service.py` extraction** — `steward_derive`,
  `reject_steward`, `do_split`, `steward_accept_taxonomy` are transport-free
  `(settings, policies, taxonomies, expected_structures)` functions;
  `routes/steward.py` only validates HTTP. Human source stays
  `steward-approved`.
- [x] **T6. `ai_steward.py`** — 4 read-only tools (`get_golden_history`,
  `get_entity_evidence`, `get_cluster_graph`, `dry_run_derive`; max 4 calls),
  closed `AiStewardVerdict` schema. `suggest`/`shadow` record the verdict and
  escalate; `auto` approves via `steward_service` with
  `source="ai-steward"` only after a published dry-run — G1
  (`AI_STEWARD_EXCEEDS_AUTHORITY`) or any escalation downgrades to
  `pending_human` with the investigation attached. 5% deterministic audit
  sampling on resolved items.
- [x] **T7. Worker loop + breaker** — synchronous `_maybe_adjudicate` removed
  from `publisher.py`; `ai_steward_loop` in `worker.py` (started from
  lifespan) works `pending_ai` asynchronously and fails every error to a
  human. Human overturn of a sampled `ai_resolved` item feeds
  `ledger.check_ai_overturn_breaker`: >2% overturns over ≥20 sampled items
  persists `runtime_flags.autonomy_frozen=true`.
- [x] **T8. Tests** — `tests/test_ai_steward.py`: retail `address` approval →
  `ai_resolved` + golden; retail `phone` → G1 → `pending_human`; strict →
  always escalates; suggest records without publishing; breaker trips and
  persists; old-schema migration preserves rows.

## Block C — G5 Rule Induction (loop closure) ✅ DONE (`d0fd897`)

- [x] **T9. `rule_induction.py` + Shadow Replay** — read `accepted`/`rejected`
  labels from `merge_proposals` and human-resolved `steward_queue` cases,
  cluster repeated patterns, draft a closed-vocabulary `PolicySpec` /
  taxonomy-synonym change with the single model, then Shadow-Replay through
  the (now in-process) trust-engine to report `support`, `counterexamples`
  and the `.mg` diff. Drafts only — never overwrite a live policy.
- [x] **T10. Promote API + loop test** — `POST /api/v1/induction/run`,
  `POST /api/v1/induction/{id}/promote` (auth + compile check), and an
  end-to-end test: conflict → steward resolves → G5 drafts → promote →
  next batch publishes with 0 LLM calls.

## Block D — Splink 5 Incremental, MCP Trust Gate & Studio UI ✅ DONE (`513509e`)

- [x] **T11. Incremental matching** — `POST /match/incremental` scores one new
  record against existing blocks/goldens (Splink `score_pair`), returning
  only the 1–2 affected clusters for re-derive (<50ms target).
- [x] **T12. MCP server** — thin `mcp-server/` exposing
  `get_verified_golden`, `check_action_permission` (value+proof or
  `No trusted value`), `explain_decision` over Bearer-token calls into
  mosaic-api.
- [x] **T13. Studio UI two-tier queue** — Tier-1 AI Resolved tab (Audit
  Sample badge, Overturn/Split) and Tier-2 Pending Human tab (`ai_rationale`,
  `ai_evidence_ids`, G1 reason, one-tap Approve/Reject). Note: with
  `MOSAIC_API_TOKEN` set, the UI must send the stored bearer token on reads
  too (already supported via sessionStorage).

## Block E — Release Gate & New Demo ✅ DONE (verification green; demo script in README, recording pending)

- [x] **T14. Full verification + demo** — green `ruff`, `black`, `pytest`,
  `gofmt`, `go vet`, `go test -race`; README/STATE/ROADMAP refresh (drop
  Wonder-era copy, fix stray typos); record the 3-minute demo:
  OTP hook on one customer (0:00–0:25) → Splink + Datalog (0:25–1:05) →
  AI Steward Tier-1 investigates and is G1-blocked on `phone` (1:05–2:10) →
  `retail_balanced` ↔ `strict_bcbs239` switch + Visual Proof Certificate
  (2:10–2:45).
