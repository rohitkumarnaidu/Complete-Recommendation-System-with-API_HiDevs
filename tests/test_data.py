"""Tests for the database layer: schema, repositories and seeding."""

from __future__ import annotations

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from data.database import DatabaseManager, create_db_engine, resolve_database_url
from data.models import (
    Interaction,
    InteractionType,
    Item,
    ItemSkill,
    Skill,
    User,
    UserSkill,
    interaction_weight,
)
from data.repositories import ConflictError, NotFoundError, Repositories
from scripts.seed_data import seed_database


def test_schema_has_exactly_six_tables(db):
    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())
    assert tables == {
        "users",
        "skills",
        "content",
        "user_skills",
        "content_skills",
        "interactions",
    }
    # Physical column names match the assignment data model while mapped
    # attributes keep the readable item_id / interaction_type / value names.
    content_columns = {column["name"] for column in inspector.get_columns("content")}
    assert {"id", "title", "category", "difficulty", "popularity"} <= content_columns
    content_skill_columns = {
        column["name"] for column in inspector.get_columns("content_skills")
    }
    assert {"content_id", "skill_id", "weight"} == content_skill_columns
    interaction_columns = {column["name"] for column in inspector.get_columns("interactions")}
    assert {"user_id", "content_id", "type", "rating", "created_at"} <= interaction_columns


def test_seed_data_counts_and_idempotency(db):
    with db.read_session() as session:
        repos = Repositories(session)
        assert repos.users.count() == 40
        assert repos.skills.count() == 14
        assert repos.items.count() == 44
        assert repos.item_skills.count() == 113
        assert repos.skills.count_user_skills() == 216
        assert repos.interactions.count() == 1011
        assert repos.interactions.count_for_variant("control") + repos.interactions.count_for_variant("treatment") == 1011

        # Cold-start users have no interactions; warm users do.
        cold_users = [repos.users.get(uid) for uid in (8, 16, 24, 32, 39)]
        assert all(user is not None for user in cold_users)
        assert all(not repos.interactions.for_user(user.id) for user in cold_users)
        assert repos.interactions.for_user(1)

        # Desired skills are canonical slugs and emails are unique.
        emails = [user.email for user in repos.users.list(limit=100)]
        assert len(emails) == len(set(emails))
        user = repos.users.get(1)
        assert user.desired_skills == ["sql", "data-analysis", "statistics", "python"]

    summary = seed_database(db, reset=False)
    assert summary["skipped"] is True
    assert summary["users"] == 40


def test_seed_data_is_deterministic():
    first = DatabaseManager("sqlite://")
    second = DatabaseManager("sqlite://")
    try:
        one = seed_database(first, reset=True, seed=7)
        two = seed_database(second, reset=True, seed=7)
        assert one == two
        with first.read_session() as s1, second.read_session() as s2:
            r1, r2 = Repositories(s1), Repositories(s2)
            assert [(i.user_id, i.item_id, i.interaction_type, round(i.weight, 3)) for i in r1.interactions.all(limit=200)] == [
                (i.user_id, i.item_id, i.interaction_type, round(i.weight, 3)) for i in r2.interactions.all(limit=200)
            ]
    finally:
        first.dispose()
        second.dispose()


def test_user_repository_crud_and_conflicts(db):
    with db.session_scope() as session:
        repos = Repositories(session)
        user = repos.users.create(
            name="  Test Learner ",
            email="Test.Learner@Example.com",
            desired_role="Data Analyst",
            desired_skills=["sql", "python"],
            preferred_categories=["Data"],
        )
        assert user.id > 0
        assert user.name == "Test Learner"
        assert user.email == "test.learner@example.com"
        assert repos.users.get_by_email("TEST.LEARNER@example.com").id == user.id
        with pytest.raises(ConflictError):
            repos.users.create(name="Duplicate", email="test.learner@example.com")

        updated = repos.users.update(
            user, name="Updated Name", desired_skills=["sql"], role="mentor"
        )
        assert updated.name == "Updated Name"
        assert updated.desired_skills == ["sql"]
        assert updated.role == "mentor"

        with pytest.raises(NotFoundError):
            repos.users.require(999_999)

        user_id = user.id
        repos.users.delete(user)
        assert repos.users.get(user_id) is None
        assert repos.users.count() == 40


