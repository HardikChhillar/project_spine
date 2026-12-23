"""Extract scales, PDF annotations, vector geometry, and dimension text from construction drawings."""
from __future__ import annotations

import math
import re
import uuid
from typing import Any, Dict, List, Optional, Tuple

import pymupdf as fitz

from .matcher import Matcher
from .models import Query
from .specs import extract_specs

# 1 PDF point = 1/72 inch = 0.0254/72 m
PT_TO_METRE = 0.0254 / 72.0

_UNIT_KEYWORDS: List[Tuple[str, str, str]] = [
    # Formwork first: "shuttering for beam sides" is not a beam.
    ("shuttering", "sqm", "formwork"),
    ("centering", "sqm", "formwork"),
    ("formwork", "sqm", "formwork"),
    ("excavation", "cum", "foundation"),
    ("pcc", "cum", "foundation"),
    ("footing", "cum", "footing"),
    ("column", "cum", "column"),
    ("plinth beam", "cum", "beam"),
    ("beam", "cum", "beam"),
    ("slab", "cum", "slab"),
    ("brick", "cum", "wall"),
    ("masonry", "cum", "wall"),
    ("wall", "cum", "wall"),
    ("partition", "sqm", "wall"),
    ("plaster", "sqm", "wall"),
    ("tile", "sqm", "floor"),
    ("flooring", "sqm", "floor"),
    ("waterproofing", "sqm", "roof"),
    ("paint", "sqm", "wall"),
    ("emulsion", "sqm", "wall"),
    ("door", "sqm", "opening"),
    ("window", "sqm", "opening"),
    ("skirting", "m", "floor"),
    ("pipe", "m", "plumbing"),
    ("cpvc", "m", "plumbing"),
    ("conduit", "m", "electrical"),
    ("tmt", "kg", "reinforcement"),
    ("rebar", "kg", "reinforcement"),
    ("reinforcement", "kg", "reinforcement"),
    ("water closet", "nos", "fixture"),
    ("wc", "nos", "fixture"),
    ("cistern", "nos", "fixture"),
    ("light point", "nos", "electrical"),
    ("wiring", "nos", "electrical"),
    ("switch", "nos", "electrical"),
]

_DEDUCT_WORDS = ("deduct", "opening", "cutout", "void", "door", "window")


def _to_metres(val: float, unit: Optional[str]) -> float:
    u = (unit or "").lower().strip()
    if u == "mm":
        return round(val / 1000.0, 4)
    if u == "cm":
        return round(val / 100.0, 4)
    if u in ("ft", "'"):
        return round(val * 0.3048, 4)
    if u in ("in", "inch", "inches", '"'):
        return round(val * 0.0254, 4)
    if u == "m":
        return round(val, 4)
    # Heuristic when unit omitted: >= 50 is almost certainly millimetres in architectural drawings
    if val >= 50:
        return round(val / 1000.0, 4)
    return round(val, 4)


