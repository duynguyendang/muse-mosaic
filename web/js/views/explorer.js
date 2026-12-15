/* Entity Explorer: load a golden by type/id, render its attributes with
   lineage, draw the persisted provenance graph, and open the proof drawer.
   The ledger list comes from /datasets/summary rows (clean + needs-review). */

import { fetchGolden, fetchGoldenHistory, fetchGraph, fetchSummary } from "../core/api.js";
import { byId, clear, h, showToast } from "../core/dom.js";
import { renderClusterGraph } from "../components/cluster_graph.js";
import { getState, setState } from "../core/state.js";

let proofOpener = null;
let currentEntity = null;

function openCurrentProof() {
  const type = (byId("explorer-type") || {}).value || (currentEntity && currentEntity.entityType) || "user";
  const id = ((byId("explorer-id") || {}).value || "").trim() || (currentEntity && currentEntity.entityId) || "";
  if (!id) {
    showToast("Enter an entity ID first.", "warn");
    return;
  }
  if (proofOpener) {
    proofOpener({
      entityType: type,
      entityId: id,
      decisionId: currentEntity && currentEntity.entityId === id ? currentEntity.decisionId : undefined,
    });
  }
}

function attributeValue(raw) {
  if (raw && typeof raw === "object") {
    if ("value" in raw) return String(raw.value == null ? "—" : raw.value);
    return JSON.stringify(raw);
  }
  return String(raw == null ? "—" : raw);
}

function renderGolden(golden) {
  const host = byId("explorer-summary");
  if (!host) return;
  clear(host);
  host.appendChild(
    h(
      "p",
      { class: "font-label-lg text-label-lg font-semibold text-text-primary break-words" },
      `${golden.entity_type}/${golden.entity_id}`
    )
  );
  host.appendChild(
    h(
      "p",
      { class: "font-caption-micro text-caption-micro text-text-muted mt-0.5 break-words" },
      `golden ${golden.golden_id || "—"} · v${golden.version == null ? "—" : golden.version} · decision ${golden.decision_id || "—"} · policy ${golden.policy_version || "—"}`
    )
  );
  const attributes = golden.attributes && typeof golden.attributes === "object" ? golden.attributes : {};
  const entries = Object.entries(attributes);
  if (!entries.length) {
    host.appendChild(h("p", { class: "font-body-sm text-body-sm text-text-muted mt-2" }, "This golden carries no attributes."));
    return;
  }
  const grid = h("div", { class: "grid grid-cols-1 md:grid-cols-2 gap-space-sm mt-space-md" });
  entries.forEach(([name, raw]) => {
    const card = h("div", { class: "rounded-lg border border-border-subtle bg-surface-muted p-space-md" });
    card.appendChild(h("p", { class: "font-code-sm text-code-sm font-bold text-text-muted uppercase tracking-wider" }, name));
    card.appendChild(h("p", { class: "font-body-md text-body-md font-semibold text-text-primary break-words mt-1" }, attributeValue(raw)));
    if (raw && typeof raw === "object") {
      const meta = [raw.rule_fired ? `rule ${raw.rule_fired}` : "", raw.winner_fact_id ? `winner ${raw.winner_fact_id}` : ""]
        .filter(Boolean)
        .join(" · ");
      if (meta) card.appendChild(h("p", { class: "font-caption-micro text-caption-micro text-text-muted mt-1 break-words" }, meta));
      if (raw.lineage) card.appendChild(h("p", { class: "font-caption-micro text-caption-micro text-text-muted break-words" }, String(raw.lineage)));
    }
    grid.appendChild(card);
  });
  host.appendChild(grid);
}

export function renderLedgerRows() {
  const host = byId("explorer-results");
  if (!host) return;
  clear(host);
  const summary = getState().summary || {};
  const rows = []
    .concat(
      (Array.isArray(summary.clean_list) ? summary.clean_list : []).map((r) => ({ ...r, state: "Verified" })),
      (Array.isArray(summary.needs_review) ? summary.needs_review : []).map((r) => ({ ...r, state: "Held" }))
    )
    .slice(0, 12);
  if (!rows.length) {
    host.appendChild(h("p", { class: "font-body-sm text-body-sm text-text-muted" }, "No entities in the ledger yet."));
    return;
  }
  rows.forEach((row) => {
    const button = h(
      "button",
      {
        type: "button",
        class:
          "text-left rounded-lg border px-3 py-2 flex items-center gap-2 flex-wrap " +
          (row.state === "Verified"
            ? "border-status-verified-border bg-status-verified-surface/40 hover:bg-status-verified-surface"
            : "border-status-warning-border bg-status-warning-surface/40 hover:bg-status-warning-surface"),
        onclick: () => {
          const typeSelect = byId("explorer-type");
          const idInput = byId("explorer-id");
          if (typeSelect) typeSelect.value = row.entity_type;
          if (idInput) idInput.value = row.entity_id;
          loadEntity(row.entity_type, row.entity_id).catch(() => {});
        },
      },
      h("span", { class: "font-code-sm text-code-sm font-bold text-text-primary break-words" }, `${row.entity_type}/${row.entity_id}`),
      h("span", { class: "font-caption-micro text-caption-micro text-text-muted break-words" }, row.display_name || ""),
      h("span", { class: "ml-auto font-code-sm text-code-sm font-bold text-text-body" }, row.state)
    );
    host.appendChild(button);
  });
}

export async function loadEntity(entityType, entityId) {
  const type = entityType || (byId("explorer-type") || {}).value || "user";
  const id = entityId || ((byId("explorer-id") || {}).value || "").trim();
  if (!id) {
    showToast("Enter an entity ID first.", "warn");
    return null;
  }
  const host = byId("explorer-summary");
  if (host) {
    clear(host);
    host.appendChild(h("p", { class: "font-body-sm text-body-sm text-text-muted" }, `Loading ${type}/${id}…`));
  }
  const results = await Promise.allSettled([fetchGolden(type, id), fetchGraph(type, id), fetchGoldenHistory(type, id)]);
  if (results[0].status === "rejected") {
    if (host) {
      clear(host);
      host.appendChild(h("p", { class: "font-body-sm text-body-sm text-status-error-deep break-words" }, results[0].reason.message));
    }
    currentEntity = { entityType: type, entityId: id, decisionId: null };
    return null;
  }
  const golden = results[0].value;
  currentEntity = { entityType: type, entityId: id, decisionId: golden.decision_id || null };
  setState({ explorer: { entityType: type, entityId: id, golden } });
  renderGolden(golden);
  const graphHost = byId("explorer-graph");
  if (graphHost) {
    if (results[1].status === "fulfilled") renderClusterGraph(graphHost, results[1].value);
    else {
      clear(graphHost);
      graphHost.appendChild(h("p", { class: "font-body-sm text-body-sm text-text-muted" }, "Graph unavailable for this entity."));
    }
  }
  return golden;
}

export async function initExplorerView(ctx) {
  proofOpener = (ctx && ctx.openProof) || null;
  const form = byId("explorer-form");
  if (form) {
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      loadEntity().catch(() => {});
    });
  }
  const proofButton = byId("explorer-proof");
  if (proofButton) proofButton.addEventListener("click", openCurrentProof);
  if (!getState().summary) {
    try {
      const summary = await fetchSummary();
      setState({ summary });
    } catch {
      /* rows stay in their empty state; the diag strip reports reachability */
    }
  }
  renderLedgerRows();
}
