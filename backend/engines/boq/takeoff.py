"""Turn a shape drawn on a PDF page into one measurement row. Points are in PDF points, scale is metres per point."""
from __future__ import annotations

import math
import uuid
from typing import List, Literal, Optional

from pydantic import BaseModel, Field

from . import formula
from .extractor import align_dimensions_for_formula
from .specs import extract_specs


class TakeoffError(ValueError):
    pass


class MarkInput(BaseModel):
    page_num: int = Field(ge=0)
    kind: Literal["line", "area", "count"]
    points: List[List[float]] = Field(max_length=2000)
    activity_id: Optional[str] = Field(default=None, max_length=32)
    measure_as: Optional[Literal["cum", "sqm", "m", "kg", "nos"]] = None
    description: str = Field(default="", max_length=500)
    item_name: str = Field(default="", max_length=120)
    element_type: str = Field(default="", max_length=64)
    length: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    breadth: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    height: float = Field(default=0, ge=0, allow_inf_nan=False)
    dia_mm: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    replicas: int = Field(default=1, ge=1, le=100000)
    sides: int = Field(default=1, ge=1, le=10)
    deduct: bool = False
    extraction_source: str = Field(default="drawn", max_length=40)


def _orientation(a: list[float], b: list[float], c: list[float]) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _segments_intersect(a: list[float], b: list[float],
                        c: list[float], d: list[float]) -> bool:
    o1, o2 = _orientation(a, b, c), _orientation(a, b, d)
    o3, o4 = _orientation(c, d, a), _orientation(c, d, b)
    return o1 * o2 < 0 and o3 * o4 < 0


def _simple_polygon(points: list[list[float]]) -> bool:
    count = len(points)
    for i in range(count):
        for j in range(i + 1, count):
            if j == i + 1 or (i == 0 and j == count - 1):
                continue
            if _segments_intersect(points[i], points[(i + 1) % count],
                                   points[j], points[(j + 1) % count]):
                return False
    return True


def _measurement_from_annotation(data: MarkInput, act, points: list[list[float]],
                                 scale: float) -> tuple[dict, dict]:
    unit = act.unit if act else (data.measure_as or ("m" if data.kind == "line" else ("nos" if data.kind == "count" else "sqm")))
    if data.kind == "line" and len(points) < 2:
        raise TakeoffError("A length measurement needs at least two points")
    if data.kind == "area" and len(points) < 3:
        raise TakeoffError("An area measurement needs at least three points")
    if data.kind == "area" and not _simple_polygon(points):
        raise TakeoffError("Area polygon edges must not cross")
    if data.kind == "count" and not points:
        raise TakeoffError("Add at least one count marker")

    formula_variables = formula.validate(act.formula) if act else {"N", "L", "B", "H"}
    title = data.item_name.strip() or (act.name if act else (data.description.strip()[:40] or "Annotated Item"))
    specs = extract_specs(f"{data.description} {act.spec_text if act else ''}")
    thk_m = round(specs.thickness_mm / 1000.0, 4) if specs.thickness_mm else None

    if data.kind == "line":
        geom_len = sum(math.dist(points[i], points[i + 1]) for i in range(len(points) - 1)) * scale if scale > 0 else None
        length = data.length if (data.length is not None and data.length > 0) else geom_len
        if not length or length <= 0:
            raise TakeoffError("Set page scale or provide length > 0")
        b_val = data.breadth if (data.breadth is not None and data.breadth > 0) else (thk_m if unit == "cum" else None)
        h_val = data.height if data.height > 0 else None
        values = {
            "N": data.replicas,
            "L": round(length, 4),
            "B": round(b_val, 4) if b_val is not None else None,
            "H": round(h_val, 4) if h_val is not None else None,
            "D": data.dia_mm,
        }
        label = f"{title}: {length * data.replicas:.3f} m"
        mid_idx = len(points) // 2
        pos = [(points[mid_idx - 1][0] + points[mid_idx][0]) / 2, (points[mid_idx - 1][1] + points[mid_idx][1]) / 2]
    elif data.kind == "area":
        if (data.length is None or data.breadth is None) and (not math.isfinite(scale) or scale <= 0):
            raise TakeoffError("Set a page scale or extract dimensions before measuring area")
        if scale > 0:
            signed = sum(points[i][0] * points[(i + 1) % len(points)][1]
                         - points[(i + 1) % len(points)][0] * points[i][1]
                         for i in range(len(points)))
            area = abs(signed) / 2 * scale * scale
            perim = sum(math.dist(points[i], points[(i + 1) % len(points)]) for i in range(len(points))) * scale
        else:
            area = (data.length or 0) * (data.breadth or 1.0)
            perim = 2 * ((data.length or 0) + (data.breadth or 0))
        if area <= 0:
            raise TakeoffError("The area must be greater than zero")

        inferred_h = data.height if data.height > 0 else (thk_m if unit == "cum" else None)
        if unit == "m":
            l_val = round(data.length, 4) if (data.length and data.length > 0) else round(perim, 4)
            b_val = None
            label = f"{title}: {l_val * data.replicas:.3f} m"
        else:
            l_val = round(data.length, 4) if (data.length and data.breadth) else round(area, 4)
            b_val = round(data.breadth, 4) if (data.length and data.breadth) else 1.0
            label = f"{title}: {area * data.replicas:.3f} {unit}"
        values = {
            "N": data.replicas,
            "L": l_val,
            "B": b_val,
            "H": round(inferred_h, 4) if inferred_h is not None else None,
            "D": data.dia_mm,
        }
        if "H" in formula_variables and "B" not in formula_variables and unit == "sqm":
            # A marked face (plaster, paint): the area is already L x H, so H must not multiply it again.
            values["H"], values["B"] = values["B"], None
        pos = [sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points)]
    else:
        quantity = len(points) * data.replicas
        values = {
            "N": quantity,
            "L": round(data.length, 4) if (data.length is not None and data.length > 0) else None,
            "B": round(data.breadth, 4) if (data.breadth is not None and data.breadth > 0) else (thk_m if unit == "cum" else None),
            "H": round(data.height, 4) if data.height > 0 else None,
            "D": data.dia_mm,
        }
        label = f"{title}: {quantity:g} nos"
        pos = points[0]

    item_id = f"PDF-{uuid.uuid4().hex[:8].upper()}"
    row = {
        "item_id": item_id,
        "description": data.description.strip() or (f"{act.name} — {act.spec_text}" if act else title),
        "measure_as": unit,
        "element_type": data.element_type or (act.element_type if act else None),
        "nos": values["N"],
        "length": values["L"] if "L" in formula_variables else None,
        "breadth": values["B"] if "B" in formula_variables else None,
        "height": values["H"] if "H" in formula_variables else None,
        "dia_mm": values["D"] if "D" in formula_variables else None,
        "sides": data.sides,
        "deduct": data.deduct,
        "activity_id": act.activity_id if act else None,
        "source": data.extraction_source or "pdf",
        "page_num": data.page_num,
    }
    if act is not None:
        row = align_dimensions_for_formula(row, act.formula)

    annotation = {
        "id": item_id,
        "kind": data.kind,
        "points": points,
        "label": label,
        "label_pos": pos,
        "audit_status": "pending",
        "audit_note": "",
        "audited_by": "",
        "audited_at": "",
    }
    return row, annotation
