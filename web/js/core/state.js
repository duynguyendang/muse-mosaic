/* Reactive UI store + persistence for benign preferences ONLY:
   theme, sidebarCollapsed and activeView ever reach browser storage. */

const PREF_KEY = "mosaic.studio.ui.v1";

export const store = {
  data: {
    theme: "light",
    sidebarCollapsed: false,
    activeView: "overview",
    summary: null,
    health: null,
    jobs: null,
    pending: [],
    aiResolved: [],
    drafts: [],
    autonomy: null,
    policy: null,
    policyCatalog: null,
    llmConfig: null,
    stewardTab: "pending",
    stewardIndex: 0,
    selectedStewardId: null,
    selectedDraftId: null,
    explorer: null,
    simResult: null,
  },
  listeners: new Set(),
};

export function getState() {
  return store.data;
}

export function subscribe(listener) {
  store.listeners.add(listener);
  return () => store.listeners.delete(listener);
}

export function setState(patch) {
  Object.assign(store.data, patch);
  for (const listener of [...store.listeners]) {
    try {
      listener(store.data);
    } catch {
      /* a broken view must not break the store */
    }
  }
  return store.data;
}

export function loadUiPrefs() {
  const defaults = { theme: "light", sidebarCollapsed: false, activeView: "overview" };
  try {
    const raw = localStorage.getItem(PREF_KEY);
    if (!raw) return defaults;
    const parsed = JSON.parse(raw);
    return {
      theme: parsed.theme === "dark" ? "dark" : "light",
      sidebarCollapsed: parsed.sidebarCollapsed === true,
      activeView: typeof parsed.activeView === "string" ? parsed.activeView : "overview",
    };
  } catch {
    return defaults;
  }
}

export function persistUiPrefs() {
  const { theme, sidebarCollapsed, activeView } = store.data;
  try {
    localStorage.setItem(PREF_KEY, JSON.stringify({ theme, sidebarCollapsed, activeView }));
  } catch {
    /* storage may be unavailable (private mode); prefs are best-effort */
  }
}
