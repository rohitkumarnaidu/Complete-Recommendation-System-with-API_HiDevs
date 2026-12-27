"""Hybrid scoring and diversity re-ranking.

Each candidate receives an interpretable weighted score built from seven
components. Weights depend on the active A/B variant. The treatment variant
also applies Maximal Marginal Relevance (MMR) re-ranking to balance relevance
with diversity, while the control variant keeps pure relevance ordering.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from .ab_testing import VARIANTS
from .candidate_gen import Candidate, ItemFeatures
from .similarity import cosine_similarity

COMPONENT_NAMES = (
    "content",
    "collaborative",
    "item_similarity",
    "knowledge_graph",
    "popularity",
    "quality",
    "freshness",
)

_DIFFICULTY_ORDER = {"beginner": 0, "intermediate": 1, "advanced": 2}


def difficulty_fit(experience_level: str, difficulty: str) -> float:
    """How appropriate an item's difficulty is for a learner's level."""
    user = _DIFFICULTY_ORDER.get((experience_level or "beginner").lower(), 0)
    item = _DIFFICULTY_ORDER.get((difficulty or "beginner").lower(), 0)
    if item == user:
        return 1.0
    if item == user + 1:
        return 0.80
    if item == user - 1:
        return 0.65
    if item < user - 1:
        return 0.35
    return 0.25  # more than one level above the learner


@dataclass
class ScoredItem:
    item_id: int
    score: float
    component_scores: dict[str, float] = field(default_factory=dict)
    candidate_sources: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    matched_skill_ids: list[int] = field(default_factory=list)
    matched_skills: list[str] = field(default_factory=list)


class Scorer:
    """Scores candidates against a learner profile with configurable variant."""

    def score_candidates(
        self,
        candidates: Sequence[Candidate],
        *,
        item_features: Mapping[int, ItemFeatures],
        user_skill_affinity: Mapping[int, float],
        user_proficiency: Mapping[int, float] | None = None,
        experience_level: str = "beginner",
        preferred_categories: Iterable[str] = (),
        negative_skill_ids: Iterable[int] = (),
        disliked_item_ids: Iterable[int] = (),
        skill_names: Mapping[int, str] | None = None,
        variant: str = "treatment",
        limit: int | None = None,
    ) -> list[ScoredItem]:
        if variant not in VARIANTS:
            raise ValueError(f"Unknown variant: {variant!r}")
        config = VARIANTS[variant]
        weights = config.normalized_weights()
        preferred = set(preferred_categories)
        negative_skills = set(negative_skill_ids)
        disliked = set(disliked_item_ids)
        affinity = {sid: float(value) for sid, value in user_skill_affinity.items() if value > 0}
        skill_labels = skill_names or {}

        usable = [candidate for candidate in candidates if candidate.item_id in item_features]
        if not usable:
            return []

        # Normalise sparse recall channels across the candidate pool.
        source_norms: dict[str, dict[int, float]] = {}
        for source in ("content", "collaborative", "item_similarity", "knowledge_graph"):
            raw = {
                candidate.item_id: max(0.0, candidate.source_scores.get(source, 0.0))
                for candidate in usable
            }
            maximum = max(raw.values(), default=0.0)
            source_norms[source] = (
                {item_id: value / maximum for item_id, value in raw.items()}
                if maximum > 0
                else {item_id: 0.0 for item_id in raw}
            )

        raw_components: dict[int, dict[str, float]] = {}
        for candidate in usable:
            features = item_features[candidate.item_id]
            pop_raw = 0.80 * max(0.0, min(1.0, features.popularity)) + 0.20 * (
                max(0.0, min(5.0, features.rating)) / 5.0
            )
            diff_fit = difficulty_fit(experience_level, features.difficulty)
            rating_quality = max(0.0, min(5.0, features.rating)) / 5.0
            rating_confidence = min(
                1.0, math.log1p(max(0, features.rating_count)) / math.log1p(500)
            )
            if preferred:
                category_match = 1.0 if features.category in preferred else 0.25
            else:
                category_match = 0.5
            quality = (
                0.60 * diff_fit
                + 0.25 * rating_quality
                + 0.05 * rating_confidence
                + 0.10 * category_match
            )
            freshness = 1.0 / (1.0 + max(0.0, float(features.age_days)) / 365.0)
            components = {
                "content": source_norms["content"][candidate.item_id],
                "collaborative": source_norms["collaborative"][candidate.item_id],
                "item_similarity": source_norms["item_similarity"][candidate.item_id],
                "knowledge_graph": source_norms["knowledge_graph"][candidate.item_id],
                "popularity": max(0.0, min(1.0, pop_raw)),
                "quality": max(0.0, min(1.0, quality)),
                "freshness": max(0.0, min(1.0, freshness)),
            }
            # Deactivate recall channels that are not part of this variant
            # (e.g. the legacy popularity control) so scores and explanations
            # reflect only the signals that actually influence the ranking.
            if not config.use_knowledge_graph:
                components["knowledge_graph"] = 0.0
            for name in ("content", "collaborative", "item_similarity"):
                if weights.get(name, 0.0) <= 0.0:
                    components[name] = 0.0
            raw_components[candidate.item_id] = components

        scored: list[ScoredItem] = []
        for candidate in usable:
            features = item_features[candidate.item_id]
            components = raw_components[candidate.item_id]

            # Penalise skills/items that received negative feedback.
            total_skill_weight = sum(max(0.0, float(w)) for w in features.skills.values())
            negative_overlap = (
                sum(
                    max(0.0, float(features.skills.get(sid, 0.0)))
                    for sid in negative_skills
                )
                / total_skill_weight
                if total_skill_weight > 0
                else 0.0
            )
            penalty = 0.20 * min(1.0, negative_overlap)
            if candidate.item_id in disliked:
                penalty += 0.35
            weighted = sum(weights.get(name, 0.0) * components[name] for name in COMPONENT_NAMES)
            final_score = max(0.0, min(1.0, weighted - penalty))

            matched_ids = sorted(
                (
                    sid
                    for sid, weight in features.skills.items()
                    if weight > 0 and affinity.get(sid, 0.0) > 0
                ),
                key=lambda sid: -(features.skills[sid] * affinity.get(sid, 0.0)),
            )
            matched_names = [
                skill_labels.get(sid, f"Skill {sid}") for sid in matched_ids[:3]
            ]
            reasons = self._build_reasons(
                features=features,
                components=components,
                weights=weights,
                matched_names=matched_names,
                preferred=preferred,
                use_knowledge_graph=config.use_knowledge_graph,
            )
            scored.append(
                ScoredItem(
                    item_id=candidate.item_id,
                    score=round(final_score, 6),
                    component_scores={
                        name: round(components[name], 4) for name in COMPONENT_NAMES
                    },
                    candidate_sources=list(candidate.sources),
                    reasons=reasons,
                    matched_skill_ids=matched_ids[:3],
                    matched_skills=matched_names,
                )
            )

        scored.sort(key=lambda item: (-item.score, item.item_id))
        if config.diversity_lambda < 1.0:
            scored = self._mmr_rerank(
                scored,
                item_features=item_features,
                lambda_=config.diversity_lambda,
                limit=limit,
            )
        if limit is not None:
            scored = scored[: max(0, limit)]
        return scored

    # ------------------------------------------------------------- internals
    @staticmethod
    def _build_reasons(
        *,
        features: ItemFeatures,
        components: Mapping[str, float],
        weights: Mapping[str, float],
        matched_names: Sequence[str],
        preferred: set[str],
        use_knowledge_graph: bool,
    ) -> list[str]:
        reasons: list[str] = []
        if matched_names:
            reasons.append(f"Matches your goals in {', '.join(matched_names[:2])}.")
        if components["collaborative"] >= 0.30:
            reasons.append("Learners with similar tastes engaged with this.")
        if components["item_similarity"] >= 0.30:
            reasons.append("Close to items you have already shown interest in.")
        if use_knowledge_graph and components["knowledge_graph"] >= 0.25:
            reasons.append("Strengthens adjacent skills in your knowledge graph.")
        if components["popularity"] >= 0.72 and len(reasons) < 3:
            reasons.append("Trending, highly rated resource.")
        if preferred and features.category in preferred and len(reasons) < 3:
            reasons.append(f"Fits your preferred category: {features.category}.")
        if not reasons:
            if components["quality"] >= 0.75:
                reasons.append("Strong quality and level fit for you.")
            else:
                reasons.append("Popular starting point on SkillForge.")
        return reasons[:3]

    @staticmethod
    def _item_distance_features(a: ItemFeatures, b: ItemFeatures) -> float:
        skill_sim = cosine_similarity(a.skills, b.skills)
        category_sim = 1.0 if a.category == b.category else 0.0
        return 0.75 * skill_sim + 0.25 * category_sim

    def _mmr_rerank(
        self,
        scored: Sequence[ScoredItem],
        *,
        item_features: Mapping[int, ItemFeatures],
        lambda_: float,
        limit: int | None,
    ) -> list[ScoredItem]:
        if len(scored) <= 1:
            return list(scored)
        target = len(scored) if limit is None else min(len(scored), max(0, limit))
        remaining = list(scored)
        selected: list[ScoredItem] = []
        while remaining and len(selected) < target:
            if not selected:
                chosen = remaining.pop(0)
            else:
                chosen_index = 0
                best_value = -math.inf
                selected_features = [item_features[item.item_id] for item in selected]
                for index, candidate in enumerate(remaining):
                    candidate_features = item_features[candidate.item_id]
                    max_sim = max(
                        self._item_distance_features(candidate_features, other)
                        for other in selected_features
                    )
                    value = lambda_ * candidate.score - (1.0 - lambda_) * max_sim
                    if value > best_value:
                        best_value = value
                        chosen_index = index
                chosen = remaining.pop(chosen_index)
            selected.append(chosen)
        return selected
