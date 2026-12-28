"""Engine tests: components, orchestrator, cold start, feedback and evaluation."""

from __future__ import annotations

import math
import time
from types import SimpleNamespace

import pytest

from data.repositories import ConflictError, NotFoundError, Repositories
from engine.ab_testing import ABTestManager, CONTROL, TREATMENT, VARIANTS, VariantConfig
from engine.cache import TTLCache
from engine.candidate_gen import Candidate, CandidateGenerator, ItemFeatures
from engine.evaluator import (
    Evaluator,
    average_precision_at_k,
    build_leave_one_out_split,
    catalog_coverage,
    hit_rate_at_k,
    intra_list_diversity,
    latency_summary,
    ndcg_at_k,
    novelty_score,
    percentile,
    precision_at_k,
    recall_at_k,
    render_markdown_report,
)
from engine.knowledge_graph import KnowledgeGraph, SkillNode
from engine.orchestrator import RecommendationEngine
from engine.scorer import Scorer, difficulty_fit
from engine.similarity import (
    SimilarityEngine,
    build_positive_matrix,
    cosine_similarity,
)


# ===========================================================================
# Similarity
# ===========================================================================
def test_cosine_similarity_and_positive_matrix():
    assert cosine_similarity({}, {1: 1.0}) == 0.0
    assert cosine_similarity({1: 1.0}, {2: 1.0}) == 0.0
    assert cosine_similarity({1: 1.0}, {1: 1.0}) == pytest.approx(1.0)
    assert cosine_similarity({1: 1.0, 2: 1.0}, {1: 1.0}) == pytest.approx(1 / math.sqrt(2))
    assert cosine_similarity({1: 0.0}, {1: 1.0}) == 0.0
    # Negative vectors are clamped to zero.
    assert cosine_similarity({1: -1.0}, {1: 1.0}) == 0.0

    matrix = build_positive_matrix(
        [(1, 10, 1.0), (1, 10, 0.5), (1, 11, -2.0), (2, 10, 1.0), (3, 12, -1.0)],
        max_weight=1.2,
    )
    assert matrix == {1: {10: 1.2}, 2: {10: 1.0}}
    assert build_positive_matrix([]) == {}


def test_similarity_engine_neighbours_and_items():
    vectors = {
        1: {1: 1.0},
        2: {1: 0.8, 2: 0.2},
        3: {3: 1.0},
        4: {1: 0.5},
    }
    matrix = {
        1: {1: 2.0, 2: 1.0},
        2: {2: 2.0, 3: 1.0},
        3: {1: 1.0, 3: 1.0, 4: 0.5},
        4: {4: 1.0},
    }
    sim = SimilarityEngine(vectors, matrix)
    assert sim.content_similarity(1, 2) > 0
    assert sim.content_similarity(1, 3) == 0.0
    assert sim.content_similarity(1, 1) == 0.0
    assert sim.collab_item_similarity(1, 2) > 0
    assert sim.collab_item_similarity(1, 1) == 0.0
    assert sim.item_similarity(1, 2) > 0
    assert sim.item_similarity(1, 3) > 0  # content-only path with confidence discount demonstrates fallback
    assert sim.item_similarity(9, 10) == 0.0

    items = sim.similar_items(1, k=2, exclude_item_ids={4})
    assert len(items) <= 2
    assert all(item_id not in {1, 4} for item_id, _ in items)
    assert items == sorted(items, key=lambda pair: (-pair[1], pair[0]))
    assert sim.similar_items(999, k=5) == []

    users = sim.similar_users(1, k=5)
    assert [uid for uid, _ in users] and 1 not in [uid for uid, _ in users]
    assert sim.similar_users(999, k=5) == []
    assert 2 not in [uid for uid, _ in sim.similar_users(1, k=5, exclude_user_ids={2})]
    assert len(sim.similar_users(1, k=1)) == 1

    neighbour_scores = sim.neighbour_item_scores(1)
    assert neighbour_scores  # neighbours engaged with items unseen by user 1
    assert sim.neighbour_weight(1) > 0
    assert sim.neighbour_item_scores(999) == {}
    assert sim.neighbour_weight(999) == 0.0

    # Refit with an empty matrix still exposes content similarity.
    sim.fit(vectors, {})
    assert sim.similar_users(1) == []
    assert sim.similar_items(1, k=3)


# ===========================================================================
# Knowledge graph
# ===========================================================================
def test_knowledge_graph_structure_traversal_and_export():
    nodes = [
        SkillNode(1, "Python", "python", "Programming"),
        SkillNode(2, "Machine Learning", "machine-learning", "AI & ML", prerequisites=("python",)),
        SkillNode(3, "Deep Learning", "deep-learning", "AI & ML", prerequisites=("machine-learning", "unknown")),
        SkillNode(4, "SQL", "sql", "Data", prerequisites=("python",)),
    ]
    graph = KnowledgeGraph(nodes)
    assert len(graph) == 4
    assert graph.prerequisites[2] == {1}
    assert graph.neighbors(2)[1] == pytest.approx(0.9)
    assert graph.learning_path(3) == [1, 2, 3]
    assert graph.learning_path(999) == []

    graph.add_cooccurrence({10: {2: 1.0, 4: 0.8}, 11: {2: 0.9, 3: 0.9}})
    related = graph.related_skills(2, depth=2, decay=0.5)
    assert related and 1 in related and 3 in related
    assert 2 not in related
    assert graph.related_skills(999) == {}

    expanded = graph.expand_affinity({2: 1.0})
    assert expanded[2] == 1.0
    assert expanded[1] <= 0.6
    assert all(value <= 0.6 for sid, value in expanded.items() if sid != 2)
    assert graph.expand_affinity({}) == {}
    assert graph.expand_affinity({999: 1.0}) == {999: 1.0}

    exported = graph.to_dict()
    assert exported["stats"]["node_count"] == 4
    assert exported["stats"]["edge_count"] == len(exported["edges"])
    assert any(edge["relation"] == "prerequisite" for edge in exported["edges"])
    assert any(edge["relation"] == "related" for edge in exported["edges"])
    assert graph.skill_names([1, 2, 999]) == ["Python", "Machine Learning"]

    # Cycles must not break prerequisite traversal.
    cyclic = KnowledgeGraph(
        [
            SkillNode(1, "A", "a", "X", prerequisites=("b",)),
            SkillNode(2, "B", "b", "X", prerequisites=("a",)),
        ]
    )
    path = cyclic.learning_path(1)
    assert set(path) == {1, 2}

    empty = KnowledgeGraph([])
    assert len(empty) == 0
    assert empty.to_dict()["edges"] == []


