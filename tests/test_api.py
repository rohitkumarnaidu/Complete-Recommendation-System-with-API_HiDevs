"""API tests: auth, validation, recommendations, feedback, catalog and observability."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.app import DEFAULT_API_KEY, create_app
from api.observability import MetricsCollector, format_request_log, new_request_id, new_trace_id
from data.database import DatabaseManager
from engine.orchestrator import RecommendationEngine

API = "/api/v1"


# ===========================================================================
# Public endpoints, docs & auth
# ===========================================================================
def test_public_health_dashboard_docs_and_openapi(client):
    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "healthy"
    assert body["database"] == "connected"
    assert body["version"] == "1.0.0"
    assert body["uptime_seconds"] >= 0

    dashboard = client.get("/")
    assert dashboard.status_code == 200
    assert dashboard.headers["content-type"].startswith("text/html")
    assert "SkillForge" in dashboard.text
    assert "/api/v1/recommendations" in dashboard.text

    docs = client.get("/docs")
    assert docs.status_code == 200 and "swagger" in docs.text.lower()

    openapi = client.get("/openapi.json").json()
    assert openapi["info"]["title"] == "SkillForge Recommendation API"
    assert openapi["info"]["version"] == "1.0.0"
    for route in (
        "/health",
        "/recommend/{user_id}",
        "/feedback",
        "/metrics",
        "/api/v1/recommendations",
        "/api/v1/recommendations/{user_id}",
        "/api/v1/feedback",
        "/api/v1/users",
        "/api/v1/users/{user_id}/profile",
        "/api/v1/items",
        "/api/v1/items/{item_id}/similar",
        "/api/v1/knowledge-graph",
        "/api/v1/skills/{skill_ref}/learning-path",
        "/api/v1/experiments",
        "/api/v1/evaluation",
        "/api/v1/metrics",
        "/api/v1/cache/clear",
    ):
        assert route in openapi["paths"], route
    description = openapi["info"]["description"]
    assert "dev-api-key" not in description
    assert "X_API_KEY" in description
    schemas = openapi["components"]["schemas"]
    assert "RecommendationRequest" in schemas
    assert "FeedbackRequest" in schemas
    assert "content_id" in schemas["RecommendationItemResponse"]["properties"]
    assert "content_id" in schemas["FeedbackResponse"]["properties"]


def test_dashboard_static_assets_are_self_hosted(client):
    dashboard = client.get("/")
    assert dashboard.status_code == 200
    assert "no-cache" in dashboard.headers.get("cache-control", "")

    css = client.get("/static/css/app.css")
    assert css.status_code == 200
    assert css.headers["content-type"].startswith("text/css")
    assert "--font-serif" in css.text and "@font-face" in css.text

    app_js = client.get("/static/js/app.js")
    assert app_js.status_code == 200
    assert "javascript" in app_js.headers["content-type"]

    for module in ("api", "charts", "covers", "domain", "icons", "views"):
        response = client.get(f"/static/js/{module}.js")
        assert response.status_code == 200, module
        assert "javascript" in response.headers["content-type"]

    for asset in (
        "/static/favicon.svg",
        "/static/fonts/InstrumentSans-Variable.woff2",
        "/static/fonts/InstrumentSerif-Regular.woff2",
        "/static/fonts/JetBrainsMono-Variable.woff2",
    ):
        response = client.get(asset)
        assert response.status_code == 200, asset
        assert response.content


def test_api_key_authentication_variants_and_error_envelope(client):
    missing = client.get(f"{API}/users")
    assert missing.status_code == 401
    assert missing.headers["www-authenticate"] == "ApiKey"
    error = missing.json()["error"]
    assert error["code"] == "unauthorized"
    assert "X-API-Key" in error["message"]
    assert error["request_id"] == missing.headers["x-request-id"]

    wrong = client.get(f"{API}/users", headers={"X-API-Key": "wrong-key"})
    assert wrong.status_code == 401
    assert wrong.json()["error"]["code"] == "unauthorized"

    # Bearer fallback is supported for Swagger UI / standard clients.
    bearer = client.get(f"{API}/users?limit=1", headers={"Authorization": "Bearer test-api-key"})
    assert bearer.status_code == 200
    assert bearer.json()["total"] == 40

    basic = client.get(f"{API}/users", headers={"Authorization": "Basic abc"})
    assert basic.status_code == 401

    ok = client.get(f"{API}/users?limit=1", headers={"X-API-Key": "test-api-key"})
    assert ok.status_code == 200


def test_request_tracing_headers_and_custom_ids(client):
    response = client.get("/health", headers={"X-Request-ID": "req-abc-123", "X-Trace-ID": "trace-xyz"})
    assert response.status_code == 200
    assert response.headers["x-request-id"] == "req-abc-123"
    assert response.headers["x-trace-id"] == "trace-xyz"
    assert float(response.headers["x-process-time-ms"]) >= 0.0
    assert response.headers["server-timing"].startswith("app;dur=")

    generated = client.get(f"{API}/users?limit=1", headers={"X-API-Key": "test-api-key"})
    assert generated.headers["x-request-id"]
    assert generated.headers["x-trace-id"]
    assert generated.headers["x-request-id"] != generated.headers["x-trace-id"]
    assert len(generated.headers["x-request-id"]) <= 128
    assert generated.headers["server-timing"].startswith("app;dur=")

    auth_failure = client.get(f"{API}/users", headers={"X-Request-ID": " auth-req-1 "})
    assert auth_failure.status_code == 401
    assert auth_failure.headers["x-request-id"] == "auth-req-1"
    assert auth_failure.json()["error"]["request_id"] == "auth-req-1"

    # Blank IDs are replaced with generated ones.
    blank = client.get("/health", headers={"X-Request-ID": "   ", "X-Trace-ID": ""})
    assert blank.headers["x-request-id"] and blank.headers["x-trace-id"]


# ===========================================================================
# Recommendations
# ===========================================================================
def test_get_recommendations_warm_cache_refresh_and_validation(client, auth_headers):
    first = client.get(f"{API}/recommendations/1?k=5", headers=auth_headers)
    assert first.status_code == 200
    body = first.json()
    assert body["user_id"] == 1
    assert body["cold_start"] is False
    assert body["strategy"] == "hybrid_personalized"
    assert body["k"] == 5
    assert len(body["recommendations"]) == 5
    assert body["cache_hit"] is False
    assert body["variant"] in {"control", "treatment"}
    ranks = [item["rank"] for item in body["recommendations"]]
    assert ranks == [1, 2, 3, 4, 5]
    assert all(item["reasons"] for item in body["recommendations"])
    assert all(item["title"] for item in body["recommendations"])
    assert all(
        set(item["component_scores"])
        == {"content", "collaborative", "item_similarity", "knowledge_graph", "popularity", "quality", "freshness"}
        for item in body["recommendations"]
    )

    second = client.get(f"{API}/recommendations/1?k=5", headers=auth_headers)
    assert second.status_code == 200
    assert second.json()["cache_hit"] is True
    assert [item["item_id"] for item in second.json()["recommendations"]] == [
        item["item_id"] for item in body["recommendations"]
    ]

    refreshed = client.get(f"{API}/recommendations/1?k=5&refresh=true", headers=auth_headers)
    assert refreshed.status_code == 200 and refreshed.json()["cache_hit"] is False

    treatment = client.get(f"{API}/recommendations/1?k=3&variant=treatment", headers=auth_headers)
    assert treatment.status_code == 200 and treatment.json()["variant"] == "treatment"
    control = client.get(f"{API}/recommendations/1?k=3&variant=control", headers=auth_headers)
    assert control.status_code == 200 and control.json()["variant"] == "control"
    assert all(item["component_scores"]["collaborative"] == 0.0 for item in control.json()["recommendations"])

    missing = client.get(f"{API}/recommendations/999999", headers=auth_headers)
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"

    bad_k = client.get(f"{API}/recommendations/1?k=0", headers=auth_headers)
    assert bad_k.status_code == 422
    assert bad_k.json()["error"]["code"] == "validation_error"
    assert any("k" in detail["loc"] for detail in bad_k.json()["error"]["details"])

    too_many = client.get(f"{API}/recommendations/1?k=51", headers=auth_headers)
    assert too_many.status_code == 422

    bad_variant = client.get(f"{API}/recommendations/1?variant=experimental", headers=auth_headers)
    assert bad_variant.status_code == 422

    bad_user = client.get(f"{API}/recommendations/not-an-int", headers=auth_headers)
    assert bad_user.status_code == 422


def test_post_recommendations_cold_start_profile_and_warm(client, auth_headers):
    anonymous = client.post(f"{API}/recommendations", json={"k": 4}, headers=auth_headers)
    assert anonymous.status_code == 200
    body = anonymous.json()
    assert body["user_id"] is None
    assert body["cold_start"] is True
    assert body["strategy"] == "cold_start_popularity"
    assert len(body["recommendations"]) == 4
    assert body["variant"] in {"control", "treatment"}

    payload = {
        "user_id": None,
        "k": 5,
        "profile": {
            "desired_skills": ["machine-learning", "python"],
            "preferred_categories": ["AI & ML"],
            "experience_level": "beginner",
            "desired_role": "ML Engineer",
            "skill_interests": {"machine-learning": 0.9},
        },
    }
    profiled = client.post(f"{API}/recommendations", json=payload, headers=auth_headers)
    assert profiled.status_code == 200
    body = profiled.json()
    assert body["cold_start"] is True
    assert body["strategy"] == "cold_start_profile"
    assert body["recommendations"]
    titles = [item["title"] for item in body["recommendations"]]
    assert any("Machine Learning" in title or "Scikit-learn" in title for title in titles)
    assert any(item["matched_skills"] for item in body["recommendations"])

    # Same anonymous profile is cached deterministically.
    again = client.post(f"{API}/recommendations", json=payload, headers=auth_headers)
    assert again.status_code == 200 and again.json()["cache_hit"] is True
    assert again.json()["variant"] == body["variant"]

    # Bypass cache and override variant.
    forced = client.post(
        f"{API}/recommendations",
        json={**payload, "refresh": True, "variant": "control"},
        headers=auth_headers,
    )
    assert forced.status_code == 200
    assert forced.json()["cache_hit"] is False and forced.json()["variant"] == "control"

    warm = client.post(f"{API}/recommendations", json={"user_id": 1, "k": 3}, headers=auth_headers)
    assert warm.status_code == 200
    warm_body = warm.json()
    assert warm_body["user_id"] == 1 and warm_body["cold_start"] is False
    assert len(warm_body["recommendations"]) == 3

    cold_user = client.post(f"{API}/recommendations", json={"user_id": 8, "k": 3}, headers=auth_headers)
    assert cold_user.status_code == 200
    assert cold_user.json()["cold_start"] is True and cold_user.json()["strategy"] == "cold_start_profile"

    assert (
        client.post(f"{API}/recommendations", json={"user_id": 999999}, headers=auth_headers).status_code
        == 404
    )


def test_post_recommendations_validation_errors(client, auth_headers):
    cases = [
        {"k": 0},
        {"k": 51},
        {"k": "many"},
        {"user_id": -1},
        {"variant": "unknown"},
        {"unexpected": True},
        {"profile": {"experience_level": "guru"}},
        {"profile": {"desired_skills": "python"}},
        {"profile": {"skill_interests": {"python": 1.5}}},
        {"profile": {"skill_interests": {"python": "high"}}},
        {"profile": {"desired_skills": ["x"] * 26}},
        {"profile": {"extra": "nope"}},
    ]
    for payload in cases:
        response = client.post(f"{API}/recommendations", json=payload, headers=auth_headers)
        assert response.status_code == 422, (payload, response.text)
        assert response.json()["error"]["code"] == "validation_error"


def test_malformed_json_returns_validation_envelope(client, auth_headers):
    response = client.post(
        f"{API}/recommendations",
        content='{"user_id": 1, ',
        headers={**auth_headers, "Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert response.json()["error"]["request_id"] == response.headers["x-request-id"]


# ===========================================================================
# Feedback
# ===========================================================================
def test_feedback_records_event_invalidates_cache_and_updates_profile(client, auth_headers):
    warmed = client.get(f"{API}/recommendations/1?k=5", headers=auth_headers)
    assert warmed.status_code == 200 and warmed.json()["cache_hit"] is False

    feedback = client.post(
        f"{API}/feedback",
        json={
            "user_id": 1,
            "item_id": 4,
            "interaction_type": "like",
            "variant": "treatment",
            "context": {"source": "pytest", "surface": "home"},
        },
        headers=auth_headers,
    )
    assert feedback.status_code == 201
    data = feedback.json()
    assert data["user_id"] == 1 and data["item_id"] == 4
    assert data["interaction_type"] == "like"
    assert data["weight"] == 1.0
    assert data["variant"] == "treatment"
    assert data["context"] == {"source": "pytest", "surface": "home"}
    assert data["profile_updated"] is True
    assert isinstance(data["updated_skills"], list)
    assert data["cache_entries_invalidated"] >= 1
    assert data["interaction_id"] > 0
    assert data["created_at"]

    after = client.get(f"{API}/recommendations/1?k=5", headers=auth_headers)
    assert after.status_code == 200
    assert after.json()["cache_hit"] is False
    assert 4 not in [item["item_id"] for item in after.json()["recommendations"]]

    rating = client.post(
        f"{API}/feedback",
        json={"user_id": 2, "item_id": 5, "interaction_type": "rate", "value": 5},
        headers=auth_headers,
    )
    assert rating.status_code == 201
    assert rating.json()["weight"] == 1.5
    assert rating.json()["variant"] in {"control", "treatment"}

    neutral = client.post(
        f"{API}/feedback",
        json={"user_id": 2, "item_id": 6, "interaction_type": "rate", "value": 3},
        headers=auth_headers,
    )
    assert neutral.status_code == 201
    assert neutral.json()["weight"] == 0.0
    assert neutral.json()["profile_updated"] is False

    dislike = client.post(
        f"{API}/feedback",
        json={"user_id": 3, "item_id": 1, "interaction_type": "dislike"},
        headers=auth_headers,
    )
    assert dislike.status_code == 201 and dislike.json()["weight"] == -1.5

    profile = client.get(f"{API}/users/1/profile", headers=auth_headers).json()
    assert profile["stats"]["interaction_count"] >= 1
    assert profile["stats"]["cold_start"] is False
    assert profile["stats"]["interaction_types"].get("like", 0) >= 1


def test_feedback_validation_and_not_found_errors(client, auth_headers):
    cases = [
        {"user_id": 1, "item_id": 1, "interaction_type": "rate"},
        {"user_id": 1, "item_id": 1, "interaction_type": "rate", "value": 0},
        {"user_id": 1, "item_id": 1, "interaction_type": "rate", "value": 6},
        {"user_id": 1, "item_id": 1, "interaction_type": "like", "value": -1},
        {"user_id": 1, "item_id": 1, "interaction_type": "teleport"},
        {"user_id": 0, "item_id": 1, "interaction_type": "like"},
        {"user_id": 1, "item_id": 1, "interaction_type": "like", "variant": "nope"},
        {"user_id": 1, "item_id": 1, "interaction_type": "like", "context": {f"k{i}": i for i in range(31)}},
        {"user_id": 1, "item_id": 1, "interaction_type": "like", "extra": 1},
        {"user_id": 1, "item_id": 1, "interaction_type": "like", "value": "abc"},
    ]
    for payload in cases:
        response = client.post(f"{API}/feedback", json=payload, headers=auth_headers)
        assert response.status_code == 422, (payload, response.text)
        assert response.json()["error"]["code"] == "validation_error"

    missing_user = client.post(
        f"{API}/feedback",
        json={"user_id": 999999, "item_id": 1, "interaction_type": "like"},
        headers=auth_headers,
    )
    assert missing_user.status_code == 404
    assert missing_user.json()["error"]["code"] == "not_found"

    missing_item = client.post(
        f"{API}/feedback",
        json={"user_id": 1, "item_id": 999999, "interaction_type": "like"},
        headers=auth_headers,
    )
    assert missing_item.status_code == 404


# ===========================================================================
# Users
# ===========================================================================
def test_users_create_list_profile_and_errors(client, auth_headers):
    created = client.post(
        f"{API}/users",
        json={
            "name": "  API Learner ",
            "email": "Api.Learner@Example.com",
            "desired_role": "ML Engineer",
            "experience_level": "intermediate",
            "desired_skills": ["Python", "machine-learning"],
            "preferred_categories": ["AI & ML"],
            "skills": [
                {"skill": "python", "proficiency": 0.5, "interest": 0.9},
                {"skill": "Machine Learning", "proficiency": 0.2, "interest": 0.8},
            ],
        },
        headers=auth_headers,
    )
    assert created.status_code == 201
    user = created.json()
    assert user["id"] > 40
    assert user["name"] == "API Learner"
    assert user["email"] == "api.learner@example.com"
    assert user["desired_skills"] == ["python", "machine-learning"]
    assert len(user["skills"]) == 2
    assert user["skills"][0]["slug"] == "python"
    assert user["created_at"]
    assert user["cold_start"] is True

    duplicate = client.post(
        f"{API}/users",
        json={"name": "Duplicate", "email": "api.learner@example.com"},
        headers=auth_headers,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "conflict"

    listing = client.get(f"{API}/users?limit=5&offset=0", headers=auth_headers)
    assert listing.status_code == 200
    listing_body = listing.json()
    assert listing_body["total"] == 41
    assert listing_body["limit"] == 5 and listing_body["offset"] == 0
    assert len(listing_body["users"]) == 5
    assert listing_body["users"][0]["id"] == 1
    assert listing_body["users"][0]["cold_start"] is False
    all_users = client.get(f"{API}/users?limit=200", headers=auth_headers).json()["users"]
    assert sum(1 for entry in all_users if entry["cold_start"]) == 6  # 5 seeded + created above

    tail = client.get(f"{API}/users?limit=100&offset=40", headers=auth_headers)
    assert tail.status_code == 200
    assert any(entry["id"] == user["id"] for entry in tail.json()["users"])

    profile = client.get(f"{API}/users/1/profile", headers=auth_headers)
    assert profile.status_code == 200
    profile_body = profile.json()
    assert profile_body["user"]["id"] == 1
    assert profile_body["stats"]["interaction_count"] > 0
    assert profile_body["stats"]["positive_events"] > 0
    assert profile_body["stats"]["last_interaction_at"]
    assert profile_body["top_skills"]
    assert profile_body["assigned_variant"] in {"control", "treatment"}

    cold_profile = client.get(f"{API}/users/8/profile", headers=auth_headers).json()
    assert cold_profile["stats"]["cold_start"] is True
    assert cold_profile["stats"]["interaction_count"] == 0
    assert cold_profile["stats"]["last_interaction_at"] is None

    new_profile = client.get(f"{API}/users/{user['id']}/profile", headers=auth_headers).json()
    assert new_profile["stats"]["cold_start"] is True
    assert new_profile["user"]["desired_role"] == "ML Engineer"

    missing = client.get(f"{API}/users/999999/profile", headers=auth_headers)
    assert missing.status_code == 404
    missing_list = client.get(f"{API}/users/999999", headers=auth_headers)
    assert missing_list.status_code == 404

    # Validation on user creation and listing.
    bad_users = [
        {"name": "", "email": "a@b.com"},
        {"name": "A", "email": "not-an-email"},
        {"name": "A", "email": "a@b.com", "experience_level": "guru"},
        {"name": "A", "email": "a@b.com", "skills": [{"skill": "python", "proficiency": 2}]},
        {"name": "A", "email": "a@b.com", "skills": [{"skill": "python", "interest": -0.1}]},
        {"name": "A", "email": "a@b.com", "unknown_field": True},
    ]
    for payload in bad_users:
        response = client.post(f"{API}/users", json=payload, headers=auth_headers)
        assert response.status_code == 422, (payload, response.text)
        assert response.json()["error"]["code"] == "validation_error"

    # Unknown skill is validated by the engine -> 400 validation error envelope.
    unknown_skill = client.post(
        f"{API}/users",
        json={"name": "A", "email": "a@b.com", "desired_skills": ["warp-drive"]},
        headers=auth_headers,
    )
    assert unknown_skill.status_code == 400
    assert unknown_skill.json()["error"]["code"] == "validation_error"

    assert client.get(f"{API}/users?limit=0", headers=auth_headers).status_code == 422
    assert client.get(f"{API}/users?limit=201", headers=auth_headers).status_code == 422


# ===========================================================================
# Catalog, similar items & knowledge graph
# ===========================================================================
def test_items_catalog_filters_and_validation(client, auth_headers):
    all_items = client.get(f"{API}/items?limit=10", headers=auth_headers)
    assert all_items.status_code == 200
    body = all_items.json()
    assert body["total"] == 44
    assert len(body["items"]) == 10
    first = body["items"][0]
    assert first["item_id"] == 1
    assert first["title"] and first["category"] and first["difficulty"]
    assert isinstance(first["skills"], list)
    assert isinstance(first["tags"], list)
    stats = body["stats"]
    assert stats["count"] == 44
    assert stats["average_duration_minutes"] == pytest.approx(234.5, abs=0.1)
    assert stats["latest_updated_at"]

    filtered = client.get(f"{API}/items?category=Data&difficulty=beginner", headers=auth_headers)
    assert filtered.status_code == 200
    filtered_body = filtered.json()
    assert filtered_body["total"] == 3
    assert all(
        item["category"] == "Data" and item["difficulty"] == "beginner"
        for item in filtered_body["items"]
    )

    paged = client.get(f"{API}/items?limit=5&offset=42", headers=auth_headers)
    assert paged.status_code == 200
    assert len(paged.json()["items"]) == 2

    assert client.get(f"{API}/items?difficulty=expert", headers=auth_headers).status_code == 422
    assert client.get(f"{API}/items?limit=101", headers=auth_headers).status_code == 422
    assert client.get(f"{API}/items?offset=-1", headers=auth_headers).status_code == 422


def test_similar_items_endpoint_cache_and_errors(client, auth_headers):
    first = client.get(f"{API}/items/1/similar?k=4", headers=auth_headers)
    assert first.status_code == 200
    body = first.json()
    assert body["item_id"] == 1
    assert body["title"] == "Python Foundations: Syntax to Scripts"
    assert "Python" in body["skills"]
    assert len(body["similar_items"]) == 4
    assert body["cache_hit"] is False
    assert all(item["item_id"] != 1 for item in body["similar_items"])
    scores = [item["score"] for item in body["similar_items"]]
    assert scores == sorted(scores, reverse=True)

    cached = client.get(f"{API}/items/1/similar?k=4", headers=auth_headers)
    assert cached.status_code == 200 and cached.json()["cache_hit"] is True

    refreshed = client.get(f"{API}/items/1/similar?k=4&refresh=true", headers=auth_headers)
    assert refreshed.status_code == 200 and refreshed.json()["cache_hit"] is False

    missing = client.get(f"{API}/items/999999/similar", headers=auth_headers)
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"

    assert client.get(f"{API}/items/1/similar?k=0", headers=auth_headers).status_code == 422
    assert client.get(f"{API}/items/1/similar?k=51", headers=auth_headers).status_code == 422


def test_knowledge_graph_and_learning_path_endpoints(client, auth_headers):
    graph = client.get(f"{API}/knowledge-graph", headers=auth_headers)
    assert graph.status_code == 200
    body = graph.json()
    assert body["stats"]["node_count"] == 14
    assert body["stats"]["edge_count"] == len(body["edges"])
    assert len(body["nodes"]) == 14
    node = next(n for n in body["nodes"] if n["slug"] == "machine-learning")
    assert node["name"] == "Machine Learning"
    assert "python" in node["prerequisites"]
    assert any(edge["relation"] == "prerequisite" for edge in body["edges"])

    path = client.get(f"{API}/skills/machine-learning/learning-path", headers=auth_headers)
    assert path.status_code == 200
    path_body = path.json()
    assert path_body["target"]["slug"] == "machine-learning"
    slugs = [step["slug"] for step in path_body["learning_path"]]
    assert slugs[-1] == "machine-learning"
    assert "python" in slugs and "statistics" in slugs
    assert path_body["learning_path"][-1]["is_target"] is True
    assert path_body["related_skills"]

    by_name = client.get(f"{API}/skills/Machine%20Learning/learning-path", headers=auth_headers)
    assert by_name.status_code == 200
    assert by_name.json()["target"]["slug"] == "machine-learning"

    missing = client.get(f"{API}/skills/warp-drive/learning-path", headers=auth_headers)
    assert missing.status_code == 404
    missing_body = missing.json()
    assert missing_body["error"]["code"] == "not_found"
    assert missing_body["error"]["request_id"] == missing.headers["x-request-id"]


# ===========================================================================
# Experiments, cache & metrics
# ===========================================================================
def test_experiments_summary_and_assignment(client, auth_headers):
    response = client.get(f"{API}/experiments", headers=auth_headers)
    assert response.status_code == 200
    body = response.json()
    assert set(body["variants"]) == {"control", "treatment"}
    assert body["assignment"] == "deterministic_sha256"
    assert body["variants"]["control"]["events"] > 0
    assert body["variants"]["treatment"]["events"] > 0
    assert body["leader_by_positive_rate"] in {"control", "treatment", None}
    config = body["variants_config"]
    assert set(config) == {"control", "treatment"}
    assert sum(config["control"]["weights"].values()) == pytest.approx(1.0)
    assert sum(config["treatment"]["weights"].values()) == pytest.approx(1.0)
    assert config["control"]["use_knowledge_graph"] is False
    assert config["treatment"]["use_knowledge_graph"] is True
    assert config["treatment"]["diversity_lambda"] < 1.0
    participation = body["participation"]
    assert participation["total_learners"] == 40
    assert participation["participating_learners"] == 35
    assert participation["excluded_learners"] == 5
    assert participation["excluded_reasons"]["no_feedback"] == 5
    assert len(participation["excluded"]) == 5
    assert all(entry["event_count"] == 0 for entry in participation["excluded"])
    assert all(entry["reason"] == "no_feedback" for entry in participation["excluded"])

    first = client.get(f"{API}/experiments/assignment/42", headers=auth_headers)
    second = client.get(f"{API}/experiments/assignment/42", headers=auth_headers)
    assert first.status_code == 200
    assert first.json() == second.json()
    assert first.json()["variant"] in {"control", "treatment"}
    assert first.json()["experiment"] == "skillforge-ab-v1"
    assert client.get(f"{API}/experiments/assignment/0", headers=auth_headers).status_code == 422


def test_offline_evaluation_endpoint_exposes_precision_recall_and_ndcg(client, auth_headers):
    response = client.get(f"{API}/evaluation", headers=auth_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["available"] is True
    assert body["k"] == 5
    assert body["primary_variant"] == "treatment"
    assert body["precision_at_5"] == pytest.approx(0.1086)
    assert body["recall_at_5"] == pytest.approx(0.5429)
    assert body["ndcg_at_5"] == pytest.approx(0.3604)
    assert body["users_evaluated"] == 35
    assert body["seed"] == 42
    assert set(body["variants"]) >= {"control", "treatment", "popularity_baseline", "cold_start"}
    treatment = body["variants"]["treatment"]
    assert treatment["precision_at_5"] == pytest.approx(0.1086)
    assert treatment["recall_at_5"] == pytest.approx(0.5429)
    assert treatment["ndcg_at_5"] == pytest.approx(0.3604)
    assert treatment["ranking"]["5"]["precision"] == pytest.approx(0.1086)
    control = body["variants"]["control"]
    assert treatment["ndcg_at_5"] > control["ndcg_at_5"]

    cached = client.get(f"{API}/evaluation", headers=auth_headers)
    assert cached.status_code == 200
    assert cached.json()["precision_at_5"] == body["precision_at_5"]
    assert cached.json()["generated_at"] == body["generated_at"]


def test_unmatched_404_probes_do_not_pollute_registered_error_rate(client, auth_headers):
    client.app.state.metrics.reset()
    initial = client.get(f"{API}/metrics", headers=auth_headers).json()
    assert initial["requests"]["total"] == 0
    assert initial["unmatched_404_total"] == 0

    for path in ("/v1/models", "/v1/models", "/.env"):
        probe = client.get(path)
        assert probe.status_code == 404
        assert probe.headers["server-timing"].startswith("app;dur=")

    after_probes = client.get(f"{API}/metrics", headers=auth_headers).json()
    # Only the first metrics request itself is registered; probes are tracked separately.
    assert after_probes["requests"]["total"] == 1
    assert after_probes["requests"]["errors"] == 0
    assert after_probes["requests"]["error_rate"] == 0.0
    assert after_probes["requests"]["by_status_class"] == {"2xx": 1}
    assert after_probes["unmatched_404_total"] == 3
    assert all("/v1/models" not in route for route in after_probes["endpoints"])

    matched_missing = client.get(f"{API}/recommendations/999999", headers=auth_headers)
    assert matched_missing.status_code == 404
    after_matched = client.get(f"{API}/metrics", headers=auth_headers).json()
    assert after_matched["requests"]["total"] == 3  # first metrics + second metrics + matched 404
    assert after_matched["requests"]["errors"] == 1
    assert after_matched["requests"]["error_rate"] == pytest.approx(1 / 3, abs=1e-3)
    assert after_matched["unmatched_404_total"] == 3
    assert after_matched["endpoints"]["GET /api/v1/recommendations/{user_id}"]["errors"] == 1


def test_feedback_endpoint_invalidates_cached_recommendations(client, auth_headers):
    first = client.get(f"{API}/recommendations/1?k=5", headers=auth_headers)
    assert first.status_code == 200
    assert first.json()["cache_hit"] is False
    cached = client.get(f"{API}/recommendations/1?k=5", headers=auth_headers)
    assert cached.status_code == 200
    assert cached.json()["cache_hit"] is True
    top_item = cached.json()["recommendations"][0]["item_id"]

    feedback = client.post(
        f"{API}/feedback",
        json={"user_id": 1, "item_id": top_item, "interaction_type": "dislike"},
        headers=auth_headers,
    )
    assert feedback.status_code == 201
    assert feedback.json()["cache_entries_invalidated"] >= 1

    after = client.get(f"{API}/recommendations/1?k=5", headers=auth_headers)
    assert after.status_code == 200
    assert after.json()["cache_hit"] is False
    assert top_item not in [item["item_id"] for item in after.json()["recommendations"]]

    # The public compatibility alias also invalidates cached public recommendations.
    compat = client.get("/recommend/2?limit=5")
    assert compat.status_code == 200 and compat.json()["cache_hit"] is False
    compat_cached = client.get("/recommend/2?limit=5")
    assert compat_cached.json()["cache_hit"] is True
    compat_feedback = client.post(
        "/feedback",
        json={"user_id": 2, "content_id": 1, "type": "dislike"},
    )
    assert compat_feedback.status_code == 201
    assert compat_feedback.json()["cache_entries_invalidated"] >= 1
    assert client.get("/recommend/2?limit=5").json()["cache_hit"] is False


def test_users_directory_and_recommend_latency_budget(client, auth_headers):
    # Warm imports and serializers once before timing the hot path.
    warm_users = client.get(f"{API}/users?limit=200", headers=auth_headers)
    assert warm_users.status_code == 200
    assert len(warm_users.json()["users"]) == 40
    warm_rec = client.get("/recommend/1?limit=5")
    assert warm_rec.status_code == 200

    user_latencies_ms: list[float] = []
    for _ in range(5):
        started = time.perf_counter()
        response = client.get(f"{API}/users?limit=200", headers=auth_headers)
        user_latencies_ms.append((time.perf_counter() - started) * 1000.0)
        assert response.status_code == 200
    recommend_latencies_ms: list[float] = []
    for _ in range(5):
        started = time.perf_counter()
        response = client.get("/recommend/1?limit=5")
        recommend_latencies_ms.append((time.perf_counter() - started) * 1000.0)
        assert response.status_code == 200
    uncached_started = time.perf_counter()
    uncached = client.get("/recommend/1?limit=5&refresh=true")
    uncached_ms = (time.perf_counter() - uncached_started) * 1000.0
    assert uncached.status_code == 200 and uncached.json()["cache_hit"] is False

    assert max(user_latencies_ms) < 200.0
    assert sum(user_latencies_ms) / len(user_latencies_ms) < 100.0
    assert max(recommend_latencies_ms) < 200.0
    assert uncached_ms < 200.0


def test_metrics_endpoint_tracks_requests_latency_cache_and_engine_stats(client, auth_headers):
    initial = client.get(f"{API}/metrics", headers=auth_headers)
    assert initial.status_code == 200
    initial_body = initial.json()
    assert initial_body["requests"]["total"] == 0

    # Exercise a few routes: success, cache, validation error and not found.
    assert client.get("/health").status_code == 200
    assert client.get(f"{API}/recommendations/1?k=3", headers=auth_headers).status_code == 200
    assert client.get(f"{API}/recommendations/1?k=3", headers=auth_headers).status_code == 200
    assert client.get(f"{API}/recommendations/999999", headers=auth_headers).status_code == 404
    assert client.get(f"{API}/users?limit=0", headers=auth_headers).status_code == 422
    assert client.get(f"{API}/items/1/similar?k=2", headers=auth_headers).status_code == 200

    metrics = client.get(f"{API}/metrics", headers=auth_headers)
    assert metrics.status_code == 200
    body = metrics.json()
    assert body["requests"]["total"] == 7  # metrics call itself not yet recorded
    assert body["requests"]["errors"] == 2
    assert body["requests"]["error_rate"] == pytest.approx(2 / 7, abs=1e-3)
    assert body["requests"]["by_status_class"]["2xx"] == 5
    assert body["requests"]["by_status_code"]["404"] == 1
    assert body["requests"]["by_status_code"]["422"] == 1
    assert body["requests"]["by_method"]["GET"] == 7
    assert body["requests"]["requests_per_minute"] > 0
    latency = body["latency_ms"]
    assert latency["count"] == 7
    assert latency["max_ms"] >= latency["p50_ms"] >= 0
    assert latency["p95_ms"] >= latency["p50_ms"]
    endpoints = body["endpoints"]
    assert endpoints["GET /api/v1/recommendations/{user_id}"]["count"] == 3
    assert endpoints["GET /api/v1/recommendations/{user_id}"]["errors"] == 1
    assert endpoints["GET /api/v1/users"]["errors"] == 1
    assert endpoints["GET /api/v1/recommendations/{user_id}"]["avg_ms"] >= 0
    assert endpoints["GET /health"]["count"] == 1
    assert body["application"]["name"] == "SkillForge Recommendation API"
    assert body["application"]["api_key_required"] is True
    assert body["engine"]["recommendations_served"] == 2
    assert body["engine"]["cached_responses"] == 1
    assert body["engine"]["cache"]["hits"] >= 1
    assert body["engine"]["similar_item_requests"] == 1
    assert body["experiments"]["assignment"] == "deterministic_sha256"
    assert body["experiments"]["variants"] == ["control", "treatment"]

    cleared = client.post(f"{API}/cache/clear", headers=auth_headers)
    assert cleared.status_code == 200
    assert cleared.json()["cleared"] is True
    assert cleared.json()["cache"]["size"] == 0


# ===========================================================================
# Assignment-compatible public endpoints
# ===========================================================================
def test_compatibility_recommend_metrics_and_error_handling(client):
    first = client.get("/recommend/1?limit=5")
    assert first.status_code == 200
    body = first.json()
    assert body["user_id"] == 1
    assert body["k"] == 5
    assert body["cold_start"] is False
    assert len(body["recommendations"]) == 5
    assert body["cache_hit"] is False
    assert all(item["content_id"] == item["item_id"] for item in body["recommendations"])

    cached = client.get("/recommend/1?limit=5")
    assert cached.status_code == 200
    assert cached.json()["cache_hit"] is True

    k_alias = client.get("/recommend/1?k=3&limit=10")
    assert k_alias.status_code == 200
    assert k_alias.json()["k"] == 3
    assert len(k_alias.json()["recommendations"]) == 3

    refreshed = client.get("/recommend/1?limit=3&refresh=true")
    assert refreshed.status_code == 200
    assert refreshed.json()["cache_hit"] is False
    assert refreshed.json()["k"] == 3

    cold = client.get("/recommend/8?limit=3")
    assert cold.status_code == 200
    assert cold.json()["cold_start"] is True

    missing = client.get("/recommend/999999")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"
    assert missing.json()["error"]["request_id"] == missing.headers["x-request-id"]

    assert client.get("/recommend/1?limit=0").status_code == 422
    assert client.get("/recommend/1?limit=51").status_code == 422
    assert client.get("/recommend/1?k=0").status_code == 422
    assert client.get("/recommend/not-an-int").status_code == 422

    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    metrics_body = metrics.json()
    assert metrics_body["requests"]["total"] >= 7
    assert metrics_body["application"]["name"] == "SkillForge Recommendation API"
    assert metrics_body["engine"]["recommendations_served"] >= 4
    assert metrics_body["experiments"]["variants"] == ["control", "treatment"]


def test_compatibility_feedback_accepts_assignment_aliases(client):
    warmed = client.get("/recommend/1?limit=5")
    assert warmed.status_code == 200 and warmed.json()["cache_hit"] is False

    like = client.post(
        "/feedback",
        json={"user_id": 1, "content_id": 4, "type": "like", "context": {"source": "compat-test"}},
    )
    assert like.status_code == 201
    like_body = like.json()
    assert like_body["user_id"] == 1
    assert like_body["item_id"] == 4 and like_body["content_id"] == 4
    assert like_body["interaction_type"] == "like"
    assert like_body["weight"] == 1.0
    assert like_body["cache_entries_invalidated"] >= 1

    after = client.get("/recommend/1?limit=5")
    assert after.status_code == 200 and after.json()["cache_hit"] is False
    assert 4 not in [item["item_id"] for item in after.json()["recommendations"]]

    rating_only = client.post("/feedback", json={"user_id": 2, "content_id": 5, "rating": 5})
    assert rating_only.status_code == 201
    rating_body = rating_only.json()
    assert rating_body["interaction_type"] == "rate"
    assert rating_body["value"] == 5.0
    assert rating_body["weight"] == 1.5

    explicit_rating = client.post(
        "/feedback",
        json={"user_id": 2, "item_id": 6, "type": "rating", "rating": 4},
    )
    assert explicit_rating.status_code == 201
    assert explicit_rating.json()["interaction_type"] == "rate"
    assert explicit_rating.json()["value"] == 4.0

    canonical = client.post(
        "/feedback",
        json={"user_id": 3, "item_id": 1, "interaction_type": "bookmark"},
    )
    assert canonical.status_code == 201
    assert canonical.json()["weight"] == 0.9

    # Validation and referential errors share the same JSON envelope.
    for payload in (
        {"user_id": 1, "content_id": 1},
        {"user_id": 1, "content_id": 1, "rating": 6},
        {"user_id": 1, "content_id": 1, "rating": 0},
        {"user_id": 1, "content_id": 1, "type": "teleport"},
        {"user_id": 1, "content_id": 1, "type": "rate"},
        {"user_id": 1, "content_id": 1, "type": "like", "rating": -1},
        {"user_id": 1, "content_id": 0, "type": "like"},
        {"user_id": 1, "content_id": 1, "type": "like", "extra": True},
    ):
        bad = client.post("/feedback", json=payload)
        assert bad.status_code == 422, (payload, bad.text)
        assert bad.json()["error"]["code"] == "validation_error"

    missing_user = client.post("/feedback", json={"user_id": 999999, "content_id": 1, "type": "like"})
    assert missing_user.status_code == 404
    missing_content = client.post("/feedback", json={"user_id": 1, "content_id": 999999, "type": "like"})
    assert missing_content.status_code == 404
    assert missing_content.json()["error"]["code"] == "not_found"


# ===========================================================================
# Error handling & observability internals
# ===========================================================================
def test_http_error_envelopes_for_unknown_route_and_method(client, auth_headers):
    not_found = client.get(f"{API}/does-not-exist", headers=auth_headers)
    assert not_found.status_code == 404
    assert not_found.json()["error"]["code"] == "not_found"
    assert not_found.json()["error"]["request_id"] == not_found.headers["x-request-id"]

    method = client.delete(f"{API}/users", headers=auth_headers)
    assert method.status_code == 405
    assert method.json()["error"]["code"] == "method_not_allowed"


def test_unexpected_and_engine_value_errors_become_consistent_json(client, engine, auth_headers, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(engine, "get_recommendations", boom)
    response = client.get(f"{API}/recommendations/1", headers=auth_headers)
    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "internal_server_error"
    assert body["error"]["request_id"] == response.headers["x-request-id"]
    assert "kaboom" not in response.text

    def bad_value(*args, **kwargs):
        raise ValueError("engine says no")

    monkeypatch.setattr(engine, "get_recommendations", bad_value)
    response = client.get(f"{API}/recommendations/1", headers=auth_headers)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_error"
    assert response.json()["error"]["message"] == "engine says no"


def test_metrics_collector_reset_and_snapshot_extra():
    collector = MetricsCollector(max_samples=3)
    collector.record(method="get", route="/a", status_code=200, duration_ms=5.0)
    collector.record(method="GET", route="/a", status_code=404, duration_ms=15.0)
    collector.record(method="POST", route="/b", status_code=500, duration_ms=25.0)
    collector.record(method="GET", route="/a", status_code=200, duration_ms=35.0)
    snapshot = collector.snapshot(extra={"custom": 42})
    assert snapshot["custom"] == 42
    assert snapshot["requests"]["total"] == 4
    assert snapshot["requests"]["errors"] == 2
    assert snapshot["requests"]["error_rate"] == 0.5
    assert snapshot["latency_ms"]["count"] == 3  # bounded sample window
    assert snapshot["latency_ms"]["max_ms"] == 35.0
    assert snapshot["endpoints"]["GET /a"]["count"] == 3
    assert snapshot["endpoints"]["GET /a"]["errors"] == 1
    assert snapshot["endpoints"]["POST /b"]["errors"] == 1
    assert snapshot["unmatched_404_total"] == 0

    collector.record(method="GET", route="/v1/models", status_code=404, duration_ms=2.0, unmatched=True)
    after_probe = collector.snapshot()
    assert after_probe["requests"]["total"] == 4
    assert after_probe["requests"]["errors"] == 2
    assert after_probe["latency_ms"]["count"] == 3
    assert after_probe["unmatched_404_total"] == 1
    assert "GET /v1/models" not in after_probe["endpoints"]

    collector.reset()
    empty = collector.snapshot()
    assert empty["requests"]["total"] == 0
    assert empty["latency_ms"]["count"] == 0
    assert empty["endpoints"] == {}
    assert empty["unmatched_404_total"] == 0


def test_observability_helpers():
    assert len(new_trace_id()) == 32
    assert len(new_request_id()) == 16
    assert new_trace_id() != new_trace_id()
    line = format_request_log(
        request_id="r1",
        trace_id="t1",
        method="GET",
        path="/health",
        route="/health",
        status_code=200,
        duration_ms=1.23456,
        client="127.0.0.1",
    )
    assert '"event":"http_request"' in line
    assert '"request_id":"r1"' in line
    assert '"trace_id":"t1"' in line
    assert '"duration_ms":1.235' in line


# ===========================================================================
# Application factory, environment and auto-seed
# ===========================================================================
def test_factory_auto_seed_on_empty_database_and_env_configuration(tmp_path, monkeypatch):
    monkeypatch.setenv("API_KEY", "env-key-123")
    monkeypatch.setenv("AUTO_SEED", "true")
    url = f"sqlite:///{tmp_path / 'auto.db'}"
    app = create_app(database_url=url, setup_now=False)
    with TestClient(app) as test_client:
        # Importing / constructing the app does not seed until lifespan starts.
        unauthorized = test_client.get(f"{API}/users?limit=1")
        assert unauthorized.status_code == 401
        assert unauthorized.json()["error"]["code"] == "unauthorized"

        seeded = test_client.get(f"{API}/users?limit=1", headers={"X-API-Key": "env-key-123"})
        assert seeded.status_code == 200
        assert seeded.json()["total"] == 40
        recs = test_client.get(f"{API}/recommendations/1?k=2", headers={"X-API-Key": "env-key-123"})
        assert recs.status_code == 200

    # A second app pointed at the populated file does not seed a duplicate dataset.
    app2 = create_app(database_url=url, api_key="second-key", auto_seed=True, setup_now=False)
    with TestClient(app2) as test_client:
        users = test_client.get(f"{API}/users?limit=100", headers={"X-API-Key": "second-key"})
        assert users.status_code == 200
        assert users.json()["total"] == 40


def test_factory_defaults_and_setup_now(db, engine):
    app = create_app(db=db, engine=engine, auto_seed=False, setup_now=True)
    with TestClient(app) as test_client:
        response = test_client.get(f"{API}/users?limit=1", headers={"X-API-Key": DEFAULT_API_KEY})
        assert response.status_code == 200
    assert app.state.storage_ready is True
    assert app.state.owns_db is False
    assert app.state.metrics.snapshot()["requests"]["total"] >= 1
    assert Path(app.openapi_url or "").name == "openapi.json"
