# Muse Mosaic — Agent Guidelines

Operational boundaries and rules for AI agents working in this repository.

## Architecture Boundaries

1. **Division of Labor:**
   - `matching-engine` (Splink 5 + DuckDB): Proposer only for identifier blocking, statistical candidate clusters, and incremental single-record scoring (`POST /match/incremental`).
   - `mosaic-api` (FastAPI + SQLite): Orchestration, candidate evaluation, single-model (`LLM_MODEL`, muse-spark) agent calls, Tier-1 AI Steward (`ai_steward.py`) investigations bounded by Datalog rule G1, G5 rule induction, ledger management.
   - `trust-engine` (Go + Manglekit Datalog, evaluated **in-process** via the SDK): The deterministic decision gate. Solves Horn clauses in O(V+E) fixpoint.
   - `mcp-server` (MCP stdio): Read-only external trust gate (`get_verified_golden`, `check_action_permission`, `explain_decision`). Never writes; answers `No trusted value` fail-closed.
2. **Proposers Never Publish:**
   - Neither muse-spark nor Splink nor the Tier-1 AI Steward ever directly publishes a golden record. Only the Datalog Trust Engine derives winners; the AI Steward's `ai-steward` facts are themselves G1-gated, and terminal actions (`reject`, `split`) always escalate to a Tier-2 human.
3. **Fail-Closed by Design:**
   - Missing rules, unverified links, or irreconcilable ties produce `No trusted value` (quarantine/escalation) rather than a guess.
4. **Deterministic Auditability:**
   - Every golden record carries its provenance, winning source, authority tier, rule id, and policy version.

## Verification Commands

- **Unit tests:** `python3 -m pytest -q`
- **Lint:** `python3 -m ruff check mosaic-api matching-engine mcp-server scripts examples tests shared`
- **Format check:** `python3 -m black --check mosaic-api matching-engine mcp-server scripts examples tests shared`
- **Trust engine:** `cd trust-engine && go vet ./... && go test -count=1 ./...`

## Release Gate (user testing first)

- After implementing and verifying a change, commit/push it on `dev` and stop — do **not** merge to `main`, create a tag, or publish a GitHub Release.
- Wait for the user to test locally and explicitly approve the release. Only then merge `dev` → `main`, tag, and release.

## Harness Paths

Harness configurations and tools live under `.agents/`:
- Config: `.agents/project-profile.yaml`
- Tool declarations: `.agents/tools.yaml`
- Verification scripts: `.agents/scripts/`
- Skill definitions: `.agents/skills/`
