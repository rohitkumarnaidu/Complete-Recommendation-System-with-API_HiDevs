"""SQLAlchemy models for the SkillForge recommendation system.

The schema intentionally contains the six assignment tables:

1. ``users``          - learner profiles
2. ``skills``         - canonical skill catalogue (knowledge-graph nodes)
3. ``content``        - learning resources (courses, labs, guides)
4. ``user_skills``    - proficiency / interest per learner and skill
5. ``content_skills`` - weighted skill coverage per content item
6. ``interactions``   - feedback and behavioural events used for personalisation

Python classes keep the readable ``Item`` / ``ItemSkill`` names and physical
columns align with the assignment vocabulary (``content_id``, ``type``,
``rating``) while mapped attributes remain ``item_id``, ``interaction_type`` and
``value``. The API accepts both naming conventions via field aliases.

The knowledge graph itself is derived from ``skills.prerequisites`` and
skill co-occurrence in ``content_skills`` so it does not need an extra table.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    """Timezone-aware UTC timestamp used for all created/updated columns."""
    return datetime.now(timezone.utc)


class ExperienceLevel(StrEnum):
    BEGINNER = "beginner"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"


class Difficulty(StrEnum):
    BEGINNER = "beginner"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"


class InteractionType(StrEnum):
    VIEW = "view"
    CLICK = "click"
    LIKE = "like"
    DISLIKE = "dislike"
    BOOKMARK = "bookmark"
    ENROLL = "enroll"
    RATE = "rate"
    COMPLETE = "complete"
    SKIP = "skip"


#: Signed feedback weights used by the collaborative signal, online profile
#: updates and evaluator. Positive values mean "show me more like this".
INTERACTION_WEIGHTS: dict[str, float] = {
    InteractionType.VIEW.value: 0.25,
    InteractionType.CLICK.value: 0.4,
    InteractionType.LIKE.value: 1.0,
    InteractionType.BOOKMARK.value: 0.9,
    InteractionType.ENROLL.value: 1.5,
    InteractionType.RATE.value: 1.3,
    InteractionType.COMPLETE.value: 2.0,
    InteractionType.DISLIKE.value: -1.5,
    InteractionType.SKIP.value: -0.5,
}


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    role: Mapped[str] = mapped_column(String(80), nullable=False, default="learner")
    experience_level: Mapped[str] = mapped_column(
        String(20), nullable=False, default=ExperienceLevel.BEGINNER.value
    )
    desired_role: Mapped[str | None] = mapped_column(String(120), nullable=True)
    desired_skills: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    preferred_categories: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    skills: Mapped[list["UserSkill"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    interactions: Mapped[list["Interaction"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"<User id={self.id} email={self.email!r}>"


class Skill(Base):
    __tablename__ = "skills"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    slug: Mapped[str] = mapped_column(String(100), nullable=False, unique=True, index=True)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    #: Slugs of prerequisite skills. Used by the skill knowledge graph.
    prerequisites: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    user_skills: Mapped[list["UserSkill"]] = relationship(
        back_populates="skill", cascade="all, delete-orphan"
    )
    item_skills: Mapped[list["ItemSkill"]] = relationship(
        back_populates="skill", cascade="all, delete-orphan"
    )


class Item(Base):
    __tablename__ = "content"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    category: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    difficulty: Mapped[str] = mapped_column(
        String(20), nullable=False, default=Difficulty.BEGINNER.value
    )
    provider: Mapped[str] = mapped_column(String(100), nullable=False, default="SkillForge")
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    rating: Mapped[float] = mapped_column(Float, nullable=False, default=4.0)
    rating_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    #: Normalised base popularity in [0, 1] used by popularity signals.
    popularity: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    item_skills: Mapped[list["ItemSkill"]] = relationship(
        back_populates="item", cascade="all, delete-orphan"
    )
    interactions: Mapped[list["Interaction"]] = relationship(
        back_populates="item", cascade="all, delete-orphan"
    )


class UserSkill(Base):
    __tablename__ = "user_skills"
    __table_args__ = (UniqueConstraint("user_id", "skill_id", name="uq_user_skill"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    skill_id: Mapped[int] = mapped_column(
        ForeignKey("skills.id", ondelete="CASCADE"), nullable=False, index=True
    )
    #: Self-reported / inferred proficiency in [0, 1].
    proficiency: Mapped[float] = mapped_column(Float, nullable=False, default=0.3)
    #: Interest in [0, 1].
    interest: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    source: Mapped[str] = mapped_column(String(40), nullable=False, default="profile")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    user: Mapped[User] = relationship(back_populates="skills")
    skill: Mapped[Skill] = relationship(back_populates="user_skills")


class ItemSkill(Base):
    __tablename__ = "content_skills"

    item_id: Mapped[int] = mapped_column(
        "content_id", ForeignKey("content.id", ondelete="CASCADE"), primary_key=True
    )
    skill_id: Mapped[int] = mapped_column(
        ForeignKey("skills.id", ondelete="CASCADE"), primary_key=True
    )
    weight: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)

    item: Mapped[Item] = relationship(back_populates="item_skills")
    skill: Mapped[Skill] = relationship(back_populates="item_skills")


class Interaction(Base):
    __tablename__ = "interactions"
    __table_args__ = (
        Index("ix_interactions_user_item", "user_id", "content_id"),
        Index("ix_interactions_user_created", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    #: Physical column ``content_id`` maps to the ``content`` table.
    item_id: Mapped[int] = mapped_column(
        "content_id", ForeignKey("content.id", ondelete="CASCADE"), nullable=False, index=True
    )
    #: Physical column ``type`` stores view/click/like/rate/... events.
    interaction_type: Mapped[str] = mapped_column(
        "type", String(30), nullable=False, index=True
    )
    #: Physical column ``rating`` stores a 1-5 rating or optional numeric payload
    #: (e.g. dwell seconds) for non-rating interactions.
    value: Mapped[float | None] = mapped_column("rating", Float, nullable=True)
    #: A/B experiment variant active when the event happened.
    variant: Mapped[str | None] = mapped_column(String(30), nullable=True, index=True)
    context: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )

    user: Mapped[User] = relationship(back_populates="interactions")
    item: Mapped[Item] = relationship(back_populates="interactions")

    @property
    def weight(self) -> float:
        """Signed engagement weight for this interaction type."""
        return interaction_weight(self.interaction_type, self.value)


def interaction_weight(interaction_type: str, value: float | None = None) -> float:
    """Return a signed signal strength for an interaction event.

    ``rate`` events are normalised from a 1-5 star scale to a -1.5..+2.0
    range so a 1-star rating is negative, 3 stars neutral and 5 stars strong.
    """
    base = INTERACTION_WEIGHTS.get(interaction_type, 0.0)
    if interaction_type == InteractionType.RATE.value:
        if value is None:
            return 0.0
        clamped = max(1.0, min(5.0, float(value)))
        return (clamped - 3.0) * 0.75
    return base
