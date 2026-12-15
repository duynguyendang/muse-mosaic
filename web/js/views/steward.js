/* Master–Detail Steward Workbench: Pending Human / AI Resolved (Audit) /
   G5 Rule Drafts tabs, Tier-1 AI investigation trace, G1 authority lock
   indicator, Overturn Circuit Breaker gauge, G5 shadow-replay diff preview,
   keyboard triage (J/K/A/R/E) and visibility-aware 10 s polling. */

import {
  fetchAutonomyStatus,
  fetchInductionDrafts,
  fetchStewardPending,
  promoteInduction,
  stewardAction,
} from "../core/api.js";
import { byId, clear, h, showToast, svgEl } from "../core/dom.js";
import { getState, setState } from "../core/state.js";

let proofOpener = null;
let dataChangedHook = null;

function setText(id, value) {
  const node = byId(id);
  if (node) node.textContent = value;
}

function currentItems() {
  const state = getState();
  if (state.stewardTab === "ai") return Array.isArray(state.aiResolved) ? state.aiResolved : [];
  if (state.stewardTab === "g5") return Array.isArray(state.drafts) ? state.drafts : [];
  return Array.isArray(state.pending) ? state.pending : [];
}

function selectedItem() {
  const items = currentItems();
  if (!items.length) return null;
  const index = Math.min(Math.max(0, getState().stewardIndex), items.length - 1);
  return items[index];
}

function parseEvidence(item) {
  let ids = item ? item.ai_evidence_ids : null;
  if (typeof ids === "string") {
    try {
      ids = JSON.parse(ids);
    } catch {
      ids = [];
    }
  }
  return Array.isArray(ids) ? ids : [];
}

function isG1Locked(item) {
  const rationale = String((item && item.ai_rationale) || "");
  return rationale.includes("AI_STEWARD_EXCEEDS_AUTHORITY") || rationale.includes("G1");
}

function badge(text, toneClass) {
  return h(
    "span",
    {
      class: `px-1.5 py-0.5 rounded border font-code-sm text-code-sm font-semibold ${toneClass || "bg-surface-panel border-border-subtle text-text-primary"}`,
    },
    text
  );
}

function actionButton(label, className, onclick) {
  return h("button", { type: "button", class: className, onclick }, label);
}

async function act(action, item) {
  if (!item || !item.steward_id) return;
  try {
    if (action === "approve") {
      const value = window.prompt(`Value to approve for ${item.attribute} on ${item.entity_id}:`);
      if (!value) return;
      await stewardAction("approve", item.steward_id, { value });
      showToast("Steward approval recorded; re-derivation published.", "ok");
    } else if (action === "split") {
      const raw = window.prompt(`Restore which golden version for ${item.steward_id}?`);
      const version = Number.parseInt(raw || "", 10);
      if (!Number.isInteger(version) || version < 1) return;
      await stewardAction("split", item.steward_id, { restore_version: version });
      showToast("Split applied; prior golden version restored.", "ok");
    } else {
      await stewardAction("reject", item.steward_id);
      showToast(action === "overturn" ? "AI decision overturned (audit breaker fed)." : "Steward rejection recorded.", "ok");
    }
    await refreshSteward();
    if (dataChangedHook) dataChangedHook();
  } catch (error) {
    showToast(`Steward action failed: ${error.message}`, "err");
  }
}

