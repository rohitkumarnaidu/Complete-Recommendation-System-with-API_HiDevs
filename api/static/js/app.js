/* SkillForge workspace controller: state, routing, API orchestration and interactions. */

import { icon, logoMark } from "./icons.js";
import { ApiError, createApi } from "./api.js";
import {
  API_ENDPOINTS,
  API_ENDPOINT_MAP,
  CATEGORIES,
  INTERACTION_META,
  categoryMeta,
  esc,
  formatMs,
  formatUptime,
  initials,
  skillLabel,
  slugify,
  titleCase,
} from "./domain.js";
import {
  consoleCopyText,
  consoleDescription,
  consoleRequestUrl,
  discoverView,
  drawerMarkup,
  experimentsView,
  learnerOptionsMarkup,
  libraryGridMarkup,
  librarySummaryMarkup,
  libraryView,
  metricsSectionMarkup,
  metricsSnapshotLabel,
  onboardingMarkup,
  parseConsoleBody,
  playgroundView,
  skillGraphMarkup,
  skillPanelMarkup,
  skillsView,
} from "./views.js";

/* ---------------------------------------------------------------- constants */

const CONFIG = JSON.parse(document.getElementById("app-config")?.textContent || "{}");
const STORAGE = {
  key: "skillforge.apiKey",
  theme: "skillforge.theme",
  user: "skillforge.activeUser",
};
const DISCOVER_K = 6;
const VIEWS = ["discover", "library", "skills", "experiments", "playground"];
const NAV_META = {
  discover: { label: "Discover", icon: "compass" },
  library: { label: "Library", icon: "library" },
  skills: { label: "Skill map", icon: "network" },
  experiments: { label: "Experiments", icon: "flask" },
  playground: { label: "API console", icon: "terminal" },
};
const EMPTY_ERRORS = () => ({ discover: null, experiments: null, evaluation: null, metrics: null });

/* ------------------------------------------------------------- tiny helpers */

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

function readStore(key) {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeStore(key, value) {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    /* Storage may be disabled; the session still works in memory. */
  }
}

function truncate(value, length = 48) {
  const text = String(value ?? "");
  return text.length > length ? `${text.slice(0, length - 1)}…` : text;
}

function shortId(value) {
  const text = String(value || "");
  if (!text) return "—";
  return text.length > 12 ? `${text.slice(0, 12)}…` : text;
}

function friendlyMessage(error) {
  if (error instanceof ApiError) {
    if (error.status === 401) {
      return "Your API key was rejected. Open connection settings and enter a valid key.";
    }
    return error.message;
  }
  return error?.message || "The request could not be completed.";
}

function emptyOnboardingData() {
  return {
    name: "",
    email: "",
    emailTouched: false,
    desired_role: "",
    experience_level: "beginner",
    preferred_categories: [],
    desired_skills: [],
  };
}

/* -------------------------------------------------------------------- state */

const state = {
  config: CONFIG,
  apiKey: "",
  activeUserId: null,
  theme: "light",
  route: { view: "discover", param: null, query: "" },
  flags: {
    bootLoading: true,
    discoverLoading: true,
    discoverUserId: null,
    graphLoading: true,
    experimentsLoading: true,
    evaluationLoading: true,
    metricsLoading: true,
  },
  bootError: null,
  itemsError: null,
  errors: EMPTY_ERRORS(),
  graphError: null,
  health: null,
  healthError: null,
  healthMeta: null,
  users: [],
  usersTotal: 0,
  profile: null,
  recs: null,
  items: [],
  itemsStats: null,
  graph: null,
  experiments: null,
  evaluation: null,
  metrics: null,
  feedbackLog: {},
  feedbackPending: null,
  library: { q: "", category: "All", difficulty: "All", sort: "rating" },
  skills: { selected: "machine-learning", query: "", prereqOnly: false },
  path: { slug: null, loading: false, data: null, error: null },
  experimentAssignment: null,
  console: null,
  drawer: { item: null, similar: null, similarLoading: false, similarError: null, opener: null },
  onboarding: {
    open: false,
    step: 1,
    data: emptyOnboardingData(),
    error: null,
    submitting: false,
    opener: null,
  },
  popover: null,
  learnerQuery: "",
  command: { open: false, query: "", items: [], selected: 0, opener: null },
  toastSeq: 0,
  sidebarOpen: false,
};

const api = createApi({ base: "", getKey: () => state.apiKey });

/* ------------------------------------------------------------------- theme */

