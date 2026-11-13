---
project: muse-mosaic
shape: build
layout: standard
phase: building
updated: 2026-11-06
attention: none
---

# Project State: Muse Mosaic

| Engagement | Phase | Next action | Pointers |
| :--- | :--- | :--- | :--- |
| **Muse Mosaic** | `building` | Develop Wonder-powered Datalog Rule Induction (G5) from Feedback Loop | [Architecture](docs/ARCHITECTURE.md) · [Roadmap](docs/ROADMAP.md) · [Verification](docs/TEST-REPORT.md) |

## Summary

Muse Mosaic is an autonomous entity resolution and data assembly platform with deterministic mathematical proof via Manglekit Datalog.
- **`mosaic-api/`**: FastAPI orchestration, SQLite append-only ledger, Muse & Wonder agent integration.
- **`trust-engine/`**: Pure Go service evaluating Manglekit Horn clauses deterministically in ~9ms.
- **`matching-engine/`**: Splink 5 + DuckDB high-speed identifier blocking & clustering.
- **`web/`**: Studio Cockpit UI for reviewing entities, clusters, and steward queues.
