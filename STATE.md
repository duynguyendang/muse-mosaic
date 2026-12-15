---
project: muse-mosaic
shape: build
layout: standard
phase: building
updated: 2026-12-15
attention: none
---

# Project State: Muse Mosaic

| Engagement | Phase | Next action | Pointers |
| :--- | :--- | :--- | :--- |
| **Muse Mosaic** | `building` | `v0.2.0` release: this state ships with the `dev` → `main` merge (then annotated tag `v0.2.0`); record the 3-minute demo from the README script next | [Plan](docs/plans/2026-12-10-ai-steward-refactor-plan.md) · [Changelog](CHANGELOG.md) · [Architecture](docs/ARCHITECTURE.md) · [Roadmap](docs/ROADMAP.md) · [Verification](docs/TEST-REPORT.md) |

## Summary

Muse Mosaic is an autonomous entity resolution and data assembly platform with deterministic mathematical proof via Manglekit Datalog, governed by a single model (`muse-spark`, `LLM_MODEL`).

- **`mosaic-api/`**: FastAPI orchestration, SQLite append-only ledger, muse-spark agents incl. the Tier-1 AI Steward (`ai_steward.py`, G1-gated), G5 rule induction (`rule_induction.py`), and the extracted `steward_service.py`.
- **`trust-engine/`**: Pure Go service evaluating Manglekit Horn clauses **in-process** (SDK, no subprocess) deterministically in ~14ms (measured 13.7–17.9ms/op, 2026-12-10 bench); taxonomy hot-reload via ticker + `/reload-taxonomies`.
- **`matching-engine/`**: Splink 5 + DuckDB blocking & clustering, plus `POST /match/incremental` for single-record re-scoring.
- **`mcp-server/`**: MCP trust gate (`get_verified_golden`, `check_action_permission`, `explain_decision`) for external AI agents.
- **`web/`**: Studio UI v0.4.0 — zero-build ES modules (`web/js/`), left-rail shell with 5 views, command palette, pure-SVG provenance graph, Proof drawer, Live Event Lab, master–detail Steward Workbench, Policy & Model Router (incl. `POST /api/v1/llm/test`).

AI-steward refactor Blocks A–E landed 2026-12-10 on branch `dev`
(in-process engine, single-model config, two-tier stewardship with overturn
breaker, G5 induction + shadow replay + promote, incremental matching, MCP
gate, two-tier UI). Pre-release hardening (2026-12-10): MCP path-traversal +
fail-closed upstream handling, AI reject always escalates (never terminal),
dry-run fact-set parity with live derive, token-boundary induction matching.
Full suite: 508 passed of 509 collected; one pre-existing environment failure remains (Olist
raw dataset absent at `/tmp/opencode/olist`).
Studio v0.4.0 (2026-12-15): `proposer_model` in LLM config + mock-safe
`POST /api/v1/llm/test`; monolithic `web/studio.js` replaced by ES modules
under `web/js/` with `web/tokens.css`, command palette, proof drawer and
visibility-aware polling; `web/studio.css` rebuilt via `scripts/build_css.sh`.
Hotfix v0.4.1 (2026-12-15): Dataset & Batch Build modal restored on
`#dataset-pill` (catalog/upload/`POST /build` + refresh); simulator presets
mint unique per-click idempotency keys and conflict targets the last clean
entity.
Perf v0.4.2 (2026-12-15): `/datasets/summary` batched to one connection
(3.1s → ~0.05s local), policy preview lazy instead of at boot,
`scripts/compose_policies.sh` for correct local trust-engine POLICY_DIR;
Release Gate added to AGENTS.md (no merge/tag/release before user test).
