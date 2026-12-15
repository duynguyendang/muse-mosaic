/* Command Center: live KPIs from /datasets/summary (never fabricated),
   the 5-stage pipeline, recent trust activity, and the downstream dispatch
   deck. The OTP/BCBS gate for unattested (Analytical Mesh) profiles and the
   disjoint certified/held cluster buckets carry over from the v0.3 cockpit. */

import { apiFetch, fetchJobs, queryDownstream } from "../core/api.js";
import { byId, clear, downloadText, formatNum, h, showToast, stamp } from "../core/dom.js";
import { getState, setState } from "../core/state.js";

function setText(id, value) {
  const node = byId(id);
  if (node) node.textContent = value;
}

export function isUnattestedPolicy(policy) {
  const data = policy || getState().policy;
  const inv = data ? data.invariants : null;
  return Boolean(inv && inv.has_quarantine_rules === false);
}

export function computeTotals() {
  const state = getState();
  const summary = state.summary || {};
  const live = typeof summary.total_records === "number" && summary.total_records > 0;
  const preview = state.policy && state.policy.metrics ? state.policy.metrics : null;
  const clusters = preview ? preview.clusters_evaluated : live ? summary.total_records : null;
  const goldens = preview ? preview.certified_goldens_count : live ? summary.clean_records : null;
  // Held clusters that still published some attributes: a subset of disputes,
  // never certified, so goldens + disputes (+ denied) always equals clusters.
  const partial = preview ? preview.partial_goldens_count || 0 : 0;
  const disputes = preview
    ? preview.quarantined_clusters_count
    : live
      ? (summary.needs_review || []).length
      : null;
  const stewards = Array.isArray(state.pending) ? state.pending.length : null;
  const goldensPct =
    preview && preview.clusters_evaluated
      ? Math.round((preview.certified_goldens_count / preview.clusters_evaluated) * 1000) / 10
      : live
        ? summary.clean_pct
        : null;
  return {
    live,
    preview: Boolean(preview),
    shards: typeof summary.total_pieces === "number" ? summary.total_pieces : null,
    clusters,
    goldens,
    partial,
    readable: goldens == null ? partial : goldens + partial,
    disputes,
    disputePct: clusters && disputes != null ? Math.round((disputes / clusters) * 1000) / 10 : null,
    goldensPct,
    stewards,
  };
}

function sampleEntity() {
  const summary = getState().summary || {};
  if (Array.isArray(summary.clean_list) && summary.clean_list.length) return summary.clean_list[0];
  if (Array.isArray(summary.needs_review) && summary.needs_review.length) return summary.needs_review[0];
  return null;
}

async function toggleOtpSpecs() {
  const detail = byId("dispatch-otp-detail");
  if (!detail) return;
  if (!detail.classList.contains("hidden")) {
    detail.classList.add("hidden");
    return;
  }
  const sample = sampleEntity();
  if (!sample) {
    showToast("No entity in the ledger yet — send an event from the Live Event Lab first.", "warn");
    return;
  }
  try {
    const answer = await queryDownstream("otp", sample.entity_type, sample.entity_id);
    detail.textContent =
      answer.answer === "golden"
        ? `OTP reads ${answer.field} = ${answer.value}\nDecision ${answer.decision_id}\nPolicy ${answer.policy_version} · Taxonomy ${answer.taxonomy_version}`
        : `No trusted value (${answer.reason})\n${answer.fallback}`;
    detail.classList.remove("hidden");
    showToast("Downstream OTP answer fetched from the ledger.", "ok");
  } catch (error) {
    showToast(`Downstream query failed: ${error.message}`, "err");
  }
}

async function downloadManifest() {
  try {
    const state = getState();
    const manifest = {
      generated_at: new Date().toISOString(),
      source: "muse-mosaic-studio",
      health: state.health,
      dataset_summary: state.summary,
      pending_stewards: { pending: state.pending },
      recent_jobs: state.jobs && state.jobs.jobs ? state.jobs.jobs.slice(0, 5) : [],
    };
    downloadText(`muse-mosaic-audit-manifest-${stamp()}.json`, JSON.stringify(manifest, null, 2));
    showToast("Audit manifest downloaded — health, dataset summary, steward queue, recent jobs.", "ok");
  } catch (error) {
    showToast(`Audit manifest failed: ${error.message}`, "err");
  }
}

