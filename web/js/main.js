/* Muse Mosaic Studio entry point: theme + sidebar prefs, left-rail router,
   command palette, proof drawer, all five views, initial hydration and the
   visibility-aware steward/diagnostics polling loop. */

import {
  fetchAutonomyStatus,
  fetchHealth,
  fetchInductionDrafts,
  fetchJobs,
  fetchStewardPending,
  fetchSummary,
} from "./core/api.js";
import { byId } from "./core/dom.js";
import { closeProofDrawer, initProofDrawer, isProofDrawerOpen, openProofDrawer } from "./components/proof_drawer.js";
import { initDatasetModal, openDatasetModal } from "./components/dataset_modal.js";
import { initCommandPalette, registerShortcuts } from "./core/shortcuts.js";
import { getState, loadUiPrefs, persistUiPrefs, setState } from "./core/state.js";
import { initExplorerView, renderLedgerRows } from "./views/explorer.js";
import { initOverviewView, renderOverview } from "./views/overview.js";
import {
  initPolicyModelsView,
  loadModelRouter,
  loadPolicyStudio,
  renderModelRouter,
} from "./views/policy_models.js";
import { initSimulatorView, runPreset } from "./views/simulator.js";
import { handleStewardKey, initStewardView, refreshSteward, renderSteward, startStewardPolling } from "./views/steward.js";

const VIEWS = ["overview", "simulator", "explorer", "steward", "policy-models"];
const VIEW_LABELS = {
  overview: "Command Center",
  simulator: "Live Event Lab",
  explorer: "Entity Explorer",
  steward: "Steward Workbench",
  "policy-models": "Policy & Models",
};

let policyStudioLoaded = false;

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  setState({ theme });
  persistUiPrefs();
}

function applySidebar(collapsed) {
  document.documentElement.dataset.sidebar = collapsed ? "collapsed" : "expanded";
  setState({ sidebarCollapsed: collapsed });
  persistUiPrefs();
}

function switchView(view) {
  const target = VIEWS.includes(view) ? view : "overview";
  setState({ activeView: target });
  persistUiPrefs();
  VIEWS.forEach((name) => {
    const section = byId(`view-${name}`);
    if (section) section.classList.toggle("hidden", name !== target);
  });
  document.querySelectorAll(".nav-view-btn").forEach((button) => {
    const active = button.dataset.view === target;
    if (active) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
    button.className =
      "nav-view-btn flex items-center gap-2 px-3 py-2 rounded-lg text-left font-label-lg text-label-lg transition-colors " +
      (active ? "font-semibold bg-primary text-on-primary hover:bg-primary-container" : "font-normal text-text-body hover:bg-surface-muted");
  });
  if (target === "steward") refreshSteward().catch(() => {});
  if (target === "explorer") renderLedgerRows();
  if (target === "policy-models" && !policyStudioLoaded) {
    policyStudioLoaded = true;
    loadPolicyStudio().catch(() => {});
    loadModelRouter().catch(() => {});
  }
}

async function refreshLight() {
  const results = await Promise.allSettled([
    fetchSummary(),
    fetchStewardPending(),
    fetchStewardPending("status=ai_resolved&tier=ai"),
    fetchAutonomyStatus(),
  ]);
  const patch = {};
  if (results[0].status === "fulfilled") patch.summary = results[0].value;
  if (results[1].status === "fulfilled") patch.pending = results[1].value.pending || [];
  if (results[2].status === "fulfilled") patch.aiResolved = results[2].value.pending || [];
  if (results[3].status === "fulfilled") patch.autonomy = results[3].value;
  setState(patch);
  renderOverview();
  renderSteward();
  if (getState().activeView === "explorer") renderLedgerRows();
}