def parse_dimension_text(text: str, preferred_unit: Optional[str] = None) -> Dict[str, Any]:
    """Parse L, B, H, diameter, count, sides, deduction flag, and element hint from drawing text."""
    raw = " ".join((text or "").split())
    low = raw.lower()
    specs = extract_specs(raw)

    nos: Optional[float] = None
    m_nos = re.search(r"\b(\d+)\s*(?:nos\.?|no\.?|pcs|units?)\b", low) or re.search(
        # "qty: 4" or "column x 4", but never the "x 4" inside a size such as "4.30 x 4.30"
        r"\bqty[:\s]*(\d+)\b(?!\.\d)|(?<![\d.])(?<![\dm]\s)\bx\s*(\d+)\b(?!\.\d)(?!\s*[x×*]\s*\d)", low)
    if m_nos:
        nos = float(next(g for g in m_nos.groups() if g))

    # Match 3D dimensions: L x B x H [mm|m]
    length = breadth = height = None
    m3 = re.search(
        r"(\d+(?:\.\d+)?)\s*(mm|cm|m)?\s*[x×*]\s*(\d+(?:\.\d+)?)\s*(mm|cm|m)?\s*[x×*]\s*(\d+(?:\.\d+)?)\s*(mm|cm|m)?",
        low,
    )
    if m3:
        shared_u = m3.group(6) or m3.group(4) or m3.group(2)
        length = _to_metres(float(m3.group(1)), m3.group(2) or shared_u)
        breadth = _to_metres(float(m3.group(3)), m3.group(4) or shared_u)
        height = _to_metres(float(m3.group(5)), m3.group(6) or shared_u)
    else:
        m2 = re.search(
            r"(\d+(?:\.\d+)?)\s*(mm|cm|m)?\s*[x×*]\s*(\d+(?:\.\d+)?)\s*(mm|cm|m)?",
            low,
        )
        if m2:
            shared_u = m2.group(4) or m2.group(2)
            # Avoid mis-parsing tile sizes like 600x600 as room dimensions when text says tile/flooring
            v1, v2 = float(m2.group(1)), float(m2.group(3))
            is_tile_size = ("tile" in low or "vitrified" in low) and v1 in (300, 600, 800, 1200) and v2 == v1
            if not is_tile_size:
                length = _to_metres(v1, m2.group(2) or shared_u)
                breadth = _to_metres(v2, m2.group(4) or shared_u)

    # Explicit H= / height / thickness
    m_h = re.search(r"\b(?:h|ht|height|depth|thk|thick(?:ness)?)\s*[:=]?\s*(\d+(?:\.\d+)?)\s*(mm|cm|m)?\b", low)
    if m_h and height is None:
        height = _to_metres(float(m_h.group(1)), m_h.group(2))

    # Explicit L= / B=
    m_l = re.search(r"\b(?:l|len|length|span)\s*[:=]?\s*(\d+(?:\.\d+)?)\s*(mm|cm|m)?\b", low)
    if m_l and length is None:
        length = _to_metres(float(m_l.group(1)), m_l.group(2))
    m_b = re.search(r"\b(?:b|w|width|breadth)\s*[:=]?\s*(\d+(?:\.\d+)?)\s*(mm|cm|m)?\b", low)
    if m_b and breadth is None:
        breadth = _to_metres(float(m_b.group(1)), m_b.group(2))

    # Standalone linear dimension like "10.00 m" or "18 m"
    if length is None:
        m_lin = re.search(r"\b(\d+(?:\.\d+)?)\s*m\b(?!m)", low)
        if m_lin:
            length = round(float(m_lin.group(1)), 4)

    # Diameter (e.g. Ø12, 12mm dia)
    dia_mm = None
    m_dia = re.search(r"(?:ø|dia(?:meter)?\s*[:=]?\s*)(\d+(?:\.\d+)?)\s*(?:mm)?", low)
    if not m_dia:
        m_dia = re.search(r"\b(\d+(?:\.\d+)?)\s*mm\s*dia\b", low)
    if m_dia:
        dia_mm = float(m_dia.group(1))

    # Sides
    sides = None
    if "both sides" in low or "2 sides" in low or "two sides" in low:
        sides = 2

    # Element type & unit inference
    element_type = None
    inferred_unit = preferred_unit
    for kw, unit, elem in _UNIT_KEYWORDS:
        if re.search(rf"\b{re.escape(kw)}\b", low):
            element_type = elem
            if not inferred_unit:
                inferred_unit = unit
            break

    # Apply thickness to wall breadth or slab height if helpful and not yet set
    if specs.thickness_mm and element_type in ("wall", "slab", "footing", "foundation"):
        thk_m = round(specs.thickness_mm / 1000.0, 4)
        if element_type == "wall" and breadth is None and inferred_unit == "cum":
            breadth = thk_m
        elif element_type in ("slab", "foundation", "footing") and height is None and inferred_unit == "cum":
            height = thk_m

    # Partition walls (4.5 inch / 115mm) are often measured in sqm
    if element_type == "wall" and "partition" in low and not preferred_unit:
        inferred_unit = "sqm"

    # For elevation/vertical sqm items (plaster, paint, formwork, opening, partition),
    # a 2D "L x H" expression places the second number in breadth initially — move to height
    if inferred_unit == "sqm" and element_type in ("wall", "formwork", "opening") and length is not None and breadth is not None and height is None:
        height = breadth
        breadth = None

    deduct = any(w in low for w in _DEDUCT_WORDS)
    # Doors/windows are deductions only if explicitly marked or paired with wall/plaster context;
    # keep deduct True only when "deduct"/"opening"/"cutout"/"void" appears unless overridden
    deduct_hint = any(w in low for w in ("deduct", "opening", "cutout", "void"))

    return {
        "raw": raw,
        "nos": nos,
        "length": length,
        "breadth": breadth,
        "height": height,
        "dia_mm": dia_mm,
        "sides": sides,
        "deduct": deduct_hint,
        "deduct_candidate": deduct,
        "element_type": element_type,
        "measure_as": inferred_unit or "sqm",
        "specs": specs,
    }