async function exportGoldens() {
  try {
    const bundle = { exported_at: new Date().toISOString(), scope: "published", entity_types: {} };
    for (const type of ["user", "product"]) {
      try {
        const payload = await apiFetch(`/export/${type}?format=json&scope=published`);
        const records = payload && Array.isArray(payload.records) ? payload.records : [];
        bundle.entity_types[type] = records
          .map((record) => (record && typeof record.golden === "object" ? record.golden : null))
          .filter((golden) => golden && !Array.isArray(golden));
      } catch (error) {
        bundle.entity_types[type] = { error: error.message };
      }
    }
    downloadText(`muse-mosaic-goldens-${stamp()}.json`, JSON.stringify(bundle, null, 2));
    showToast("Goldens exported — clean golden values only.", "ok");
  } catch (error) {
    showToast(`Export failed: ${error.message}`, "err");
  }
}

function renderRecentActivity() {
  const host = byId("recent-activity");
  if (!host) return;
  clear(host);
  const state = getState();
  const jobs = state.jobs && Array.isArray(state.jobs.jobs) ? state.jobs.jobs : [];
  if (jobs.length) {
    jobs.slice(0, 6).forEach((job) => {
      const row = h("div", { class: "rounded-lg border border-border-subtle bg-surface-muted px-3 py-2 flex flex-wrap items-center gap-2" });
      row.appendChild(h("span", { class: "font-code-sm text-code-sm font-bold text-text-primary break-words" }, String(job.job_id || "job")));
      row.appendChild(h("span", { class: "font-code-sm text-code-sm text-text-muted" }, String(job.status || "—")));
      row.appendChild(h("span", { class: "font-caption-micro text-caption-micro text-text-muted ml-auto" }, String(job.updated_at || job.created_at || "")));
      host.appendChild(row);
    });
    return;
  }
  const held = state.summary && Array.isArray(state.summary.needs_review) ? state.summary.needs_review : [];
  if (held.length) {
    held.slice(0, 6).forEach((record) => {
      const row = h("div", { class: "rounded-lg border border-status-warning-border bg-status-warning-surface/40 px-3 py-2 flex flex-wrap items-center gap-2" });
      row.appendChild(h("span", { class: "font-code-sm text-code-sm font-bold text-text-primary break-words" }, `${record.entity_type}/${record.entity_id}`));
      row.appendChild(h("span", { class: "font-caption-micro text-caption-micro text-text-muted" }, `${(record.issues || []).length} open issue(s)`));
      host.appendChild(row);
    });
    return;
  }
  host.appendChild(h("p", { class: "font-body-sm text-body-sm text-text-muted" }, "No runs recorded yet — send an event from the Live Event Lab."));
}

