# SkillForge Recommendation System — Research, Analysis, Plan & Specification

**Project:** Complete Recommendation System with API (HiDevs Day 30 capstone)
**Repository root:** `/workspaces/Complete-Recommendation-System-with-API_HiDevs`
**Document date:** 2026-12-27
**Status:** Implemented, tested and documented; ready for submission.

This document captures the **research → analysis → plan → spec** phases and closes with
the **build → test → docs** evidence. It is the single source of truth for what was
required, what existed, what changed, and how each requirement is verified.

---

## 1. Research

### 1.1 Assignment requirements

The HiDevs Day 30 capstone asks for a complete recommendation system with an API. The
required deliverables were identified as:

| # | Requirement | Acceptance signal |
|---|---|---|
| R1 | SQLite database with relationships / repository pattern | At least six tables: `users`, `content`, `skills`, `user_skills`, `content_skills`, `interactions` |
| R2 | Recommendation engine | Similarity, candidate generation, hybrid scoring, cold-start handling, real-time feedback |
| R3 | REST API with the four core endpoints | `GET /health`, `GET /recommend/<user_id>`, `POST /feedback`, `GET /metrics` |
| R4 | Proper error handling | `404` unknown user, `400`/`422` bad request, consistent error envelope |
| R5 | Request logging & request ID tracing | Request ID and trace ID propagated through responses/logs |
| R6 | Sample dataset | ≥10 users, ≥20 content items, deterministic seed |
| R7 | Offline evaluation report | Precision@5, Recall@5, NDCG@5 with at least one result table/chart |
| R8 | Performance validation | Recommendation response <200 ms; simulate 10 concurrent users and write a performance report |
| R9 | Unit tests | ≥80% coverage of core logic (`data`, `engine`, `api`) |
| R10 | Required project layout | `data/{database,models,repositories}.py`, `engine/{orchestrator,similarity,candidate_gen,scorer,evaluator}.py`, `api/app.py`, `tests/{test_data,test_engine,test_api}.py`, `scripts/{seed_data,evaluate}.py`, `requirements.txt`, `README.md` |
| R11 | Submission artifacts | Complete code, `README.md`, `evaluation_report.md`, `postman_collection.json`, 2-minute demo/screenshots, ZIP |
| R12 | Stretch goals | Caching, API-key auth, Docker, metrics, logging/tracing, A/B testing, skill knowledge graph, real-time personalization, dashboard, cloud deployment notes |

