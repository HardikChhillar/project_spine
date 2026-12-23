"""Orchestrates the stages. Each stage is injectable, so you can later swap the matcher
for an LLM-assisted one, or wrap each step as a LangGraph node without changing the logic."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from .costing import build_bom, build_boq
from .graph import ActivityGraph
from .models import AuditRow, BoqLine, MatchResult, Measurement, QuantityLine, Query
from .matcher import Matcher
from .quantity import MeasurementError, QuantityEngine
from .repository import Catalog


@dataclass
class Report:
    boq: List[BoqLine] = field(default_factory=list)
    bom: Dict[Tuple[str, str], float] = field(default_factory=dict)
    audit: List[AuditRow] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    @property
    def review_queue(self) -> List[AuditRow]:
        return [a for a in self.audit if a.status in ("review", "no_match", "error")]

    @property
    def total_cost(self) -> float:
        return round(sum(l.amount for l in self.boq), 2)


class BoqPipeline:
    def __init__(self, catalog: Catalog, matcher: Optional[Matcher] = None,
                 engine: Optional[QuantityEngine] = None, overrides: Optional[Dict[str, str]] = None,
                 graph: Optional[ActivityGraph] = None, context_window: int = 3):
        self.catalog, self.graph, self.context_window = catalog, graph, context_window
        self.matcher = matcher or Matcher(catalog, graph=graph)
        self.engine = engine or QuantityEngine()
        self.overrides = overrides or {}

    def _match(self, m: Measurement, recent: Sequence[str] = ()) -> MatchResult:
        forced = self.overrides.get(m.item_id)
        if forced:
            if forced not in self.catalog.activities:
                return MatchResult("no_match", reasons=(f"override points to unknown {forced}",))
            return MatchResult("human", forced, 1.0, ((forced, 1.0),), ("human override",))
        return self.matcher.match(Query(m.description, m.measure_as, m.element_type), context=recent)

    def run(self, measurements: Sequence[Measurement]) -> Report:
        report, qty_lines, recent = Report(), [], []
        for m in measurements:
            res = self._match(m, recent[-self.context_window:])
            row = AuditRow(m.item_id, m.description, res.status, res.activity_id or "",
                           res.score, candidates=list(res.candidates), note="; ".join(res.reasons))
            if res.accepted:
                act = self.catalog.activities[res.activity_id]
                if act.unit != m.measure_as:
                    row.status, row.note = "error", f"unit mismatch: asked {m.measure_as}, activity is {act.unit}"
                else:
                    try:
                        q: QuantityLine = self.engine.compute(m, act)
                        qty_lines.append(q)
                        recent.append(act.activity_id)
                        row.quantity, row.unit = q.quantity, q.unit
                        row.note = (row.note + "; " if row.note else "") + q.note
                    except MeasurementError as exc:
                        row.status, row.note = "error", str(exc)
            report.audit.append(row)
        if self.graph is not None:
            for a, need in self.graph.missing_requirements({q.activity_id for q in qty_lines}):
                report.warnings.append(
                    f"{a} ({self.catalog.activities[a].name}) is present but required "
                    f"{need} ({self.catalog.activities[need].name}) is missing")
        report.boq = build_boq(qty_lines, self.catalog)
        report.bom = build_bom(report.boq, self.catalog)
        return report
