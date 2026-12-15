/* Proof & Time-Travel Lineage Drawer: slide-over evidence panel fed by
   GET /explain/{decision_id}, GET /golden/.../history and GET /graph/....
   Summary tab shows the human-readable rule verdict, side-by-side winning /
   losing source cards and the field version timeline; Graph and Raw Proof
   tabs carry the SVG provenance graph and the full payload. */

import { fetchExplain, fetchGolden, fetchGoldenHistory, fetchGraph } from "../core/api.js";
import { byId, clear, h, renderSkeleton } from "../core/dom.js";
import { renderClusterGraph } from "./cluster_graph.js";

let lastFocus = null;

export function isProofDrawerOpen() {
  const drawer = byId("proof-drawer");
  return Boolean(drawer && !drawer.classList.contains("hidden"));
}

export function switchProofTab(tab) {
  const panels = { summary: "proof-summary-panel", graph: "proof-graph-panel", raw: "proof-raw-panel" };
  for (const [name, panelId] of Object.entries(panels)) {
    const panel = byId(panelId);
    if (panel) panel.classList.toggle("hidden", name !== tab);
  }
  document.querySelectorAll("[data-proof-tab]").forEach((button) => {
    const active = button.dataset.proofTab === tab;
    button.setAttribute("aria-selected", active ? "true" : "false");
    button.className =
      "proof-tab px-3 py-1.5 rounded-full font-code-sm text-code-sm font-semibold " +
      (active ? "bg-primary text-on-primary" : "bg-surface-panel border border-border-strong");
  });
}

export function closeProofDrawer() {
  const drawer = byId("proof-drawer");
  if (!drawer) return;
  drawer.classList.add("hidden");
  drawer.classList.remove("flex");
  if (lastFocus && typeof lastFocus.focus === "function") lastFocus.focus();
}

function factCard(fact, badge, toneClass) {
  const card = h("div", {
    class: `rounded-lg border p-3 ${toneClass}`,
  });
  card.appendChild(
    h("p", { class: "font-code-sm text-code-sm font-bold text-text-primary break-words" }, `${badge} · ${fact.source || "unknown"}`)
  );
  card.appendChild(h("p", { class: "font-body-sm text-body-sm text-text-body break-words mt-1" }, String(fact.value == null ? "—" : fact.value)));
  card.appendChild(
    h(
      "p",
      { class: "font-caption-micro text-caption-micro text-text-muted mt-1 break-words" },
      `rank ${fact.authority_rank == null ? "—" : fact.authority_rank} · ${fact.verified ? "verified" : "unverified"} · ${fact.event_time || "—"}`
    )
  );
  return card;
}

function renderSummary(explain, history) {
  const verdict = byId("proof-verdict");
  if (verdict) {
    verdict.textContent =
      `${explain.verdict} · rule ${explain.rule_fired || "—"} · policy ${explain.policy_version || "—"} · ` +
      `decision ${explain.decision_id}`;
  }

  const conflictsHost = byId("proof-conflicts");
  if (conflictsHost) {
    clear(conflictsHost);
    const facts = Array.isArray(explain.input_facts) ? explain.input_facts : [];
    const byAttribute = new Map();
    facts.forEach((fact) => {
      const list = byAttribute.get(fact.attribute) || [];
      list.push(fact);
      byAttribute.set(fact.attribute, list);
    });
    const conflictAttrs = new Set(
      (Array.isArray(explain.conflicts) ? explain.conflicts : []).map((c) => c.attribute).filter(Boolean)
    );
    const shown = [...byAttribute.entries()].filter(([, list]) => {
      const values = new Set(list.map((f) => String(f.value)));
      return values.size > 1 || conflictAttrs.has(list[0].attribute);
    });
    if (!shown.length) {
      conflictsHost.appendChild(
        h("p", { class: "font-body-sm text-body-sm text-text-muted" }, "No conflicting attributes in this decision.")
      );
    }
    shown.forEach(([attribute, list]) => {
      const section = h("div", { class: "flex flex-col gap-2" });
      section.appendChild(
        h("p", { class: "font-label-lg text-label-lg font-semibold text-text-primary" }, String(attribute))
      );
      const winner = list.find((f) => f.fact_id === explain.winner_fact_id) || list[0];
      const grid = h("div", { class: "grid grid-cols-1 sm:grid-cols-2 gap-2" });
      grid.appendChild(factCard(winner, "WINNER", "border-status-verified-border bg-status-verified-surface/50"));
      const losers = h("div", { class: "flex flex-col gap-2" });
      list
        .filter((f) => f !== winner)
        .forEach((fact) => losers.appendChild(factCard(fact, "CONFLICT", "border-status-warning-border bg-status-warning-surface/40")));
      grid.appendChild(losers);
      section.appendChild(grid);
      conflictsHost.appendChild(section);
    });
  }

  const timeline = byId("proof-timeline");
  if (timeline) {
    clear(timeline);
    timeline.appendChild(h("h3", { class: "font-label-lg text-label-lg font-semibold text-text-primary" }, "Field version timeline"));
    const versions = history && Array.isArray(history.versions) ? [...history.versions].reverse() : [];
    if (versions.length) {
      const row = h("div", { class: "flex flex-wrap items-center gap-2" });
      versions.forEach((entry, index) => {
        if (index > 0) row.appendChild(h("span", { class: "text-text-muted" }, "→"));
        row.appendChild(
          h(
            "span",
            { class: "px-2.5 py-1 rounded-full bg-surface-muted border border-border-subtle font-code-sm text-code-sm text-text-body" },
            `v${entry.version == null ? index + 1 : entry.version} · ${entry.created_at || entry.decision_id || ""}`
          )
        );
      });
      timeline.appendChild(row);
    } else {
      const times = [...new Set((explain.input_facts || []).map((f) => f.event_time).filter(Boolean))].sort();
      const row = h("div", { class: "flex flex-wrap items-center gap-2" });
      if (!times.length) row.appendChild(h("span", { class: "font-body-sm text-body-sm text-text-muted" }, "No dated versions recorded."));
      times.forEach((time, index) => {
        if (index > 0) row.appendChild(h("span", { class: "text-text-muted" }, "→"));
        row.appendChild(
          h("span", { class: "px-2.5 py-1 rounded-full bg-surface-muted border border-border-subtle font-code-sm text-code-sm text-text-body" }, time)
        );
      });
      timeline.appendChild(row);
    }
  }
}

