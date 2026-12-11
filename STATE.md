---
project: muse-mosaic
shape: build
layout: standard
phase: building
updated: 2026-12-10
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
- **`web/`**: Studio Cockpit UI with the two-tier steward queue (Tier-1 AI Resolved / Tier-2 Pending Human).

AI-steward refactor Blocks A–E landed 2026-12-10 on branch `dev`
(in-process engine, single-model config, two-tier stewardship with overturn
breaker, G5 induction + shadow replay + promote, incremental matching, MCP
gate, two-tier UI). Pre-release hardening (2026-12-10): MCP path-traversal +
fail-closed upstream handling, AI reject always escalates (never terminal),
dry-run fact-set parity with live derive, token-boundary induction matching.
Full suite: 492 passed of 493 collected; one pre-existing environment failure remains (Olist
raw dataset absent at `/tmp/opencode/olist`).