function renderBreaker() {
  const status = getState().autonomy;
  const host = byId("breaker-gauge");
  const text = byId("breaker-status");
  if (text) {
    if (!status) text.textContent = "Autonomy status unavailable (API unreachable?).";
    else if (status.frozen) text.textContent = "FROZEN — auto-apply demoted to shadow; persisted across restarts.";
    else
      text.textContent =
        `ARMED · default mode ${status.default_mode || "off"} · audit sampling ${Math.round((status.audit_rate || 0) * 1000) / 10}% · ` +
        (status.breakers || []).join(" · ");
  }
  if (!host) return;
  clear(host);
  const frozen = Boolean(status && status.frozen);
  const width = 190;
  const height = 105;
  const cx = width / 2;
  const cy = 88;
  const r = 68;
  const angle = frozen ? Math.PI * 0.82 : Math.PI * 0.18;
  const nx = cx + Math.cos(angle) * (r - 14);
  const ny = cy - Math.sin(angle) * (r - 14);
  const svg = svgEl("svg", { viewBox: `0 0 ${width} ${height}`, class: "w-44 h-auto", role: "img", "aria-label": "Overturn circuit breaker gauge" });
  svg.appendChild(
    svgEl("path", { d: `M ${cx - r} ${cy} A ${r} ${r} 0 0 1 ${cx + r} ${cy}`, fill: "none", stroke: frozen ? "#dc2626" : "#059669", "stroke-width": 10, "stroke-linecap": "round" })
  );
  svg.appendChild(svgEl("line", { x1: cx, y1: cy, x2: nx, y2: ny, stroke: "#0f172a", "stroke-width": 3, "stroke-linecap": "round" }));
  svg.appendChild(svgEl("circle", { cx, cy, r: 6, fill: "#0f172a" }));
  svg.appendChild(
    svgEl("text", { x: cx, y: cy + 16, "text-anchor": "middle", "font-size": 11, "font-weight": 700, fill: frozen ? "#dc2626" : "#059669" }, frozen ? "FROZEN" : "ARMED")
  );
  host.appendChild(svg);
}

