"""Skill knowledge graph used for related-skill expansion and learning paths.

Nodes are skills. Edges come from two sources:

* explicit prerequisites stored on each skill (strong, directed), and
* skill co-occurrence across learning items (weaker, undirected, Jaccard).

No extra database table is required; the graph is rebuilt from the six core
tables and kept in memory by the orchestrator.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field


@dataclass(frozen=True)
class SkillNode:
    id: int
    name: str
    slug: str
    category: str
    description: str = ""
    prerequisites: tuple[str, ...] = ()


@dataclass
class _Edge:
    source: int
    target: int
    weight: float = 0.0
    relation: str = "related"  # "prerequisite" or "related"


class KnowledgeGraph:
    """In-memory weighted skill graph."""

    def __init__(self, skills: Iterable[SkillNode]) -> None:
        self.nodes: dict[int, SkillNode] = {skill.id: skill for skill in skills}
        self._slug_to_id: dict[str, int] = {skill.slug: skill.id for skill in self.nodes.values()}
        #: adjacency[skill_id][neighbor_id] = weight for undirected expansion
        self.adjacency: dict[int, dict[int, float]] = {sid: {} for sid in self.nodes}
        #: prerequisites[skill_id] = set of direct prerequisite skill ids
        self.prerequisites: dict[int, set[int]] = {sid: set() for sid in self.nodes}
        for skill in self.nodes.values():
            for slug in skill.prerequisites:
                prereq_id = self._slug_to_id.get(slug)
                if prereq_id is not None and prereq_id != skill.id:
                    self.prerequisites[skill.id].add(prereq_id)
                    self._connect(skill.id, prereq_id, 0.9, "prerequisite", overwrite=True)

    # ------------------------------------------------------------------ build
    def add_cooccurrence(self, item_skill_map: Mapping[int, Mapping[int, float]]) -> "KnowledgeGraph":
        """Strengthen edges between skills that appear together in items."""
        pair_counts: dict[tuple[int, int], float] = defaultdict(float)
        skill_items: dict[int, set[int]] = defaultdict(set)

        for item_id, skill_weights in item_skill_map.items():
            present = [(sid, float(weight)) for sid, weight in skill_weights.items() if sid in self.nodes]
            for sid, weight in present:
                skill_items[sid].add(item_id)
            for i in range(len(present)):
                sid_a, w_a = present[i]
                for j in range(i + 1, len(present)):
                    sid_b, w_b = present[j]
                    key = (min(sid_a, sid_b), max(sid_a, sid_b))
                    pair_counts[key] += max(0.05, min(w_a, w_b))

        for (sid_a, sid_b), count in pair_counts.items():
            union = len(skill_items[sid_a] | skill_items[sid_b]) or 1
            jaccard = min(1.0, count / union * 1.5)
            self._connect(sid_a, sid_b, round(0.25 + 0.6 * jaccard, 4), "related", overwrite=False)
        return self

    def _connect(self, a: int, b: int, weight: float, relation: str, *, overwrite: bool) -> None:
        if a == b:
            return
        for x, y in ((a, b), (b, a)):
            current = self.adjacency[x].get(y)
            if overwrite or current is None or weight > current:
                self.adjacency[x][y] = weight
        # Prerequisite relations are also stored as adjacency edges so learners
        # can discover foundation skills while exploring a target skill.

    # ------------------------------------------------------------- traversal
    def neighbors(self, skill_id: int) -> dict[int, float]:
        return dict(self.adjacency.get(skill_id, {}))

    def related_skills(self, skill_id: int, *, depth: int = 2, decay: float = 0.55) -> dict[int, float]:
        """Return weighted related skills excluding the source node."""
        if skill_id not in self.nodes:
            return {}
        scores: dict[int, float] = {}
        frontier: dict[int, float] = {skill_id: 1.0}
        for _ in range(max(1, depth)):
            next_frontier: dict[int, float] = {}
            for node, node_score in frontier.items():
                for neighbor, edge_weight in self.adjacency.get(node, {}).items():
                    candidate = node_score * edge_weight * decay
                    if neighbor == skill_id:
                        continue
                    if candidate > scores.get(neighbor, 0.0):
                        scores[neighbor] = candidate
                        next_frontier[neighbor] = max(next_frontier.get(neighbor, 0.0), candidate)
            frontier = next_frontier
            if not frontier:
                break
        return dict(sorted(scores.items(), key=lambda pair: pair[1], reverse=True))

    def expand_affinity(
        self, affinity: Mapping[int, float], *, decay: float = 0.35, max_expansion: float = 0.6
    ) -> dict[int, float]:
        """Spread a user's skill affinity through graph neighbours.

        Direct affinities always dominate expanded ones; total contribution for
        a non-direct skill is capped at ``max_expansion`` of the strongest
        direct affinity so the graph supplements rather than hijacks the
        content signal.
        """
        if not affinity:
            return {}
        strongest = max(abs(value) for value in affinity.values()) or 1.0
        expanded: dict[int, float] = {sid: float(value) for sid, value in affinity.items()}
        added: dict[int, float] = defaultdict(float)
        for sid, value in affinity.items():
            if value <= 0 or sid not in self.nodes:
                continue
            for neighbor, related_weight in self.related_skills(sid, depth=2, decay=decay).items():
                added[neighbor] += value * related_weight
        cap = max_expansion * strongest
        for sid, value in added.items():
            if sid not in affinity:
                expanded[sid] = min(cap, value)
        return expanded

    def learning_path(self, target_skill_id: int) -> list[int]:
        """Return direct + transitive prerequisites in study order (prereqs first)."""
        if target_skill_id not in self.nodes:
            return []
        order: list[int] = []
        visiting: set[int] = set()
        visited: set[int] = set()

        def visit(node: int) -> None:
            if node in visited or node in visiting:
                return
            visiting.add(node)
            prereqs = sorted(
                self.prerequisites.get(node, set()),
                key=lambda sid: self.nodes[sid].name,
            )
            for prereq in prereqs:
                visit(prereq)
            visiting.discard(node)
            visited.add(node)
            order.append(node)

        visit(target_skill_id)
        return order

    def skill_names(self, skill_ids: Sequence[int]) -> list[str]:
        return [self.nodes[sid].name for sid in skill_ids if sid in self.nodes]

    # -------------------------------------------------------------- export
    def to_dict(self) -> dict:
        """Serialisable representation for the dashboard / API."""
        edges: list[dict] = []
        seen: set[tuple[int, int]] = set()
        for source, neighbors in self.adjacency.items():
            for target, weight in neighbors.items():
                pair = (min(source, target), max(source, target))
                if pair in seen:
                    continue
                seen.add(pair)
                is_prereq = target in self.prerequisites.get(source, set()) or source in self.prerequisites.get(
                    target, set()
                )
                edges.append(
                    {
                        "source": source,
                        "target": target,
                        "weight": round(weight, 4),
                        "relation": "prerequisite" if is_prereq else "related",
                    }
                )
        edges.sort(key=lambda edge: (-edge["weight"], edge["source"], edge["target"]))
        return {
            "nodes": [
                {
                    "id": skill.id,
                    "name": skill.name,
                    "slug": skill.slug,
                    "category": skill.category,
                    "description": skill.description,
                    "prerequisites": list(skill.prerequisites),
                }
                for skill in sorted(self.nodes.values(), key=lambda node: node.id)
            ],
            "edges": edges,
            "stats": {
                "node_count": len(self.nodes),
                "edge_count": len(edges),
            },
        }

    def __len__(self) -> int:
        return len(self.nodes)