def test_skill_and_user_skill_repository(db):
    with db.session_scope() as session:
        repos = Repositories(session)
        python = repos.skills.get_by_slug("python")
        assert python is not None and python.name == "Python"
        assert repos.skills.get_by_name("pYtHoN").id == python.id
        assert repos.skills.get_by_slug("does-not-exist") is None
        assert repos.skills.get_by_name("does-not-exist") is None
        assert repos.skills.get(python.id).slug == "python"
        assert repos.skills.get(999_999) is None
        assert len(repos.skills.list()) == 14

        row = repos.skills.get_user_skill(1, python.id)
        assert row is not None
        old_interest = row.interest
        updated = repos.skills.upsert_user_skill(
            1, python.id, interest=0.99, proficiency=0.8, source="test"
        )
        assert updated.interest == pytest.approx(0.99)
        assert updated.proficiency == pytest.approx(0.8)
        assert updated.source == "test"
        assert updated.interest > old_interest

        # Clamping and creation path.
        new_row = repos.skills.upsert_user_skill(
            2, python.id, proficiency=2.5, interest=-1.0, source="test"
        )
        assert new_row.proficiency == 1.0
        assert new_row.interest == 0.0
        rows = repos.skills.get_user_skills(1)
        assert any(r.skill.slug == "python" for r in rows)
        assert len(rows) == len(set(r.skill_id for r in rows))

        repos.skills.delete_user_skills(2)
        assert all(r.user_id != 2 for r in repos.skills.get_user_skills(2))


def test_item_and_item_skill_repository(db):
    with db.session_scope() as session:
        repos = Repositories(session)
        item = repos.items.require(1)
        assert item.title
        with pytest.raises(NotFoundError):
            repos.items.require(999_999)
        assert repos.items.get(999_999) is None
        assert repos.items.count() == 44
        assert repos.items.count(active_only=True) == 44
        assert repos.items.count(active_only=False) == 44
        data_items = repos.items.list(category="Data", limit=100)
        assert len(data_items) == 8
        assert all(i.category == "Data" for i in data_items)
        beginner = repos.items.list(difficulty="beginner", limit=5)
        assert len(beginner) == 5 and all(i.difficulty == "beginner" for i in beginner)
        assert repos.items.list(limit=3, offset=2)[0].id == 3
        assert repos.items.list_by_ids([1, 2, 999_999])
        assert repos.items.list_by_ids([]) == []
        assert "Data" in repos.items.categories()
        assert len(repos.items.categories()) == 6

        # Add a custom item.
        new_item = repos.items.add(
            Item(
                title="Custom Item",
                description="desc",
                category="Data",
                difficulty="beginner",
                rating=4.2,
                popularity=0.5,
            )
        )
        assert new_item.id > 44

        links = repos.item_skills.for_item(1)
        assert links and links[0].skill is not None
        assert repos.item_skills.for_items([1, 2])
        assert repos.item_skills.for_items([]) == []
        skill_id = links[0].skill_id
        assert any(r.item_id == 1 for r in repos.item_skills.for_skill(skill_id))
        assert len(repos.item_skills.all()) >= 113