# ===========================================================================
# Candidate generation
# ===========================================================================
def _candidate_fixture():
    nodes = [
        SkillNode(1, "Python", "python", "Programming"),
        SkillNode(2, "Machine Learning", "machine-learning", "AI & ML", prerequisites=("python",)),
        SkillNode(3, "Deep Learning", "deep-learning", "AI & ML", prerequisites=("machine-learning",)),
    ]
    graph = KnowledgeGraph(nodes).add_cooccurrence({10: {1: 1.0}, 13: {1: 0.8, 2: 0.6}})
    features = {
        10: ItemFeatures(10, "Python Basics", "Programming", "beginner", rating=4.7, rating_count=500, popularity=0.9, skills={1: 1.0}, age_days=10),
        11: ItemFeatures(11, "ML Foundations", "AI & ML", "intermediate", rating=4.6, rating_count=300, popularity=0.7, skills={2: 1.0}, age_days=20),
        12: ItemFeatures(12, "Deep Learning", "AI & ML", "advanced", rating=4.4, rating_count=100, popularity=0.4, skills={3: 1.0}, age_days=30),
        13: ItemFeatures(13, "Python for ML", "AI & ML", "intermediate", rating=4.8, rating_count=400, popularity=0.75, skills={1: 0.5, 2: 0.5}, age_days=15),
        14: ItemFeatures(14, "General Guide", "Web", "beginner", rating=3.8, rating_count=10, popularity=0.1, skills={}, age_days=400),
        15: ItemFeatures(15, "Archived", "Web", "beginner", popularity=1.0, is_active=False, skills={1: 1.0}),
    }
    matrix = {
        1: {10: 5.0},
        2: {10: 2.0, 11: 2.5},
        3: {13: 2.0, 14: 1.0},
        4: {12: 1.0},
    }
    vectors = {item_id: features[item_id].skills for item_id in features}
    similarity = SimilarityEngine(vectors, matrix)
    return features, matrix, similarity, graph


def test_candidate_generator_recall_channels():
    features, matrix, similarity, graph = _candidate_fixture()
    generator = CandidateGenerator(similarity, graph)
    candidates = generator.generate(
        user_id=1,
        user_item_matrix=matrix,
        item_features=features,
        user_skill_affinity={1: 1.0},
        exclude_item_ids={10},
        limit=10,
        popular_k=3,
    )
    by_id = {candidate.item_id: candidate for candidate in candidates}
    assert 10 not in by_id and 15 not in by_id
    assert "content" in by_id[13].source_scores
    assert "knowledge_graph" in by_id[11].source_scores
    assert "knowledge_graph" in by_id[12].source_scores  # 2 hops
    assert "collaborative" in by_id[11].source_scores
    assert "item_similarity" in by_id[13].source_scores
    assert "popularity" in by_id[11].source_scores
    assert candidates[0].strength() >= 0.0
    assert all(0.0 < score <= 1.0 for c in candidates for score in c.source_scores.values())

    # Deterministic repeated runs.
    again = generator.generate(
        user_id=1,
        user_item_matrix=matrix,
        item_features=features,
        user_skill_affinity={1: 1.0},
        exclude_item_ids={10},
        limit=10,
        popular_k=3,
    )
    assert [(c.item_id, c.source_scores) for c in candidates] == [(c.item_id, c.source_scores) for c in again]

    # Cold start: no affinity, no history -> popularity + exploration only.
    cold = generator.generate(
        user_id=None,
        user_item_matrix=matrix,
        item_features=features,
        user_skill_affinity={},
        exclude_item_ids=set(),
        limit=10,
        popular_k=3,
    )
    cold_ids = {c.item_id for c in cold}
    assert 15 not in cold_ids and {10, 11, 13}.issubset(cold_ids)
    assert "popularity" in {c.item_id: c for c in cold}[10].source_scores
    assert any("exploration" in c.source_scores for c in cold)

    # Limit, exclusions and empty cases.
    limited = generator.generate(
        user_id=1,
        user_item_matrix=matrix,
        item_features=features,
        user_skill_affinity={1: 1.0},
        limit=2,
        allow_exploration=False,
    )
    assert len(limited) <= 2
    assert generator.generate(
        user_id=None, user_item_matrix={}, item_features=features, user_skill_affinity={},
        exclude_item_ids=set(features),
    ) == []
    assert CandidateGenerator.popularity_score(features[10]) > CandidateGenerator.popularity_score(features[14])


# ===========================================================================
# Scorer
# ===========================================================================
def _scorer_fixture():
    features = {
        1: ItemFeatures(1, "Python Basics", "Programming", "beginner", rating=4.6, rating_count=200, popularity=0.6, skills={1: 1.0}, age_days=30),
        2: ItemFeatures(2, "ML Foundations", "AI & ML", "intermediate", rating=4.4, rating_count=150, popularity=0.8, skills={2: 1.0}, age_days=60),
        3: ItemFeatures(3, "Python for ML", "AI & ML", "intermediate", rating=4.8, rating_count=400, popularity=0.7, skills={1: 0.6, 2: 0.6}, age_days=20),
        4: ItemFeatures(4, "Advanced DL", "AI & ML", "advanced", rating=4.2, rating_count=30, popularity=0.3, skills={2: 0.5}, age_days=900),
    }
    candidates = [
        Candidate(1, {"content": 1.0, "collaborative": 1.0, "item_similarity": 1.0, "knowledge_graph": 1.0}),
        Candidate(2, {"popularity": 1.0}),
        Candidate(3, {"content": 0.8, "collaborative": 0.5}),
        Candidate(4, {"popularity": 0.3}),
    ]
    return features, candidates


def test_difficulty_fit():
    assert difficulty_fit("beginner", "beginner") == 1.0
    assert difficulty_fit("beginner", "intermediate") == 0.80
    assert difficulty_fit("beginner", "advanced") == 0.25
    assert difficulty_fit("intermediate", "beginner") == 0.65
    assert difficulty_fit("advanced", "beginner") == 0.35
    assert difficulty_fit("advanced", "intermediate") == 0.65
    assert difficulty_fit("advanced", "advanced") == 1.0
    assert difficulty_fit("weird", "weird") == 1.0


def test_scorer_variants_penalties_reasons_and_mmr():
    features, candidates = _scorer_fixture()
    scorer = Scorer()
    skill_names = {1: "Python", 2: "Machine Learning"}

    treatment = scorer.score_candidates(
        candidates,
        item_features=features,
        user_skill_affinity={1: 0.9, 2: 0.7},
        experience_level="beginner",
        preferred_categories=["Programming"],
        skill_names=skill_names,
        variant=TREATMENT,
    )
    assert [item.item_id for item in treatment][0] == 1
    assert all(0.0 <= item.score <= 1.0 for item in treatment)
    assert treatment == sorted(treatment, key=lambda item: (-item.score, item.item_id))
    top = treatment[0]
    assert top.matched_skills == ["Python"]
    assert top.reasons and "Python" in top.reasons[0]
    assert top.component_scores["knowledge_graph"] > 0
    popularity_only = next(item for item in treatment if item.item_id == 2)
    assert popularity_only.component_scores["content"] == 0.0
    assert all(item.reasons for item in treatment)

    control = scorer.score_candidates(
        candidates,
        item_features=features,
        user_skill_affinity={1: 0.9, 2: 0.7},
        experience_level="beginner",
        preferred_categories=["Programming"],
        skill_names=skill_names,
        variant=CONTROL,
    )
    # Control is the popularity legacy ranker: KG/collab/content weights are zero.
    assert control[0].item_id == 2
    assert all(item.component_scores["knowledge_graph"] == 0.0 for item in control)
    assert next(item for item in control if item.item_id == 1).component_scores["collaborative"] == 0.0

    penalised = scorer.score_candidates(
        candidates,
        item_features=features,
        user_skill_affinity={1: 0.9, 2: 0.7},
        negative_skill_ids={1},
        disliked_item_ids={1},
        variant=TREATMENT,
    )
    before = next(item for item in treatment if item.item_id == 1).score
    after = next(item for item in penalised if item.item_id == 1).score
    assert after < before

    limited = scorer.score_candidates(
        candidates, item_features=features, user_skill_affinity={1: 0.9}, variant=TREATMENT, limit=2
    )
    assert len(limited) == 2
    assert scorer.score_candidates([], item_features=features, user_skill_affinity={}) == []
    assert scorer.score_candidates([Candidate(99)], item_features=features, user_skill_affinity={}) == []
    with pytest.raises(ValueError):
        scorer.score_candidates(candidates, item_features=features, user_skill_affinity={}, variant="unknown")

    # No preferred categories / no matched skills still produce fallback reasons.
    plain = scorer.score_candidates(
        [Candidate(2, {"popularity": 1.0})],
        item_features=features,
        user_skill_affinity={},
        preferred_categories=[],
        variant=TREATMENT,
    )
    assert plain[0].reasons
    assert plain[0].matched_skills == []

    # Direct MMR reranking: a diverse item should overtake a near-duplicate.
    from engine.scorer import ScoredItem

    scored = [
        ScoredItem(1, 0.9),
        ScoredItem(3, 0.88),
        ScoredItem(4, 0.60),
    ]
    reranked = scorer._mmr_rerank(scored, item_features=features, lambda_=0.5, limit=2)
    assert [item.item_id for item in reranked] == [1, 4]
    assert scorer._mmr_rerank([scored[0]], item_features=features, lambda_=0.5, limit=None)[0].item_id == 1
    assert scorer._item_distance_features(features[1], features[2]) == 0.0


