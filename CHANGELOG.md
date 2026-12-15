# Changelog

All notable changes to Muse Mosaic are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versioning follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.4.2] - 2026-12-15

### Fixed

- **Dataset summary latency**: `GET /datasets/summary` aggregated per entity
  with ~3 fresh SQLite connections per entity (~140 connections and WAL
  pragma setup per request on the local ledger — measured ~3.1 s). It now
  scans once on a single connection (entities/facts by rowid, latest golden
  per entity via window function, pending stewards by deadline) with an
  identical response shape: measured **0.04–0.08 s** locally.
- **Policy preview no longer applies at boot**: the Studio stopped
  triggering the cold all-profile precompute (and its 502 noise) on every
  page load; the preview loads lazily on first open of Policy & Models.
  `scripts/compose_policies.sh` builds a correct local trust-engine
  `POLICY_DIR` (repo defaults + staged profile overlays) so `/metrics`
  previews over product clusters no longer fail closed with
  `UNKNOWN_POLICY_VERSION` under manual local runs.

### Changed

- Agent workflow: new Release Gate in `AGENTS.md` — work lands on `dev` and
  waits for user testing/approval before merge, tag, or release.
- Tests: +2 (summary aggregation characterization, lazy policy boot guard).
  Suite: 508 passed / 509 collected (1 pre-existing Olist env failure).

## [0.4.1] - 2026-12-15

### Fixed

- **Dataset & Batch Build modal restored**: `#dataset-pill` opens the
  `#source-modal` dialog again (catalog picker via `GET /datasets/catalog` +
  `GET /datasets/{id}`, fragment upload via `POST /upload` grouped into
  documents, batch cleansing via `POST /build` with post-build refresh of
  KPIs/Explorer/steward badge) instead of silently switching to the Live
  Event Lab. New `web/js/components/dataset_modal.js` + API wrappers
  (`fetchDatasetCatalog`, `fetchDatasetPayload`, `uploadDatasetFile`,
  `runBatchBuild`); also reachable from the command palette.
- **Simulator preset idempotency**: Live Event Lab presets now mint unique
  per-click `source_id`/`idempotency_key` suffixes (and the conflict preset
  targets the last clean `entity_id`), so repeated Clean → Send clicks return
  HTTP 200 instead of the 409 idempotency collision. Backend idempotency
  semantics are unchanged (manual duplicate-key tests still possible via the
  editable payload).

### Changed

- `tests/test_ui_wiring.py` 13 → 15 (`test_dataset_modal_and_simulator_hotfix`,
  catalog→build E2E); `web/studio.css` rebuilt (25,289 bytes). Suite:
  506 passed / 507 collected (1 pre-existing Olist env failure).

## [0.4.0] - 2026-12-15

### Added

- **Studio UI/UX flagship overhaul**: collapsible left-rail shell with 5 views
  (Command Center, Live Event Lab, Entity Explorer, Steward Workbench,
  Policy & Models), `Cmd/Ctrl+K` command palette, semantic light/dark design
  tokens (`web/tokens.css`, persisted), skeleton loading with zero hardcoded
  demo numbers, toast notifications, an interactive Live Event Lab (3 ingest
  presets, editable payload, curl/Python snippets, latency waterfall,
  OTP/Refund/MCP preview cards), a pure-SVG Cluster & Provenance Graph, a
  Proof & Time-Travel Lineage Drawer (`/explain` + version timeline + raw
  proof), a master–detail Steward Workbench (`J/K/A/R/E`, AI trace, G1 lock,
  overturn breaker gauge, G5 shadow-replay diff), and a Policy & Model Router
  Studio with side-by-side Copilot Datalog diff.
- **Backend**: `proposer_model` (`PROPOSER_LLM_MODEL`) round-trips through
  `GET/POST /api/v1/llm/config` (masked key only; blank = `LLM_MODEL`
  fallback), plus `POST /api/v1/llm/test` — a bounded strict-schema
  angle-bracket wire probe that is deterministic in mock mode and fails
  closed with a structured 502 live. `/health` reports the effective
  proposer model; `/tokens.css` and `/js/**` serve with correct MIME types
  under the token gate's scoped static exemption.

### Changed

- `web/studio.js` (2,430-line monolith) removed; the cockpit is native ES
  modules under `web/js/` (`core/`, `components/`, `views/`, `main.js`) with
  XSS-safe DOM rendering, visibility-aware 10 s polling, and Tailwind content
  globs covering `web/js/**` (`web/studio.css` rebuilt, 24,136 bytes).
  Browser storage holds only benign UI prefs (theme/sidebar/active view).
