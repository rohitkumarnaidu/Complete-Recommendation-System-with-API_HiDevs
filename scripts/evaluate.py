#!/usr/bin/env python3
"""Run the offline evaluation and write ``evaluation_report.md``.

The script seeds a fresh in-memory database, performs a leave-one-out holdout,
evaluates the real recommendation engine for both A/B variants, cold-start
profiles and a popularity baseline, then renders a self-contained report.

Usage:
    python scripts/evaluate.py
    python scripts/evaluate.py --output evaluation_report.md --seed 42 \
        --json-output evaluation_metrics.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any

from sqlalchemy import delete

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from data.database import DatabaseManager  # noqa: E402
from data.models import Interaction  # noqa: E402
from data.repositories import Repositories  # noqa: E402
from engine.evaluator import (  # noqa: E402
    EvaluationResult,
    Evaluator,
    build_leave_one_out_split,
    render_markdown_report,
)
from engine.orchestrator import RecommendationEngine  # noqa: E402
from scripts.seed_data import seed_database  # noqa: E402

DEFAULT_METRICS_PATH = PROJECT_ROOT / "evaluation_metrics.json"


def build_api_summary(
    summary: dict[str, Any],
    *,
    source: str = "evaluation_metrics.json",
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Convert a raw evaluation summary into the compact API payload."""
    variants = summary.get("variants") or {}
    baseline = (summary.get("baseline") or {}).get("ranking") or {}
    cold_start = (summary.get("cold_start") or {}).get("ranking") or {}

    def _variant_payload(data: dict[str, Any]) -> dict[str, Any]:
        ranking = data.get("ranking") or {}
        k5 = ranking.get("5") or {}
        return {
            "precision_at_5": round(float(k5.get("precision", 0.0)), 4),
            "recall_at_5": round(float(k5.get("recall", 0.0)), 4),
            "ndcg_at_5": round(float(k5.get("ndcg", 0.0)), 4),
            "ranking": ranking,
            "coverage": data.get("coverage") or {},
            "diversity": data.get("diversity") or {},
            "novelty": data.get("novelty") or {},
            "latency_ms": data.get("latency_ms") or {},
        }

    payload_variants: dict[str, Any] = {}
    for name in ("control", "treatment"):
        payload_variants[name] = _variant_payload(variants.get(name) or {})
    payload_variants["popularity_baseline"] = _variant_payload({"ranking": baseline})
    cold_start_extra = {
        key: (summary.get("cold_start") or {}).get(key)
        for key in ("coverage", "diversity", "latency_ms")
    }
    payload_variants["cold_start"] = _variant_payload(
        {"ranking": cold_start, **cold_start_extra}
    )
    treatment = payload_variants["treatment"]
    evaluation_meta = summary.get("evaluation") if isinstance(summary.get("evaluation"), dict) else {}
    return {
        "available": True,
        "source": source,
        "generated_at": generated_at or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "seed": int(evaluation_meta.get("seed", 42)),
        "users_evaluated": int(summary.get("users_evaluated", 0)),
        "k": 5,
        "primary_variant": "treatment",
        "precision_at_5": treatment["precision_at_5"],
        "recall_at_5": treatment["recall_at_5"],
        "ndcg_at_5": treatment["ndcg_at_5"],
        "variants": payload_variants,
        "operational": summary.get("operational") or {},
        "methodology": (
            "Deterministic leave-one-out holdout (seed 42): one strongly positive "
            "item per learner is held out, training events for that pair are removed, "
            "and each ranker recommends against the active catalogue."
        ),
    }


