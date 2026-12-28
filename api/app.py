"""FastAPI application for the SkillForge recommendation system.

Run locally (from the repository root):
    python scripts/seed_data.py --reset
    uvicorn api.app:app --reload --port 8000

Interactive docs: http://localhost:8000/docs
"""

from __future__ import annotations

import logging
import os
import platform
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Path as PathParam, Query, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException

from data.database import DatabaseManager, resolve_database_url
from data.repositories import ConflictError, NotFoundError, Repositories
from engine.ab_testing import VARIANTS
from engine.orchestrator import RecommendationEngine
from scripts.seed_data import seed_database

from .observability import MetricsCollector, format_request_log, new_request_id, new_trace_id
from .schemas import (
    DifficultyLevel,
    ErrorResponse,
    ExperienceLevel,
    FeedbackRequest,
    FeedbackResponse,
    HealthResponse,
    ItemListResponse,
    KnowledgeGraphResponse,
    LearningPathResponse,
    RecommendationRequest,
    RecommendationResponse,
    SimilarItemsResponse,
    UserCreateRequest,
    UserListResponse,
    UserProfileResponse,
    UserResponse,
    Variant,
)

logger = logging.getLogger("skillforge.api")
if not logger.handlers:
    logger.setLevel(os.getenv("LOG_LEVEL", "INFO").upper())

APP_NAME = "SkillForge Recommendation API"
APP_VERSION = "1.0.0"
STATIC_DIR = Path(__file__).resolve().parent / "static"
DEFAULT_API_KEY = "dev-api-key"

