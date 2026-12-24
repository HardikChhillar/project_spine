"""Rapid visual screening for earthquakes, from RVS_Prediction_Tool_2.0.xlsx.

Score = base of the building type + sum of (value of the answer x weight). The score is placed on the spread of scores found in a
Himachal Pradesh study to give a damage state. It is a first screening. It does not design or check any structural member.

One thing differs from the workbook: its total adds columns D to Q and leaves out R, the storeys. Its own ReadMe says every item counts, so storeys count here.
"""
from __future__ import annotations

import math

SPREAD = {"RC": (106, 15), "Brick": (120, 20), "Stone": (107, 17), "Adobe": (102, 13), "Hybrid": (105, 10)}  # mean (also the base score), sigma
TYPES = {"RC": "Concrete frame (RC)", "Brick": "Load-bearing brick", "Stone": "Stone masonry", "Adobe": "Mud (adobe)", "Hybrid": "Mixed: frame and masonry"}
MASONRY = {"Brick", "Stone", "Adobe"}
# key: (question, weight, {answer: value})
ITEMS: dict[str, tuple[str, int, dict[str, float]]] = {
    "Soil_Type": ("Soil", 8, {"Hard": .5, "Medium": 0, "Soft": -1}),
    "Slope": ("Slope of the land", 5, {"Flat-Mild": 0, "Medium": -.5, "Steep": -1}),
    "Stories": ("Number of storeys", 8, {"<=3": 0, "4-5": -.5, ">=6": -1}),
    "Plan_Irregularity": ("Shape of the plan", 8, {"Regular": 0, "L/T/U or Setbacks": -1}),
    "Vertical_Irregularity": ("Open or weak storey (stilt parking), or heavy upper floor", 15, {"None": 0, "Soft-storey/Mass-irreg": -1}),
    "Pounding": ("Could hit the next building", 10, {"No": 0, "Yes": -1}),
    "Short_Columns": ("Short columns (part-height walls between columns, split levels)", 12, {"No": 0, "Yes": -1}),
    "Heavy_Overhangs": ("Heavy overhangs", 6, {"No": 0, "Yes": -1}),
    "Diaphragm": ("Floors and roof", 6, {"Rigid": 0, "Semi-rigid": -.5, "Flexible": -1}),
    "Horizontal_Bands": ("Concrete bands in the walls", 10, {"NA": 0, "None": -1, "Lintel": -.5, "Lintel+Roof": 0, "Complete": .5}),
    "Corner_Openings": ("Doors or windows close to a corner", 6, {"No": 0, "Yes": -1}),
    "Substantial_Openings": ("Too much opening in one wall", 5, {"No": 0, "Yes": -.5}),
    "Construction_Quality": ("Construction quality", 10, {"Good": 0, "Moderate": -.5, "Poor": -1}),
    "Min_Column_Size_mm": ("Smallest column side", 10, {">450": .5, "300-450": 0, "<300": -1}),
}
STATES = ["No damage", "Slight", "Moderate", "Severe", "Collapse"]
GRADES = dict(zip(STATES, "ABCDE"))
# IS 4326:1993. Table 2: building category for an ordinary house (importance 1.0). Table 4: least distance of an opening from the inside
# corner (mm), and the most opening in a wall for 1, 2 and 3-4 storeys. Written for bearing walls; used here as the yardstick for every type.
CATEGORY = {"II": "B", "III": "C", "IV": "D", "V": "E"}
CORNER = {"B": 0, "C": 230, "D": 450, "E": 450}
OPEN = {"B": (.60, .50, .42), "C": (.55, .46, .37), "D": (.50, .42, .33), "E": (.50, .42, .33)}
NOTCH = .15  # IS 4326 cl. 4.4.3: a projection up to 15 to 20 percent of the side need not be separated


def storeys_band(n: int) -> str:
    return "<=3" if n <= 3 else "4-5" if n <= 5 else ">=6"


def state_of(kind: str, score: float) -> str:
    """The workbook's column X: a score exactly on a limit falls in the worse state."""
    mean, s = SPREAD[kind]
    for limit, name in ((mean - 2 * s, "Collapse"), (mean - s, "Severe"), (mean, "Moderate"), (mean + s, "Slight")):
        if score <= limit:
            return name
    return "No damage"


def applies(kind: str, key: str) -> bool:
    """Bands belong to masonry. Column size belongs to frames."""
    return not (key == "Horizontal_Bands" and kind not in MASONRY or key == "Min_Column_Size_mm" and kind in MASONRY)


