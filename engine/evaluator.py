"""Offline evaluation metrics and report rendering.

The evaluator is recommendation-function agnostic: pass any callable
``(user_id, k) -> list[item_id]`` together with held-out ground truth. This
keeps metric code independently unit-testable while ``scripts/evaluate.py``
evaluates the real orchestrator on a leave-one-out split.
"""

from __future__ import annotations

import math
import random
import time
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from .candidate_gen import ItemFeatures
from .similarity import cosine_similarity


# ---------------------------------------------------------------------------
# Pure ranking metrics
# ---------------------------------------------------------------------------
def _dedupe(items: Iterable[int]) -> list[int]:
    seen: set[int] = set()
    result: list[int] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result


def precision_at_k(recommended: Sequence[int], relevant: Iterable[int], k: int) -> float:
    if k <= 0:
        return 0.0
    relevant_set = set(relevant)
    top = _dedupe(recommended)[:k]
    return sum(1 for item in top if item in relevant_set) / float(k)


def recall_at_k(recommended: Sequence[int], relevant: Iterable[int], k: int) -> float:
    relevant_set = set(relevant)
    if not relevant_set or k <= 0:
        return 0.0
    top = _dedupe(recommended)[:k]
    return sum(1 for item in top if item in relevant_set) / float(len(relevant_set))


def hit_rate_at_k(recommended: Sequence[int], relevant: Iterable[int], k: int) -> float:
    relevant_set = set(relevant)
    top = _dedupe(recommended)[:k]
    return 1.0 if any(item in relevant_set for item in top) else 0.0


def ndcg_at_k(recommended: Sequence[int], relevant: Iterable[int], k: int) -> float:
    relevant_set = set(relevant)
    if not relevant_set or k <= 0:
        return 0.0
    top = _dedupe(recommended)[:k]
    dcg = sum(
        1.0 / math.log2(rank + 2)
        for rank, item in enumerate(top)
        if item in relevant_set
    )
    ideal_count = min(len(relevant_set), k)
    idcg = sum(1.0 / math.log2(rank + 2) for rank in range(ideal_count))
    return dcg / idcg if idcg > 0 else 0.0


def average_precision_at_k(recommended: Sequence[int], relevant: Iterable[int], k: int) -> float:
    relevant_set = set(relevant)
    if not relevant_set or k <= 0:
        return 0.0
    top = _dedupe(recommended)[:k]
    hits = 0
    precision_sum = 0.0
    for rank, item in enumerate(top, start=1):
        if item in relevant_set:
            hits += 1
            precision_sum += hits / rank
    denominator = min(len(relevant_set), k)
    return precision_sum / denominator if denominator > 0 else 0.0


def catalog_coverage(recommendations: Iterable[Sequence[int]], catalog_size: int) -> float:
    if catalog_size <= 0:
        return 0.0
    unique_items = {item for recs in recommendations for item in recs}
    return len(unique_items) / float(catalog_size)


def _feature_similarity(a: ItemFeatures, b: ItemFeatures) -> float:
    return 0.75 * cosine_similarity(a.skills, b.skills) + 0.25 * (
        1.0 if a.category == b.category else 0.0
    )


def intra_list_diversity(
    recommended: Sequence[int], item_features: Mapping[int, ItemFeatures]
) -> float:
    """1 - mean pairwise similarity (skill cosine blended with category)."""
    items = [item_features[item_id] for item_id in _dedupe(recommended) if item_id in item_features]
    if len(items) < 2:
        return 0.0
    similarities: list[float] = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            similarities.append(_feature_similarity(items[i], items[j]))
    return 1.0 - (sum(similarities) / len(similarities))


def novelty_score(
    recommended: Sequence[int],
    popularity: Mapping[int, float],
    total_popularity: float | None = None,
) -> float:
    """Average self-information (bits) of recommended items.

    Popular items have a high probability and therefore low novelty; long-tail
    items carry more information.
    """
    top = _dedupe(recommended)
    if not top:
        return 0.0
    if total_popularity is None:
        total_popularity = sum(max(0.01, value) for value in popularity.values()) or 1.0
    values: list[float] = []
    for item_id in top:
        probability = max(0.01, float(popularity.get(item_id, 0.01))) / total_popularity
        values.append(-math.log2(max(probability, 1e-12)))
    return sum(values) / len(values)


