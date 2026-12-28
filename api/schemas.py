"""Pydantic request/response models with validation for the REST API."""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    computed_field,
    field_validator,
    model_validator,
)

Variant = Literal["control", "treatment"]
ExperienceLevel = Literal["beginner", "intermediate", "advanced"]
DifficultyLevel = Literal["beginner", "intermediate", "advanced"]
InteractionKind = Literal[
    "view", "click", "like", "dislike", "bookmark", "enroll", "rate", "complete", "skip"
]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProfileInput(StrictModel):
    """Onboarding profile for a cold-start visitor or an override for a user."""

    desired_skills: list[str] = Field(default_factory=list, max_length=25)
    preferred_categories: list[str] = Field(default_factory=list, max_length=20)
    experience_level: ExperienceLevel | None = None
    desired_role: str | None = Field(default=None, max_length=120)
    skill_interests: dict[str, float] = Field(default_factory=dict)

    @field_validator("desired_skills", "preferred_categories")
    @classmethod
    def _clean_labels(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        for value in values:
            text = str(value).strip()
            if text and text not in cleaned:
                cleaned.append(text)
        return cleaned

    @field_validator("skill_interests")
    @classmethod
    def _validate_interests(cls, value: dict[str, float]) -> dict[str, float]:
        if len(value) > 25:
            raise ValueError("at most 25 skill_interests entries are allowed")
        for key, score in value.items():
            if not key.strip():
                raise ValueError("skill_interests keys must not be empty")
            if not math.isfinite(float(score)) or not 0.0 <= float(score) <= 1.0:
                raise ValueError("skill_interests values must be between 0 and 1")
        return value


class RecommendationRequest(StrictModel):
    user_id: int | None = Field(default=None, ge=1, description="Existing learner ID; omit for anonymous cold start")
    k: int = Field(default=10, ge=1, le=50)
    variant: Variant | None = Field(
        default=None, description="Optional variant override for testing; otherwise deterministic A/B assignment"
    )
    profile: ProfileInput | None = Field(
        default=None, description="Cold-start onboarding profile (also overrides an existing profile when supplied)"
    )
    refresh: bool = Field(default=False, description="Bypass the response cache for this request")


class ComponentScores(BaseModel):
    content: float = 0.0
    collaborative: float = 0.0
    item_similarity: float = 0.0
    knowledge_graph: float = 0.0
    popularity: float = 0.0
    quality: float = 0.0
    freshness: float = 0.0


class RecommendationItemResponse(BaseModel):
    item_id: int
    title: str
    category: str
    difficulty: str
    provider: str
    duration_minutes: int
    rating: float
    rating_count: int
    score: float
    rank: int
    reasons: list[str]
    matched_skills: list[str]
    candidate_sources: list[str]
    component_scores: dict[str, float]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def content_id(self) -> int:
        """Assignment-schema alias for ``item_id`` (the ``content`` table key)."""
        return self.item_id


class RecommendationResponse(BaseModel):
    user_id: int | None
    variant: str
    strategy: str
    cold_start: bool
    k: int
    total_candidates: int
    recommendations: list[RecommendationItemResponse]
    generated_at: str
    cache_hit: bool


class FeedbackRequest(StrictModel):
    """Feedback payload accepting both canonical and assignment-schema field names.

    Canonical names: ``item_id``, ``interaction_type``, ``value``.
    Assignment aliases: ``content_id``, ``type``, ``rating``.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    user_id: int = Field(ge=1)
    item_id: int = Field(
        ge=1,
        validation_alias=AliasChoices("item_id", "content_id"),
        description="Content/item ID; accepts 'content_id' as an alias",
    )
    interaction_type: InteractionKind | None = Field(
        default=None,
        validation_alias=AliasChoices("interaction_type", "type"),
        description="Interaction type; inferred as 'rate' when only rating/value is sent",
    )
    value: float | None = Field(
        default=None,
        validation_alias=AliasChoices("value", "rating"),
        description="1-5 rating for 'rate'; optional non-negative dwell/seconds for other types",
    )
    variant: Variant | None = None
    context: dict[str, Any] = Field(default_factory=dict)

    @field_validator("interaction_type", mode="before")
    @classmethod
    def _normalise_interaction_type(cls, value: Any) -> Any:
        if isinstance(value, str):
            normalised = value.strip().lower()
            return "rate" if normalised == "rating" else normalised
        return value

    @model_validator(mode="after")
    def _validate_value(self) -> "FeedbackRequest":
        if self.interaction_type is None:
            if self.value is not None:
                self.interaction_type = "rate"
            else:
                raise ValueError(
                    "interaction_type (or type) is required unless a rating is provided"
                )
        if self.value is not None:
            if not math.isfinite(self.value):
                raise ValueError("value must be finite")
            if self.interaction_type == "rate":
                if not 1.0 <= self.value <= 5.0:
                    raise ValueError("rating value must be between 1 and 5")
            elif self.value < 0:
                raise ValueError("value must be non-negative")
        if self.interaction_type == "rate" and self.value is None:
            raise ValueError("value (1-5 rating) is required when interaction_type is 'rate'")
        if len(self.context) > 30:
            raise ValueError("context may contain at most 30 keys")
        return self


class FeedbackResponse(BaseModel):
    interaction_id: int
    user_id: int
    item_id: int
    interaction_type: str
    value: float | None
    weight: float
    variant: str
    context: dict[str, Any]
    created_at: str
    profile_updated: bool
    updated_skills: list[str]
    cache_entries_invalidated: int

    @computed_field  # type: ignore[prop-decorator]
    @property
    def content_id(self) -> int:
        """Assignment-schema alias for ``item_id``."""
        return self.item_id


class UserSkillInput(StrictModel):
    skill: str = Field(min_length=1, description="Skill slug or name, e.g. 'python' or 'Python'")
    proficiency: float = Field(default=0.3, ge=0.0, le=1.0)
    interest: float = Field(default=0.6, ge=0.0, le=1.0)


class UserCreateRequest(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(
        min_length=5,
        max_length=255,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
        examples=["new.learner@example.com"],
    )
    role: str = Field(default="learner", max_length=80)
    experience_level: ExperienceLevel = "beginner"
    desired_role: str | None = Field(default=None, max_length=120)
    desired_skills: list[str] = Field(default_factory=list, max_length=25)
    preferred_categories: list[str] = Field(default_factory=list, max_length=20)
    skills: list[UserSkillInput] = Field(default_factory=list, max_length=50)


class UserSkillResponse(BaseModel):
    skill_id: int
    slug: str | None
    name: str | None
    proficiency: float
    interest: float
    source: str


class UserResponse(BaseModel):
    id: int
    name: str
    email: str
    role: str
    experience_level: str
    desired_role: str | None
    desired_skills: list[str]
    preferred_categories: list[str]
    skills: list[UserSkillResponse]
    created_at: str | None
    updated_at: str | None
    cold_start: bool = True


class UserListResponse(BaseModel):
    users: list[UserResponse]
    total: int
    limit: int
    offset: int


class ProfileStats(BaseModel):
    interaction_count: int
    positive_events: int
    negative_events: int
    interaction_types: dict[str, int]
    last_interaction_at: str | None
    cold_start: bool


class UserProfileResponse(BaseModel):
    user: UserResponse
    stats: ProfileStats
    top_skills: list[UserSkillResponse]
    assigned_variant: str


class SimilarItem(BaseModel):
    item_id: int
    title: str
    category: str
    difficulty: str
    provider: str
    rating: float
    score: float
    shared_skills: list[str]


class SimilarItemsResponse(BaseModel):
    item_id: int
    title: str
    category: str
    skills: list[str]
    similar_items: list[SimilarItem]
    generated_at: str
    cache_hit: bool


class ItemSummary(BaseModel):
    item_id: int
    title: str
    category: str
    difficulty: str
    provider: str
    duration_minutes: int
    rating: float
    rating_count: int
    popularity: float
    skills: list[str]
    tags: list[str]


class ItemStats(BaseModel):
    count: int
    average_duration_minutes: float
    latest_updated_at: str | None = None


class ItemListResponse(BaseModel):
    items: list[ItemSummary]
    total: int
    limit: int
    offset: int
    stats: ItemStats | None = None


class KnowledgeGraphNode(BaseModel):
    id: int
    name: str
    slug: str
    category: str
    description: str
    prerequisites: list[str]


class KnowledgeGraphEdge(BaseModel):
    source: int
    target: int
    weight: float
    relation: str


class KnowledgeGraphStats(BaseModel):
    node_count: int
    edge_count: int


class KnowledgeGraphResponse(BaseModel):
    nodes: list[KnowledgeGraphNode]
    edges: list[KnowledgeGraphEdge]
    stats: KnowledgeGraphStats


class LearningPathStep(BaseModel):
    id: int
    name: str
    slug: str
    category: str
    is_target: bool


class RelatedSkill(BaseModel):
    id: int
    name: str
    weight: float


class LearningPathResponse(BaseModel):
    target: dict[str, Any]
    learning_path: list[LearningPathStep]
    related_skills: list[RelatedSkill]


class HealthResponse(BaseModel):
    status: str
    database: str
    version: str
    uptime_seconds: float
    timestamp: str


class ErrorDetail(BaseModel):
    code: str
    message: str
    request_id: str | None = None
    details: list[dict[str, Any]] | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail
