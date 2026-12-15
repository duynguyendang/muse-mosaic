# web/ — Muse Mosaic Studio (v0.4.0)

Zero-build flagship cockpit: static HTML + semantic design tokens
(`tokens.css`) + precompiled Tailwind (`studio.css`, rebuild with
`bash scripts/build_css.sh`) + native ES modules under `js/`. No bundler, no
runtime CDN, no chart/graph libraries. The screen is an observability surface
over the mosaic-api ledger — every number is read live, never derived in the
browser, and the initial markup contains only skeletons/`—` (zero hardcoded
demo counts).

## Views

| View (left rail) | Module | Live endpoints |
|---|---|---|
| Command Center | `js/views/overview.js` | `GET /datasets/summary`, `/health`, `/jobs`, `/steward/pending`; dispatch deck via `GET /downstream/{agent}` + `GET /export/{type}` |
| Live Event Lab | `js/views/simulator.js` | `POST /ingest/event` (3 presets + editable payload, curl/Python snippets, latency waterfall), then OTP/Refund/MCP preview reads |
| Entity Explorer | `js/views/explorer.js` | `GET /golden/{type}/{id}`, `.../history`, `GET /graph/{type}/{id}` |
| Steward Workbench | `js/views/steward.js` | `GET /steward/pending` (+`?status=ai_resolved&tier=ai`), approve/reject/split, `GET /api/v1/autonomy/status`, `GET /api/v1/induction/drafts`, promote |
| Policy & Models | `js/views/policy_models.js` | `POST /api/v1/pipeline/copilot/draft`, `POST /api/v1/pipeline/apply-policy`, `GET/POST /api/v1/llm/config`, `POST /api/v1/llm/test` |

The header **Dataset pill** opens the Dataset & Batch Build modal
(`#source-modal`, `js/components/dataset_modal.js`): pick a built-in dataset
(`GET /datasets/catalog` → `GET /datasets/{id}`) or upload fragments
(`POST /upload`, grouped into documents), then run the full batch build
(`POST /build`) — KPIs, Explorer and the steward badge refresh afterwards.

Cross-cutting components: the pure-SVG Cluster & Provenance Graph
(`js/components/cluster_graph.js`, fed by `GET /graph/...`) and the slide-over
Proof & Time-Travel Lineage Drawer (`js/components/proof_drawer.js`, fed by
`GET /explain/{decision_id}` + golden history: side-by-side conflicting
sources, winning rule verdict, version timeline, Graph and Raw Proof tabs),
opened from Explorer, the Event Lab result, and the Steward Workbench.

## Module map

| Path | Responsibility |
|---|---|
| `js/main.js` | Entry point: theme/sidebar prefs, left-rail router, palette, drawer, view init, hydration, polling |
| `js/core/api.js` | Timed fetch client (`apiFetch`, latency + structured errors), honours `window.MOSAIC_API_BASE` |
| `js/core/state.js` | Reactive store; the ONLY `localStorage` writer (theme, sidebarCollapsed, activeView) |
| `js/core/dom.js` | XSS-safe `h()`/`svgEl()` builders (`textContent` only), toasts, skeletons, downloads |
| `js/core/shortcuts.js` | `Cmd/Ctrl+K` command palette, `Escape` layering, steward keys |
| `js/components/cluster_graph.js` | Pure-SVG radial graph: source/value/entity/golden nodes, labeled Splink/Ember/Datalog edges, click-to-inspect |
| `js/components/proof_drawer.js` | Proof drawer (summary timeline + conflicts, graph tab, raw JSON tab) |
| `js/components/dataset_modal.js` | Dataset & Batch Build modal (catalog picker, upload, `POST /build`, post-build refresh) |
| `js/views/*.js` | One module per view (see table above) |

## Design system & accessibility

- `tokens.css` carries semantic light/dark variables (`--bg-canvas`,
  `--bg-surface`, `--text-primary`, trust states `--status-golden`,
  `--status-quarantine`, `--status-g1-lock`, `--status-ai`) on
  `[data-theme="dark"]`; the header toggle persists the choice.
- Sidebar nav uses `aria-current="page"`; steward/proof tabs use
  `role="tablist"`/`role="tab"`; the palette and drawer trap/return focus and
  close on `Escape`.
- Keyboard: `Cmd/Ctrl+K` palette; in the Steward Workbench `J`/`K` move,
  `A` approve, `R` reject/overturn, `E` explain. Shortcuts ignore keystrokes
  typed inside `<input>`, `<textarea>` or `<select>`.
- Polling is visibility-aware: steward/diagnostics refresh every 10 s only
  while the tab is visible and no modal/drawer is open.

## Safety invariants

- Dynamic UI is built with DOM helpers only — backend strings (ids, values,
  rationales, clauses) go through `textContent`, never markup parsing.
- Browser storage holds benign UI prefs only (theme, sidebar, active view).
  The LLM API key is never persisted by the page; `GET /api/v1/llm/config`
  returns a masked status and the key field is write-only.
- Empty/unreachable ledger renders skeletons and `—`, never fabricated
  numbers; the diagnostics strip says `LIVE · EMPTY LEDGER` / `API UNREACHABLE`.
- The dispatch deck still gates OTP/BCBS under unattested profiles
  (Analytical Mesh): multi-valued output must never read as a single attested
  value or a certified dossier.

## Policy profiles (Stage 03 + 04 hot-swap)

The header selector switches Datalog profiles re-evaluating only derivation
over cached Stage 02 clusters (`POST /api/v1/pipeline/apply-policy`): first
switch precomputes all profiles server-side, later switches are lookups.
Policy Copilot (`POST /api/v1/pipeline/copilot/draft`) only drafts into the
closed PolicySpec vocabulary — the side-by-side diff shows the compile
verdict, and nothing is applied or published by a draft.

## Model Router

`LLM_MODEL` (governance: Copilot, AI Steward, G5, adjudication) and the
optional `PROPOSER_LLM_MODEL` override (high-volume proposer/judge only;
blank = follows `LLM_MODEL`) are edited in Policy & Models. `POST
/api/v1/llm/test` runs a bounded strict-`json_schema` wire probe
(`"Acme <Holdings> Corp"`) against the effective proposer model — mock mode
is deterministic/offline, live failures return a structured 502. The Meta
preset sets base URL `https://api.meta.ai/v1`.

## Local / demo

mosaic-api serves this folder at `/` (including `/tokens.css` and
`/js/**/*.js`):

```bash
cd mosaic-api
USE_MOCK_MUSE=true uvicorn main:app --reload
# open http://127.0.0.1:8000
```

Separate-host deploy: serve this folder at a domain root and declare the API
base before the module entry (classic script runs first):

```html
<script>window.MOSAIC_API_BASE = "https://api.example.com"</script>
<script type="module" src="/js/main.js"></script>
```

Rebuild CSS after any markup/class change: `bash scripts/build_css.sh`.
Guard rails: `for f in web/js/*.js web/js/*/*.js; do node --check "$f"; done`
and `pytest tests/test_ui_wiring.py -q` (structural wiring, module serving,
LLM-config/probe contracts, Simulator → Steward → Downstream E2E).
