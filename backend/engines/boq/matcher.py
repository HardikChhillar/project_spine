"""The matching funnel.

Stage 2  hard filter     : unit must equal, element_type must equal (if given)
Stage 3a spec check      : conflicting ratio/grade/thickness -> reject candidate
Stage 3b keyword ranking : BM25 over name + spec + synonyms
Stage 4  optional judge  : an LLM may choose ONLY among the top-k rows (plug in via Judge)
Stage 5  decision        : auto / judged / review / no_match
"""
from __future__ import annotations

import difflib
import math
from collections import Counter
from typing import Dict, Iterable, List, Optional, Protocol, Sequence, Tuple

from .graph import ActivityGraph
from .models import Activity, MatchResult, Query
from .repository import Catalog
from .specs import conflicts, extract_specs, missing, tokens


class Judge(Protocol):
    def choose(self, query: Query, candidates: Sequence[Activity]) -> Optional[str]:
        """Return the activity_id of one candidate, or None for 'none fit'."""


class Matcher:
    def __init__(self, catalog: Catalog, judge: Optional[Judge] = None,
                 graph: Optional[ActivityGraph] = None, graph_weight: float = 0.15,
                 margin: float = 1.3, top_k: int = 3, k1: float = 1.5, b: float = 0.75,
                 min_evidence: float = 3.0, fuzzy_cutoff: float = 0.85):
        self.catalog, self.judge = catalog, judge
        self.graph, self.graph_weight = graph, graph_weight
        self.margin, self.top_k, self.k1, self.b = margin, top_k, k1, b
        self.min_evidence, self.fuzzy_cutoff = min_evidence, fuzzy_cutoff
        self._doc_tokens: Dict[str, Counter] = {
            aid: Counter(tokens(a.search_text)) for aid, a in catalog.activities.items()}
        self._doc_len = {aid: sum(c.values()) for aid, c in self._doc_tokens.items()}
        self._avg_len = sum(self._doc_len.values()) / max(len(self._doc_len), 1)
        df: Counter = Counter()
        for c in self._doc_tokens.values():
            df.update(c.keys())
        n = len(self._doc_tokens)
        self._idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}
        self._vocab = sorted(t for t in df if t.isalpha() and len(t) >= 4)

    def _fuzzy(self, q_tokens: List[str]) -> List[str]:
        """Correct likely misspellings against the catalog vocabulary."""
        out = []
        for token in q_tokens:
            if token in self._idf or not token.isalpha() or len(token) < 4:
                out.append(token)
                continue
            nearest = difflib.get_close_matches(
                token, self._vocab, n=1, cutoff=self.fuzzy_cutoff)
            out.append(nearest[0] if nearest else token)
        return out

    def _evidence(self, q_tokens: List[str], activity_id: str) -> Tuple[float, Optional[str]]:
        """Sum distinct shared-word weights, ignoring numeric specification tokens."""
        shared = [t for t in set(q_tokens)
                  if t in self._doc_tokens[activity_id] and not any(c.isdigit() for c in t)]
        shared.sort(key=lambda t: self._idf[t], reverse=True)
        return sum(self._idf[t] for t in shared), ", ".join(shared) or None

    def _bm25(self, q_tokens: List[str], aid: str) -> float:
        tf, dl, score = self._doc_tokens[aid], self._doc_len[aid], 0.0
        for t in set(q_tokens):
            f = tf.get(t, 0)
            if f:
                score += self._idf[t] * f * (self.k1 + 1) / (
                    f + self.k1 * (1 - self.b + self.b * dl / self._avg_len))
        return score

    def match(self, q: Query, context: Iterable[str] = ()) -> MatchResult:
        reasons: List[str] = []
        pool = [a for a in self.catalog.activities.values()
                if a.unit == q.unit and (not q.element_type or a.element_type == q.element_type)]
        if not pool:
            return MatchResult("no_match", reasons=(f"no activity with unit={q.unit}, element={q.element_type}",))

        q_specs, q_tokens = extract_specs(q.description), self._fuzzy(tokens(q.description))
        scored: List[Tuple[Activity, float, List[str]]] = []
        for a in pool:
            a_specs = extract_specs(a.spec_text)
            bad = conflicts(q_specs, a_specs)
            if bad:
                reasons.append(f"{a.activity_id} rejected -> {'; '.join(bad)}")
                continue
            scored.append((a, self._bm25(q_tokens, a.activity_id), missing(q_specs, a_specs)))

        scored = [s for s in scored if s[1] > 0]
        if not scored:
            return MatchResult("no_match", reasons=tuple(reasons + ["no keyword overlap with any candidate"]))
        scored.sort(key=lambda s: s[1], reverse=True)
        cands = tuple((a.activity_id, round(sc, 3)) for a, sc, _ in scored[: self.top_k])
        best, best_score, best_missing = scored[0]

        clear_winner = len(scored) == 1 or best_score >= self.margin * scored[1][1]
        evidence, evidence_word = self._evidence(q_tokens, best.activity_id)
        weak_evidence = evidence < self.min_evidence
        if clear_winner and not best_missing and not weak_evidence:
            return MatchResult("auto", best.activity_id, best_score, cands, tuple(reasons))

        if best_missing:
            reasons.append(f"query does not state: {', '.join(best_missing)}")
        if not clear_winner:
            reasons.append("top candidates too close to call")
        if weak_evidence:
            reasons.append(
                f"only generic words matched ({evidence_word!r}); needs a distinguishing term")

        # Graph context may REORDER candidates for the human, never upgrade to auto.
        recent = list(context)
        if self.graph is not None and recent:
            def boosted(item):
                a, sc, _ = item
                return sc * (1 + self.graph_weight * self.graph.context_affinity(a.activity_id, recent))
            reordered = sorted(scored, key=boosted, reverse=True)
            if [a.activity_id for a, _, _ in reordered[:1]] != [best.activity_id]:
                reasons.append("graph context reordered candidates (sequence/companion links)")
            scored = reordered
            best, best_score, best_missing = scored[0]
            cands = tuple((a.activity_id, round(sc, 3)) for a, sc, _ in scored[: self.top_k])

        if self.judge is not None:
            pick = self.judge.choose(q, [a for a, _, _ in scored[: self.top_k]])
            if pick in {aid for aid, _ in cands}:
                return MatchResult("judged", pick, best_score, cands, tuple(reasons))
        return MatchResult("review", best.activity_id, best_score, cands, tuple(reasons))