function renderDetail(item) {
  const host = byId("steward-detail");
  if (!host) return;
  clear(host);
  const state = getState();
  if (!item) {
    host.appendChild(
      h("p", { class: "font-body-sm text-body-sm text-text-muted" }, "Nothing selected in this queue.")
    );
    return;
  }

  if (state.stewardTab === "g5") {
    host.appendChild(h("h2", { class: "font-headline-sm text-headline-sm font-bold text-text-primary break-words" }, `G5 draft · ${item.draft_id}`));
    host.appendChild(
      h("p", { class: "font-caption-micro text-caption-micro text-text-muted mt-1" }, `${item.entity_type || "—"} · status ${item.status || "—"}`)
    );
    const diff = h("div", { class: "flex flex-wrap items-center gap-2 mt-space-md" });
    diff.appendChild(badge(String(item.from_value == null ? "—" : item.from_value), "bg-status-warning-surface border-status-warning-border text-status-warning-deep"));
    diff.appendChild(h("span", { class: "text-text-primary font-bold" }, "→"));
    diff.appendChild(badge(String(item.to_value == null ? "—" : item.to_value), "bg-status-verified-surface border-status-verified-border text-status-verified-deep"));
    if (item.support_count != null) diff.appendChild(badge(`support ${item.support_count}`, "bg-surface-panel border-border-subtle text-text-primary"));
    if (item.counterexample_count != null)
      diff.appendChild(badge(`counterexamples ${item.counterexample_count}`, "bg-surface-panel border-border-subtle text-text-primary"));
    host.appendChild(diff);
    host.appendChild(h("h3", { class: "font-label-lg text-label-lg font-semibold text-text-primary mt-space-md mb-1" }, "Shadow-Replay Diff"));
    const shadow = h(
      "pre",
      { class: "whitespace-pre-wrap break-words font-code-sm text-code-sm text-text-body bg-surface-muted border border-border-subtle rounded-lg p-3 max-h-72 overflow-auto" },
      JSON.stringify(item.shadow || {}, null, 2)
    );
    host.appendChild(shadow);
    if (item.status === "draft") {
      host.appendChild(
        actionButton(
          "Promote draft (human-only)",
          "mt-space-md px-4 py-2 rounded-lg bg-primary text-on-primary font-label-lg text-label-lg font-semibold hover:bg-primary-container",
          async () => {
            const by = window.prompt("Your name (promoting steward):");
            if (!by) return;
            try {
              await promoteInduction(item.draft_id, by);
              showToast("G5 draft promoted; new taxonomy version is live.", "ok");
              await refreshSteward();
              if (dataChangedHook) dataChangedHook();
            } catch (error) {
              showToast(`Promotion refused: ${error.message}`, "err");
            }
          }
        )
      );
    }
    return;
  }

  host.appendChild(
    h("h2", { class: "font-headline-sm text-headline-sm font-bold text-text-primary break-words" }, `${item.entity_type}/${item.entity_id}`)
  );
  const badges = h("div", { class: "flex flex-wrap gap-1 mt-1" });
  badges.appendChild(badge(`${item.attribute} · ${item.status}`, "bg-surface-panel border-border-subtle text-text-primary"));
  if (item.tier === "ai") badges.appendChild(badge("AI Tier-1", "bg-surface-panel border-border-subtle text-text-primary"));
  if (item.ai_verdict) badges.appendChild(badge(`AI: ${item.ai_verdict}`, "bg-surface-panel border-border-subtle text-text-primary"));
  if (Number(item.audit_sampled) === 1) badges.appendChild(badge("Audit Sample", "bg-status-warning-surface border-status-warning-border text-status-warning-deep"));
  if (isG1Locked(item)) badges.appendChild(badge("G1 authority lock", "bg-status-warning-surface border-status-warning-border text-status-warning-deep"));
  host.appendChild(badges);

  if (item.ai_rationale) {
    host.appendChild(h("h3", { class: "font-label-lg text-label-lg font-semibold text-text-primary mt-space-md mb-1" }, "Tier-1 AI investigation"));
    host.appendChild(
      h("p", { class: "font-body-sm text-body-sm text-text-body whitespace-pre-wrap break-words" }, String(item.ai_rationale))
    );
    const evidence = parseEvidence(item);
    if (evidence.length) {
      host.appendChild(
        h("p", { class: "font-caption-micro text-caption-micro text-text-muted mt-2 break-words" }, `Read-only evidence: ${evidence.map(String).join(", ")}`)
      );
    }
    if (item.ai_tool_trace) {
      host.appendChild(
        h(
          "pre",
          { class: "mt-2 whitespace-pre-wrap break-words font-code-sm text-code-sm text-text-body bg-surface-muted border border-border-subtle rounded-lg p-3 max-h-56 overflow-auto" },
          typeof item.ai_tool_trace === "string" ? item.ai_tool_trace : JSON.stringify(item.ai_tool_trace, null, 2)
        )
      );
    }
  }
  if (item.suggested_action) {
    host.appendChild(
      h("p", { class: "font-caption-micro text-caption-micro text-text-muted mt-2 break-words" }, `Suggested: ${item.suggested_action}`)
    );
  }
  if (item.fallback) {
    host.appendChild(h("p", { class: "font-caption-micro text-caption-micro text-status-warning-deep mt-1 break-words" }, String(item.fallback)));
  }

  const actions = h("div", { class: "flex flex-wrap gap-2 mt-space-md" });
  const primaryBtn = "px-3 py-2 rounded-lg bg-primary text-on-primary font-code-sm text-code-sm font-semibold hover:bg-primary-container";
  const ghostBtn = "px-3 py-2 rounded-lg bg-surface-panel border border-border-strong font-code-sm text-code-sm font-semibold hover:bg-surface-muted";
  if (state.stewardTab === "pending") {
    actions.appendChild(actionButton("Approve (A)", primaryBtn, () => act("approve", item)));
    actions.appendChild(actionButton("Reject (R)", ghostBtn, () => act("reject", item)));
    actions.appendChild(actionButton("Split", ghostBtn, () => act("split", item)));
  } else {
    actions.appendChild(actionButton("Overturn (R)", primaryBtn, () => act("overturn", item)));
  }
  if (item.decision_id && proofOpener) {
    actions.appendChild(
      actionButton("Explain (E)", ghostBtn, () =>
        proofOpener({ entityType: item.entity_type, entityId: item.entity_id, decisionId: item.decision_id })
      )
    );
  }
  host.appendChild(actions);
}