def _collect_text_spans(page: fitz.Page) -> List[Dict[str, Any]]:
    spans: List[Dict[str, Any]] = []
    data = page.get_text("dict")
    for block in data.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            line_text_parts = []
            bbox = list(line.get("bbox", [0, 0, 0, 0]))
            for sp in line.get("spans", []):
                t = (sp.get("text") or "").strip()
                if t:
                    line_text_parts.append(t)
            joined = " ".join(line_text_parts).strip()
            if joined:
                spans.append({
                    "text": joined,
                    "bbox": bbox,
                    "cx": (bbox[0] + bbox[2]) / 2.0,
                    "cy": (bbox[1] + bbox[3]) / 2.0,
                })
    return spans


def _point_segment_distance(point: Tuple[float, float],
                            start: Tuple[float, float],
                            end: Tuple[float, float]) -> float:
    dx, dy = end[0] - start[0], end[1] - start[1]
    if dx == 0 and dy == 0:
        return math.dist(point, start)
    fraction = max(0.0, min(1.0, (
        (point[0] - start[0]) * dx + (point[1] - start[1]) * dy
    ) / (dx * dx + dy * dy)))
    nearest = (start[0] + fraction * dx, start[1] + fraction * dy)
    return math.dist(point, nearest)


def _inside_polygon(point: Tuple[float, float], polygon: List[List[float]]) -> bool:
    inside = False
    x, y = point
    for i, current in enumerate(polygon):
        previous = polygon[i - 1]
        start, end = (previous[0], previous[1]), (current[0], current[1])
        if _point_segment_distance(point, start, end) <= 1e-6:
            return True
        if (current[1] > y) != (previous[1] > y):
            crossing_x = (previous[0] - current[0]) * (y - current[1]) / (
                previous[1] - current[1]
            ) + current[0]
            if x < crossing_x:
                inside = not inside
    return inside


