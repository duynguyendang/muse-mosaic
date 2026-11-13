# Muse Mosaic — Agent Guidelines

Operational boundaries and rules for AI agents working in this repository.

## Architecture Boundaries

1. **Division of Labor:**
   - `matching-engine` (Splink + DuckDB): Proposer only for identifier blocking & statistical candidate clusters.
   - `mosaic-api` (FastAPI + SQLite): Orchestration, candidate evaluation, Muse & Wonder agent calls, ledger management.
   - `trust-engine` (Go + Manglekit Datalog): The deterministic decision gate. Solves Horn clauses in O(V+E) fixpoint.
2. **Proposers Never Publish:**
   - Neither Muse nor Splink nor Wonder ever directly publishes a golden record. Only the Datalog Trust Engine derives winners.
3. **Fail-Closed by Design:**
   - Missing rules, unverified links, or irreconcilable ties produce `No trusted value` (quarantine/escalation) rather than a guess.
4. **Deterministic Auditability:**
   - Every golden record carries its provenance, winning source, authority tier, rule id, and policy version.

## Verification Commands

- **Unit tests:** `python3 -m pytest -q`
- **Lint:** `python3 -m ruff check mosaic-api matching-engine scripts tests shared`
- **Format check:** `python3 -m black --check mosaic-api matching-engine scripts tests shared`
- **Trust engine:** `cd trust-engine && go vet ./... && go test -count=1 ./...`

## Harness Paths

Harness configurations and tools live under `.agents/`:
- Config: `.agents/project-profile.yaml`
- Tool declarations: `.agents/tools.yaml`
- Verification scripts: `.agents/scripts/`
- Skill definitions: `.agents/skills/`
