"""Candidate generation stage of the recommendation pipeline.

Combines multiple recall channels so the scorer can rank a broad, relevant
candidate pool:

* content-based skill matching,
* user-based collaborative filtering (similar learners),
* item-based collaborative filtering (similar items),
* skill knowledge-graph expansion,
* popularity / quality fallback (also powers cold start), and
* deterministic exploration so new items can enter the funnel.
"""

from __future__ import annotations

import hashlib
import math
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from .knowledge_graph import KnowledgeGraph
from .similarity import Matrix, SimilarityEngine

SOURCE_CONTENT = "content"
SOURCE_COLLABORATIVE = "collaborative"
SOURCE_ITEM_SIMILARITY = "item_similarity"
SOURCE_KNOWLEDGE_GRAPH = "knowledge_graph"
SOURCE_POPULARITY = "popularity"
SOURCE_EXPLORATION = "exploration"


@dataclass(frozen=True)
class ItemFeatures:
    """In-memory item representation shared by generator and scorer."""

    item_id: int
    title: str
    category: str
    difficulty: str
    provider: str = "SkillForge"
    duration_minutes: int = 60
    rating: float = 4.0
    rating_count: int = 0
    popularity: float = 0.5
    skills: dict[int, float] = field(default_factory=dict)
    age_days: float = 0.0
    tags: tuple[str, ...] = ()
    is_active: bool = True


@dataclass
class Candidate:
    """An item recalled by one or more channels with raw channel scores."""

    item_id: int
    source_scores: dict[str, float] = field(default_factory=dict)

    def add_source(self, source: str, score: float) -> None:
        score = float(score)
        if score <= 0.0:
            return
        if score > self.source_scores.get(source, 0.0):
            self.source_scores[source] = score

    @property
    def sources(self) -> tuple[str, ...]:
        return tuple(sorted(self.source_scores))

    def strength(self) -> float:
        return sum(self.source_scores.values())