def load_evaluation_metrics(path: str | Path | None = None) -> dict[str, Any] | None:
    """Load the committed/generated evaluation artifact, or return ``None``."""
    metrics_path = Path(path) if path is not None else DEFAULT_METRICS_PATH
    try:
        raw = json.loads(metrics_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict) or not isinstance(raw.get("variants"), dict):
        return None
    treatment = raw["variants"].get("treatment")
    if not isinstance(treatment, dict):
        return None
    ranking = treatment.get("ranking")
    if not isinstance(ranking, dict) or not isinstance(ranking.get("5"), dict):
        return None
    try:
        generated_at = raw.get("generated_at")
        if not generated_at:
            generated_at = time.strftime(
                "%Y-%m-%dT%H:%M:%SZ", time.gmtime(metrics_path.stat().st_mtime)
            )
        return build_api_summary(
            raw,
            source="evaluation_metrics.json",
            generated_at=str(generated_at),
        )
    except (TypeError, ValueError):
        return None


def _popularity_recommender(repos: Repositories, item_features: dict[int, Any]):
    """Return a popularity baseline callable that excludes seen items."""
    ordered_items = [
        features.item_id
        for features in sorted(
            item_features.values(),
            key=lambda item: (-(0.75 * item.popularity + 0.25 * item.rating / 5.0), item.item_id),
        )
    ]
    seen_by_user: dict[int, set[int]] = {}
    for event in repos.interactions.all():
        seen_by_user.setdefault(event.user_id, set()).add(event.item_id)

    def recommend(user_id: int, k: int) -> list[int]:
        seen = seen_by_user.get(user_id, set())
        return [item_id for item_id in ordered_items if item_id not in seen][:k]

    return recommend


