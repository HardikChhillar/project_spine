"""Quantities -> priced BOQ -> BOM. Pure functions, no I/O."""
from __future__ import annotations

from collections import defaultdict
from typing import Dict, List, Tuple

from .models import BoqLine, QuantityLine
from .repository import Catalog


def build_boq(qty_lines: List[QuantityLine], catalog: Catalog) -> List[BoqLine]:
    totals: Dict[str, float] = defaultdict(float)
    for q in qty_lines:
        totals[q.activity_id] += q.quantity
    lines = []
    for aid in sorted(totals):
        act, rate = catalog.activities[aid], catalog.default_rate(aid)
        qty = round(totals[aid], 3)
        lines.append(BoqLine(aid, act.name, act.unit, qty, rate.rate_id, rate.rate,
                             round(qty * rate.rate, 2), rate.rate_source, rate.is_sample))
    return lines


def build_bom(boq: List[BoqLine], catalog: Catalog) -> Dict[Tuple[str, str], float]:
    bom: Dict[Tuple[str, str], float] = defaultdict(float)
    for line in boq:
        for mu in catalog.materials_by_rate.get(line.rate_id, []):
            bom[(mu.material, mu.material_unit)] += line.quantity * mu.qty_per_unit
    return {k: round(v, 3) for k, v in sorted(bom.items())}