async function bootstrap() {
  const prefs = loadUiPrefs();
  setState({ theme: prefs.theme, sidebarCollapsed: prefs.sidebarCollapsed, activeView: prefs.activeView });
  document.documentElement.dataset.theme = prefs.theme;
  document.documentElement.dataset.sidebar = prefs.sidebarCollapsed ? "collapsed" : "expanded";

  initProofDrawer();
  initDatasetModal({
    onBuildDone: () => {
      renderOverview();
      renderSteward();
      renderLedgerRows();
    },
  });
  initCommandPalette({
    items: () => [
      ...VIEWS.map((view) => ({
        label: `Go to ${VIEW_LABELS[view]}`,
        run: () => switchView(view),
      })),
      { label: "Open Dataset & Batch Build", run: () => openDatasetModal() },
      { label: "Run clean preset in Live Event Lab", run: () => { switchView("simulator"); runPreset("clean").catch(() => {}); } },
      { label: "Refresh steward queue", run: () => refreshLight().catch(() => {}) },
      { label: "Test the model wire", run: () => { switchView("policy-models"); const b = byId("llm-test-wire"); if (b) b.click(); } },
    ],
  });
  registerShortcuts({
    onStewardKey: handleStewardKey,
    onEscape: () => {
      if (isProofDrawerOpen()) closeProofDrawer();
    },
  });

  initOverviewView({ navigate: switchView });
  initSimulatorView({ openProof: openProofDrawer });
  initExplorerView({ openProof: openProofDrawer }).catch(() => {});
  initStewardView({ openProof: openProofDrawer, onDataChanged: () => refreshLight().catch(() => {}) });
  initPolicyModelsView({
    navigate: switchView,
    onPolicyApplied: () => renderOverview(),
    onLlmConfig: (config) => renderModelRouter(config),
  });

  document.querySelectorAll(".nav-view-btn").forEach((button) => {
    button.addEventListener("click", () => switchView(button.dataset.view));
  });
  const themeToggle = byId("theme-toggle");
  if (themeToggle) {
    themeToggle.addEventListener("click", () => applyTheme(getState().theme === "dark" ? "light" : "dark"));
  }
  const sidebarToggle = byId("sidebar-toggle");
  if (sidebarToggle) {
    sidebarToggle.addEventListener("click", () => applySidebar(!getState().sidebarCollapsed));
  }
  const datasetPill = byId("dataset-pill");
  if (datasetPill) datasetPill.addEventListener("click", openDatasetModal);
  const routerPill = byId("model-router-pill");
  if (routerPill) routerPill.addEventListener("click", () => switchView("policy-models"));

  switchView(prefs.activeView);
  renderOverview();

  const results = await Promise.allSettled([
    fetchSummary(),
    fetchHealth(),
    fetchJobs(),
    fetchStewardPending(),
    fetchStewardPending("status=ai_resolved&tier=ai"),
    fetchInductionDrafts(),
    fetchAutonomyStatus(),
  ]);
  const patch = {};
  if (results[0].status === "fulfilled") patch.summary = results[0].value;
  if (results[1].status === "fulfilled") patch.health = results[1].value;
  if (results[2].status === "fulfilled") patch.jobs = results[2].value;
  if (results[3].status === "fulfilled") patch.pending = results[3].value.pending || [];
  if (results[4].status === "fulfilled") patch.aiResolved = results[4].value.pending || [];
  if (results[5].status === "fulfilled") patch.drafts = results[5].value.drafts || [];
  if (results[6].status === "fulfilled") patch.autonomy = results[6].value;
  setState(patch);
  renderOverview();
  renderSteward();
  renderLedgerRows();

  loadModelRouter().catch(() => {});
  // Policy preview is intentionally NOT applied at boot: the cold path
  // precomputes every profile server-side, which made first paint feel slow
  // and surfaced 502s before the user asked for a preview. switchView()
  // loads it lazily on first open of Policy & Models.

  startStewardPolling(() => refreshLight());
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", () => bootstrap().catch(() => {}));
} else {
  bootstrap().catch(() => {});
}