OPENAPI_TAGS = [
    {"name": "system", "description": "Health, metrics and cache operations."},
    {
        "name": "compatibility",
        "description": (
            "Public assignment-compatible endpoints: /health, /recommend/{user_id}, "
            "/feedback and /metrics. The versioned /api/v1/* surface adds authentication "
            "and richer request/response features."
        ),
    },
    {"name": "recommendations", "description": "Personalized, cold-start and similar-item recommendations."},
    {"name": "feedback", "description": "Record interactions and trigger real-time personalization."},
    {"name": "users", "description": "Learner onboarding and profile inspection."},
    {"name": "catalog", "description": "Learning items, skills and knowledge graph."},
    {"name": "experiments", "description": "A/B experiment summary, offline evaluation metrics and assignment."},
]


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _error_response(
    request: Request,
    *,
    status_code: int,
    code: str,
    message: str,
    details: list[dict[str, Any]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    payload: dict[str, Any] = {
        "code": code,
        "message": message,
        "request_id": getattr(request.state, "request_id", None),
    }
    if details:
        payload["details"] = details
    return JSONResponse(status_code=status_code, content={"error": payload}, headers=headers)


def _ensure_storage(app: FastAPI) -> None:
    """Create tables and optionally auto-seed once (safe to call repeatedly)."""
    if getattr(app.state, "storage_ready", False):
        return
    app.state.db.create_tables()
    if app.state.auto_seed:
        with app.state.db.read_session() as session:
            user_count = Repositories(session).users.count()
        if user_count == 0:
            seed_database(app.state.db, reset=False)
            logger.info("auto_seeded_demo_database")
    app.state.storage_ready = True


def _register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(NotFoundError)
    async def not_found_handler(request: Request, exc: NotFoundError) -> JSONResponse:
        return _error_response(request, status_code=404, code="not_found", message=str(exc))

    @app.exception_handler(ConflictError)
    async def conflict_handler(request: Request, exc: ConflictError) -> JSONResponse:
        return _error_response(request, status_code=409, code="conflict", message=str(exc))

    @app.exception_handler(ValueError)
    async def value_error_handler(request: Request, exc: ValueError) -> JSONResponse:
        return _error_response(request, status_code=400, code="validation_error", message=str(exc))

    @app.exception_handler(RequestValidationError)
    async def request_validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {
                "loc": [str(part) for part in error.get("loc", ())],
                "msg": str(error.get("msg", "Invalid value")),
                "type": str(error.get("type", "value_error")),
            }
            for error in exc.errors()
        ]
        return _error_response(
            request,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="validation_error",
            message="Request validation failed",
            details=details,
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code_map = {
            400: "bad_request",
            401: "unauthorized",
            403: "forbidden",
            404: "not_found",
            405: "method_not_allowed",
            409: "conflict",
            422: "validation_error",
            429: "rate_limited",
            503: "service_unavailable",
        }
        message = exc.detail if isinstance(exc.detail, str) else "Request failed"
        return _error_response(
            request,
            status_code=exc.status_code,
            code=code_map.get(exc.status_code, "http_error"),
            message=message,
            headers=getattr(exc, "headers", None),
        )


def _register_middleware(app: FastAPI) -> None:
    @app.middleware("http")
    async def observability_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        request_id = (request.headers.get("X-Request-ID") or "").strip()[:128] or new_request_id()
        trace_id = (request.headers.get("X-Trace-ID") or "").strip()[:128] or new_trace_id()
        request.state.request_id = request_id
        request.state.trace_id = trace_id
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            logger.exception(
                "unhandled_exception request_id=%s trace_id=%s method=%s path=%s",
                request_id,
                trace_id,
                request.method,
                request.url.path,
            )
            response = _error_response(
                request,
                status_code=500,
                code="internal_server_error",
                message="An unexpected error occurred. Share the request_id with support.",
            )
        duration_ms = (time.perf_counter() - started) * 1000.0
        matched_route = getattr(request.scope.get("route"), "path", None)
        route = matched_route or request.url.path
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Trace-ID"] = trace_id
        response.headers["X-Process-Time-Ms"] = f"{duration_ms:.3f}"
        response.headers["Server-Timing"] = f"app;dur={duration_ms:.3f}"
        metrics: MetricsCollector = request.app.state.metrics
        metrics.record(
            method=request.method,
            route=route,
            status_code=response.status_code,
            duration_ms=duration_ms,
            unmatched=response.status_code == 404 and matched_route is None,
        )
        if logger.isEnabledFor(logging.INFO):
            logger.info(
                format_request_log(
                    request_id=request_id,
                    trace_id=trace_id,
                    method=request.method,
                    path=request.url.path,
                    route=route,
                    status_code=response.status_code,
                    duration_ms=duration_ms,
                    client=request.client.host if request.client else None,
                )
            )
        return response


def _register_routes(app: FastAPI) -> None:
    def get_engine(request: Request) -> RecommendationEngine:
        _ensure_storage(request.app)
        return request.app.state.engine

    def require_api_key(
        request: Request,
        x_api_key: str | None = Header(default=None, alias="X-API-Key"),
        authorization: str | None = Header(default=None),
    ) -> None:
        _ensure_storage(request.app)
        supplied = x_api_key
        if not supplied and authorization:
            scheme, _, token = authorization.partition(" ")
            if scheme.lower() == "bearer":
                supplied = token.strip()
        expected = str(request.app.state.api_key)
        if not supplied or not secrets.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8")):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or missing API key. Send it in the X-API-Key header.",
                headers={"WWW-Authenticate": "ApiKey"},
            )

    def record_feedback_from_payload(
        payload: FeedbackRequest, engine: RecommendationEngine
    ) -> dict[str, Any]:
        if payload.interaction_type is None:  # pragma: no cover - guarded by schema validator
            raise ValueError("interaction_type is required")
        return engine.record_feedback(
            user_id=payload.user_id,
            item_id=payload.item_id,
            interaction_type=payload.interaction_type,
            value=payload.value,
            variant=payload.variant,
            context=payload.context,
        )

    def metrics_payload(request: Request, engine: RecommendationEngine) -> dict[str, Any]:
        return request.app.state.metrics.snapshot(
            extra={
                "application": {
                    "name": APP_NAME,
                    "version": APP_VERSION,
                    "python_version": platform.python_version(),
                    "api_key_required": True,
                },
                "engine": engine.stats(),
                "experiments": {
                    "assignment": "deterministic_sha256",
                    "salt": engine.ab.salt,
                    "variants": list(engine.ab.variants),
                },
            }
        )

    api = APIRouter(prefix="/api/v1", dependencies=[Depends(require_api_key)])

    # ----------------------------------------- assignment-compatible public API
    @app.get(
        "/recommend/{user_id}",
        response_model=RecommendationResponse,
        tags=["compatibility"],
        summary="Get recommendations for a learner (assignment-compatible route)",
    )
    def compatibility_recommend(
        user_id: int = PathParam(..., ge=1),
        limit: int = Query(
            default=10,
            ge=1,
            le=50,
            description="Number of recommendations (assignment name for k)",
        ),
        k: int | None = Query(default=None, ge=1, le=50, description="Alias for limit"),
        variant: Variant | None = Query(default=None),
        refresh: bool = Query(default=False, description="Bypass the response cache"),
        engine: RecommendationEngine = Depends(get_engine),
    ) -> dict[str, Any]:
        effective_k = k if k is not None else limit
        return engine.get_recommendations(
            user_id, k=effective_k, variant=variant, use_cache=not refresh
        )

    @app.post(
        "/feedback",
        response_model=FeedbackResponse,
        status_code=status.HTTP_201_CREATED,
        tags=["compatibility"],
        summary="Record feedback (accepts content_id/type/rating aliases)",
    )
    def compatibility_feedback(
        payload: FeedbackRequest,
        engine: RecommendationEngine = Depends(get_engine),
    ) -> dict[str, Any]:
        return record_feedback_from_payload(payload, engine)

    @app.get(
        "/metrics",
        tags=["compatibility"],
        summary="Basic performance metrics (assignment-compatible route)",
    )
    def compatibility_metrics(
        request: Request,
        engine: RecommendationEngine = Depends(get_engine),
    ) -> dict[str, Any]:
        return metrics_payload(request, engine)

    # ------------------------------------------------------------ system/public
    @app.get("/", include_in_schema=False)
    def dashboard() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "index.html",
            media_type="text/html",
            headers={"Cache-Control": "no-cache"},
        )

    @app.get("/health", response_model=HealthResponse, tags=["system"], summary="Liveness and database check")
    def health(request: Request) -> dict[str, Any]:
        _ensure_storage(request.app)
        try:
            with request.app.state.db.read_session() as session:
                session.execute(text("SELECT 1"))
            database_status = "connected"
        except Exception as exc:  # pragma: no cover - only when DB is unavailable
            raise HTTPException(status_code=503, detail=f"Database unavailable: {exc}") from exc
        metrics = request.app.state.metrics.snapshot()
        return {
            "status": "healthy",
            "database": database_status,
            "version": APP_VERSION,
            "uptime_seconds": metrics["uptime_seconds"],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    # ---------------------------------------------------------- recommendations
    @api.post(
        "/recommendations",
        response_model=RecommendationResponse,
        tags=["recommendations"],
        summary="Get recommendations (warm user, cold-start user or anonymous profile)",
    )
    def create_recommendations(
        payload: RecommendationRequest,
        engine: RecommendationEngine = Depends(get_engine),
    ) -> dict[str, Any]:
        profile = payload.profile.model_dump(exclude_none=True) if payload.profile is not None else None
        return engine.get_recommendations(
            payload.user_id,
            k=payload.k,
            variant=payload.variant,
            profile=profile,
            use_cache=not payload.refresh,
        )

    @api.get(
        "/recommendations/{user_id}",
        response_model=RecommendationResponse,
        tags=["recommendations"],
        summary="Get recommendations for an existing learner",
    )
    def get_recommendations(
        user_id: int = PathParam(..., ge=1),
        k: int = Query(default=10, ge=1, le=50),
        variant: Variant | None = Query(default=None),
        refresh: bool = Query(default=False, description="Bypass the response cache"),
        engine: RecommendationEngine = Depends(get_engine),
    ) -> dict[str, Any]:
        return engine.get_recommendations(
            user_id, k=k, variant=variant, use_cache=not refresh
        )

    @api.get(
        "/items/{item_id}/similar",
        response_model=SimilarItemsResponse,
        tags=["recommendations"],
        summary="Find items similar to a given learning item",
    )
    def get_similar_items(
        item_id: int = PathParam(..., ge=1),
        k: int = Query(default=5, ge=1, le=50),
        refresh: bool = Query(default=False),
        engine: RecommendationEngine = Depends(get_engine),
    ) -> dict[str, Any]:
        return engine.get_similar_items(item_id, k=k, use_cache=not refresh)

    # ------------------------------------------------------------------ feedback
    @api.post(
        "/feedback",
        response_model=FeedbackResponse,
        status_code=status.HTTP_201_CREATED,
        tags=["feedback"],
        summary="Record an interaction and update the learner profile in real time",
    )
    def create_feedback(
        payload: FeedbackRequest,
        engine: RecommendationEngine = Depends(get_engine),
    ) -> dict[str, Any]:
        return record_feedback_from_payload(payload, engine)

    # --------------------------------------------------------------------- users
    @api.post(
        "/users",
        response_model=UserResponse,
        status_code=status.HTTP_201_CREATED,
        tags=["users"],
        summary="Create a learner profile for cold-start onboarding",
    )
    def create_user(
        payload: UserCreateRequest,
        engine: RecommendationEngine = Depends(get_engine),
    ) -> dict[str, Any]:
        return engine.create_user(
            name=payload.name,
            email=payload.email,
            role=payload.role,
            experience_level=payload.experience_level,
            desired_role=payload.desired_role,
            desired_skills=payload.desired_skills,
            preferred_categories=payload.preferred_categories,
            skills=[entry.model_dump() for entry in payload.skills],
        )

    @api.get("/users", response_model=UserListResponse, tags=["users"], summary="List learners")
    def list_users(
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        engine: RecommendationEngine = Depends(get_engine),
    ) -> dict[str, Any]:
        return engine.list_users(limit=limit, offset=offset)

    @api.get(
        "/users/{user_id}/profile",
        response_model=UserProfileResponse,
        tags=["users"],
        summary="Get a learner profile with skill and interaction stats",
    )
    def get_user_profile(
        user_id: int = PathParam(..., ge=1),
        engine: RecommendationEngine = Depends(get_engine),
    ) -> dict[str, Any]:
        return engine.get_user_profile(user_id)

    # ------------------------------------------------------------------- catalog
    @api.get("/items", response_model=ItemListResponse, tags=["catalog"], summary="Browse learning items")
    def list_items(
        category: str | None = Query(default=None, max_length=80),
        difficulty: DifficultyLevel | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
        engine: RecommendationEngine = Depends(get_engine),
    ) -> dict[str, Any]:
        return engine.list_items(
            category=category, difficulty=difficulty, limit=limit, offset=offset
        )

    @api.get(
        "/knowledge-graph",
        response_model=KnowledgeGraphResponse,
        tags=["catalog"],
        summary="Skill knowledge graph (nodes, weighted edges and statistics)",
    )
    def knowledge_graph(engine: RecommendationEngine = Depends(get_engine)) -> dict[str, Any]:
        return engine.get_knowledge_graph()

    @api.get(
        "/skills/{skill_ref}/learning-path",
        response_model=LearningPathResponse,
        tags=["catalog"],
        summary="Prerequisite learning path and related skills for a skill",
    )
    def learning_path(
        skill_ref: str = PathParam(..., min_length=1, max_length=100),
        engine: RecommendationEngine = Depends(get_engine),
    ) -> dict[str, Any]:
        return engine.get_learning_path(skill_ref)

    # --------------------------------------------------------------- experiments
    @api.get(
        "/experiments",
        tags=["experiments"],
        summary="Online A/B experiment summary by variant",
    )
    def experiments(engine: RecommendationEngine = Depends(get_engine)) -> dict[str, Any]:
        result = engine.get_experiment_results()
        result["variants_config"] = {
            name: {
                "description": config.description,
                "weights": config.normalized_weights(),
                "diversity_lambda": config.diversity_lambda,
                "use_knowledge_graph": config.use_knowledge_graph,
            }
            for name, config in VARIANTS.items()
        }
        return result

    @api.get(
        "/evaluation",
        tags=["experiments"],
        summary="Offline ranking evaluation (Precision@5, Recall@5, NDCG@5)",
    )
    def evaluation(engine: RecommendationEngine = Depends(get_engine)) -> dict[str, Any]:
        try:
            return engine.get_offline_evaluation()
        except Exception as exc:  # pragma: no cover - defensive fallback guard
            logger.warning("offline_evaluation_failed: %s", exc)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Offline evaluation metrics are temporarily unavailable.",
            ) from exc

    @api.get("/experiments/assignment/{user_id}", tags=["experiments"], summary="Check a learner's assigned variant")
    def experiment_assignment(
        user_id: int = PathParam(..., ge=1),
        engine: RecommendationEngine = Depends(get_engine),
    ) -> dict[str, Any]:
        return {"user_id": user_id, "variant": engine.ab.assign(user_id), "experiment": engine.ab.salt}

    # ------------------------------------------------------------------ system
    @api.get("/metrics", tags=["system"], summary="Performance metrics (latency, errors, cache, engine stats)")
    def metrics(request: Request, engine: RecommendationEngine = Depends(get_engine)) -> dict[str, Any]:
        return metrics_payload(request, engine)

    @api.post("/cache/clear", tags=["system"], summary="Clear the in-memory response cache")
    def clear_cache(engine: RecommendationEngine = Depends(get_engine)) -> dict[str, Any]:
        engine.cache.clear()
        engine.invalidate_snapshot()
        return {"cleared": True, "cache": engine.cache.stats()}

    app.include_router(api)
    app.state.require_api_key = require_api_key
    app.state.get_engine = get_engine