# ===========================================================================
# Cache & A/B testing
# ===========================================================================
def test_ttl_cache_operations():
    with pytest.raises(ValueError):
        TTLCache(maxsize=0)
    with pytest.raises(ValueError):
        TTLCache(default_ttl=-1)

    cache = TTLCache(maxsize=2, default_ttl=10)
    cache.set("a", {"x": [1]})
    returned = cache.get("a")
    returned["x"].append(2)
    assert cache.get("a") == {"x": [1]}  # deep copy protects stored value
    assert cache.get("missing", "fallback") == "fallback"

    cache.set("b", 2)
    cache.set("c", 3)  # evicts LRU "a"
    assert cache.get("a") is None
    stats = cache.stats()
    assert stats["size"] == 2
    assert stats["evictions"] == 1
    assert stats["hits"] >= 2 and stats["misses"] >= 2

    prefix_cache = TTLCache(maxsize=8, default_ttl=10)
    prefix_cache.set("user:1:a", 1)
    prefix_cache.set("user:1:b", 2)
    prefix_cache.set("user:2:a", 3)
    assert prefix_cache.invalidate_prefix("user:1:") == 2
    assert prefix_cache.get("user:2:a") == 3
    assert prefix_cache.delete("user:2:a") is True
    assert prefix_cache.delete("user:2:a") is False

    cache.set("short", "value", ttl=0.02)
    time.sleep(0.04)
    assert cache.get("short") is None
    assert cache.stats()["expirations"] >= 1
    cache.clear()
    assert cache.stats()["size"] == 0


def test_ab_testing_assignment_and_summary():
    manager = ABTestManager()
    assert manager.assign(123) == manager.assign(123)
    assignments = [manager.assign(index) for index in range(1000)]
    treatment_share = assignments.count(TREATMENT) / len(assignments)
    assert 0.44 <= treatment_share <= 0.56
    assert manager.config(TREATMENT).use_knowledge_graph is True
    assert sum(manager.config(CONTROL).normalized_weights().values()) == pytest.approx(1.0)
    assert sum(manager.config(TREATMENT).normalized_weights().values()) == pytest.approx(1.0)
    with pytest.raises(ValueError):
        manager.config("missing")

    assert ABTestManager(treatment_share=0.0).assign(1) == CONTROL
    assert ABTestManager(treatment_share=1.0).assign(1) == TREATMENT
    custom = {CONTROL: VariantConfig(CONTROL, "d", {"popularity": 1.0})}
    assert ABTestManager(variants=custom, treatment_share=1.0).assign(1) == CONTROL
    assert VariantConfig("x", "d", {"a": 0.0}).normalized_weights() == {"a": 0.0}

    events = [
        SimpleNamespace(variant="control", weight=1.0, user_id=1, item_id=1, interaction_type="like"),
        SimpleNamespace(variant="control", weight=-1.5, user_id=1, item_id=2, interaction_type="dislike"),
        SimpleNamespace(variant="treatment", weight=2.0, user_id=2, item_id=1, interaction_type="complete"),
        SimpleNamespace(variant="treatment", weight=0.0, user_id=2, item_id=3, interaction_type="rate"),
        SimpleNamespace(variant=None, weight=1.0, user_id=3, item_id=1, interaction_type="like"),
    ]
    summary = manager.summarize(events)
    assert summary["unassigned_events"] == 1
    assert summary["variants"]["control"]["events"] == 2
    assert summary["variants"]["control"]["positive_rate"] == 0.5
    assert summary["variants"]["control"]["negative_events"] == 1
    assert summary["variants"]["treatment"]["positive_rate"] == 0.5
    assert summary["variants"]["treatment"]["neutral_events"] == 1
    assert summary["variants"]["treatment"]["users"] == 1
    assert summary["leader_by_positive_rate"] in {"control", "treatment"}
    empty_summary = manager.summarize([])
    assert empty_summary["leader_by_positive_rate"] is None


# ===========================================================================
# Evaluator metrics
# ===========================================================================
def test_ranking_metrics_known_values():
    relevant = {2, 4}
    recs = [1, 2, 3, 4, 5]
    assert precision_at_k(recs, relevant, 5) == pytest.approx(2 / 5)
    assert precision_at_k(recs, relevant, 0) == 0.0
    assert recall_at_k(recs, relevant, 4) == pytest.approx(1.0)
    assert recall_at_k(recs, set(), 4) == 0.0
    assert hit_rate_at_k(recs, relevant, 2) == 1.0
    assert hit_rate_at_k([9], relevant, 5) == 0.0
    expected_dcg = 1 / math.log2(3) + 1 / math.log2(5)
    expected_idcg = 1 + 1 / math.log2(3)
    assert ndcg_at_k(recs, relevant, 5) == pytest.approx(expected_dcg / expected_idcg)
    assert ndcg_at_k(recs, set(), 5) == 0.0
    assert average_precision_at_k([1, 2, 4], relevant, 5) == pytest.approx((1 / 2 + 2 / 3) / 2)
    assert average_precision_at_k([1, 2], set(), 5) == 0.0
    # Duplicate recommendations are deduplicated.
    assert precision_at_k([2, 2, 2], relevant, 3) == pytest.approx(1 / 3)
    assert catalog_coverage([[1, 2], [2, 3]], 4) == 0.75
    assert catalog_coverage([[1]], 0) == 0.0


