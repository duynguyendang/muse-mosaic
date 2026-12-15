/* Live Event Lab: real POST /ingest/event presets, an editable payload, live
   curl/Python snippet generation, a latency waterfall (incremental match vs
   derivation vs client round trip), and simultaneous OTP / Refund / MCP
   downstream preview cards fed from the same ledger reads. */

import { ingestEventTimed, queryDownstream } from "../core/api.js";
import { byId, clear, formatMs, h, showToast, svgEl } from "../core/dom.js";
import { setState } from "../core/state.js";

function baseEvent(overrides) {
  return Object.assign(
    {
      entity_type: "user",
      entity_id: "P-001",
      source: "sap-like",
      source_id: "sim-event",
      authority_rank: 1,
      event_time: new Date().toISOString(),
      verified: true,
      ttl_seconds: 31536000,
      attributes: { phone: "+84911111111", email: "an@example.com" },
    },
    overrides || {}
  );
}

/* Unique per-click suffix: preset buttons may be clicked repeatedly, and the
   backend idempotency contract (409 on same key + different payload) must
   never trip on a re-click — event_time changes every click, so the key has
   to change with it. Users can still edit the textarea to test 409s manually. */
function uniqueSuffix() {
  return Date.now().toString(36) + Math.random().toString(36).slice(2, 4);
}

/* Entity created by the last clean send; the conflict preset targets it so
   Clean -> Conflict demonstrates ALLOWED -> FIELD_WITHHELD in two clicks. */
let lastCleanEntityId = "P-001";

export const PRESETS = {
  clean: () => {
    const suffix = uniqueSuffix();
    return baseEvent({
      entity_id: lastCleanEntityId,
      source_id: `sim-clean-${suffix}`,
      idempotency_key: `sim-clean-${suffix}`,
      attributes: { phone: "+84911111111", email: "an@example.com" },
    });
  },
  conflict: () => {
    const suffix = uniqueSuffix();
    return baseEvent({
      entity_id: lastCleanEntityId,
      source: "ticket",
      source_id: `sim-conflict-${suffix}`,
      authority_rank: 3,
      verified: false,
      idempotency_key: `sim-conflict-${suffix}`,
      attributes: { phone: "+84922222222" },
    });
  },
  ambiguous: () => {
    const suffix = uniqueSuffix();
    const payload = baseEvent({
      source_id: `sim-ambiguous-${suffix}`,
      idempotency_key: `sim-ambiguous-${suffix}`,
      attributes: { email: "shared@example.com" },
    });
    delete payload.entity_id;
    return payload;
  },
};

let proofOpener = null;

function currentPayloadText() {
  const editor = byId("sim-payload");
  return editor ? editor.value : "";
}

function parsePayload() {
  return JSON.parse(currentPayloadText());
}

function snippetsFor(payload) {
  const origin = window.location.origin;
  const curl = [
    `curl -X POST "${origin}/ingest/event" \\`,
    `  -H 'Content-Type: application/json' \\`,
    `  -d '${JSON.stringify(payload)}'`,
  ].join("\n");
  const python = [
    "import json, urllib.request",
    "",
    `payload = ${JSON.stringify(payload, null, 2)}`,
    `req = urllib.request.Request("${origin}/ingest/event",`,
    "    data=json.dumps(payload).encode(),",
    '    headers={"Content-Type": "application/json"}, method="POST")',
    "print(urllib.request.urlopen(req).read().decode())",
  ].join("\n");
  return { curl, python };
}

function updateSnippets(payload) {
  const snippets = snippetsFor(payload);
  const curlNode = byId("sim-curl");
  const pythonNode = byId("sim-python");
  if (curlNode) curlNode.textContent = snippets.curl;
  if (pythonNode) pythonNode.textContent = snippets.python;
  return snippets;
}

async function copyText(text, label) {
  try {
    await navigator.clipboard.writeText(text);
    showToast(`${label} snippet copied.`, "ok");
  } catch {
    showToast("Clipboard unavailable in this context — select the snippet text instead.", "warn");
  }
}