export async function openProofDrawer(request) {
  const drawer = byId("proof-drawer");
  if (!drawer) return;
  const req = request || {};
  lastFocus = document.activeElement;
  drawer.classList.remove("hidden");
  drawer.classList.add("flex");
  const title = byId("proof-title");
  if (title) {
    title.textContent = req.entityType && req.entityId ? `${req.entityType}/${req.entityId}` : "Proof";
  }
  switchProofTab("summary");
  const verdict = byId("proof-verdict");
  if (verdict) verdict.textContent = "Loading proof from the ledger…";
  const conflicts = byId("proof-conflicts");
  if (conflicts) renderSkeleton(conflicts, 2, "h-24");
  const raw = byId("proof-raw-json");
  if (raw) raw.textContent = "";

  try {
    let decisionId = req.decisionId || null;
    if (!decisionId && req.entityType && req.entityId) {
      try {
        const golden = await fetchGolden(req.entityType, req.entityId);
        decisionId = golden.decision_id || null;
      } catch {
        decisionId = null;
      }
    }
    const explain = decisionId ? await fetchExplain(decisionId) : null;
    let history = null;
    let graph = null;
    if (req.entityType && req.entityId) {
      try {
        history = await fetchGoldenHistory(req.entityType, req.entityId);
      } catch {
        history = null;
      }
      try {
        graph = await fetchGraph(req.entityType, req.entityId);
      } catch {
        graph = null;
      }
    }
    if (!explain) {
      if (verdict) verdict.textContent = "No decision proof available for this entity yet.";
      if (conflicts) {
        clear(conflicts);
        conflicts.appendChild(h("p", { class: "font-body-sm text-body-sm text-text-muted" }, "Publish a golden first, then open its proof."));
      }
    } else {
      renderSummary(explain, history);
      if (raw) raw.textContent = JSON.stringify(explain, null, 2);
    }
    const graphHost = byId("proof-graph");
    if (graphHost) renderClusterGraph(graphHost, graph);
    const closeButton = byId("proof-close");
    if (closeButton) closeButton.focus();
  } catch (error) {
    if (verdict) verdict.textContent = `Proof unavailable: ${error.message}`;
    if (conflicts) {
      clear(conflicts);
      conflicts.appendChild(h("p", { class: "font-body-sm text-body-sm text-text-body" }, error.message));
    }
  }
}

export function initProofDrawer() {
  const closeButton = byId("proof-close");
  if (closeButton) closeButton.addEventListener("click", closeProofDrawer);
  document.querySelectorAll("[data-proof-tab]").forEach((button) => {
    button.addEventListener("click", () => switchProofTab(button.dataset.proofTab));
  });
}