def test_diversity_novelty_and_latency_helpers():
    features = {
        1: ItemFeatures(1, "A", "Data", "beginner", popularity=0.9, skills={1: 1.0}),
        2: ItemFeatures(2, "B", "Data", "beginner", popularity=0.9, skills={1: 0.9}),
        3: ItemFeatures(3, "C", "Web", "beginner", popularity=0.1, skills={2: 1.0}),
    }
    assert intra_list_diversity([1], features) == 0.0
    same = intra_list_diversity([1, 2], features)
    different = intra_list_diversity([1, 3], features)
    assert 0.0 <= same < different <= 1.0
    popularity = {1: 0.9, 2: 0.9, 3: 0.1}
    assert novelty_score([3], popularity) > novelty_score([1], popularity)
    assert novelty_score([], popularity) == 0.0
    assert percentile([], 0.5) == 0.0
    assert percentile([10.0], 0.95) == 10.0
    assert percentile([1, 2, 3, 4], 0.5) == pytest.approx(2.5)
    summary = latency_summary([4.0, 1.0, 3.0, 2.0])
    assert summary["mean_ms"] == 2.5
    assert summary["p50_ms"] == 2.5
    assert summary["p95_ms"] > 3.0
    assert summary["max_ms"] == 4.0
    assert latency_summary([])["count"] == 0.0


def test_holdout_split_and_evaluator_report():
    events = []
    event_id = 1
    for user_id in (1, 2):
        for item_id in range(1, 6):
            events.append(SimpleNamespace(id=event_id, user_id=user_id, item_id=item_id, weight=1.0))
            event_id += 1
        events.append(SimpleNamespace(id=event_id, user_id=user_id, item_id=1, weight=2.0))
        event_id += 1
    events.append(SimpleNamespace(id=99, user_id=3, item_id=1, weight=1.0))
    split = build_leave_one_out_split(events, min_positive_items=4, seed=42)
    assert set(split.ground_truth) == {1, 2}
    assert split.user_count == 2
    for user_id, held_items in split.ground_truth.items():
        held_item = next(iter(held_items))
        held_event_ids = {
            event.id
            for event in events
            if event.user_id == user_id and event.item_id == held_item
        }
        assert held_event_ids <= split.holdout_interaction_ids
    assert 99 not in split.holdout_interaction_ids

    features = {
        item_id: ItemFeatures(item_id, f"Item {item_id}", "Data" if item_id % 2 else "Web", "beginner", popularity=0.1 * item_id, skills={item_id % 3: 1.0})
        for item_id in range(1, 7)
    }
    evaluator = Evaluator(features, catalog_size=6)
    calls: list[tuple[int, int]] = []

    def recommend(user_id: int, k: int):
        calls.append((user_id, k))
        return [1, 2, 3, 4, 5, 6][:k]

    truth = {1: {1}, 2: {4}, 3: set()}
    result = evaluator.evaluate(recommend, truth, variant="test", k_values=(1, 3))
    assert calls == [(1, 3), (2, 3)]  # empty ground truth users are skipped
    assert result.users_evaluated == 2
    assert result.ranking_metrics[1]["precision"] == 0.5
    assert result.ranking_metrics[3]["recall"] == 0.5
    assert result.coverage[3] == 0.5
    assert result.users_with_hits[1] == 1
    assert result.latency_ms["count"] == 2.0
    with pytest.raises(ValueError):
        evaluator.evaluate(recommend, truth, k_values=())

    report = render_markdown_report(
        {"control": result, "treatment": result},
        metadata={"Seed": 42},
        cold_start=result,
        baseline_results={"popularity": result},
        online_ab={"variants": {"control": {"events": 1, "users": 1, "positive_events": 1, "negative_events": 0, "positive_rate": 1.0, "avg_signal": 1.0}}, "note": "descriptive"},
        extra_sections=["## Extra\n\nChecked."],
    )
    for text in (
        "# SkillForge Recommendation System",
        "## Methodology",
        "### control variant",
        "### treatment variant",
        "## Simple Baselines",
        "## Cold-Start Evaluation",
        "## Online A/B Experiment Summary",
        "## Extra",
        "## Limitations & Next Steps",
        "python scripts/evaluate.py",
    ):
        assert text in report


# ===========================================================================
# Orchestrator integration tests (use seeded in-memory DB fixtures)
# ===========================================================================
def test_warm_recommendations_are_explained_personalized_and_cached(engine, db):
    result = engine.get_recommendations(1, k=5)
    assert result["user_id"] == 1
    assert result["strategy"] == "hybrid_personalized"
    assert result["cold_start"] is False
    assert result["cache_hit"] is False
    assert result["variant"] == engine.ab.assign(1)
    assert len(result["recommendations"]) == 5
    assert result["total_candidates"] > 5
    ids = [item["item_id"] for item in result["recommendations"]]
    assert len(set(ids)) == 5
    assert all(item["rank"] == index for index, item in enumerate(result["recommendations"], start=1))
    for item in result["recommendations"]:
        assert item["reasons"]
        assert item["title"] and item["category"] and item["provider"]
        assert 0.0 <= item["score"] <= 1.0
        assert set(item["component_scores"]) == {
            "content", "collaborative", "item_similarity", "knowledge_graph", "popularity", "quality", "freshness"
        }

    with db.read_session() as session:
        seen = {event.item_id for event in Repositories(session).interactions.for_user(1)}
    assert not set(ids) & seen

    # Second call is served from cache and carries a deep copy.
    cached = engine.get_recommendations(1, k=5)
    assert cached["cache_hit"] is True
    assert cached["recommendations"] == result["recommendations"]
    cached["recommendations"].clear()
    assert engine.get_recommendations(1, k=5)["recommendations"]

    # Bypass cache, forced variant and validation.
    forced = engine.get_recommendations(1, k=3, variant=TREATMENT, use_cache=False)
    assert forced["variant"] == TREATMENT and forced["cache_hit"] is False and len(forced["recommendations"]) == 3
    control = engine.get_recommendations(1, k=3, variant=CONTROL, use_cache=False)
    assert control["variant"] == CONTROL
    for bad_k in (0, 51):
        with pytest.raises(ValueError):
            engine.get_recommendations(1, k=bad_k)
    with pytest.raises(ValueError):
        engine.get_recommendations(1, variant="nope")
    with pytest.raises(NotFoundError):
        engine.get_recommendations(999_999)

    stats = engine.stats()
    assert stats["recommendations_served"] >= 4
    assert stats["cache"]["hits"] >= 2
    assert stats["cache"]["size"] >= 1
    assert "experiment" in stats


