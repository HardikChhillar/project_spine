"""Embodied energy and carbon of a list of work, compared with the same building made the usual way: burnt clay brick, ordinary cement, average steel."""
from __future__ import annotations

import json
import math
from pathlib import Path

DATA = json.loads((Path(__file__).resolve().parents[3] / "data" / "ratings" / "materials.json").read_text(encoding="utf-8"))
CEMENT = {"opc": "Ordinary cement (OPC)", "ppc": "Fly ash cement (PPC)", "psc": "Slag cement (PSC)"}
STEEL = {"average": "Average steel", "recycled": "Recycled steel (electric furnace)"}
CONCRETE, REBAR = .40, 40.0  # allowance for 1 sq m of floor when the structure is not measured yet: cum and kg. DESIGN DEFAULTS an engineer should replace
STRUCTURE = {"slab", "beam", "column", "footing"}
BANDS = ((80, "A"), (65, "B"), (50, "C"), (35, "D"), (0, "E"))


def grade(score: float) -> str:
    return next(g for least, g in BANDS if score >= least)


def materials(work: list[tuple[str, float]], recipe, kind_of, area: float | None, cement: str = "opc", steel: str = "average", concrete: float = CONCRETE, rebar: float = REBAR) -> dict:
    """`work`: (activity, quantity). `recipe(activity)` gives (material, unit, quantity for 1), `kind_of(activity)` its element type."""
    per, groups, left = DATA["per_kg"], {}, {}
    total = [0.0, 0.0, 0.0]  # MJ, kg CO2e, MJ the usual way

    def add(group, key, kg):
        key = cement if key == "opc" else {"rmc_opc": f"rmc_{cement}"}.get(key, "rebar_eaf" if key == "rebar" and steel == "recycled" else key)
        usual = DATA["usual"].get(key, key)
        base, times = usual if isinstance(usual, list) else (usual, 1)
        mj, co2 = kg * per[key][0], kg * per[key][1]
        g = groups.setdefault(group, [0.0, 0.0])
        g[0] += mj
        g[1] += co2
        total[0] += mj
        total[1] += co2
        total[2] += kg * times * per[base][0]
    has_concrete = has_steel = False
    for aid, qty in work:
        if qty <= 0:
            continue
        kind, own = kind_of(aid), DATA["in_activity"].get(aid, {})
        has_concrete |= kind in STRUCTURE
        has_steel |= kind == "reinforcement"
        for name, unit, each in recipe(aid):
            row = own.get(f"{name}|{unit}") or DATA["use"].get(f"{name}|{unit}")
            if row:
                add(row[0], row[1], qty * each * row[2])
            else:
                left[name] = left.get(name, 0) + qty * each
    allowed = []
    if area and not has_concrete:
        add("Concrete frame (allowance)", "rmc_opc", area * concrete * 2200)
        allowed.append(f"concrete {concrete:g} m³")
    if area and not has_steel:
        add("Concrete frame (allowance)", "rebar", area * rebar)
        allowed.append(f"steel {rebar:g} kg")
    mj, co2, usual = total
    return {"energy_gj": round(mj / 1000, 1), "carbon_t": round(co2 / 1000, 1), "usual_gj": round(usual / 1000, 1), "saving": round(100 * (1 - mj / usual), 1) if usual else None,
            "per_sqm": {"gj": round(mj / 1000 / area, 2), "kg": round(co2 / area)} if area and mj else None, "area": round(area, 1) if area else None,
            "groups": [{"name": k, "gj": round(v[0] / 1000, 1), "carbon_t": round(v[1] / 1000, 2), "share": round(100 * v[0] / mj)} for k, v in sorted(groups.items(), key=lambda x: -x[1][0])] if mj else [],
            "allowed": allowed, "structure_missing": not has_concrete or not has_steel, "not_counted": sorted(left)}


