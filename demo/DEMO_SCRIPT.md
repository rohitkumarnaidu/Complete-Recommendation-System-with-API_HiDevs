# SkillForge — 2-Minute Demo Script

**Before the clock starts (setup, ~30s):**

```bash
python scripts/seed_data.py --reset
uvicorn api.app:app --port 8000
```

Open two tabs:

- Workspace: <http://localhost:8000/>
- Swagger UI: <http://localhost:8000/docs>

Optional: run `bash demo/demo.sh` in a third terminal for the scripted API walkthrough.
The workspace auto-connects with the default API key `dev-api-key` (change it via the `API_KEY`
environment variable). The assignment-compatible endpoints `GET /recommend/{user_id}`,
`POST /feedback`, `GET /health` and `GET /metrics` are public (no API key needed):
`curl "http://localhost:8000/recommend/1?limit=3"`.

---

## 0:00–0:20 — Problem & Architecture (20s)

**Say:** "SkillForge is a career-skills learning platform. This capstone recommends courses, labs
and guides using a hybrid engine: content matching, collaborative filtering, item similarity, a
skill knowledge graph and popularity — behind an authenticated, cached FastAPI service with six
SQLite tables and a self-hosted editorial workspace."

**Show:** README architecture diagram or `demo/screenshots/api-docs.png` briefly. Mention six
SQLite tables (`users`, `content`, `skills`, `user_skills`, `content_skills`, `interactions`),
40 learners, 14 skills, 44 content items and ~1,011 interactions seeded deterministically.

## 0:20–0:50 — Discover, Explanations & Feedback (30s)

**Open:** <http://localhost:8000/> — the **Discover** view loads warm picks for *Aarav Sharma* with
the `control` or `treatment` ranker badge, candidate count and ranking timestamp.

**Show:**

1. Top-pick feature card: category-specific cover art, match score, color-coded component bar and
   the right-hand **Learner profile** (events, positive signals, goal chips, top skill signals) and
   **Ranking model** weight cards.
2. Click **Details** (or **Why this?**) to open the resource drawer: "Why it surfaced" reasons,
   **Score composition** with weighted contributions plus any negative-feedback penalty line,
   similar resources and feedback controls.
3. Click **Save** (bookmark) or **Like** in the drawer — a toast confirms the event, picks re-rank
   immediately, and the profile event count updates. Close the drawer with `Esc`.
4. Back on Discover, use the searchable learner switcher (top right) to switch learners, or open
   the command palette with `⌘K` / `Ctrl+K` (or `/`).

**Screenshots:** `demo/screenshots/dashboard.png`, `demo/screenshots/drawer.png`

## 0:50–1:10 — Library, Skill Map & Cold Start (20s)

**Show:**

1. **Library** (`#/library`): all 44 resources as cover cards with live search, category,
   difficulty and sort filters; click **Skill map** in the sidebar or jump with `⌘K`.
2. **Skill map** (`#/skills`): interactive knowledge graph with 14 nodes and 40 weighted edges.
   Click **Machine Learning** — the learning-path inspector shows
   `Python → Statistics → Machine Learning` with related skills and matching resources.
   Toggle **Prerequisites only** to isolate the path.
3. **Cold start:** switch to seeded cold learner *Zara Khan* (or click **New learner** to open the
   3-step onboarding modal — profile → goals → review — which creates a real user via
   `POST /api/v1/users`). Point out the **Cold start** badge and profile-based picks.

**Screenshots:** `demo/screenshots/library.png`, `demo/screenshots/skill-map.png`,
`demo/screenshots/onboarding.png`, `demo/screenshots/cold-start.png`

## 1:10–1:35 — Experiments, Metrics & API Console (25s)

**Show:**

1. **Experiments** (`#/experiments`): control (popularity baseline) vs treatment (hybrid + KG +
   MMR) cards with live positive rates, a Wilson 95% confidence-interval chart and a two-proportion
   z-test computed in your browser (shows the current treatment lift is not yet statistically
   significant). Below: variant weights, interaction mix, deterministic SHA-256 assignment checker,
   and **Operational metrics** (latency percentiles, cache hit rate, per-endpoint timings).