function renderWaterfall(rows) {
  const host = byId("sim-waterfall");
  if (!host) return;
  clear(host);
  const usable = rows.filter((row) => typeof row.ms === "number" && Number.isFinite(row.ms));
  if (!usable.length) {
    host.appendChild(h("p", { class: "font-body-sm text-body-sm text-text-muted" }, "No timing data."));
    return;
  }
  const max = Math.max(...usable.map((row) => row.ms), 1);
  const width = 640;
  const barHeight = 18;
  const rowHeight = 30;
  const height = usable.length * rowHeight + 8;
  const svg = svgEl("svg", { viewBox: `0 0 ${width} ${height}`, class: "w-full h-auto", role: "img", "aria-label": "Latency waterfall" });
  usable.forEach((row, index) => {
    const y = index * rowHeight + 4;
    const barWidth = Math.max(2, (row.ms / max) * (width - 310));
    svg.appendChild(svgEl("text", { x: 0, y: y + 13, "font-size": 11, fill: "#334155" }, row.label));
    svg.appendChild(svgEl("rect", { x: 170, y, width: barWidth, height: barHeight, rx: 4, fill: row.color || "#2563eb" }));
    svg.appendChild(svgEl("text", { x: 178 + barWidth, y: y + 13, "font-size": 11, fill: "#0f172a" }, formatMs(row.ms)));
  });
  host.appendChild(svg);
}

function renderResult(payload, result, error) {
  const host = byId("sim-result");
  if (!host) return;
  clear(host);
  host.appendChild(h("h2", { class: "font-headline-sm text-headline-sm font-bold text-text-primary mb-space-sm" }, "Ingest Result"));
  if (error) {
    host.appendChild(
      h("p", { class: "font-body-sm text-body-sm text-status-error-deep break-words" }, `HTTP ${error.status || "network"} — ${error.message}`)
    );
    host.appendChild(
      h("p", { class: "font-caption-micro text-caption-micro text-text-muted mt-1" }, "The event was not applied. Ambiguous incremental matches fail closed with 409 by design.")
    );
    return;
  }
  const lines = [
    `verdict: ${result.verdict}`,
    `entity: ${payload.entity_type || "user"}/${result.entity_id}`,
    `decision: ${result.decision_id}`,
    `golden attributes: ${result.golden ? Object.keys(result.golden.attributes || {}).join(", ") || "—" : "none (withheld/escalated)"}`,
    `steward queue: ${(result.steward_queue || []).length} item(s)`,
  ];
  lines.forEach((line) => {
    host.appendChild(h("p", { class: "font-code-sm text-code-sm text-text-body break-words" }, line));
  });
  if (result.decision_id && proofOpener) {
    const button = h(
      "button",
      {
        type: "button",
        class: "mt-space-sm px-3 py-1.5 rounded-lg bg-primary text-on-primary font-code-sm text-code-sm font-semibold hover:bg-primary-container",
        onclick: () =>
          proofOpener({
            entityType: payload.entity_type || "user",
            entityId: result.entity_id,
            decisionId: result.decision_id,
          }),
      },
      "Open proof drawer"
    );
    host.appendChild(button);
  }
}

function renderPreview(id, value) {
  const node = byId(id);
  if (node) node.textContent = typeof value === "string" ? value : JSON.stringify(value, null, 2);
}

async function downstreamPreviews(payload, entityId) {
  const entityType = payload.entity_type || "user";
  const settled = await Promise.allSettled([
    queryDownstream("otp", entityType, entityId),
    queryDownstream("refund", entityType, entityId),
  ]);
  const otp = settled[0].status === "fulfilled" ? settled[0].value : { answer: "no_trusted_value", error: settled[0].reason.message };
  const refund = settled[1].status === "fulfilled" ? settled[1].value : { answer: "no_trusted_value", error: settled[1].reason.message };
  renderPreview("sim-otp", otp);
  renderPreview("sim-refund", refund);
  renderPreview("sim-mcp", {
    tool: "get_verified_golden",
    arguments: { entity_type: entityType, entity_id: entityId, field: "phone" },
    result: otp,
    note: "Preview of the read-only MCP trust gate over the same ledger.",
  });
}

