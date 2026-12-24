"""From what was read on one floor to measured work. Pure sums: nothing here touches the project.

A plan gives lengths, widths, areas and counts. It never gives heights, beam depths, slab thickness, wiring or
pipe runs. Those come from `Settings`, which a person sees and can change before anything is added.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict

from shapely.geometry import LineString, Polygon
from shapely.strtree import STRtree

BRICK = ((170, "ACT-009"), (0, "ACT-010"))
BLOCK = ((215, "ACT-337"), (175, "ACT-041"), (130, "ACT-157"), (0, "ACT-042"))
WALL_B = {"ACT-009": .23, "ACT-010": .115, "ACT-337": .23, "ACT-041": .2, "ACT-157": .15, "ACT-042": .1}
VOLUME = {"ACT-009", "ACT-337", "ACT-041", "ACT-157"}
DOOR, WINDOW, GLASS, FIRE, SHUTTER = "ACT-016", "ACT-017", "ACT-245", "ACT-338", "ACT-065"
FIXTURE = {"wc": "ACT-018", "basin": "ACT-071", "urinal": "ACT-277", "sink": "ACT-072"}
STEEL_BAR = 12  # steel is shown as a length of 12 mm bar so that its weight formula still works

TYPES = [("stair", r"STAIR"), ("lift", r"\bLIFT-?\s?\d|VENDOR|SHAFT|DUCT|CUT ?OUT|VOID|FHC"), ("outside", r"TERRACE|RAMP|PORCH|COURT"),
         ("toilet", r"\bTOI|TOILET|\bWC\b|WASH ?ROOM"), ("passage", r"PASSAGE|CORRIDOR|LOBBY|LOUNGE|ENTRANCE"), ("lab", r"LAB|INSTRUMENT|FACILITY|PREPARATION|FURNACE|COLD ROOM|DARK ROOM"),
         ("service", r"ELECTRICAL|UPS|SERVER|DATA|TFA|CYLINDER|STORE|STORAGE|UTILITY|GENERATOR|CONTROL"), ("wet", r"PANTRY|KITCHEN|DRINK"),
         ("office", r"OFFICE|F/O|HOD|ROOM|STUDENT|CLASS|COMMITTEE|SEMINAR|READING|HALL")]
LABEL = {"lab": "Labs", "office": "Offices and rooms", "passage": "Passages and lobbies", "toilet": "Toilets", "wet": "Pantry and drinking water", "service": "Service rooms",
         "stair": "Stairs", "lift": "Lifts and shafts", "outside": "Outside", "other": "No name on the drawing"}
# Allowances. `light` and `fan` are m2 for one; sockets are m2 for one. They are planning figures, not a design.
ROOMS = {"lab": {"floor": "ACT-012", "ceiling": "", "light": 9, "fan": 0, "socket": 6, "power": 15},
         "office": {"floor": "ACT-012", "ceiling": "ACT-229", "light": 9, "fan": 14, "socket": 7, "power": 25},
         "passage": {"floor": "ACT-012", "ceiling": "ACT-229", "light": 12, "fan": 0, "socket": 50, "power": 0},
         "toilet": {"floor": "ACT-210", "ceiling": "ACT-229", "light": 6, "fan": 0, "socket": 15, "power": 0},
         "wet": {"floor": "ACT-210", "ceiling": "", "light": 6, "fan": 0, "socket": 4, "power": 6},
         "service": {"floor": "ACT-012", "ceiling": "", "light": 10, "fan": 0, "socket": 8, "power": 12},
         "other": {"floor": "ACT-012", "ceiling": "", "light": 12, "fan": 0, "socket": 20, "power": 0}}
# Metres of pipe and number of taps for one fixture.
PIPES = {"wc": {"ACT-019": 3, "ACT-074": 4, "ACT-275": 1}, "basin": {"ACT-019": 4, "ACT-075": 3}, "urinal": {"ACT-019": 3, "ACT-075": 3}, "sink": {"ACT-019": 4, "ACT-075": 3}}
OPEN_SIZE = {"door": (2100, 0), "window": (1500, 900), "shaft door": (2100, 0), "glass": (3000, 0), "vent": (600, 2100)}

DEFAULTS = {"storey": 4.0, "wall_height": 3.4, "slab": 150, "beam_width": 300, "beam_depth": 0, "steel": {"column": 160, "beam": 140, "slab": 80},
            "openings": {}, "symbols": {}, "rooms": ROOMS, "pipes": PIPES,
            "include": {"frame": True, "walls": True, "openings": True, "finishes": True, "plumbing": True, "electrical": True}}


def room_type(name: str) -> str:
    return next((t for t, p in TYPES if re.search(p, name.upper())), "other")


def opening_key(o: dict) -> str:
    """Openings with one mark and one width are asked for once."""
    return f"{o['tag'] or o['kind']}|{round(o['width'] / 50) * 50}"


def opening_default(kind: str, tag: str | None) -> dict:
    t = re.match(r"[A-Z]+", tag or "")
    t = t[0] if t else ""
    aid = {"FD": FIRE, "RS": SHUTTER, "GL": GLASS, "DW": GLASS}.get(t) or (WINDOW if kind == "window" else DOOR)
    h, sill = OPEN_SIZE["glass" if t in ("GL", "DW") else "vent" if t == "V" else kind]
    return {"height": h, "sill": sill, "activity": aid}


def symbol_key(g: dict) -> str:
    return "x".join(str(round(v / 10) * 10) for v in g["size"])


def wall_work(w: dict) -> str:
    return next(a for least, a in (BRICK if w["material"] == "brick" else BLOCK) if w["thick"] >= least)


def beam_size(mm: float, s: dict) -> tuple[int, int]:
    """Width and depth. Depth left at 0 follows the common first guess of span / 12."""
    return s["beam_width"], s["beam_depth"] or min(900, max(450, math.ceil(mm / 12 / 75) * 75))


def _outer(walls: list[dict], plate: Polygon | None, k: float) -> list[bool]:
    edge = plate.exterior.buffer(450 / k) if plate is not None else None
    out = []
    for w in walls:
        line = LineString(w["points"])
        out.append(bool(edge) and line.intersection(edge).length > .7 * line.length)
    return out


def _pt(points: list) -> list:
    return [[round(x, 1), round(y, 1)] for x, y in points]


def bill(got: dict, s: dict, floor: str) -> list[dict]:
    """Work items for one floor: {code, group, activity_id, text, nos, length, breadth, height, dia_mm, sides, deduct, how, kind, parts, base, tall}."""
    k0 = got["scale"]["mm_per_point"]
    if not k0:
        return []
    m = lambda mm: mm / 1000  # noqa: E731
    on, storey, wall_h, slab = s["include"], s["storey"], s["wall_height"], s["slab"] / 1000
    out: list[dict] = []

    def add(code, group, aid, text, L=None, B=None, H=None, n=1, dia=None, sides=1, deduct=False, how="read", kind="lines", parts=(), base=0.0, tall=None, thick=None):
        if n <= 0 or (L is not None and L <= 0):
            return
        out.append({"code": re.sub(r"[^A-Za-z0-9.]+", "-", code), "group": group, "activity_id": aid, "description": f"{floor}: {text}"[:500], "nos": n, "length": None if L is None else round(L, 3), "breadth": None if B is None else round(B, 3),
                    "height": None if H is None else round(H, 3), "dia_mm": dia, "sides": sides, "deduct": deduct, "how": how, "kind": kind, "parts": [_pt(p) for p in parts],
                    "base": round(base, 3), "tall": round(tall if tall is not None else (H or 0.05), 3), "thick": round(thick if thick is not None else (B or 0.1), 3)})

    rooms = [{**q, "type": room_type(q["name"])} for q in got["rooms"]]
    for q in rooms:
        if q["type"] == "lift" and q["area"] > 30:  # a shaft is named inside a larger space
            q["type"] = "other"
    plate = Polygon(got["plate"]["poly"]) if got["plate"] else None
    outer = _outer(got["walls"], plate, k0)

    # ---- frame
    cols = [c for c in got["columns"] if not c["minor"]]
    if on["frame"]:
        sizes, steel = defaultdict(list), defaultdict(float)
        for c in cols:
            sizes[tuple(round(v / 50) * 50 for v in c["size"])].append(c["poly"])
        for (a, b), polys in sorted(sizes.items()):
            add(f"C{a}x{b}", "Frame", "ACT-004", f"RCC columns {a} x {b} mm, floor to floor", a / 1000, b / 1000, storey, n=len(polys), kind="areas", parts=polys)
            steel["column"] += a * b / 1e6 * storey * len(polys)
        add("CF", "Frame", "ACT-137", f"Formwork to {len(cols)} columns, all four sides", sum(2 * sum(c["size"]) for c in cols) / 1000, None, storey, kind="none", how="worked out")
        depth, forms = defaultdict(list), 0.0
        for b in got["beams"]:
            if not b["drawn"] and not s.get("undrawn_beams", True):
                continue
            depth[beam_size(b["mm"], s)].append(b)
        for (w, d), bs in sorted(depth.items()):
            run, drop = sum(m(b["mm"]) for b in bs), d / 1000 - slab
            if drop <= 0:
                continue
            add(f"B{w}x{d}", "Frame", "ACT-005", f"RCC beams {w} x {d} mm between columns, {len(bs)} spans, depth below slab", run, w / 1000, drop, parts=[b["points"] for b in bs], base=storey - d / 1000, how="assumed")
            forms += run * (2 * drop + w / 1000)
            steel["beam"] += run * w / 1000 * drop
        add("BF", "Frame", "ACT-138", "Formwork to beams, two sides and soffit, face area", forms, None, 1, kind="none", how="worked out")
        if plate is not None:
            holes = sum(q["area"] for q in rooms if q["type"] in ("stair", "lift"))
            solid = sum(c["size"][0] * c["size"][1] for c in cols) / 1e6
            area = got["plate"]["area"] - holes - solid
            add("SL", "Frame", "ACT-006", f"RCC slab {s['slab']} mm, stairs, lifts, shafts and columns left out", area, 1, slab, kind="areas", parts=[got["plate"]["poly"]], base=storey - slab, tall=slab, how="read, thickness assumed")
            add("SF", "Frame", "ACT-139", "Formwork to slab soffit", area, 1, kind="none", how="worked out")
            steel["slab"] = area * slab
        for part, vol in steel.items():
            if vol and s["steel"][part]:
                kg = vol * s["steel"][part]
                add(f"ST{part[0].upper()}", "Frame", "ACT-007", f"Steel in {part}s, allowance of {s['steel'][part]:g} kg for each cum, shown as {STEEL_BAR} mm bar", kg * 162.2 / STEEL_BAR ** 2, dia=STEEL_BAR, kind="none", how="allowance")

    # ---- walls, openings
    work = [wall_work(w) for w in got["walls"]]
    if on["walls"]:
        for aid in sorted(set(work)):
            ws = [w for w, a in zip(got["walls"], work) if a == aid]
            thin = min(WALL_B[aid], 9)
            name = f"{'Brick' if aid in ('ACT-009', 'ACT-010') else 'AAC block'} walls {round(thin * 1000)} mm"
            add(f"W{aid[-3:]}", "Walls", aid, name, sum(m(w["mm"]) for w in ws), thin if aid in VOLUME else None, wall_h, parts=[w["points"] for w in ws], thick=thin)
    holes = defaultdict(list)
    for o in got["openings"]:
        holes[opening_key(o)].append(o)
    cut = defaultdict(list)  # openings by the wall they sit in, for deductions and lintels
    for key, os in sorted(holes.items()):
        o = os[0]
        size = {**opening_default(o["kind"], o["tag"]), "width": round(o["width"] / 50) * 50, **s["openings"].get(key, {})}
        w, h = size["width"] / 1000, size["height"] / 1000
        for x in os:
            i = x["wall"]
            cut[work[i], w, h, outer[i]].append(x)
        if on["openings"] and size["activity"]:
            label = {"window": "Windows", "door": "Doors", "shaft door": "Shaft doors"}[o["kind"]]
            add(f"O{key}", "Doors and windows", size["activity"], f"{label} {o['tag'] or 'without a mark'}, {size['width']} x {size['height']} mm, sill {size['sill']} mm", w, None, h, n=len(os), parts=[x["points"] for x in os],
                base=size["sill"] / 1000, thick=.12, how="read, height entered" if key in s["openings"] else "read, height assumed")
    takeoff, over = defaultdict(lambda: [0, 0.0]), defaultdict(int)
    for (aid, w, h, _), os in cut.items():
        takeoff[aid][0] += len(os)
        takeoff[aid][1] += len(os) * w * min(h, wall_h)
        over[aid, w] += len(os)
    for aid, (n, area) in sorted(takeoff.items()):
        if on["walls"]:
            add(f"D{aid[-3:]}", "Walls", aid, f"Take off {n} doors, windows and openings, face area", area, WALL_B[aid] if aid in VOLUME else None, 1, deduct=True, kind="none", how="worked out")
    if on["frame"]:
        for wide in sorted({WALL_B[a] for a, _ in over}):
            run = sum((w + .3) * n for (a, w), n in over.items() if WALL_B[a] == wide)
            add(f"L{round(wide * 1000)}", "Frame", "ACT-031", f"RCC lintels 150 mm deep over openings in {round(wide * 1000)} mm walls, 150 mm bearing each side", run, wide, .15, kind="none", how="assumed")

    # ---- finishes
    if on["finishes"]:
        inside = sum(m(w["mm"]) * (1 if e else 2) for w, e in zip(got["walls"], outer))
        front = sum(m(w["mm"]) for w, e in zip(got["walls"], outer) if e)
        for code, aid, name, run in (("PI", "ACT-011", "Plaster inside", inside), ("PE", "ACT-052", "Plaster outside", front), ("CI", "ACT-015", "Paint inside", inside), ("CE", "ACT-053", "Paint outside", front)):
            out_side = code.endswith("E")
            add(code, "Finishes", aid, f"{name}, walls {wall_h:g} m high", run, None, storey if out_side else wall_h, kind="none", how="worked out")
            less = 0.0
            for (_, w, h, ext), os in cut.items():
                face = len(os) * w * min(h, wall_h)
                if not out_side:  # small openings come off one face, large ones off both, as IS 1200 asks
                    less += face * (2 if not ext and w * h > 3 else 1)
                elif ext and w * h > 3:
                    less += face
            add(code + "D", "Finishes", aid, f"{name}: take off openings, face area. Edges of openings are not added", less, None, 1, deduct=True, kind="none", how="worked out")
        kinds = defaultdict(list)
        for q in rooms:
            if q["type"] in s["rooms"]:
                kinds[q["type"]].append(q)
        doors = STRtree([LineString(o["points"]) for o in got["openings"] if o["kind"] == "door"]) if any(o["kind"] == "door" for o in got["openings"]) else None
        for t, qs in kinds.items():
            rule, area = s["rooms"][t], sum(q["area"] for q in qs)
            polys = [q["poly"] for q in qs]
            if rule["floor"]:
                add(f"F{t}", "Finishes", rule["floor"], f"Flooring, {LABEL[t].lower()}, {len(qs)} spaces", area, 1, kind="areas", parts=polys, tall=.04)
                if t != "toilet":
                    run = 0.0
                    for q in qs:
                        p = Polygon(q["poly"])
                        gaps = sum(doors.geometries[i].length for i in doors.query(p.buffer(250 / k0), predicate="intersects")) if doors else 0
                        run += m(max(0, p.length - gaps) * k0)
                    add(f"K{t}", "Finishes", "ACT-013", f"Skirting, {LABEL[t].lower()}, room edges less doors", run, kind="none", how="worked out")
            if rule["ceiling"]:
                add(f"G{t}", "Finishes", rule["ceiling"], f"False ceiling, {LABEL[t].lower()}", area, 1, kind="none", how="assumed")
            if t == "toilet":
                add("WP", "Plumbing", "ACT-225", "Waterproofing under toilet floors", area, 1, kind="none", how="worked out")

    # ---- plumbing: fixtures are drawn, pipes are not
    if on["plumbing"]:
        found = defaultdict(list)
        for g in got["symbols"]:
            what = s["symbols"].get(symbol_key(g), g["guess"])
            if what in FIXTURE:
                found[what] += g["points"]
        pipes = defaultdict(float)
        names = {"wc": "WCs", "basin": "Wash basins", "urinal": "Urinals", "sink": "Sinks"}
        for what, pts in found.items():
            add(f"X{what}", "Plumbing", FIXTURE[what], f"{names[what]} counted on the drawing", n=len(pts), kind="points", parts=[[p] for p in pts], tall=.45 if what == "wc" else .85, thick=.45)
            for aid, each in s["pipes"].get(what, {}).items():
                pipes[aid] += each * len(pts)
        for aid, total in sorted(pipes.items()):
            if aid in ("ACT-275", "ACT-078"):
                add(f"Q{aid[-3:]}", "Plumbing", aid, "Allowance by number of fixtures", n=math.ceil(total), kind="none", how="allowance")
            else:
                add(f"Q{aid[-3:]}", "Plumbing", aid, "Pipe allowance by number of fixtures. Not drawn on this plan", total, kind="none", how="allowance")
        wet = [q for q in rooms if q["type"] in ("toilet", "wet")]
        add("QT", "Plumbing", "ACT-078", "Floor traps, one for each WC and one for each wet room", n=len(found.get("wc", [])) + len(wet), kind="none", how="allowance")

    # ---- electrical: this kind of plan shows none, so it is an allowance by floor area
    if on["electrical"]:
        count = defaultdict(int)
        for q in rooms:
            rule = s["rooms"].get(q["type"])
            for part in ("light", "fan", "socket", "power"):
                if rule and rule[part]:
                    count[part] += max(1, math.ceil(q["area"] / rule[part]))
        for part, items in {"light": (("ACT-020", "Light points"), ("ACT-325", "LED panel lights")), "fan": (("ACT-081", "Fan points"), ("ACT-324", "Ceiling fans fixed")),
                            "socket": (("ACT-082", "5 A sockets"),), "power": (("ACT-083", "15 A power points"),)}.items():
            for aid, name in items:
                add(f"E{aid[-3:]}", "Electrical", aid, f"{name}, allowance by room area. Not drawn on this plan", n=count[part], kind="none", how="allowance")
        points = sum(count.values())
        add("E084", "Electrical", "ACT-084", "Distribution boards, allowance of one for each 60 points", n=math.ceil(points / 60), kind="none", how="allowance")
        add("E087", "Electrical", "ACT-087", "Sub-main cable, allowance of 30 m for each board", 30 * math.ceil(points / 60), kind="none", how="allowance")
    return out