def detect_scale(page: fitz.Page) -> List[Dict[str, Any]]:
    """Detect scale ratios (e.g. SCALE 1:100) or calibrated dimension lines from a PDF page."""
    candidates: List[Dict[str, Any]] = []
    seen_scales: set[float] = set()
    full_text = page.get_text("text") or ""

    # 1. Explicit scale text like "SCALE 1:100" or "1 : 50"
    for m in re.finditer(r"(?:scale\s*[:=]?\s*)?1\s*:\s*(10|20|25|50|75|100|125|150|200|250|500|1000)\b", full_text, re.I):
        ratio = int(m.group(1))
        scale = round(PT_TO_METRE * ratio, 8)
        if round(scale, 6) not in seen_scales:
            seen_scales.add(round(scale, 6))
            candidates.append({
                "label": f"Scale 1:{ratio}",
                "scale": scale,
                "ratio": ratio,
                "source": "scale_text",
                "confidence": 0.92 if "scale" in m.group(0).lower() else 0.72,
            })

    # 2. Scale bar / calibrated line heuristic: horizontal/vertical drawing line near a "X.XX m" label
    spans = _collect_text_spans(page)
    drawings = page.get_drawings()
    for sp in spans:
        m = re.fullmatch(r"(?:scale\s*bar\s*[:=]?\s*)?(\d+(?:\.\d+)?)\s*m", sp["text"].strip(), re.I)
        if not m:
            continue
        meters = float(m.group(1))
        if not 0.5 <= meters <= 100:
            continue
        sx0, sy0, sx1, sy1 = sp["bbox"]
        for d in drawings:
            for item in d.get("items", []):
                if item[0] != "l":
                    continue
                p1, p2 = item[1], item[2]
                pt_len = math.hypot(p2.x - p1.x, p2.y - p1.y)
                if pt_len < 20:
                    continue
                is_horiz = abs(p1.y - p2.y) < 3 and abs(p1.x - p2.x) >= 20
                if not is_horiz:
                    continue
                mx, my = (p1.x + p2.x) / 2.0, (p1.y + p2.y) / 2.0
                if abs(mx - sp["cx"]) < max(pt_len, 80) and abs(my - sp["cy"]) < 36:
                    scale = round(meters / pt_len, 8)
                    if round(scale, 6) not in seen_scales:
                        seen_scales.add(round(scale, 6))
                        candidates.append({
                            "label": f"Calibrated {meters:g} m bar ({pt_len:.1f} pt)",
                            "scale": scale,
                            "points": [[round(p1.x, 2), round(p1.y, 2)], [round(p2.x, 2), round(p2.y, 2)]],
                            "known_distance": meters,
                            "source": "scale_bar",
                            "confidence": 0.96,
                        })

    candidates.sort(key=lambda c: c["confidence"], reverse=True)
    return candidates


def _match_activity(matcher: Optional[Matcher], description: str, unit: str,
                    element_type: Optional[str]) -> Dict[str, Any]:
    if matcher is None or not description.strip():
        return {"suggested_activity_id": None, "match_status": "review", "candidates": []}
    res = matcher.match(Query(description, unit, element_type))
    if res.status == "no_match" and element_type:
        # Retry without strict element_type filter so user still gets useful suggestions
        res = matcher.match(Query(description, unit, None))
    return {
        "suggested_activity_id": res.activity_id,
        "match_status": res.status,
        "candidates": [[aid, score] for aid, score in res.candidates],
    }


