/* Global keyboard manager: Cmd/Ctrl+K command palette, Escape layering, and
   Steward triage keys (J/K/A/R/E) that never fire while typing in a field. */

import { byId, clear, h } from "./dom.js";

let paletteContext = null;
let paletteVisibleItems = [];
let paletteIndex = 0;
let paletteLastFocus = null;

function paletteElement() {
  return byId("cmd-palette");
}

export function isCommandPaletteOpen() {
  const palette = paletteElement();
  return Boolean(palette && !palette.classList.contains("hidden"));
}

function runPaletteItem(item) {
  if (!item) return;
  closeCommandPalette();
  item.run();
}

function renderPalette(query) {
  const list = byId("cmd-palette-list");
  if (!list || !paletteContext) return;
  const needle = String(query || "").toLowerCase();
  paletteVisibleItems = paletteContext
    .items()
    .filter((item) => item.label.toLowerCase().includes(needle));
  paletteIndex = Math.min(paletteIndex, Math.max(0, paletteVisibleItems.length - 1));
  clear(list);
  if (!paletteVisibleItems.length) {
    list.appendChild(h("p", { class: "font-body-sm text-body-sm text-text-muted px-2 py-1" }, "No matching command."));
    return;
  }
  paletteVisibleItems.forEach((item, index) => {
    const active = index === paletteIndex;
    list.appendChild(
      h(
        "button",
        {
          type: "button",
          role: "option",
          "aria-selected": active ? "true" : "false",
          "data-cmd-index": String(index),
          class:
            "text-left px-3 py-2 rounded-lg font-body-sm text-body-sm " +
            (active ? "bg-primary text-on-primary font-semibold" : "text-text-body hover:bg-surface-muted"),
        },
        item.label
      )
    );
  });
}

export function openCommandPalette() {
  const palette = paletteElement();
  const input = byId("cmd-palette-input");
  if (!palette || !input) return;
  paletteLastFocus = document.activeElement;
  palette.classList.remove("hidden");
  paletteIndex = 0;
  input.value = "";
  renderPalette("");
  input.focus();
  input.select();
}

export function closeCommandPalette() {
  const palette = paletteElement();
  if (!palette) return;
  palette.classList.add("hidden");
  if (paletteLastFocus && typeof paletteLastFocus.focus === "function") {
    paletteLastFocus.focus();
  }
}

export function initCommandPalette(context) {
  paletteContext = context;
  const openButton = byId("cmdk-open");
  if (openButton) openButton.addEventListener("click", openCommandPalette);
  const closeButton = byId("cmd-palette-close");
  if (closeButton) closeButton.addEventListener("click", closeCommandPalette);
  const palette = paletteElement();
  if (palette) {
    palette.addEventListener("click", (event) => {
      if (event.target === palette) closeCommandPalette();
    });
  }
  const input = byId("cmd-palette-input");
  const list = byId("cmd-palette-list");
  if (input) {
    input.addEventListener("input", () => {
      paletteIndex = 0;
      renderPalette(input.value);
    });
    input.addEventListener("keydown", (event) => {
      if (event.key === "ArrowDown") {
        event.preventDefault();
        paletteIndex = Math.min(paletteIndex + 1, paletteVisibleItems.length - 1);
        renderPalette(input.value);
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        paletteIndex = Math.max(paletteIndex - 1, 0);
        renderPalette(input.value);
      } else if (event.key === "Enter") {
        event.preventDefault();
        runPaletteItem(paletteVisibleItems[paletteIndex]);
      } else if (event.key === "Tab") {
        event.preventDefault();
        const closeButtonEl = byId("cmd-palette-close");
        if (document.activeElement === closeButtonEl) input.focus();
        else if (closeButtonEl) closeButtonEl.focus();
      }
    });
  }
  if (list) {
    list.addEventListener("click", (event) => {
      const button = event.target.closest("[data-cmd-index]");
      if (!button) return;
      runPaletteItem(paletteVisibleItems[Number(button.dataset.cmdIndex)]);
    });
  }
}

function isTypingTarget(event) {
  const target = event.target;
  if (!target) return false;
  const tag = target.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || target.isContentEditable === true;
}

export function registerShortcuts(handlers) {
  const safeHandlers = handlers || {};
  document.addEventListener("keydown", (event) => {
    const modK = (event.metaKey || event.ctrlKey) && String(event.key).toLowerCase() === "k";
    if (modK) {
      event.preventDefault();
      if (isCommandPaletteOpen()) closeCommandPalette();
      else openCommandPalette();
      return;
    }
    if (event.key === "Escape") {
      if (isCommandPaletteOpen()) {
        closeCommandPalette();
        return;
      }
      if (safeHandlers.onEscape) safeHandlers.onEscape();
      return;
    }
    if (event.repeat || event.metaKey || event.ctrlKey || event.altKey) return;
    if (isTypingTarget(event)) return;
    const key = String(event.key).toLowerCase();
    if (key === "j" || key === "k" || key === "a" || key === "r" || key === "e") {
      if (safeHandlers.onStewardKey && safeHandlers.onStewardKey(key)) {
        event.preventDefault();
      }
    }
  });
}