function applyTheme(theme) {
  state.theme = theme === "dark" ? "dark" : "light";
  document.documentElement.dataset.theme = state.theme;
  const meta = $('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", state.theme === "dark" ? "#121310" : "#F7F4EE");
  const toggle = $("#themeToggle");
  if (toggle) {
    toggle.innerHTML = icon(state.theme === "dark" ? "sun" : "moon", 18);
    const label = state.theme === "dark" ? "Switch to light theme" : "Switch to dark theme";
    toggle.setAttribute("aria-label", label);
    toggle.setAttribute("title", label);
  }
  $$("[data-theme-choice]").forEach((button) => {
    button.classList.toggle("is-active", button.dataset.themeChoice === state.theme);
  });
}

function setTheme(theme) {
  applyTheme(theme);
  writeStore(STORAGE.theme, state.theme);
}

/* ------------------------------------------------------------- static init */

function initStatic() {
  const brandMark = $("#brandMark");
  if (brandMark) brandMark.innerHTML = logoMark(34);
  $$("[data-icon]").forEach((element) => {
    const size = Number(element.dataset.iconSize) || 18;
    element.innerHTML = icon(element.dataset.icon, size);
  });
  const mac = /Mac|iPhone|iPad|iPod/i.test(navigator.platform || navigator.userAgent || "");
  const kbd = $("#searchKbd");
  if (kbd) kbd.textContent = mac ? "⌘K" : "Ctrl K";
  const cmdFootKeys = $$(".command-foot kbd");
  cmdFootKeys.forEach((key) => {
    if (key.textContent === "↑" || key.textContent === "↓" || key.textContent === "↵" || key.textContent === "esc") return;
  });
}

/* ------------------------------------------------------------------ health */

function updateHealthCard() {
  const dot = $("#statusDot");
  const title = $("#statusTitle");
  const version = $("#statusVersion");
  const meta = $("#statusMeta");
  const card = $("#statusCard");
  if (!dot || !title || !version || !meta || !card) return;
  dot.className = "status-dot";
  if (state.health) {
    const h = state.health;
    dot.classList.add(h.status === "healthy" && h.database === "connected" ? "is-ok" : "is-warn");
    title.textContent = h.status === "healthy" ? "API healthy" : "API degraded";
    version.textContent = `v${h.version || CONFIG.version || "1.0.0"}`;
    const serverMs =
      state.healthMeta?.serverMs != null && Number.isFinite(Number(state.healthMeta.serverMs))
        ? Number(state.healthMeta.serverMs)
        : state.healthMeta?.processMs != null && Number.isFinite(Number(state.healthMeta.processMs))
          ? Number(state.healthMeta.processMs)
          : null;
    const roundTripMs =
      state.healthMeta?.ms != null && Number.isFinite(Number(state.healthMeta.ms))
        ? Number(state.healthMeta.ms)
        : null;
    const timing = [
      serverMs != null ? `server ${formatMs(serverMs)}` : null,
      roundTripMs != null ? `round-trip ${formatMs(roundTripMs, 0)}` : null,
    ]
      .filter(Boolean)
      .join(" · ");
    meta.textContent = `${titleCase(h.database || "unknown")} · up ${formatUptime(h.uptime_seconds)}${timing ? ` · ${timing}` : ""}`;
    card.title = timing
      ? `Server processing vs browser round-trip (${timing}). Open the health endpoint in the API console.`
      : "Open the health endpoint in the API console";
  } else {
    dot.classList.add("is-bad");
    title.textContent = "API unreachable";
    version.textContent = "";
    meta.textContent = state.healthError ? truncate(state.healthError.message, 64) : "Check that the server is running";
    card.title = state.healthError?.message || "API unreachable";
  }
}

async function loadHealth() {
  try {
    const { data, meta } = await api.request("/health", { auth: false, timeoutMs: 8000 });
    state.health = data;
    state.healthError = null;
    state.healthMeta = meta;
  } catch (error) {
    state.health = null;
    state.healthError = error;
  }
  updateHealthCard();
}

/* ------------------------------------------------------------------ toasts */

function dismissToast(element) {
  if (!element || !element.isConnected) return;
  element.classList.add("is-leaving");
  window.setTimeout(() => element.remove(), 190);
}

function toast(type, title, message = "", timeout = 4600) {
  const region = $("#toastRegion");
  if (!region) return;
  while (region.children.length >= 4) region.firstElementChild?.remove();
  const el = document.createElement("div");
  el.className = `toast is-${type}`;
  el.setAttribute("role", type === "error" ? "alert" : "status");
  const iconName = type === "success" ? "circleCheck" : type === "error" ? "alertTriangle" : "info";
  el.innerHTML = `
    <span class="toast-icon">${icon(iconName, 15)}</span>
    <span class="toast-copy">
      <span class="toast-title">${esc(title)}</span>
      ${message ? `<span class="toast-msg">${esc(message)}</span>` : ""}
    </span>
    <button class="toast-close" type="button" data-action="dismiss-toast" aria-label="Dismiss notification">${icon("x", 14)}</button>`;
  region.appendChild(el);
  if (timeout > 0) {
    const id = ++state.toastSeq;
    window.setTimeout(() => {
      if (id <= state.toastSeq) dismissToast(el);
    }, timeout);
  }
}

/* ----------------------------------------------------------- chrome & shell */

function updateChrome() {
  const route = state.route;
  const meta = NAV_META[route.view] || NAV_META.discover;
  $$(".nav-item").forEach((link) => {
    const active = link.dataset.nav === route.view;
    link.classList.toggle("is-active", active);
    if (active) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  const crumb = $("#crumbCurrent");
  if (crumb) {
    let label = meta.label;
    if (route.view === "skills") {
      const node = (state.graph?.nodes || []).find((item) => item.slug === state.skills.selected);
      if (node) label = `${meta.label} · ${node.name}`;
    }
    if (route.view === "playground" && state.console) {
      const endpoint = API_ENDPOINTS.find((item) => item.id === state.console.endpointId);
      if (endpoint) label = `${meta.label} · ${endpoint.name}`;
    }
    crumb.textContent = label;
    document.title = `${label} · SkillForge`;
  }
  const user = state.profile?.user || state.users.find((item) => item.id === state.activeUserId) || null;
  const avatar = $("#topAvatar");
  const nameEl = $("#topUserName");
  const roleEl = $("#topUserRole");
  if (avatar) avatar.textContent = user ? initials(user.name) : "SF";
  if (nameEl) nameEl.textContent = user ? user.name : "No learner";
  if (roleEl) {
    roleEl.textContent = user
      ? user.desired_role || `${titleCase(user.experience_level || "learner")} ${user.role || "learner"}`
      : "Select or create";
  }
  const count = $("#navLibraryCount");
  if (count) count.textContent = state.items?.length ? String(state.items.length) : "";
}

function setSidebar(open) {
  state.sidebarOpen = Boolean(open);
  document.body.classList.toggle("sidebar-open", state.sidebarOpen);
  const button = $("#menuBtn");
  if (button) button.setAttribute("aria-expanded", String(state.sidebarOpen));
}

function closePopovers() {
  ["learnerPopover", "settingsPopover"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.hidden = true;
  });
  const learnerSwitch = $("#learnerSwitch");
  const settingsBtn = $("#settingsBtn");
  if (learnerSwitch) learnerSwitch.setAttribute("aria-expanded", "false");
  if (settingsBtn) settingsBtn.setAttribute("aria-expanded", "false");
  state.popover = null;
}

function positionPopover(element, anchor) {
  if (!element || !anchor) return;
  const rect = anchor.getBoundingClientRect();
  const width = element.offsetWidth || 340;
  const height = element.offsetHeight || 320;
  let left = rect.right - width;
  left = Math.max(10, Math.min(left, window.innerWidth - width - 10));
  let top = rect.bottom + 10;
  if (top + height > window.innerHeight - 10) {
    const above = rect.top - height - 10;
    top = above >= 10 ? above : Math.max(10, window.innerHeight - height - 10);
  }
  element.style.left = `${Math.round(left)}px`;
  element.style.top = `${Math.round(top)}px`;
}

function renderLearnerList() {
  const list = $("#learnerList");
  if (list) list.innerHTML = learnerOptionsMarkup(state, state.learnerQuery);
}

function openLearnerPopover() {
  closePopovers();
  state.popover = "learner";
  state.learnerQuery = "";
  const input = $("#learnerSearch");
  if (input) input.value = "";
  renderLearnerList();
  const popover = $("#learnerPopover");
  const anchor = $("#learnerSwitch");
  if (!popover || !anchor) return;
  popover.hidden = false;
  anchor.setAttribute("aria-expanded", "true");
  positionPopover(popover, anchor);
  input?.focus({ preventScroll: true });
}

function openSettingsPopover() {
  closePopovers();
  state.popover = "settings";
  const popover = $("#settingsPopover");
  const anchor = $("#settingsBtn");
  if (!popover || !anchor) return;
  popover.hidden = false;
  anchor.setAttribute("aria-expanded", "true");
  const input = $("#apiKeyInput");
  if (input) {
    input.value = state.apiKey;
    input.type = "password";
  }
  const reveal = $("#keyRevealBtn");
  if (reveal) {
    reveal.innerHTML = icon("eye", 16);
    reveal.setAttribute("aria-label", "Show API key");
  }
  const msg = $("#settingsMsg");
  if (msg) {
    msg.textContent = "";
    msg.className = "settings-msg";
  }
  positionPopover(popover, anchor);
  input?.focus({ preventScroll: true });
  input?.select();
}

function togglePopover(name) {
  if (state.popover === name) closePopovers();
  else if (name === "learner") openLearnerPopover();
  else openSettingsPopover();
}

function setSettingsMessage(message, tone = "") {
  const msg = $("#settingsMsg");
  if (!msg) return;
  msg.textContent = message;
  msg.className = `settings-msg${tone ? ` is-${tone}` : ""}`;
}

function toggleKeyReveal() {
  const input = $("#apiKeyInput");
  const reveal = $("#keyRevealBtn");
  if (!input || !reveal) return;
  const show = input.type === "password";
  input.type = show ? "text" : "password";
  reveal.innerHTML = icon(show ? "eyeOff" : "eye", 16);
  reveal.setAttribute("aria-label", show ? "Hide API key" : "Show API key");
}

/* ------------------------------------------------------------ API console */

function consoleStateForEndpoint(endpoint, history = []) {
  return {
    endpointId: endpoint.id,
    method: endpoint.method,
    path: endpoint.path,
    auth: Boolean(endpoint.auth),
    pathParams: { ...(endpoint.pathParams || {}) },
    queryRows: Object.entries(endpoint.query || {}).map(([key, value]) => ({ key, value: String(value) })),
    bodyText: endpoint.body ? JSON.stringify(endpoint.body, null, 2) : "",
    response: null,
    responseMeta: null,
    responseError: null,
    loading: false,
    tab: "body",
    history,
  };
}

function initConsole(endpointId = "recs-get") {
  const endpoint = API_ENDPOINT_MAP.get(endpointId) || API_ENDPOINT_MAP.get("recs-get") || API_ENDPOINTS[0];
  state.console = consoleStateForEndpoint(endpoint);
}

function selectConsoleEndpoint(endpointId) {
  const endpoint = API_ENDPOINT_MAP.get(endpointId);
  if (!endpoint) return;
  const history = state.console?.history || [];
  state.console = consoleStateForEndpoint(endpoint, history);
}

function updateConsoleUrlPreview() {
  const el = $("#consoleUrlPreview");
  if (!el || !state.console) return;
  const url = consoleRequestUrl(state, { absolute: true });
  el.textContent = url;
  el.setAttribute("title", url);
}

function updateConsoleDescription() {
  const el = $("#consoleDescription");
  if (!el || !state.console) return;
  const endpoint = API_ENDPOINT_MAP.get(state.console.endpointId) || API_ENDPOINTS[0];
  el.textContent = consoleDescription(state, endpoint);
}

function updateConsoleJsonError() {
  const el = $("#consoleJsonError");
  if (!el) return;
  const parsed = parseConsoleBody(state);
  el.textContent = parsed.error || "";
}

function addConsoleHistory(snapshot, status, ms, ok) {
  if (!state.console) return;
  state.console.history.unshift({
    ...snapshot,
    status,
    ms: Math.round(Number(ms) || 0),
    ok,
    at: new Date().toISOString(),
  });
  state.console.history = state.console.history.slice(0, 8);
}

async function sendConsoleRequest() {
  const c = state.console;
  if (!c || c.loading) return;
  const parsed = parseConsoleBody(state);
  if (parsed.error) {
    c.response = null;
    c.responseMeta = null;
    c.responseError = {
      status: 0,
      code: "invalid_json",
      message: parsed.error,
      payload: { error: { code: "invalid_json", message: parsed.error } },
    };
    c.tab = "body";
    if (state.route.view === "playground") renderApp();
    return;
  }
  const snapshot = {
    endpointId: c.endpointId,
    method: c.method,
    path: c.path,
    auth: c.auth,
    pathParams: { ...c.pathParams },
    queryRows: c.queryRows.map((row) => ({ ...row })),
    bodyText: c.bodyText,
    rel: consoleRequestUrl(state),
  };
  c.loading = true;
  c.response = null;
  c.responseMeta = null;
  c.responseError = null;
  c.tab = "body";
  if (state.route.view === "playground") renderApp();

  try {
    const { data, meta } = await api.request(snapshot.rel, {
      method: snapshot.method,
      body: snapshot.method === "GET" ? undefined : parsed.body,
      auth: snapshot.auth,
    });
    if (state.console !== c) return;
    c.response = data;
    c.responseMeta = meta;
    c.responseError = null;
    addConsoleHistory(snapshot, meta.status, meta.ms, true);
  } catch (error) {
    if (state.console !== c) return;
    const status = error instanceof ApiError ? error.status : 0;
    const payload = {
      error: {
        code: error.code || "request_failed",
        message: error.message || "Request failed",
        request_id: error.requestId || error.meta?.requestId || null,
        ...(error.details ? { details: error.details } : {}),
      },
    };
    c.response = null;
    c.responseMeta = error.meta || null;
    c.responseError = {
      status,
      code: error.code || "request_failed",
      message: error.message || "Request failed",
      requestId: error.requestId || error.meta?.requestId || null,
      details: error.details || null,
      meta: error.meta || null,
      payload,
    };
    addConsoleHistory(snapshot, status, error.meta?.ms || 0, false);
  } finally {
    if (state.console === c) {
      c.loading = false;
      if (state.route.view === "playground") renderApp();
    }
  }
}

async function copyToClipboard(text) {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    /* Fall through to the legacy copy path. */
  }
  try {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand("copy");
    area.remove();
    return ok;
  } catch {
    return false;
  }
}

async function copyConsoleContent() {
  const c = state.console;
  if (!c) return;
  if ((!c.tab || c.tab === "body") && c.response == null && !c.responseError) {
    toast("info", "Nothing to copy yet", "Send a request first, then copy the JSON response.");
    return;
  }
  const ok = await copyToClipboard(consoleCopyText(state));
  if (ok) toast("success", "Copied to clipboard", c.tab === "body" ? "Response JSON copied." : "Code snippet copied.");
  else toast("error", "Copy failed", "Your browser blocked clipboard access.");
}

function replayConsoleHistory(index) {
  const c = state.console;
  const entry = c?.history?.[index];
  if (!entry) return;
  c.endpointId = entry.endpointId || c.endpointId;
  c.method = entry.method;
  c.path = entry.path;
  c.auth = entry.auth;
  c.pathParams = { ...(entry.pathParams || {}) };
  c.queryRows = (entry.queryRows || []).map((row) => ({ ...row }));
  c.bodyText = entry.bodyText || "";
  history.replaceState(null, "", `#/playground/${encodeURIComponent(c.endpointId)}`);
  void sendConsoleRequest();
}

/* ----------------------------------------------------------------- routing */

function parseHash() {
  const raw = window.location.hash.replace(/^#\/?/, "");
  const [pathPart, queryPart = ""] = raw.split("?");
  const segments = pathPart
    .split("/")
    .filter(Boolean)
    .map((segment) => {
      try {
        return decodeURIComponent(segment);
      } catch {
        return segment;
      }
    });
  let view = segments[0] || "discover";
  if (!VIEWS.includes(view)) view = "discover";
  return { view, param: segments[1] || null, query: queryPart, raw };
}

function navigateTo(view, param = null) {
  if (!VIEWS.includes(view)) view = "discover";
  const hash = `#/${view}${param && view !== "library" && view !== "experiments" && view !== "discover" ? `/${encodeURIComponent(param)}` : ""}`;
  if (window.location.hash === hash) {
    window.scrollTo(0, 0);
    handleRoute();
  } else window.location.hash = hash;
}

async function handleRoute() {
  const route = parseHash();
  const viewChanged = route.view !== state.route.view;
  state.route = route;
  closePopovers();
  setSidebar(false);
  let loadPathSlug = null;

  if (route.view === "playground") {
    if (!state.console) initConsole();
    if (route.param && API_ENDPOINT_MAP.has(route.param) && route.param !== state.console.endpointId) {
      selectConsoleEndpoint(route.param);
    } else if (route.param && !API_ENDPOINT_MAP.has(route.param)) {
      history.replaceState(null, "", "#/playground");
    }
  } else if (route.view === "skills") {
    const nodes = state.graph?.nodes || [];
    if (route.param && nodes.length && !nodes.some((node) => node.slug === route.param)) {
      history.replaceState(null, "", "#/skills");
      route.param = null;
    }
    if (route.param) state.skills.selected = route.param;
    if (state.graph) ensureSelectedSkill();
    const slug = state.skills.selected;
    if (!state.graph) {
      if (!state.flags.graphLoading && !state.graphError) void loadGraph();
    } else if (slug) {
      const sameSlug = state.path.slug === slug;
      const needsPath = !state.path.loading && (!sameSlug || (!state.path.data && !state.path.error));
      if (needsPath) {
        state.path = { slug, loading: true, data: null, error: null };
        loadPathSlug = slug;
      }
    }
  } else if (route.view === "experiments") {
    if (
      (!state.experiments || !state.metrics || !state.evaluation) &&
      !state.flags.experimentsLoading &&
      !state.flags.evaluationLoading &&
      !state.flags.metricsLoading
    ) {
      if ((!state.experiments && !state.errors.experiments) || (!state.evaluation && !state.errors.evaluation)) {
        void loadExperimentsData();
      } else if (!state.metrics && !state.errors.metrics) {
        void loadMetricsOnly();
      }
    }
  } else if (route.view === "discover") {
    if (
      state.activeUserId &&
      !state.profile &&
      !state.recs &&
      !state.flags.discoverLoading &&
      !state.errors.discover
    ) {
      void loadUserData(state.activeUserId);
    }
  }

  renderApp();
  if (viewChanged) window.scrollTo(0, 0);
  updateConsoleUrlPreview();
  if (loadPathSlug) {
    await loadLearningPath(loadPathSlug);
    if (
      state.route.view === "skills" &&
      state.skills.selected === loadPathSlug &&
      state.path.slug === loadPathSlug
    ) {
      renderApp();
    }
  }
}

function renderApp() {
  updateChrome();
  const root = $("#view-root");
  if (!root) return;
  let html = "";
  switch (state.route.view) {
    case "library":
      html = libraryView(state);
      break;
    case "skills":
      html = skillsView(state);
      break;
    case "experiments":
      html = experimentsView(state);
      break;
    case "playground":
      if (!state.console) initConsole();
      html = playgroundView(state);
      break;
    case "discover":
    default:
      html = discoverView(state);
      break;
  }
  root.innerHTML = html;
}

/* ------------------------------------------------------------- data loaders */

function ensureSelectedSkill() {
  const nodes = state.graph?.nodes || [];
  if (!nodes.length) {
    state.skills.selected = null;
    return;
  }
  if (!nodes.some((node) => node.slug === state.skills.selected)) {
    state.skills.selected = nodes.find((node) => node.slug === "machine-learning")?.slug || nodes[0].slug;
  }
}

async function loadLearningPath(slug) {
  if (!slug) return;
  state.path = { slug, loading: true, data: null, error: null };
  try {
    const { data } = await api.request(`/api/v1/skills/${encodeURIComponent(slug)}/learning-path`);
    if (state.skills.selected === slug) state.path = { slug, loading: false, data, error: null };
  } catch (error) {
    if (state.skills.selected === slug) state.path = { slug, loading: false, data: null, error };
  }
}

async function loadGraph() {
  if (state.flags.graphLoading) return;
  state.flags.graphLoading = true;
  state.graphError = null;
  try {
    const { data } = await api.request("/api/v1/knowledge-graph");
    state.graph = data;
    ensureSelectedSkill();
    if (state.skills.selected) await loadLearningPath(state.skills.selected);
  } catch (error) {
    state.graphError = error;
  } finally {
    state.flags.graphLoading = false;
    if (state.route.view === "skills") renderApp();
  }
}

async function loadExperimentsData() {
  if (state.flags.experimentsLoading) return;
  state.flags.experimentsLoading = true;
  state.flags.evaluationLoading = true;
  state.flags.metricsLoading = true;
  state.errors.experiments = null;
  state.errors.evaluation = null;
  state.errors.metrics = null;
  try {
    const [expRes, evalRes, metricsRes] = await Promise.allSettled([
      api.request("/api/v1/experiments"),
      api.request("/api/v1/evaluation"),
      api.request("/api/v1/metrics"),
    ]);
    if (expRes.status === "fulfilled") state.experiments = expRes.value.data;
    else state.errors.experiments = expRes.reason;
    if (evalRes.status === "fulfilled") state.evaluation = evalRes.value.data;
    else state.errors.evaluation = evalRes.reason;
    if (metricsRes.status === "fulfilled") state.metrics = metricsRes.value.data;
    else state.errors.metrics = metricsRes.reason;
  } finally {
    state.flags.experimentsLoading = false;
    state.flags.evaluationLoading = false;
    state.flags.metricsLoading = false;
    if (state.route.view === "experiments") renderApp();
  }
}

async function loadMetricsOnly({ silent = false } = {}) {
  if (state.flags.metricsLoading) return;
  if (!silent) {
    state.flags.metricsLoading = true;
    state.errors.metrics = null;
    if (state.route.view === "experiments") renderApp();
  }
  try {
    const { data } = await api.request("/api/v1/metrics");
    state.metrics = data;
    state.errors.metrics = null;
  } catch (error) {
    if (!silent) state.errors.metrics = error;
  } finally {
    if (!silent) {
      state.flags.metricsLoading = false;
      if (state.route.view === "experiments") renderApp();
    } else if (state.route.view === "experiments" && state.metrics) {
      const mount = $("#metricsSectionMount");
      if (mount) mount.innerHTML = metricsSectionMarkup(state);
      const meta = $("#metricsSnapshotMeta");
      if (meta) meta.textContent = metricsSnapshotLabel(state);
    }
  }
}

async function loadUserData(userId, { refresh = false } = {}) {
  if (userId == null) return;
  if (state.flags.discoverLoading && state.flags.discoverUserId === userId) return;
  state.flags.discoverLoading = true;
  state.flags.discoverUserId = userId;
  state.errors.discover = null;
  try {
    const [profileRes, recsRes] = await Promise.allSettled([
      api.request(`/api/v1/users/${userId}/profile`),
      api.request(`/api/v1/recommendations/${userId}?k=${DISCOVER_K}${refresh ? "&refresh=true" : ""}`),
    ]);
    if (state.activeUserId !== userId) return;
    if (profileRes.status === "fulfilled") state.profile = profileRes.value.data;
    else state.errors.discover = profileRes.reason;
    if (recsRes.status === "fulfilled") {
      state.recs = recsRes.value.data;
      if (profileRes.status !== "fulfilled") state.errors.discover = profileRes.reason;
    } else {
      state.recs = state.recs && !refresh ? state.recs : null;
      state.errors.discover = recsRes.reason;
    }
  } finally {
    if (state.flags.discoverUserId === userId) state.flags.discoverLoading = false;
    if (state.activeUserId === userId && state.route.view === "discover") renderApp();
  }
}

async function bootstrapData() {
  state.flags.bootLoading = true;
  state.flags.discoverLoading = true;
  state.flags.discoverUserId = null;
  state.flags.graphLoading = true;
  state.flags.experimentsLoading = true;
  state.flags.evaluationLoading = true;
  state.flags.metricsLoading = true;
  state.bootError = null;
  state.itemsError = null;
  state.graphError = null;
  state.errors = EMPTY_ERRORS();
  state.experimentAssignment = null;

  await Promise.allSettled([
    loadHealth(),
    (async () => {
      const results = await Promise.allSettled([
        api.request("/api/v1/users?limit=200"),
        api.request("/api/v1/experiments"),
        api.request("/api/v1/knowledge-graph"),
        api.request("/api/v1/items?limit=100"),
        api.request("/api/v1/metrics"),
        api.request("/api/v1/evaluation"),
      ]);
      const [usersRes, expRes, graphRes, itemsRes, metricsRes, evalRes] = results;

      if (expRes.status === "fulfilled") state.experiments = expRes.value.data;
      else state.errors.experiments = expRes.reason;
      if (evalRes.status === "fulfilled") state.evaluation = evalRes.value.data;
      else state.errors.evaluation = evalRes.reason;
      if (metricsRes.status === "fulfilled") state.metrics = metricsRes.value.data;
      else state.errors.metrics = metricsRes.reason;
      if (graphRes.status === "fulfilled") {
        state.graph = graphRes.value.data;
        ensureSelectedSkill();
      } else {
        state.graphError = graphRes.reason;
      }
      if (itemsRes.status === "fulfilled") {
        state.items = itemsRes.value.data.items || [];
        state.itemsStats = itemsRes.value.data.stats || null;
      } else {
        state.items = [];
        state.itemsStats = null;
        state.itemsError = itemsRes.reason;
      }
      if (usersRes.status === "fulfilled") {
        state.users = usersRes.value.data.users || [];
        state.usersTotal = usersRes.value.data.total ?? state.users.length;
      } else {
        state.users = [];
        const error = usersRes.reason;
        state.bootError = {
          message: friendlyMessage(error),
          status: error.status || 0,
          code: error.code || "request_failed",
        };
      }
      if (state.itemsError) {
        state.bootError = state.bootError || {
          message: state.itemsError.message || "The catalogue could not be loaded.",
          status: state.itemsError.status || 0,
          code: state.itemsError.code || "request_failed",
        };
      }
      state.flags.experimentsLoading = false;
      state.flags.evaluationLoading = false;
      state.flags.metricsLoading = false;
      state.flags.graphLoading = false;

      if (state.users.length) {
        const stored = Number(readStore(STORAGE.user));
        const candidate = state.users.find((user) => user.id === stored) || state.users[0];
        state.activeUserId = candidate.id;
        writeStore(STORAGE.user, String(candidate.id));
      } else {
        state.activeUserId = null;
      }
      state.profile = null;
      state.recs = null;
      state.feedbackLog = {};

      if (state.activeUserId) {
        state.flags.discoverUserId = state.activeUserId;
        const userId = state.activeUserId;
        const [profileRes, recsRes] = await Promise.allSettled([
          api.request(`/api/v1/users/${userId}/profile`),
          api.request(`/api/v1/recommendations/${userId}?k=${DISCOVER_K}`),
        ]);
        if (state.activeUserId === userId) {
          if (profileRes.status === "fulfilled") state.profile = profileRes.value.data;
          else state.errors.discover = profileRes.reason;
          if (recsRes.status === "fulfilled") state.recs = recsRes.value.data;
          else state.errors.discover = recsRes.reason;
          state.flags.discoverLoading = false;
          state.flags.discoverUserId = null;
        }
      } else {
        state.flags.discoverLoading = false;
        state.flags.discoverUserId = null;
      }

      if (state.graph && state.skills.selected) {
        await loadLearningPath(state.skills.selected);
      }
    })(),
  ]);

  state.flags.bootLoading = false;
  state.flags.discoverLoading = false;
  state.flags.graphLoading = false;
  state.flags.experimentsLoading = false;
  state.flags.evaluationLoading = false;
  state.flags.metricsLoading = false;
  state.flags.discoverUserId = null;
  updateChrome();
}

async function reconnect() {
  closePopovers();
  closeDrawer();
  state.profile = null;
  state.recs = null;
  state.users = [];
  state.items = [];
  state.itemsStats = null;
  state.graph = null;
  state.experiments = null;
  state.evaluation = null;
  state.metrics = null;
  state.path = { slug: null, loading: false, data: null, error: null };
  if (state.console) {
    state.console.response = null;
    state.console.responseMeta = null;
    state.console.responseError = null;
    state.console.history = [];
    state.console.loading = false;
  }
  if (state.route.view === "skills" && state.route.param) state.skills.selected = state.route.param;
  await bootstrapData();
  await handleRoute();
}

async function refreshPicks() {
  const userId = state.activeUserId;
  if (userId == null) {
    toast("info", "Pick a learner first", "Create a learner profile to generate personalized picks.");
    return;
  }
  if (state.flags.discoverLoading) return;
  const pending = loadUserData(userId, { refresh: true });
  if (state.route.view === "discover") renderApp();
  await pending;
  if (state.activeUserId !== userId) return;
  if (state.errors.discover) {
    toast("error", "Could not refresh picks", state.errors.discover.message || "The API rejected the request.");
  } else {
    toast("success", "Picks refreshed", state.recs?.cache_hit ? "Served from the recommendation cache." : "Re-ranked with your latest goals and feedback.");
  }
}

async function selectUser(userId) {
  const id = Number(userId);
  const user = state.users.find((entry) => entry.id === id);
  if (!user) return;
  closePopovers();
  if (id === state.activeUserId && state.profile) return;
  state.activeUserId = id;
  writeStore(STORAGE.user, String(id));
  state.feedbackLog = {};
  state.profile = null;
  state.recs = null;
  state.errors.discover = null;
  closeDrawer();
  setSidebar(false);
  if (state.route.view === "discover") {
    const pending = loadUserData(id);
    renderApp();
    await pending;
  } else {
    await loadUserData(id);
    renderApp();
  }
  toast("info", "Learner switched", `${user.name} is now active. Picks and profile signals belong to this learner.`, 3200);
}

/* --------------------------------------------------------- drawer & feedback */

function itemForDrawer(itemId) {
  const id = Number(itemId);
  const catalog = (state.items || []).find((item) => item.item_id === id) || null;
  const rec = (state.recs?.recommendations || []).find((item) => item.item_id === id) || null;
  if (catalog && rec) {
    return {
      ...catalog,
      ...rec,
      skills: catalog.skills || [],
      tags: catalog.tags || [],
      popularity: catalog.popularity,
    };
  }
  return catalog || rec || null;
}

function renderDrawer() {
  const content = $("#detailContent");
  if (content) content.innerHTML = drawerMarkup(state);
}

async function loadSimilar(itemId) {
  if (state.drawer.item?.item_id !== itemId) return;
  state.drawer.similarLoading = true;
  state.drawer.similarError = null;
  renderDrawer();
  try {
    const { data } = await api.request(`/api/v1/items/${itemId}/similar?k=4`);
    if (state.drawer.item?.item_id !== itemId) return;
    state.drawer.similar = data;
  } catch (error) {
    if (state.drawer.item?.item_id !== itemId) return;
    state.drawer.similarError = error.message || "Similar resources could not be loaded.";
  } finally {
    if (state.drawer.item?.item_id === itemId) {
      state.drawer.similarLoading = false;
      renderDrawer();
    }
  }
}

function openDrawer(itemId) {
  const item = itemForDrawer(itemId);
  if (!item) {
    toast("error", "Resource unavailable", "This resource is not in the loaded catalogue.");
    return;
  }
  closePopovers();
  const alreadyOpen = Boolean(state.drawer.item);
  if (!alreadyOpen) state.drawer.opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  state.drawer.item = item;
  state.drawer.similar = null;
  state.drawer.similarError = null;
  const layer = $("#detailLayer");
  if (!layer) return;
  layer.hidden = false;
  document.body.classList.add("no-scroll");
  renderDrawer();
  const drawer = $("#detailDrawer");
  const closeButton = layer.querySelector('[data-action="close-drawer"]');
  (closeButton || drawer)?.focus({ preventScroll: true });
  void loadSimilar(item.item_id);
}

function closeDrawer() {
  const layer = $("#detailLayer");
  if (!layer || layer.hidden) return;
  layer.hidden = true;
  const opener = state.drawer.opener;
  state.drawer.item = null;
  state.drawer.similar = null;
  state.drawer.similarError = null;
  state.drawer.opener = null;
  if (!state.command.open) document.body.classList.remove("no-scroll");
  if (opener && opener.isConnected) opener.focus({ preventScroll: true });
}

async function recordFeedback(itemId, type, value = null, button = null) {
  const userId = state.activeUserId;
  if (userId == null) {
    toast("info", "Pick a learner first", "Feedback is stored against the active learner profile.");
    return;
  }
  if (state.feedbackPending) return;
  const id = Number(itemId);
  const item = itemForDrawer(id) || state.drawer.item;
  const key = `${id}:${type}`;
  state.feedbackPending = key;
  if (button) {
    button.disabled = true;
    button.classList.add("is-loading");
  }
  const payload = {
    user_id: userId,
    item_id: id,
    interaction_type: type,
    context: { source: "skillforge_workspace", view: state.route.view },
  };
  if (type === "rate") payload.value = Number(value);

  try {
    const { data } = await api.request("/api/v1/feedback", { method: "POST", body: payload });
    state.feedbackPending = null;
    state.feedbackLog[key] = {
      type,
      value: type === "rate" ? Number(value) : null,
      at: data.created_at || new Date().toISOString(),
    };
    if (state.drawer.item?.item_id === id) renderDrawer();
    const meta = INTERACTION_META[type] || { label: titleCase(type) };
    const title = type === "rate" ? `Rated ${Math.round(Number(value))}/5` : meta.label;
    const name = item?.title ? `"${truncate(item.title, 46)}"` : "Resource";
    toast("success", title, `${name} recorded — refreshing picks and profile signals.`);
    await loadUserData(userId);
  } catch (error) {
    state.feedbackPending = null;
    if (button?.isConnected) {
      button.disabled = false;
      button.classList.remove("is-loading");
    }
    if (state.drawer.item?.item_id === id) renderDrawer();
    toast("error", "Feedback was not recorded", error.message || "The API rejected the request.");
  }
}

/* --------------------------------------------------------------- onboarding */

function renderOnboarding() {
  const content = $("#onboardingContent");
  if (content) content.innerHTML = onboardingMarkup(state);
}

function focusOnboardingTitle() {
  const title = $("#onboardingTitle");
  if (!title) return;
  title.setAttribute("tabindex", "-1");
  title.focus({ preventScroll: true });
}

function openOnboarding() {
  closePopovers();
  const dialog = $("#onboardingDialog");
  if (!dialog) return;
  state.onboarding = {
    open: true,
    step: 1,
    data: emptyOnboardingData(),
    error: null,
    submitting: false,
    opener: document.activeElement instanceof HTMLElement ? document.activeElement : null,
  };
  renderOnboarding();
  if (!dialog.open) dialog.showModal();
  $("#onboardingContent [data-onboard-field='name']")?.focus({ preventScroll: true });
}

function closeOnboarding() {
  if (state.onboarding.submitting) return;
  const dialog = $("#onboardingDialog");
  const opener = state.onboarding.opener;
  if (dialog?.open) dialog.close();
  state.onboarding.open = false;
  state.onboarding.error = null;
  state.onboarding.opener = null;
  if (opener && opener.isConnected && !document.querySelector("#commandLayer:not([hidden])")) {
    opener.focus({ preventScroll: true });
  }
}

function validateOnboardingProfile() {
  const data = state.onboarding.data;
  if (!String(data.name || "").trim() || String(data.name).trim().length < 2) {
    return { message: "Enter the learner's full name (at least 2 characters).", focus: "name" };
  }
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(String(data.email || "").trim())) {
    return { message: "Enter a valid email address, for example jordan.rivera@example.com.", focus: "email" };
  }
  return null;
}

function onboardingNext() {
  const ob = state.onboarding;
  if (ob.step === 1) {
    const invalid = validateOnboardingProfile();
    if (invalid) {
      ob.error = invalid.message;
      renderOnboarding();
      $(`#onboardingContent [data-onboard-field="${invalid.focus}"]`)?.focus();
      return;
    }
    ob.error = null;
    ob.step = 2;
    renderOnboarding();
    focusOnboardingTitle();
    return;
  }
  if (ob.step === 2) {
    const data = ob.data;
    if (!(data.preferred_categories || []).length && !(data.desired_skills || []).length) {
      ob.error = "Pick at least one category or skill so cold-start picks have a signal to work with.";
      renderOnboarding();
      return;
    }
    ob.error = null;
    ob.step = 3;
    renderOnboarding();
    focusOnboardingTitle();
  }
}

function onboardingBack() {
  const ob = state.onboarding;
  if (ob.step <= 1 || ob.submitting) return;
  ob.step -= 1;
  ob.error = null;
  renderOnboarding();
  focusOnboardingTitle();
}

function toggleOnboardingArray(field, value) {
  const data = state.onboarding.data;
  const current = Array.isArray(data[field]) ? data[field] : [];
  data[field] = current.includes(value) ? current.filter((item) => item !== value) : [...current, value];
  state.onboarding.error = null;
}

async function createLearner() {
  const ob = state.onboarding;
  if (ob.submitting) return;
  const invalid = validateOnboardingProfile();
  if (invalid) {
    ob.step = 1;
    ob.error = invalid.message;
    renderOnboarding();
    return;
  }
  const data = ob.data;
  if (!(data.preferred_categories || []).length && !(data.desired_skills || []).length) {
    ob.step = 2;
    ob.error = "Pick at least one category or skill so cold-start picks have a signal to work with.";
    renderOnboarding();
    return;
  }
  ob.submitting = true;
  ob.error = null;
  renderOnboarding();

  const level = data.experience_level || "beginner";
  const proficiency = level === "beginner" ? 0.12 : level === "intermediate" ? 0.4 : 0.65;
  const payload = {
    name: String(data.name || "").trim(),
    email: String(data.email || "").trim().toLowerCase(),
    role: "learner",
    experience_level: level,
    desired_role: String(data.desired_role || "").trim() || null,
    desired_skills: data.desired_skills || [],
    preferred_categories: data.preferred_categories || [],
    skills: (data.desired_skills || []).map((skill) => ({ skill, proficiency, interest: 0.85 })),
  };

  try {
    const { data: created } = await api.request("/api/v1/users", { method: "POST", body: payload });
    state.users = [...state.users.filter((user) => user.id !== created.id), created].sort((a, b) => a.id - b.id);
    state.usersTotal += 1;
    state.activeUserId = created.id;
    writeStore(STORAGE.user, String(created.id));
    state.feedbackLog = {};
    state.profile = null;
    state.recs = null;
    state.errors.discover = null;
    const dialog = $("#onboardingDialog");
    state.onboarding = {
      open: false,
      step: 1,
      data: emptyOnboardingData(),
      error: null,
      submitting: false,
      opener: null,
    };
    if (dialog?.open) dialog.close();
    const firstName = String(created.name || "there").split(/\s+/)[0];
    toast("success", `Welcome, ${firstName}`, `Learner #${created.id} created. Ranking your cold-start picks now.`);
    const pending = loadUserData(created.id);
    if (state.route.view !== "discover") navigateTo("discover");
    else renderApp();
    await pending;
    if (state.route.view === "discover") renderApp();
  } catch (error) {
    ob.submitting = false;
    ob.error = friendlyMessage(error);
    renderOnboarding();
  }
}

/* ----------------------------------------------------- settings & assignment */

async function testApiKey(key) {
  const started = performance.now();
  let response;
  try {
    response = await fetch("/api/v1/experiments/assignment/1", {
      method: "GET",
      headers: { Accept: "application/json", "X-API-Key": key },
    });
  } catch {
    throw new Error("Cannot reach the API. Check that the server is running and try again.");
  }
  const elapsed = Math.round(performance.now() - started);
  if (!response.ok) {
    if (response.status === 401) throw new Error("That API key was rejected (401). Check the value and try again.");
    let detail = "";
    try {
      const body = await response.json();
      detail = body?.error?.message || "";
    } catch {
      /* Ignore non-JSON error bodies. */
    }
    throw new Error(detail || `The API answered with status ${response.status}.`);
  }
  return elapsed;
}

async function saveSettings() {
  const input = $("#apiKeyInput");
  const saveBtn = $("#saveKeyBtn");
  const key = String(input?.value || "").trim() || CONFIG.apiKeyDefault || "dev-api-key";
  setSettingsMessage("Checking the key against /api/v1/experiments…");
  if (saveBtn) saveBtn.disabled = true;
  try {
    await testApiKey(key);
    state.apiKey = key;
    writeStore(STORAGE.key, key);
    closePopovers();
    toast("success", "API key accepted", "Reconnecting with the new credentials.");
    await reconnect();
  } catch (error) {
    setSettingsMessage(error.message || "Could not verify that API key.", "error");
  } finally {
    if (saveBtn) saveBtn.disabled = false;
  }
}

async function testConnectionFromSettings() {
  const input = $("#apiKeyInput");
  const testBtn = $("#testConnBtn");
  const key = String(input?.value || "").trim() || state.apiKey;
  setSettingsMessage("Testing connection…");
  if (testBtn) testBtn.disabled = true;
  try {
    const ms = await testApiKey(key);
    setSettingsMessage(`Connected in ${ms} ms — the API key works.`, "ok");
  } catch (error) {
    setSettingsMessage(error.message || "Connection test failed.", "error");
  } finally {
    if (testBtn) testBtn.disabled = false;
  }
}

async function checkAssignment() {
  const input = $("#assignmentUserId");
  const id = Number(input?.value);
  const target = $("#assignmentResult");
  if (!Number.isInteger(id) || id < 1) {
    state.experimentAssignment = { error: "Enter a positive integer learner ID.", user_id: input?.value || "" };
    renderApp();
    return;
  }
  if (target) target.innerHTML = `<div class="skeleton sk-line" style="width:60%;margin-top:12px"></div>`;
  try {
    const { data } = await api.request(`/api/v1/experiments/assignment/${id}`);
    state.experimentAssignment = data;
  } catch (error) {
    state.experimentAssignment = { error: error.message || "Assignment lookup failed.", user_id: id };
  }
  if (state.route.view === "experiments") renderApp();
}

/* ----------------------------------------------------------- command palette */

function viewCommand(view) {
  const meta = NAV_META[view];
  const subtitles = {
    discover: "Personalised picks, reasons and score breakdowns",
    library: "Search the full resource catalogue",
    skills: "Explore prerequisites and related skills",
    experiments: "A/B results, ranking weights and operational metrics",
    playground: "Send real requests and inspect responses",
  };
  return {
    type: "view",
    view,
    key: `view:${view}`,
    group: "Pages",
    label: meta.label,
    meta: subtitles[view],
    icon: meta.icon,
    end: "Jump",
  };
}

function actionCommand(id, label, meta, iconName) {
  return { type: "action", action: id, key: `action:${id}`, group: "Actions", label, meta, icon: iconName, end: "Action" };
}

function skillCommand(node) {
  return {
    type: "skill",
    slug: node.slug,
    key: `skill:${node.slug}`,
    group: "Skills",
    label: node.name,
    meta: `${node.category}${node.prerequisites?.length ? ` · requires ${node.prerequisites.join(", ")}` : " · foundational skill"}`,
    icon: "network",
    end: "Skill",
  };
}

function resourceCommand(item) {
  return {
    type: "resource",
    id: item.item_id,
    key: `resource:${item.item_id}`,
    group: "Resources",
    label: item.title,
    meta: `${item.category} · ${titleCase(item.difficulty || "")} · ${item.provider || "SkillForge"}`,
    icon: "library",
    end: `#${item.item_id}`,
  };
}

function learnerCommand(user) {
  return {
    type: "learner",
    id: user.id,
    key: `learner:${user.id}`,
    group: "Learners",
    label: user.name,
    meta: `#${user.id} · ${user.desired_role || titleCase(user.experience_level || "learner")} · ${user.role || "learner"}`,
    icon: "user",
    end: user.id === state.activeUserId ? "Active" : "Switch",
  };
}

function buildCommands(rawQuery) {
  const needle = String(rawQuery || "").trim().toLowerCase();
  const pages = VIEWS.map(viewCommand);
  const actions = [
    actionCommand("refresh-picks", "Refresh picks", "Bypass the response cache and re-rank recommendations", "refresh"),
    actionCommand("toggle-theme", `Switch to ${state.theme === "dark" ? "light" : "dark"} theme`, "Toggle the workspace colour theme", state.theme === "dark" ? "sun" : "moon"),
    actionCommand("open-settings", "API connection settings", "Change the X-API-Key used for protected routes", "key"),
    actionCommand("create-learner", "Create a learner profile", "Open the three-step onboarding flow", "plus"),
  ];
  const skills = (state.graph?.nodes || []).map(skillCommand);
  const resources = (state.items || []).map(resourceCommand);
  const learners = (state.users || []).map(learnerCommand);

  if (!needle) {
    const profileSlugs = (state.profile?.top_skills || []).map((skill) => skill.slug);
    const suggestedSkills = profileSlugs
      .map((slug) => (state.graph?.nodes || []).find((node) => node.slug === slug))
      .filter(Boolean)
      .slice(0, 3);
    const fallbackSkills = suggestedSkills.length ? suggestedSkills : (state.graph?.nodes || []).slice(0, 3);
    const picks = (state.recs?.recommendations || []).slice(0, 3).map(resourceCommand);
    return [...pages, ...actions, ...fallbackSkills.map(skillCommand), ...picks].slice(0, 20);
  }

  const tokens = needle.split(/\s+/).filter(Boolean);
  const filterGroup = (entries, limit = 6) => {
    const matched = entries
      .map((entry) => ({ entry, haystack: `${entry.label} ${entry.meta} ${entry.key}`.toLowerCase() }))
      .filter(({ haystack }) => tokens.every((token) => haystack.includes(token)))
      .map(({ entry, haystack }) => ({
        entry,
        rank: entry.label.toLowerCase().startsWith(needle) ? 0 : entry.label.toLowerCase().includes(needle) ? 1 : 2,
        haystack,
      }))
      .sort((a, b) => a.rank - b.rank || a.entry.label.localeCompare(b.entry.label))
      .slice(0, limit)
      .map(({ entry }) => entry);
    return matched;
  };

  return [
    ...filterGroup(pages, 5),
    ...filterGroup(actions, 4),
    ...filterGroup(skills, 6),
    ...filterGroup(resources, 6),
    ...filterGroup(learners, 6),
  ];
}

function renderCommandResults() {
  const container = $("#commandResults");
  if (!container) return;
  const { items, selected, query } = state.command;
  if (!items.length) {
    container.innerHTML = `<div class="command-empty">No matches for “${esc(query.trim())}”.<br>Try a skill, resource title, learner name or page.</div>`;
    return;
  }
  let lastGroup = null;
  container.innerHTML = items
    .map((item, index) => {
      const groupLabel = item.group !== lastGroup ? `<p class="command-group-label">${esc(item.group)}</p>` : "";
      lastGroup = item.group;
      return `${groupLabel}<button class="command-item ${index === selected ? "is-selected" : ""}" type="button" role="option" aria-selected="${index === selected}" data-action="command-pick" data-index="${index}">
        <span class="command-item-icon">${icon(item.icon, 16)}</span>
        <span class="command-item-copy">
          <span class="command-item-name">${esc(item.label)}</span>
          <span class="command-item-meta">${esc(item.meta)}</span>
        </span>
        <span class="command-item-end">${esc(item.end || "")}</span>
      </button>`;
    })
    .join("");
  container.querySelector(".command-item.is-selected")?.scrollIntoView({ block: "nearest" });
}

function refreshCommandItems() {
  state.command.items = buildCommands(state.command.query);
  state.command.selected = 0;
  renderCommandResults();
}

function openCommand() {
  if (state.onboarding.open) return;
  closePopovers();
  const layer = $("#commandLayer");
  const input = $("#commandInput");
  if (!layer || !input) return;
  state.command = {
    open: true,
    query: "",
    items: [],
    selected: 0,
    opener: document.activeElement instanceof HTMLElement ? document.activeElement : null,
  };
  layer.hidden = false;
  document.body.classList.add("no-scroll");
  input.value = "";
  refreshCommandItems();
  input.focus({ preventScroll: true });
}

function closeCommand({ restoreFocus = true } = {}) {
  const layer = $("#commandLayer");
  if (!layer || layer.hidden) return;
  layer.hidden = true;
  const opener = state.command.opener;
  state.command.open = false;
  if (!state.drawer.item) document.body.classList.remove("no-scroll");
  if (restoreFocus && opener && opener.isConnected) opener.focus({ preventScroll: true });
}

function executeCommand(item) {
  if (!item) return;
  closeCommand({ restoreFocus: false });
  if (item.type === "view") {
    navigateTo(item.view);
  } else if (item.type === "action") {
    if (item.action === "refresh-picks") {
      if (state.route.view !== "discover") navigateTo("discover");
      void refreshPicks();
    } else if (item.action === "toggle-theme") {
      setTheme(state.theme === "dark" ? "light" : "dark");
    } else if (item.action === "open-settings") {
      openSettingsPopover();
    } else if (item.action === "create-learner") {
      openOnboarding();
    }
  } else if (item.type === "resource") {
    openDrawer(item.id);
  } else if (item.type === "skill") {
    if (state.route.view === "skills") void selectSkill(item.slug);
    else navigateTo("skills", item.slug);
  } else if (item.type === "learner") {
    void selectUser(item.id);
    navigateTo("discover");
  }
}

/* --------------------------------------------------- partial view updates */

function updateLibraryResults() {
  const summary = $("#librarySummary");
  const results = $("#libraryResults");
  if (summary) summary.innerHTML = librarySummaryMarkup(state);
  if (results) results.innerHTML = libraryGridMarkup(state);
}

function updateSkillsGraphPartial() {
  const graphMarkup = skillGraphMarkup(state);
  const canvas = $(".graph-canvas");
  if (canvas) canvas.innerHTML = graphMarkup.svg;
  const count = $(".graph-toolbar-count");
  if (count) count.textContent = graphMarkup.count;
}

async function selectSkill(slug) {
  if (!slug) return;
  state.skills.selected = slug;
  if (state.route.view !== "skills") {
    navigateTo("skills", slug);
    return;
  }
  history.replaceState(null, "", `#/skills/${encodeURIComponent(slug)}`);
  state.path = { slug, loading: true, data: null, error: null };
  renderApp();
  await loadLearningPath(slug);
  if (state.route.view === "skills" && state.skills.selected === slug) renderApp();
}

function refocusOnboarding(attribute, value) {
  const target = $$(`#onboardingContent [data-${attribute}]`).find((element) => element.dataset[attribute] === value);
  target?.focus({ preventScroll: true });
}

/* ------------------------------------------------------------ action router */

function focusByData(selector, key, value) {
  const target = $$(selector).find((element) => element.dataset[key] === value);
  target?.focus({ preventScroll: true });
}

async function retryBoot() {
  state.bootError = null;
  state.bootLoading = true;
  state.bootError = null;
  state.itemsError = null;
  renderApp();
  await bootstrapData();
  await handleRoute();
  renderApp();
  if (!state.users.length && !state.bootError && !state.onboarding.open) openOnboarding();
}

async function retryDiscover() {
  const userId = state.activeUserId;
  if (userId == null) {
    await retryBoot();
    return;
  }
  if (state.flags.discoverLoading) return;
  state.profile = null;
  state.recs = null;
  const pending = loadUserData(userId);
  renderApp();
  await pending;
}

async function refreshGraph() {
  if (state.flags.graphLoading) return;
  state.graph = null;
  state.graphError = null;
  state.path = { slug: state.skills.selected, loading: false, data: null, error: null };
  const pending = loadGraph();
  renderApp();
  await pending;
  if (state.route.view === "skills") renderApp();
}

function handleAction(action, el) {
  switch (action) {
    case "navigate":
      if (el.dataset.view) navigateTo(el.dataset.view);
      break;
    case "open-settings":
      openSettingsPopover();
      break;
    case "set-theme":
      if (el.dataset.themeChoice) setTheme(el.dataset.themeChoice);
      break;
    case "refresh-picks":
      void refreshPicks();
      break;
    case "retry-boot":
      void retryBoot();
      break;
    case "retry-view":
      void retryDiscover();
      break;
    case "retry-graph":
    case "refresh-skills":
      void refreshGraph();
      break;
    case "refresh-experiments":
      void loadExperimentsData();
      break;
    case "refresh-metrics":
      void loadMetricsOnly();
      break;
    case "onboarding-open":
      openOnboarding();
      break;
    case "onboarding-close":
      closeOnboarding();
      break;
    case "onboarding-back":
      onboardingBack();
      break;
    case "onboard-level": {
      const level = el.dataset.level;
      if (!level) break;
      state.onboarding.data.experience_level = level;
      state.onboarding.error = null;
      renderOnboarding();
      focusByData('[data-action="onboard-level"]', "level", level);
      break;
    }
    case "onboard-toggle-category": {
      const category = el.dataset.category;
      if (!category) break;
      toggleOnboardingArray("preferred_categories", category);
      renderOnboarding();
      focusByData('[data-action="onboard-toggle-category"]', "category", category);
      break;
    }
    case "onboard-toggle-skill": {
      const skill = el.dataset.skill;
      if (!skill) break;
      toggleOnboardingArray("desired_skills", skill);
      renderOnboarding();
      focusByData('[data-action="onboard-toggle-skill"]', "skill", skill);
      break;
    }
    case "library-category":
      state.library.category = el.dataset.category || "All";
      renderApp();
      break;
    case "library-clear":
      state.library.q = "";
      state.library.category = "All";
      state.library.difficulty = "All";
      state.library.sort = "rating";
      renderApp();
      break;
    case "library-by-category":
      state.library.category = el.dataset.category || "All";
      if (state.route.view === "library") renderApp();
      else navigateTo("library");
      break;
    case "select-skill":
      if (el.dataset.skill) void selectSkill(el.dataset.skill);
      break;
    case "toggle-prereq": {
      state.skills.prereqOnly = !state.skills.prereqOnly;
      const on = state.skills.prereqOnly;
      el.classList.toggle("is-on", on);
      el.setAttribute("aria-pressed", String(on));
      el.innerHTML = `${icon("filter", 14)} ${on ? "Prerequisites only" : "All relationships"}`;
      updateSkillsGraphPartial();
      break;
    }
    case "select-user":
      void selectUser(Number(el.dataset.userId));
      break;
    case "feedback":
    case "drawer-feedback":
      void recordFeedback(Number(el.dataset.itemId), el.dataset.type, null, el);
      break;
    case "drawer-rate":
      void recordFeedback(Number(el.dataset.itemId), "rate", Number(el.dataset.rating), el);
      break;
    case "open-item":
      openDrawer(Number(el.dataset.itemId));
      break;
    case "close-drawer":
      closeDrawer();
      break;
    case "drawer-retry-similar":
      if (state.drawer.item) void loadSimilar(state.drawer.item.item_id);
      break;
    case "console-select":
      if (!el.dataset.endpoint) break;
      selectConsoleEndpoint(el.dataset.endpoint);
      history.replaceState(null, "", `#/playground/${encodeURIComponent(el.dataset.endpoint)}`);
      renderApp();
      break;
    case "console-send":
      void sendConsoleRequest();
      break;
    case "console-add-query": {
      if (!state.console) break;
      state.console.queryRows.push({ key: "", value: "" });
      renderApp();
      const inputs = $$("[data-console-query-key]");
      inputs[inputs.length - 1]?.focus();
      break;
    }
    case "console-remove-query": {
      if (!state.console) break;
      state.console.queryRows.splice(Number(el.dataset.index), 1);
      renderApp();
      break;
    }
    case "console-format-json": {
      if (!state.console) break;
      const parsed = parseConsoleBody(state);
      if (parsed.error) {
        toast("error", "Invalid JSON", parsed.error);
        updateConsoleJsonError();
        break;
      }
      state.console.bodyText = JSON.stringify(parsed.body ?? {}, null, 2);
      renderApp();
      break;
    }
    case "console-reset": {
      if (!state.console) break;
      const endpoint = API_ENDPOINT_MAP.get(state.console.endpointId) || API_ENDPOINTS[0];
      state.console = consoleStateForEndpoint(endpoint, state.console.history);
      renderApp();
      break;
    }
    case "console-tab":
      if (!state.console) break;
      state.console.tab = el.dataset.tab || "body";
      renderApp();
      break;
    case "console-copy":
      void copyConsoleContent();
      break;
    case "replay-history":
      replayConsoleHistory(Number(el.dataset.index));
      break;
    case "command-pick":
      executeCommand(state.command.items[Number(el.dataset.index)]);
      break;
    case "dismiss-toast":
      dismissToast(el.closest(".toast"));
      break;
    default:
      break;
  }
}

/* ------------------------------------------------------------ event wiring */

function handleDocumentClick(event) {
  const raw = event.target;
  const target = raw instanceof Element ? raw : raw?.parentElement;
  if (!(target instanceof Element)) return;

  if (state.popover && !target.closest("#learnerPopover, #settingsPopover, #learnerSwitch, #settingsBtn")) {
    closePopovers();
  }

  if (target.closest("#menuBtn")) {
    setSidebar(true);
    return;
  }
  if (target.closest("#sidebarCloseBtn, #sidebarScrim")) {
    setSidebar(false);
    return;
  }
  if (target.closest("#learnerSwitch")) {
    togglePopover("learner");
    return;
  }
  if (target.closest("#settingsBtn")) {
    togglePopover("settings");
    return;
  }
  if (target.closest("#learnerCloseBtn, #settingsCloseBtn")) {
    closePopovers();
    return;
  }
  if (target.closest("#newLearnerBtn")) {
    closePopovers();
    openOnboarding();
    return;
  }
  if (target.closest("#themeToggle")) {
    setTheme(state.theme === "dark" ? "light" : "dark");
    return;
  }
  if (target.closest("#searchTrigger")) {
    openCommand();
    return;
  }
  if (target.closest("#keyRevealBtn")) {
    toggleKeyReveal();
    return;
  }
  if (target.closest("#testConnBtn")) {
    void testConnectionFromSettings();
    return;
  }
  if (target.closest("#drawerScrim")) {
    closeDrawer();
    return;
  }
  if (target.closest("#commandScrim")) {
    closeCommand();
    return;
  }
  if (target.closest("#statusCard")) {
    navigateTo("playground", "public-health");
    return;
  }

  const graphNode = target.closest(".graph-node[data-skill-slug]");
  if (graphNode) {
    void selectSkill(graphNode.dataset.skillSlug);
    return;
  }

  const actionEl = target.closest("[data-action]");
  if (actionEl) {
    handleAction(actionEl.dataset.action, actionEl, event);
    return;
  }

  if (target.closest(".sidebar a")) setSidebar(false);
}

function handleInput(event) {
  const target = event.target;
  if (!(target instanceof HTMLElement)) return;
  if (target.id === "learnerSearch") {
    state.learnerQuery = target.value;
    renderLearnerList();
    return;
  }
  if (target.id === "librarySearchInput") {
    state.library.q = target.value;
    updateLibraryResults();
    return;
  }
  if (target.id === "skillSearchInput") {
    state.skills.query = target.value;
    updateSkillsGraphPartial();
    return;
  }
  if (target.id === "commandInput") {
    state.command.query = target.value;
    refreshCommandItems();
    return;
  }
  if (target.id === "consolePathInput") {
    if (state.console) {
      state.console.path = target.value;
      updateConsoleUrlPreview();
      updateConsoleDescription();
    }
    return;
  }
  if (target.id === "consoleBodyInput") {
    if (state.console) {
      state.console.bodyText = target.value;
      updateConsoleJsonError();
    }
    return;
  }
  if (target.id === "apiKeyInput") {
    setSettingsMessage("");
    return;
  }
  if (target.dataset.consolePathParam !== undefined) {
    if (state.console) {
      state.console.pathParams[target.dataset.consolePathParam] = target.value;
      updateConsoleUrlPreview();
    }
    return;
  }
  if (target.dataset.consoleQueryKey !== undefined) {
    const row = state.console?.queryRows?.[Number(target.dataset.consoleQueryKey)];
    if (row) {
      row.key = target.value;
      updateConsoleUrlPreview();
    }
    return;
  }
  if (target.dataset.consoleQueryValue !== undefined) {
    const row = state.console?.queryRows?.[Number(target.dataset.consoleQueryValue)];
    if (row) {
      row.value = target.value;
      updateConsoleUrlPreview();
    }
    return;
  }
  if (target.dataset.onboardField !== undefined) {
    const field = target.dataset.onboardField;
    if (state.onboarding?.data) {
      state.onboarding.data[field] = target.value;
      if (field === "email") state.onboarding.data.emailTouched = true;
      if (state.onboarding.error) {
        state.onboarding.error = null;
        const errorEl = $(".onboarding-error");
        if (errorEl) errorEl.remove();
      }
    }
  }
}

function handleChange(event) {
  const target = event.target;
  if (!(target instanceof HTMLElement)) return;
  if (target.id === "libraryDifficulty") {
    state.library.difficulty = target.value;
    updateLibraryResults();
    return;
  }
  if (target.id === "librarySort") {
    state.library.sort = target.value;
    updateLibraryResults();
    return;
  }
  if (target.id === "consoleMethod") {
    if (!state.console) return;
    state.console.method = target.value;
    if (state.console.method === "GET") state.console.bodyText = "";
    renderApp();
  }
}

function handleSubmit(event) {
  const form = event.target;
  if (!(form instanceof HTMLFormElement)) return;
  if (form.id === "settingsForm") {
    event.preventDefault();
    void saveSettings();
    return;
  }
  if (form.id === "assignmentForm") {
    event.preventDefault();
    void checkAssignment();
    return;
  }
  if (form.id === "onboardingForm") {
    event.preventDefault();
    if (state.onboarding.step < 3) onboardingNext();
    else void createLearner();
  }
}

function moveCommandSelection(delta) {
  const items = state.command.items;
  if (!items.length) return;
  state.command.selected = (state.command.selected + delta + items.length) % items.length;
  renderCommandResults();
}

function trapFocus(event, root) {
  const focusable = $$(
    'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
    root,
  ).filter((element) => element.offsetParent !== null || element === document.activeElement);
  if (!focusable.length) return;
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  if (event.shiftKey && (document.activeElement === first || !root.contains(document.activeElement))) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && (document.activeElement === last || !root.contains(document.activeElement))) {
    event.preventDefault();
    first.focus();
  }
}