A pasted generic "Build Gen AI Solution Step by Step" checklist (RAG, chunking, embeddings,
LLM, UI, testing) was also provided. It is **not** a recommender-system requirement; its
relevance and overlap are mapped in [Section 9](#9-scope-note-rag-steps-17).

### 1.2 Domain research (recommender systems)

- **Hybrid recommendation** reduces the weaknesses of any single strategy: content matching
  handles cold items, collaborative filtering captures collective behaviour, item-item
  similarity powers "more like this", and popularity/quality handles the coldest users.
- **Cold start** is split into three cases: anonymous/no profile (popularity + exploration),
  onboarding profile (skills/categories/experience), and existing learners with zero
  interactions (profile-derived signals).
- **Knowledge graph** over skills (`prerequisites` plus item co-occurrence) improves recall
  through graph expansion, explains recommendations, and supports prerequisite learning paths.
- **MMR diversity re-ranking** balances relevance and intra-list diversity so a top-K list
  does not repeat near-duplicate topics.
- **Real-time personalization** requires feedback to update user profiles and invalidate
  cached responses immediately.
- **Evaluation** uses leave-one-out holdout, Precision@K, Recall@K, NDCG@K, MAP@K, HitRate,
  catalogue coverage, diversity and novelty. A/B testing compares a popularity control against
  the full hybrid treatment.
- **Performance** for a small/medium catalogue benefits from an in-memory response cache plus
  a thread-safe cached catalog snapshot with TTL and explicit invalidation. Without snapshot
  reuse, concurrent uncached requests re-read all interactions and rebuild similarity
  structures on every call.

### 1.3 Existing repository context (pre-gap audit)

The repository already contained a substantial, flattened implementation at the root:
`data/`, `engine/`, `api/`, `tests/`, `scripts/`, dashboard UI, Docker files, demo
screenshots, `evaluation_report.md`, `postman_collection.json` and a ZIP artifact. It
implemented a hybrid engine, caching, A/B testing, knowledge graph, auth, observability and
evaluation.

However, it had been built around versioned `/api/v1/*` naming and Python attribute names
rather than the assignment vocabulary. A commit-by-commit audit against R1–R12 found the
gaps listed next.

---

## 2. Analysis

### 2.1 Gap audit and resolution

| Gap found in initial audit | Impact | Resolution |
|---|---|---|
| Physical tables were `items` / `item_skills`; assignment asks for `content` / `content_skills` | Schema mismatch with R1 | Renamed SQLAlchemy `__tablename__`, foreign keys and physical columns (`content_id`, `type`, `rating`) in `data/models.py`; kept `Item`/`ItemSkill` class names and API `item_id` compatibility |
| Exact core routes absent (only `/api/v1/recommendations/{user_id}`, `/api/v1/feedback`, `/api/v1/metrics`) | R3 grader calls would 404 | Added public `GET /recommend/{user_id}`, `POST /feedback`, `GET /metrics` sharing handlers with the versioned API |
| Feedback payload rejected `content_id`, `type`, `rating` | R3 client payload compatibility | Added Pydantic `AliasChoices`, `populate_by_name`, `type` defaulting to `rate` when only a rating is supplied, and `rating` → `rate` normalization |
| Response only exposed `item_id` | Assignment vocabulary mismatch | Added computed read-only `content_id` alias on recommendation and feedback responses; canonical fields remain |
| Evaluation CLI only printed K=10 | R7 visibility for K=5 | Updated `scripts/evaluate.py` CLI to print Precision/Recall/NDCG (and coverage/diversity/baselines/cold start) for both K=5 and K=10 |
| No 10-concurrent-user load test | R8 missing | Added `scripts/load_test.py` (self-contained seeded server, barrier-synchronized warm-cache and cache-bypass phases, percentiles, errors, report) and generated `load_test_report.md` |
| Uncached concurrent load was too slow (~957 ms P95) | R8 failure under `refresh=true` | Added thread-safe cached catalog snapshot (TTL 60 s, invalidated on feedback/cache clear) and similarity caches; bypass P95 fell to ~128 ms (under the 200 ms target) |
| No explicit research/plan/spec artifact | Deliverable clarity | Added this `SPEC.md` |
| Docs, Postman, demo, ZIP not aligned with compatibility routes/table names | Submission consistency | Updated README, Postman collection, demo script/scripted demo and rebuilt/verified the ZIP |
| Frontend was a single-file utility dashboard with minimal mobile, theming or exploration UX | Production-level presentation and usability | Rebuilt `api/static/` as a self-hosted editorial workspace: five hash-routed views (Discover, Library, Skill map, Experiments, API console), design system with light/dark themes, self-hosted fonts, command palette, 3-step onboarding dialog, resource drawer, toasts, skeletons and responsive mobile layout; FastAPI mounts `/static`; covered by static-asset API test and Playwright QA |
| `GET /api/v1/users` used N+1 SQLite queries per learner for skills and event counts | Slow user directory / audit latency issue | Eager-loaded `User.skills → UserSkill.skill` via `selectinload` and added grouped `InteractionRepository.user_event_counts()`; two fixed batched queries instead of per-user queries; warm `/api/v1/users?limit=200` ~10–20 ms and `/recommend/{id}` ~3–5 ms |
| Browser loopback latency ~450 ms looked unexplained next to fast server timing | Hard to separate server work from browser/network queueing | Middleware also emits `Server-Timing: app;dur=...`; frontend parses server timing and shows **Server** vs browser **Round-trip** / **Overhead** in sidebar health and API console. Diagnosis: the first page load opens ~10 parallel fetches over HTTP/1.1 and waits for `networkidle`, so browser connection queueing/scheduling and concurrent request contention inflate wall-clock timing; single-request server time is 1–20 ms (up to ~160 ms during the concurrent burst) and warm direct `fetch("/health")` is ~7 ms round-trip / ~3 ms server |
| Unmatched unknown-route 404 probes (e.g. `/v1/models`) polluted API `error_rate` and endpoint stats | Misleading operational metrics | `MetricsCollector` tracks `unmatched_404_total` separately and excludes unmatched routes from registered totals/errors/latency/endpoints; matched API 404s (unknown user/item) still count as errors. Snapshots include `snapshot_at` |
| Offline evaluation only existed as Markdown/CLI output | Experiments UI could not show live precision/recall/NDCG | Committed deterministic `evaluation_metrics.json` (from `scripts/evaluate.py --json-output`), cached `RecommendationEngine.get_offline_evaluation()` and protected `GET /api/v1/evaluation`; Experiments page renders Precision@5 / Recall@5 / NDCG@5 cards with control/baseline/lift |
| Stale UI copy and small UI/UX bugs | Misleading/truncated/odd labels | Library subtitle computed from DB item stats (average duration, count, latest update); Experiments metrics timestamp + 15 s auto-refresh and dynamic participation explanation (5/40 excluded for 0 feedback); acronym-aware goal badges (`SQL`); table header spacing fix (`Treatment` / `Treatment share`); full skill map breadcrumb; API console description updates on path edits; removed `dev-api-key` from public OpenAPI description |

### 2.2 Architectural decisions

- **Keep both API surfaces.** The four assignment-compatible routes are public for easy
  grading/demo calls. The richer `/api/v1/*` surface remains API-key protected for writes,
  profiles, catalog, experiments, cache administration and metrics.
- **Database compatibility at the boundary.** Physical tables use the assignment names
  (`users`, `content`, `skills`, `user_skills`, `content_skills`, `interactions`). Python
  classes stay readable (`Item`, `ItemSkill`), mapped attributes stay `item_id`,
  `interaction_type`, `value`, and Pydantic accepts/delivers both conventions.
- **No seventh table.** A/B assignment is deterministic SHA-256; the knowledge graph is
  derived from `skills.prerequisites` and `content_skills` co-occurrence.
- **Thread-safe in-process caches.** Response cache is TTL+LRU with prefix invalidation and
  deep-copied payloads. Catalog snapshot + similarity caches are invalidated on feedback and
  cache clear. Single-worker deployment keeps caches coherent; post-scale notes recommend
  Redis/Postgres.
- **Explainability by default.** Every recommendation includes reasons, matched skills,
  recall sources, component scores, rank and score.

---

## 3. Plan (execution order)

The work was executed in the requested order:

1. **Research** — read the assignment, mapped R1–R12, reviewed existing repo structure and
   domain approaches.
2. **Analysis** — audited every requirement against code, routes, schema, tests, reports and
   deliverables; identified the gaps in Section 2.1; measured our pipeline performance and
   located the uncached-load bottleneck.
3. **Plan** — prioritized: spec → schema/API compatibility → feedback aliases/tests →
   performance/load test → evaluation K=5 CLI → documentation/Postman/demo → full
   verification → ZIP rebuild.
4. **Spec** — this document (schema, API, algorithm, NFRs, acceptance criteria, scope note).
5. **Build** — implemented schema rename, aliases, compatibility routes, snapshot/similarity
   caching, load-test script, evaluator CLI improvements.
6. **Test** — unit/integration suite, coverage threshold, evaluation report, live load test,
   demo script, Docker config validation, extracted-ZIP verification.
7. **Docs** — README, SPEC, evaluation/load reports, Postman, demo script/screenshots, ZIP.
8. **UI/UX redesign** — planned and built the editorial workspace frontend from scratch
   (design tokens, views, charts, API console, onboarding, themes, responsive layouts), verified
   desktop/mobile and light/dark flows with Playwright, then refreshed screenshots and docs.
9. **Audit fixes & hardening** — eliminated N+1 user listing queries, added batched stats and
   participation data, exposed `Server-Timing` and server-vs-round-trip UI timing, separated
   unmatched-404 probe metrics, added `GET /api/v1/evaluation` backed by
   `evaluation_metrics.json`, refreshed stale UI copy, fixed acronym/table/breadcrumb/console
   issues, added regression and latency tests, and verified all views in a live browser.

---

## 4. Functional Specification

### 4.1 Actors and use cases

| Actor | Use case | Surface |
|---|---|---|
| Grader / evaluator | Call the four core endpoints without complex setup | Public compatibility routes |
| Learner | Get personalized recommendations, give feedback | `/recommend/{user_id}`, `/feedback`, dashboard |
| New visitor | Cold-start recommendations from onboarding skills/profile | `POST /api/v1/recommendations` with `profile` or `/recommend/{id}` for cold learner |
| Content operator | Inspect catalog, similar items, knowledge graph, learning paths | `/api/v1/items*`, `/api/v1/knowledge-graph`, `/api/v1/skills/{ref}/learning-path` |
| Product/A-B analyst | Inspect online experiment summary and variant assignment | `/api/v1/experiments*` |
| Operator | Health, metrics, cache clear, tracing/logs | `/health`, `/metrics`, `/api/v1/metrics`, `/api/v1/cache/clear` |

### 4.2 Database schema (SQLite via SQLAlchemy 2.x)

Mermaid data-model / pipeline overview:

```mermaid
flowchart LR
    U["users"] --> US["user_skills"]
    S["skills"] --> US
    S --> CS["content_skills"]
    C["content"] --> CS
    U --> I["interactions"]
    C --> I
    CS --> KG["Skill knowledge graph"]
    KG --> Recall["Multi-channel candidate recall"]
    US --> Recall
    I --> Recall
    Recall --> Score["Hybrid scorer + MMR"]
    Score --> API["FastAPI compat + /api/v1 routes"]
```

Six tables, exact assignment names:

| Table | Purpose | Columns / constraints |
|---|---|---|
| `users` | Learner profiles | `id` PK, `name`, `email` UNIQUE, `role`, `experience_level`, `desired_role`, `desired_skills` JSON, `preferred_categories` JSON, timestamps |
| `skills` | Canonical skill catalog / KG nodes | `id` PK, `name`, `slug` UNIQUE, `category`, `description`, `prerequisites` JSON |
| `content` | Learning resources (courses, labs, guides) | `id` PK, `title`, `description`, `category`, `difficulty`, `provider`, `duration_minutes`, `rating`, `rating_count`, `popularity`, `tags` JSON, `is_active`, `created_at` |
| `user_skills` | Proficiency/interest per learner-skill | `id` PK, `user_id` FK → `users.id`, `skill_id` FK → `skills.id`, `proficiency` ∈ [0,1], `interest` ∈ [0,1], `source`, `updated_at`, unique `(user_id, skill_id)` |
| `content_skills` | Weighted skill coverage per content item | `content_id` FK → `content.id`, `skill_id` FK → `skills.id`, `weight`, composite PK `(content_id, skill_id)` |
| `interactions` | Feedback and behavioural events | `id` PK, `user_id` FK → `users.id`, `content_id` FK → `content.id`, `type` (`view`/`click`/`like`/`dislike`/`bookmark`/`enroll`/`rate`/`complete`/`skip`), `rating` (1–5 for `rate`, optional numeric payload otherwise), `variant`, `context` JSON, `created_at` (event `weight` is computed from `type`/`rating`, not stored) |

Python class names remain readable (`Item` for table `content`, `ItemSkill` for table
`content_skills`), and mapped attribute names are `item_id` (physical `content_id`),
`interaction_type` (physical `type`) and `value` (physical `rating`) so existing
engine/repository code and API fields remain stable. The repository layer exposes
`repos.users`, `repos.skills`, `repos.items` (table `content`), `repos.user_skills`,
`repos.item_skills` (table `content_skills`) and `repos.interactions`, with `NotFoundError` /
`ConflictError` domain errors.

**Signed interaction weights:** `view 0.25`, `click 0.40`, `bookmark 0.90`, `like 1.00`,
`enroll 1.50`, `complete 2.00`, `skip -0.50`, `dislike -1.50`; `rate` maps 1–5 stars to
`(value − 3) × 0.75` (1★ → −1.5, 3★ → 0, 5★ → +1.5).

### 4.3 Seed dataset

`python scripts/seed_data.py --reset` (default seed `42`) creates deterministically:

- **40 learners** (35 warm, 5 cold-start: IDs 8, 16, 24, 32, 39) — exceeds ≥10.
- **14 skills** across 6 categories with prerequisite chains.
- **44 active learning content items** — exceeds ≥20.
- **113 content-skill links**, **216 user-skill rows**, **~1,011 interactions**.

Seeding is idempotent unless `--reset` is passed; `AUTO_SEED=true` seeds an empty database on
startup.

### 4.4 API contract

#### Public assignment-compatible endpoints (no API key)

| Method | Path | Behaviour |
|---|---|---|
| GET | `/health` | Liveness, DB connectivity, version, uptime; returns `{"status": "healthy", ...}` |
| GET | `/recommend/{user_id}` | Recommendations for an existing learner. Query: `limit` (default 10, 1–50) or `k` (alias overriding `limit`), optional `variant=control\|treatment`, `refresh=true` to bypass response cache. Unknown user → `404`; invalid ID/limit → validation error (`422`, `{"error": ...}`). |
| POST | `/feedback` | Records feedback and applies real-time personalization; returns `201`. Accepts assignment field names `content_id`, `type`, `rating` **and** canonical `item_id`, `interaction_type`, `value`. `rating` without `type` implies `type=rate`; `type="rating"` normalizes to `rate`. Unknown user/content → `404`; invalid payload → `422`. |
| GET | `/metrics` | Request counts/error rate, latency percentiles, per-endpoint stats, cache/engine stats, app/experiment metadata |

Recommendation response (excerpt):

```json
{
  "user_id": 1,
  "k": 5,
  "variant": "treatment",
  "strategy": "hybrid_personalized",
  "cold_start": false,
  "cache_hit": false,
  "recommendations": [
    {
      "item_id": 12,
      "content_id": 12,
      "title": "...",
      "score": 0.82,
      "rank": 1,
      "reasons": ["Matches your interest in ..."],
      "matched_skills": ["python"],
      "candidate_sources": ["content", "knowledge_graph"],
      "component_scores": {"content": 0.7, "collaborative": 0.2, "...": 0.0}
    }
  ]
}
```

Feedback request examples (both accepted on `/feedback`, `/api/v1/feedback`):

```json
{"user_id": 1, "content_id": 4, "type": "like", "context": {"source": "demo"}}
{"user_id": 1, "content_id": 5, "rating": 5}
{"user_id": 1, "item_id": 5, "interaction_type": "rate", "value": 5}
```

Validation rules: `interaction_type` one of the nine kinds; `rate` requires 1–5; non-rating
types accept optional finite non-negative value; `context` ≤30 keys; strict extra fields
rejected. Feedback response includes `interaction_id`, `user_id`, `item_id`/`content_id`,
`weight`, `variant`, `profile_updated`, `updated_skills`, `cache_entries_invalidated`.

#### Versioned protected endpoints (`X-API-Key` or `Authorization: Bearer`)

| Method | Path | Description |
|---|---|---|
| POST | `/api/v1/recommendations` | Warm user, cold-start learner, or anonymous onboarding profile (strict request schema) |
| GET | `/api/v1/recommendations/{user_id}` | Recommendations for learner (`?k=&variant=&refresh=`) |
| POST | `/api/v1/feedback` | Canonical feedback recording; same alias support |
| POST/GET | `/api/v1/users` | Create/list learners; create returns `cold_start: true`, list includes batched skills, event counts and `cold_start` flags |
| GET | `/api/v1/users/{user_id}/profile` | Profile, skill signals, interaction stats, assigned variant |
| GET | `/api/v1/items` | Browse catalog (`category`, `difficulty`, `limit`, `offset`) with aggregate `stats` (count, average duration, latest update) |
| GET | `/api/v1/items/{item_id}/similar` | Similar learning items (`?k=&refresh=`) |
| GET | `/api/v1/knowledge-graph` | Skill graph nodes, weighted edges, stats |
| GET | `/api/v1/skills/{skill_ref}/learning-path` | Prerequisite path + related skills (slug or name) |
| GET | `/api/v1/experiments` | Online A/B summary + variant configs + learner `participation` (excluded learners/reasons) |
| GET | `/api/v1/experiments/assignment/{user_id}` | Deterministic variant assignment |
| GET | `/api/v1/evaluation` | Cached offline Precision@5, Recall@5, NDCG@5 and variant comparison from `evaluation_metrics.json` |
| GET | `/api/v1/metrics` | Full metrics (same payload as `/metrics`) including `snapshot_at` and `unmatched_404_total` |
| POST | `/api/v1/cache/clear` | Clear response cache + catalog snapshot |

Other public routes: `/` (dashboard), `/docs`, `/redoc`, `/openapi.json`.

#### Error model

All errors use a consistent envelope with request correlation:

```json
{"error": {"code": "not_found", "message": "User 999999 was not found", "request_id": "..."}}
```

| Status | Code | Trigger |
|---|---|---|
| 400 | `validation_error` | Engine-level validation (e.g. unknown skill on onboarding) |
| 401 | `unauthorized` | Missing/invalid API key on `/api/v1/*` |
| 404 | `not_found` | Unknown learner, item, skill or route |
| 405 | `method_not_allowed` | Unsupported method |
| 409 | `conflict` | Duplicate email |
| 422 | `validation_error` | Request schema/path/query validation |
| 500 | `internal_server_error` | Unexpected failure (details logged, not leaked) |
| 503 | `service_unavailable` | DB health failure |

### 4.5 Recommendation algorithm

1. **Catalog snapshot** — thread-safe cached snapshot of skills, active/inactive content,
   content-skill links, interactions, item feature vectors, positive user-item matrix,
   knowledge graph and similarity engine. TTL 60 s; invalidated on feedback or cache clear.
2. **Knowledge graph** — prerequisite edges (weight 0.9) + undirected co-occurrence edges
   from shared content items.
3. **Similarity** — pure-Python sparse cosine similarity over item skill vectors and
   user-item matrix; cached pairwise item similarity, similar items and similar users.
4. **Candidate recall (multi-channel)** — content skill matching, KG 2-hop expansion,
   user-based collaborative filtering, item-based collaborative filtering, popularity/quality
   fallback (also cold start), deterministic SHA-256 exploration filler.
5. **Hybrid scoring** — seven components (`content`, `collaborative`, `item_similarity`,
   `knowledge_graph`, `popularity`, `quality`, `freshness`) weighted by active A/B variant
   (`treatment`: 0.37/0.25/0.17/0.05/0.10/0.03/0.03; `control`: popularity 0.85, quality
   0.10, freshness 0.05), minus dislike/negative-skill penalties.
6. **MMR diversity re-ranking** — treatment applies Maximal Marginal Relevance with
   skill/category similarity (`diversity_lambda=0.95`; control 1.0).
7. **Format + cache** — ranks, reasons, matched skills, sources, component scores; response
   cache TTL 300 s, LRU bounded, deep copies.

Warm recommendations exclude items the learner has already interacted with; negative
feedback immediately re-ranks/removes affected content. Cold start strategies:
`cold_start_popularity` (anonymous, no profile), `cold_start_profile` (onboarding profile or
zero-interaction learner), `hybrid_personalized` (warm learner).

### 4.6 A/B testing and knowledge graph

- Deterministic SHA-256 assignment of `salt:user_id` (salt `skillforge-ab-v1`, 50/50
  control/treatment); anonymous profiles hashed from payload digest. Every interaction stores
  its variant. `GET /api/v1/experiments` aggregates events, users, positive/negative rates and
  average signal descriptively, plus `participation` (40 total learners, 35 participating, 5
  excluded who have zero feedback events). Offline ranking comparison is served by
  `GET /api/v1/evaluation` from `evaluation_metrics.json` (treatment P@5 0.1086 / R@5 0.5429 /
  NDCG@5 0.3604).
- KG nodes = skills; edges = prerequisite (weight 0.9) and co-occurrence. Used for recall,
  explanations, graph API and learning path (e.g. `machine-learning`: `python → statistics →
  machine-learning`).

### 4.7 Observability

Middleware sets/propagates `X-Request-ID` and `X-Trace-ID`, adds `X-Process-Time-Ms` and
`Server-Timing: app;dur=<ms>`, emits structured JSON request logs (`event=http_request`), and
records totals, status classes, latency quantiles (mean/P50/P95/P99/max), per-endpoint stats,
`snapshot_at` and error rate available at `/metrics` and `/api/v1/metrics`. Unmatched/unknown-route
404 probes (e.g. `/v1/models`) increment only `unmatched_404_total` and are excluded from registered
API totals/errors/latency/endpoints; matched API 404s still count as errors. The frontend parses
`Server-Timing`/`X-Process-Time-Ms` and shows **Server** time separately from browser
**Round-trip** time in the sidebar health card and API console; the initial ~450 ms loopback
observation was diagnosed as browser HTTP/1.1 connection queueing/scheduling plus concurrent
request contention during the ~10-request parallel bootstrap (and Playwright's 500 ms
`networkidle` wait); single-request server time is 1–20 ms, up to ~160 ms during the concurrent
burst, and warm direct fetches complete in ~3–20 ms.

### 4.8 Frontend workspace (UI/UX)

The dashboard at `/` is a production-style, self-hosted single-page workspace delivered from
`api/static/` (HTML shell, CSS design system, native ES modules, self-hosted `woff2` fonts, SVG
favicon). It requires no build step, no Node runtime and no external CDN, so it works offline or on
an air-gapped deployment and auto-connects with `dev-api-key` (editable in settings, stored in
`localStorage`).

**Visual system.** Warm editorial workspace: parchment canvas, white surfaces, ink typography,
cobalt primary actions, persimmon accent, category-specific SVG cover art and a seven-colour
scoring palette. Full light and dark themes follow `prefers-color-scheme` on first visit and persist
manual choices. Typography is Instrument Sans (UI), Instrument Serif (display) and JetBrains Mono
(data/code), bundled under the SIL Open Font License (`api/static/fonts/LICENSE.md`).

**Views (hash routed).**

| Route | View | Highlights |
|---|---|---|
| `#/discover` | Discover | Greeting + learner context, top-pick feature card with cover art, match score, reasons, composition bar, inline like/save/dismiss; ranked shortlist; profile rail (events, goal chips, top skill signals); ranking-model weight card |
| `#/library` | Library | 44 resources as category cover cards; live search across title/skill/provider/tags; category, difficulty and sort filters; summary computed from DB stats (average duration, count, latest update); opens the shared resource drawer |
| `#/skills` | Skill map | SVG knowledge graph with prerequisite/co-occurrence edges, node selection, search highlighting, prerequisite-only toggle, learning-path and related-skill inspector, resource links and skill directory; full non-truncated breadcrumb; deep links (`#/skills/{slug}`) |
| `#/experiments` | Experiments | Offline Precision@5 / Recall@5 / NDCG@5 cards (treatment vs control/baseline + lift), control vs treatment cards, Wilson 95% CI chart, two-proportion z-test (client-side), dynamic excluded-learner explanation (5/40 with 0 feedback), variant weight comparison, interaction mix, deterministic assignment checker, auto-refreshing timestamped operational metrics and endpoint timing table |
| `#/playground` | API console | Catalogue of 19 public + keyed endpoints grouped by area; path/query/body request builder with live preset/custom description; URL preview; highlighted JSON response with status, server/round-trip/overhead timing and request/trace IDs; cURL/JavaScript/Python snippets; copy and replayable history; deep links (`#/playground/{endpoint}`) |

**Interaction model.** Slide-over resource drawer (why it surfaced, score composition that
reconciles weighted component contributions against any negative-feedback penalty, similar items,
feedback buttons and 5-star rating); searchable learner switcher; 3-step onboarding modal
(profile → goals → review) that creates a real learner via `POST /api/v1/users` and shows cold-start
picks; command palette (`⌘K`/`Ctrl+K` or `/`) over views, skills, resources and actions; settings
popover (API key reveal/save, connection test, keyed-route guidance); toast notifications; loading
skeletons, empty states and retryable error states. Theme, API key and active learner persist in
`localStorage`.

**Accessibility & responsiveness.** Native `<dialog>` modal with focus restoration, focus trapping
in drawer/command palette, focus-visible rings, skip link, ARIA labels, reduced-motion support and
semantic landmarks. Below 960 px the sidebar becomes an off-canvas drawer with scrim; grids, tables,
drawer and console stack cleanly down to 390 px. Verified with Playwright across desktop and mobile
viewports in light and dark themes (79 interaction/visual checks: Discover, drawer feedback,
learner switching, command palette, Library filters, Skill map, Experiments/assignment/metrics,
API console send/errors/history/copy, settings & API-key reconnect, theme persistence, onboarding
creation, mobile navigation/overflow).

**Frontend architecture.** `index.html` defines the shell, popovers, overlays, dialog and boot
config. `js/app.js` owns state, routing, loaders, actions and delegated events; `js/views.js` holds
pure view templates; `js/charts.js` computes SVG charts, layout, Wilson intervals and z-tests;
`js/covers.js` renders category artwork; `js/domain.js` holds metadata, formatters and the endpoint
registry; `js/api.js` is the fetch wrapper (auth header, timeout/abort, normalized `ApiError`,
trace metadata); `js/icons.js` the inline SVG icon set. `css/app.css` implements tokens, components
and responsive rules. FastAPI mounts `/static` and serves `/` with `Cache-Control: no-cache`.

---

## 5. Non-Functional Requirements & Measured Results

| NFR | Target | Measured | Evidence |
|---|---|---|---|
| Recommendation response time | <200 ms | Warm cache P95 25.9 ms, cache-bypass P95 128.0 ms (10 concurrent users, 0 errors) | `load_test_report.md` |
| Concurrent users | Simulate 10 | 10 barrier-synchronized workers, 0 errors in both phases | `scripts/load_test.py`, `load_test_report.md` |
| Core test coverage | ≥80% | **99%** across `data/`, `engine/`, `api/` (2,405 statements, 34 missed); 60 tests pass | pytest coverage output |
| Frontend delivery | Offline/self-hosted, responsive, accessible, production polish | No CDN/build step; self-hosted fonts + inline SVG + ES modules; static-asset test; 79-check Playwright QA pass on desktop/mobile and light/dark | `api/static/`, `tests/test_api.py`, Playwright QA |
| Offline quality (K=5) | Precision/Recall/NDCG@5 reported | Treatment P@5 0.1086 / R@5 0.5429 / NDCG@5 0.3604 vs control 0.0514 / 0.2571 / 0.1574 | `evaluation_report.md`, `evaluation_metrics.json`, `GET /api/v1/evaluation` |
| API latency | `/api/v1/users` and `/recommend/{id}` <200 ms | Warm `/api/v1/users?limit=200` ~10–20 ms (batched, non-N+1) and `/recommend/{id}` ~3–5 ms; asserted in tests | `tests/test_api.py`, `tests/test_engine.py` |
| Offline quality (K=10) | Ranking lift vs control | Treatment NDCG@10 0.4325 vs 0.2195; Recall@10 0.7714 vs 0.4571; coverage 1.0 vs 0.8409 | `evaluation_report.md` |
| Dataset size | ≥10 users, ≥20 content | 40 users, 44 content items, 14 skills, 1,011 interactions | `scripts/seed_data.py` |
| Reproducibility | Deterministic | Fixed seed 42; temp seeded DBs for tests/load/eval | scripts/tests |
| Security | API key on versioned API; no secret leaks | Constant-time key comparison, env-configured key, errors don't leak stack traces | `api/app.py`, tests |
| Packaging | Run with no external services | SQLite bundled, Python deps in `requirements.txt`, Docker non-root + healthcheck | `requirements.txt`, `Dockerfile` |

---

## 6. Acceptance Criteria / Traceability Matrix

| Requirement | Implementation | Verification |
|---|---|---|
| R1 six tables, repository pattern | `data/models.py`, `data/repositories.py`, `data/database.py` | `tests/test_data.py` asserts exact table/column names, CRUD, constraints, rollback |
| R2 engine | `engine/{orchestrator,similarity,candidate_gen,scorer,evaluator,knowledge_graph,ab_testing,cache}.py` | `tests/test_engine.py` (20 tests) |
| R3 core endpoints + versioned API | `api/app.py`, `api/schemas.py` | `tests/test_api.py` (28 tests), OpenAPI route test, live demo |
| R4 error handling | exception handlers + Pydantic validators | API tests for 400/401/404/405/409/422/500; compat 404/422 tests |
| R5 logging/tracing | `api/observability.py`, middleware | tracing tests + structured logs |
| R6 dataset | `scripts/seed_data.py` | seed/idempotency tests; report metadata |
| R7 evaluation report | `scripts/evaluate.py`, `engine/evaluator.py`, `evaluation_report.md`, `evaluation_metrics.json`, `GET /api/v1/evaluation` | K=5/K=10 tables, baselines, cold start, latency; CLI prints K=5 explicitly; API payload and Experiments cards verified in tests |
| R8 performance + load test | `scripts/load_test.py`, `load_test_report.md`, snapshot/similarity caches | 10 concurrent users, P95 <200 ms both warm and bypass, 0 errors |
| R9 unit tests ≥80% | `tests/`, `pytest.ini`, `.github/workflows/ci.yml` | 60 passed; 99% core coverage (2,405 statements, 34 missed); CI enforces `--cov-fail-under=80` on Python 3.12 and 3.14 |
| R10 required layout | root `data/`, `engine/`, `api/`, `tests/`, `scripts/` | file tree in README; no nested day folder |
| R11 deliverables | code, README, SPEC, reports, Postman, demo, CI workflows, ZIP | `skillforge-recommendation-system.zip` rebuilt and extracted tests pass; `.github/workflows/ci.yml` covers tests, static checks, eval gates and Docker smoke test |
| R12 stretch goals | cache, auth, Docker, metrics, A/B, KG, real-time feedback, editorial workspace frontend, cloud notes | README + tests + static-asset test + Playwright QA + demo screenshots |

---

## 7. Test & Verification Plan

1. **Unit/integration tests**
   ```bash
   pytest --cov=data --cov=engine --cov=api --cov-report=term-missing
   pytest --cov=data --cov=engine --cov=api --cov-fail-under=80
   ```
   Current: **60 passed**, core coverage **99%** (`api` 98–100%, `data` 99–100%, `engine` 96–100%;
   2,405 statements, 34 missed). Includes regression tests for cold-start learner creation,
   feedback cache invalidation, unmatched-404 metric separation, offline evaluation endpoint,
   experiments participation, batched non-N+1 user listing and <200 ms latency budgets.
2. **Offline evaluation**
   ```bash
   python scripts/evaluate.py
   ```
   Regenerates `evaluation_report.md` and prints K=5/K=10 Precision, Recall, NDCG, coverage,
   diversity, baselines, cold start and latency. Add
   `--json-output evaluation_metrics.json` to refresh the artifact served by
   `GET /api/v1/evaluation`.
3. **Load test (10 concurrent users)**
   ```bash
   python scripts/load_test.py
   ```
   Seeds a temp DB, starts Uvicorn on an ephemeral port, runs warm-cache and `refresh=true`
   bypass phases, writes `load_test_report.md`, exits non-zero if errors or P95 ≥200 ms.
   Can also target an existing server: `--base-url http://localhost:8000`.
4. **Fresh seed + live demo**
   ```bash
   python scripts/seed_data.py --reset
   uvicorn api.app:app --port 8000
   bash demo/demo.sh
   ```
5. **Frontend verification**
   With the server running, exercise all five views, resource drawer feedback, learner switching,
   onboarding creation, command palette, settings/API-key reconnect, theme persistence and the API
   console on desktop (1440×1000) and mobile (390×844), in light and dark themes, watching for
   console errors, failed requests and horizontal overflow. `pytest` also asserts all static
   assets return `200`.
6. **Docker config validation**
   ```bash
   docker compose config
   ```
7. **CI (GitHub Actions)**
   `.github/workflows/ci.yml` runs on pushes/PRs to `main` and manual dispatch: a Python
   3.12/3.14 test matrix with the coverage gate and coverage artifact, static checks
   (`compileall`, `node --check` on frontend modules, JSON/shell/Compose validation, self-hosted
   asset audit), a deterministic offline-evaluation regression job (treatment > control >
   popularity at K=5, treatment > cold start, real-time feedback removal, committed
   `evaluation_metrics.json` matches the fresh run), and a Docker Buildx build + Compose config
   + container smoke test covering `/health`, `/`, static assets, `/docs`, `/openapi.json`,
   public `/recommend/1`, keyed `/api/v1/recommendations/1`, keyed `/api/v1/evaluation` and
   `Server-Timing` headers.
   `.github/dependabot.yml` opens grouped weekly pip, GitHub Actions and Docker update PRs.
8. **ZIP verification**
   Extract the archive to a temp directory and run the test suite there.

---

## 8. Deliverables Inventory

- Code: `data/`, `engine/`, `api/`, `scripts/`.
- Frontend workspace: `api/static/{index.html,favicon.svg}`, `api/static/css/app.css`,
  `api/static/js/{app,api,views,charts,covers,domain,icons}.js`, `api/static/fonts/*.woff2` with
  `LICENSE.md`.
- Tests: `tests/{conftest,test_data,test_engine,test_api}.py`, `pytest.ini`.
- Required docs/reports: `README.md`, `SPEC.md`, `evaluation_report.md`,
  `evaluation_metrics.json`, `load_test_report.md`, `postman_collection.json`,
  `requirements.txt`.
- Demo: `demo/DEMO_SCRIPT.md`, `demo/demo.sh`, `demo/screenshots/` (12 PNGs: dashboard,
  drawer, library, skill-map, experiments, experiments-metrics, api-console, onboarding,
  cold-start, discover-dark, mobile-discover and api-docs).
- Deployment & CI: `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `.env.example`,
  `.github/workflows/ci.yml`, `.github/dependabot.yml`.
- Submission archive: `skillforge-recommendation-system.zip`.

---

## 9. Scope Note: RAG Steps 1–7

The generic "Build Gen AI Solution Step by Step" checklist is **out of scope** for this
recommender capstone: SkillForge does not generate text with an LLM and does not use a RAG
pipeline. Mapping for completeness:

| Generic RAG step | Relevance to this project |
|---|---|
| 1. Define use case / data sources | Overlap: recommendation use case over learners, skills, content, interactions and feedback |
| 2. Data ingestion & chunking | Not applicable as RAG chunking; dataset seeding (`scripts/seed_data.py`) and normalized relational modeling cover data quality |
| 3. Embeddings / vector store | Not required; current similarity is sparse cosine over skill/user-item vectors. Vector embeddings + ANN are listed as future work |
| 4. Retrieval / ranking | Core recommender: multi-channel candidate recall + hybrid scoring + MMR replaces document retrieval |
| 5. LLM generation | Not applicable; explanations are template-generated from component scores and KG paths |
| 6. UI / API | Delivered: FastAPI (compat + versioned API) and self-hosted editorial workspace (no CDN or build step) |
| 7. Testing & deployment | Delivered: pytest/cov, evaluation, load test, Docker, cloud notes |

---

## 10. Risks, Limitations & Next Steps

- **Synthetic data:** offline/online metrics demonstrate pipeline behaviour, not real learner
  preferences; validate on production logs before consequential decisions.
- **Coarse holdout:** one held-out relevant item per user; k-fold/temporal splits would give
  tighter intervals.
- **In-process state:** caches and metrics are per-process; horizontal scaling needs Redis
  and a shared metrics sink, and SQLite should move to Postgres for multi-writer workloads.
- **Small catalog:** pure-Python similarity is fast at 44 items; at large catalogs add
  embeddings/ANN retrieval and precomputed snapshots.
- **Future:** implicit dwell-time signals, bandits for exploration, OpenTelemetry, rate
  limiting, richer skill ontology and admin content tooling.
