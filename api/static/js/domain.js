/* Domain metadata, shared formatting helpers and the API console registry. */

export const APP_NAME = "SkillForge";

export const CATEGORIES = [
  { name: "Programming", slug: "programming", short: "Code" },
  { name: "Data", slug: "data", short: "Data" },
  { name: "AI & ML", slug: "ai", short: "AI & ML" },
  { name: "Web", slug: "web", short: "Web" },
  { name: "Backend", slug: "backend", short: "Backend" },
  { name: "Cloud & DevOps", slug: "cloud", short: "Cloud" },
];

const CATEGORY_MAP = new Map(CATEGORIES.map((category) => [category.name, category]));

export function categoryMeta(name) {
  return CATEGORY_MAP.get(name) || { name: name || "General", slug: "general", short: name || "General" };
}

export const COMPONENTS = [
  {
    key: "content",
    label: "Content match",
    short: "Content",
    description: "Direct relevance to your goals, skills and profile.",
  },
  {
    key: "collaborative",
    label: "Similar learners",
    short: "Collaborative",
    description: "Learners with overlapping taste engaged with this resource.",
  },
  {
    key: "item_similarity",
    label: "Related to your history",
    short: "Similar items",
    description: "Closely related to resources you have already explored.",
  },
  {
    key: "knowledge_graph",
    label: "Skill graph",
    short: "Skill graph",
    description: "Strengthens adjacent skills through prerequisite and co-occurrence links.",
  },
  {
    key: "popularity",
    label: "Popularity",
    short: "Popularity",
    description: "How broadly and positively learners engage with this resource.",
  },
  {
    key: "quality",
    label: "Quality & fit",
    short: "Quality",
    description: "Rating strength, level fit and preferred category alignment.",
  },
  {
    key: "freshness",
    label: "Freshness",
    short: "Freshness",
    description: "How recently the resource joined the catalogue.",
  },
];

export const COMPONENT_MAP = new Map(COMPONENTS.map((component) => [component.key, component]));

export const FALLBACK_VARIANT_WEIGHTS = {
  control: {
    content: 0,
    collaborative: 0,
    item_similarity: 0,
    knowledge_graph: 0,
    popularity: 0.85,
    quality: 0.1,
    freshness: 0.05,
  },
  treatment: {
    content: 0.37,
    collaborative: 0.25,
    item_similarity: 0.17,
    knowledge_graph: 0.05,
    popularity: 0.1,
    quality: 0.03,
    freshness: 0.03,
  },
};

export const INTERACTION_META = {
  view: { label: "Viewed", verb: "View" },
  click: { label: "Clicked", verb: "Click" },
  like: { label: "Liked", verb: "Like" },
  dislike: { label: "Not interested", verb: "Not interested" },
  bookmark: { label: "Saved", verb: "Save" },
  enroll: { label: "Started", verb: "Start learning" },
  rate: { label: "Rated", verb: "Rate" },
  complete: { label: "Completed", verb: "Complete" },
  skip: { label: "Skipped", verb: "Skip" },
};

export const LEVELS = ["beginner", "intermediate", "advanced"];

/* ------------------------------------------------------------------ format */

