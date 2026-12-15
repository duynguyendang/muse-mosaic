/* Policy & Model Router Studio: Policy Copilot with a side-by-side Datalog
   diff and engine compile verdict, the active-profile rule renderer, and the
   Model Router card (governance LLM_MODEL vs proposer override) with the
   bounded Test Wire probe. API keys are only ever sent to the server on
   save; the GET payload carries a masked status and nothing is persisted
   in the browser. */

import {
  applyPolicy,
  copilotDraft,
  fetchPolicies,
  getLlmConfig,
  testLlmConfig,
  updateLlmConfig,
} from "../core/api.js";
import { byId, clear, h, showToast } from "../core/dom.js";
import { getState, setState } from "../core/state.js";

let policyAppliedHook = null;
let llmConfigHook = null;

function setText(id, value) {
  const node = byId(id);
  if (node) node.textContent = value;
}

export function renderPolicy() {
  const data = getState().policy;
  setText("policy-compile", data ? `Compile: ${data.compile_status || "—"}` : "Compile: — (no profile applied)");
  const horn = byId("policy-horn");
  if (horn) horn.textContent = data && data.horn_clauses ? data.horn_clauses : "—";
  const host = byId("policy-rules");
  if (!host) return;
  clear(host);
  if (!data) {
    host.appendChild(h("p", { class: "font-body-sm text-body-sm text-text-muted" }, "Apply a profile preview to render its rules."));
    return;
  }
  const metrics = data.metrics || {};
  const reasons = metrics.reason_counts || {};
  const declared = [...(data.rules || [])];
  Object.keys(reasons).forEach((code) => {
    if (!declared.includes(code)) declared.push(code);
  });
  if (!declared.length) {
    host.appendChild(h("p", { class: "font-body-sm text-body-sm text-text-muted" }, "Profile declares no rules."));
    return;
  }
  declared.slice(0, 14).forEach((code) => {
    const row = h("div", { class: "rounded-lg border border-border-subtle bg-surface-muted px-3 py-2 flex items-center gap-2" });
    row.appendChild(h("span", { class: "font-code-sm text-code-sm font-bold text-primary" }, String(code)));
    row.appendChild(
      h("span", { class: "font-code-sm text-code-sm text-text-muted ml-auto tabular-nums" }, reasons[code] != null ? `${reasons[code]} fired` : "declared")
    );
    host.appendChild(row);
  });
}

function populateProfileSelects(catalog) {
  const profiles = catalog && Array.isArray(catalog.profiles) ? catalog.profiles : [];
  const baseSelect = byId("copilot-base");
  if (baseSelect && profiles.length) {
    clear(baseSelect);
    profiles.forEach((profile) => {
      baseSelect.appendChild(h("option", { value: profile.policy_id }, String(profile.label || profile.policy_id)));
    });
    const wanted = catalog.active_policy_id || catalog.default_policy_id || profiles[0].policy_id;
    if ([...baseSelect.options].some((option) => option.value === wanted)) baseSelect.value = wanted;
  }
  const topSelect = byId("policy-select");
  if (topSelect && profiles.length) {
    clear(topSelect);
    profiles.forEach((profile) => {
      topSelect.appendChild(h("option", { value: profile.policy_id }, String(profile.label || profile.policy_id)));
    });
    const wanted = catalog.active_policy_id || catalog.default_policy_id || profiles[0].policy_id;
    if ([...topSelect.options].some((option) => option.value === wanted)) topSelect.value = wanted;
  }
}

async function applyProfile(profileId, opts) {
  const options = opts || {};
  try {
    const data = await applyPolicy(profileId);
    setState({ policy: data });
    renderPolicy();
    if (policyAppliedHook) policyAppliedHook(data);
    if (!options.silent) {
      const m = data.metrics || {};
      showToast(
        `${data.label || profileId} applied — ${m.certified_goldens_count == null ? "—" : m.certified_goldens_count} certified, ${m.quarantined_clusters_count == null ? "—" : m.quarantined_clusters_count} held.`,
        "ok"
      );
    }
    return data;
  } catch (error) {
    if (!options.silent) showToast(`Policy switch failed: ${error.message}`, "err");
    return null;
  }
}

export async function loadPolicyStudio() {
  try {
    const catalog = await fetchPolicies();
    setState({ policyCatalog: catalog });
    populateProfileSelects(catalog);
  } catch (error) {
    showToast(`Policy catalog unavailable: ${error.message}`, "warn");
    return;
  }
  const select = byId("policy-select");
  const wanted = select ? select.value : null;
  const already = wanted && getState().policy && getState().policy.policy_id === wanted;
  if (wanted && !already) await applyProfile(wanted, { silent: true });
}

function renderCopilotDraft(result) {
  const checks = result.checks || {};
  const parts = [`status: ${result.status}`];
  if (result.message) parts.push(result.message);
  if (checks.compiles != null) parts.push(`engine compiles: ${checks.compiles ? "yes" : "no"}`);
  if (checks.error) parts.push(`engine: ${checks.error}`);
  if (result.note) parts.push(result.note);
  setText("copilot-status", parts.join(" · "));

  const left = [];
  const right = [];
  const diff = Array.isArray(result.diff) ? result.diff : [];
  diff.forEach((entry) => {
    if (typeof entry === "string") {
      left.push(entry);
      right.push(entry);
      return;
    }
    const op = entry.op || entry.type || " ";
    const text = entry.text || entry.line || "";
    if (op === "-") left.push(`- ${text}`);
    else if (op === "+") right.push(`+ ${text}`);
    else {
      left.push(`  ${text}`);
      right.push(`  ${text}`);
    }
  });
  const leftNode = byId("copilot-diff-left");
  const rightNode = byId("copilot-diff-right");
  if (leftNode) leftNode.textContent = left.length ? left.join("\n") : result.message || "No diff (draft refused or no change).";
  if (rightNode) rightNode.textContent = right.length ? right.join("\n") : "—";
}