- `tests/test_ui_wiring.py` expanded 7 → 13 and `test_hardening.py` static
  exemption retargeted to `/js/main.js` + `/tokens.css`. Suite: 504 passed /
  505 collected (1 pre-existing Olist env failure). No Datalog/Splink logic
  changed; the 99.5% auto-witness floor is unchanged.

## [0.3.3] - 2026-12-15

### Added

- **Live `muse-ember-1.1` verification completed**: wire probe at
  `https://api.meta.ai/v1` (all `reasoning_effort` variants + prompt cache
  key accepted, `<`/`>` round-trips intact), `verify_model.py` 4/4 checks,
  hard-names 283/319 @high and 319/319 @medium+ with 0 false merges, and a
  full calibration witness run (DBLP-ACM 92.1% precision @high, Amazon-Google
  43.4% — below the unchanged 99.5% auto floor, so `auto` stays refused).
  Witness logs under `docs/runs/20261215-ember11-*` and
  `docs/runs/20261215T054745Z-calibration-all-live-8d44fb5e6689.json`.


## [0.3.2] - 2026-12-15

### Added

- **Optional `PROPOSER_LLM_MODEL` override**: high-volume proposer/candidate
  judging can run on a second model (e.g. `muse-ember-1.1`) while governance
  hooks keep using `LLM_MODEL`. Unset/blank preserves exact single-model
  behavior. `meta_client` retries once on HTTP 400 by stripping unsupported
  `reasoning_effort`/`prompt_cache_key` (strict schema never relaxed), and
  `verify_model.py` gained a fourth angle-bracket wire check.
- Live Ember verification is **pending valid endpoint credentials**: the
  2026-12-15 probe against the configured Meta endpoint returned HTTP 401
  `invalid_api_key` on every variant (recorded in
  `docs/runs/20261215T050323Z-model-d778eb896bd0.json`); no live benchmark
  numbers are claimed. The 99.5% auto-witness floor is unchanged.


## [0.3.1] - 2026-12-11

### Fixed

- **Webhook demo auth**: `examples/webhook_ingest_demo.py` now sends the
  Bearer token at `httpx.Client` level so job polling and golden fetches
  authenticate too (previously only the signed POST did), and fails fast
  on non-200 job polls instead of spinning until timeout.
- **Bounded `ev-` ID allocation**: `_allocate_event_entity_id` tries
  12→64 hex-char prefixes then a `-1/-2/...` counter suffix, so allocation
  always terminates even on full-digest collisions.
- **Keyed-event fast path**: `POST /ingest/event` with a caller-supplied
  `entity_id` skips the O(N) existing-row scan and incremental match,
  reporting `incremental_match.status == "skipped"` with `latency_ms 0.0`
  (frozen response keys unchanged).


## [0.3.0] - 2026-12-11

### Added

- **`POST /ingest/event`** — synchronous real-time single-event ingest:
  incremental Splink matching (policy-driven threshold/blocking) →
  fail-closed entity resolution (ambiguous multi-entity matches return
  `409` before any derivation; matcher-unavailable isolates a new entity)
  → stored-fact carry-forward + per-attribute fragments → the same
  `resolve_flow` derivation as `/resolve`, with incremental-match latency
  telemetry in the response. Body-size streamed cap and Bearer auth parity
  with the webhook path.
- **`examples/`** — runnable `realtime_rest_demo.py` (clean publish →
  downstream allow → conflict quarantine → steward approve → proof) and
  `webhook_ingest_demo.py` (raw-hex HMAC signature, terminal-status job
  polling), plus `examples/README.md` with copy-pasteable curl recipes.

### Changed

- CI lint/format now covers `examples/`.

## [0.2.1] - 2026-12-10

Documentation sync + measured v0.2.0 benchmarks. No runtime behavior changes.

### Added

- `BenchmarkDeriveInProcess` (Go) and `scripts/bench_v020.py` with witness
  logs under `docs/runs/20261210-trust-engine-bench.txt` and
  `docs/runs/20261210-incremental-match-bench.json`.

### Changed

- `README.md`, `AGENTS.md`, `docs/ARCHITECTURE.md`, and `docs/TEST-REPORT.md`
  synced to the v0.2.0 architecture: single-model muse-spark, in-process
  Manglekit evaluation, Tier-1 AI Steward + G1, G5 induction, incremental
  matching, and the MCP trust gate. Historical 2026-11-06 benchmark rows are
  retained and labelled as baselines.

## [0.2.0] - 2026-12-10

The Tier-1 AI Steward release: a single governed model, an in-process
Datalog engine, a two-tier steward queue, G5 rule induction, incremental
matching, and an MCP trust gate — hardened for release.

### Added

- **In-process Manglekit evaluation** in the trust-engine (SDK-based,
  fresh engine per derive, local `%d` JSON flattener); the old ~694-day
  numeric bound is gone and multi-year fact spans derive correctly.
  `TRUST_EVAL_MODE=cli` keeps the subprocess path as a fallback.
