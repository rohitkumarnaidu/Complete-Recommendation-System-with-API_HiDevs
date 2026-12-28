"""Deterministic A/B testing framework for ranking strategies.

Users are assigned by a stable hash so a learner always sees the same
experience without storing assignment state in a seventh table. Feedback
events carry the variant name, which lets ``summarize`` report online
experiment metrics.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable

CONTROL = "control"
TREATMENT = "treatment"


@dataclass(frozen=True)
class VariantConfig:
    name: str
    description: str
    weights: dict[str, float]
    diversity_lambda: float = 1.0
    use_knowledge_graph: bool = False

    def normalized_weights(self) -> dict[str, float]:
        total = sum(self.weights.values())
        if total <= 0:
            return dict(self.weights)
        return {key: value / total for key, value in self.weights.items()}


VARIANTS: dict[str, VariantConfig] = {
    CONTROL: VariantConfig(
        name=CONTROL,
        description="Legacy popularity ranker with quality/freshness tie-breakers; no personalization.",
        weights={
            "content": 0.0,
            "collaborative": 0.0,
            "item_similarity": 0.0,
            "knowledge_graph": 0.0,
            "popularity": 0.85,
            "quality": 0.10,
            "freshness": 0.05,
        },
        diversity_lambda=1.0,
        use_knowledge_graph=False,
    ),
    TREATMENT: VariantConfig(
        name=TREATMENT,
        description="Full hybrid personalization: content + collaborative + skill knowledge graph + MMR diversity re-ranking.",
        weights={
            "content": 0.37,
            "collaborative": 0.25,
            "item_similarity": 0.17,
            "knowledge_graph": 0.05,
            "popularity": 0.10,
            "quality": 0.03,
            "freshness": 0.03,
        },
        diversity_lambda=0.95,
        use_knowledge_graph=True,
    ),
}


class ABTestManager:
    """Stable hash-based assignment plus online experiment summary."""

    def __init__(
        self,
        *,
        variants: dict[str, VariantConfig] | None = None,
        treatment_share: float = 0.5,
        salt: str = "skillforge-ab-v1",
    ) -> None:
        self.variants = dict(variants or VARIANTS)
        self.treatment_share = max(0.0, min(1.0, float(treatment_share)))
        self.salt = salt

    def assign(self, user_key: str | int | None) -> str:
        """Return ``treatment`` for the configured share of keys, else ``control``."""
        if self.treatment_share <= 0.0 or TREATMENT not in self.variants:
            return CONTROL if CONTROL in self.variants else next(iter(self.variants))
        if self.treatment_share >= 1.0:
            return TREATMENT
        key = "anonymous" if user_key is None else str(user_key)
        digest = hashlib.sha256(f"{self.salt}:{key}".encode("utf-8")).digest()
        bucket = int.from_bytes(digest[:8], "big") % 10_000
        return TREATMENT if bucket < int(self.treatment_share * 10_000) else CONTROL

    def config(self, variant: str) -> VariantConfig:
        if variant not in self.variants:
            raise ValueError(f"Unknown experiment variant: {variant!r}")
        return self.variants[variant]

    def summarize(self, interactions: Iterable[Any]) -> dict[str, Any]:
        """Aggregate online feedback by variant.

        Each interaction is expected to have ``variant``, ``weight``,
        ``user_id`` and ``item_id`` attributes. Unassigned events are reported
        separately and ignored from variant comparisons.
        """
        buckets: dict[str, dict[str, Any]] = {
            name: {
                "events": 0,
                "positive_events": 0,
                "negative_events": 0,
                "neutral_events": 0,
                "signal_sum": 0.0,
                "users": set(),
                "items": set(),
                "interaction_types": defaultdict(int),
            }
            for name in self.variants
        }
        unassigned = 0
        for interaction in interactions:
            variant = getattr(interaction, "variant", None)
            if variant not in buckets:
                unassigned += 1
                continue
            bucket = buckets[variant]
            weight = float(getattr(interaction, "weight", 0.0))
            bucket["events"] += 1
            bucket["signal_sum"] += weight
            bucket["users"].add(getattr(interaction, "user_id", None))
            bucket["items"].add(getattr(interaction, "item_id", None))
            bucket["interaction_types"][getattr(interaction, "interaction_type", "unknown")] += 1
            if weight > 0:
                bucket["positive_events"] += 1
            elif weight < 0:
                bucket["negative_events"] += 1
            else:
                bucket["neutral_events"] += 1

        summary_variants: dict[str, dict[str, Any]] = {}
        for name, bucket in buckets.items():
            events = bucket["events"]
            summary_variants[name] = {
                "description": self.variants[name].description,
                "events": events,
                "users": len(bucket["users"]),
                "unique_items": len(bucket["items"]),
                "positive_events": bucket["positive_events"],
                "negative_events": bucket["negative_events"],
                "neutral_events": bucket["neutral_events"],
                "positive_rate": round(bucket["positive_events"] / events, 4) if events else 0.0,
                "negative_rate": round(bucket["negative_events"] / events, 4) if events else 0.0,
                "avg_signal": round(bucket["signal_sum"] / events, 4) if events else 0.0,
                "interaction_types": dict(bucket["interaction_types"]),
            }

        ranked = sorted(
            summary_variants.items(),
            key=lambda pair: (pair[1]["positive_rate"], pair[1]["avg_signal"]),
            reverse=True,
        )
        leader = ranked[0][0] if ranked and ranked[0][1]["events"] > 0 else None
        return {
            "experiment": self.salt,
            "assignment": "deterministic_sha256",
            "treatment_share": self.treatment_share,
            "unassigned_events": unassigned,
            "variants": summary_variants,
            "leader_by_positive_rate": leader,
            "note": "Online summary is descriptive; GET /api/v1/evaluation exposes offline Precision@5, Recall@5 and NDCG@5.",
        }