def rate(kind: str, answers: dict[str, str]) -> dict:
    """Items without an answer make a range: the best and the worst the score could be."""
    mean, sigma = SPREAD[kind]
    low = high = float(mean)
    rows = []
    for key, (label, weight, values) in ITEMS.items():
        if not applies(kind, key):
            continue
        real = {a: v * weight for a, v in values.items() if a != "NA"}
        got = answers.get(key)
        if got in values:
            low, high = low + values[got] * weight, high + values[got] * weight
        else:
            got, low, high = None, low + min(real.values()), high + max(real.values())
        rows.append({"key": key, "label": label, "answer": got, "points": values[got] * weight if got else None, "worst": min(real.values()), "best": max(real.values()), "options": list(real)})
    best, worst = state_of(kind, high), state_of(kind, low)
    known = low == high
    z = (low - mean) / sigma
    top = state_of(kind, mean + sum(r["best"] for r in rows))
    return {"type": kind, "base": mean, "low": low, "high": high, "score": low if known else None, "z": round(z, 2) if known else None, "better_than": round(50 * (1 + math.erf(z / math.sqrt(2)))) if known else None,
            "state": best if known else None, "best": best, "worst": worst, "grade": GRADES[best] if best == worst else f"{GRADES[best]}–{GRADES[worst]}", "top_grade": GRADES[top],
            "items": rows, "known": sum(r["answer"] is not None for r in rows), "of": len(rows)}


# ---------------------------------------------------------------- what the drawing itself answers
def read_plan(plan, storeys: int | None, zone: str | None) -> dict[str, tuple[str, str]]:
    """key: (answer, why). Only what can be measured."""
    from shapely.geometry import LineString, Point, box
    from shapely.ops import unary_union
    from spine_geometry import ops
    rooms = [r for r in plan.rooms() if r.props.room_kind != "balcony"]
    if not rooms:
        return {}
    body = unary_union([ops.room_shape(r).buffer(1, join_style="mitre") for r in rooms])
    if body.geom_type != "Polygon":
        return {"Plan_Irregularity": ("L/T/U or Setbacks", "The rooms do not form one block")}
    body = body.simplify(5)
    x0, y0, x1, y1 = body.bounds
    out = {}
    gaps = box(x0, y0, x1, y1).difference(body)
    cut = [g.bounds for g in getattr(gaps, "geoms", [gaps]) if not g.is_empty]
    shares = [((b[2] - b[0]) / (x1 - x0), (b[3] - b[1]) / (y1 - y0)) for b in cut]
    deep = max(shares, key=min, default=(0, 0))
    out["Plan_Irregularity"] = ("L/T/U or Setbacks", f"A corner is cut back by {deep[0]:.0%} x {deep[1]:.0%} of the sides; more than {NOTCH:.0%} both ways counts as irregular") if min(deep) > NOTCH else ("Regular", "The outline is a rectangle, or close to one")
    cat = CATEGORY.get(zone or "", "E")
    ring = list(body.exterior.coords)
    corners = [Point(c) for c in ring[:-1]]
    walls = {w.stable_id: w for w in plan.walls()}
    ways = [LineString([a, b]) for a, b in zip(ring, ring[1:])]
    opening = [0.0] * len(ways)
    near = None
    for op in [*plan.doors(), *plan.windows()]:
        w = walls[op.geometry.wall_stable_id]
        a, b = (Point(ops.point_on_wall(w, t)) for t in ops.opening_interval(op))
        side = next((i for i, s in enumerate(ways) if s.distance(a) < 30 and s.distance(b) < 30), None)
        if side is None:
            continue
        opening[side] += op.geometry.width
        gap = min(p.distance(c) for p in (a, b) for c in corners) - w.geometry.thickness / 2
        if near is None or gap < near[0]:
            near = (gap, f"{op.kind.title()} {op.props.label or ''}".strip())
    if near:
        bad = near[0] < CORNER[cat]
        out["Corner_Openings"] = ("Yes" if bad else "No", f"{near[1]} is {max(0, round(near[0]))} mm from an inside corner; the limit is {CORNER[cat]} mm" + ("" if zone else " in the strictest zone"))
    n = min(storeys or 1, 3)
    limit, (share, long) = OPEN[cat][n - 1], max(((o / s.length, s.length) for o, s in zip(opening, ways) if s.length > 1000), default=(0, 0))
    out["Substantial_Openings"] = ("Yes" if share > limit else "No", f"The most open outside wall ({long / 1000:.1f} m) is {share:.0%} openings; the limit is {limit:.0%} for {n} storey{'s' if n > 1 else ''}" + ("" if zone else ", strictest zone"))
    if not any(r.props.room_kind == "balcony" for r in plan.rooms()):
        out["Heavy_Overhangs"] = ("No", "No balcony is drawn")
    return out