def run_evaluation(seed: int = 42) -> tuple[str, dict[str, Any]]:
    db = DatabaseManager("sqlite://")
    seed_summary = seed_database(db, reset=True, seed=seed)

    # Read full interactions and construct the holdout split.
    with db.read_session() as session:
        all_events = Repositories(session).interactions.all()
    split = build_leave_one_out_split(all_events, min_positive_items=4, seed=seed)
    if not split.ground_truth:
        raise RuntimeError("Holdout split is empty; increase dataset interactions or lower min_positive_items")

    total_interactions = len(all_events)

    # Remove held-out interactions from the training database. User profiles
    # remain available for cold-start evaluation.
    with db.session_scope() as session:
        if split.holdout_interaction_ids:
            session.execute(
                delete(Interaction).where(Interaction.id.in_(sorted(split.holdout_interaction_ids)))
            )

    engine = RecommendationEngine(db, cache_ttl=300)
    with db.read_session() as session:
        repos = Repositories(session)
        snapshot = engine._load_snapshot(repos)  # noqa: SLF001 - shared snapshot builder
        active_features = {
            item_id: features for item_id, features in snapshot.item_features.items() if features.is_active
        }
        popularity_recommend = _popularity_recommender(repos, active_features)
        profiles: dict[int, dict[str, Any]] = {}
        for user_id in split.ground_truth:
            user = repos.users.require(user_id)
            profiles[user_id] = {
                "desired_skills": list(user.desired_skills or []),
                "preferred_categories": list(user.preferred_categories or []),
                "experience_level": user.experience_level,
            }
        train_interactions = repos.interactions.count()
        online_ab = engine.get_experiment_results()

    evaluator = Evaluator(active_features, catalog_size=snapshot.active_catalog_size)
    k_values = (5, 10)

    results: dict[str, EvaluationResult] = {}
    for variant in ("control", "treatment"):
        def recommend(user_id: int, k: int, forced_variant: str = variant) -> list[int]:
            response = engine.get_recommendations(
                user_id, k=k, variant=forced_variant, use_cache=False
            )
            return [item["item_id"] for item in response["recommendations"]]

        results[variant] = evaluator.evaluate(
            recommend,
            split.ground_truth,
            variant=variant,
            k_values=k_values,
        )

    baseline_results: dict[str, EvaluationResult] = {
        "popularity_baseline": evaluator.evaluate(
            popularity_recommend,
            split.ground_truth,
            variant="popularity_baseline",
            k_values=k_values,
        )
    }

    def cold_start_recommend(user_id: int, k: int) -> list[int]:
        response = engine.get_recommendations(
            None,
            k=k,
            variant="treatment",
            profile=profiles[user_id],
            use_cache=False,
        )
        return [item["item_id"] for item in response["recommendations"]]

    cold_start_result = evaluator.evaluate(
        cold_start_recommend,
        split.ground_truth,
        variant="cold_start_profile",
        k_values=k_values,
    )

    # ------------------------------------------------------------- checks
    def measure_ms(fn, repeats: int = 15) -> float:
        samples: list[float] = []
        for _ in range(repeats):
            started = time.perf_counter()
            fn()
            samples.append((time.perf_counter() - started) * 1000.0)
        return statistics.median(samples)

    warm_user_id = next(iter(sorted(split.ground_truth)))
    engine.get_recommendations(warm_user_id, k=5, variant="treatment", use_cache=True)
    cached_median = measure_ms(
        lambda: engine.get_recommendations(warm_user_id, k=5, variant="treatment", use_cache=True),
        repeats=30,
    )
    uncached_median = measure_ms(
        lambda: engine.get_recommendations(warm_user_id, k=5, variant="treatment", use_cache=False),
        repeats=10,
    )
    cache_stats = engine.cache.stats()
    cold_uncached_median = measure_ms(
        lambda: engine.get_recommendations(
            None,
            k=5,
            profile={"desired_skills": ["machine-learning", "python"]},
            use_cache=False,
        ),
        repeats=10,
    )

    # Real-time personalization check: dislike the current top item and verify
    # it disappears from the next uncached recommendation list.
    realtime_before = engine.get_recommendations(
        warm_user_id, k=5, variant="treatment", use_cache=True
    )
    before_ids = [item["item_id"] for item in realtime_before["recommendations"]]
    target_id = before_ids[0]
    feedback = engine.record_feedback(
        user_id=warm_user_id,
        item_id=target_id,
        interaction_type="dislike",
        variant="treatment",
        context={"source": "evaluation_check"},
    )
    realtime_after = engine.get_recommendations(
        warm_user_id, k=5, variant="treatment", use_cache=True
    )
    after_ids = [item["item_id"] for item in realtime_after["recommendations"]]
    cache_after_feedback = engine.cache.stats()
    graph_stats = engine.get_knowledge_graph()["stats"]

    metadata = {
        "Generated at (UTC)": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()),
        "Random seed": seed,
        "Dataset": (
            f"{seed_summary['users']} learners ({seed_summary['cold_start_users']} cold-start), "
            f"{seed_summary['items']} active learning items, {seed_summary['skills']} skills, "
            f"{seed_summary['item_skills']} item-skill links, {total_interactions} interactions"
        ),
        "Training interactions": train_interactions,
        "Held-out interactions": len(split.holdout_interaction_ids),
        "Users evaluated (leave-one-out)": split.user_count,
        "Held-out definition": "one randomly selected strongly positive item per user; all events for that user-item pair removed from training",
        "Variants": "control = legacy popularity ranker; treatment = full hybrid personalization + skill knowledge graph + MMR diversity",
    }

    operational = [
        "## Online Behaviour & Operational Checks",
        "",
        "| Check | Result |",
        "|---|---|",
        f"| In-memory cache latency (median, 30 calls) | {cached_median:.4f} ms |",
        f"| Uncached pipeline latency (median, 10 calls) | {uncached_median:.3f} ms |",
        f"| Cold-start profile latency (median, 10 calls) | {cold_uncached_median:.3f} ms |",
        f"| Cache stats after checks | hits={cache_after_feedback['hits']}, misses={cache_after_feedback['misses']}, hit_rate={cache_after_feedback['hit_rate']:.2%}, size={cache_after_feedback['size']} |",
        f"| Real-time feedback check (user {warm_user_id}) | disliked item {target_id}; before={before_ids}; after={after_ids}; removed={target_id not in after_ids}; profile_updated={feedback['profile_updated']}; invalidated={feedback['cache_entries_invalidated']} cache entries |",
        f"| Knowledge graph | {graph_stats['node_count']} skill nodes, {graph_stats['edge_count']} weighted edges (prerequisites + co-occurrence) |",
        f"| A/B assignment | deterministic SHA-256; {online_ab['variants']['control']['users']} control users / {online_ab['variants']['treatment']['users']} treatment users in seeded feedback |",
        f"| Cache stats before real-time check | hits={cache_stats['hits']}, misses={cache_stats['misses']}, size={cache_stats['size']} |",
        "",
    ]

    report = render_markdown_report(
        results,
        metadata=metadata,
        cold_start=cold_start_result,
        online_ab=online_ab,
        baseline_results=baseline_results,
        extra_sections=["\n".join(operational)],
    )

    summary: dict[str, Any] = {
        "evaluation": {"seed": seed},
        "seed_summary": seed_summary,
        "users_evaluated": split.user_count,
        "variants": {
            name: {
                "ranking": {str(k): values for k, values in result.ranking_metrics.items()},
                "coverage": {str(k): v for k, v in result.coverage.items()},
                "diversity": {str(k): v for k, v in result.diversity.items()},
                "novelty": {str(k): v for k, v in result.novelty.items()},
                "latency_ms": result.latency_ms,
            }
            for name, result in results.items()
        },
        "baseline": {
            "ranking": {str(k): values for k, values in baseline_results["popularity_baseline"].ranking_metrics.items()},
            "coverage": {str(k): v for k, v in baseline_results["popularity_baseline"].coverage.items()},
        },
        "cold_start": {
            "ranking": {str(k): values for k, values in cold_start_result.ranking_metrics.items()},
            "coverage": {str(k): v for k, v in cold_start_result.coverage.items()},
            "diversity": {str(k): v for k, v in cold_start_result.diversity.items()},
            "latency_ms": cold_start_result.latency_ms,
        },
        "operational": {
            "cached_latency_ms": round(cached_median, 4),
            "uncached_latency_ms": round(uncached_median, 3),
            "realtime_removed": target_id not in after_ids,
            "cache_stats_before": cache_stats,
            "cache_stats_after": cache_after_feedback,
        },
    }
    db.dispose()
    return report, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate SkillForge and generate the report")
    parser.add_argument("--output", default=str(PROJECT_ROOT / "evaluation_report.md"))
    parser.add_argument("--json-output", default=None, help="Optional path for raw metrics JSON")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)

    report, summary = run_evaluation(seed=args.seed)
    output_path = Path(args.output)
    output_path.write_text(report, encoding="utf-8")
    if args.json_output:
        Path(args.json_output).write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(f"Evaluation report written to {output_path}")
    print(f"Users evaluated: {summary['users_evaluated']}")
    for k in ("5", "10"):
        print(f"  K={k}:")
        for name, payload in summary["variants"].items():
            metrics = payload["ranking"].get(k, {})
            print(
                f"    {name}: Precision@{k}={metrics.get('precision', 0):.4f} "
                f"Recall@{k}={metrics.get('recall', 0):.4f} "
                f"NDCG@{k}={metrics.get('ndcg', 0):.4f} "
                f"Coverage@{k}={payload['coverage'].get(k, 0):.4f} "
                f"Diversity@{k}={payload['diversity'].get(k, 0):.4f}"
            )
        baseline = summary["baseline"]["ranking"].get(k, {})
        print(
            f"    popularity_baseline: Precision@{k}={baseline.get('precision', 0):.4f} "
            f"Recall@{k}={baseline.get('recall', 0):.4f} "
            f"NDCG@{k}={baseline.get('ndcg', 0):.4f}"
        )
        cold = summary["cold_start"]["ranking"].get(k, {})
        print(
            f"    cold_start: Precision@{k}={cold.get('precision', 0):.4f} "
            f"Recall@{k}={cold.get('recall', 0):.4f} NDCG@{k}={cold.get('ndcg', 0):.4f}"
        )
    print(
        f"  latency: cached={summary['operational']['cached_latency_ms']} ms, "
        f"uncached={summary['operational']['uncached_latency_ms']} ms"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