2. **API console** (`#/playground`): 18 grouped public + keyed endpoints. Send
   `GET /api/v1/recommendations/{user_id}` for learner 1 — inspect highlighted JSON, status pill,
   latency and `X-Request-ID` / `X-Trace-ID`; switch to **cURL**, **JavaScript** or **Python**
   snippets; replay from **Recent requests**.
3. Open the settings popover (sliders icon) → **Test connection**, or switch the theme with the
   moon/sun toggle; note the API key stays hidden in the header and can be rotated in settings.
4. Open Swagger UI <http://localhost:8000/docs> and authorize with `dev-api-key` to show the
   OpenAPI contract (strict validation, consistent error envelope).

**Screenshots:** `demo/screenshots/experiments.png`,
`demo/screenshots/experiments-metrics.png`, `demo/screenshots/api-console.png`,
`demo/screenshots/discover-dark.png`, `demo/screenshots/api-docs.png`

## 1:35–2:00 — Scripted API, Evaluation & Close (25s)

Run (or show already-run output):

```bash
bash demo/demo.sh
pytest --cov=data --cov=engine --cov=api --cov-report=term-missing
python scripts/evaluate.py
python scripts/load_test.py
```

**Say:** "The offline evaluation on 35 holdout users shows the treatment variant lifts
Precision@5 from 0.05 to 0.11, Recall@5 from 0.26 to 0.54 and NDCG@5 from 0.16 to 0.36 versus the
popularity control; at K=10 it lifts NDCG from 0.22 to 0.43 and Recall from 0.46 to 0.77 with full
catalogue coverage. The 10-concurrent-user load test shows P95 around 26 ms with caching and 128 ms
with cache bypass — both under the 200 ms target with zero errors. 55 tests pass with 99% core
coverage. The frontend is a self-hosted editorial workspace — no CDN or build step — with five
views, light/dark themes and a mobile layout. The README, SPEC, evaluation and load reports, Postman
collection, demo and ZIP artifact are all included."

**Show:** `evaluation_report.md` K=5 table, `load_test_report.md` results and
`postman_collection.json` (optional).

---

## Backup talking points

- **Error handling:** missing API key → `401 {"error": {"code": "unauthorized", ...}}` with
  `WWW-Authenticate: ApiKey`; unknown learner → `404`; duplicate email → `409`; bad payload → `422`
  with field-level details; unexpected failure → `500` with request ID and no stack leak. The API
  console demonstrates error envelopes live.
- **Compatibility:** public `GET /recommend/{user_id}`, `POST /feedback` (accepts
  `content_id`/`type`/`rating` aliases), `GET /health`, `GET /metrics`; physical tables `content` and
  `content_skills`.
- **Caching:** TTL + LRU response cache, deep-copied responses, 60 s catalog snapshot + similarity
  caches; prefix invalidation (`user:{id}:`, `similar:`) and snapshot invalidation on feedback;
  `refresh=true` bypass; `POST /api/v1/cache/clear`.
- **Frontend:** warm editorial design system (parchment, ink, cobalt, persimmon), self-hosted
  Instrument Sans/Serif + JetBrains Mono fonts (OFL), inline SVG cover art, dependency-free SVG
  charts and statistics, keyboard command palette, native dialog onboarding, focus trapping,
  reduced-motion support and responsive off-canvas navigation below 960 px.
- **Docker:** `docker compose up --build` runs non-root container with healthcheck and persistent
  volume.
- **Deployment:** Render/Heroku/Fly notes in README, including Postgres URL normalization.

## Regenerating screenshots (optional)

Screenshots in `demo/screenshots/` were captured from the running app with Playwright (Chromium) on
a freshly seeded database (`python scripts/seed_data.py --reset`) at 1440×1000 desktop (390×844
for the mobile capture), waiting for network idle and view transitions before each capture.