- **Taxonomy hot-reload off the request path**: background ticker + SIGHUP,
  throttled access-path recheck, and `POST /reload-taxonomies` for the
  steward-Accept flow.
- **Tier-1 AI Steward** (`ai_steward.py`, `steward_service.py`): escalations
  queue as `pending_ai` and are worked asynchronously by the worker loop
  with four read-only ledger tools and a closed verdict schema. Approvals
  dry-run against the real engine first and publish only through
  `steward_service` under Datalog rule **G1** (`AI_STEWARD_EXCEEDS_AUTHORITY`):
  `ai-steward` cannot win `phone` under `retail_balanced`, nor anything under
  `strict_bcbs239`. Terminal actions (`reject`, `split`) always escalate to
  Tier-2 humans with the investigation attached. Sampled AI resolutions have
  a 5% deterministic audit sample; human overturns above 2% (≥20 samples)
  trip a durable autonomy freeze.
- **G5 rule induction** (`rule_induction.py`): mines accepted/rejected merge
  labels and unmapped categorical values into taxonomy-synonym drafts,
  Shadow-Replays them against the trust-engine, and promotes only through a
  human gate (support > counterexamples, replay available) writing a new
  taxonomy version.
- **Incremental matching**: `POST /match/incremental` scores new records
  against supplied existing rows by deterministic blocking and returns only
  affected clusters, with a matching `run_splink_incremental` client.
- **MCP trust gate** (`mcp-server/`): `get_verified_golden`,
  `check_action_permission` (value + proof, or `No trusted value`),
  `explain_decision` over Bearer-token calls into mosaic-api.
- **Two-tier Studio steward queue**: Tier-1 AI Resolved (Audit Sample badge,
  Overturn/Split) and Tier-2 Pending Human (`ai_rationale`, evidence ids,
  G1 badge, one-tap Approve/Reject).
- **Durable autonomy freeze**: persisted in `runtime_flags`, restored at
  startup; `AUTONOMY_KILL_SWITCH` honored from process start.

### Changed

- **Single-model configuration**: every governance hook uses the one
  configured model (`LLM_MODEL`, muse-spark). `WONDER_MODEL_ID` is no
  longer read for routing (still detected, logged as deprecated and
  ignored); `scripts/verify_wonder.py` became `scripts/verify_model.py`.
- **Behavioral (steward)**: autonomous AI `reject` verdicts no longer write
  a terminal `rejected` status in any mode — they escalate to
  `pending_human` for human confirmation. This closes a G1 bypass on
  critical attributes and keeps overturn-breaker statistics attributable
  to humans only.
- **Behavioral (dry-run parity)**: AI-steward dry-runs now evaluate the
  exact stored-fact set the live derive will use (with the adjudication
  overrule filter), so pre-checks surface C1/C2 conflicts instead of
  publishing single-fact false positives.
- `GET /steward/pending` accepts optional `entity_type` / `entity_id`
  server-side filters (backward-compatible when omitted).

### Removed

- Synchronous Wonder adjudication from the publisher request path
  (`_maybe_adjudicate`); adjudication is now the asynchronous Tier-1 loop.
- The `wonder_model_id` setting and the Wonder/Muse `propose_channel`
  split in Policy Copilot.

### Security

- API token now gates **all** mosaic-api routes when configured, including
  PII-bearing reads (`/export`, `/golden`, `/explain`, `/steward`); only
  `GET /health` and root-level static assets are exempt.
- Demo engine-kill routes are opt-in (`ENABLE_DEMO_ROUTES=false` default).
- Ingest webhook verifies HMAC before parsing and streams the body under a
  20 MiB cap; uploads are read chunked under the same cap.
- Export is single-connection bulk assembly (no N+1, batched `IN` queries
  at 500 variables) with CSV formula-injection escaping.
- MCP trust gate: strict path-segment allowlist anchored `\A...\Z`
  (trailing newline rejected), URL-quoting, and fail-closed handling of
  upstream `httpx.HTTPError` (`No trusted value`, never a raise).
- Trust-engine: policy path-traversal validation, `/metrics` worker cap
  (16), policy-existence check before hashing, taxonomy read-lock fast path.

## [0.1.0] - 2026-11-04

First MVP release: Splink + Muse proposal pipeline, Manglekit Datalog
trust-engine deriving golden records with per-attribute proof, SQLite
append-only ledger, steward queue, policy profiles
(`strict_bcbs239` / `retail_balanced` / `analytical_mesh`), Studio UI,
and the autonomy ladder (off/shadow/suggest/auto with a witnessed floor
for `auto`).