def extract_region(page: fitz.Page, points: List[List[float]], kind: str,
                   scale: float, matcher: Optional[Matcher] = None,
                   preferred_unit: Optional[str] = None) -> Dict[str, Any]:
    """Extract text, printed dimensions, geometry measurements, and top catalog match inside an annotated region."""
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    pad = 14.0
    spans = _collect_text_spans(page)
    if kind == "area" and len(points) >= 3:
        inside = [sp for sp in spans if _inside_polygon((sp["cx"], sp["cy"]), points)]
    elif kind == "count":
        inside = [
            sp for sp in spans
            if any(math.dist((sp["cx"], sp["cy"]), (x, y)) <= pad for x, y in points)
        ]
    elif kind == "line" and len(points) >= 2:
        inside = [
            sp for sp in spans
            if any(
                _point_segment_distance(
                    (sp["cx"], sp["cy"]),
                    (points[i][0], points[i][1]),
                    (points[i + 1][0], points[i + 1][1]),
                ) <= pad
                for i in range(len(points) - 1)
            )
        ]
    else:
        inside = []
    # Sort top-to-bottom, left-to-right
    inside.sort(key=lambda s: (round(s["cy"] / 6), s["cx"]))
    raw_text = " ".join(s["text"] for s in inside).strip()
    parsed = parse_dimension_text(raw_text, preferred_unit=preferred_unit)

    geom_length = geom_breadth = geom_area = geom_perimeter = None
    notes: List[str] = []
    if scale and scale > 0:
        if kind == "line" and len(points) >= 2:
            geom_length = round(
                sum(math.dist(points[i], points[i + 1]) for i in range(len(points) - 1)) * scale, 3
            )
            notes.append(f"Geometry length ({len(points)} pts): {geom_length} m")
        elif kind == "area" and len(points) >= 3:
            signed = sum(
                points[i][0] * points[(i + 1) % len(points)][1]
                - points[(i + 1) % len(points)][0] * points[i][1]
                for i in range(len(points))
            )
            geom_area = round(abs(signed) / 2.0 * scale * scale, 3)
            geom_perimeter = round(
                sum(math.dist(points[i], points[(i + 1) % len(points)]) for i in range(len(points))) * scale, 3
            )
            bw = round((max(xs) - min(xs)) * scale, 3)
            bh = round((max(ys) - min(ys)) * scale, 3)
            geom_length, geom_breadth = max(bw, bh), min(bw, bh)
            notes.append(f"Geometry area: {geom_area} sqm (perim {geom_perimeter} m)")

    if preferred_unit:
        unit = preferred_unit
    elif raw_text:
        unit = parsed["measure_as"]
    elif kind == "line":
        unit = "m"
    elif kind == "count":
        unit = "nos"
    else:
        unit = "sqm"

    if kind == "area" and unit == "m" and geom_perimeter is not None:
        length = geom_perimeter
        breadth = None
    else:
        length = geom_length if geom_length is not None else parsed["length"]
        breadth = geom_breadth if (kind == "area" and geom_breadth is not None and unit in ("sqm", "cum")) else parsed["breadth"]
        if kind == "area" and geom_area is not None and unit in ("sqm", "cum") \
                and not math.isclose(geom_area, geom_length * geom_breadth, rel_tol=1e-3, abs_tol=1e-3):
            # Irregular polygon: store exact polygon area as length and breadth=1.0
            length, breadth = geom_area, 1.0
    height = parsed["height"]
    nos = 1.0 if kind == "count" else (parsed["nos"] if parsed["nos"] is not None else 1.0)
    sides = parsed["sides"] or 1

    if parsed["raw"]:
        notes.append(f"Extracted text: {parsed['raw'][:120]}")

    # Build a clean item_name (first short label without trailing dims if possible)
    item_name = ""
    if inside:
        first_line = inside[0]["text"]
        item_name = first_line[:60]

    match_info = _match_activity(matcher, raw_text, unit, parsed["element_type"])
    return {
        "raw_text": raw_text,
        "item_name": item_name,
        "description": raw_text,
        "measure_as": unit,
        "element_type": parsed["element_type"],
        "nos": nos,
        "length": length,
        "breadth": breadth,
        "height": height,
        "dia_mm": parsed["dia_mm"],
        "sides": sides,
        "deduct": parsed["deduct"],
        "geom_area": geom_area,
        "geom_length": geom_length,
        "geom_perimeter": geom_perimeter,
        "extraction_notes": notes,
        **match_info,
    }


def align_dimensions_for_formula(row: Dict[str, Any], activity_formula: str) -> Dict[str, Any]:
    """Ensure L/B/H slots match the target activity's formula variables without manual re-typing."""
    from . import formula as _formula
    needed = _formula.validate(activity_formula)
    out = dict(row)
    if "H" in needed and "B" not in needed and out.get("height") is None and out.get("breadth") is not None:
        out["height"] = out["breadth"]
        out["breadth"] = None
    elif "B" in needed and "H" not in needed and out.get("breadth") is None and out.get("height") is not None:
        out["breadth"] = out["height"]
        out["height"] = None
    if "B" in needed and out.get("breadth") is None and "L" in needed and out.get("length") is not None and len(needed) == 3:
        # e.g. polygon area stored in length
        pass
    return out


def _should_skip_callout(text: str) -> bool:
    low = text.lower().strip()
    if len(low) < 4:
        return True
    if re.fullmatch(r"scale\s*[:=]?\s*1\s*:\s*\d+", low):
        return True
    if re.fullmatch(r"\d+(?:\.\d+)?\s*(?:m|mm|cm)", low):
        return True
    if any(skip in low for skip in ("drawing no", "sheet ", "checked by", "approved by", "north", "legend", "general notes")):
        return True
    return False


