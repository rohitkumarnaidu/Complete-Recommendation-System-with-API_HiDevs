"""Main recommendation engine / orchestrator.

Wires together the data layer and the Day 29 components:

``repositories -> knowledge graph + similarity + candidate generation ->
hybrid scoring -> MMR diversity -> response cache``

It also provides cold-start handling, online feedback with real-time profile
updates, A/B variant assignment, knowledge-graph APIs and engine statistics.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from data.database import DatabaseManager
from data.models import (
    INTERACTION_WEIGHTS,
    Difficulty,
    ExperienceLevel,
    Interaction,
    InteractionType,
    Item,
    Skill,
    User,
    UserSkill,
    interaction_weight,
    utcnow,
)
from data.repositories import ConflictError, NotFoundError, Repositories

from .ab_testing import ABTestManager
from .cache import TTLCache
from .candidate_gen import CandidateGenerator, ItemFeatures
from .knowledge_graph import KnowledgeGraph, SkillNode
from .scorer import ScoredItem, Scorer
from .similarity import SimilarityEngine, build_positive_matrix

EXPERIENCE_LEVELS = {level.value for level in ExperienceLevel}
INTERACTION_TYPES = set(INTERACTION_WEIGHTS)


@dataclass
class CatalogSnapshot:
    knowledge_graph: KnowledgeGraph
    item_features: dict[int, ItemFeatures]
    item_vectors: dict[int, dict[int, float]]
    skill_names: dict[int, str]
    skill_by_slug: dict[str, int]
    skill_by_name: dict[str, int]
    user_item_matrix: dict[int, dict[int, float]]
    interaction_records: list[tuple[int, int, float]]
    active_catalog_size: int
    similarity: SimilarityEngine

    def resolve_skill(self, reference: str | int) -> int | None:
        if isinstance(reference, int):
            return reference if reference in self.skill_names else None
        key = str(reference).strip().lower()
        if key in self.skill_by_slug:
            return self.skill_by_slug[key]
        if key in self.skill_by_name:
            return self.skill_by_name[key]
        return None


@dataclass
class UserContext:
    affinity: dict[int, float]
    proficiency: dict[int, float]
    negative_skill_ids: set[int]
    excluded_item_ids: set[int]
    disliked_item_ids: set[int]
    experience_level: str
    preferred_categories: list[str]
    is_cold_start: bool
    strategy: str
    events_used: int


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _now() -> datetime:
    return datetime.now(timezone.utc)


class RecommendationEngine:
    """Facade consumed by the API, scripts and tests."""

    def __init__(
        self,
        db: DatabaseManager,
        *,
        cache_ttl: float = 300.0,
        cache_maxsize: int = 1024,
        snapshot_ttl: float = 60.0,
        ab_manager: ABTestManager | None = None,
        cache: TTLCache | None = None,
    ) -> None:
        self.db = db
        self.cache = cache or TTLCache(maxsize=cache_maxsize, default_ttl=cache_ttl)
        self.ab = ab_manager or ABTestManager()
        self.scorer = Scorer()
        if snapshot_ttl < 0:
            raise ValueError("snapshot_ttl must be non-negative")
        self.snapshot_ttl = float(snapshot_ttl)
        self._snapshot_lock = threading.RLock()
        self._snapshot: CatalogSnapshot | None = None
        self._snapshot_expires_at = 0.0
        self._evaluation_lock = threading.RLock()
        self._evaluation_cache: dict[str, Any] | None = None
        self._stats_lock = threading.Lock()
        self._stats: dict[str, int] = {
            "recommendations_served": 0,
            "cached_responses": 0,
            "pipeline_runs": 0,
            "cold_start_requests": 0,
            "similar_item_requests": 0,
            "feedback_recorded": 0,
            "users_created": 0,
        }

    # ------------------------------------------------------------------ stats
    def _inc(self, key: str, amount: int = 1) -> None:
        with self._stats_lock:
            self._stats[key] = self._stats.get(key, 0) + amount

    def stats(self) -> dict[str, Any]:
        with self._stats_lock:
            snapshot = dict(self._stats)
        with self._snapshot_lock:
            snapshot_cached = self._snapshot is not None and time.monotonic() < self._snapshot_expires_at
        return {
            **snapshot,
            "cache": self.cache.stats(),
            "snapshot_cache": {
                "cached": snapshot_cached,
                "ttl_seconds": self.snapshot_ttl,
            },
            "experiment": {"assignment": "deterministic_sha256", "variants": list(self.ab.variants)},
        }

    def invalidate_snapshot(self) -> None:
        """Drop the cached catalog snapshot (called after feedback / cache clear)."""
        with self._snapshot_lock:
            self._snapshot = None
            self._snapshot_expires_at = 0.0

    def _get_snapshot(self, repos: Repositories) -> CatalogSnapshot:
        """Return a cached catalog snapshot, rebuilding it once after expiry/invalidation."""
        if self.snapshot_ttl > 0:
            now = time.monotonic()
            with self._snapshot_lock:
                if self._snapshot is not None and now < self._snapshot_expires_at:
                    return self._snapshot
        with self._snapshot_lock:
            now = time.monotonic()
            if (
                self.snapshot_ttl > 0
                and self._snapshot is not None
                and now < self._snapshot_expires_at
            ):
                return self._snapshot
            snapshot = self._load_snapshot(repos)
            if self.snapshot_ttl > 0:
                self._snapshot = snapshot
                self._snapshot_expires_at = now + self.snapshot_ttl
            return snapshot

    # ------------------------------------------------------------- snapshot
    @staticmethod
    def _build_skill_nodes(skills: Sequence[Skill]) -> list[SkillNode]:
        return [
            SkillNode(
                id=skill.id,
                name=skill.name,
                slug=skill.slug,
                category=skill.category,
                description=skill.description or "",
                prerequisites=tuple(skill.prerequisites or ()),
            )
            for skill in skills
        ]

    def _load_snapshot(self, repos: Repositories) -> CatalogSnapshot:
        skills = repos.skills.list()
        items = repos.items.list(active_only=False)
        item_skill_rows = repos.item_skills.all()
        interactions = repos.interactions.all()

        skill_rows: dict[int, dict[int, float]] = defaultdict(dict)
        for row in item_skill_rows:
            skill_rows[row.item_id][row.skill_id] = float(row.weight)

        now = _now()
        item_features: dict[int, ItemFeatures] = {}
        for item in items:
            created = item.created_at
            if created is not None:
                if created.tzinfo is None:
                    created = created.replace(tzinfo=timezone.utc)
                age_days = max(0.0, (now - created).total_seconds() / 86400.0)
            else:
                age_days = 0.0
            item_features[item.id] = ItemFeatures(
                item_id=item.id,
                title=item.title,
                category=item.category,
                difficulty=item.difficulty,
                provider=item.provider,
                duration_minutes=item.duration_minutes,
                rating=float(item.rating),
                rating_count=int(item.rating_count),
                popularity=float(item.popularity),
                skills=dict(skill_rows.get(item.id, {})),
                age_days=age_days,
                tags=tuple(item.tags or ()),
                is_active=bool(item.is_active),
            )

        item_vectors = {item_id: dict(features.skills) for item_id, features in item_features.items()}
        knowledge_graph = KnowledgeGraph(self._build_skill_nodes(skills))
        knowledge_graph.add_cooccurrence(
            {item_id: features.skills for item_id, features in item_features.items() if features.is_active}
        )

        records = [(event.user_id, event.item_id, event.weight) for event in interactions]
        matrix = build_positive_matrix(records)
        active_catalog_size = sum(1 for features in item_features.values() if features.is_active)
        similarity = SimilarityEngine(item_vectors, matrix)

        return CatalogSnapshot(
            knowledge_graph=knowledge_graph,
            item_features=item_features,
            item_vectors=item_vectors,
            skill_names={skill.id: skill.name for skill in skills},
            skill_by_slug={skill.slug.lower(): skill.id for skill in skills},
            skill_by_name={skill.name.strip().lower(): skill.id for skill in skills},
            user_item_matrix=matrix,
            interaction_records=records,
            active_catalog_size=active_catalog_size,
            similarity=similarity,
        )

    # --------------------------------------------------------- user context
    def _build_user_context(
        self,
        repos: Repositories,
        snapshot: CatalogSnapshot,
        user: User | None,
        profile: Mapping[str, Any] | None,
        interactions: Sequence[Interaction],
    ) -> UserContext:
        profile = dict(profile or {})
        uid = user.id if user is not None else None

        if profile.get("desired_skills") is not None:
            desired_skills = list(profile["desired_skills"])
        elif user is not None:
            desired_skills = list(user.desired_skills or [])
        else:
            desired_skills = []

        if profile.get("preferred_categories") is not None:
            preferred_categories = [str(value) for value in profile["preferred_categories"]]
        elif user is not None:
            preferred_categories = list(user.preferred_categories or [])
        else:
            preferred_categories = []

        experience_level = str(
            profile.get("experience_level")
            or (user.experience_level if user is not None else ExperienceLevel.BEGINNER.value)
        ).lower()
        if experience_level not in EXPERIENCE_LEVELS:
            raise ValueError(
                f"Invalid experience_level {experience_level!r}; expected one of {sorted(EXPERIENCE_LEVELS)}"
            )

        affinity: dict[int, float] = {}
        proficiency_map: dict[int, float] = {}
        for reference in desired_skills:
            skill_id = snapshot.resolve_skill(reference)
            if skill_id is not None:
                affinity[skill_id] = max(affinity.get(skill_id, 0.0), 0.75)

        user_skill_rows = repos.skills.get_user_skills(uid) if uid is not None else []
        for row in user_skill_rows:
            interest = _clamp01(row.interest)
            proficiency = _clamp01(row.proficiency)
            proficiency_map[row.skill_id] = proficiency
            contribution = 0.45 * interest * (0.70 + 0.30 * (1.0 - proficiency))
            affinity[row.skill_id] = affinity.get(row.skill_id, 0.0) + contribution

        for reference, value in (profile.get("skill_interests") or {}).items():
            skill_id = snapshot.resolve_skill(reference)
            if skill_id is not None:
                try:
                    level = _clamp01(float(value))
                except (TypeError, ValueError):
                    continue
                affinity[skill_id] = max(affinity.get(skill_id, 0.0), 0.20 + 0.65 * level)

        user_events = [event for event in interactions if uid is not None and event.user_id == uid]
        excluded: set[int] = {event.item_id for event in user_events}
        net_by_item: dict[int, float] = defaultdict(float)
        latest_by_item: dict[int, Interaction] = {}
        for event in user_events:
            net_by_item[event.item_id] += event.weight
            latest_by_item[event.item_id] = event

        disliked: set[int] = set()
        negative_skills: set[int] = set()
        for item_id, net in net_by_item.items():
            features = snapshot.item_features.get(item_id)
            if features is None:
                continue
            if net > 0:
                boost_scale = 0.06 * min(net, 3.0)
                for skill_id, weight in features.skills.items():
                    affinity[skill_id] = affinity.get(skill_id, 0.0) + boost_scale * weight
            elif net < 0:
                disliked.add(item_id)
                decay_scale = 0.12 * min(abs(net), 3.0)
                for skill_id, weight in features.skills.items():
                    negative_skills.add(skill_id)
                    affinity[skill_id] = max(0.0, affinity.get(skill_id, 0.0) - decay_scale * weight)

        # A strong negative event always marks the item/skills negative, even
        # when the user previously liked the same item.
        for item_id, event in latest_by_item.items():
            is_negative = event.interaction_type == InteractionType.DISLIKE.value or (
                event.interaction_type == InteractionType.RATE.value and (event.value or 3.0) <= 2.0
            )
            if not is_negative:
                continue
            disliked.add(item_id)
            features = snapshot.item_features.get(item_id)
            if features is None:
                continue
            for skill_id, weight in features.skills.items():
                negative_skills.add(skill_id)
                affinity[skill_id] = max(0.0, affinity.get(skill_id, 0.0) - 0.12 * weight)

        # Normalise affinity so the strongest interest sits around 1.0.
        if affinity:
            strongest = max(affinity.values())
            if strongest > 1.0:
                affinity = {sid: round(value / strongest, 6) for sid, value in affinity.items()}
            else:
                affinity = {sid: round(value, 6) for sid, value in affinity.items()}

        active_events = [event for event in user_events if event.item_id in snapshot.item_features]
        has_behaviour = bool(active_events)
        if has_behaviour:
            strategy = "hybrid_personalized"
            is_cold_start = False
        elif affinity or preferred_categories:
            strategy = "cold_start_profile"
            is_cold_start = True
        else:
            strategy = "cold_start_popularity"
            is_cold_start = True

        return UserContext(
            affinity=affinity,
            proficiency=proficiency_map,
            negative_skill_ids=negative_skills,
            excluded_item_ids=excluded,
            disliked_item_ids=disliked,
            experience_level=experience_level,
            preferred_categories=preferred_categories,
            is_cold_start=is_cold_start,
            strategy=strategy,
            events_used=len(active_events),
        )

    # ---------------------------------------------------------- recommendations
    def get_recommendations(
        self,
        user_id: int | None = None,
        *,
        k: int = 10,
        variant: str | None = None,
        profile: Mapping[str, Any] | None = None,
        use_cache: bool = True,
    ) -> dict[str, Any]:
        """Return ranked, explained recommendations for a warm or cold user.

        ``user_id=None`` or an existing user without interactions triggers the
        cold-start path. ``profile`` may supply onboarding fields
        (``desired_skills``, ``preferred_categories``, ``experience_level``,
        ``skill_interests``) for a brand-new visitor or to override a profile.
        """
        k = int(k)
        if k < 1 or k > 50:
            raise ValueError("k must be between 1 and 50")
        if variant is not None and variant not in self.ab.variants:
            raise ValueError(f"Unknown variant: {variant!r}")

        profile_dict = dict(profile or {})
        profile_token = (
            hashlib.sha256(
                json.dumps(profile_dict, sort_keys=True, default=str).encode("utf-8")
            ).hexdigest()[:16]
            if profile_dict
            else "base"
        )
        assignment_key: str | int = user_id if user_id is not None else f"profile:{profile_token}"
        chosen_variant = variant or self.ab.assign(assignment_key)

        if user_id is not None:
            cache_key = f"user:{user_id}:recs:{chosen_variant}:k:{k}:profile:{profile_token}"
        else:
            cache_key = f"profile:{profile_token}:recs:{chosen_variant}:k:{k}"

        if use_cache:
            cached = self.cache.get(cache_key)
            if cached is not None:
                cached["cache_hit"] = True
                self._inc("recommendations_served")
                self._inc("cached_responses")
                return cached

        with self.db.read_session() as session:
            repos = Repositories(session)
            user = repos.users.require(user_id) if user_id is not None else None
            snapshot = self._get_snapshot(repos)
            user_interactions = repos.interactions.for_user(user.id) if user is not None else []
            context = self._build_user_context(repos, snapshot, user, profile_dict, user_interactions)

            generator = CandidateGenerator(snapshot.similarity, snapshot.knowledge_graph)
            candidates = generator.generate(
                user_id=user_id,
                user_item_matrix=snapshot.user_item_matrix,
                item_features=snapshot.item_features,
                user_skill_affinity=context.affinity,
                exclude_item_ids=context.excluded_item_ids,
                limit=max(200, k * 4),
            )
            scored = self.scorer.score_candidates(
                candidates,
                item_features=snapshot.item_features,
                user_skill_affinity=context.affinity,
                user_proficiency=context.proficiency,
                experience_level=context.experience_level,
                preferred_categories=context.preferred_categories,
                negative_skill_ids=context.negative_skill_ids,
                disliked_item_ids=context.disliked_item_ids,
                skill_names=snapshot.skill_names,
                variant=chosen_variant,
                limit=k,
            )
            recommendations = [
                self._format_recommendation(index, scored_item, snapshot)
                for index, scored_item in enumerate(scored, start=1)
            ]

        result: dict[str, Any] = {
            "user_id": user_id,
            "variant": chosen_variant,
            "strategy": context.strategy,
            "cold_start": context.is_cold_start,
            "k": k,
            "total_candidates": len(candidates),
            "recommendations": recommendations,
            "generated_at": _now().isoformat(),
            "cache_hit": False,
        }
        self._inc("recommendations_served")
        self._inc("pipeline_runs")
        if context.is_cold_start:
            self._inc("cold_start_requests")
        if use_cache:
            self.cache.set(cache_key, result)
        return result

    @staticmethod
    def _format_recommendation(
        rank: int, scored_item: ScoredItem, snapshot: CatalogSnapshot
    ) -> dict[str, Any]:
        features = snapshot.item_features[scored_item.item_id]
        return {
            "item_id": features.item_id,
            "title": features.title,
            "category": features.category,
            "difficulty": features.difficulty,
            "provider": features.provider,
            "duration_minutes": features.duration_minutes,
            "rating": round(features.rating, 2),
            "rating_count": features.rating_count,
            "score": round(scored_item.score, 4),
            "rank": rank,
            "reasons": list(scored_item.reasons),
            "matched_skills": list(scored_item.matched_skills),
            "candidate_sources": list(scored_item.candidate_sources),
            "component_scores": dict(scored_item.component_scores),
        }

    # -------------------------------------------------------------- similar
    def get_similar_items(
        self, item_id: int, *, k: int = 5, use_cache: bool = True
    ) -> dict[str, Any]:
        k = int(k)
        if k < 1 or k > 50:
            raise ValueError("k must be between 1 and 50")
        cache_key = f"similar:{item_id}:k:{k}"
        if use_cache:
            cached = self.cache.get(cache_key)
            if cached is not None:
                cached["cache_hit"] = True
                self._inc("similar_item_requests")
                return cached
        with self.db.read_session() as session:
            repos = Repositories(session)
            item = repos.items.require(item_id)
            snapshot = self._get_snapshot(repos)
            similarity = snapshot.similarity
            active_ids = {
                other_id for other_id, features in snapshot.item_features.items() if features.is_active
            }
            pairs = [
                (other_id, score)
                for other_id, score in similarity.similar_items(
                    item_id, k=max(k * 3, 12)
                )
                if other_id in active_ids
            ][:k]

            target_features = snapshot.item_features.get(item_id)
            target_skills = target_features.skills if target_features else {}
            similar_items: list[dict[str, Any]] = []
            for other_id, score in pairs:
                features = snapshot.item_features[other_id]
                shared = [
                    sid
                    for sid in features.skills
                    if sid in target_skills and target_skills[sid] > 0
                ]
                similar_items.append(
                    {
                        "item_id": features.item_id,
                        "title": features.title,
                        "category": features.category,
                        "difficulty": features.difficulty,
                        "provider": features.provider,
                        "rating": round(features.rating, 2),
                        "score": round(score, 4),
                        "shared_skills": [snapshot.skill_names[sid] for sid in shared if sid in snapshot.skill_names],
                    }
                )
            result: dict[str, Any] = {
                "item_id": item.id,
                "title": item.title,
                "category": item.category,
                "skills": [
                    snapshot.skill_names[row.skill_id]
                    for row in repos.item_skills.for_item(item.id)
                    if row.skill_id in snapshot.skill_names
                ],
                "similar_items": similar_items,
                "generated_at": _now().isoformat(),
                "cache_hit": False,
            }
        self._inc("similar_item_requests")
        if use_cache:
            self.cache.set(cache_key, result)
        return result

    # -------------------------------------------------------------- feedback
    def record_feedback(
        self,
        *,
        user_id: int,
        item_id: int,
        interaction_type: str,
        value: float | None = None,
        variant: str | None = None,
        context: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Record an interaction, update the profile in real time, bust caches."""
        itype = str(interaction_type).strip().lower()
        if itype not in INTERACTION_TYPES:
            raise ValueError(
                f"Unsupported interaction_type {interaction_type!r}; expected one of {sorted(INTERACTION_TYPES)}"
            )
        if itype == InteractionType.RATE.value:
            if value is None:
                raise ValueError("value (1-5 rating) is required when interaction_type is 'rate'")
            value = float(value)
            if not 1.0 <= value <= 5.0:
                raise ValueError("rating value must be between 1 and 5")
        elif value is not None:
            value = float(value)
            if value != value or value in (float("inf"), float("-inf")) or value < 0:
                raise ValueError("value must be a finite non-negative number")
        if variant is not None and variant not in self.ab.variants:
            raise ValueError(f"Unknown variant: {variant!r}")

        chosen_variant = variant or self.ab.assign(user_id)
        weight = interaction_weight(itype, value)

        with self.db.session_scope() as session:
            repos = Repositories(session)
            repos.users.require(user_id)
            repos.items.require(item_id)
            interaction = repos.interactions.add(
                user_id=user_id,
                item_id=item_id,
                interaction_type=itype,
                value=value,
                variant=chosen_variant,
                context=dict(context or {}),
            )
            updated_skills = self._apply_realtime_profile_update(repos, user_id, item_id, itype, weight)
            result: dict[str, Any] = {
                "interaction_id": interaction.id,
                "user_id": user_id,
                "item_id": item_id,
                "interaction_type": itype,
                "value": value,
                "weight": round(weight, 4),
                "variant": chosen_variant,
                "context": dict(context or {}),
                "created_at": _iso(interaction.created_at) or _now().isoformat(),
                "profile_updated": bool(updated_skills),
                "updated_skills": updated_skills,
            }

        self.invalidate_snapshot()
        invalidated = self.cache.invalidate_prefix(f"user:{user_id}:")
        invalidated += self.cache.invalidate_prefix("similar:")
        self._inc("feedback_recorded")
        result["cache_entries_invalidated"] = invalidated
        return result

    def _apply_realtime_profile_update(
        self,
        repos: Repositories,
        user_id: int,
        item_id: int,
        interaction_type: str,
        weight: float,
    ) -> list[str]:
        user = repos.users.require(user_id)
        item_skill_rows = repos.item_skills.for_item(item_id)
        if not item_skill_rows or weight == 0:
            return []

        strength = min(1.0, abs(weight) / 1.5)
        updated: list[str] = []
        strong_positive = weight >= 0.9
        desired = list(user.desired_skills or [])
        changed_desired = False

        for row in item_skill_rows:
            existing = repos.skills.get_user_skill(user_id, row.skill_id)
            old_interest = _clamp01(existing.interest) if existing is not None else 0.35
            old_proficiency = _clamp01(existing.proficiency) if existing is not None else 0.2

            if weight > 0:
                new_interest = old_interest + 0.65 * strength * (1.0 - old_interest)
                proficiency_gain = 0.08 * strength if interaction_type in {
                    InteractionType.ENROLL.value,
                    InteractionType.COMPLETE.value,
                    InteractionType.RATE.value,
                } else 0.03 * strength
                new_proficiency = min(0.95, old_proficiency + proficiency_gain)
            else:
                new_interest = max(0.02, old_interest * (1.0 - 0.55 * strength))
                new_proficiency = max(0.0, old_proficiency - 0.03 * strength)

            repos.skills.upsert_user_skill(
                user_id,
                row.skill_id,
                proficiency=new_proficiency,
                interest=new_interest,
                source="feedback",
            )
            skill = row.skill
            if skill is not None:
                updated.append(skill.name)
                if strong_positive and skill.slug not in desired:
                    desired.append(skill.slug)
                    changed_desired = True

        if changed_desired:
            repos.users.update(user, desired_skills=desired)
        return updated

    # ------------------------------------------------------------ user CRUD
    def _resolve_skill_reference(self, repos: Repositories, reference: str | int) -> Skill | None:
        if isinstance(reference, int):
            return repos.skills.get(reference)
        key = str(reference).strip().lower()
        return repos.skills.get_by_slug(key) or repos.skills.get_by_name(key)

    def create_user(
        self,
        *,
        name: str,
        email: str,
        role: str = "learner",
        experience_level: str = "beginner",
        desired_role: str | None = None,
        desired_skills: Sequence[str] | None = None,
        preferred_categories: Sequence[str] | None = None,
        skills: Sequence[Mapping[str, Any]] | None = None,
    ) -> dict[str, Any]:
        level = str(experience_level).lower()
        if level not in EXPERIENCE_LEVELS:
            raise ValueError(
                f"Invalid experience_level {experience_level!r}; expected one of {sorted(EXPERIENCE_LEVELS)}"
            )
        if not str(name).strip():
            raise ValueError("name must not be empty")
        if "@" not in str(email):
            raise ValueError("email must be a valid email address")

        with self.db.session_scope() as session:
            repos = Repositories(session)
            normalized_desired: list[str] = []
            for reference in desired_skills or []:
                skill = self._resolve_skill_reference(repos, reference)
                if skill is None:
                    raise ValueError(f"Unknown skill: {reference!r}")
                if skill.slug not in normalized_desired:
                    normalized_desired.append(skill.slug)

            user = repos.users.create(
                name=str(name).strip(),
                email=str(email).strip().lower(),
                role=role or "learner",
                experience_level=level,
                desired_role=desired_role,
                desired_skills=normalized_desired,
                preferred_categories=list(preferred_categories or []),
            )
            for entry in skills or []:
                skill = self._resolve_skill_reference(repos, entry.get("skill", ""))
                if skill is None:
                    raise ValueError(f"Unknown skill: {entry.get('skill')!r}")
                repos.skills.upsert_user_skill(
                    user.id,
                    skill.id,
                    proficiency=_clamp01(float(entry.get("proficiency", 0.3))),
                    interest=_clamp01(float(entry.get("interest", 0.6))),
                    source="onboarding",
                )
            result = self._serialize_user(
                repos,
                user,
                skill_rows=repos.skills.get_user_skills(user.id),
                interaction_count=0,
            )
        self._inc("users_created")
        return result

    def _serialize_user(
        self,
        repos: Repositories,
        user: User,
        *,
        skill_rows: Sequence[UserSkill] | None = None,
        interaction_count: int,
    ) -> dict[str, Any]:
        rows = sorted(
            skill_rows if skill_rows is not None else repos.skills.get_user_skills(user.id),
            key=lambda row: row.skill_id,
        )
        skills: list[dict[str, Any]] = []
        for row in rows:
            skill = row.skill or repos.skills.get(row.skill_id)
            skills.append(
                {
                    "skill_id": row.skill_id,
                    "slug": skill.slug if skill else None,
                    "name": skill.name if skill else None,
                    "proficiency": round(float(row.proficiency), 3),
                    "interest": round(float(row.interest), 3),
                    "source": row.source,
                }
            )
        return {
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "role": user.role,
            "experience_level": user.experience_level,
            "desired_role": user.desired_role,
            "desired_skills": list(user.desired_skills or []),
            "preferred_categories": list(user.preferred_categories or []),
            "skills": skills,
            "created_at": _iso(user.created_at),
            "updated_at": _iso(user.updated_at),
            "cold_start": interaction_count == 0,
        }

    def list_users(self, *, limit: int = 100, offset: int = 0) -> dict[str, Any]:
        with self.db.read_session() as session:
            repos = Repositories(session)
            users = repos.users.list(limit=limit, offset=offset, include_skills=True)
            total = repos.users.count()
            event_counts = repos.interactions.user_event_counts()
            items = [
                self._serialize_user(
                    repos,
                    user,
                    skill_rows=user.skills,
                    interaction_count=event_counts.get(user.id, 0),
                )
                for user in users
            ]
        return {"users": items, "total": total, "limit": limit, "offset": offset}

    def get_user_profile(self, user_id: int) -> dict[str, Any]:
        with self.db.read_session() as session:
            repos = Repositories(session)
            user = repos.users.require(user_id)
            events = repos.interactions.for_user(user_id)
            serialized = self._serialize_user(
                repos,
                user,
                skill_rows=repos.skills.get_user_skills(user_id),
                interaction_count=len(events),
            )
            type_counts: dict[str, int] = defaultdict(int)
            positive = negative = 0
            for event in events:
                type_counts[event.interaction_type] += 1
                if event.weight > 0:
                    positive += 1
                elif event.weight < 0:
                    negative += 1
            last_interaction = events[-1].created_at if events else None
            top_skills = sorted(
                serialized["skills"],
                key=lambda row: (row["interest"], row["proficiency"]),
                reverse=True,
            )[:5]
            profile = {
                "user": serialized,
                "stats": {
                    "interaction_count": len(events),
                    "positive_events": positive,
                    "negative_events": negative,
                    "interaction_types": dict(type_counts),
                    "last_interaction_at": _iso(last_interaction),
                    "cold_start": len(events) == 0,
                },
                "top_skills": top_skills,
                "assigned_variant": self.ab.assign(user_id),
            }
        return profile

    # ------------------------------------------------------ graph & catalog
    def get_knowledge_graph(self) -> dict[str, Any]:
        with self.db.read_session() as session:
            repos = Repositories(session)
            skills = repos.skills.list()
            active_ids = {item.id for item in repos.items.list(active_only=True)}
            item_skill_rows = [row for row in repos.item_skills.all() if row.item_id in active_ids]
            item_map: dict[int, dict[int, float]] = defaultdict(dict)
            for row in item_skill_rows:
                item_map[row.item_id][row.skill_id] = float(row.weight)
            graph = KnowledgeGraph(self._build_skill_nodes(skills))
            graph.add_cooccurrence(item_map)
            return graph.to_dict()

    def get_learning_path(self, skill_ref: str) -> dict[str, Any]:
        with self.db.read_session() as session:
            repos = Repositories(session)
            skills = repos.skills.list()
            active_ids = {item.id for item in repos.items.list(active_only=True)}
            item_map: dict[int, dict[int, float]] = defaultdict(dict)
            for row in repos.item_skills.all():
                if row.item_id in active_ids:
                    item_map[row.item_id][row.skill_id] = float(row.weight)
            graph = KnowledgeGraph(self._build_skill_nodes(skills))
            graph.add_cooccurrence(item_map)
            skill = self._resolve_skill_reference(repos, skill_ref)
            if skill is None:
                raise NotFoundError(f"Skill {skill_ref!r} was not found")
            path_ids = graph.learning_path(skill.id)
            return {
                "target": {"id": skill.id, "name": skill.name, "slug": skill.slug},
                "learning_path": [
                    {
                        "id": sid,
                        "name": graph.nodes[sid].name,
                        "slug": graph.nodes[sid].slug,
                        "category": graph.nodes[sid].category,
                        "is_target": sid == skill.id,
                    }
                    for sid in path_ids
                ],
                "related_skills": [
                    {"id": sid, "name": graph.nodes[sid].name, "weight": round(weight, 4)}
                    for sid, weight in graph.related_skills(skill.id).items()
                    if sid in graph.nodes
                ],
            }

    def list_items(
        self,
        *,
        category: str | None = None,
        difficulty: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        with self.db.read_session() as session:
            repos = Repositories(session)
            snapshot = self._get_snapshot(repos)
            items = [features for features in snapshot.item_features.values() if features.is_active]
            if category:
                items = [item for item in items if item.category.lower() == category.lower()]
            if difficulty:
                if difficulty.lower() not in {level.value for level in Difficulty}:
                    raise ValueError(f"Invalid difficulty: {difficulty!r}")
                items = [item for item in items if item.difficulty.lower() == difficulty.lower()]
            items.sort(key=lambda item: item.item_id)
            total = len(items)
            page = items[offset : offset + limit]
            return {
                "items": [
                    {
                        "item_id": features.item_id,
                        "title": features.title,
                        "category": features.category,
                        "difficulty": features.difficulty,
                        "provider": features.provider,
                        "duration_minutes": features.duration_minutes,
                        "rating": round(features.rating, 2),
                        "rating_count": features.rating_count,
                        "popularity": round(features.popularity, 4),
                        "skills": [
                            snapshot.skill_names[sid]
                            for sid in features.skills
                            if sid in snapshot.skill_names
                        ],
                        "tags": list(features.tags),
                    }
                    for features in page
                ],
                "total": total,
                "limit": limit,
                "offset": offset,
                "stats": repos.items.stats(),
            }

    def get_experiment_results(self) -> dict[str, Any]:
        with self.db.read_session() as session:
            repos = Repositories(session)
            events = repos.interactions.all()
            summary = self.ab.summarize(events)
            total_users = repos.users.count()
            users = repos.users.list(limit=total_users) if total_users else []
            event_counts: dict[int, int] = defaultdict(int)
            assigned_user_ids: set[int] = set()
            for event in events:
                event_counts[int(event.user_id)] += 1
                if getattr(event, "variant", None) in self.ab.variants:
                    assigned_user_ids.add(int(event.user_id))
            excluded: list[dict[str, Any]] = []
            excluded_reasons = {"no_feedback": 0, "unassigned_events": 0}
            for user in users:
                if user.id in assigned_user_ids:
                    continue
                if event_counts.get(user.id, 0) == 0:
                    reason = "no_feedback"
                    detail = "0 feedback events (cold-start)"
                else:
                    reason = "unassigned_events"
                    detail = "Feedback exists but has no variant assignment"
                excluded_reasons[reason] += 1
                excluded.append(
                    {
                        "user_id": user.id,
                        "name": user.name,
                        "assigned_variant": self.ab.assign(user.id),
                        "reason": reason,
                        "detail": detail,
                        "event_count": event_counts.get(user.id, 0),
                    }
                )
            participating = len(assigned_user_ids)
            summary["participation"] = {
                "total_learners": total_users,
                "participating_learners": participating,
                "with_feedback": len(event_counts),
                "excluded_learners": len(excluded),
                "excluded_reasons": excluded_reasons,
                "excluded": excluded,
                "note": (
                    f"{participating} of {total_users} learners have variant-assigned feedback; "
                    f"{len(excluded)} are excluded from the online comparison."
                ),
            }
            return summary

    def get_offline_evaluation(self, *, seed: int = 42) -> dict[str, Any]:
        """Return cached offline Precision/Recall/NDCG@5 metrics.

        Generated JSON (``evaluation_metrics.json``) is preferred for instant
        responses; a lock-protected, in-memory fallback evaluator runs once if
        the artifact is missing or unreadable.
        """
        with self._evaluation_lock:
            if self._evaluation_cache is not None:
                return dict(self._evaluation_cache)
            from scripts.evaluate import (  # imported lazily to avoid cycle
                build_api_summary,
                load_evaluation_metrics,
                run_evaluation,
            )

            payload = load_evaluation_metrics()
            if payload is None:
                _, summary = run_evaluation(seed=seed)
                payload = build_api_summary(summary, source="cached_offline_evaluator")
            self._evaluation_cache = payload
            return dict(payload)