function handleKeydown(event) {
  const key = event.key;
  const target = event.target;
  const isTyping =
    target instanceof HTMLElement &&
    (target.matches("input, textarea, select") || target.isContentEditable);

  if ((event.metaKey || event.ctrlKey) && key.toLowerCase() === "k") {
    event.preventDefault();
    if (state.command.open) closeCommand();
    else openCommand();
    return;
  }
  if (key === "/" && !isTyping && !state.command.open && !state.drawer.item && !state.onboarding.open) {
    event.preventDefault();
    openCommand();
    return;
  }
  if (key === "Escape") {
    if (state.command.open) {
      event.preventDefault();
      closeCommand();
      return;
    }
    if (state.drawer.item) {
      event.preventDefault();
      closeDrawer();
      return;
    }
    if (state.onboarding.open) {
      event.preventDefault();
      closeOnboarding();
      return;
    }
    if (state.popover) {
      event.preventDefault();
      closePopovers();
      return;
    }
    if (state.sidebarOpen) {
      event.preventDefault();
      setSidebar(false);
      return;
    }
  }
  if (state.command.open) {
    if (key === "ArrowDown" || key === "ArrowUp") {
      event.preventDefault();
      moveCommandSelection(key === "ArrowDown" ? 1 : -1);
      return;
    }
    if (key === "Enter" && target instanceof HTMLElement && target.id === "commandInput") {
      event.preventDefault();
      executeCommand(state.command.items[state.command.selected]);
      return;
    }
  }
  if (
    (key === "Enter" || key === " ") &&
    target instanceof Element &&
    target.matches('[role="button"][data-action], [role="button"][data-skill-slug]')
  ) {
    event.preventDefault();
    target.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
    return;
  }
  if (key === "Tab") {
    const trapRoot = state.command.open ? $(".command-panel") : state.drawer.item ? $("#detailDrawer") : null;
    if (trapRoot) trapFocus(event, trapRoot);
  }
}

