/* Dataset & Batch Build modal (#source-modal): pick a bundled dataset from
   GET /datasets/catalog (+ GET /datasets/{id}) or upload custom fragments
   (POST /upload, grouped into build documents), then run POST /build and
   refresh the store (summary, jobs, pending stewards) so every view reflects
   the new ledger state. Native <dialog>: Escape cancels, focus returns to
   the #dataset-pill trigger. */

import {
  fetchDatasetCatalog,
  fetchDatasetPayload,
  fetchEntities,
  fetchJobs,
  fetchStewardPending,
  fetchSummary,
  runBatchBuild,
  uploadDatasetFile,
} from "../core/api.js";
import { byId, clear, formatNum, h, showToast } from "../core/dom.js";
import { setState } from "../core/state.js";

let lastFocus = null;
let pendingDocuments = null;
let pendingLabel = "";
let buildHook = null;

function setStatus(text) {
  const node = byId("dataset-modal-status");
  if (node) node.textContent = text;
}

function setSelectedInfo(text) {
  const node = byId("dataset-selected-info");
  if (node) node.textContent = text;
}

function documentsFromPayload(payload) {
  if (Array.isArray(payload)) return payload;
  if (payload && Array.isArray(payload.documents)) return payload.documents;
  return [];
}

function normalizeEntityType(raw) {
  const value = String(raw || "user");
  if (value === "product" || value.startsWith("product")) return "product";
  return "user";
}

function documentsFromFragments(fragments, entityHint) {
  const grouped = new Map();
  (fragments || []).forEach((fragment) => {
    if (!fragment || typeof fragment !== "object") return;
    const entityType = normalizeEntityType(fragment.entity_type || entityHint);
    const source = String(fragment.source || "upload");
    const sourceId = String(fragment.source_id || "uploaded");
    const attribute = String(fragment.attribute || "");
    if (!attribute) return;
    const key = `${entityType}|${source}|${sourceId}`;
    if (!grouped.has(key)) {
      grouped.set(key, {
        document_id: sourceId,
        entity_type: entityType,
        source,
        synthetic: false,
        fields: {},
      });
    }
    grouped.get(key).fields[attribute] = {
      value: String(fragment.value == null ? "" : fragment.value),
      authority_rank: fragment.authority_rank == null ? 3 : fragment.authority_rank,
      event_time: String(fragment.event_time || new Date().toISOString()),
      verified: fragment.verified === true,
      ttl_seconds: fragment.ttl_seconds == null ? 3600 : fragment.ttl_seconds,
    };
  });
  return [...grouped.values()].filter((doc) => Object.keys(doc.fields).length > 0);
}

async function refreshAfterBuild() {
  const results = await Promise.allSettled([
    fetchSummary(),
    fetchJobs(),
    fetchStewardPending(),
    fetchStewardPending("status=ai_resolved&tier=ai"),
    fetchEntities(),
  ]);
  const patch = {};
  if (results[0].status === "fulfilled") patch.summary = results[0].value;
  if (results[1].status === "fulfilled") patch.jobs = results[1].value;
  if (results[2].status === "fulfilled") patch.pending = results[2].value.pending || [];
  if (results[3].status === "fulfilled") patch.aiResolved = results[3].value.pending || [];
  if (results[4].status === "fulfilled") patch.entities = results[4].value.entities || [];
  setState(patch);
  if (buildHook) buildHook();
}

function renderCatalog(datasets) {
  const host = byId("dataset-catalog-list");
  if (!host) return;
  clear(host);
  if (!datasets.length) {
    host.appendChild(
      h("p", { class: "font-body-sm text-body-sm text-text-muted" }, "No bundled datasets available on this server.")
    );
    return;
  }
  datasets.forEach((entry) => {
    const button = h(
      "button",
      {
        type: "button",
        class: "text-left rounded-lg border border-border-subtle bg-surface-muted hover:border-primary/60 px-3 py-2",
        onclick: () => selectCatalogEntry(entry),
      },
      h("span", { class: "block font-label-lg text-label-lg font-semibold text-text-primary" }, String(entry.name || entry.dataset_id)),
      h(
        "span",
        { class: "block font-caption-micro text-caption-micro text-text-muted mt-0.5" },
        `${formatNum(entry.document_count) || "—"} documents · ${(entry.sources || []).join(", ") || "—"}`
      )
    );
    host.appendChild(button);
  });
}

async function loadCatalog() {
  const host = byId("dataset-catalog-list");
  if (host) {
    clear(host);
    host.appendChild(h("div", { class: "skeleton h-14 w-full" }));
  }
  try {
    const catalog = await fetchDatasetCatalog();
    renderCatalog(Array.isArray(catalog.datasets) ? catalog.datasets : []);
  } catch (error) {
    if (host) {
      clear(host);
      host.appendChild(
        h("p", { class: "font-body-sm text-body-sm text-status-error-deep break-words" }, `Catalog unavailable: ${error.message}`)
      );
    }
  }
}

