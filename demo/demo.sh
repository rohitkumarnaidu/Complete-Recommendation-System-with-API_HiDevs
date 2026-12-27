#!/usr/bin/env bash
# SkillForge API walkthrough — run against a live server:
#   python scripts/seed_data.py --reset
#   uvicorn api.app:app --port 8000
#   bash demo/demo.sh
set -euo pipefail

BASE="${BASE:-http://localhost:8000}"
API_KEY="${API_KEY:-dev-api-key}"
AUTH="X-API-Key: ${API_KEY}"

pretty() {
  python -c 'import json,sys; print(json.dumps(json.load(sys.stdin), indent=2))'
}

section() {
  printf '\n=== %s ===\n' "$1"
}

section "1. Health check (public)"
curl -fsS "$BASE/health" | python -c 'import json,sys; d=json.load(sys.stdin); print("status:", d["status"], "| version:", d["version"], "| database:", d["database"])'

section "2. Assignment-compatible GET /recommend/{user_id} (public, cache miss)"
curl -fsS -X POST -H "$AUTH" "$BASE/api/v1/cache/clear" > /dev/null
curl -fsS "$BASE/recommend/1?limit=5" \
  | python -c 'import json,sys; d=json.load(sys.stdin); print("variant:", d["variant"], "| strategy:", d["strategy"], "| cache_hit:", d["cache_hit"]); print("\n".join("  #{r} {t} [content_id={c}] ({s:.3f}) — {reason}".format(r=i["rank"], t=i["title"], c=i["content_id"], s=i["score"], reason=i["reasons"][0]) for i in d["recommendations"]))'

section "3. Same public call again (cache hit)"
curl -fsS "$BASE/recommend/1?limit=5" \
  | python -c 'import json,sys; d=json.load(sys.stdin); print("cache_hit:", d["cache_hit"], "| variant:", d["variant"])'

section "4. Versioned GET /api/v1/recommendations/{user_id} (API key, forced refresh)"
curl -fsS -H "$AUTH" "$BASE/api/v1/recommendations/1?k=5&refresh=true" \
  | python -c 'import json,sys; d=json.load(sys.stdin); print("cache_hit:", d["cache_hit"], "| variant:", d["variant"], "| top:", [i["title"] for i in d["recommendations"][:3]])'

section "5. Cold-start onboarding profile (anonymous)"
curl -fsS -X POST "$BASE/api/v1/recommendations" \
  -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"k":5,"profile":{"desired_skills":["python","machine-learning"],"preferred_categories":["AI & ML"],"experience_level":"beginner"}}' \
  | python -c 'import json,sys; d=json.load(sys.stdin); print("strategy:", d["strategy"], "| cold_start:", d["cold_start"]); print("\n".join("  #{r} {t} ({s:.3f}) skills={sk}".format(r=i["rank"], t=i["title"], s=i["score"], sk=i["matched_skills"]) for i in d["recommendations"]))'

section "6. Real-time feedback via public POST /feedback (content_id/type aliases)"
curl -fsS -X POST "$BASE/feedback" \
  -H "Content-Type: application/json" \
  -d '{"user_id":1,"content_id":4,"type":"like","context":{"source":"demo.sh"}}' \
  | python -c 'import json,sys; d=json.load(sys.stdin); print("event:", d["interaction_type"], "| content_id:", d["content_id"], "| weight:", d["weight"], "| updated_skills:", d["updated_skills"], "| invalidated:", d["cache_entries_invalidated"])'

section "7. Rating-only feedback via content_id/rating aliases (public)"
curl -fsS -X POST "$BASE/feedback" \
  -H "Content-Type: application/json" \
  -d '{"user_id":1,"content_id":5,"rating":5}' \
  | python -c 'import json,sys; d=json.load(sys.stdin); print("event:", d["interaction_type"], "| rating:", d["value"], "| weight:", d["weight"], "| user_id:", d["user_id"])'

section "8. Recommendations after feedback — cache invalidated (public)"
curl -fsS "$BASE/recommend/1?limit=5" \
  | python -c 'import json,sys; d=json.load(sys.stdin); print("cache_hit:", d["cache_hit"], "| top:", [i["title"] for i in d["recommendations"][:3]])'

section "9. Learner profile"
curl -fsS -H "$AUTH" "$BASE/api/v1/users/1/profile" \
  | python -c 'import json,sys; d=json.load(sys.stdin); print(d["user"]["name"], "| variant:", d["assigned_variant"], "| stats:", d["stats"]["interaction_count"], "events; top skills:", [s["name"] for s in d["top_skills"][:3]])'

section "10. Similar items"
curl -fsS -H "$AUTH" "$BASE/api/v1/items/1/similar?k=3&refresh=true" \
  | python -c 'import json,sys; d=json.load(sys.stdin); print(d["title"], "->"); print("\n".join("  {t} ({s:.3f}) shared={sh}".format(t=i["title"], s=i["score"], sh=i["shared_skills"]) for i in d["similar_items"]))'

section "11. Learning path from knowledge graph"
curl -fsS -H "$AUTH" "$BASE/api/v1/skills/machine-learning/learning-path" \
  | python -c 'import json,sys; d=json.load(sys.stdin); print(" -> ".join(s["name"] for s in d["learning_path"])); print("related:", ", ".join(r["name"] for r in d["related_skills"][:5]))'

section "12. A/B experiment summary"
curl -fsS -H "$AUTH" "$BASE/api/v1/experiments" \
  | python -c 'import json,sys; d=json.load(sys.stdin); [print("  {n}: events={e} users={u} positive_rate={p} avg_signal={a}".format(n=n, e=v["events"], u=v["users"], p=v["positive_rate"], a=v["avg_signal"])) for n,v in d["variants"].items()]'

section "13. Performance metrics via public GET /metrics"
curl -fsS "$BASE/metrics" \
  | python -c 'import json,sys; d=json.load(sys.stdin); print("requests:", d["requests"]["total"], "| errors:", d["requests"]["errors"], "| p95_ms:", d["latency_ms"]["p95_ms"], "| cache_hit_rate:", d["engine"]["cache"]["hit_rate"], "| served:", d["engine"]["recommendations_served"])'

section "14. Error handling (missing API key)"
curl -s -o /tmp/skillforge_auth_error.json -w "HTTP %{http_code}\n" "$BASE/api/v1/users"
pretty < /tmp/skillforge_auth_error.json

section "Demo complete"
printf 'Swagger docs: %s/docs | Dashboard: %s/\n' "$BASE" "$BASE"