def test_control_and_treatment_rank_differently(engine):
    treatment = engine.get_recommendations(1, k=10, variant=TREATMENT, use_cache=False)
    control = engine.get_recommendations(1, k=10, variant=CONTROL, use_cache=False)
    assert [item["item_id"] for item in treatment["recommendations"]] != [
        item["item_id"] for item in control["recommendations"]
    ]
    assert all(item["component_scores"]["collaborative"] == 0.0 for item in control["recommendations"])


def test_cold_start_paths(engine):
    anonymous = engine.get_recommendations(None, k=5, use_cache=False)
    assert anonymous["strategy"] == "cold_start_popularity"
    assert anonymous["cold_start"] is True
    assert anonymous["user_id"] is None
    assert len(anonymous["recommendations"]) == 5
    assert "Python Foundations: Syntax to Scripts" in [item["title"] for item in anonymous["recommendations"]]
    assert engine.stats()["cold_start_requests"] >= 1

    profile = {
        "desired_skills": ["machine-learning", "python"],
        "preferred_categories": ["AI & ML"],
        "experience_level": "beginner",
        "skill_interests": {"machine-learning": 0.9, "unknown-skill": 0.5},
    }
    profiled = engine.get_recommendations(None, k=5, profile=profile, use_cache=False)
    assert profiled["strategy"] == "cold_start_profile"
    assert profiled["cold_start"] is True
    titles = [item["title"] for item in profiled["recommendations"]]
    assert any("Machine Learning" in title or "Scikit-learn" in title for title in titles)
    assert all(item["reasons"] for item in profiled["recommendations"])
    assert any(item["matched_skills"] for item in profiled["recommendations"])

    # An existing learner with onboarding skills but zero interactions is cold.
    cold_user = engine.get_recommendations(8, k=5, use_cache=False)
    assert cold_user["user_id"] == 8
    assert cold_user["cold_start"] is True
    assert cold_user["strategy"] == "cold_start_profile"

    # A visitor can onboard with an explicit profile for what-if testing.
    override = engine.get_recommendations(
        None, k=5, profile={"desired_skills": ["docker"], "experience_level": "advanced"}, use_cache=False
    )
    assert any("Docker" in item["title"] or "Kubernetes" in item["title"] for item in override["recommendations"])

    # Anonymous profiles are cached deterministically.
    first = engine.get_recommendations(None, k=5, profile=profile)
    second = engine.get_recommendations(None, k=5, profile=profile)
    assert second["cache_hit"] is True
    assert second["variant"] == first["variant"]

    with pytest.raises(ValueError):
        engine.get_recommendations(None, profile={"experience_level": "guru"})


