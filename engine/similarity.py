"""Similarity computations for the recommendation engine.

Pure-Python sparse-vector cosine similarity is used to avoid heavyweight
numeric dependencies. Three signals are supported:

* content similarity between item skill vectors,
* item-item collaborative similarity from the user-item engagement matrix,
* user-user collaborative similarity for neighbourhood candidate generation.
"""

from __future__ import annotations

import threading
from collections import defaultdict
from collections.abc import Hashable, Iterable, Mapping, Sequence
from typing import TypeVar

K = TypeVar("K", bound=Hashable)
Vector = Mapping[K, float]
Matrix = Mapping[int, Mapping[int, float]]


def cosine_similarity(a: Vector, b: Vector) -> float:
    """Cosine similarity of two sparse non-negative vectors in ``[0, 1]``."""
    if not a or not b:
        return 0.0
    if len(a) > len(b):
        a, b = b, a
    dot = 0.0
    for key, a_value in a.items():
        b_value = b.get(key)
        if b_value:
            dot += float(a_value) * float(b_value)
    if dot <= 0.0:
        return 0.0
    norm_a = sum(float(value) ** 2 for value in a.values()) ** 0.5
    norm_b = sum(float(value) ** 2 for value in b.values()) ** 0.5
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (norm_a * norm_b)))


def build_positive_matrix(
    records: Iterable[tuple[int, int, float]], *, max_weight: float = 6.0
) -> dict[int, dict[int, float]]:
    """Aggregate ``(user_id, item_id, weight)`` records into a positive matrix.

    Negative signals are intentionally excluded: collaborative similarity should
    capture shared *affinity*, while dislikes are handled by filtering/penalties
    in the orchestrator.
    """
    net: dict[int, dict[int, float]] = defaultdict(lambda: defaultdict(float))
    for user_id, item_id, weight in records:
        net[int(user_id)][int(item_id)] += float(weight)
    matrix: dict[int, dict[int, float]] = {}
    for user_id, items in net.items():
        positive = {
            item_id: min(max_weight, value)
            for item_id, value in items.items()
            if value > 0.0
        }
        if positive:
            matrix[user_id] = positive
    return matrix


