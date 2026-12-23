"""Activity-connection graph: explicit, validated relations between activities.

The graph stores structure; models may PROPOSE edges later, but only reviewed edges live here.

Relations
  precedes      A is normally done before B                (directed, must stay acyclic)
  requires      A is incomplete without B in the same BOQ  (directed)
  often_with    A and B usually appear together            (symmetric)
  variant_of    same work, different spec                  (symmetric)
  deducts_from  A (an opening) is deducted from B          (directed)
"""
from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import DefaultDict, Dict, Iterable, List, Set, Tuple

from .repository import Catalog

RELATIONS = frozenset({"precedes", "requires", "often_with", "variant_of", "deducts_from"})
SYMMETRIC = frozenset({"often_with", "variant_of"})


class GraphError(Exception):
    def __init__(self, problems: List[str]):
        self.problems = problems
        super().__init__("Graph validation failed:\n- " + "\n- ".join(problems))


@dataclass(frozen=True)
class Edge:
    src: str
    relation: str
    dst: str
    note: str = ""


class ActivityGraph:
    def __init__(self, edges: Iterable[Edge]):
        self.edges: List[Edge] = list(edges)
        self._out: DefaultDict[str, DefaultDict[str, Set[str]]] = defaultdict(lambda: defaultdict(set))
        self._in: DefaultDict[str, DefaultDict[str, Set[str]]] = defaultdict(lambda: defaultdict(set))
        for e in self.edges:
            self._add(e.src, e.relation, e.dst)
            if e.relation in SYMMETRIC:
                self._add(e.dst, e.relation, e.src)

    def _add(self, a: str, rel: str, b: str) -> None:
        self._out[rel][a].add(b)
        self._in[rel][b].add(a)

    # ---------- loading with full validation ----------
    @classmethod
    def load(cls, path: str | Path, catalog: Catalog) -> "ActivityGraph":
        problems: List[str] = []
        edges: List[Edge] = []
        seen: Set[Tuple[str, str, str]] = set()
        with open(path, newline="", encoding="utf-8-sig") as fh:
            for i, r in enumerate(csv.DictReader(fh), start=2):
                src, rel, dst = r["src"].strip(), r["relation"].strip(), r["dst"].strip()
                where = f"edges.csv line {i}"
                if rel not in RELATIONS:
                    problems.append(f"{where}: unknown relation '{rel}'")
                    continue
                for node in (src, dst):
                    if node not in catalog.activities:
                        problems.append(f"{where}: unknown activity '{node}'")
                if src == dst:
                    problems.append(f"{where}: self-loop on {src}")
                key = (src, rel, dst) if rel not in SYMMETRIC else (min(src, dst), rel, max(src, dst))
                if key in seen:
                    problems.append(f"{where}: duplicate edge {src} {rel} {dst}")
                    continue
                seen.add(key)
                edges.append(Edge(src, rel, dst, (r.get("note") or "").strip()))
        if problems:
            raise GraphError(problems)
        g = cls(edges)
        cycle = g._find_precedes_cycle()
        if cycle:
            raise GraphError(["precedes cycle: " + " -> ".join(cycle)])
        return g

    def _find_precedes_cycle(self) -> List[str]:
        WHITE, GREY, BLACK = 0, 1, 2
        colour: Dict[str, int] = defaultdict(int)
        stack: List[str] = []

        def visit(n: str) -> List[str]:
            colour[n] = GREY
            stack.append(n)
            for m in sorted(self._out["precedes"].get(n, ())):
                if colour[m] == GREY:
                    return stack[stack.index(m):] + [m]
                if colour[m] == WHITE:
                    found = visit(m)
                    if found:
                        return found
            stack.pop()
            colour[n] = BLACK
            return []

        for n in sorted(self._out["precedes"]):
            if colour[n] == WHITE:
                found = visit(n)
                if found:
                    return found
        return []

    # ---------- queries ----------
    def neighbors(self, node: str, relation: str) -> Set[str]:
        return set(self._out[relation].get(node, ()))

    def successors(self, node: str) -> Set[str]:
        return self.neighbors(node, "precedes")

    def predecessors(self, node: str) -> Set[str]:
        return set(self._in["precedes"].get(node, ()))

    def related(self, node: str) -> Dict[str, Set[str]]:
        """All relations touching a node, for 'what is connected to this activity?'"""
        out = {rel: self.neighbors(node, rel) for rel in RELATIONS}
        out["preceded_by"] = self.predecessors(node)
        out["required_by"] = set(self._in["requires"].get(node, ()))
        out["deducted_by"] = set(self._in["deducts_from"].get(node, ()))
        return {k: v for k, v in out.items() if v}

    def sequence_order(self) -> List[str]:
        """Topological order of the precedes edges (Kahn, deterministic)."""
        nodes = set(self._out["precedes"]) | set(self._in["precedes"])
        indeg = {n: len(self._in["precedes"].get(n, ())) for n in nodes}
        ready = sorted(n for n, d in indeg.items() if d == 0)
        order: List[str] = []
        while ready:
            n = ready.pop(0)
            order.append(n)
            for m in sorted(self._out["precedes"].get(n, ())):
                indeg[m] -= 1
                if indeg[m] == 0:
                    ready.append(m)
                    ready.sort()
        return order

    def missing_requirements(self, present: Iterable[str]) -> List[Tuple[str, str]]:
        """(activity, required_activity) pairs where the requirement is absent from the BOQ."""
        have = set(present)
        return sorted((a, need) for a in have for need in self.neighbors(a, "requires") if need not in have)

    def context_affinity(self, candidate: str, recent: Iterable[str]) -> int:
        """How many recently accepted activities are sequence/companion neighbours of `candidate`."""
        score = 0
        for r in recent:
            if candidate == r:
                continue
            if candidate in self.successors(r) or candidate in self.predecessors(r) \
                    or candidate in self.neighbors(r, "often_with"):
                score += 1
        return score