def test_feedback_updates_profile_in_real_time_and_invalidates_cache(engine, db):
    before = engine.get_recommendations(1, k=5, variant=TREATMENT)
    assert before["cache_hit"] is False
    assert engine.get_recommendations(1, k=5, variant=TREATMENT)["cache_hit"] is True
    top_item = before["recommendations"][0]["item_id"]

    with db.read_session() as session:
        repos = Repositories(session)
        python_id = repos.skills.get_by_slug("python").id
        old_skill = repos.skills.get_user_skill(1, python_id)
        old_interest = old_skill.interest
        old_count = repos.interactions.count()

    # Find an item that teaches Python and was not previously touched by user 1.
    with db.read_session() as session:
        repos = Repositories(session)
        seen = {event.item_id for event in repos.interactions.for_user(1)}
        target = next(
            item.id
            for item in repos.items.list(active_only=True)
            if item.id not in seen
            and any(row.skill.slug == "python" for row in repos.item_skills.for_item(item.id))
        )

    feedback = engine.record_feedback(
        user_id=1, item_id=target, interaction_type="like", variant=TREATMENT, context={"source": "test"}
    )
    assert feedback["profile_updated"] is True
    assert "Python" in feedback["updated_skills"]
    assert feedback["weight"] == 1.0
    assert feedback["cache_entries_invalidated"] >= 1  # warmed user recommendations busted
    assert feedback["variant"] == TREATMENT

    with db.read_session() as session:
        repos = Repositories(session)
        assert repos.interactions.count() == old_count + 1
        assert repos.skills.get_user_skill(1, python_id).interest > old_interest
        assert "python" in repos.users.get(1).desired_skills
        new_skills = {row.skill.slug for row in repos.skills.get_user_skills(1) if row.source == "feedback"}
        assert new_skills

    after_feedback = engine.get_recommendations(1, k=5, variant=TREATMENT)
    assert after_feedback["cache_hit"] is False  # cache was invalidated
    assert target not in [item["item_id"] for item in after_feedback["recommendations"]]

    # Dislike top recommendation -> disappears from the next uncached list.
    disliked = engine.record_feedback(
        user_id=1, item_id=top_item, interaction_type="dislike", variant=TREATMENT
    )
    assert disliked["weight"] == -1.5
    assert disliked["profile_updated"] is True
    after_dislike = engine.get_recommendations(1, k=5, variant=TREATMENT)
    assert top_item not in [item["item_id"] for item in after_dislike["recommendations"]]
    assert after_dislike["cache_hit"] is False

    # Rating 5 -> positive; rating 1 -> negative; rating 3 -> neutral (no profile update).
    rate5 = engine.record_feedback(user_id=2, item_id=5, interaction_type="rate", value=5)
    assert rate5["weight"] == 1.5 and rate5["profile_updated"] is True
    assert rate5["variant"] == engine.ab.assign(2)
    rate1 = engine.record_feedback(user_id=2, item_id=6, interaction_type="rate", value=1)
    assert rate1["weight"] == -1.5
    neutral = engine.record_feedback(user_id=2, item_id=7, interaction_type="rate", value=3)
    assert neutral["weight"] == 0.0 and neutral["profile_updated"] is False
    skipped = engine.record_feedback(user_id=3, item_id=1, interaction_type="skip", value=2.5)
    assert skipped["weight"] == -0.5 and skipped["value"] == 2.5

    profile = engine.get_user_profile(1)
    assert profile["stats"]["interaction_count"] >= 2
    assert profile["stats"]["cold_start"] is False
    assert profile["assigned_variant"] == engine.ab.assign(1)
    assert profile["top_skills"]

    # Validation paths.
    with pytest.raises(ValueError):
        engine.record_feedback(user_id=1, item_id=1, interaction_type="teleport")
    with pytest.raises(ValueError):
        engine.record_feedback(user_id=1, item_id=1, interaction_type="rate")
    with pytest.raises(ValueError):
        engine.record_feedback(user_id=1, item_id=1, interaction_type="rate", value=6)
    with pytest.raises(ValueError):
        engine.record_feedback(user_id=1, item_id=1, interaction_type="view", value=-1)
    with pytest.raises(ValueError):
        engine.record_feedback(user_id=1, item_id=1, interaction_type="view", value=float("nan"))
    with pytest.raises(ValueError):
        engine.record_feedback(user_id=1, item_id=1, interaction_type="like", variant="unknown")
    with pytest.raises(NotFoundError):
        engine.record_feedback(user_id=999_999, item_id=1, interaction_type="like")
    with pytest.raises(NotFoundError):
        engine.record_feedback(user_id=1, item_id=999_999, interaction_type="like")


def test_similar_items_endpoint_engine_and_cache(engine):
    result = engine.get_similar_items(1, k=4)
    assert result["item_id"] == 1
    assert result["title"] == "Python Foundations: Syntax to Scripts"
    assert result["skills"] == ["Python"]
    assert len(result["similar_items"]) == 4
    assert all(item["item_id"] != 1 for item in result["similar_items"])
    assert result["similar_items"] == sorted(result["similar_items"], key=lambda item: (-item["score"], item["item_id"]))
    assert result["cache_hit"] is False
    assert all(0.0 < item["score"] <= 1.0 for item in result["similar_items"])
    assert any("Python" in item["shared_skills"] for item in result["similar_items"])

    cached = engine.get_similar_items(1, k=4)
    assert cached["cache_hit"] is True
    refreshed = engine.get_similar_items(1, k=4, use_cache=False)
    assert refreshed["cache_hit"] is False
    assert engine.stats()["similar_item_requests"] >= 3

    # Feedback invalidates similar-item cache too.
    engine.get_similar_items(1, k=2)
    engine.record_feedback(user_id=5, item_id=1, interaction_type="like")
    assert engine.get_similar_items(1, k=2)["cache_hit"] is False

    with pytest.raises(NotFoundError):
        engine.get_similar_items(999_999)
    for bad_k in (0, 51):
        with pytest.raises(ValueError):
            engine.get_similar_items(1, k=bad_k)


def test_user_creation_listing_and_profile(engine):
    created = engine.create_user(
        name="  New Learner ",
        email="New.Learner@Example.com",
        desired_role="ML Engineer",
        experience_level="beginner",
        desired_skills=["Python", "machine-learning"],
        preferred_categories=["AI & ML"],
        skills=[{"skill": "Python", "proficiency": 0.4, "interest": 0.9}],
    )
    assert created["name"] == "New Learner"
    assert created["email"] == "new.learner@example.com"
    assert created["desired_skills"] == ["python", "machine-learning"]
    assert created["skills"][0]["slug"] == "python"
    assert created["skills"][0]["proficiency"] == 0.4
    assert created["cold_start"] is True

    profile = engine.get_user_profile(created["id"])
    assert profile["stats"]["cold_start"] is True
    assert profile["stats"]["interaction_count"] == 0
    assert profile["user"]["id"] == created["id"]

    recs = engine.get_recommendations(created["id"], k=5, use_cache=False)
    assert recs["cold_start"] is True and recs["strategy"] == "cold_start_profile"

    listing = engine.list_users(limit=5, offset=0)
    assert listing["total"] == 41  # 40 seeded + the learner created above
    assert len(listing["users"]) == 5
    assert listing["users"][0]["cold_start"] is False
    all_listing = engine.list_users(limit=100)
    assert all_listing["users"][-1]["id"] == created["id"]
    assert all_listing["users"][-1]["cold_start"] is True
    assert sum(1 for entry in all_listing["users"] if entry["cold_start"]) == 6

    with pytest.raises(ConflictError):
        engine.create_user(name="Duplicate", email="new.learner@example.com")
    for kwargs, message in [
        ({"name": " ", "email": "a@b.com"}, "name"),
        ({"name": "A", "email": "not-an-email"}, "email"),
        ({"name": "A", "email": "a@b.com", "experience_level": "guru"}, "experience"),
        ({"name": "A", "email": "a@b.com", "desired_skills": ["unknown-skill"]}, "Unknown skill"),
        ({"name": "A", "email": "a@b.com", "skills": [{"skill": "unknown-skill"}]}, "Unknown skill"),
    ]:
        with pytest.raises(ValueError, match=message):
            engine.create_user(**kwargs)
    # Engine-level inputs are clamped into the 0..1 range.
    clamped = engine.create_user(
        name="Clamped",
        email="clamped@example.com",
        skills=[{"skill": "python", "proficiency": 50, "interest": -2}],
    )
    assert clamped["skills"][0]["proficiency"] == 1.0
    assert clamped["skills"][0]["interest"] == 0.0
    with pytest.raises(NotFoundError):
        engine.get_user_profile(999_999)