async function runCopilot() {
  const instructionNode = byId("copilot-instruction");
  const baseNode = byId("copilot-base");
  const instruction = instructionNode ? instructionNode.value.trim() : "";
  if (!instruction) {
    showToast("Describe the policy change first.", "warn");
    return;
  }
  setText("copilot-status", "Drafting with the closed PolicySpec vocabulary…");
  try {
    const result = await copilotDraft(instruction, baseNode ? baseNode.value : "retail_balanced");
    renderCopilotDraft(result);
    if (result.status === "compiled") showToast("Draft compiled cleanly — review the diff before applying anything.", "ok");
    else showToast(`Draft status: ${result.status}`, "warn");
  } catch (error) {
    setText("copilot-status", `Copilot unavailable: ${error.message}`);
    showToast(`Copilot draft failed: ${error.message}`, "err");
  }
}

export function renderModelRouter(config) {
  const cfg = config || getState().llmConfig;
  if (!cfg) return;
  const modelEl = byId("llm-model");
  const proposerEl = byId("llm-proposer-model");
  const baseEl = byId("llm-base-url");
  const mockEl = byId("llm-mock");
  if (modelEl) modelEl.value = cfg.model || "";
  if (proposerEl) proposerEl.value = cfg.proposer_model_override || "";
  if (baseEl) baseEl.value = cfg.base_url || "";
  if (mockEl) mockEl.checked = Boolean(cfg.mock_mode);
  setText(
    "llm-config-status",
    `Stored key: ${cfg.api_key_masked || "none"} · proposer effective: ${cfg.proposer_model || cfg.model || "—"}`
  );
  const pill = byId("model-router-pill-text");
  if (pill) {
    pill.textContent = `Router: ${cfg.model || "—"} → proposer ${cfg.proposer_model || cfg.model || "—"}${cfg.mock_mode ? " (mock)" : ""}`;
  }
}

export async function loadModelRouter() {
  try {
    const config = await getLlmConfig();
    setState({ llmConfig: config });
    renderModelRouter(config);
    if (llmConfigHook) llmConfigHook(config);
    return config;
  } catch (error) {
    setText("llm-config-status", `LLM config unavailable: ${error.message}`);
    return null;
  }
}

async function saveModelRouter() {
  const keyEl = byId("llm-api-key");
  const body = {
    mock_mode: Boolean((byId("llm-mock") || {}).checked),
    api_key: keyEl && keyEl.value ? keyEl.value : null,
    base_url: (byId("llm-base-url") || {}).value || "",
    model: (byId("llm-model") || {}).value || "",
    proposer_model: (byId("llm-proposer-model") || {}).value || "",
  };
  try {
    const config = await updateLlmConfig(body);
    setState({ llmConfig: config });
    if (keyEl) keyEl.value = "";
    renderModelRouter(config);
    if (llmConfigHook) llmConfigHook(config);
    showToast("Model routing saved.", "ok");
  } catch (error) {
    showToast(`Save failed: ${error.message}`, "err");
  }
}

async function runTestWire() {
  const out = byId("llm-test-result");
  if (out) out.textContent = "Probing the effective proposer model (strict json_schema, angle-bracket value)…";
  try {
    const timed = await testLlmConfig();
    const data = timed.data || {};
    if (out) {
      out.textContent = JSON.stringify(
        {
          status: data.status,
          ok: data.ok,
          model: data.model,
          latency_ms: data.latency_ms == null ? Math.round(timed.elapsedMs) : data.latency_ms,
          parsed: data.parsed,
          total_tokens: data.usage ? data.usage.total_tokens : undefined,
        },
        null,
        2
      );
    }
    showToast("Wire probe passed.", "ok");
  } catch (error) {
    const body = error.body && error.body.ok === false ? error.body : { error: error.message, status: error.status };
    if (out) out.textContent = JSON.stringify(body, null, 2);
    showToast(`Wire probe failed: ${error.message}`, "err");
  }
}

export function initPolicyModelsView(ctx) {
  const context = ctx || {};
  policyAppliedHook = context.onPolicyApplied || null;
  llmConfigHook = context.onLlmConfig || null;

  const topSelect = byId("policy-select");
  if (topSelect) {
    topSelect.addEventListener("change", () => {
      applyProfile(topSelect.value).catch(() => {});
    });
  }
  const run = byId("copilot-run");
  if (run) run.addEventListener("click", () => runCopilot().catch(() => {}));
  const copilotOpen = byId("copilot-open");
  if (copilotOpen) {
    copilotOpen.addEventListener("click", () => {
      if (context.navigate) context.navigate("policy-models");
      const instruction = byId("copilot-instruction");
      if (instruction) instruction.focus();
    });
  }
  const apply = byId("copilot-apply");
  if (apply) {
    apply.addEventListener("click", () => {
      const wanted = (byId("policy-select") || {}).value || (byId("copilot-base") || {}).value;
      if (wanted) applyProfile(wanted).catch(() => {});
    });
  }
  const save = byId("llm-save");
  if (save) save.addEventListener("click", () => saveModelRouter().catch(() => {}));
  const testWire = byId("llm-test-wire");
  if (testWire) testWire.addEventListener("click", () => runTestWire().catch(() => {}));
  const preset = byId("llm-meta-preset");
  if (preset) {
    preset.addEventListener("click", () => {
      const base = byId("llm-base-url");
      if (base) base.value = "https://api.meta.ai/v1";
      showToast("Meta Model API preset applied to the base URL (save to persist).", "ok");
    });
  }
}