class CandidateGenerator:
    def __init__(
        self,
        similarity: SimilarityEngine,
        knowledge_graph: KnowledgeGraph | None = None,
        *,
        max_candidates: int = 200,
    ) -> None:
        self.similarity = similarity
        self.knowledge_graph = knowledge_graph
        self.max_candidates = max_candidates

    def generate(
        self,
        *,
        user_id: int | None,
        user_item_matrix: Matrix,
        item_features: Mapping[int, ItemFeatures],
        user_skill_affinity: Mapping[int, float],
        exclude_item_ids: Iterable[int] = (),
        limit: int | None = None,
        popular_k: int = 30,
        allow_exploration: bool = True,
    ) -> list[Candidate]:
        excluded = set(exclude_item_ids or ())
        active_items: dict[int, ItemFeatures] = {
            item_id: features
            for item_id, features in item_features.items()
            if features.is_active and item_id not in excluded
        }
        if not active_items:
            return []
        candidate_limit = max(1, limit or self.max_candidates)
        candidates: dict[int, Candidate] = {}

        def add(item_id: int, source: str, score: float) -> None:
            if item_id not in active_items or score <= 0.0:
                return
            candidate = candidates.setdefault(item_id, Candidate(item_id=item_id))
            candidate.add_source(source, score)

        # 1. Content-based recall from direct skill affinity.
        affinity = {sid: float(value) for sid, value in user_skill_affinity.items() if value > 0}
        if affinity:
            raw = {
                item_id: self._score_skills(features.skills, affinity)
                for item_id, features in active_items.items()
            }
            for item_id, score in _normalise(raw).items():
                add(item_id, SOURCE_CONTENT, score)

        # 2. Knowledge-graph recall: affinity spread to adjacent skills.
        if affinity and self.knowledge_graph is not None and len(self.knowledge_graph):
            expanded = self.knowledge_graph.expand_affinity(affinity, decay=0.35, max_expansion=0.6)
            graph_only = {
                sid: max(0.0, score - affinity.get(sid, 0.0)) for sid, score in expanded.items()
            }
            if any(value > 0 for value in graph_only.values()):
                raw = {
                    item_id: self._score_skills(features.skills, graph_only)
                    for item_id, features in active_items.items()
                }
                for item_id, score in _normalise(raw).items():
                    add(item_id, SOURCE_KNOWLEDGE_GRAPH, score)

        # 3 & 4. Collaborative recall needs a warm user with history.
        history = user_item_matrix.get(user_id, {}) if user_id is not None else {}
        if user_id is not None and history:
            neighbours = self.similarity.similar_users(user_id, k=25)
            if neighbours:
                neighbour_raw: dict[int, float] = defaultdict(float)
                for other_id, similarity in neighbours:
                    for item_id, weight in user_item_matrix.get(other_id, {}).items():
                        if item_id in active_items:
                            neighbour_raw[item_id] += similarity * min(float(weight), 4.0)
                for item_id, score in _normalise(neighbour_raw).items():
                    add(item_id, SOURCE_COLLABORATIVE, score)

            item_raw: dict[int, float] = defaultdict(float)
            seeded_items = sorted(history.items(), key=lambda pair: (-pair[1], pair[0]))[:8]
            for history_item_id, weight in seeded_items:
                similarity_boost = 0.5 + 0.5 * (min(float(weight), 4.0) / 4.0)
                for similar_id, similarity in self.similarity.similar_items(
                    history_item_id, k=15, exclude_item_ids=excluded | set(history)
                ):
                    if similar_id in active_items:
                        item_raw[similar_id] += similarity * similarity_boost
            for item_id, score in _normalise(item_raw).items():
                add(item_id, SOURCE_ITEM_SIMILARITY, score)

        # 5. Popularity / quality fallback (always available, crucial for cold start).
        popularity_raw = {
            item_id: self.popularity_score(features)
            for item_id, features in active_items.items()
        }
        top_popular = sorted(
            popularity_raw.items(), key=lambda pair: (-pair[1], pair[0])
        )[: max(1, popular_k)]
        for item_id, score in top_popular:
            add(item_id, SOURCE_POPULARITY, score)

        # 6. Deterministic exploration filler.
        if allow_exploration and len(candidates) < candidate_limit:
            remaining = sorted(set(active_items) - set(candidates))
            remaining.sort(key=lambda item_id: self._exploration_key(user_id, item_id))
            for item_id in remaining:
                if len(candidates) >= candidate_limit:
                    break
                add(item_id, SOURCE_EXPLORATION, 0.1 + 0.4 * self._exploration_value(user_id, item_id))

        result = sorted(
            candidates.values(), key=lambda candidate: (-candidate.strength(), candidate.item_id)
        )
        return result[:candidate_limit]

    @staticmethod
    def popularity_score(features: ItemFeatures) -> float:
        rating = max(0.0, min(5.0, features.rating)) / 5.0
        confidence = min(1.0, math.log1p(max(0, features.rating_count)) / math.log1p(500))
        raw = 0.65 * max(0.0, min(1.0, features.popularity)) + 0.25 * rating + 0.10 * confidence
        return max(0.0, min(1.0, raw))

    @staticmethod
    def _score_skills(item_skills: Mapping[int, float], affinity: Mapping[int, float]) -> float:
        return sum(float(weight) * float(affinity.get(skill_id, 0.0)) for skill_id, weight in item_skills.items())

    @staticmethod
    def _exploration_value(user_id: int | None, item_id: int) -> float:
        digest = hashlib.sha256(f"explore:{user_id}:{item_id}".encode("utf-8")).digest()
        return int.from_bytes(digest[:4], "big") / 0xFFFFFFFF

    def _exploration_key(self, user_id: int | None, item_id: int) -> float:
        return self._exploration_value(user_id, item_id)


def _normalise(scores: Mapping[int, float]) -> dict[int, float]:
    """Scale positive scores to [0, 1] by dividing by the maximum."""
    positive = {key: float(value) for key, value in scores.items() if value > 0.0}
    if not positive:
        return {}
    maximum = max(positive.values())
    if maximum <= 0.0:
        return {}
    return {key: round(value / maximum, 6) for key, value in positive.items()}