def test_list_users_uses_batched_queries_without_n_plus_one(engine, db):
    from sqlalchemy import event

    select_statements: list[str] = []

    def capture_selects(conn, cursor, statement, parameters, context, executemany):  # noqa: ARG001
        if statement.lstrip().upper().startswith("SELECT"):
            select_statements.append(statement)

    event.listen(db.engine, "before_cursor_execute", capture_selects)
    try:
        small = engine.list_users(limit=5)
        small_count = len(select_statements)
        select_statements.clear()
        large = engine.list_users(limit=100)
        large_count = len(select_statements)
    finally:
        event.remove(db.engine, "before_cursor_execute", capture_selects)

    assert len(small["users"]) == 5
    assert len(large["users"]) == 40
    assert large_count == small_count
    assert large_count <= 8
    assert any(user["cold_start"] for user in large["users"])
    assert all("skills" in user and "cold_start" in user for user in large["users"])


def test_knowledge_graph_catalog_learning_paths_and_experiments(engine):
    graph = engine.get_knowledge_graph()
    assert graph["stats"]["node_count"] == 14
    assert graph["stats"]["edge_count"] > 14
    assert len(graph["nodes"]) == 14

    path = engine.get_learning_path("machine-learning")
    slugs = [step["slug"] for step in path["learning_path"]]
    assert slugs[-1] == "machine-learning"
    assert "python" in slugs and "statistics" in slugs
    assert path["related_skills"]
    path_by_name = engine.get_learning_path("Machine Learning")
    assert path_by_name["target"]["slug"] == "machine-learning"
    with pytest.raises(NotFoundError):
        engine.get_learning_path("unknown-skill")

    catalog = engine.list_items(limit=10)
    assert catalog["total"] == 44
    assert len(catalog["items"]) == 10
    assert catalog["stats"]["count"] == 44
    assert catalog["stats"]["average_duration_minutes"] > 0
    assert catalog["stats"]["latest_updated_at"]
    data_items = engine.list_items(category="data", difficulty="beginner")
    assert data_items["total"] == 3
    assert all(item["category"] == "Data" and item["difficulty"] == "beginner" for item in data_items["items"])
    assert engine.list_items(limit=5, offset=40)["total"] == 44
    assert len(engine.list_items(limit=5, offset=40)["items"]) == 4
    with pytest.raises(ValueError):
        engine.list_items(difficulty="expert")

    experiments = engine.get_experiment_results()
    assert set(experiments["variants"]) == {CONTROL, TREATMENT}
    assert experiments["assignment"] == "deterministic_sha256"
    assert experiments["variants"][CONTROL]["events"] > 0
    assert experiments["variants"][TREATMENT]["events"] > 0
    assert engine.ab.assign(1) in {CONTROL, TREATMENT}
    participation = experiments["participation"]
    assert participation["total_learners"] == 40
    assert participation["participating_learners"] == 35
    assert participation["excluded_learners"] == 5
    assert participation["excluded_reasons"] == {"no_feedback": 5, "unassigned_events": 0}

    evaluation = engine.get_offline_evaluation()
    assert evaluation["precision_at_5"] == pytest.approx(0.1086)
    assert evaluation["recall_at_5"] == pytest.approx(0.5429)
    assert evaluation["ndcg_at_5"] == pytest.approx(0.3604)
    assert evaluation["variants"][TREATMENT]["ndcg_at_5"] == pytest.approx(0.3604)
    assert engine.get_offline_evaluation() is not evaluation  # cached copy returned


def test_engine_on_empty_catalog(empty_db):
    engine = RecommendationEngine(empty_db)
    result = engine.get_recommendations(None, k=5)
    assert result["recommendations"] == []
    assert result["total_candidates"] == 0
    assert result["strategy"] == "cold_start_popularity"
    created = engine.create_user(name="Solo", email="solo@example.com")
    assert engine.get_recommendations(created["id"], k=3)["recommendations"] == []
    assert engine.get_user_profile(created["id"])["stats"]["cold_start"] is True
    assert engine.get_knowledge_graph()["nodes"] == []
    assert engine.list_items()["items"] == []
    assert engine.get_experiment_results()["variants"][CONTROL]["events"] == 0