def test_interaction_repository_and_weights(db):
    assert interaction_weight("like") == 1.0
    assert interaction_weight("dislike") == -1.5
    assert interaction_weight("rate", 5) == 1.5
    assert interaction_weight("rate", 1) == -1.5
    assert interaction_weight("rate", 3) == 0.0
    assert interaction_weight("rate", 10) == 1.5  # clamped
    assert interaction_weight("rate") == 0.0
    assert interaction_weight("unknown") == 0.0
    assert InteractionType.COMPLETE.value == "complete"

    with db.session_scope() as session:
        repos = Repositories(session)
        first = repos.interactions.add(
            user_id=1, item_id=1, interaction_type="view", variant="control", value=12.0
        )
        second = repos.interactions.add(
            user_id=1,
            item_id=1,
            interaction_type="like",
            variant="treatment",
            context={"source": "test"},
        )
        assert second.id > first.id
        assert repos.interactions.get(second.id).interaction_type == "like"
        assert repos.interactions.get(999_999) is None
        assert repos.interactions.latest_for_user_item(1, 1).id == second.id
        assert repos.interactions.has_event(1, 1)
        assert repos.interactions.has_event(1, 1, ["like"])
        assert not repos.interactions.has_event(1, 1, ["complete"])
        assert repos.interactions.for_user(1, limit=2, newest_first=True)[0].id == second.id
        assert repos.interactions.for_user(1)[0].id < second.id
        assert repos.interactions.for_item(1, limit=3)
        assert repos.interactions.for_variant("treatment")
        assert repos.interactions.for_variant("does-not-exist") == []
        assert repos.interactions.count_for_variant("treatment") >= 1

        deleted = repos.interactions.delete_for_user_item(1, 1)
        assert deleted >= 2
        assert not repos.interactions.has_event(1, 1)


def test_user_skill_unique_constraint(db):
    with db.read_session() as session:
        python = Repositories(session).skills.get_by_slug("python")
        row = UserSkill(user_id=1, skill_id=python.id, interest=0.5, proficiency=0.5)
        session.add(row)
        with pytest.raises(IntegrityError):
            session.flush()
        session.rollback()


def test_foreign_keys_are_enforced(db):
    with pytest.raises(IntegrityError):
        with db.session_scope() as session:
            session.add(Interaction(user_id=999_999, item_id=1, interaction_type="like"))
            session.flush()


def test_database_manager_transaction_rollback(db):
    before = None
    with db.read_session() as session:
        before = Repositories(session).users.count()

    with pytest.raises(RuntimeError):
        with db.session_scope() as session:
            Repositories(session).users.create(name="Rollback", email="rollback@example.com")
            raise RuntimeError("boom")

    with db.read_session() as session:
        assert Repositories(session).users.count() == before
        assert Repositories(session).users.get_by_email("rollback@example.com") is None
        # read_session does not commit: add + close without commit discards.
        Repositories(session).users.create(name="NoCommit", email="nocommit@example.com")
    with db.read_session() as session:
        assert Repositories(session).users.get_by_email("nocommit@example.com") is None


def test_database_url_resolution_and_engine_configuration(tmp_path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert resolve_database_url("postgres://user:pass@host/db").startswith("postgresql://")
    assert resolve_database_url("sqlite:///custom.db") == "sqlite:///custom.db"
    assert resolve_database_url(None).startswith("sqlite:///")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///env.db")
    assert resolve_database_url(None) == "sqlite:///env.db"

    file_db = tmp_path / "nested" / "test.db"
    url = f"sqlite:///{file_db}"
    manager = DatabaseManager(url)
    try:
        manager.create_tables()
        assert file_db.exists()
        with manager.session_scope() as session:
            assert session.execute(text("PRAGMA foreign_keys")).scalar() == 1
        assert set(inspect(manager.engine).get_table_names()) == {
            "users",
            "skills",
            "content",
            "user_skills",
            "content_skills",
            "interactions",
        }
        manager.drop_tables()
        assert inspect(manager.engine).get_table_names() == []
    finally:
        manager.dispose()

    engine = create_db_engine("sqlite://")
    try:
        with engine.connect() as connection:
            assert connection.execute(text("SELECT 1")).scalar() == 1
    finally:
        engine.dispose()


def test_interaction_weight_property_and_relationships(db):
    with db.read_session() as session:
        repos = Repositories(session)
        event = repos.interactions.for_user(1)[0]
        assert isinstance(event.user, User)
        assert isinstance(event.item, Item)
        assert event.weight == interaction_weight(event.interaction_type, event.value)
        skill = repos.skills.get_by_slug("python")
        assert isinstance(skill.item_skills[0], ItemSkill)
        assert isinstance(skill.user_skills[0], UserSkill)
        assert "User id=" in repr(event.user)
