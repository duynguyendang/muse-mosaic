![Muse Mosaic Logo](web/logo.png)

# Muse Mosaic

**Autonomous Entity Resolution & Data Assembly with Deterministic Proof**  
*Many fragments, one trusted picture — with mathematical proof for every attribute, and `No trusted value` when proof runs out.*

[Overview](#what-is-muse-mosaic) • [Architecture](#core-architecture-the-3-pillars) • [Policy Profiles](#policy-profiles) • [Quick Start](#quick-start) • [Benchmarks](#key-verified-benchmarks) • [Changelog](CHANGELOG.md) • [Architecture Doc](docs/ARCHITECTURE.md)

---

## What is Muse Mosaic?

**Muse Mosaic turns fragmented, conflicting enterprise records into golden customer data that autonomous AI agents can safely act on.**

When an AI agent executes a refund, dispatches an order, or delivers a one-time passcode (OTP), it requires **zero-hallucination data**. In real enterprises, customer identities are scattered across CRM (Salesforce), ERP (SAP), and Identity (CIAM) with conflicting phone numbers, transposed names, nicknames, and diacritics:

- **Pairwise Combinatorial Explosion:** 2,554 records naively generate **~3.3 million** comparisons; enterprise portfolios reach trillions.
- **The "Guessing" Hazard:** Traditional LLMs or fuzzy heuristics make plausible guesses. If an AI agent acts on a guessed record, it leaks data or refunds the wrong account.

**Muse Mosaic solves this through a strict, fail-closed division of labor:**
> **Splink proposes at scale. muse-spark proposes meaning and investigates as a Tier-1 AI Steward. The Trust Engine deterministically decides.**  
> *No model output is ever published directly — an `ai-steward` fact still has to survive the Datalog G1 authority gate.*

| System Output | Meaning | Downstream Action |
| :--- | :--- | :--- |
| **Golden Record** | A unified, versioned entity record. Every field carries its winning source, ranking rule, lineage, and policy proof. | **Authorized to act** (e.g., OTP sent, refund processed). |
| **`No trusted value`** | Held/quarantined dispute with an explicit proof reason when rules fail to settle conflicts. | **Fail-closed stop** — never guess, never fall back to fragments. |

---

## Core Architecture: The 3 Pillars

```text
UPSTREAM (sources & intake)
  CRM / ERP / CIAM records
  POST /ingest/event     real-time, synchronous
  POST /ingest/webhook   HMAC-signed, async job
  POST /upload · POST /jobs · Inbox poller
        │
        ▼
MUSE MOSAIC CORE
  Splink 5 (batch + 3.5 ms incremental) ─┐
  muse-spark proposers (claims only)    ─┤ proposals
                                          ▼
  Trust Engine — Manglekit Datalog in-process (~14 ms)
        ├─► SQLite WAL Ledger → verified goldens (proof per field)
        └─► Quarantine → Tier-1 AI Steward → Datalog G1
              → Tier-2 Human → G5 Rule Induction (shadow replay)
        │
        ▼
DOWNSTREAM (act only on proof)
  MCP Trust Gate (mcp-server) · REST /downstream/{agent}
  Export & Proof (/export, /verify/{id})
```

1. **Splink (Scale):** High-speed identifier blocking on emails and phones. Slashes the O(N²) search space down to candidate clusters in milliseconds (under 4ms for 2,554 shards); `POST /match/incremental` scores a single new record against the existing set and returns only affected clusters (measured p50 3.5ms vs 0.70s full batch over 300 synthetic records, 2026-12-10 — see Benchmarks).
2. **muse-spark (Understanding):** One configured LLM (`LLM_MODEL`) drives the bounded candidate-pair pipeline — nicknames, transposed names, Vietnamese diacritics, taxonomy mapping under strict JSON schemas — and, as the **Tier-1 AI Steward**, investigates escalations with four read-only ledger tools. Its approvals still face Datalog rule G1, dry-run parity checks, and every terminal action (`reject`/`split`) escalates to a Tier-2 human (see `ai_steward.py`).
3. **Trust Engine (Proof):** Pure Go + Manglekit Datalog evaluated **in-process** (no subprocess; measured `BenchmarkDeriveInProcess` 13.7–17.9ms/op over an 8-fact retail cluster on a Ryzen 9 5900HS, 2026-12-10). If authority, freshness, or provenance checks fail, the engine refuses to guess and quarantines the record. External agents reach the same gate through the read-only **MCP Trust Gate** (`mcp-server/`): `check_action_permission` returns value+proof or `No trusted value`.

---

## Policy Profiles

Policies are written as declarative Datalog Horn clauses (`.mg` + `.json`). Switching profiles evaluates cached clusters instantly:

| Profile | Strategy | Production Use Case |
| :--- | :--- | :--- |
| **`strict_bcbs239`** | **Zero-Tolerance Quarantine**: Any attribute conflict between source systems flags a dispute. | Capital markets, banking compliance, financial reporting. |
| **`retail_balanced`** | **Hierarchical Freshness**: Source hierarchy (ERP 3 > Order 2 > CRM 1) + latest event timestamp; only unresolvable conflicts quarantine. | E-commerce, customer 360, automated OTP/dispatch. |
| **`analytical_mesh`** | **Multi-Valued Lineage**: Preserves all competing values without quarantine. | Feature stores, business intelligence, data lakes. |

---

## Quick Start

### Prerequisites
- Python 3.12+
- Go 1.25+
- (Optional) Pinned `mkit` binary only for Policy Copilot compile checks and the `TRUST_EVAL_MODE=cli` fallback — the trust-engine evaluates Manglekit **in-process** by default, no binary or temp files involved.

### Run with Docker Compose
```bash
cp .env.example .env
docker compose up --build
```
Open **http://localhost:8000** to access the interactive Autonomous Data Assembly Studio.

### Local Development
```bash
# 1. Setup Python virtual environment
python3 -m venv .venv && source .venv/bin/activate
pip install -r mosaic-api/requirements-dev.txt

# 2. Terminal 1: Trust Engine (Go, in-process Manglekit)
# Compose repo defaults + staged profile overlays (retail/strict product
# policies live under data/<profile>/policies, not trust-engine/policies):
bash scripts/compose_policies.sh /tmp/muse-mosaic-policies
cd trust-engine
POLICY_DIR=/tmp/muse-mosaic-policies TAXONOMY_DIR=../data/mock/taxonomy go run .

# 3. Terminal 2: Splink Matching Engine
cd matching-engine && uvicorn main:app --port 8081

# 4. Terminal 3: Mosaic API & UI Studio
cd mosaic-api && USE_MOCK_MUSE=true uvicorn main:app --reload --port 8000

# 5. Terminal 4 (optional): MCP Trust Gate for external AI agents (stdio)
pip install -r mcp-server/requirements.txt
MOSAIC_API_BASE_URL=http://127.0.0.1:8000 MOSAIC_API_TOKEN=<token> python3 mcp-server/server.py
# Tools: get_verified_golden, check_action_permission, explain_decision.
# check_action_permission answers allowed=true + proof, or "No trusted value".
```

**Real-time single-event ingest:** `POST /ingest/event` scores one event with
incremental matching, resolves its entity fail-closed (ambiguous multi-entity
matches return `409`), and derives synchronously through the in-process
trust-engine. Try it end-to-end with the runnable examples in
[`examples/`](examples/README.md) (`realtime_rest_demo.py`,
`webhook_ingest_demo.py`, plus copy-pasteable `curl` recipes).

---

## Key Verified Benchmarks

Comprehensive verified benchmark results across 507 automated tests:

| Headline result | Measured |
| --- | --- |
| Semantic disambiguation (10,000 entities) | **584/600** recovered · **0** false merges (100% precision) vs 116 false merges (string rules) |
| Incremental vs batch matching (300 records) | **3.5 ms** p50 vs **0.70 s** batch (~200× faster, 0 LLM calls) |
| In-process Datalog derivation (8-fact cluster) | **13.7–17.9 ms/op** (~14 ms, zero subprocesses) |
| DeepMatcher DBLP-ACM dirty (live witness) | F1 **23.9% → 89.9%** (92.1% precision; `auto` stays refused below the 99.5% floor) |
| Clean-run human touch | **0.0%** manual touch · fail-closed isolation on conflicts |

Detailed breakdowns and witness logs:

- **Semantic Disambiguation (10,000 entities, 4,496 pairs):**
  - *Standard string rules:* 255/600 recovered, **116 false merges**.
  - *Muse Mosaic:* **584/600** recovered with **0 false merges** (100% precision).
- **DeepMatcher Ground Truth (DBLP-ACM dirty + Amazon-Google):**
  - *DBLP-ACM dirty:* **F1 23.9% (rules) → 89.9% (Muse, live arm, high confidence)** — precision 92.1%, oracle ceiling 99.6%.
  - *Amazon-Google:* **F1 15.2% (rules) → 49.3% (Muse, live arm, high confidence)** — precision 42.6%, oracle ceiling 96.9%.
  - Candidate recall of the pipeline's own blocking index: **93.9% / 99.2%** — blocking is not the weak point; judge visibility was, and it is now fixed.
  - The deterministic rules/oracle rows **reproduce** and are logged in [`docs/runs/20261106T020340Z-deepmatcher-all-mock-05e1db3cc4fa.json`](docs/runs/20261106T020340Z-deepmatcher-all-mock-05e1db3cc4fa.json) (T F1 15.2% / 23.9%, oracle F1 96.9% / 99.6%, mock judge, 2026-11-06).
  - The live Muse rows are now **witnessed**: 2026-11-06 live run, model `muse-spark-1.3-contributor`, SHA `556c8df`, full breakdown in [`docs/runs/20261106T044952Z-calibration-all-live-556c8dfef636.json`](docs/runs/20261106T044952Z-calibration-all-live-556c8dfef636.json) (18,526 judged pairs, ~4.8M tokens). **Measured precision is below the 99.5% auto floor on both suites, so `AUTONOMY_MODE=auto` stays refused** — the gate refusing is the design working, not a bug.
  - *Rules → Muse (mock arm):* impure clusters 360 → 244 (Amazon-Google), 62 → 44 (DBLP-ACM); per-dataset calibration lives in `scripts/eval_calibration.py` and `docs/TEST-REPORT.md`.
- **Kaggle messy customers (10,666 rows, 666 labelled duplicate pairs):**
  - *Name-only blocking:* recall 100% but precision ~0% — the name pool has 30 distinct values, so it merges strangers (this is the failure the fail-closed design refuses to paper over).
  - *Identity blocking (exact email):* **precision 100%**, recall 91.9% — every miss shares a placeholder/missing email and is withheld rather than guessed.
- **Hard Names (Nicknames, Transpositions, Vietnamese Diacritics):**
  - **100% precision** across 479 labelled test pairs. Zero spouses or namesakes falsely merged.
- **Fixpoint Convergence Speed (measured 2026-12-10, in-process):**
  - `BenchmarkDeriveInProcess` (8-fact user cluster, `pol-retail-balanced-v1`, Ryzen 9 5900HS): **13.7–17.9ms/op** across 3 count runs (~6.96MB/op, SDK engine created per derive) — raw log [`docs/runs/20261210-trust-engine-bench.txt`](docs/runs/20261210-trust-engine-bench.txt). The pre-v0.2.0 subprocess path (`mkit` spawn ×3) is retained only as `TRUST_EVAL_MODE=cli` fallback.
  - **Incremental vs batch matching** (300 synthetic records + 1 new, in-process TestClient, 2026-12-10): batch `POST /match` runs 0.64/0.70/1.22s (p50 **0.70s**) vs `POST /match/incremental` p50 **3.5ms**, p95 **5.5ms** over 20 runs, exactly 1 affected cluster — witness [`docs/runs/20261210-incremental-match-bench.json`](docs/runs/20261210-incremental-match-bench.json).
- **Human Steward Touch:**
  - **0.0% manual touch** needed on clean runs; automatic fail-closed isolation on conflicts.
- **Single-model governance (1 model, `muse-spark`):**
  - One model (`LLM_MODEL`) carries every governance hook: the wide-bandwidth semantic judge, the Policy Copilot mapping natural language into the closed `PolicySpec` vocabulary (time-window instructions are refused, live), escalation adjudication notes, and the **Tier-1 AI Steward** below. Verified in 3 calls / 2,288 tokens with `mkit` compiling the drafted change: [`docs/runs/20261106T051617Z-wonder-45b168156cb9.json`](docs/runs/20261106T051617Z-wonder-45b168156cb9.json) (historical two-model run log; the harness is now `scripts/verify_model.py`). The model stays under the deterministic control of Manglekit Datalog — it never writes Datalog, publishes, or overrides the engine.
  - Optional split: `PROPOSER_LLM_MODEL` routes only the high-volume proposer/judge calls to a second model (e.g. `muse-ember-1.1`); governance hooks keep using `LLM_MODEL`, and unset = unchanged single-model behavior. Live-verified 2026-12-15 against `muse-ember-1.1` at `https://api.meta.ai/v1`: all wire variants accepted (`reasoning_effort` low/medium/high + prompt cache key, `<` round-trips intact — [`docs/runs/20261215-ember11-wire-probe.txt`](docs/runs/20261215-ember11-wire-probe.txt)), `verify_model.py` 4/4 checks passed, hard-names 283/319 @high and 319/319 @medium+ with 0 false merges ([`docs/runs/20261215-ember11-hard-names.txt`](docs/runs/20261215-ember11-hard-names.txt)), and calibration precision 92.1% (DBLP-ACM) / 43.4% (Amazon-Google) at high — comparable to the spark baseline and still below the 99.5% auto floor, so `AUTONOMY_MODE=auto` stays refused ([`docs/runs/20261215T054745Z-calibration-all-live-8d44fb5e6689.json`](docs/runs/20261215T054745Z-calibration-all-live-8d44fb5e6689.json)).
- **Tier-1 AI Steward + G5 induction (2026-12-10):**
  - Escalations enter a `pending_ai` queue worked asynchronously by the AI steward (`ai_steward.py`): four read-only ledger tools, a closed verdict schema, a hard dry-run against the real engine first — rule **G1** blocks it from approving critical attributes (e.g. `phone`) under `retail_balanced` and everything under `strict_bcbs239`, downgrading to a human with the investigation attached. Human overturns of sampled AI resolutions feed a circuit breaker (>2% over ≥20 sampled → durable freeze).
  - G5 induction (`rule_induction.py`) mines accepted/rejected merge labels + unmapped categorical values into taxonomy-synonym drafts, Shadow-Replays them through the trust-engine, and only a human promotion writes the new taxonomy version — after which the next batch publishes with zero LLM calls.
- **Studio UI/UX v0.4.0 (2026-12-15):** the cockpit is now a zero-build ES-Module studio (`web/js/core|components|views`, `web/tokens.css`, precompiled Tailwind): collapsible left rail with 5 views (Command Center, Live Event Lab with presets/latency waterfall/downstream previews, Entity Explorer, master–detail Steward Workbench with `J/K/A/R/E` triage, Policy & Model Router with Copilot diff + live `POST /api/v1/llm/test` wire probe), `Cmd/Ctrl+K` command palette, pure-SVG Cluster & Provenance Graph, Proof & Time-Travel drawer, light/dark tokens — all XSS-safe DOM rendering, zero hardcoded demo numbers, no secrets in browser storage. See [`web/README.md`](web/README.md).

*(Full benchmark logs and methodology: [`docs/TEST-REPORT.md`](docs/TEST-REPORT.md))*

---


## Repository Layout

```text
├── mosaic-api/        # FastAPI core: orchestration, API endpoints, SQLite ledger, muse-spark agents (incl. Tier-1 AI Steward, G5 induction)
├── trust-engine/      # High-performance Go service executing Manglekit Datalog Horn clauses in-process
├── matching-engine/   # Splink 5 + DuckDB candidate clustering service (+ /match/incremental)
├── mcp-server/        # Thin MCP trust gate for external AI agents (get_verified_golden / check_action_permission / explain_decision)
├── examples/          # Runnable REST + HMAC-webhook integration demos (POST /ingest/event, downstream gating, steward approve, explain)
├── shared/            # Shared Splink core used by both matching transports
├── web/               # Studio UI v0.4.0 (zero-build ES modules under web/js/, tokens.css, precompiled Tailwind), brand assets
├── data/              # Policy profiles (strict_bcbs239, retail_balanced, analytical_mesh), mock data, entity schema contracts (data/schemas/)
├── docs/              # ARCHITECTURE.md, TEST-REPORT.md, ROADMAP.md
└── scripts/           # Scale and evaluation harnesses; zero-touch onboarding (onboard.py)
```

---

## Contract & Safety Guardrails

1. **No Fact Without Provenance:** Source, source ID, authority tier, and timezone-aware event timestamp are strictly required.
2. **No Model Publishes Directly:** muse-spark proposals — including Tier-1 AI Steward approvals — are untrusted claims until verified by the Datalog solver (rule G1 bounds exactly what an `ai-steward` fact may win).
3. **Fail-Closed by Design:** Any missing rule, unknown policy, or data inconsistency produces `No trusted value` rather than a guess.
4. **Exact Deterministic Replay:** Every decision carries its derivation tree, rule name, and policy version for full regulatory auditability.
5. **Autonomy Is Opt-In Per Entity** (M3): the default is `AUTONOMY_MODE=off` — Muse never applies without an explicit grant per entity type. `shadow`/`suggest` only observe; `auto` applies; the kill switch (`POST /api/v1/autonomy/freeze`) freezes every auto-apply without stopping reads and **persists in the ledger across restarts**; every batch reports modes, circuit breakers and a deterministic audit sample (withheld decisions always included). The Tier-1 AI steward adds its own breaker: sampled AI resolutions overturned by humans at >2% (≥20 samples) freeze autonomy durably.
