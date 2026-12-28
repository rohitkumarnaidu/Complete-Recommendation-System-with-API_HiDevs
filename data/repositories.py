"""Data access layer.

Each repository wraps one SQLAlchemy session and exposes intention-revealing
queries. Repositories never commit: the caller controls transaction boundaries
through ``DatabaseManager.session_scope``.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import timezone
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

from .models import (
    Interaction,
    Item,
    ItemSkill,
    Skill,
    User,
    UserSkill,
    utcnow,
)


class NotFoundError(LookupError):
    """Raised when a requested entity does not exist."""


class ConflictError(ValueError):
    """Raised when a unique constraint would be violated."""


class UserRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, user_id: int) -> User | None:
        return self.session.get(User, user_id)

    def require(self, user_id: int) -> User:
        user = self.get(user_id)
        if user is None:
            raise NotFoundError(f"User {user_id} was not found")
        return user

    def get_by_email(self, email: str) -> User | None:
        stmt = select(User).where(func.lower(User.email) == email.strip().lower())
        return self.session.scalars(stmt).first()

    def list(
        self, *, limit: int = 100, offset: int = 0, include_skills: bool = False
    ) -> list[User]:
        stmt = select(User).order_by(User.id).offset(offset).limit(limit)
        if include_skills:
            # Two batched IN queries (user_skills + skills) avoid per-user N+1
            # loads when serialising a learner directory.
            stmt = stmt.options(selectinload(User.skills).selectinload(UserSkill.skill))
        return list(self.session.scalars(stmt))

    def count(self) -> int:
        return int(self.session.scalar(select(func.count()).select_from(User)) or 0)

    def create(
        self,
        *,
        name: str,
        email: str,
        role: str = "learner",
        experience_level: str = "beginner",
        desired_role: str | None = None,
        desired_skills: Sequence[str] | None = None,
        preferred_categories: Sequence[str] | None = None,
    ) -> User:
        if self.get_by_email(email) is not None:
            raise ConflictError(f"A user with email {email!r} already exists")
        user = User(
            name=name.strip(),
            email=email.strip().lower(),
            role=role,
            experience_level=experience_level,
            desired_role=desired_role,
            desired_skills=list(desired_skills or []),
            preferred_categories=list(preferred_categories or []),
        )
        self.session.add(user)
        self.session.flush()
        return user

    def update(self, user: User, **fields: Any) -> User:
        allowed = {
            "name",
            "role",
            "experience_level",
            "desired_role",
            "desired_skills",
            "preferred_categories",
        }
        for key, value in fields.items():
            if key in allowed and value is not None:
                setattr(user, key, value)
        user.updated_at = utcnow()
        self.session.flush()
        return user

    def delete(self, user: User) -> None:
        self.session.delete(user)
        self.session.flush()


class SkillRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, skill_id: int) -> Skill | None:
        return self.session.get(Skill, skill_id)

    def get_by_slug(self, slug: str) -> Skill | None:
        stmt = select(Skill).where(Skill.slug == slug.strip().lower())
        return self.session.scalars(stmt).first()

    def get_by_name(self, name: str) -> Skill | None:
        stmt = select(Skill).where(func.lower(Skill.name) == name.strip().lower())
        return self.session.scalars(stmt).first()

    def list(self) -> list[Skill]:
        return list(self.session.scalars(select(Skill).order_by(Skill.name)))

    def count(self) -> int:
        return int(self.session.scalar(select(func.count()).select_from(Skill)) or 0)

    def count_user_skills(self) -> int:
        return int(self.session.scalar(select(func.count()).select_from(UserSkill)) or 0)

    def get_user_skills(self, user_id: int) -> list[UserSkill]:
        stmt = (
            select(UserSkill)
            .options(selectinload(UserSkill.skill))
            .where(UserSkill.user_id == user_id)
            .order_by(UserSkill.skill_id)
        )
        return list(self.session.scalars(stmt))

    def get_user_skill(self, user_id: int, skill_id: int) -> UserSkill | None:
        stmt = select(UserSkill).where(
            UserSkill.user_id == user_id, UserSkill.skill_id == skill_id
        )
        return self.session.scalars(stmt).first()

    def upsert_user_skill(
        self,
        user_id: int,
        skill_id: int,
        *,
        proficiency: float | None = None,
        interest: float | None = None,
        source: str = "inferred",
    ) -> UserSkill:
        row = self.get_user_skill(user_id, skill_id)
        if row is None:
            row = UserSkill(
                user_id=user_id,
                skill_id=skill_id,
                proficiency=0.2 if proficiency is None else _clamp01(proficiency),
                interest=0.5 if interest is None else _clamp01(interest),
                source=source,
            )
            self.session.add(row)
        else:
            if proficiency is not None:
                row.proficiency = _clamp01(proficiency)
            if interest is not None:
                row.interest = _clamp01(interest)
            row.source = source
            row.updated_at = utcnow()
        self.session.flush()
        return row

    def delete_user_skills(self, user_id: int) -> None:
        self.session.execute(delete(UserSkill).where(UserSkill.user_id == user_id))
        self.session.flush()


class ItemRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, item_id: int) -> Item | None:
        return self.session.get(Item, item_id)

    def require(self, item_id: int) -> Item:
        item = self.get(item_id)
        if item is None:
            raise NotFoundError(f"Item {item_id} was not found")
        return item

    def list(
        self,
        *,
        active_only: bool = True,
        category: str | None = None,
        difficulty: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[Item]:
        stmt = select(Item)
        if active_only:
            stmt = stmt.where(Item.is_active.is_(True))
        if category:
            stmt = stmt.where(Item.category == category)
        if difficulty:
            stmt = stmt.where(Item.difficulty == difficulty)
        stmt = stmt.order_by(Item.id).offset(offset)
        if limit is not None:
            stmt = stmt.limit(limit)
        return list(self.session.scalars(stmt))

    def list_by_ids(self, item_ids: Iterable[int]) -> list[Item]:
        ids = list(item_ids)
        if not ids:
            return []
        stmt = select(Item).where(Item.id.in_(ids))
        return list(self.session.scalars(stmt))

    def count(self, *, active_only: bool = False) -> int:
        stmt = select(func.count()).select_from(Item)
        if active_only:
            stmt = stmt.where(Item.is_active.is_(True))
        return int(self.session.scalar(stmt) or 0)

    def categories(self) -> list[str]:
        stmt = select(Item.category).distinct().order_by(Item.category)
        return list(self.session.scalars(stmt))

    def stats(self) -> dict[str, Any]:
        """Aggregate catalogue statistics for the library summary."""
        stmt = select(
            func.count(Item.id),
            func.avg(Item.duration_minutes),
            func.max(Item.created_at),
        ).where(Item.is_active.is_(True))
        count, average_duration, latest_created = self.session.execute(stmt).one()
        latest_updated_at = None
        if latest_created is not None:
            if latest_created.tzinfo is None:
                latest_created = latest_created.replace(tzinfo=timezone.utc)
            latest_updated_at = latest_created.isoformat()
        return {
            "count": int(count or 0),
            "average_duration_minutes": round(float(average_duration or 0.0), 1),
            "latest_updated_at": latest_updated_at,
        }

    def add(self, item: Item) -> Item:
        self.session.add(item)
        self.session.flush()
        return item


class ItemSkillRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def all(self) -> list[ItemSkill]:
        stmt = select(ItemSkill).options(
            selectinload(ItemSkill.skill), selectinload(ItemSkill.item)
        )
        return list(self.session.scalars(stmt))

    def for_item(self, item_id: int) -> list[ItemSkill]:
        stmt = (
            select(ItemSkill)
            .options(selectinload(ItemSkill.skill))
            .where(ItemSkill.item_id == item_id)
            .order_by(ItemSkill.weight.desc())
        )
        return list(self.session.scalars(stmt))

    def for_items(self, item_ids: Iterable[int]) -> list[ItemSkill]:
        ids = list(item_ids)
        if not ids:
            return []
        stmt = (
            select(ItemSkill)
            .options(selectinload(ItemSkill.skill))
            .where(ItemSkill.item_id.in_(ids))
        )
        return list(self.session.scalars(stmt))

    def for_skill(self, skill_id: int) -> list[ItemSkill]:
        stmt = select(ItemSkill).where(ItemSkill.skill_id == skill_id)
        return list(self.session.scalars(stmt))

    def count(self) -> int:
        return int(self.session.scalar(select(func.count()).select_from(ItemSkill)) or 0)


class InteractionRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(
        self,
        *,
        user_id: int,
        item_id: int,
        interaction_type: str,
        value: float | None = None,
        variant: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> Interaction:
        interaction = Interaction(
            user_id=user_id,
            item_id=item_id,
            interaction_type=interaction_type,
            value=value,
            variant=variant,
            context=context or {},
        )
        self.session.add(interaction)
        self.session.flush()
        return interaction

    def get(self, interaction_id: int) -> Interaction | None:
        return self.session.get(Interaction, interaction_id)

    def for_user(
        self, user_id: int, *, limit: int | None = None, newest_first: bool = False
    ) -> list[Interaction]:
        stmt = select(Interaction).where(Interaction.user_id == user_id)
        if newest_first:
            stmt = stmt.order_by(Interaction.created_at.desc(), Interaction.id.desc())
        else:
            stmt = stmt.order_by(Interaction.created_at, Interaction.id)
        if limit is not None:
            stmt = stmt.limit(limit)
        return list(self.session.scalars(stmt))

    def for_item(self, item_id: int, *, limit: int | None = None) -> list[Interaction]:
        stmt = (
            select(Interaction)
            .where(Interaction.item_id == item_id)
            .order_by(Interaction.created_at.desc(), Interaction.id.desc())
        )
        if limit is not None:
            stmt = stmt.limit(limit)
        return list(self.session.scalars(stmt))

    def all(self, *, limit: int | None = None) -> list[Interaction]:
        stmt = select(Interaction).order_by(Interaction.created_at, Interaction.id)
        if limit is not None:
            stmt = stmt.limit(limit)
        return list(self.session.scalars(stmt))

    def count(self) -> int:
        return int(self.session.scalar(select(func.count()).select_from(Interaction)) or 0)

    def user_event_counts(self) -> dict[int, int]:
        """Return ``{user_id: event_count}`` in a single grouped query."""
        stmt = select(Interaction.user_id, func.count(Interaction.id)).group_by(
            Interaction.user_id
        )
        return {int(user_id): int(count) for user_id, count in self.session.execute(stmt)}

    def count_for_variant(self, variant: str) -> int:
        stmt = (
            select(func.count())
            .select_from(Interaction)
            .where(Interaction.variant == variant)
        )
        return int(self.session.scalar(stmt) or 0)

    def for_variant(self, variant: str) -> list[Interaction]:
        stmt = select(Interaction).where(Interaction.variant == variant)
        return list(self.session.scalars(stmt))

    def latest_for_user_item(self, user_id: int, item_id: int) -> Interaction | None:
        stmt = (
            select(Interaction)
            .where(Interaction.user_id == user_id, Interaction.item_id == item_id)
            .order_by(Interaction.created_at.desc(), Interaction.id.desc())
            .limit(1)
        )
        return self.session.scalars(stmt).first()

    def has_event(
        self, user_id: int, item_id: int, interaction_types: Sequence[str] | None = None
    ) -> bool:
        stmt = select(func.count()).select_from(Interaction).where(
            Interaction.user_id == user_id, Interaction.item_id == item_id
        )
        if interaction_types:
            stmt = stmt.where(Interaction.interaction_type.in_(list(interaction_types)))
        return bool(self.session.scalar(stmt))

    def delete_for_user_item(self, user_id: int, item_id: int) -> int:
        result = self.session.execute(
            delete(Interaction).where(
                Interaction.user_id == user_id, Interaction.item_id == item_id
            )
        )
        self.session.flush()
        return int(result.rowcount or 0)


class Repositories:
    """Bundle of repositories sharing one session (simple unit of work)."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.users = UserRepository(session)
        self.skills = SkillRepository(session)
        self.items = ItemRepository(session)
        self.item_skills = ItemSkillRepository(session)
        self.user_skills = self.skills  # user-skill methods live on SkillRepository
        self.interactions = InteractionRepository(session)

    def commit(self) -> None:
        self.session.commit()

    def flush(self) -> None:
        self.session.flush()

    def rollback(self) -> None:
        self.session.rollback()


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))