export function renderOverview() {
  const state = getState();
  const totals = computeTotals();

  setText("kpi-shards", formatNum(totals.shards));
  const systems = state.summary && Array.isArray(state.summary.systems) ? state.summary.systems : [];
  setText("kpi-shards-sub", systems.length ? systems.slice(0, 4).join(" · ") : "awaiting live ledger…");
  setText("kpi-clusters", formatNum(totals.clusters));
  setText("kpi-goldens", formatNum(totals.goldens));
  setText(
    "kpi-goldens-sub",
    totals.goldensPct == null
      ? "—"
      : totals.partial > 0
        ? `${totals.goldensPct}% Zero-Touch · +${formatNum(totals.partial)} partial`
        : `${totals.goldensPct}% Zero-Touch`
  );
  setText("kpi-quarantine", formatNum(totals.disputes));
  setText(
    "kpi-quarantine-sub",
    totals.disputes == null ? "disputed clusters" : `${formatNum(totals.disputes)} clusters held (${totals.disputePct == null ? "—" : `${totals.disputePct}%`})`
  );
  setText("dataset-shards", formatNum(totals.shards));
  setText("dataset-name", totals.live ? "Live ledger" : "—");
  setText("steward-nav-badge", totals.stewards == null ? "—" : String(totals.stewards));

  const offline = Boolean(state.health && state.health.mosaic_api !== "ok");
  const mode = byId("diag-mode");
  if (mode) {
    mode.textContent = offline ? "API UNREACHABLE" : totals.live ? "LIVE LEDGER" : "LIVE · EMPTY LEDGER";
    mode.className =
      "px-2 py-0.5 rounded border font-bold " +
      (offline
        ? "bg-status-error-surface border-status-error-border text-status-error-deep"
        : "bg-status-verified-surface border-status-verified-border text-status-verified-deep");
  }
  const jobs = state.jobs && Array.isArray(state.jobs.jobs) ? state.jobs.jobs : [];
  setText("diag-run", jobs.length ? String(jobs[0].job_id) : "—");

  // Dispatch deck policy guardrail (carried over from v0.3): a profile with
  // no quarantine rules publishes unattested multi-valued output, which must
  // never read as OTP-safe or as a certified BCBS dossier.
  const gated = isUnattestedPolicy();
  const versions = state.policy && state.policy.policy_versions ? state.policy.policy_versions : {};
  setText("dispatch-otp-policy", versions.user || versions.product || "—");
  const otpBadge = byId("dispatch-otp-badge");
  if (otpBadge) {
    otpBadge.textContent = gated
      ? "Gated by Policy (Unattested Mode)"
      : totals.readable > 0
        ? `${formatNum(totals.readable)} Ready`
        : "—";
    otpBadge.title = gated
      ? "Active profile publishes multi-valued, unverified values. OTP delivery requires a single attested value."
      : "";
  }
  setText(
    "dispatch-otp-action",
    gated
      ? "Blocked: no single attested value"
      : totals.disputes > 0
        ? `Bypass ${formatNum(totals.disputes)} Disputed`
        : "No disputed bypasses"
  );
  const bcbsBadge = byId("dispatch-bcbs-badge");
  if (bcbsBadge) {
    bcbsBadge.textContent = gated
      ? "Gated by Policy (Unattested Mode)"
      : totals.goldens > 0
        ? "Certified"
        : "Pending";
  }
  setText("dispatch-bcbs-audit", formatNum(totals.disputes));
  setText("dispatch-graph-badge", totals.goldens > 0 ? "Syncing" : "Idle");

  const liveDot = byId("dispatch-live-dot");
  const liveLabel = byId("dispatch-live-label");
  if (liveDot && liveLabel) {
    liveDot.className = `w-2.5 h-2.5 rounded-full ${offline ? "bg-status-error" : "bg-status-verified animate-pulse"}`;
    liveLabel.textContent = offline ? "Realtime Socket: API Unreachable" : "Realtime Socket: Dispatched";
    liveLabel.className =
      "font-code-sm text-code-sm font-bold uppercase tracking-wider " +
      (offline ? "text-status-error" : "text-status-verified-deep");
  }

  renderRecentActivity();
}

export async function refreshOverviewJobs() {
  try {
    const jobs = await fetchJobs();
    setState({ jobs });
  } catch {
    /* keep the last known jobs; the diag strip already reports reachability */
  }
}

export function initOverviewView(ctx) {
  const context = ctx || {};
  const otp = byId("btn-otp-specs");
  if (otp) otp.addEventListener("click", toggleOtpSpecs);
  // The dispatch deck owns the downloads (the header never duplicates them).
  const bcbs = byId("btn-bcbs-export");
  if (bcbs) bcbs.addEventListener("click", downloadManifest);
  const graphButton = byId("btn-graph-push");
  if (graphButton) graphButton.addEventListener("click", exportGoldens);
  document.querySelectorAll("[data-stage]").forEach((button) => {
    button.addEventListener("click", () => {
      if (context.navigate) context.navigate(button.dataset.stage);
    });
  });
}
