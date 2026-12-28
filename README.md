# Complete Recommendation System with API — SkillForge

[![CI](https://github.com/rohitkumarnaidu/Complete-Recommendation-System-with-API_HiDevs/actions/workflows/ci.yml/badge.svg)](https://github.com/rohitkumarnaidu/Complete-Recommendation-System-with-API_HiDevs/actions/workflows/ci.yml)

A production-style capstone recommender for a career-skills learning platform called **SkillForge**.
It combines content-based matching, collaborative filtering, item similarity, a skill knowledge
graph and popularity fallbacks into a cached hybrid ranking engine, exposed through an
authenticated FastAPI service with a self-hosted editorial workspace, real-time feedback, A/B testing,
request tracing, performance metrics, Docker packaging and an offline/online evaluation suite.

Everything lives at the repository root — there is no nested capstone directory. See
[`SPEC.md`](SPEC.md) for the research → analysis → plan → spec record and full requirement
traceability, and the generated [`evaluation_report.md`](evaluation_report.md),
[`evaluation_metrics.json`](evaluation_metrics.json) and
[`load_test_report.md`](load_test_report.md) for measured results.

---

## Table of Contents

- [Highlights & Requirement Checklist](#highlights--requirement-checklist)
- [Architecture](#architecture)
- [Dataset & Database Schema](#dataset--database-schema)
- [Recommendation Pipeline](#recommendation-pipeline)
- [Cold-Start Handling](#cold-start-handling)
- [Real-Time Feedback & Caching](#real-time-feedback--caching)
- [A/B Testing Framework](#ab-testing-framework)
- [Skill Knowledge Graph](#skill-knowledge-graph)
- [Evaluation Summary](#evaluation-summary)
- [Project Structure](#project-structure)
- [Quickstart](#quickstart)
- [Configuration](#configuration)
- [API Reference](#api-reference)
- [Error Handling & Observability](#error-handling--observability)
- [Interactive Dashboard](#interactive-dashboard)
- [Testing & Coverage](#testing--coverage)
- [Continuous Integration](#continuous-integration)
- [Docker](#docker)
- [Demo Artifacts & Postman](#demo-artifacts--postman)
- [Cloud Deployment Notes](#cloud-deployment-notes)
- [Design Decisions, Limitations & Next Steps](#design-decisions-limitations--next-steps)

---

## Highlights & Requirement Checklist

| Area | Delivered |
|---|---|
| SQLite database (6 tables) | `users`, `content`, `skills`, `user_skills`, `content_skills`, `interactions` via SQLAlchemy 2.x in `data/` |
| Recommendation engine | `engine/orchestrator.py` wires similarity, candidate generation, hybrid scoring, MMR diversity and caching |
| REST API (≥3 endpoints) | 14 protected `/api/v1/*` paths (15 operations) plus the 4 public assignment endpoints (`GET /recommend/{user_id}`, `POST /feedback`, `GET /health`, `GET /metrics`), dashboard and docs |
| Cold-start handling | Anonymous popularity fallback, onboarding profile ranking (`strategy=cold_start_profile`), cold learners with zero interactions; learner responses expose `cold_start` |
| Feedback recording | `POST /feedback` (public) and `POST /api/v1/feedback` accept canonical or assignment field names, persist events, update `user_skills` + `desired_skills` in real time and bust caches |
| Unit tests ≥80% coverage | 60 tests; **99% line coverage** on core logic (`data/`, `engine/`, `api/`; 2,405 statements, 34 missed); `--cov-fail-under=80` passes |
| Evaluation report & API | `evaluation_report.md` with Precision@5/10, Recall@5/10, NDCG@5/10, MAP, HitRate, Coverage, Diversity, Novelty, latency, cold-start, baselines and online A/B; committed `evaluation_metrics.json` served dynamically via `GET /api/v1/evaluation` |
| Performance / load test | `scripts/load_test.py` simulates **10 concurrent users**; `load_test_report.md` latest run shows P95 **25.9 ms** (warm cache) and **128.0 ms** (cache bypass), both <200 ms with 0 errors |
| Caching layer | Thread-safe in-memory TTL + LRU response cache (`engine/cache.py`) plus cached catalog snapshot/similarity with TTL and invalidation |
| Request logging & tracing | Middleware assigns/propagates `X-Request-ID` and `X-Trace-ID`, adds `X-Process-Time-Ms` and `Server-Timing: app;dur=...`, emits structured JSON logs |
| Error handling & validation | Pydantic v2 strict schemas, consistent `{"error": {...}}` envelopes, 400/401/404/405/409/422/500 mapping |
| API key auth | `X-API-Key` header (or `Authorization: Bearer <key>`) with constant-time comparison; compatibility routes, health, dashboard and docs stay public |
| Docker | Non-root `Dockerfile` with healthcheck and `docker-compose.yml` with persistent volume |
| Performance metrics | `GET /metrics` (public) and `GET /api/v1/metrics`: request counts/error rate, latency percentiles, per-endpoint stats, cache and engine stats, timestamped snapshots and separate `unmatched_404_total` so route probes do not pollute API error rate |
| Stretch: A/B testing | Deterministic SHA-256 assignment, legacy popularity control vs hybrid treatment, offline + online summaries |
| Stretch: skill knowledge graph | Derived from prerequisites + content co-occurrence; APIs for graph, learning paths, related skills; used for recall/explanation |
| Stretch: real-time personalization | Feedback immediately updates skill interest/proficiency, adds desired skills and invalidates user/similar caches + catalog snapshot |
| Stretch: frontend workspace | Self-hosted editorial workspace at `/` (`api/static/`: HTML + CSS + ES modules, no build step or CDN) with Discover, Library, Skill map, Experiments and API console; light/dark themes, command palette, onboarding modal, learner switcher, resource drawer, toasts and responsive mobile layout |
| Stretch: cloud deployment | Deployment notes for Render/Heroku/Fly/Railway and Docker hosts (see below) |
| Deliverables | Code, `README.md`, `SPEC.md`, `evaluation_report.md`, `evaluation_metrics.json`, `load_test_report.md`, `postman_collection.json`, `demo/` script + screenshots, ZIP artifact |

---

## Architecture

High-level system architecture (Mermaid — renders natively on GitHub):

```mermaid
flowchart LR
    Client["Browser / Postman / Demo script"]

    subgraph API["FastAPI — api/app.py"]
        Compat["Public compatibility routes<br/>/health · /recommend/{user_id}<br/>/feedback · /metrics"]
        Versioned["Protected /api/v1/* routes<br/>X-API-Key / Bearer auth"]
        Obs["Observability middleware<br/>X-Request-ID · X-Trace-ID<br/>structured JSON logs · metrics"]
    end

    subgraph Engine["RecommendationEngine — engine/orchestrator.py"]
        ResponseCache["TTLCache response cache<br/>TTL + LRU · prefix invalidation"]
        Snapshot["CatalogSnapshot cache<br/>TTL 60 s · invalidated on feedback"]
        KG["KnowledgeGraph<br/>prerequisites + co-occurrence"]
        Sim["SimilarityEngine<br/>content + collaborative cosine · cached"]
        Cand["CandidateGenerator<br/>content · collaborative · item-sim<br/>KG · popularity · exploration"]
        Scorer["Scorer<br/>hybrid weights · penalties · MMR"]
        AB["ABTestManager<br/>SHA-256 control / treatment"]
    end

    subgraph Data["Data layer"]
        Repos["Repositories — data/repositories.py"]
        DB[("SQLite / Postgres<br/>users · skills · content · user_skills<br/>content_skills · interactions")]
    end

    Client --> Compat
    Client --> Versioned
    Compat --> Obs
    Versioned --> Obs
    Obs --> ResponseCache
    ResponseCache -->|cache miss| Snapshot
    Snapshot --> KG
    Snapshot --> Sim
    Snapshot --> Cand
    KG --> Cand
    Sim --> Cand
    Cand --> Scorer
    AB --> Scorer
    Scorer --> ResponseCache
    Snapshot --- Repos
    Repos --- DB
```

**Request flow for a recommendation:** resolve response cache → load/reuse cached catalog snapshot
(TTL 60 s; invalidated on feedback/cache clear) → build user context (profile, skills, history,
negative signals) → run recall channels → score with active A/B variant weights + penalties →
optional MMR re-ranking → format explanations → cache and return.

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant A as FastAPI API
    participant E as RecommendationEngine
    participant R as Response Cache
    participant S as Catalog Snapshot
    participant D as SQLite / Repositories

    C->>A: GET /recommend/1?limit=5
    A->>E: get_recommendations(user_id=1, k=5)
    E->>R: lookup cached response
    alt cache hit
        R-->>E: deep-copied cached payload
    else cache miss
        E->>S: get catalog snapshot (TTL 60 s)
        opt snapshot expired or invalidated
            S->>D: load catalog + interaction history
            D-->>S: rows
            S->>S: rebuild graph, similarity & feature vectors
        end
        E->>E: build context → recall → score → MMR
        E->>R: store response
    end
    E-->>A: recommendations + explanations
    A-->>C: 200 JSON + X-Request-ID / X-Trace-ID
```

---

## Dataset & Database Schema

`scripts/seed_data.py` builds a deterministic synthetic dataset (default seed `42`):

- **40 learners** (35 warm, 5 cold-start: IDs 8, 16, 24, 32, 39)
- **14 skills** across 6 categories with prerequisite chains
- **44 active learning content items** with 113 weighted content-skill links
- **216 user-skill rows**
- **~1,011 interaction events** across views, clicks, likes, dislikes, bookmarks, enrollments, ratings, completions and skips, assigned to `control`/`treatment`

| Table | Purpose | Key columns |
|---|---|---|
| `users` | Learner profiles | `id`, `name`, `email` (unique), `role`, `experience_level`, `desired_role`, `desired_skills` (JSON), `preferred_categories` (JSON) |
| `skills` | Canonical skill catalogue / KG nodes | `id`, `name`, `slug`, `category`, `description`, `prerequisites` (JSON slugs) |
| `content` | Courses, labs and guides | `id`, `title`, `category`, `difficulty`, `provider`, `duration_minutes`, `rating`, `rating_count`, `popularity`, `tags`, `is_active` |
| `user_skills` | Interest/proficiency per learner-skill | `user_id`, `skill_id`, `proficiency` ∈ [0,1], `interest` ∈ [0,1], `source`, unique `(user_id, skill_id)` |
| `content_skills` | Weighted skill coverage per content item | `content_id` (FK → `content.id`), `skill_id` (FK → `skills.id`), `weight`, composite PK `(content_id, skill_id)` |
| `interactions` | Feedback / behavioural events | `user_id`, `content_id` (FK → `content.id`), `type` (`view`/`click`/`like`/`dislike`/`bookmark`/`enroll`/`rate`/`complete`/`skip`), `rating` (1–5 for `rate`, optional numeric payload otherwise), `variant`, `context` (JSON), `created_at` |

Entity-relationship diagram (Mermaid):

```mermaid
erDiagram
    USERS ||--o{ USER_SKILLS : has
    SKILLS ||--o{ USER_SKILLS : "mastered by"
    CONTENT ||--o{ CONTENT_SKILLS : covers
    SKILLS ||--o{ CONTENT_SKILLS : "taught by"
    USERS ||--o{ INTERACTIONS : performs
    CONTENT ||--o{ INTERACTIONS : receives

    USERS {
        int id PK
        string name
        string email UK
        string role
        string experience_level
        string desired_role
        json desired_skills
        json preferred_categories
    }
    SKILLS {
        int id PK
        string name
        string slug UK
        string category
        string description
        json prerequisites
    }
    CONTENT {
        int id PK
        string title
        string description
        string category
        string difficulty
        string provider
        int duration_minutes
        float rating
        float popularity
        bool is_active
    }
    USER_SKILLS {
        int id PK
        int user_id FK
        int skill_id FK
        float proficiency
        float interest
        string source
    }
    CONTENT_SKILLS {
        int content_id PK,FK
        int skill_id PK,FK
        float weight
    }
    INTERACTIONS {
        int id PK
        int user_id FK
        int content_id FK
        string type
        float rating
        string variant
        json context
        datetime created_at
    }
```

**Compatibility naming:** SQLAlchemy classes stay `Item`/`ItemSkill` with mapped attributes `item_id`,
`interaction_type` and `value` mapped to physical columns `content_id`, `type` and `rating`; repository
attributes remain `repos.items`/`repos.item_skills`. API responses include both `item_id` and the
`content_id` alias, and feedback requests accept either field vocabulary.

Signed interaction weights: `view 0.25`, `click 0.40`, `bookmark 0.90`, `like 1.00`, `enroll 1.50`,
`complete 2.00`, `skip -0.50`, `dislike -1.50`; `rate` is mapped from 1–5 stars to `(value - 3) × 0.75`
(1★ → −1.5, 3★ → 0, 5★ → +1.5).

---

## Recommendation Pipeline

1. **Catalog snapshot** — a read session loads skills, active/inactive content, content-skill links
   and interactions into memory, building item feature vectors, a positive implicit-feedback matrix
   and a shared similarity engine. The snapshot is cached thread-safely for 60 s and invalidated on
   feedback or cache clear.
2. **Skill knowledge graph** — prerequisite edges (weight 0.9) plus content co-occurrence edges derived
   from content items that teach multiple skills.
3. **Similarity engine** — cosine similarity over user-item and item-skill vectors powers similar
   learners and similar items (with content fallback).
4. **Candidate generation (multi-channel recall)** — content matching, knowledge-graph expansion
   (2 hops with decay), user-based collaborative filtering, item-based collaborative filtering,
   popularity/quality fallback and deterministic SHA-256 exploration filler.
5. **Hybrid scoring** — each candidate gets seven interpretable components (`content`,
   `collaborative`, `item_similarity`, `knowledge_graph`, `popularity`, `quality`, `freshness`),
   combined with the active variant's normalized weights, minus penalties for disliked items and
   negatively-rated skills. Every result carries reasons, matched skills and component scores.
6. **MMR diversity re-ranking** — treatment variant applies Maximal Marginal Relevance using
   skill/category similarity to avoid near-duplicate recommendations.
7. **Response assembly & caching** — numbered ranks, explanations, strategy flags, response cache.

Validated warm candidate exclusion: items the learner has already interacted with are excluded from
their warm recommendations, and disliked items are removed/penalised in real time.

---

## Cold-Start Handling

| Situation | Strategy in response | Behaviour |
|---|---|---|
| Anonymous visitor, no profile | `cold_start_popularity` | Popularity + quality + freshness ranking (variant weighted), deterministic exploration filler |
| Anonymous or new learner with onboarding profile | `cold_start_profile` | Blends desired skills, preferred categories, experience level and graph expansion with popularity/quality |
| Existing learner with zero interactions | `cold_start_profile` | Uses onboarding `desired_skills` / user skills / preferred categories |
| Existing learner with interactions | `hybrid_personalized` | Full hybrid recall + scoring + diversity |

Try it:

```bash
curl -X POST http://localhost:8000/api/v1/recommendations \
  -H "X-API-Key: dev-api-key" -H "Content-Type: application/json" \
  -d '{
    "k": 5,
    "profile": {
      "desired_skills": ["python", "machine-learning"],
      "preferred_categories": ["AI & ML"],
      "experience_level": "beginner"
    }
  }'
```

---

## Real-Time Feedback & Caching

- `POST /feedback` (public) and `POST /api/v1/feedback` record the event, compute its signed weight
  and update the learner profile immediately:
  - positive events raise `interest` and `proficiency` of the item's skills (`user_skills`);
  - strong positive events (`like`, `bookmark`, `enroll`, `complete`, 4–5★ `rate`) add skill slugs to
    `users.desired_skills`;
  - negative events lower skill interest and penalise/remove the item and its skills on the next run.
- Feedback requests accept both canonical fields (`item_id`, `interaction_type`, `value`) and the
  assignment vocabulary (`content_id`, `type`, `rating`). Sending only `rating` implies `type=rate`;
  `type="rating"` is normalized to `rate`.
- Cache invalidation removes all `user:{id}:` and `similar:` keys and drops the cached catalog snapshot,
  so the very next recommendation request recomputes with the new signal.
- The response cache is a bounded TTL (default 300s) + LRU store that returns deep copies and exposes
  `hits`, `misses`, `hit_rate`, `evictions`, `expirations`, `invalidations` and `size`. Pairwise item
  similarity, similar items, similar users and the catalog snapshot are also reused across uncached
  requests (snapshot TTL 60s, invalidated on feedback/cache clear).
- `refresh=true` bypasses the response cache for a single request; `POST /api/v1/cache/clear` flushes
  both the response cache and catalog snapshot.

---

## A/B Testing Framework

- **Assignment**: deterministic SHA-256 bucket of `salt:user_id` (salt `skillforge-ab-v1`, 50/50 split).
  No extra database table is needed and a learner always gets the same experience. Anonymous
  profiles are hashed by a digest of the profile payload.
- **Control**: legacy popularity ranker (no personalization, no graph, no MMR).
- **Treatment**: full hybrid personalization + knowledge graph + MMR diversity.

| Component | Control weight | Treatment weight |
|---|---:|---:|
| content | 0.00 | 0.37 |
| collaborative | 0.00 | 0.25 |
| item_similarity | 0.00 | 0.17 |
| knowledge_graph | 0.00 | 0.05 |
| popularity | 0.85 | 0.10 |
| quality | 0.10 | 0.03 |
| freshness | 0.05 | 0.03 |
| **diversity_lambda** | 1.00 | 0.95 |

Every feedback event stores the active `variant`. `GET /api/v1/experiments` returns the descriptive
online summary (events, users, positive/negative rates, average signal), variant configs and a
`participation` breakdown (40 learners, 35 participating, 5 excluded because they have zero feedback
events — the seeded cold-start learners); `GET /api/v1/experiments/assignment/{user_id}` inspects a
learner's assignment. Pass `"variant": "control" | "treatment"` on a recommendation request to force
a variant for testing. `GET /api/v1/evaluation` returns the cached offline Precision@5, Recall@5 and
NDCG@5 summary (treatment vs control/popularity baseline/cold-start) from
`evaluation_metrics.json`.

---

## Skill Knowledge Graph

- Nodes are skills from `skills`; edges come from `prerequisites` (weight 0.9, relation
  `prerequisite`) and item co-occurrence (`relation: related`, weight normalized by shared items).
- Used for candidate recall (expand affinity to adjacent skills), for explanations ("Strengthens
  adjacent skills in your knowledge graph") and for prerequisite learning paths.
- `GET /api/v1/knowledge-graph` returns nodes, weighted edges and stats.
- `GET /api/v1/skills/{slug}/learning-path` returns topological prerequisite path + related skills
  (accepts slug or display name, e.g. `machine-learning` or `Machine%20Learning`).

Example: `machine-learning` path → `python` → `statistics` → `machine-learning`.

---

## Evaluation Summary

Generated by `python scripts/evaluate.py` on the seeded synthetic dataset. Full tables are in
[`evaluation_report.md`](evaluation_report.md); the deterministic raw summary is committed as
[`evaluation_metrics.json`](evaluation_metrics.json) (regenerate with
`python scripts/evaluate.py --json-output evaluation_metrics.json`) and served dynamically by
`GET /api/v1/evaluation`, which also powers the offline evaluation cards on the Experiments page.

Offline leave-one-out evaluation (35 warm users, one strongly positive held-out item per user, all
events for that pair removed from training). **K=5 (assignment headline metrics):**

| Variant | Precision@5 | Recall@5 | NDCG@5 | MAP@5 | HitRate@5 | Coverage@5 | Diversity@5 |
|---|---:|---:|---:|---:|---:|---:|---:|
| control (popularity) | 0.0514 | 0.2571 | 0.1574 | 0.1248 | 0.2571 | 0.5227 | 0.7974 |
| **treatment (hybrid + KG + MMR)** | **0.1086** | **0.5429** | **0.3604** | **0.3005** | **0.5429** | **0.9545** | 0.6398 |
| popularity baseline | 0.0286 | 0.1429 | 0.1111 | 0.1010 | 0.1429 | 0.2727 | 0.8882 |
| cold-start (profile only) | 0.0686 | 0.3429 | 0.2069 | 0.1633 | 0.3429 | 0.5455 | 0.4967 |

**K=10:**

| Variant | Precision@10 | Recall@10 | NDCG@10 | MAP@10 | HitRate@10 | Coverage@10 | Diversity@10 |
|---|---:|---:|---:|---:|---:|---:|---:|
| control (popularity) | 0.0457 | 0.4571 | 0.2195 | 0.1488 | 0.4571 | 0.8409 | 0.7899 |
| **treatment (hybrid + KG + MMR)** | **0.0771** | **0.7714** | **0.4325** | **0.3291** | **0.7714** | **1.0000** | 0.7483 |
| popularity baseline | 0.0171 | 0.1714 | 0.1201 | 0.1045 | 0.1714 | 0.4545 | 0.8571 |
| cold-start (profile only) | 0.0514 | 0.5143 | 0.2603 | 0.1843 | 0.5143 | 0.8864 | 0.5686 |

Operational checks in the same run:

- In-memory response cache median latency **~0.10 ms** vs uncached pipeline **~6.6 ms** (SQLite,
  in-process, cached catalog snapshot + similarity).
- Online feedback check: disliking the top recommendation removes it from the next uncached list and
  invalidates cache entries.
- Knowledge graph: 14 skill nodes and 40 weighted edges.
- Online A/B summary is descriptive (positive rate and average signal per variant) until production
  traffic accumulates.

**Load test (10 concurrent users):** `scripts/load_test.py` runs barrier-synchronized workers against
`GET /recommend/{user_id}?limit=5`. Latest run (see [`load_test_report.md`](load_test_report.md)):
warm cache **0 errors, P95 25.9 ms** (max 30.1 ms); forced cache bypass (`refresh=true`) **0 errors,
P95 128.0 ms** (max 176.9 ms) — both P95s well under the 200 ms target, with 100% warm cache hit rate
and full pipeline recomputation on bypass.

---

## Project Structure

```
.
├── .github/
│   ├── workflows/ci.yml       # CI: test matrix, static checks, eval gates, Docker smoke test
│   └── dependabot.yml         # Weekly grouped updates for pip, Actions and Docker
├── api/
│   ├── __init__.py
│   ├── app.py                 # FastAPI app factory, routes, middleware, exception handlers
│   ├── observability.py       # MetricsCollector, trace IDs, structured request logs
│   ├── schemas.py             # Pydantic v2 request/response schemas & validation
│   └── static/
│       ├── index.html         # Workspace shell, dialogs, config boot
│       ├── favicon.svg        # Brand mark
│       ├── css/
│       │   └── app.css        # Editorial design system, light/dark, responsive
│       ├── js/
│       │   ├── app.js         # State, hash routing, event wiring, boot
│       │   ├── api.js         # Fetch wrapper: auth, errors, timeout, trace metadata
│       │   ├── views.js       # View templates (Discover, Library, Skill map, …)
│       │   ├── charts.js      # Dependency-free SVG charts, graph, statistics
│       │   ├── covers.js      # Category-specific SVG cover art
│       │   ├── domain.js      # Metadata, formatters, API endpoint registry
│       │   └── icons.js       # Inline SVG icon set
│       └── fonts/             # Self-hosted Instrument Sans/Serif + JetBrains Mono (OFL)
├── data/
│   ├── database.py            # Engine/session management (SQLite pragmas, Postgres URL fix)
│   ├── models.py              # Six SQLAlchemy models, enums, interaction weights
│   └── repositories.py        # Repository layer, NotFoundError / ConflictError
├── engine/
│   ├── ab_testing.py          # Variant configs, deterministic assignment, online summary
│   ├── cache.py               # Thread-safe TTL + LRU response cache
│   ├── candidate_gen.py       # Multi-channel candidate recall
│   ├── evaluator.py           # Ranking metrics, holdout split, Markdown report renderer
│   ├── knowledge_graph.py     # Skill graph traversal, expansion, paths, export
│   ├── orchestrator.py        # RecommendationEngine facade / pipeline
│   ├── scorer.py              # Hybrid weighted scoring, penalties, explanations, MMR
│   └── similarity.py          # Cosine similarity, collaborative neighbours, similar items
├── scripts/
│   ├── seed_data.py           # Deterministic dataset + catalog seeding (--reset, --seed, --db-url)
│   ├── evaluate.py            # Offline evaluation + K=5/K=10 CLI → evaluation_report.md / JSON
│   └── load_test.py           # 10-concurrent-user load test → load_test_report.md
├── tests/
│   ├── conftest.py            # In-memory seeded DB / engine / TestClient fixtures
│   ├── test_data.py           # 12 database & repository tests
│   ├── test_engine.py         # 20 engine/component tests
│   └── test_api.py            # 28 API, compat, auth, validation, metrics, latency, static-asset & factory tests
├── demo/
│   ├── DEMO_SCRIPT.md         # 2-minute walkthrough script
│   ├── demo.sh                # Scripted curl demo against a running server
│   └── screenshots/           # Workspace, API console & Swagger screenshots
├── SPEC.md                    # Research, analysis, plan, spec & traceability matrix
├── evaluation_report.md       # Generated evaluation report (K=5 and K=10)
├── evaluation_metrics.json    # Deterministic raw evaluation metrics served by /api/v1/evaluation
├── load_test_report.md        # Generated 10-concurrent-user performance report
├── postman_collection.json    # Ready-to-import Postman collection (compat + versioned endpoints)
├── Dockerfile
├── docker-compose.yml
├── .dockerignore
├── .env.example
├── .gitignore
├── pytest.ini
├── requirements.txt
└── README.md
```

---

## Quickstart

**Requirements:** Python 3.11+ (tested on 3.14), SQLite (bundled with Python), no Node/build step needed.

```bash
# 1. Install dependencies
python -m pip install -r requirements.txt

# 2. Seed the SQLite demo database (recommender.db in repo root)
python scripts/seed_data.py --reset

# 3. Run the API (auto-seeds an empty database automatically)
uvicorn api.app:app --reload --port 8000
```

Open:

- Dashboard: <http://localhost:8000/>
- Swagger UI: <http://localhost:8000/docs> (click **Authorize** and enter `dev-api-key`)
- ReDoc: <http://localhost:8000/redoc>
- Health: <http://localhost:8000/health>

The default API key is `dev-api-key`; override it with the `API_KEY` environment variable
(`X_API_KEY` is also accepted as a fallback).

Run the test suite, evaluation and load test:

```bash
pytest --cov=data --cov=engine --cov=api --cov-report=term-missing
python scripts/evaluate.py       # regenerates evaluation_report.md (K=5 + K=10)
python scripts/evaluate.py --json-output evaluation_metrics.json  # refreshes API evaluation data
python scripts/load_test.py      # 10 concurrent users → load_test_report.md
```

---

## Configuration

Copy `.env.example` to `.env` or export variables directly:

| Variable | Default | Description |
|---|---|---|
| `API_KEY` | `dev-api-key` | Required in `X-API-Key` (or `Authorization: Bearer <key>`) for `/api/v1/*`; `X_API_KEY` is used as a fallback when `API_KEY` is unset |
| `DATABASE_URL` | `sqlite:///recommender.db` | SQLAlchemy URL; `postgres://` is normalized to `postgresql://` |
| `AUTO_SEED` | `true` | Seed demo data on first startup when the database has zero users |
| `LOG_LEVEL` | `INFO` | Application logger level |

`create_app(database_url=..., engine=..., api_key=..., auto_seed=..., setup_now=...)` is available
for tests and embedding; `api.app:app` is the ASGI entry point.

---

## API Reference

### Authentication

All `/api/v1/*` endpoints require an API key. The assignment-compatible endpoints
`GET /recommend/{user_id}`, `POST /feedback`, `GET /health` and `GET /metrics` are public, as are
`/`, `/docs`, `/redoc` and `/openapi.json`.

```bash
# Preferred API key header for /api/v1/*
curl -H "X-API-Key: dev-api-key" http://localhost:8000/api/v1/users

# Swagger-friendly fallback
curl -H "Authorization: Bearer dev-api-key" http://localhost:8000/api/v1/users

# Public assignment endpoints need no headers
curl http://localhost:8000/recommend/1?limit=5
```

### Endpoints

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/` | — | Interactive dashboard |
| GET | `/health` | — | Liveness + database connectivity + uptime |
| GET | `/recommend/{user_id}` | — | **Assignment-compatible** recommendations (`?limit=1..50`, `k` alias, `variant`, `refresh`) |
| POST | `/feedback` | — | **Assignment-compatible** feedback (`content_id`/`type`/`rating` aliases accepted), real-time updates + cache invalidation |
| GET | `/metrics` | — | **Assignment-compatible** metrics (same payload as `/api/v1/metrics`) |
| GET | `/docs`, `/redoc`, `/openapi.json` | — | OpenAPI documentation |
| POST | `/api/v1/recommendations` | Key | Recommendations for warm user, cold-start learner, or anonymous onboarding profile |
| GET | `/api/v1/recommendations/{user_id}` | Key | Recommendations for an existing learner (`?k=1..50&variant=&refresh=`) |
| POST | `/api/v1/feedback` | Key | Record interaction (canonical or alias fields), update profile in real time, invalidate caches |
| POST | `/api/v1/users` | Key | Create a learner (onboarding skills, desired role/skills/categories); returns `cold_start: true` |
| GET | `/api/v1/users` | Key | List learners (`?limit=1..200&offset=0`) with batched skill/event loading and `cold_start` flags |
| GET | `/api/v1/users/{user_id}/profile` | Key | Learner profile, skill signals, interaction stats, assigned variant |
| GET | `/api/v1/items` | Key | Browse catalog (`?category=&difficulty=&limit=&offset=`) with aggregate `stats` (count, average duration, latest update) |
| GET | `/api/v1/items/{item_id}/similar` | Key | Similar learning items (`?k=1..50&refresh=`) |
| GET | `/api/v1/knowledge-graph` | Key | Skill graph nodes, weighted edges and stats |
| GET | `/api/v1/skills/{skill_ref}/learning-path` | Key | Prerequisite path + related skills (slug or name) |
| GET | `/api/v1/experiments` | Key | Online A/B summary by variant, variant weights and learner `participation` (excluded learners + reasons) |
| GET | `/api/v1/experiments/assignment/{user_id}` | Key | Deterministic variant assignment for a learner |
| GET | `/api/v1/evaluation` | Key | Offline Precision@5, Recall@5, NDCG@5 and variant comparison from cached `evaluation_metrics.json` |
| GET | `/api/v1/metrics` | Key | Request counts/error rate, latency percentiles, per-endpoint, cache & engine stats, `snapshot_at`, `unmatched_404_total` |
| POST | `/api/v1/cache/clear` | Key | Flush the in-memory response cache and catalog snapshot |

### cURL Examples

```bash
BASE=http://localhost:8000
KEY="X-API-Key: dev-api-key"

# Health (public)
curl -s $BASE/health

# Assignment-compatible public endpoints (no API key)
curl -s "$BASE/recommend/1?limit=5"
curl -s -X POST $BASE/feedback -H "Content-Type: application/json" \
  -d '{"user_id":1,"content_id":4,"type":"like","context":{"source":"curl"}}'
curl -s -X POST $BASE/feedback -H "Content-Type: application/json" \
  -d '{"user_id":1,"content_id":5,"rating":5}'
curl -s $BASE/metrics

# Warm recommendations with cache (second call returns cache_hit=true)
curl -s -H "$KEY" "$BASE/api/v1/recommendations/1?k=5"
curl -s -H "$KEY" "$BASE/api/v1/recommendations/1?k=5"

# Force treatment variant and bypass cache
curl -s -H "$KEY" "$BASE/api/v1/recommendations/1?k=5&variant=treatment&refresh=true"

# Cold-start onboarding profile (anonymous)
curl -s -X POST $BASE/api/v1/recommendations \
  -H "$KEY" -H "Content-Type: application/json" \
  -d '{"k":5,"profile":{"desired_skills":["sql","python"],"preferred_categories":["Data"],"experience_level":"beginner"}}'

# Feedback: like -> updates profile & busts cache
curl -s -X POST $BASE/api/v1/feedback \
  -H "$KEY" -H "Content-Type: application/json" \
  -d '{"user_id":1,"item_id":4,"interaction_type":"like","context":{"source":"curl"}}'

# Feedback: 5-star rating
curl -s -X POST $BASE/api/v1/feedback \
  -H "$KEY" -H "Content-Type: application/json" \
  -d '{"user_id":1,"item_id":5,"interaction_type":"rate","value":5}'

# Onboard a new learner
curl -s -X POST $BASE/api/v1/users \
  -H "$KEY" -H "Content-Type: application/json" \
  -d '{"name":"New Learner","email":"new.learner@example.com","desired_role":"ML Engineer","experience_level":"beginner","desired_skills":["python","machine-learning"],"skills":[{"skill":"python","proficiency":0.4,"interest":0.9}]}'

# Profile, catalog, similar items
curl -s -H "$KEY" "$BASE/api/v1/users/1/profile"
curl -s -H "$KEY" "$BASE/api/v1/items?category=Data&difficulty=beginner"
curl -s -H "$KEY" "$BASE/api/v1/items/1/similar?k=4"

# Knowledge graph & learning path
curl -s -H "$KEY" "$BASE/api/v1/knowledge-graph"
curl -s -H "$KEY" "$BASE/api/v1/skills/machine-learning/learning-path"

# Experiments, offline evaluation & metrics
curl -s -H "$KEY" "$BASE/api/v1/experiments"
curl -s -H "$KEY" "$BASE/api/v1/experiments/assignment/1"
curl -s -H "$KEY" "$BASE/api/v1/evaluation"
curl -s -H "$KEY" "$BASE/api/v1/metrics"
curl -s -X POST -H "$KEY" "$BASE/api/v1/cache/clear"
```

### Request body: `POST /api/v1/recommendations`

```json
{
  "user_id": 1,
  "k": 10,
  "variant": "treatment",
  "refresh": false,
  "profile": {
    "desired_skills": ["python", "machine-learning"],
    "preferred_categories": ["AI & ML"],
    "experience_level": "beginner",
    "desired_role": "ML Engineer",
    "skill_interests": {"python": 0.9}
  }
}
```

- Omit `user_id` for an anonymous cold-start request; omit `profile` for popularity fallback.
- `variant` is optional; defaults to the deterministic A/B assignment.
- `k` is validated to 1–50; unknown fields are rejected (strict schemas).
- Every recommendation includes `item_id` and `content_id` aliases, `score`, `rank`, `reasons`,
  `matched_skills`, `candidate_sources` and all seven `component_scores`.
- `GET /recommend/{user_id}` accepts `limit` (assignment-friendly, default 10, max 50) or `k`
  (alias that overrides `limit`), plus optional `variant` and `refresh`.

### Request body: `POST /api/v1/feedback` and `POST /feedback`

Canonical fields: `user_id`, `item_id`, `interaction_type`, `value`, `variant`, `context`.
Assignment-compatible aliases accepted by both routes: `content_id` → `item_id`, `type` →
`interaction_type`, `rating` → `value`. Sending a rating without `type` implies `type="rate"`;
`type="rating"` is normalized to `"rate"`.

```json
{"user_id": 1, "content_id": 4, "type": "like", "context": {"source": "curl"}}
{"user_id": 1, "content_id": 5, "rating": 5}
{"user_id": 1, "item_id": 5, "interaction_type": "rate", "value": 5}
```

`interaction_type` must be one of `view`, `click`, `like`, `dislike`, `bookmark`, `enroll`, `rate`,
`complete`, `skip`. `rate` requires `value` in `[1, 5]`; other types accept an optional finite
non-negative `value` (e.g. dwell seconds). `context` is an optional JSON object (≤30 keys).
Unknown `user_id` or content ID returns `404`; invalid payloads return `422` in the standard error
envelope. Responses include `item_id` and `content_id`, weight, variant, updated skills and cache
invalidation count.

---

## Error Handling & Observability

All errors use one envelope, including the request ID for correlation:

```json
{
  "error": {
    "code": "not_found",
    "message": "User 999999 was not found",
    "request_id": "e6f3d0c9a0d24d7f"
  }
}
```

| HTTP status | `error.code` | When |
|---|---|---|
| 400 | `validation_error` | Engine-level validation failures (e.g. unknown skill on onboarding) |
| 401 | `unauthorized` | Missing/invalid API key (`WWW-Authenticate: ApiKey`) |
| 404 | `not_found` | Unknown learner, item, skill or route |
| 405 | `method_not_allowed` | Unsupported HTTP method |
| 409 | `conflict` | Duplicate learner email |
| 422 | `validation_error` | Pydantic request validation (includes `details[]`) |
| 500 | `internal_server_error` | Unexpected exception (details logged, not leaked) |
| 503 | `service_unavailable` | Database health check failure |

Every response carries `X-Request-ID`, `X-Trace-ID`, `X-Process-Time-Ms` and
`Server-Timing: app;dur=<ms>`; callers may supply their own `X-Request-ID`/`X-Trace-ID`. The
dashboard displays **Server** time (from these headers) separately from browser **Round-trip** time in
the sidebar and API console, so server work is distinguishable from loopback/browser queueing (the
first page load opens ~10 parallel requests over HTTP/1.1, so connection scheduling and concurrent
contention inflate wall-clock timing; single-request server time is 1–20 ms and warm direct fetches
complete in ~3–20 ms). Requests are logged as structured
JSON (`event=http_request`) and aggregated by `GET /metrics` and `GET /api/v1/metrics`:

```json
{
  "requests": {"total": 12, "errors": 1, "error_rate": 0.0833, "by_status_class": {"2xx": 11, "4xx": 1}},
  "latency_ms": {"count": 12.0, "mean_ms": 3.2, "p50_ms": 1.8, "p95_ms": 9.4, "p99_ms": 12.1, "max_ms": 12.1},
  "endpoints": {"GET /api/v1/recommendations/{user_id}": {"count": 3, "errors": 0, "avg_ms": 4.1, "max_ms": 9.4}},
  "engine": {"recommendations_served": 3, "cached_responses": 1, "cache": {"hit_rate": 0.33}},
  "unmatched_404_total": 16,
  "snapshot_at": "2026-12-28T16:50:00.123456+00:00",
  "application": {"name": "SkillForge Recommendation API", "version": "1.0.0"}
}
```

Unmatched/unknown-route 404s (for example `/v1/models` probes) increment `unmatched_404_total` only
and are excluded from `requests`, `errors`, `error_rate`, latency and endpoint stats; matched API
404s (such as an unknown learner on `/api/v1/recommendations/{user_id}`) still count as API errors.
`snapshot_at` lets the Experiments page show when operational metrics were last refreshed
(auto-refresh every 15 s while visible).

---

## Interactive Dashboard

Open <http://localhost:8000/> after starting the server. The workspace is a self-hosted editorial
application (`api/static/`: HTML shell + CSS + native ES modules — no build step, no CDN, no runtime
dependencies). It connects with `dev-api-key` by default and stores the API key, theme and active
learner in `localStorage`.

### Views

| View | Route | What it does |
|---|---|---|
| **Discover** | `#/discover` | Greeting, learner context, top-pick feature card with category cover art, match score, reasons and composition bar; compact ranked shortlist with inline like/save/dismiss; learner profile rail and ranking-model weights |
| **Library** | `#/library` | All 44 resources as cover cards with live search, category/difficulty filters and sorting; summary uses API-computed average duration, resource count and latest update date; any card opens the resource drawer |
| **Skill map** | `#/skills` | Interactive SVG knowledge graph (14 nodes, prerequisite + co-occurrence edges), prerequisite-only toggle, search highlighting, learning-path inspector and skill directory; deep links like `#/skills/machine-learning`; full breadcrumb label without truncation |
| **Experiments** | `#/experiments` | Offline Precision@5 / Recall@5 / NDCG@5 cards with control, baseline and lift; control vs treatment cards, Wilson 95% confidence-interval chart, two-proportion z-test readout, dynamic learner participation explanation (5 of 40 excluded for 0 feedback events), variant weight comparison, interaction mix, assignment checker and auto-refreshing timestamped operational metrics (with unmatched-404 exclusion note) |
| **API console** | `#/playground` | Grouped catalogue of 19 public and keyed endpoints, request builder (path/query params, JSON body) with live preset/custom description updates, highlighted response viewer with server/round-trip/overhead timing and trace IDs, cURL/JavaScript/Python snippets, copy and replayable history |

### Interaction & UX details

- **Resource drawer** — slide-over with cover art, metadata, matched skills, "Why it surfaced"
  reasons, score composition that reconciles weighted component signals with any negative-feedback
  penalty, similar items, feedback buttons (like, save, start, complete, not interested, skip) and
  a 5-star rating control. Feedback writes immediately and re-ranks picks.
- **Learner switcher & onboarding** — searchable popover over the seeded learners plus a 3-step
  **New learner** modal (profile → goals → review) that creates a real user via `POST /api/v1/users`
  and shows cold-start picks. Opens automatically only when the database has no users.
- **Command palette** — `⌘K` / `Ctrl+K` or `/` opens global search for views, skills, resources and
  actions; arrow keys navigate, `Enter` runs, `Esc` closes.
- **Themes & settings** — full light/dark themes (persisted, initial theme follows system
  preference); settings popover reveals/edits the API key, tests the connection against `/health`
  and explains keyed routes.
- **Resilience** — loading skeletons, empty states, inline error states with retry, toast
  notifications, request timeouts and normalized API errors; cache/variant badges and trace IDs are
  surfaced in the UI.
- **Accessibility & responsiveness** — native `<dialog>` modal and focus trapping in overlays,
  focus-visible rings, skip link, `aria-*` labels, reduced-motion support, and an off-canvas sidebar
  with scrim below 960px; verified on desktop (1440 px) and mobile (390 px) in light and dark themes.
- **Self-hosted typography** — Instrument Sans (UI), Instrument Serif (display) and JetBrains Mono
  (data/code) are bundled as `woff2` in `api/static/fonts/` under the SIL Open Font License
  (see `api/static/fonts/LICENSE.md`). FastAPI mounts `/static` and serves `/` with
  `Cache-Control: no-cache`.

### Frontend architecture

`api/static/js/app.js` owns application state, hash routing, API orchestration and delegated event
handling. Pure renderers live in `views.js`, visuals in `charts.js` / `covers.js`, icons in
`icons.js`, shared metadata/formatters in `domain.js`, and network concerns in `api.js`.
All SVG visualisations (score bars, knowledge graph, confidence intervals, weight bars, cover art)
and statistics (Wilson intervals, two-proportion z-test) are computed in the browser with no chart
library. `tests/test_api.py::test_dashboard_static_assets_are_self_hosted` asserts the HTML, CSS,
every JS module, favicon and bundled fonts are served correctly.

Screenshots from the running app are in [`demo/screenshots/`](demo/screenshots/) — Discover, resource
drawer, Library, Skill map, Experiments, API console, onboarding, cold-start, dark theme, mobile and
Swagger UI. See [`demo/DEMO_SCRIPT.md`](demo/DEMO_SCRIPT.md) for a 2-minute walkthrough and
[`demo/demo.sh`](demo/demo.sh) for a scripted API demo.

---

## Testing & Coverage

```bash
# All tests with coverage for core logic
pytest --cov=data --cov=engine --cov=api --cov-report=term-missing

# Enforce the ≥80% requirement
pytest --cov=data --cov=engine --cov=api --cov-fail-under=80

# 10-concurrent-user load test (<200 ms P95 target; writes load_test_report.md)
python scripts/load_test.py
```

Current result: **60 passed**, **99% line coverage** across core logic (`data/`, `engine/`, `api/`;
2,405 statements, 34 missed). Module breakdown: `data` 99–100%, `engine` 96–100%, `api` 98–100%.

What is covered:

- **`tests/test_data.py`** — six-table schema with exact table/column names (`content`,
  `content_skills`, `content_id`/`type`/`rating`), deterministic seeding/idempotency, repository CRUD,
  unique/foreign-key constraints, rollback semantics, URL resolution, interaction weights.
- **`tests/test_engine.py`** — cosine similarity/CF, knowledge graph traversal/cycles/export,
  candidate recall channels, hybrid scorer/penalties/MMR, TTL-LRU cache, A/B assignment & summary
  with learner participation breakdown, evaluator metrics, cached offline evaluation payload,
  warm/cold-start recommendations, cache/snapshot invalidation, feedback real-time updates,
  similar items, onboarding (`cold_start: true`), batched non-N+1 user listing, item stats,
  learning paths, empty catalog.
- **`tests/test_api.py`** — public endpoints, public assignment-compatible `/recommend/{user_id}`,
  `/feedback` with `content_id`/`type`/`rating` aliases and `/metrics`, API key/Bearer auth, tracing
  headers (`X-Process-Time-Ms`, `Server-Timing`), GET/POST recommendations, feedback cache
  invalidation, users (including cold-start creation), catalog stats, similar items, KG/path,
  experiments participation, offline evaluation endpoint, mock-route 404s excluded from API error
  rate while matched 404s count, latency budgets for `/api/v1/users` and `/recommend/{user_id}`,
  metrics/cache, self-hosted dashboard static assets, consistent error envelopes,
  400/401/404/405/409/422/500 handling, OpenAPI wording (no hardcoded API key), app
  factory/auto-seed/env config, observability helpers.

Performance validation is separate from the unit suite: [`load_test_report.md`](load_test_report.md)
and [`scripts/load_test.py`](scripts/load_test.py) cover 10 concurrent users on the public
recommendation endpoint in both warm-cache and `refresh=true` (full pipeline) modes.

---

## Continuous Integration

GitHub Actions runs [`.github/workflows/ci.yml`](.github/workflows/ci.yml) on every push and pull
request targeting `main` (and on manual dispatch), with concurrency cancellation for superseded runs
and least-privilege `contents: read` permissions.

| Job | What it verifies |
|---|---|
| **Tests (Python 3.12, 3.14)** | Installs `requirements.txt`, runs `pip check`, executes the full pytest suite with coverage on `data/`, `engine/`, `api/` and `--cov-fail-under=80`, and uploads `coverage.xml` as an artifact |
| **Static checks** | Byte-compiles Python, runs `node --check` on every frontend ES module, validates `postman_collection.json`, `demo/demo.sh` and `docker compose config`, and asserts `index.html`/`app.css` load only bundled `/static` assets with all fonts present |
| **Offline evaluation regression** | Runs `scripts/evaluate.py` deterministically (seed 42), asserts treatment beats control and the popularity baseline on Precision/Recall/NDCG@5, treatment beats cold start at NDCG@5, feedback removes the interacted item, and verifies committed `evaluation_metrics.json` matches the fresh deterministic metrics |
| **Docker build & smoke test** | Builds the image with Buildx + GHA layer cache, validates `docker compose config`, boots the container, waits for `/health`, then checks dashboard HTML, static CSS/JS/favicon, `/docs`, `/openapi.json`, public `/recommend/1`, keyed `/api/v1/recommendations/1`, keyed `/api/v1/evaluation` and `Server-Timing` headers |

[`.github/dependabot.yml`](.github/dependabot.yml) opens grouped weekly update PRs for Python
packages, GitHub Actions and the Docker base image. Every CI step maps to a local command in
[Testing & Coverage](#testing--coverage) and [Docker](#docker).

---

## Docker

```bash
# Build and run with Compose (persistent SQLite volume, auto-seed on first boot)
docker compose up --build

# Or plain Docker
docker build -t skillforge-api .
docker run --rm -p 8000:8000 \
  -e API_KEY=dev-api-key \
  -e AUTO_SEED=true \
  -v skillforge-data:/app/storage \
  skillforge-api
```

- Image runs as a non-root `app` user, includes a `HEALTHCHECK` hitting `/health`, and starts
  `uvicorn api.app:app` on port 8000.
- Data persists in the named volume at `/app/storage/recommender.db`; set `DATABASE_URL` to a
  Postgres URL to switch databases.
- Single Uvicorn worker is intentional so the in-memory TTL/LRU cache stays coherent; put Redis or
  another shared cache behind `engine/cache.py` before scaling out replicas.

Smoke test the container:

```bash
curl http://localhost:8000/health
curl "http://localhost:8000/recommend/1?limit=3"
curl -H "X-API-Key: dev-api-key" "http://localhost:8000/api/v1/recommendations/1?k=3"
```

---

## Demo Artifacts & Postman

- **`postman_collection.json`** — import into Postman, set collection variables `base_url`
  (`http://localhost:8000`) and `api_key` (`dev-api-key`); all endpoints include example bodies,
  test scripts and auth headers where required. Folders: "Public" (health/dashboard/docs),
  "Compatibility (public — assignment endpoints)" (`/recommend/{user_id}`, `/feedback` with
  `content_id`/`type`/`rating`, `/metrics`) and versioned resources.
- **`SPEC.md`** — research, analysis, plan, technical specification and requirement traceability.
- **`demo/DEMO_SCRIPT.md`** — timed 2-minute demo flow (Discover → drawer/feedback → Library →
  Skill map → cold start → experiments/metrics → API console → tests/evaluation/load test).
- **`demo/demo.sh`** — runnable curl walkthrough (`bash demo/demo.sh`, optionally `BASE=... API_KEY=...`).
- **`demo/screenshots/`** — Discover, resource drawer, Library, Skill map, Experiments, operational
  metrics, API console, onboarding, cold-start, dark-theme, mobile and Swagger UI captures.

Quick demo commands:

```bash
python scripts/seed_data.py --reset
uvicorn api.app:app --port 8000 &
bash demo/demo.sh
python scripts/load_test.py --base-url http://localhost:8000
```

---

## Cloud Deployment Notes

The app is a standard ASGI service with a single SQLite dependency in the default configuration, so
it deploys cleanly to any container or Python host.

### Render (or Railway / Fly.io)

1. Push the repository to GitHub.
2. Create a **Web Service** from the repo (Render auto-detects the `Dockerfile`; if using the Python
   runtime instead, set build `pip install -r requirements.txt` and start
   `uvicorn api.app:app --host 0.0.0.0 --port $PORT`).
3. Set environment variables: `API_KEY=<strong-secret>`, `AUTO_SEED=true`, and optionally
   `DATABASE_URL=<managed Postgres URL>` (Render/Heroku `postgres://` URLs are normalized
   automatically). Add `psycopg[binary]` to `requirements.txt` when using Postgres.
4. Set the health check path to `/health` and expose port from `$PORT`.
5. For persistent SQLite on a host with a disk, mount a persistent disk at `/app/storage` and set
   `DATABASE_URL=sqlite:////app/storage/recommender.db`; otherwise use managed Postgres.

### Heroku (container stack)

```bash
heroku container:push web -a <app-name>
heroku container:release web -a <app-name>
heroku config:set -a <app-name> API_KEY=<strong-secret> AUTO_SEED=true
```

Heroku injects `$PORT`; the Docker `CMD` uses port 8000, so for Heroku use
`uvicorn api.app:app --host 0.0.0.0 --port $PORT` as the release command or a `Procfile`:
`web: uvicorn api.app:app --host 0.0.0.0 --port $PORT`. Add a Postgres add-on and set
`DATABASE_URL` (the URL normalizer handles `postgres://`).

### Production hardening checklist

- Replace the default API key; store it in the platform secret manager, never in git.
- Terminate TLS at the platform/reverse proxy and restrict CORS if a separate frontend origin is used
  (the bundled dashboard is same-origin).
- Use managed Postgres with backups for multi-instance deployments; run `create_db_engine` with a
  connection pool and `pool_pre_ping` (already enabled for non-SQLite URLs).
- Run multiple Uvicorn workers/replicas only with a shared cache and shared database; disable
  per-worker `AUTO_SEED` in production and seed explicitly.
- Ship logs (`LOG_LEVEL`) to the platform log drain; scrape `/metrics` or `/api/v1/metrics` or add
  Prometheus export for dashboards/alerts.
- Scale ranking asynchronously or precompute snapshots when catalog size grows; the current
  implementation caches the catalog snapshot and similarity structures (60 s TTL, invalidated on
  feedback/cache clear), keeping uncached responses ~6–12 ms on the 44-item demo catalog and
  concurrent cache-bypass P95 under 200 ms.

---

## Design Decisions, Limitations & Next Steps

**Design decisions**

- **No seventh table for A/B assignments or the knowledge graph**: deterministic hashing and
  derivation from existing `skills`/`content_skills` data keep the schema at exactly six tables.
- **Assignment compatibility at the boundary**: physical tables and columns use the assignment
  vocabulary (`content`, `content_skills`, `content_id`, `type`, `rating`) while Python class names
  (`Item`, `ItemSkill`), repository attributes (`repos.items`, `repos.item_skills`) and canonical API
  fields stay stable; aliases accept both in requests/responses.
- **Thread-safe cached catalog snapshot + similarity caches**: 60 s snapshot TTL with explicit
  invalidation on feedback/cache clear avoids re-reading all interactions per uncached request while
  keeping feedback-driven personalization immediate. Concurrent cache-bypass P95 stays under 200 ms.
- **Explainable scoring**: component scores, candidate sources and natural-language reasons are
  returned by the API and rendered in the dashboard, making ranking behaviour auditable.
- **Deep-copying TTL/LRU response cache**: protects cached responses from mutation and stays
  dependency-free.

**Limitations**

- Interactions are synthetic; offline metrics demonstrate pipeline behaviour, not real learner
  preferences.
- Leave-one-out with one held-out item per user yields coarse Recall/Precision; k-fold or temporal
  splits would tighten confidence intervals.
- In-memory cache and metrics are per-process; horizontal scaling needs a shared cache/metrics sink.
- SQLite is single-writer; use Postgres for production concurrency.

**Next steps**

- Real-time event streaming and implicit dwell-time signals; exploration/exploitation bandits.
- Vector embeddings for items/skills and approximate nearest-neighbour retrieval at catalog scale.
- Shared Redis cache, Prometheus metrics, distributed tracing (OpenTelemetry), rate limiting.
- Richer ontology/prerequisite graph curation and admin tooling for content operations.
