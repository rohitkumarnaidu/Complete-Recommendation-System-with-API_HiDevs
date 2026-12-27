# SkillForge — 2-Minute Demo Script

**Before the clock starts (setup, ~30s):**

```bash
python scripts/seed_data.py --reset
uvicorn api.app:app --port 8000
```

Open two tabs:

- Dashboard: <http://localhost:8000/>
- Swagger UI: <http://localhost:8000/docs>

Optional: run `bash demo/demo.sh` in a third terminal for the scripted API walkthrough.
Default API key is `dev-api-key` (change via `API_KEY` env var). The assignment-compatible
endpoints `GET /recommend/{user_id}`, `POST /feedback`, `GET /health` and `GET /metrics` are public
(no API key needed): `curl "http://localhost:8000/recommend/1?limit=3"`.

---

## 0:00–0:20 — Problem & Architecture (20s)

**Say:** "SkillForge is a career-skills learning platform. This capstone recommends courses,
labs and guides using a hybrid engine: content matching, collaborative filtering, item similarity,
a skill knowledge graph and popularity — behind an authenticated, cached FastAPI service with six
SQLite tables."

**Show:** README architecture diagram or `demo/screenshots/api-docs.png` briefly. Mention six SQLite
tables (`users`, `content`, `skills`, `user_skills`, `content_skills`, `interactions`), 40 learners,
14 skills, 44 content items and ~1,011 interactions seeded deterministically.

## 0:20–0:50 — Dashboard & Warm Recommendations (30s)

**Open:** <http://localhost:8000/> (dashboard auto-connects with `dev-api-key`).

**Show:**

1. Top KPI cards update live: API requests, P95 latency, cache hit rate, recommendations served.
2. Learner selector defaults to a warm learner (e.g. *Aarav Sharma*). Recommendation cards show
   relevance score, difficulty, rating, duration, explanations, matched skills, component score bars
   and recall source chips.
3. Click **Recommend** a second time — the cache chip flips from **cache miss** to **cache hit ⚡**.
   Note the latency drop in the performance panel.
4. Point out the learner profile panel on the right (interaction counts, desired skills, top skill
   signals) and the variant badge (`control` vs `treatment`).

**Screenshot:** `demo/screenshots/dashboard.png`

## 0:50–1:10 — Cold-Start Onboarding & Real-Time Feedback (20s)

**Show:**

1. Select **✨ New visitor (cold start)** in the learner dropdown. The cold-start onboarding panel
   appears with skill chips and experience level.
2. Pick **Python** and **Machine Learning**, then click **Recommend**. Point out the badges:
   `strategy: cold_start_profile`, `cold start`, variant and explanation reasons
   (profile match + skill graph + popularity).
3. Switch back to a warm learner, then click **👍 Like** on a recommendation. A toast confirms the
   event weight, updated skills and cache entries invalidated. Recommendations immediately re-rank
   with the feedback reflected; the profile panel updates live.
4. Click **👎 Dislike** on a top recommendation: it disappears from the next ranking (real-time
   personalization + cache invalidation).

**Screenshot:** `demo/screenshots/cold-start.png`

## 1:10–1:35 — Knowledge Graph, A/B Experiment & Metrics (25s)

**Show:**

1. **Skill knowledge graph** panel: 14 nodes, 40 weighted edges (prerequisites dashed mint,
   co-occurrence grey). Click **Machine Learning** — the learning path shows
   `Python → Statistics → Machine Learning` with related skills nearby.
2. **A/B experiment** panel: control (legacy popularity ranker) vs treatment (full hybrid + KG + MMR).
   Assignment is deterministic SHA-256; feedback events are tagged with the variant.
   Point to the positive rate / average signal per variant.
3. **API performance** panel: per-endpoint calls, average latency, error rate. Mention
   `X-Request-ID` / `X-Trace-ID` tracing headers and structured JSON logs.
4. Open Swagger UI <http://localhost:8000/docs> and authorize with `dev-api-key` to show the
   OpenAPI contract (strict validation, consistent error envelope).

**Screenshot:** `demo/screenshots/knowledge-graph.png`, `demo/screenshots/api-docs.png`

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
with cache bypass — both under the 200 ms target with zero errors. 54 tests pass with 99% core
coverage. The README, SPEC, evaluation and load reports, Postman collection, demo and ZIP artifact
are all included."

**Show:** `evaluation_report.md` K=5 table, `load_test_report.md` results and
`postman_collection.json` (optional).

---

## Backup talking points

- **Error handling:** missing API key → `401 {"error": {"code": "unauthorized", ...}}` with
  `WWW-Authenticate: ApiKey`; unknown learner → `404`; duplicate email → `409`; bad payload → `422`
  with field-level details; unexpected failure → `500` with request ID and no stack leak.
- **Compatibility:** public `GET /recommend/{user_id}`, `POST /feedback` (accepts
  `content_id`/`type`/`rating` aliases), `GET /health`, `GET /metrics`; physical tables `content` and
  `content_skills`.
- **Caching:** TTL + LRU response cache, deep-copied responses, 60 s catalog snapshot + similarity
  caches; prefix invalidation (`user:{id}:`, `similar:`) and snapshot invalidation on feedback;
  `refresh=true` bypass; `POST /api/v1/cache/clear`.
- **Docker:** `docker compose up --build` runs non-root container with healthcheck and persistent
  volume.
- **Deployment:** Render/Heroku/Fly notes in README, including Postgres URL normalization.

## Regenerate screenshots (optional)

With the server running and Node.js available:

```bash
npx --yes playwright@latest screenshot \
  --viewport-size "1440,1800" --full-page --wait-for-timeout 2500 \
  http://localhost:8000/ demo/screenshots/dashboard.png
```

(Playwright downloads a browser on first use; pre-generated screenshots are included in
`demo/screenshots/`.)