export function esc(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

export function initials(name) {
  const parts = String(name || "")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (!parts.length) return "SF";
  const letters = parts.length === 1 ? parts[0].slice(0, 2) : parts[0][0] + parts[parts.length - 1][0];
  return letters.toUpperCase();
}

const ACRONYMS = new Map(
  ["sql", "ai", "ml", "api", "css", "html", "nlp", "llm", "ui", "ux", "ci", "cd", "aws", "json", "rest", "http", "https", "ssr", "seo"].map(
    (term) => [term, term.toUpperCase()],
  ),
);

export function titleCase(value) {
  return String(value || "")
    .replace(/[_-]+/g, " ")
    .replace(/\b\w+/g, (word) => {
      const lower = word.toLowerCase();
      if (ACRONYMS.has(lower)) return ACRONYMS.get(lower);
      return lower.charAt(0).toUpperCase() + lower.slice(1);
    });
}

export function skillLabel(value) {
  return titleCase(String(value || "").replace(/-/g, " "));
}

export function formatDuration(minutes) {
  const value = Math.max(0, Math.round(Number(minutes) || 0));
  if (value < 60) return `${value} min`;
  const hours = Math.floor(value / 60);
  const mins = value % 60;
  return mins ? `${hours}h ${mins}m` : `${hours}h`;
}

export function formatNumber(value) {
  const numeric = Number(value) || 0;
  if (Math.abs(numeric) >= 1000000) return `${(numeric / 1000000).toFixed(1)}M`;
  if (Math.abs(numeric) >= 10000) return `${(numeric / 1000).toFixed(1)}k`;
  return numeric.toLocaleString("en-US");
}

export function formatPct(value, digits = 1) {
  const numeric = Number(value) || 0;
  return `${(numeric * 100).toFixed(digits)}%`;
}

export function formatScore(score) {
  return Math.round(Math.max(0, Math.min(1, Number(score) || 0)) * 100);
}

export function formatDateTime(iso) {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

export function formatClock(date = new Date()) {
  return date.toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit" });
}

export function formatUptime(seconds) {
  const total = Math.max(0, Math.round(Number(seconds) || 0));
  if (total < 60) return `${total}s`;
  if (total < 3600) return `${Math.floor(total / 60)}m ${total % 60}s`;
  const hours = Math.floor(total / 3600);
  const mins = Math.floor((total % 3600) / 60);
  if (hours < 24) return `${hours}h ${mins}m`;
  return `${Math.floor(hours / 24)}d ${hours % 24}h`;
}

export function formatMs(value, digits = 1) {
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return "—";
  if (numeric >= 1000) return `${(numeric / 1000).toFixed(2)} s`;
  return `${numeric.toFixed(digits)} ms`;
}

export function greeting() {
  const hour = new Date().getHours();
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}

export function slugify(value) {
  return String(value || "")
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

export function clamp(value, min, max) {
  return Math.max(min, Math.min(max, value));
}

export function normalizeWeights(weights) {
  const entries = Object.entries(weights || {});
  const total = entries.reduce((sum, [, value]) => sum + (Number(value) || 0), 0);
  if (!total) return {};
  return Object.fromEntries(entries.map(([key, value]) => [key, (Number(value) || 0) / total]));
}

/* ------------------------------------------------------ API console registry */

export const API_GROUPS = [
  "Public compatibility",
  "Recommendations",
  "Feedback",
  "Users",
  "Catalog",
  "Experiments",
  "System",
];

export const API_ENDPOINTS = [
  {
    id: "public-health",
    group: "Public compatibility",
    name: "Health check",
    method: "GET",
    path: "/health",
    auth: false,
    description: "Liveness probe with database status, version and uptime. No API key required.",
    query: {},
    body: null,
  },
  {
    id: "public-recommend",
    group: "Public compatibility",
    name: "Get recommendations",
    method: "GET",
    path: "/recommend/{user_id}",
    auth: false,
    description: "Assignment-compatible route. Accepts limit (or k), variant and refresh.",
    pathParams: { user_id: "1" },
    query: { limit: "5" },
    body: null,
  },
  {
    id: "public-feedback",
    group: "Public compatibility",
    name: "Record feedback (aliases)",
    method: "POST",
    path: "/feedback",
    auth: false,
    description: "Assignment-compatible feedback route accepting content_id / type / rating aliases.",
    query: {},
    body: { user_id: 1, content_id: 6, type: "like", context: { source: "api-console" } },
  },
  {
    id: "public-metrics",
    group: "Public compatibility",
    name: "Basic metrics",
    method: "GET",
    path: "/metrics",
    auth: false,
    description: "Assignment-compatible metrics snapshot without authentication.",
    query: {},
    body: null,
  },
  {
    id: "recs-get",
    group: "Recommendations",
    name: "Get recommendations for a learner",
    method: "GET",
    path: "/api/v1/recommendations/{user_id}",
    auth: true,
    description: "Ranked, explained recommendations with A/B variant assignment and response cache.",
    pathParams: { user_id: "1" },
    query: { k: "5", refresh: "false" },
    body: null,
  },
  {
    id: "recs-post",
    group: "Recommendations",
    name: "Create recommendations (profile aware)",
    method: "POST",
    path: "/api/v1/recommendations",
    auth: true,
    description: "Warm, cold-start or anonymous profile recommendation request.",
    query: {},
    body: {
      user_id: 1,
      k: 5,
      profile: { desired_skills: ["sql", "python"], experience_level: "beginner" },
    },
  },
  {
    id: "similar",
    group: "Recommendations",
    name: "Similar items",
    method: "GET",
    path: "/api/v1/items/{item_id}/similar",
    auth: true,
    description: "Item-to-item similarity with shared skills.",
    pathParams: { item_id: "5" },
    query: { k: "5" },
    body: null,
  },
  {
    id: "feedback",
    group: "Feedback",
    name: "Record feedback",
    method: "POST",
    path: "/api/v1/feedback",
    auth: true,
    description: "Persist an interaction, update learner signals and invalidate cached picks.",
    query: {},
    body: {
      user_id: 1,
      item_id: 6,
      interaction_type: "bookmark",
      context: { source: "api-console" },
    },
  },
  {
    id: "users-list",
    group: "Users",
    name: "List learners",
    method: "GET",
    path: "/api/v1/users",
    auth: true,
    description: "Paginated learner directory.",
    query: { limit: "10", offset: "0" },
    body: null,
  },
  {
    id: "users-create",
    group: "Users",
    name: "Create learner",
    method: "POST",
    path: "/api/v1/users",
    auth: true,
    description: "Onboard a new learner for cold-start recommendations.",
    query: {},
    body: {
      name: "New Learner",
      email: "new.learner@example.com",
      role: "learner",
      experience_level: "beginner",
      desired_role: "Data Analyst",
      desired_skills: ["sql", "python"],
      preferred_categories: ["Data"],
      skills: [{ skill: "sql", proficiency: 0.15, interest: 0.8 }],
    },
  },
  {
    id: "user-profile",
    group: "Users",
    name: "Learner profile",
    method: "GET",
    path: "/api/v1/users/{user_id}/profile",
    auth: true,
    description: "Profile, skill signals, interaction stats and A/B assignment.",
    pathParams: { user_id: "1" },
    query: {},
    body: null,
  },
  {
    id: "items",
    group: "Catalog",
    name: "Browse catalogue",
    method: "GET",
    path: "/api/v1/items",
    auth: true,
    description: "Filter items by category or difficulty.",
    query: { limit: "10", offset: "0" },
    body: null,
  },
  {
    id: "graph",
    group: "Catalog",
    name: "Skill knowledge graph",
    method: "GET",
    path: "/api/v1/knowledge-graph",
    auth: true,
    description: "Skill nodes plus prerequisite and co-occurrence edges.",
    query: {},
    body: null,
  },
  {
    id: "learning-path",
    group: "Catalog",
    name: "Skill learning path",
    method: "GET",
    path: "/api/v1/skills/{skill_ref}/learning-path",
    auth: true,
    description: "Prerequisite chain and related skills for a skill slug or name.",
    pathParams: { skill_ref: "machine-learning" },
    query: {},
    body: null,
  },
  {
    id: "experiments",
    group: "Experiments",
    name: "Experiment summary",
    method: "GET",
    path: "/api/v1/experiments",
    auth: true,
    description: "Online A/B summary, learner participation and variant ranking configuration.",
    query: {},
    body: null,
  },
  {
    id: "evaluation",
    group: "Experiments",
    name: "Offline evaluation",
    method: "GET",
    path: "/api/v1/evaluation",
    auth: true,
    description: "Offline Precision@5, Recall@5 and NDCG@5 for treatment, control and baselines.",
    query: {},
    body: null,
  },
  {
    id: "assignment",
    group: "Experiments",
    name: "Check learner assignment",
    method: "GET",
    path: "/api/v1/experiments/assignment/{user_id}",
    auth: true,
    description: "Deterministic SHA-256 variant assignment for a learner.",
    pathParams: { user_id: "1" },
    query: {},
    body: null,
  },
  {
    id: "v1-metrics",
    group: "System",
    name: "Detailed metrics",
    method: "GET",
    path: "/api/v1/metrics",
    auth: true,
    description: "Latency percentiles, endpoint timings, cache and engine statistics.",
    query: {},
    body: null,
  },
  {
    id: "cache-clear",
    group: "System",
    name: "Clear response cache",
    method: "POST",
    path: "/api/v1/cache/clear",
    auth: true,
    description: "Flush cached recommendations and drop the catalog snapshot.",
    query: {},
    body: null,
  },
];

export const API_ENDPOINT_MAP = new Map(API_ENDPOINTS.map((endpoint) => [endpoint.id, endpoint]));