async function selectCatalogEntry(entry) {
  setStatus(`Loading ${entry.name || entry.dataset_id}…`);
  try {
    const payload = await fetchDatasetPayload(entry.dataset_id);
    pendingDocuments = documentsFromPayload(payload);
    pendingLabel = String(entry.name || entry.dataset_id);
    setSelectedInfo(`${pendingLabel}: ${formatNum(pendingDocuments.length)} documents ready.`);
    setStatus("Ready — press Run Batch Build.");
  } catch (error) {
    showToast(`Dataset load failed: ${error.message}`, "err");
    setStatus(`Load failed: ${error.message}`);
  }
}

async function handleUploadFile(event) {
  const input = event.target;
  const file = input && input.files && input.files[0] ? input.files[0] : null;
  if (!file) return;
  setStatus(`Uploading ${file.name}…`);
  try {
    const formData = new FormData();
    formData.append("file", file);
    const result = await uploadDatasetFile(formData);
    const fragments = Array.isArray(result.fragments) ? result.fragments : [];
    pendingDocuments = documentsFromFragments(fragments, result.detected_entity_type);
    pendingLabel = file.name;
    setSelectedInfo(
      `${file.name}: ${formatNum(fragments.length)} fragments parsed (${formatNum((result.fragments_rejected || []).length)} rejected) → ${formatNum(pendingDocuments.length)} documents.`
    );
    setStatus("Ready — press Run Batch Build.");
  } catch (error) {
    showToast(`Upload failed: ${error.message}`, "err");
    setStatus(`Upload failed: ${error.message}`);
  }
}

async function runBuild() {
  if (!pendingDocuments || !pendingDocuments.length) {
    showToast("Select a bundled dataset or upload a file first.", "warn");
    return;
  }
  const runButton = byId("dataset-run-build");
  if (runButton) runButton.disabled = true;
  setStatus(`Building ${pendingLabel} (${formatNum(pendingDocuments.length)} documents)…`);
  const suffix = Date.now().toString(36);
  const started = performance.now();
  try {
    const result = await runBatchBuild({
      work_id: `work-dataset-${suffix}`,
      idempotency_key: `dataset-build-${suffix}`,
      dataset: { documents: pendingDocuments },
    });
    const elapsed = Math.round(performance.now() - started);
    const goldens = Array.isArray(result.goldens) ? result.goldens.length : 0;
    showToast(`Batch build done — verdict ${result.verdict}, ${formatNum(goldens)} goldens (${formatNum(elapsed)} ms).`, "ok");
    setStatus(`Build complete: verdict ${result.verdict}.`);
    await refreshAfterBuild();
    closeDatasetModal();
  } catch (error) {
    showToast(`Batch build failed: ${error.message}`, "err");
    setStatus(`Build failed: ${error.message}`);
  } finally {
    if (runButton) runButton.disabled = false;
  }
}

export function openDatasetModal() {
  const dialog = byId("source-modal");
  if (!dialog) return;
  lastFocus = document.activeElement;
  if (typeof dialog.showModal === "function") {
    if (!dialog.open) dialog.showModal();
  } else {
    dialog.setAttribute("open", "");
  }
  loadCatalog().catch(() => {});
  const closeButton = byId("dataset-modal-close");
  if (closeButton) closeButton.focus();
}

export function closeDatasetModal() {
  const dialog = byId("source-modal");
  if (!dialog) return;
  if (typeof dialog.close === "function") {
    if (dialog.open) dialog.close();
  } else {
    dialog.removeAttribute("open");
  }
}

export function initDatasetModal(ctx) {
  buildHook = (ctx && ctx.onBuildDone) || null;
  const dialog = byId("source-modal");
  if (dialog) {
    dialog.addEventListener("close", () => {
      if (lastFocus && typeof lastFocus.focus === "function") lastFocus.focus();
    });
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) closeDatasetModal();
    });
  }
  const closeButton = byId("dataset-modal-close");
  if (closeButton) closeButton.addEventListener("click", closeDatasetModal);
  const doneButton = byId("dataset-modal-done");
  if (doneButton) doneButton.addEventListener("click", closeDatasetModal);
  const runButton = byId("dataset-run-build");
  if (runButton) runButton.addEventListener("click", () => runBuild().catch(() => {}));
  const uploadInput = byId("dataset-upload-input");
  if (uploadInput) uploadInput.addEventListener("change", (event) => handleUploadFile(event).catch(() => {}));
}