def percentile(values: Sequence[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    position = max(0.0, min(1.0, fraction)) * (len(ordered) - 1)
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return float(ordered[lower])
    weight = position - lower
    return float(ordered[lower] * (1 - weight) + ordered[upper] * weight)


def latency_summary(samples: Sequence[float]) -> dict[str, float]:
    if not samples:
        return {"count": 0.0, "mean_ms": 0.0, "p50_ms": 0.0, "p95_ms": 0.0, "p99_ms": 0.0, "max_ms": 0.0}
    ordered = sorted(samples)
    return {
        "count": float(len(ordered)),
        "mean_ms": round(sum(ordered) / len(ordered), 3),
        "p50_ms": round(percentile(ordered, 0.50), 3),
        "p95_ms": round(percentile(ordered, 0.95), 3),
        "p99_ms": round(percentile(ordered, 0.99), 3),
        "max_ms": round(ordered[-1], 3),
    }


# ---------------------------------------------------------------------------
# Leave-one-out holdout split
# ---------------------------------------------------------------------------
@dataclass
class HoldoutSplit:
    holdout_interaction_ids: set[int] = field(default_factory=set)
    ground_truth: dict[int, set[int]] = field(default_factory=dict)

    @property
    def user_count(self) -> int:
        return len(self.ground_truth)


def build_leave_one_out_split(
    interactions: Sequence[Any],
    *,
    min_positive_items: int = 4,
    seed: int = 42,
) -> HoldoutSplit:
    """Hold out one strongly positive item per warm user.

    Every interaction between the user and the held-out item is removed from
    training (not just the last event) to prevent leakage.
    """
    net: dict[int, dict[int, float]] = defaultdict(lambda: defaultdict(float))
    for event in interactions:
        net[int(event.user_id)][int(event.item_id)] += float(event.weight)

    rng = random.Random(seed)
    held_pairs: dict[int, int] = {}
    for user_id in sorted(net):
        positives = sorted(item_id for item_id, weight in net[user_id].items() if weight > 0.0)
        if len(positives) < min_positive_items:
            continue
        held_pairs[user_id] = rng.choice(positives)

    split = HoldoutSplit()
    for index, event in enumerate(interactions):
        user_id = int(event.user_id)
        item_id = int(event.item_id)
        if user_id in held_pairs and held_pairs[user_id] == item_id:
            event_id = getattr(event, "id", None)
            split.holdout_interaction_ids.add(int(event_id) if event_id is not None else index)
            split.ground_truth[user_id] = {item_id}
    return split


# ---------------------------------------------------------------------------
# Evaluator
# ---------------------------------------------------------------------------
@dataclass
class EvaluationResult:
    variant: str
    users_evaluated: int
    catalog_size: int
    k_values: tuple[int, ...]
    ranking_metrics: dict[int, dict[str, float]]
    coverage: dict[int, float]
    diversity: dict[int, float]
    novelty: dict[int, float]
    latency_ms: dict[str, float]
    users_with_hits: dict[int, int] = field(default_factory=dict)


class Evaluator:
    """Computes ranking, coverage, diversity, novelty and latency metrics."""

    def __init__(
        self,
        item_features: Mapping[int, ItemFeatures],
        *,
        catalog_size: int | None = None,
    ) -> None:
        self.item_features = dict(item_features)
        self.catalog_size = catalog_size if catalog_size is not None else len(self.item_features)
        self._total_popularity = (
            sum(max(0.01, max(0.0, float(f.popularity))) for f in self.item_features.values()) or 1.0
        )

    def evaluate(
        self,
        recommend_fn: Callable[[int, int], Sequence[int]],
        ground_truth: Mapping[int, Iterable[int]],
        *,
        variant: str = "treatment",
        k_values: Sequence[int] = (5, 10),
    ) -> EvaluationResult:
        ks = tuple(sorted({int(k) for k in k_values if int(k) > 0}))
        if not ks:
            raise ValueError("k_values must contain at least one positive integer")
        max_k = max(ks)
        ranking_sums: dict[int, dict[str, float]] = {
            k: {"precision": 0.0, "recall": 0.0, "ndcg": 0.0, "map": 0.0, "hit_rate": 0.0}
            for k in ks
        }
        coverage_lists: dict[int, list[list[int]]] = {k: [] for k in ks}
        diversity_sums: dict[int, float] = {k: 0.0 for k in ks}
        novelty_sums: dict[int, float] = {k: 0.0 for k in ks}
        users_with_hits: dict[int, int] = {k: 0 for k in ks}
        latencies: list[float] = []
        evaluated = 0

        for user_id in sorted(ground_truth):
            relevant = {int(item) for item in ground_truth[user_id]}
            if not relevant:
                continue
            started = time.perf_counter()
            raw_recommendations = recommend_fn(user_id, max_k)
            latencies.append((time.perf_counter() - started) * 1000.0)
            recommendations = _dedupe(int(item) for item in raw_recommendations)[:max_k]
            evaluated += 1
            for k in ks:
                top_k = recommendations[:k]
                ranking_sums[k]["precision"] += precision_at_k(top_k, relevant, k)
                ranking_sums[k]["recall"] += recall_at_k(top_k, relevant, k)
                ranking_sums[k]["ndcg"] += ndcg_at_k(top_k, relevant, k)
                ranking_sums[k]["map"] += average_precision_at_k(top_k, relevant, k)
                hit = hit_rate_at_k(top_k, relevant, k)
                ranking_sums[k]["hit_rate"] += hit
                if hit:
                    users_with_hits[k] += 1
                coverage_lists[k].append(top_k)
                diversity_sums[k] += intra_list_diversity(top_k, self.item_features)
                popularity = {
                    item_id: features.popularity for item_id, features in self.item_features.items()
                }
                novelty_sums[k] += novelty_score(top_k, popularity, self._total_popularity)

        denominator = max(1, evaluated)
        ranking_metrics: dict[int, dict[str, float]] = {}
        coverage: dict[int, float] = {}
        diversity: dict[int, float] = {}
        novelty: dict[int, float] = {}
        for k in ks:
            ranking_metrics[k] = {
                name: round(value / denominator, 4) for name, value in ranking_sums[k].items()
            }
            coverage[k] = round(catalog_coverage(coverage_lists[k], self.catalog_size), 4)
            diversity[k] = round(diversity_sums[k] / denominator, 4)
            novelty[k] = round(novelty_sums[k] / denominator, 4)

        return EvaluationResult(
            variant=variant,
            users_evaluated=evaluated,
            catalog_size=self.catalog_size,
            k_values=ks,
            ranking_metrics=ranking_metrics,
            coverage=coverage,
            diversity=diversity,
            novelty=novelty,
            latency_ms=latency_summary(latencies),
            users_with_hits=users_with_hits,
        )


# ---------------------------------------------------------------------------
# Markdown report
# ---------------------------------------------------------------------------
def _format_ranking_table(result: EvaluationResult) -> list[str]:
    lines = [
        "| K | Precision@K | Recall@K | NDCG@K | MAP@K | HitRate@K | Users Hit | Coverage@K | Diversity@K | Novelty@K (bits) |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for k in result.k_values:
        m = result.ranking_metrics[k]
        lines.append(
            f"| {k} | {m['precision']:.4f} | {m['recall']:.4f} | {m['ndcg']:.4f} | "
            f"{m['map']:.4f} | {m['hit_rate']:.4f} | {result.users_with_hits.get(k, 0)}/{result.users_evaluated} | "
            f"{result.coverage[k]:.4f} | {result.diversity[k]:.4f} | {result.novelty[k]:.4f} |"
        )
    return lines


def _format_latency_table(results: Mapping[str, EvaluationResult]) -> list[str]:
    lines = [
        "| Strategy | Samples | Mean (ms) | P50 (ms) | P95 (ms) | P99 (ms) | Max (ms) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name, result in results.items():
        latency = result.latency_ms
        lines.append(
            f"| {name} | {int(latency.get('count', 0))} | {latency.get('mean_ms', 0):.3f} | "
            f"{latency.get('p50_ms', 0):.3f} | {latency.get('p95_ms', 0):.3f} | "
            f"{latency.get('p99_ms', 0):.3f} | {latency.get('max_ms', 0):.3f} |"
        )
    return lines


def render_markdown_report(
    results: Mapping[str, EvaluationResult],
    *,
    metadata: Mapping[str, Any] | None = None,
    cold_start: EvaluationResult | None = None,
    online_ab: Mapping[str, Any] | None = None,
    baseline_results: Mapping[str, EvaluationResult] | None = None,
    extra_sections: Sequence[str] | None = None,
) -> str:
    """Render a self-contained Markdown evaluation report."""
    metadata = dict(metadata or {})
    lines: list[str] = ["# SkillForge Recommendation System — Evaluation Report", ""]
    lines.append(
        "This report is generated by `scripts/evaluate.py` from a reproducible synthetic "
        "dataset and offline leave-one-out evaluation."
    )
    lines.append("")

    if metadata:
        lines.append("## Run Metadata")
        lines.append("")
        for key, value in metadata.items():
            lines.append(f"- **{key}**: {value}")
        lines.append("")

    lines.extend(
        [
            "## Methodology",
            "",
            "- **Dataset**: seeded SQLite database with learners, skills, learning items, skill mappings and behavioural interactions.",
            "- **Split**: leave-one-out holdout of one strongly positive item per warm user (users need at least 4 positive items). All interactions with the held-out item for that user are removed from training to prevent leakage.",
            "- **Evaluation**: the production `RecommendationEngine` ranks candidates for each user; metrics are averaged across evaluated users.",
            "- **Metrics**: Precision@K, Recall@K, NDCG@K, MAP@K, HitRate@K, catalogue Coverage@K, intra-list Diversity@K (1 − mean pairwise skill/category similarity) and Novelty@K (self-information in bits).",
            "- **Latency**: measured per recommendation call during the offline run (SQLite, in-process, cache bypassed) and includes candidate generation, scoring and response assembly.",
            "",
        ]
    )

    lines.append("## Offline Ranking Quality — A/B Variants")
    lines.append("")
    for name, result in results.items():
        lines.append(f"### {name} variant")
        lines.append("")
        lines.extend(_format_ranking_table(result))
        lines.append("")

    if baseline_results:
        lines.append("## Simple Baselines")
        lines.append("")
        for name, result in baseline_results.items():
            lines.append(f"### {name}")
            lines.append("")
            lines.extend(_format_ranking_table(result))
            lines.append("")

    if cold_start is not None:
        lines.extend(
            [
                "## Cold-Start Evaluation",
                "",
                "New users have no interaction history. The engine only sees onboarding profile fields "
                "(desired skills, preferred categories and experience level) and falls back to content matching, "
                "knowledge-graph expansion and popularity. Ground truth is the same held-out item used above.",
                "",
            ]
        )
        lines.extend(_format_ranking_table(cold_start))
        lines.append("")

    if results:
        lines.append("## Latency During Offline Evaluation")
        lines.append("")
        latency_results = dict(results)
        if cold_start is not None:
            latency_results["cold_start"] = cold_start
        if baseline_results:
            latency_results.update(baseline_results)
        lines.extend(_format_latency_table(latency_results))
        lines.append("")

    if online_ab:
        lines.append("## Online A/B Experiment Summary (Descriptive)")
        lines.append("")
        lines.append("| Variant | Events | Users | Positive Events | Negative Events | Positive Rate | Avg Signal |")
        lines.append("|---|---:|---:|---:|---:|---:|---:|")
        for name, bucket in (online_ab.get("variants") or {}).items():
            lines.append(
                f"| {name} | {bucket.get('events', 0)} | {bucket.get('users', 0)} | "
                f"{bucket.get('positive_events', 0)} | {bucket.get('negative_events', 0)} | "
                f"{bucket.get('positive_rate', 0):.4f} | {bucket.get('avg_signal', 0):.4f} |"
            )
        lines.append("")
        lines.append(f"_{online_ab.get('note', '')}_")
        lines.append("")

    lines.append("## Interpretation")
    lines.append("")
    if "control" in results and "treatment" in results:
        control = results["control"]
        treatment = results["treatment"]
        target_k = 10 if 10 in treatment.k_values else treatment.k_values[-1]
        c = control.ranking_metrics[target_k]
        t = treatment.ranking_metrics[target_k]
        lines.append(
            f"- At K={target_k}, **treatment** vs **control**: NDCG {t['ndcg']:.4f} vs {c['ndcg']:.4f}, "
            f"Recall {t['recall']:.4f} vs {c['recall']:.4f}, MAP {t['map']:.4f} vs {c['map']:.4f}."
        )
        lines.append(
            f"- Diversity@K={target_k}: {treatment.diversity[target_k]:.4f} (treatment) vs "
            f"{control.diversity[target_k]:.4f} (control); coverage: {treatment.coverage[target_k]:.4f} vs {control.coverage[target_k]:.4f}."
        )
        delta_ndcg = t["ndcg"] - c["ndcg"]
        if delta_ndcg > 0:
            lines.append(
                "- The treatment variant (skill knowledge graph + MMR diversity re-ranking) improves ranking quality on this offline split; the online A/B framework should confirm this with real feedback."
            )
        elif abs(delta_ndcg) < 1e-9:
            lines.append(
                "- The two variants tie on offline NDCG; online feedback and diversity/coverage metrics decide the rollout."
            )
        else:
            lines.append(
                "- The baseline remains stronger on offline NDCG for this synthetic split; tune treatment weights or gather more data before rollout."
            )
    lines.append(
        "- Absolute values are modest because this is a compact synthetic catalogue evaluated with a single held-out item per user; relative differences and coverage/diversity trade-offs are the useful signals."
    )
    lines.append(
        "- Cold-start users rely on profile skills and popularity; quality improves once they record feedback and enter the collaborative warm-start path."
    )
    lines.append("")

    if extra_sections:
        for section in extra_sections:
            lines.append(section)
            lines.append("")

    lines.extend(
        [
            "## Limitations & Next Steps",
            "",
            "- Synthetic interactions demonstrate functionality, not real learner behaviour; re-run this report on production logs before major decisions.",
            "- Only one relevant item per user is held out, so Recall/Precision are coarse; k-fold or temporal splits would give tighter confidence intervals.",
            "- The knowledge graph is derived from curated prerequisites and item co-occurrence; a larger ontology and implicit dwell-time signals are natural next steps.",
            "",
            "## Reproduce",
            "",
            "```bash",
            "python scripts/seed_data.py --reset",
            "python scripts/evaluate.py",
            "```",
            "",
        ]
    )
    return "\n".join(lines)