def extract_page_suggestions(page: fitz.Page, scale: float = 0.0,
                             matcher: Optional[Matcher] = None) -> Dict[str, Any]:
    """Scan a PDF page for existing PDF annotations and dimension/element callouts."""
    scale_candidates = detect_scale(page)
    effective_scale = scale or (scale_candidates[0]["scale"] if scale_candidates else 0.0)
    suggestions: List[Dict[str, Any]] = []

    # 1. Existing PDF annotations (from Bluebeam / AutoCAD / Acrobat)
    for annot in page.annots() or []:
        info = annot.info or {}
        contents = (info.get("content") or info.get("subject") or "").strip()
        rect = annot.rect
        atype = annot.type[1] if annot.type else "Square"
        vertices = annot.vertices
        if atype in ("Line", "PolyLine") and vertices and len(vertices) >= 2:
            pts = [[round(p[0], 2), round(p[1], 2)] for p in vertices[:2]]
            kind = "line"
        elif atype in ("Polygon",) and vertices and len(vertices) >= 3:
            pts = [[round(p[0], 2), round(p[1], 2)] for p in vertices]
            kind = "area"
        else:
            pts = [
                [round(rect.x0, 2), round(rect.y0, 2)],
                [round(rect.x1, 2), round(rect.y0, 2)],
                [round(rect.x1, 2), round(rect.y1, 2)],
                [round(rect.x0, 2), round(rect.y1, 2)],
            ]
            kind = "area"

        extracted = extract_region(page, pts, kind, effective_scale, matcher=matcher)
        if contents and contents not in extracted["description"]:
            extracted["description"] = f"{contents} — {extracted['description']}".strip(" —")
            extracted["item_name"] = contents[:60]
            parsed = parse_dimension_text(extracted["description"])
            extracted.update({
                k: parsed[k] for k in ("nos", "length", "breadth", "height", "dia_mm", "sides", "deduct", "element_type")
                if parsed[k] is not None
            })
            extracted.update(_match_activity(matcher, extracted["description"], extracted["measure_as"], extracted["element_type"]))

        suggestions.append({
            "suggestion_id": f"EXT-{uuid.uuid4().hex[:6].upper()}",
            "source_type": "pdf_annot",
            "kind": kind,
            "points": pts,
            "bbox": [round(rect.x0, 2), round(rect.y0, 2), round(rect.x1, 2), round(rect.y1, 2)],
            **extracted,
        })

    # 2. Text callouts that combine construction element/spec keywords or explicit dimensions
    spans = _collect_text_spans(page)
    for sp in spans:
        txt = sp["text"]
        if _should_skip_callout(txt):
            continue
        parsed = parse_dimension_text(txt)
        has_dims = any(v is not None for v in (parsed["length"], parsed["breadth"], parsed["height"], parsed["dia_mm"], parsed["nos"]))
        has_elem = parsed["element_type"] is not None
        if not (has_elem and (has_dims or parsed["specs"].thickness_mm or parsed["specs"].grade or parsed["specs"].ratio)):
            continue
        x0, y0, x1, y1 = sp["bbox"]
        # Create a small visible callout box around the text
        pad = 6.0
        pts = [
            [round(x0 - pad, 2), round(y0 - pad, 2)],
            [round(x1 + pad, 2), round(y0 - pad, 2)],
            [round(x1 + pad, 2), round(y1 + pad, 2)],
            [round(x0 - pad, 2), round(y1 + pad, 2)],
        ]
        kind = "count" if parsed["measure_as"] == "nos" else ("line" if parsed["measure_as"] == "m" else "area")
        if kind == "line":
            pts = [[round(x0, 2), round(y1 + 4, 2)], [round(x1, 2), round(y1 + 4, 2)]]
        elif kind == "count":
            pts = [[round(sp["cx"], 2), round(sp["cy"], 2)]]

        match_info = _match_activity(matcher, txt, parsed["measure_as"], parsed["element_type"])
        suggestions.append({
            "suggestion_id": f"EXT-{uuid.uuid4().hex[:6].upper()}",
            "source_type": "text_callout",
            "kind": kind,
            "points": pts,
            "bbox": [round(x0 - pad, 2), round(y0 - pad, 2), round(x1 + pad, 2), round(y1 + pad, 2)],
            "raw_text": txt,
            "item_name": txt.split("(")[0].split(":")[0].strip()[:50],
            "description": txt,
            "measure_as": parsed["measure_as"],
            "element_type": parsed["element_type"],
            "nos": parsed["nos"] if parsed["nos"] is not None else 1.0,
            "length": parsed["length"],
            "breadth": parsed["breadth"],
            "height": parsed["height"],
            "dia_mm": parsed["dia_mm"],
            "sides": parsed["sides"] or 1,
            "deduct": parsed["deduct"],
            "extraction_notes": ["Auto-detected from drawing callout text"],
            **match_info,
        })

    return {
        "scale_candidates": scale_candidates,
        "effective_scale": effective_scale,
        "suggestions": suggestions,
    }