export function renderSteward() {
  const state = getState();
  setText("tier2-count", String(Array.isArray(state.pending) ? state.pending.length : "—"));
  setText("tier1-count", String(Array.isArray(state.aiResolved) ? state.aiResolved.length : "—"));
  setText("g5-count", String(Array.isArray(state.drafts) ? state.drafts.length : "—"));
  document.querySelectorAll("[data-steward-tab]").forEach((button) => {
    const active = button.dataset.stewardTab === state.stewardTab;
    button.setAttribute("aria-selected", active ? "true" : "false");
    button.className =
      "steward-tab px-3.5 py-2 rounded-full font-label-lg text-label-lg font-semibold " +
      (active ? "bg-primary text-on-primary" : "bg-surface-panel border border-border-strong hover:bg-surface-muted");
  });

  const list = byId("steward-list");
  if (list) {
    clear(list);
    const items = currentItems();
    if (!items.length) {
      list.appendChild(
        h(
          "p",
          { class: "font-body-sm text-body-sm text-text-muted bg-surface-panel border border-border-subtle rounded-xl p-space-md" },
          state.stewardTab === "g5" ? "No G5 drafts." : "No items in this queue."
        )
      );
    }
    items.forEach((item, index) => {
      const selected = index === Math.min(state.stewardIndex, Math.max(0, items.length - 1));
      const isDraft = state.stewardTab === "g5";
      const title = isDraft
        ? `${item.from_value == null ? "—" : item.from_value} → ${item.to_value == null ? "—" : item.to_value}`
        : `${item.entity_type}/${item.entity_id}`;
      const sub = isDraft
        ? `${item.entity_type || ""} · ${item.status || ""}`
        : `${item.attribute} · ${item.status}${item.ai_verdict ? ` · AI ${item.ai_verdict}` : ""}`;
      const card = h(
        "button",
        {
          type: "button",
          role: "option",
          "aria-selected": selected ? "true" : "false",
          class:
            "text-left rounded-xl border p-space-md flex flex-col gap-1 " +
            (selected ? "border-primary bg-primary/5 shadow-sm" : "border-border-subtle bg-surface-panel hover:bg-surface-muted"),
          onclick: () => {
            setState({ stewardIndex: index, selectedStewardId: item.steward_id || item.draft_id || null });
            renderSteward();
          },
        },
        h("span", { class: "font-code-sm text-code-sm font-bold text-text-primary break-words" }, String(title)),
        h("span", { class: "font-caption-micro text-caption-micro text-text-muted break-words" }, String(sub))
      );
      list.appendChild(card);
    });
  }
  renderDetail(selectedItem());
  renderBreaker();
}

export async function refreshSteward() {
  const results = await Promise.allSettled([
    fetchStewardPending(),
    fetchStewardPending("status=ai_resolved&tier=ai"),
    fetchInductionDrafts(),
    fetchAutonomyStatus(),
  ]);
  const patch = {};
  if (results[0].status === "fulfilled") patch.pending = results[0].value.pending || [];
  if (results[1].status === "fulfilled") patch.aiResolved = results[1].value.pending || [];
  if (results[2].status === "fulfilled") patch.drafts = results[2].value.drafts || [];
  if (results[3].status === "fulfilled") patch.autonomy = results[3].value;
  setState(patch);
  renderSteward();
}

export function handleStewardKey(key) {
  if (getState().activeView !== "steward") return false;
  const items = currentItems();
  if (!items.length) return key === "j" || key === "k";
  const index = Math.min(Math.max(0, getState().stewardIndex), items.length - 1);
  if (key === "j") {
    setState({ stewardIndex: Math.min(index + 1, items.length - 1) });
    renderSteward();
    return true;
  }
  if (key === "k") {
    setState({ stewardIndex: Math.max(index - 1, 0) });
    renderSteward();
    return true;
  }
  const item = items[index];
  if (key === "a" && getState().stewardTab === "pending") {
    act("approve", item);
    return true;
  }
  if (key === "r") {
    act(getState().stewardTab === "ai" ? "overturn" : "reject", item);
    return true;
  }
  if (key === "e" && item && item.decision_id && proofOpener) {
    proofOpener({ entityType: item.entity_type, entityId: item.entity_id, decisionId: item.decision_id });
    return true;
  }
  return false;
}

export function startStewardPolling(onTick) {
  const timer = setInterval(() => {
    if (document.visibilityState !== "visible") return;
    const drawer = byId("proof-drawer");
    if (drawer && !drawer.classList.contains("hidden")) return;
    const palette = byId("cmd-palette");
    if (palette && !palette.classList.contains("hidden")) return;
    Promise.resolve(onTick ? onTick() : refreshSteward()).catch(() => {});
  }, 10000);
  return timer;
}

export function initStewardView(ctx) {
  proofOpener = (ctx && ctx.openProof) || null;
  dataChangedHook = (ctx && ctx.onDataChanged) || null;
  document.querySelectorAll("[data-steward-tab]").forEach((button) => {
    button.addEventListener("click", () => {
      setState({ stewardTab: button.dataset.stewardTab, stewardIndex: 0 });
      renderSteward();
    });
  });
  const refresh = byId("steward-refresh");
  if (refresh) {
    refresh.addEventListener("click", async () => {
      await refreshSteward();
      if (dataChangedHook) dataChangedHook();
    });
  }
}