export async function runSimulation() {
  let payload;
  try {
    payload = parsePayload();
  } catch (error) {
    showToast(`Payload is not valid JSON: ${error.message}`, "err");
    return;
  }
  updateSnippets(payload);
  const resultHost = byId("sim-result");
  if (resultHost) {
    clear(resultHost);
    resultHost.appendChild(h("p", { class: "font-body-sm text-body-sm text-text-muted" }, "Sending event…"));
  }
  try {
    const timed = await ingestEventTimed(payload);
    const data = timed.data;
    const matchMs = data.incremental_match ? data.incremental_match.latency_ms : null;
    const totalMs = typeof data.total_latency_ms === "number" ? data.total_latency_ms : timed.elapsedMs;
    const deriveMs = matchMs == null ? null : Math.max(0, totalMs - matchMs);
    renderWaterfall([
      { label: "Incremental match", ms: matchMs, color: "#7c3aed" },
      { label: "Derive + publish", ms: deriveMs, color: "#059669" },
      { label: "Client round trip", ms: timed.elapsedMs, color: "#2563eb" },
    ]);
    renderResult(payload, data, null);
    if (payload.entity_id || data.entity_id) {
      lastCleanEntityId = payload.entity_id || data.entity_id;
    }
    setState({ simResult: data });
    await downstreamPreviews(payload, data.entity_id);
    showToast(`Event applied — verdict ${data.verdict}.`, data.verdict === "published" ? "ok" : "warn");
  } catch (error) {
    renderWaterfall([{ label: "Request (failed)", ms: error.elapsedMs || 0, color: "#dc2626" }]);
    renderResult(payload, null, error);
    renderPreview("sim-otp", { answer: "no_trusted_value", error: error.message });
    renderPreview("sim-refund", { answer: "no_trusted_value", error: error.message });
    renderPreview("sim-mcp", {
      tool: "get_verified_golden",
      arguments: { entity_type: payload.entity_type || "user", entity_id: payload.entity_id || "(unresolved)" },
      result: { answer: "no_trusted_value", error: error.message },
    });
    showToast(`Ingest failed: ${error.message}`, "err");
  }
}

export async function runPreset(name) {
  const payload = (PRESETS[name] || PRESETS.clean)();
  if (name === "clean" && payload.entity_id) lastCleanEntityId = payload.entity_id;
  const editor = byId("sim-payload");
  if (editor) editor.value = JSON.stringify(payload, null, 2);
  updateSnippets(payload);
  await runSimulation();
}

export function initSimulatorView(ctx) {
  proofOpener = (ctx && ctx.openProof) || null;
  const bind = (id, preset) => {
    const button = byId(id);
    if (button) button.addEventListener("click", () => runPreset(preset).catch(() => {}));
  };
  bind("preset-clean", "clean");
  bind("preset-conflict", "conflict");
  bind("preset-ambiguous", "ambiguous");
  const run = byId("sim-run");
  if (run) run.addEventListener("click", () => runSimulation().catch(() => {}));
  const copyCurl = byId("sim-copy-curl");
  if (copyCurl) {
    copyCurl.addEventListener("click", async () => {
      try {
        copyText(updateSnippets(parsePayload()).curl, "curl");
      } catch (error) {
        showToast(`Fix the payload first: ${error.message}`, "err");
      }
    });
  }
  const copyPython = byId("sim-copy-python");
  if (copyPython) {
    copyPython.addEventListener("click", async () => {
      try {
        copyText(updateSnippets(parsePayload()).python, "Python");
      } catch (error) {
        showToast(`Fix the payload first: ${error.message}`, "err");
      }
    });
  }
  const editor = byId("sim-payload");
  if (editor && !editor.value) {
    editor.value = JSON.stringify(PRESETS.clean(), null, 2);
    updateSnippets(parsePayload());
  }
}
