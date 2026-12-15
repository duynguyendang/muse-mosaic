/* XSS-safe DOM/SVG builders. Backend strings are only ever assigned via
   textContent, never parsed as markup. */

export function byId(id) {
  return document.getElementById(id);
}

function appendChild(parent, child) {
  if (child == null || child === false) return;
  if (Array.isArray(child)) {
    child.forEach((entry) => appendChild(parent, entry));
    return;
  }
  if (typeof child === "string" || typeof child === "number") {
    parent.appendChild(document.createTextNode(String(child)));
    return;
  }
  parent.appendChild(child);
}

export function h(tag, attrs, ...children) {
  const node = document.createElement(tag);
  let kids = children;
  if (attrs != null) {
    if (typeof attrs === "string" || typeof attrs === "number" || Array.isArray(attrs) || attrs instanceof Node) {
      kids = [attrs, ...children];
    } else {
      for (const [key, value] of Object.entries(attrs)) {
        if (value == null || value === false) continue;
        if (key === "class") node.className = String(value);
        else if (key === "text") node.textContent = String(value);
        else if (key === "dataset" && typeof value === "object") Object.assign(node.dataset, value);
        else if (key === "style" && typeof value === "object") Object.assign(node.style, value);
        else if (key.startsWith("on") && typeof value === "function") node.addEventListener(key.slice(2).toLowerCase(), value);
        else if (value === true) node.setAttribute(key, "");
        else node.setAttribute(key, String(value));
      }
    }
  }
  kids.forEach((child) => appendChild(node, child));
  return node;
}

const SVG_NS = "http://www.w3.org/2000/svg";

export function svgEl(tag, attrs, text) {
  const node = document.createElementNS(SVG_NS, tag);
  if (attrs) {
    for (const [key, value] of Object.entries(attrs)) {
      if (value != null) node.setAttribute(key, String(value));
    }
  }
  if (text != null) node.appendChild(document.createTextNode(String(text)));
  return node;
}

export function clear(node) {
  if (!node) return;
  while (node.firstChild) node.removeChild(node.firstChild);
}

export function formatNum(value) {
  if (typeof value !== "number" || !Number.isFinite(value)) return "—";
  return value.toLocaleString("en-US");
}

export function formatMs(value) {
  if (typeof value !== "number" || !Number.isFinite(value)) return "—";
  if (value < 1) return "<1 ms";
  if (value < 10) return `${value.toFixed(1)} ms`;
  return `${Math.round(value)} ms`;
}

export function showToast(message, kind) {
  const root = byId("toast-root");
  if (!root) return;
  const tone =
    kind === "err"
      ? "bg-status-error-surface border-status-error-border text-status-error-deep"
      : kind === "warn"
        ? "bg-status-warning-surface border-status-warning-border text-status-warning-deep"
        : "bg-surface-panel border-status-verified-border text-status-verified-deep";
  const toast = h(
    "div",
    {
      class:
        "toast-enter pointer-events-auto max-w-[min(28rem,calc(100vw-3rem))] break-words px-3.5 py-2.5 rounded-lg border shadow-[0_8px_24px_rgba(15,23,42,0.12)] font-body-sm text-body-sm " +
        tone,
    },
    String(message)
  );
  root.appendChild(toast);
  setTimeout(() => toast.remove(), 5600);
}

export function renderSkeleton(container, count, heightClass) {
  if (!container) return;
  clear(container);
  const rows = count || 3;
  for (let i = 0; i < rows; i += 1) {
    container.appendChild(h("div", { class: `skeleton w-full ${heightClass || "h-16"}` }));
  }
}

export function downloadText(filename, text, type) {
  const blob = new Blob([text], { type: type || "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

export function stamp() {
  return new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
}