def comfort(plan) -> dict:
    """What the plan itself does: daylight, air through the rooms, and a compact outline."""
    from shapely.ops import unary_union
    from spine_geometry import ops
    from spine_rules.engine import room_for_window
    ded, walls = plan.settings.clear_deduction_mm.value, {w.stable_id: w for w in plan.walls()}
    rooms = [r for r in plan.rooms() if r.props.habitable]
    lit, airy = [], []
    for r in rooms:
        wins = [w for w in plan.windows() if room_for_window(plan, r, walls[w.geometry.wall_stable_id], w)]
        doors = [d for d in plan.doors() if room_for_window(plan, r, walls[d.geometry.wall_stable_id], d)]
        if sum(w.geometry.width * w.props.height for w in wins) >= ops.room_clear_area_mm2(r, ded) / 10 - 1:
            lit.append(r.props.name)
        faces = lambda ops_: {_line(walls[o.geometry.wall_stable_id]) for o in ops_}  # noqa: E731
        if wins and len(faces(wins) | faces(doors)) >= 2:
            airy.append(r.props.name)
    body = unary_union([ops.room_shape(r).buffer(1, join_style="mitre") for r in plan.rooms() if r.props.room_kind != "balcony"])
    ratio = body.length / (4 * math.sqrt(body.area)) if body.area else 0
    names = [r.props.name for r in rooms]
    return {"rooms": names, "dark": [n for n in names if n not in lit], "still": [n for n in names if n not in airy], "outline": round(ratio, 2), "area": round(body.buffer(115, join_style="mitre").area / 1e6, 1)}


def _line(w) -> tuple:
    (a, b), (c, d) = w.geometry.p1, w.geometry.p2
    return ("x", round(a / 100)) if abs(a - c) < 5 else ("y", round(b / 100)) if abs(b - d) < 5 else ("s", str(w.stable_id))


EXTRA = {"solar_power": ("Solar panels", {"ACT-097"}), "solar_water": ("Solar water heater", {"ACT-096"}), "rain": ("Rainwater harvesting", {"ACT-091"}), "cool_roof": ("Cool or green roof", {"ACT-098", "ACT-099"})}


def rate(m: dict | None, c: dict | None, extras: dict[str, bool]) -> dict:
    """Out of 100. Parts that cannot be known yet are left out and the rest is scaled up, and that is said."""
    parts = []

    def part(key, label, points, most, detail):
        parts.append({"key": key, "label": label, "points": round(points, 1), "most": most, "detail": detail})
    if m and m["saving"] is not None:
        s = m["saving"]
        part("materials", "Low-energy materials", min(50, max(0, 20 + s)), 50, f"{s:g}% less energy than the same building in burnt brick and ordinary cement" if s > .05 else "The same as the usual way of building")
    if c and c["rooms"]:
        n = len(c["rooms"])
        part("light", "Daylight", 15 * (n - len(c["dark"])) / n, 15, f"Too little window: {', '.join(c['dark'])}" if c["dark"] else "Every living room and bedroom has a window of at least one tenth of its floor")
        part("air", "Air through the rooms", 15 * (n - len(c["still"])) / n, 15, f"Openings on one side only: {', '.join(c['still'])}" if c["still"] else "Every living room and bedroom can be aired from two sides")
        part("shape", "Compact shape", 10 * min(1, max(0, (1.6 - c["outline"]) / .55)), 10, f"The outside wall is {c['outline']:.2f} times that of a square of the same area")
    have = [label for k, (label, _) in EXTRA.items() if extras.get(k)]
    part("extras", "Sun and rain", 2.5 * len(have), 10, ", ".join(have) if have else "No solar panels, solar water heater, rainwater harvesting or cool roof in the BOQ")
    most = sum(p["most"] for p in parts)
    if most <= 10:
        return {"score": None, "grade": None, "parts": parts, "of": most}
    score = round(100 * sum(p["points"] for p in parts) / most)
    return {"score": score, "grade": grade(score), "parts": parts, "of": most}
