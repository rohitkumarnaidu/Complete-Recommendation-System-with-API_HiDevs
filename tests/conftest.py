"""Shared pytest fixtures."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from api.app import create_app  # noqa: E402
from data.database import DatabaseManager  # noqa: E402
from engine.orchestrator import RecommendationEngine  # noqa: E402
from scripts.seed_data import seed_database  # noqa: E402

TEST_API_KEY = "test-api-key"


@pytest.fixture()
def db():
    manager = DatabaseManager("sqlite://")
    seed_database(manager, reset=True, seed=42)
    yield manager
    manager.dispose()


@pytest.fixture()
def empty_db():
    manager = DatabaseManager("sqlite://")
    manager.create_tables()
    yield manager
    manager.dispose()


@pytest.fixture()
def engine(db):
    return RecommendationEngine(db, cache_ttl=300, cache_maxsize=256)


@pytest.fixture()
def client(db, engine):
    app = create_app(db=db, engine=engine, api_key=TEST_API_KEY, auto_seed=False, setup_now=True)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def auth_headers():
    return {"X-API-Key": TEST_API_KEY}