class SimilarityEngine:
    """Computes and caches item/item, user/user and content similarities."""

    def __init__(
        self,
        item_vectors: Mapping[int, Mapping[int, float]] | None = None,
        user_item_matrix: Matrix | None = None,
    ) -> None:
        self.item_vectors: dict[int, dict[int, float]] = {}
        self.user_item_matrix: dict[int, dict[int, float]] = {}
        self._item_users: dict[int, dict[int, float]] = {}
        self._cache_lock = threading.RLock()
        self._item_similarity_cache: dict[tuple[int, int], float] = {}
        self._similar_items_cache: dict[int, list[tuple[int, float]]] = {}
        self._similar_users_cache: dict[int, list[tuple[int, float]]] = {}
        self.fit(item_vectors or {}, user_item_matrix or {})

    def fit(
        self,
        item_vectors: Mapping[int, Mapping[int, float]],
        user_item_matrix: Matrix,
    ) -> "SimilarityEngine":
        self.item_vectors = {
            int(item_id): {int(skill_id): float(weight) for skill_id, weight in vector.items()}
            for item_id, vector in item_vectors.items()
        }
        self.user_item_matrix = {
            int(user_id): {int(item_id): float(weight) for item_id, weight in items.items()}
            for user_id, items in user_item_matrix.items()
            if items
        }
        item_users: dict[int, dict[int, float]] = defaultdict(dict)
        for user_id, items in self.user_item_matrix.items():
            for item_id, weight in items.items():
                if weight > 0:
                    item_users[item_id][user_id] = weight
        self._item_users = dict(item_users)
        with self._cache_lock:
            self._item_similarity_cache.clear()
            self._similar_items_cache.clear()
            self._similar_users_cache.clear()
        return self

    # --------------------------------------------------------------- content
    def content_similarity(self, item_a: int, item_b: int) -> float:
        if item_a == item_b:
            return 0.0
        return cosine_similarity(
            self.item_vectors.get(item_a, {}), self.item_vectors.get(item_b, {})
        )

    # --------------------------------------------------------- collaborative
    def collab_item_similarity(self, item_a: int, item_b: int) -> float:
        if item_a == item_b:
            return 0.0
        return cosine_similarity(
            self._item_users.get(item_a, {}), self._item_users.get(item_b, {})
        )

    def item_similarity(self, item_a: int, item_b: int) -> float:
        """Blended item-item similarity with a confidence discount for cold items."""
        if item_a == item_b:
            return 0.0
        key = (item_a, item_b) if item_a < item_b else (item_b, item_a)
        with self._cache_lock:
            cached = self._item_similarity_cache.get(key)
        if cached is not None:
            return cached
        content = self.content_similarity(item_a, item_b)
        collab = self.collab_item_similarity(item_a, item_b)
        if collab > 0.0:
            score = max(0.0, min(1.0, 0.60 * collab + 0.40 * content))
        else:
            score = 0.55 * content
        with self._cache_lock:
            self._item_similarity_cache[key] = score
        return score

    def similar_items(
        self,
        item_id: int,
        *,
        k: int = 10,
        exclude_item_ids: Iterable[int] | None = None,
        min_score: float = 1e-9,
    ) -> list[tuple[int, float]]:
        excluded = set(exclude_item_ids or ())
        excluded.add(item_id)
        with self._cache_lock:
            scored = self._similar_items_cache.get(item_id)
            if scored is None:
                candidates = (set(self.item_vectors) | set(self._item_users)) - {item_id}
                scored = [
                    (other_id, self.item_similarity(item_id, other_id))
                    for other_id in candidates
                ]
                scored.sort(key=lambda pair: (-pair[1], pair[0]))
                self._similar_items_cache[item_id] = scored
        filtered = [
            (other_id, score)
            for other_id, score in scored
            if other_id not in excluded and score > min_score
        ]
        return filtered[: max(0, k)]

    def similar_users(
        self,
        user_id: int,
        *,
        k: int = 20,
        exclude_user_ids: Iterable[int] | None = None,
        min_score: float = 1e-9,
    ) -> list[tuple[int, float]]:
        excluded = set(exclude_user_ids or ())
        excluded.add(user_id)
        source = self.user_item_matrix.get(user_id)
        if not source:
            return []
        with self._cache_lock:
            neighbours = self._similar_users_cache.get(user_id)
            if neighbours is None:
                computed: list[tuple[int, float]] = []
                for other_id, items in self.user_item_matrix.items():
                    if other_id == user_id:
                        continue
                    computed.append((other_id, cosine_similarity(source, items)))
                computed.sort(key=lambda pair: (-pair[1], pair[0]))
                self._similar_users_cache[user_id] = computed
                neighbours = computed
        filtered = [
            (other_id, score)
            for other_id, score in neighbours
            if other_id not in excluded and score > min_score
        ]
        return filtered[: max(0, k)]

    # -------------------------------------------------------- neighbourhoods
    def neighbour_item_scores(
        self, user_id: int, *, neighbours: Sequence[tuple[int, float]] | None = None
    ) -> dict[int, float]:
        """Sum of ``similarity * engagement`` over a user's nearest neighbours."""
        neighbours = (
            list(neighbours) if neighbours is not None else self.similar_users(user_id, k=25)
        )
        if not neighbours:
            return {}
        scores: dict[int, float] = defaultdict(float)
        for other_id, similarity in neighbours:
            for item_id, weight in self.user_item_matrix.get(other_id, {}).items():
                scores[item_id] += similarity * min(weight, 4.0)
        return dict(scores)

    def neighbour_weight(self, user_id: int, *, k: int = 20) -> float:
        return sum(similarity for _, similarity in self.similar_users(user_id, k=k))
