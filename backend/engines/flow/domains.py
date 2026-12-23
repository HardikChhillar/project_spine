"""Domain calculators. Plain deterministic functions: (measurements, activity map, rules) -> results.

Each result carries a human-readable `trace` (the derivation) and the registry version used.
The trace is the 'chain of thought' that matters here: it is computed, not generated, so it can be
trusted and replayed. Add real domains (loads, seismic, thermal, plumbing...) by adding functions here.

NOTE: toy rules only, to demonstrate the flow. They are NOT a design check.
"""
from __future__ import annotations

from typing import Dict, List

from boq.models import Measurement
from .rules import RuleRegistry

SLAB_ACT, TERRACE_ACT = "ACT-006", "ACT-014"


def calc_structural(ms: List[Measurement], act_of: Dict[str, str], reg: RuleRegistry) -> List[dict]:
    p, out = reg.params("STR-SLAB-LD"), []
    for m in ms:
        if act_of.get(m.item_id) != SLAB_ACT or m.deduct:
            continue
        span, thick = min(m.length, m.breadth), m.height
        d = thick - p["cover_m"]
        limit = p["basic_ratio"] * p["mod_factor"]
        ratio = span / d if d > 0 else float("inf")
        out.append({
            "domain": "structural", "rule_id": "STR-SLAB-LD", "item_id": m.item_id,
            "ratio": round(ratio, 3), "limit": limit,
            "required_thickness": round(span / limit + p["cover_m"], 4), "actual_thickness": thick,
            "rule_version": reg.version,
            "trace": [f"span = min(L,B) = {span} m", f"d = thickness - cover = {thick} - {p['cover_m']} = {d:.3f} m",
                      f"limit = basic {p['basic_ratio']} x factor {p['mod_factor']} = {limit}",
                      f"span/d = {ratio:.2f}  ->  {'OK' if ratio <= limit else 'EXCEEDS limit'}",
                      f"required thickness = span/limit + cover = {span / limit + p['cover_m']:.3f} m"]})
    return out


def calc_architecture(ms: List[Measurement], act_of: Dict[str, str], reg: RuleRegistry) -> List[dict]:
    p, out = reg.params("ARCH-SLAB-MAXT"), []
    for m in ms:
        if act_of.get(m.item_id) == SLAB_ACT and not m.deduct:
            out.append({"domain": "architecture", "rule_id": "ARCH-SLAB-MAXT", "item_id": m.item_id,
                        "max_thickness": p["max_thickness_m"], "actual_thickness": m.height,
                        "rule_version": reg.version,
                        "trace": [f"slab thickness {m.height} m vs brief maximum {p['max_thickness_m']} m"]})
    return out


def calc_sustainability(ms: List[Measurement], act_of: Dict[str, str], reg: RuleRegistry) -> List[dict]:
    p, out = reg.params("SUS-RUNOFF-RATIONAL"), []
    for m in ms:
        if act_of.get(m.item_id) == TERRACE_ACT and not m.deduct:
            area_ha = (m.nos * m.length * m.breadth) / 10_000
            q = p["C"] * p["i_mm_hr"] * area_ha / 360
            out.append({"domain": "sustainability", "rule_id": "SUS-RUNOFF-RATIONAL", "item_id": m.item_id,
                        "runoff_m3_s": round(q, 6), "rule_version": reg.version,
                        "trace": [f"A = {area_ha:.6f} ha", f"Q = C*i*A/360 = {p['C']}*{p['i_mm_hr']}*{area_ha:.6f}/360 = {q:.6f} m3/s"]})
    return out


DOMAINS = {"structural": calc_structural, "architecture": calc_architecture, "sustainability": calc_sustainability}
