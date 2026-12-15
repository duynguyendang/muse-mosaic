/* Centralized fetch client for mosaic-api. Every call is timed; failures
   throw an Error carrying .status, .body and .elapsedMs so views can render
   structured backend payloads (e.g. the ambiguous-match 409 detail). */

const API_BASE = (window.MOSAIC_API_BASE || "").replace(/\/+$/, "");

function errorMessage(status, data) {
  const detail = data && data.detail;
  if (typeof detail === "string") return detail;
  if (detail && typeof detail.message === "string") return detail.message;
  if (data && typeof data.error === "string") return data.error;
  return `HTTP ${status}`;
}

async function request(path, options) {
  const opts = options || {};
  const started = performance.now();
  const headers = Object.assign({}, opts.headers || {});
  const token = window.MOSAIC_API_TOKEN || "";
  if (token && !headers.Authorization) headers.Authorization = `Bearer ${token}`;
  let response;
  try {
    response = await fetch(API_BASE + path, Object.assign({}, opts, { headers }));
  } catch (cause) {
    const err = new Error(`mosaic-api unreachable: ${cause && cause.message ? cause.message : cause}`);
    err.status = 0;
    err.body = null;
    err.elapsedMs = performance.now() - started;
    throw err;
  }
  const data = await response.json().catch(() => ({}));
  const elapsedMs = performance.now() - started;
  if (!response.ok) {
    const err = new Error(errorMessage(response.status, data));
    err.status = response.status;
    err.body = data;
    err.elapsedMs = elapsedMs;
    throw err;
  }
  return { data, elapsedMs, status: response.status };
}

export async function apiFetch(path, options) {
  return (await request(path, options)).data;
}

export async function apiFetchTimed(path, options) {
  return request(path, options);
}

function postJson(body) {
  return {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  };
}

export function fetchSummary() {
  return apiFetch("/datasets/summary");
}

export function fetchHealth() {
  return apiFetch("/health");
}

export function fetchJobs() {
  return apiFetch("/jobs?limit=20");
}

export function fetchPolicies() {
  return apiFetch("/api/v1/pipeline/policies");
}

export function applyPolicy(policyId) {
  return apiFetch("/api/v1/pipeline/apply-policy", postJson({ policy_id: policyId }));
}

export function copilotDraft(instruction, baseProfile) {
  return apiFetch("/api/v1/pipeline/copilot/draft", postJson({ instruction, base_profile: baseProfile }));
}

export function getLlmConfig() {
  return apiFetch("/api/v1/llm/config");
}

export function updateLlmConfig(body) {
  return apiFetch("/api/v1/llm/config", postJson(body));
}

export function testLlmConfig() {
  return apiFetchTimed("/api/v1/llm/test", postJson({}));
}

export function ingestEvent(payload) {
  return apiFetch("/ingest/event", postJson(payload));
}

export function ingestEventTimed(payload) {
  return apiFetchTimed("/ingest/event", postJson(payload));
}

export function queryDownstream(agent, entityType, entityId, field) {
  const params = new URLSearchParams({ entity_type: entityType, entity_id: entityId });
  if (field) params.set("field", field);
  return apiFetch(`/downstream/${encodeURIComponent(agent)}?${params.toString()}`);
}

export function fetchExplain(decisionId) {
  return apiFetch(`/explain/${encodeURIComponent(decisionId)}`);
}

export function fetchGraph(entityType, entityId) {
  return apiFetch(`/graph/${encodeURIComponent(entityType)}/${encodeURIComponent(entityId)}`);
}

export function fetchGolden(entityType, entityId) {
  return apiFetch(`/golden/${encodeURIComponent(entityType)}/${encodeURIComponent(entityId)}`);
}

export function fetchGoldenHistory(entityType, entityId) {
  return apiFetch(`/golden/${encodeURIComponent(entityType)}/${encodeURIComponent(entityId)}/history`);
}

export function fetchEntities() {
  return apiFetch("/entities");
}

export function fetchDatasetCatalog() {
  return apiFetch("/datasets/catalog");
}

export function fetchDatasetPayload(datasetId) {
  return apiFetch(`/datasets/${encodeURIComponent(datasetId)}`);
}

export function uploadDatasetFile(formData) {
  return apiFetch("/upload", { method: "POST", body: formData });
}

export function runBatchBuild(payload) {
  return apiFetch("/build", postJson(payload));
}

export function fetchStewardPending(query) {
  return apiFetch(`/steward/pending${query ? `?${query}` : ""}`);
}

export function stewardAction(action, stewardId, payload) {
  const path = `/steward/${encodeURIComponent(stewardId)}/${encodeURIComponent(action)}`;
  return apiFetch(path, payload === undefined ? { method: "POST" } : postJson(payload));
}

export function fetchAutonomyStatus() {
  return apiFetch("/api/v1/autonomy/status");
}

export function fetchInductionDrafts() {
  return apiFetch("/api/v1/induction/drafts");
}

export function runInduction() {
  return apiFetch("/api/v1/induction/run", postJson({}));
}

export function promoteInduction(draftId, by) {
  return apiFetch(`/api/v1/induction/${encodeURIComponent(draftId)}/promote`, postJson({ by }));
}

export function fetchMuseImpact() {
  return apiFetch("/muse/impact");
}