def generate_sample_drawing_pdf() -> bytes:
    """Generate a realistic vector construction floor & structural plan PDF at 1:100 scale."""
    doc = fitz.open()
    page = doc.new_page(width=1191, height=842)  # A3 landscape
    # Scale 1:100 => 1 m = 1 / (PT_TO_METRE * 100) = 28.3464567 pt
    px_per_m = 1.0 / (PT_TO_METRE * 100.0)

    def m(val: float) -> float:
        return val * px_per_m

    # Border & Title Block
    page.draw_rect(fitz.Rect(24, 24, 1167, 818), color=(0.15, 0.2, 0.3), width=1.5)
    page.draw_rect(fitz.Rect(830, 700, 1167, 818), color=(0.15, 0.2, 0.3), fill=(0.97, 0.98, 1.0), width=1)
    page.insert_text((845, 724), "RESIDENTIAL PAVILION — FLOOR & STRUCTURAL PLAN", fontsize=10, color=(0.1, 0.15, 0.25))
    page.insert_text((845, 744), "DRAWING NO: A-101 / REV 02", fontsize=9, color=(0.3, 0.35, 0.45))
    page.insert_text((845, 764), "SCALE 1:100", fontsize=10, color=(0.1, 0.35, 0.75))
    page.insert_text((845, 784), "ALL DIMENSIONS IN METRES UNLESS NOTED", fontsize=8, color=(0.35, 0.4, 0.48))

    # Scale Bar (5.00 m)
    sb_x, sb_y = 60, 775
    page.draw_line((sb_x, sb_y), (sb_x + m(5.0), sb_y), color=(0.1, 0.1, 0.1), width=2)
    page.draw_line((sb_x, sb_y - 6), (sb_x, sb_y + 6), color=(0.1, 0.1, 0.1), width=1.5)
    page.draw_line((sb_x + m(5.0), sb_y - 6), (sb_x + m(5.0), sb_y + 6), color=(0.1, 0.1, 0.1), width=1.5)
    page.insert_text((sb_x + m(2.0), sb_y - 10), "5.00 m", fontsize=10, color=(0.1, 0.1, 0.1))

    # Main Room / Slab Outline (10.00 m x 6.00 m) starting at (110, 120)
    ox, oy = 110.0, 120.0
    slab_w, slab_h = m(4.3), m(4.3)
    room2_w, room2_h = m(4.0), m(3.5)

    # Living / Slab Zone (4.30 m x 4.30 m)
    slab_rect = fitz.Rect(ox, oy, ox + slab_w, oy + slab_h)
    page.draw_rect(slab_rect, color=(0.2, 0.25, 0.35), fill=(0.94, 0.96, 1.0), width=2.5)
    page.insert_text((ox + 18, oy + 42), "SLAB S1: RCC M25 slab 4.30 x 4.30 x 0.15 m", fontsize=10, color=(0.1, 0.25, 0.6))
    page.insert_text((ox + 18, oy + 62), "Terrace waterproofing 4.30 x 4.30 m", fontsize=9, color=(0.2, 0.35, 0.55))

    # Bedroom / Flooring Zone (4.00 m x 3.50 m) adjacent
    fx = ox + slab_w + 40
    floor_rect = fitz.Rect(fx, oy, fx + room2_w, oy + room2_h)
    page.draw_rect(floor_rect, color=(0.2, 0.25, 0.35), fill=(0.95, 0.99, 0.96), width=2.5)
    page.insert_text((fx + 14, oy + 40), "ROOM R1: Vitrified tile flooring 600x600", fontsize=10, color=(0.08, 0.45, 0.25))
    page.insert_text((fx + 14, oy + 58), "4.00 x 3.50 m", fontsize=10, color=(0.08, 0.45, 0.25))
    page.insert_text((fx + 14, oy + 78), "Skirting 100mm vitrified 15.0 m", fontsize=9, color=(0.15, 0.4, 0.3))

    # North Brick Wall (10.00 m long)
    wy = oy + slab_h + 70
    page.draw_rect(fitz.Rect(ox, wy, ox + m(10.0), wy + 10), color=(0.6, 0.18, 0.15), fill=(0.9, 0.72, 0.7), width=1.5)
    page.insert_text((ox + 10, wy - 10), "230mm brick wall in cement mortar 1:6, L=10.00 m, H=3.00 m", fontsize=10, color=(0.6, 0.12, 0.1))
    page.insert_text((ox + 10, wy + 26), "12mm cement plaster 1:6 both sides 10.00 x 3.00 m", fontsize=9, color=(0.45, 0.25, 0.1))

    # Door & Window Openings inside North Wall zone
    page.draw_rect(fitz.Rect(ox + m(1.5), wy - 4, ox + m(2.5), wy + 14), color=(0.8, 0.45, 0.0), fill=(1.0, 0.96, 0.85), width=1.5)
    page.insert_text((ox + m(1.0), wy + 48), "Door opening D1 deduct 1.00 x 2.10 m (230mm brick wall)", fontsize=9, color=(0.7, 0.35, 0.0))

    page.draw_rect(fitz.Rect(ox + m(5.0), wy - 4, ox + m(6.5), wy + 14), color=(0.0, 0.45, 0.75), fill=(0.9, 0.97, 1.0), width=1.5)
    page.insert_text((ox + m(4.8), wy + 48), "Window W1 aluminium sliding 2 Nos 1.50 x 1.20 m", fontsize=9, color=(0.0, 0.4, 0.7))

    # 4 Columns at Slab corners
    for cx, cy in [(ox, oy), (ox + slab_w, oy), (ox, oy + slab_h), (ox + slab_w, oy + slab_h)]:
        page.draw_rect(fitz.Rect(cx - 5, cy - 5, cx + 5, cy + 5), color=(0.1, 0.1, 0.1), fill=(0.25, 0.25, 0.3))

    # Structural & MEP Schedule Box on the right
    sx, sy = 760, 120
    page.draw_rect(fitz.Rect(sx, sy, 1140, 560), color=(0.25, 0.3, 0.4), fill=(0.99, 0.99, 1.0), width=1.2)
    page.insert_text((sx + 16, sy + 26), "STRUCTURAL & MEP CALLOUTS", fontsize=11, color=(0.12, 0.18, 0.3))
    callouts = [
        "Excavation for footing in ordinary soil 4 Nos 1.5 x 1.5 x 1.2 m",
        "PCC 1:4:8 below footing 100mm 4 Nos 1.7 x 1.7 x 0.1 m",
        "RCC M25 isolated footing 4 Nos 1.5 x 1.5 x 0.4 m",
        "RCC M25 column 4 Nos 0.3 x 0.3 x 3.0 m",
        "RCC M25 plinth beam 4 Nos 4.0 x 0.23 x 0.45 m",
        "TMT reinforcement Fe500 12mm dia 16 Nos L=3.2 m",
        "Centering and shuttering for beam sides 4 Nos 4.0 x 0.45 m both sides",
        "Interior emulsion paint 2 coat 10.0 x 3.0 m",
        "European water closet with cistern 2 Nos",
        "CPVC pipe 20 mm 18.0 m",
        "Light point wiring 8 Nos",
    ]
    for idx, text in enumerate(callouts):
        page.insert_text((sx + 16, sy + 56 + idx * 34), text, fontsize=9, color=(0.15, 0.2, 0.28))

    out = doc.tobytes()
    doc.close()
    return out