function bindEvents() {
  document.addEventListener("click", handleDocumentClick);
  document.addEventListener("input", handleInput);
  document.addEventListener("change", handleChange);
  document.addEventListener("submit", handleSubmit);
  document.addEventListener("keydown", handleKeydown);
  window.addEventListener("hashchange", () => void handleRoute());
  window.addEventListener("resize", () => {
    if (state.popover) closePopovers();
  });
  window.addEventListener(
    "scroll",
    () => {
      if (state.popover) closePopovers();
    },
    { passive: true },
  );
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) {
      void loadHealth();
      if (state.route.view === "experiments") void loadMetricsOnly({ silent: true });
    }
  });
  const dialog = $("#onboardingDialog");
  if (dialog) {
    dialog.addEventListener("cancel", (event) => {
      event.preventDefault();
      closeOnboarding();
    });
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) closeOnboarding();
    });
  }
  window.setInterval(() => {
    if (!document.hidden) void loadHealth();
  }, 30000);
  window.setInterval(() => {
    if (!document.hidden && state.route.view === "experiments") {
      void loadMetricsOnly({ silent: true });
    }
  }, 15000);
}

/* --------------------------------------------------------------------- boot */

async function init() {
  initStatic();
  const storedTheme = readStore(STORAGE.theme);
  const prefersDark = window.matchMedia?.("(prefers-color-scheme: dark)")?.matches;
  applyTheme(storedTheme || (prefersDark ? "dark" : "light"));
  state.apiKey = readStore(STORAGE.key) || CONFIG.apiKeyDefault || "dev-api-key";
  state.route = parseHash();
  initConsole();
  bindEvents();
  renderApp();
  const bootPromise = bootstrapData();
  void handleRoute();
  await bootPromise;
  await handleRoute();
  renderApp();
  if (!state.users.length && !state.bootError && !state.onboarding.open) openOnboarding();
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", () => void init(), { once: true });
} else {
  void init();
}

