"""Description improver, alternative/companion suggester, real-time BOQ/BOM delta, and post-training dataset capture."""
from __future__ import annotations

import json
import os
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .extractor import parse_dimension_text
from .graph import ActivityGraph
from .matcher import Matcher
from .models import Query
from .repository import Catalog
from .specs import extract_specs


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _links(graph: ActivityGraph, activity_id: str) -> List[Dict[str, str]]:
    """graph.related() returns {relation: ids}; flatten it to one row per link."""
    return [{"relation": rel, "activity_id": aid}
            for rel, ids in graph.related(activity_id).items() for aid in sorted(ids)]


def improve_description(
    raw_text: str,
    catalog: Catalog,
    matcher: Optional[Matcher] = None,
    graph: Optional[ActivityGraph] = None,
    measure_as: Optional[str] = None,
    activity_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Turn shorthand/messy drawing text into a standardized BOQ description, specs, and variant/companion suggestions."""
    raw = " ".join((raw_text or "").split()).strip()
    parsed = parse_dimension_text(raw, preferred_unit=measure_as)
    unit = measure_as or parsed["measure_as"]

    act = catalog.activities.get(activity_id) if activity_id else None
    candidates: List[List[Any]] = []
    match_status = "human" if act else "review"

    if act is None and matcher is not None and raw:
        res = matcher.match(Query(raw, unit, parsed["element_type"]))
        if res.status == "no_match" and parsed["element_type"]:
            res = matcher.match(Query(raw, unit, None))
        candidates = [[aid, sc] for aid, sc in res.candidates]
        match_status = res.status
        if res.activity_id:
            act = catalog.activities.get(res.activity_id)

    specs = extract_specs(raw)
    if act is not None:
        improved = f"{act.name} — {act.spec_text}"
        # Append any extra distinguishing specs from the drawing text not already in spec_text
        act_specs = extract_specs(act.spec_text)
        extras = []
        if specs.thickness_mm and act_specs.thickness_mm is None:
            extras.append(f"{specs.thickness_mm} mm thick")
        if specs.grade and act_specs.grade is None:
            extras.append(f"grade {specs.grade}")
        if specs.ratio and act_specs.ratio is None:
            extras.append(f"mix {specs.ratio}")
        if specs.steel and act_specs.steel is None:
            extras.append(f"steel {specs.steel}")
        if parsed["deduct"]:
            extras.append("deduction")
        if extras:
            improved = f"{improved} ({', '.join(extras)})"
    else:
        parts = [raw or "Construction work item"]
        spec_tags = []
        if specs.thickness_mm:
            spec_tags.append(f"{specs.thickness_mm} mm")
        if specs.ratio:
            spec_tags.append(f"mix {specs.ratio}")
        if specs.grade:
            spec_tags.append(specs.grade)
        if specs.steel:
            spec_tags.append(specs.steel)
        if spec_tags:
            parts.append(f"[{', '.join(spec_tags)}]")
        improved = " ".join(parts)

    # Alternative items (same element_type or graph variants) so user can swap items/materials in 1 click
    alternatives: List[Dict[str, Any]] = []
    if act is not None:
        seen = {act.activity_id}
        if graph is not None:
            for rel in _links(graph, act.activity_id):
                if rel["relation"] in ("variant_of",) and rel["activity_id"] not in seen:
                    alt = catalog.activities.get(rel["activity_id"])
                    if alt:
                        seen.add(alt.activity_id)
                        alternatives.append({
                            "activity_id": alt.activity_id, "name": alt.name,
                            "unit": alt.unit, "spec_text": alt.spec_text, "relation": rel["relation"],
                        })
        for other in catalog.activities.values():
            if other.activity_id not in seen and other.element_type == act.element_type:
                seen.add(other.activity_id)
                alternatives.append({
                    "activity_id": other.activity_id, "name": other.name,
                    "unit": other.unit, "spec_text": other.spec_text, "relation": "same_element",
                })
                if len(alternatives) >= 8:
                    break

    companions: List[Dict[str, Any]] = []
    if act is not None and graph is not None:
        for rel in _links(graph, act.activity_id):
            if rel["relation"] in ("requires", "often_with", "deducts_from"):
                comp = catalog.activities.get(rel["activity_id"])
                if comp:
                    companions.append({
                        "activity_id": comp.activity_id, "name": comp.name,
                        "unit": comp.unit, "relation": rel["relation"], "note": rel.get("note", ""),
                    })

    return {
        "raw_text": raw,
        "improved_description": improved,
        "suggested_activity_id": act.activity_id if act else None,
        "match_status": match_status,
        "candidates": candidates,
        "unit": act.unit if act else unit,
        "element_type": parsed["element_type"] or (act.element_type if act else None),
        "specs": {
            "thickness_mm": specs.thickness_mm,
            "ratio": specs.ratio,
            "grade": specs.grade,
            "steel": specs.steel,
        },
        "alternatives": alternatives,
        "companions": companions,
    }


def compute_preview_delta(before: Optional[Dict[str, Any]], after: Dict[str, Any]) -> Dict[str, Any]:
    """Compute real-time BOQ cost & BOM material deltas between two preview snapshots."""
    if not before:
        return {"has_delta": False, "total_delta": 0.0, "boq_deltas": [], "bom_deltas": []}

    b_total = float(before.get("total", 0.0))
    a_total = float(after.get("total", 0.0))
    total_delta = round(a_total - b_total, 2)

    b_boq = {l["activity_id"]: l for l in before.get("boq", [])}
    a_boq = {l["activity_id"]: l for l in after.get("boq", [])}
    boq_deltas = []
    for aid in sorted(set(b_boq) | set(a_boq)):
        old = b_boq.get(aid)
        new = a_boq.get(aid)
        old_qty = float(old["quantity"]) if old else 0.0
        new_qty = float(new["quantity"]) if new else 0.0
        old_amt = float(old["amount"]) if old else 0.0
        new_amt = float(new["amount"]) if new else 0.0
        if abs(new_qty - old_qty) > 1e-6 or abs(new_amt - old_amt) > 1e-6:
            src = new or old
            boq_deltas.append({
                "activity_id": aid,
                "name": src["name"],
                "unit": src["unit"],
                "qty_delta": round(new_qty - old_qty, 3),
                "amount_delta": round(new_amt - old_amt, 2),
            })

    b_bom = before.get("bom", {})
    a_bom = after.get("bom", {})
    bom_deltas = []
    for key in sorted(set(b_bom) | set(a_bom)):
        old_v = float(b_bom.get(key, 0.0))
        new_v = float(a_bom.get(key, 0.0))
        if abs(new_v - old_v) > 1e-6:
            mat, unit = key.split("|", 1) if "|" in key else (key, "")
            bom_deltas.append({
                "material": mat,
                "unit": unit,
                "old_qty": round(old_v, 3),
                "new_qty": round(new_v, 3),
                "delta": round(new_v - old_v, 3),
            })

    return {
        "has_delta": bool(boq_deltas or bom_deltas or abs(total_delta) > 1e-6),
        "total_delta": total_delta,
        "boq_deltas": boq_deltas,
        "bom_deltas": bom_deltas,
    }


class PostTrainingStore:
    """Append-only JSONL + JSON curation store for base-model post-training examples."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()

    def _read_all(self) -> List[Dict[str, Any]]:
        if not self.path.is_file():
            return []
        with self.path.open("r", encoding="utf-8") as fh:
            return json.load(fh)

    def _write_all(self, rows: List[Dict[str, Any]]) -> None:
        fd, tmp = tempfile.mkstemp(prefix=".learning_", suffix=".json", dir=self.path.parent, text=True)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(rows, fh, indent=2, default=str)
            os.replace(tmp, self.path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    def add(self, task_type: str, actor: str, prompt_input: Dict[str, Any],
            target_output: Dict[str, Any], project_id: Optional[str] = None,
            metadata: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        rec = {
            "id": f"TRN-{uuid.uuid4().hex[:8].upper()}",
            "ts": _now(),
            "task_type": task_type,
            "status": "pending_curation",
            "actor": actor,
            "project_id": project_id,
            "input": prompt_input,
            "output": target_output,
            "metadata": metadata or {},
        }
        with self.lock:
            rows = self._read_all()
            rows.append(rec)
            self._write_all(rows)
        return rec

    def list(self, status: Optional[str] = None, task_type: Optional[str] = None) -> List[Dict[str, Any]]:
        with self.lock:
            rows = self._read_all()
        if status:
            rows = [r for r in rows if r.get("status") == status]
        if task_type:
            rows = [r for r in rows if r.get("task_type") == task_type]
        return list(reversed(rows))

    def curate(self, rec_id: str, status: str, curator: str, note: str = "") -> Dict[str, Any]:
        if status not in ("approved", "rejected", "pending_curation"):
            raise ValueError("Invalid curation status")
        with self.lock:
            rows = self._read_all()
            for r in rows:
                if r["id"] == rec_id:
                    r["status"] = status
                    r["curated_by"] = curator
                    r["curated_at"] = _now()
                    if note:
                        r["curation_note"] = note
                    self._write_all(rows)
                    return r
        raise KeyError(rec_id)

    def export_jsonl(self, only_approved: bool = False) -> str:
        with self.lock:
            rows = self._read_all()
        if only_approved:
            rows = [r for r in rows if r.get("status") == "approved"]
        lines = []
        for r in rows:
            sft_record = {
                "id": r["id"],
                "task_type": r["task_type"],
                "status": r["status"],
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "You are a construction quantity-surveying assistant. "
                            "Standardize drawing callouts, extract exact dimensions, and link to catalog activities without guessing."
                        ),
                    },
                    {"role": "user", "content": json.dumps(r["input"], ensure_ascii=False)},
                    {"role": "assistant", "content": json.dumps(r["output"], ensure_ascii=False)},
                ],
                "metadata": r.get("metadata", {}),
            }
            lines.append(json.dumps(sft_record, ensure_ascii=False))
        return "\n".join(lines) + ("\n" if lines else "")