def create_app(
    *,
    database_url: str | None = None,
    api_key: str | None = None,
    engine: RecommendationEngine | None = None,
    db: DatabaseManager | None = None,
    auto_seed: bool | None = None,
    setup_now: bool = True,
) -> FastAPI:
    """Application factory used by production, Docker and tests."""
    owns_db = False
    if engine is None:
        if db is None:
            db = DatabaseManager(resolve_database_url(database_url))
            owns_db = True
        engine = RecommendationEngine(db)
    else:
        db = db or engine.db
        owns_db = False

    if auto_seed is None:
        auto_seed = _env_bool("AUTO_SEED", True)
    resolved_api_key = (
        api_key
        if api_key is not None
        else (os.getenv("API_KEY") or os.getenv("X_API_KEY") or DEFAULT_API_KEY)
    )

    @asynccontextmanager
    async def lifespan(app_: FastAPI):
        _ensure_storage(app_)
        yield
        if getattr(app_.state, "owns_db", False):
            app_.state.db.dispose()

    app = FastAPI(
        title=APP_NAME,
        version=APP_VERSION,
        description=(
            "A complete hybrid recommendation system for a career-skills learning platform. "
            "Features content + collaborative + knowledge-graph recall, hybrid scoring, "
            "cold-start onboarding, real-time feedback, response caching, A/B testing, "
            "request tracing and performance metrics. Public assignment-compatible routes "
            "are `GET /recommend/{user_id}`, `POST /feedback`, `GET /health` and `GET /metrics`; "
            "the richer versioned `/api/v1/*` surface is protected by the `X-API-Key` header "
            "(configured via `X_API_KEY` env var)."
        ),
        openapi_tags=OPENAPI_TAGS,
        lifespan=lifespan,
        contact={"name": "SkillForge Capstone"},
        license_info={"name": "MIT"},
    )
    app.state.db = db
    app.state.engine = engine
    app.state.api_key = resolved_api_key
    app.state.metrics = MetricsCollector()
    app.state.auto_seed = auto_seed
    app.state.owns_db = owns_db
    app.state.storage_ready = False

    _register_middleware(app)
    _register_exception_handlers(app)
    _register_routes(app)
    if STATIC_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    if setup_now:
        _ensure_storage(app)
    return app


# Module-level ASGI entry point. Storage is initialised in the lifespan hook so
# merely importing this module has no database side effects.
app = create_app(setup_now=False)
