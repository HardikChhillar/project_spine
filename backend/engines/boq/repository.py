"""Load the three books from CSV and validate them as a set.

All data problems are collected and reported together so you fix the CSVs in one pass,
instead of discovering errors one run at a time.
"""
from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional

from . import formula
from .models import Activity, MaterialUse, Measurement, Rate
from .units import normalize_unit


class DataValidationError(Exception):
    def __init__(self, problems: List[str]):
        self.problems = problems
        super().__init__("Data validation failed:\n- " + "\n- ".join(problems))


def _rows(path: Path) -> List[dict]:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return [{k.strip(): (v or "").strip() for k, v in row.items()} for row in csv.DictReader(fh)]


def _num(s: str) -> Optional[float]:
    return float(s) if s != "" else None


def _bool(s: str) -> bool:
    return s.strip().lower() in ("1", "true", "yes", "y")


class Catalog:
    def __init__(self, activities: Dict[str, Activity], rates: Dict[str, Rate],
                 materials: Dict[str, List[MaterialUse]]):
        self.activities = activities
        self.rates = rates
        self.materials_by_rate = materials
        self.rates_by_activity: Dict[str, List[Rate]] = defaultdict(list)
        for r in rates.values():
            self.rates_by_activity[r.activity_id].append(r)

    def default_rate(self, activity_id: str) -> Rate:
        options = self.rates_by_activity[activity_id]
        for r in options:
            if r.is_default:
                return r
        return options[0]

    @classmethod
    def load(cls, data_dir: str | Path) -> "Catalog":
        d = Path(data_dir)
        problems: List[str] = []
        activities: Dict[str, Activity] = {}
        rates: Dict[str, Rate] = {}
        materials: Dict[str, List[MaterialUse]] = defaultdict(list)

        for r in _rows(d / "activities.csv"):
            aid = r["activity_id"]
            if aid in activities:
                problems.append(f"Duplicate activity_id {aid}")
                continue
            try:
                unit = normalize_unit(r["unit"])
                formula.validate(r["formula"])
                activities[aid] = Activity(
                    activity_id=aid, name=r["name"], spec_text=r["spec_text"],
                    element_type=r["element_type"], unit=unit, formula=r["formula"],
                    default_sides=int(r["default_sides"] or 1),
                    min_deduct_sqm=_num(r["min_deduct_sqm"]), one_face_upto_sqm=_num(r.get("one_face_upto_sqm") or ""),
                    source_ref=r["source_ref"],
                    synonyms=tuple(s.strip() for s in r["synonyms"].split("|") if s.strip()),
                    verified=_bool(r["verified"]),
                    domain=r.get("domain", ""), subdomain=r.get("subdomain", ""))
            except (ValueError, formula.FormulaError, KeyError) as exc:
                problems.append(f"activities.csv {aid}: {exc}")

        for r in _rows(d / "rates.csv"):
            rid = r["rate_id"]
            if rid in rates:
                problems.append(f"Duplicate rate_id {rid}")
                continue
            act = activities.get(r["activity_id"])
            if act is None:
                problems.append(f"rates.csv {rid}: unknown activity {r['activity_id']}")
                continue
            try:
                unit = normalize_unit(r["unit"])
                if unit != act.unit:
                    problems.append(f"rates.csv {rid}: unit {unit} != activity unit {act.unit}")
                rates[rid] = Rate(rid, act.activity_id, unit, float(r["rate"]), r["rate_source"],
                                  int(r["rate_year"]), _bool(r["is_default"]), _bool(r["is_sample"]))
            except ValueError as exc:
                problems.append(f"rates.csv {rid}: {exc}")

        for r in _rows(d / "materials.csv"):
            if r["rate_id"] not in rates:
                problems.append(f"materials.csv: unknown rate_id {r['rate_id']}")
                continue
            try:
                materials[r["rate_id"]].append(MaterialUse(
                    r["rate_id"], r["material"], float(r["qty_per_unit"]),
                    r["material_unit"], _bool(r["is_sample"])))
            except ValueError as exc:
                problems.append(f"materials.csv {r['rate_id']}: {exc}")

        for aid in activities:
            defaults = [x for x in rates.values() if x.activity_id == aid and x.is_default]
            if not any(x.activity_id == aid for x in rates.values()):
                problems.append(f"Activity {aid} has no rate")
            elif len(defaults) != 1:
                problems.append(f"Activity {aid} must have exactly one default rate, has {len(defaults)}")

        if problems:
            raise DataValidationError(problems)
        return cls(activities, rates, materials)


def load_measurements(path: str | Path) -> List[Measurement]:
    out = []
    for r in _rows(Path(path)):
        out.append(Measurement(
            item_id=r["item_id"], description=r["description"],
            measure_as=normalize_unit(r["measure_as"]),
            element_type=r.get("element_type") or None,
            nos=_num(r.get("nos", "")) if r.get("nos") else 1.0,
            length=_num(r.get("length_m", "")), breadth=_num(r.get("breadth_m", "")),
            height=_num(r.get("height_m", "")), dia_mm=_num(r.get("dia_mm", "")),
            sides=int(r["sides"]) if r.get("sides") else None,
            deduct=_bool(r.get("deduct", ""))))
    return out


def load_overrides(path: str | Path) -> Dict[str, str]:
    """Human decisions: item_id -> activity_id."""
    p = Path(path)
    return {r["item_id"]: r["activity_id"] for r in _rows(p)} if p.exists() else {}
