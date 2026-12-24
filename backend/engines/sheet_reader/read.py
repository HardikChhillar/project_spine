"""One page in, one floor out. Positions are PDF points; sizes are millimetres once the scale is known."""
from __future__ import annotations

import base64
import math
import re
import statistics
from collections import Counter, defaultdict

import pymupdf
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union
from shapely.strtree import STRtree

from . import pens, words
from .layers import column_size, kind

VERSION = 2
SIZE = re.compile(r"(\d{3,5})\s*[xX×]\s*(\d{3,5})")


# ---------------------------------------------------------------- lines of the drawing
def _segments(d: dict) -> list[tuple[float, float, float, float]]:
    out = []
    for i in d["items"]:
        if i[0] == "l":
            out.append((i[1].x, i[1].y, i[2].x, i[2].y))
        elif i[0] == "c":
            out.append((i[1].x, i[1].y, i[4].x, i[4].y))
        elif i[0] in ("re", "qu"):
            q = i[1].quad if i[0] == "re" else i[1]
            c = [q.ul, q.ur, q.lr, q.ll]
            out += [(a.x, a.y, b.x, b.y) for a, b in zip(c, c[1:] + c[:1])]
    return out


def _merge(spans: list[tuple[float, float]], gap: float) -> list[list[float]]:
    out: list[list[float]] = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1] + gap:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def _straight(segs) -> dict[int, list[tuple[float, float, float]]]:
    """Axis lines as {0: upright, 1: level} -> (position, from, to), with touching pieces joined."""
    rows = {0: defaultdict(list), 1: defaultdict(list)}
    for x0, y0, x1, y1 in segs:
        if abs(x0 - x1) < .15 and abs(y0 - y1) > .5:
            rows[0][round((x0 + x1) / 2 * 4)].append((min(y0, y1), max(y0, y1)))
        elif abs(y0 - y1) < .15 and abs(x0 - x1) > .5:
            rows[1][round((y0 + y1) / 2 * 4)].append((min(x0, x1), max(x0, x1)))
    return {k: [(p / 4, a, b) for p, s in r.items() for a, b in _merge(s, .4)] for k, r in rows.items()}


# ---------------------------------------------------------------- columns and scale
def _columns(shapes: list[dict]) -> list[dict]:
    found = []
    for d in shapes:
        i = d["items"][0]
        if len(d["items"]) != 1 or i[0] not in ("qu", "re"):
            continue
        q = i[1].quad if i[0] == "re" else i[1]
        p = Polygon([q.ul, q.ur, q.lr, q.ll])
        if p.is_valid and p.area > 9:
            found.append({"poly": p, "w": abs(q.ul - q.ur), "d": abs(q.ul - q.ll), "said": column_size(d.get("layer") or "")})
    out: list[dict] = []
    for c in sorted(found, key=lambda c: -c["poly"].area):  # the same column is drawn once per linked file
        if not any(o["poly"].intersection(c["poly"]).area > .5 * c["poly"].area for o in out):
            out.append(c)
    return out


def _scale_from_columns(cols: list[dict]) -> tuple[float, int] | None:
    ratios = []
    for c in cols:
        if c["said"]:
            a, b = sorted((c["w"], c["d"]))
            r1, r2 = c["said"][0] / a, c["said"][1] / b
            if abs(r1 - r2) / r1 < .02:  # some columns keep an old layer name after being resized
                ratios += [r1, r2]
    if len(ratios) < 4:
        return None
    mid = statistics.median(ratios)
    good = [r for r in ratios if abs(r - mid) / mid < .012]
    return (statistics.mean(good), len(good) // 2) if len(good) >= 4 else None


def _scale_from_grid(rings: list[pymupdf.Rect], text: list[dict], about: float | None) -> tuple[float, int, float, list] | None:
    """Written distances between grid lines are the longest known lengths on a sheet, so they fix the scale best."""
    numbers = [(int(re.sub(r"\D", "", w["text"])), w["box"]) for w in text if re.fullmatch(r"[-–—\s]*\d{4,5}[-–—\s]*", w["text"])]
    pairs = []
    for axis in (0, 1):
        rows = defaultdict(list)
        for r in rings:
            c = ((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
            rows[round(c[1 - axis] / 6)].append(c[axis])
        for row, at in rows.items():
            at = sorted({round(v, 1) for v in at})
            for a, b in zip(at, at[1:]):
                if b - a < 20:
                    continue
                near = []  # a written number near the middle of the two lines
                for n, bx in numbers:
                    m = ((bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2)
                    if abs(m[axis] - (a + b) / 2) < max(6, .12 * (b - a)) and abs(m[1 - axis] - row * 6) < 60:
                        near.append(n / (b - a))
                if near:
                    pairs.append((min(near, key=lambda r: abs(r - about)) if about else near[0], b - a, axis))
    if len(pairs) < 3:
        return None
    mid = about or statistics.median(r for r, *_ in pairs)
    good = [p for p in pairs if abs(p[0] - mid) / mid < .015]
    if len(good) < 3:
        return None
    k = statistics.median_low([r for r, d, _ in sorted(good) for _ in range(max(1, int(d / 20)))])  # long spans count more
    good = [p for p in good if abs(p[0] - k) / k < .003] or good
    k = sum(r * d for r, d, _ in good) / sum(d for _, d, _ in good)
    return k, len(good), max(abs(r - k) / k for r, *_ in good), good


# ---------------------------------------------------------------- walls
def _walls(segs: list, columns: list[dict], k: float) -> list[dict]:
    """Two parallel lines 90 to 400 mm apart, side by side, are one wall. Columns are cut out."""
    solid = STRtree([c["poly"].buffer(.05) for c in columns]) if columns else None
    lo, hi, out = 90 / k, 400 / k, []
    for axis, rows in _straight(segs).items():
        rows.sort()
        for n, (p, a, b) in enumerate(rows):
            taken: list[list[float]] = []
            for q, c, d in rows[n + 1:]:
                if q - p > hi:
                    break
                if q - p < lo:
                    continue
                s, e = max(a, c), min(b, d)
                free = [(s, e)] if e - s > 60 / k else []
                for t in taken:  # the nearest partner owns the stretch
                    free = [(x, y) for u, v in free for x, y in ((u, min(v, t[0])), (max(u, t[1]), v)) if y - x > 60 / k]
                for u, v in free:
                    out.append({"axis": axis, "p": (p + q) / 2, "t": q - p, "a": u, "b": v})
                    taken.append([u, v])
    # A room only as wide as a wall also looks like a wall: drop a band whose both lines already serve thinner walls.
    out.sort(key=lambda w: w["t"])
    kept: list[dict] = []
    for w in out:
        shape = _band(w)
        if not any(o["axis"] == w["axis"] and shape.intersection(_band(o)).area > .3 * shape.area for o in kept if abs(o["p"] - w["p"]) < hi):
            kept.append(w)
    done = []
    for w in kept:
        line = LineString([(w["p"], w["a"]), (w["p"], w["b"])] if w["axis"] == 0 else [(w["a"], w["p"]), (w["b"], w["p"])])
        if solid:
            for i in solid.query(line):
                line = line.difference(solid.geometries[i])
        for g in getattr(line, "geoms", [line]):
            if g.length > 80 / k:
                c = list(g.coords)
                at = sorted((c[0][1 - w["axis"]], c[-1][1 - w["axis"]])) if w["axis"] == 0 else sorted((c[0][0], c[-1][0]))
                done.append({**w, "a": at[0], "b": at[1]})
    return done


def _band(w: dict) -> Polygon:
    h = w["t"] / 2
    return box(w["p"] - h, w["a"], w["p"] + h, w["b"]) if w["axis"] == 0 else box(w["a"], w["p"] - h, w["b"], w["p"] + h)


def _join(walls: list[dict], k: float) -> list[dict]:
    """Pieces in one line with no gap become one wall."""
    out, rows = [], defaultdict(list)
    for w in walls:
        rows[w["axis"], round(w["p"] * k / 25), round(w["t"] * k / 20), w.get("material")].append(w)
    for group in rows.values():
        for a, b in _merge([(w["a"], w["b"]) for w in group], 25 / k):
            out.append({**group[0], "a": a, "b": b})
    return out


# ---------------------------------------------------------------- openings
def _openings(walls: list[dict], columns: list[dict], glass: list, leaf: list, shaft: list, marks: list[dict], k: float) -> list[dict]:
    """A gap between two pieces in one line, with a door or window drawn in it, is an opening. The gap is its width."""
    ends = defaultdict(list)
    for w in walls:
        ends[w["axis"]].append((w["p"], w["a"], w["b"], w["t"], w))
    for c in columns:  # an opening may also start at a column
        x0, y0, x1, y1 = c["poly"].bounds
        ends[0].append(((x0 + x1) / 2, y0, y1, x1 - x0, None))
        ends[1].append(((y0 + y1) / 2, x0, x1, y1 - y0, None))
    solid = STRtree([_band(w) for w in walls] + [c["poly"] for c in columns])
    trees = {n: STRtree(g) if g else None for n, g in (("window", glass), ("door", leaf), ("shaft", shaft))}
    out = []
    for axis, rows in ends.items():
        for p, a, b, t, w in rows:
            if w is None:
                continue
            for way in (1, -1):
                edge = b if way > 0 else a
                best = None
                for q, c, d, t2, o in rows:
                    if o is w or abs(q - p) > (t2 / 2 + 30 / k if o is None else 60 / k):
                        continue
                    gap = (c - edge) if way > 0 else (edge - d)
                    if 350 / k < gap < 7000 / k and (best is None or gap < best[0]):
                        best = (gap, o)
                if best is None or (way < 0 and best[1] is not None):
                    continue  # each gap is seen from its lower side, or from the wall when the other side is a column
                s, e = (edge, edge + best[0]) if way > 0 else (edge - best[0], edge)
                hole = _band({"axis": axis, "p": p, "t": t, "a": s + 30 / k, "b": e - 30 / k})
                core = _band({"axis": axis, "p": p, "t": t / 2, "a": s + 120 / k, "b": e - 120 / k}) if e - s > 300 / k else hole
                if any(solid.geometries[i].intersects(core) for i in solid.query(core)):
                    continue  # another wall or a column stands in between
                cover = {}
                for n, tree in trees.items():
                    if tree is None:
                        continue
                    if n == "window":
                        got = [g for i in tree.query(hole) if (g := tree.geometries[i]).intersects(hole)]
                        spans = _merge([(g.intersection(hole).bounds[1 - axis], g.intersection(hole).bounds[3 - axis]) for g in got], 60 / k)
                        cover[n] = max((y - x for x, y in spans), default=0) / (e - s)
                    else:  # the leaf and its swing must span the whole gap, on either side of the wall
                        deep = min(e - s, 1400 / k)
                        near = box(p - deep, s - 40 / k, p + deep, e + 40 / k) if axis == 0 else box(s - 40 / k, p - deep, e + 40 / k, p + deep)
                        got = [g.bounds for i in tree.query(near) if near.contains(g := tree.geometries[i])]
                        lo, hi = min((g[1 - axis] for g in got), default=0), max((g[3 - axis] for g in got), default=0)
                        cover[n] = (hi - lo) / (e - s) if len(got) >= 4 else 0
                kindof = "window" if cover.get("window", 0) > .7 else "door" if cover.get("door", 0) > .8 and e - s < 4200 / k else "shaft door" if cover.get("shaft", 0) > .8 and e - s < 2500 / k else None
                out.append({"kind": kindof, "axis": axis, "p": p, "t": t, "a": s, "b": e, "wall": w, "tag": None})
    spare = [o for o in out if o["kind"] is None]
    seen, uniq = [], []
    for o in sorted((o for o in out if o["kind"]), key=lambda o: o["b"] - o["a"]):
        g = _band(o)
        if not any(g.intersection(x).area > .4 * min(g.area, x.area) for x in seen):
            seen.append(g)
            uniq.append(o)

    def lone():  # a mark with no opening yet, beside a plain gap, says what the gap is
        for m in marks:
            sort = m["tag"] and re.match(r"[A-Z]+", m["tag"])[0]
            if not sort or m.get("used"):
                continue
            what, most = ("window", 7000) if sort in ("W", "V", "GL", "KV") else ("shaft door", 1500) if sort == "S" else ("door", 3200)
            near = sorted((math.dist(m["at"], _band(o).centroid.coords[0]), n) for n, o in enumerate(spare) if 500 / k < o["b"] - o["a"] < most / k)
            for d, n in near[:3]:
                g = _band(spare[n])
                if d < 1700 / k and not any(g.intersection(x).area > .3 * min(g.area, x.area) for x in seen):
                    seen.append(g)
                    uniq.append({**spare[n], "kind": what, "tag": m["tag"]})
                    m["used"] = True
                    break

    # Nearest mark of the right sort names the opening.
    fits = {"window": ("W", "V", "GL", "KV", "DW"), "door": ("D", "FD", "SD", "RS", "DW", "GL"), "shaft door": ("S", "D", "SD")}
    pairs = sorted((math.dist(m["at"], _band(o).centroid.coords[0]), i, j) for i, m in enumerate(marks) if m["tag"] for j, o in enumerate(uniq)
                   if re.match(r"[A-Z]+", m["tag"])[0] in fits[o["kind"]] and math.dist(m["at"], _band(o).centroid.coords[0]) < 2200 / k)
    used, named = set(), set()
    for _, i, j in pairs:
        if i not in used and j not in named:
            used.add(i)
            named.add(j)
            uniq[j]["tag"] = marks[i]["tag"]
    for i, m in enumerate(marks):
        m["used"] = i in used
    lone()
    # One mark means one size. A width far from the rest of its type is a gap that was misread.
    sizes = defaultdict(list)
    for o in uniq:
        sizes[o["tag"]].append(o["b"] - o["a"])
    return [o for o in uniq if o["tag"] is None or len(sizes[o["tag"]]) < 3 or o["b"] - o["a"] < 1.7 * statistics.median(sizes[o["tag"]])]


# ---------------------------------------------------------------- rooms
def _clean(name: str) -> str:
    """Drops what the reader picks up around a name: seat counts, stray marks, room numbers in circles."""
    name = re.sub(r"\(?CAP\s*-?\s*\d+\s*NOS\)?|^\W*(?:[A-Z]{1,2}-?)?\d{1,2}\)|\s\(?\d{1,2}\)?$|[•≤≥@!|]", " ", name)
    name = re.sub(r"\s+", " ", re.sub(r"\bTOL\b", "TOI", name)).strip(" .,-/")
    return name + ")" if name.count("(") > name.count(")") else name.replace(")", "") if "(" not in name else name


def _labels(text: list[dict], k: float) -> list[dict]:
    """`TFA ROOM` over `6225 x 4000` is a room with a stated size."""
    out = []
    for w in text:
        m = SIZE.search(w["text"])
        if not m or not (800 <= int(m[1]) <= 60000 and 800 <= int(m[2]) <= 60000):
            continue
        a, b, x, y = w["box"]
        up = w["up"]
        high = (x - a) if up else (y - b)
        name, edge = [SIZE.split(w["text"])[0].strip(" (")] if SIZE.split(w["text"])[0].strip(" (") else [], b
        for _ in range(5):
            above = [o for o in text if o is not w and not o["up"] and not SIZE.search(o["text"]) and -0.6 * high < edge - o["box"][3] < 1.1 * high
                     and .72 < (o["box"][3] - o["box"][1]) / high < 1.4 and min(x, o["box"][2]) - max(a, o["box"][0]) > .25 * min(x - a, o["box"][2] - o["box"][0]) and re.search(r"[A-Za-z]{2}", o["text"])]
            if up or not above:
                break
            row = max(above, key=lambda o: o["box"][3])
            name.insert(0, row["text"])
            edge = row["box"][1]
        title = _clean(" ".join(name))
        if len(re.sub(r"[^A-Za-z]", "", title)) >= 3:
            out.append({"name": title[:80], "said": [int(m[1]), int(m[2])], "at": [(a + x) / 2, (b + y) / 2]})
    return out


THINGS = re.compile(r"TABLE|HOOD|BLOCK|CABINET|RACK|SHELF|SCREEN|LIFT[- ]?\d|VENDOR|ALMIRAH|BENCH|SINK|DESK|COUNTER|PLANTER", re.I)
PLACES = re.compile(r"PASSAGE|CORRIDOR|LOBBY|SHAFT|STAIR|LIFT|TERRACE|BALCONY|DUCT|RAMP|DRINK|VOID|CUT ?OUT|FHC|COURT|PORCH|ROOM|LAB|OFFICE|TOI|STORE|HALL", re.I)


def _rooms(labels, text, walls, openings, columns, beams, k) -> tuple[list[dict], Polygon | None]:
    """Free space between walls, with doors and windows closed. A written size is trusted over a leaky outline."""
    solid = unary_union([_band(w).buffer(40 / k, join_style="mitre") for w in walls] + [_band(o).buffer(40 / k, join_style="mitre") for o in openings] + [c["poly"].buffer(20 / k, join_style="mitre") for c in columns])
    closed = unary_union([solid, *beams]).buffer(700 / k, join_style="mitre").buffer(-700 / k, join_style="mitre")
    outline = [Polygon(g.exterior) for g in getattr(closed, "geoms", [closed]) if not g.is_empty]
    plate = max(outline, key=lambda g: g.area) if outline else None
    if plate is None:
        return [], None
    free = plate.difference(solid)
    spaces = [g.buffer(40 / k, join_style="mitre") for g in getattr(free, "geoms", [free]) if g.area * k * k > 1e6]
    out, used, spare = [], set(), []
    faces = _straight([s for w in [*walls, *openings] for s in _sides(w)])
    for c in columns:
        for q, rows in _straight(list(_ring(c["poly"]))).items():
            faces[q] += rows
    for r in labels:
        at, (sx, sy) = Point(r["at"]), r["said"]
        want = sx * sy
        i = next((i for i, s in enumerate(spaces) if s.contains(at)), None)
        fit = False
        if i is not None and i not in used:
            x0, y0, x1, y1 = spaces[i].bounds
            sides, stated = sorted(((x1 - x0) * k, (y1 - y0) * k)), sorted((sx, sy))  # shafts in the corners make a room smaller than its stated size
            fit = abs(spaces[i].area * k * k - want) / want < .1 or (all(abs(a - b) / b < .06 for a, b in zip(sides, stated)) and spaces[i].area * k * k > .75 * want)
        if fit:
            used.add(i)
            out.append({**r, "poly": spaces[i], "area": round(spaces[i].area * k * k / 1e6, 2), "how": "outline and written size agree"})
            continue
        best = None
        for w, h in ((sx / k, sy / k), (sy / k, sx / k)):  # slide a box of the written size until both sides meet wall faces
            xs = [p for p, a, b in faces[0] if a < at.y < b and at.x - w < p < at.x]
            ys = [p for p, a, b in faces[1] if a < at.x < b and at.y - h < p < at.y]
            right = [p for p, a, b in faces[0] if a < at.y < b and p > at.x]
            low = [p for p, a, b in faces[1] if a < at.x < b and p > at.y]
            for x in xs:
                ex = min((abs(p - x - w) for p in right), default=99)
                for y in ys:
                    ey = min((abs(p - y - h) for p in low), default=99)
                    if best is None or ex + ey < best[0]:
                        best = (ex + ey, box(x, y, x + w, y + h))
        fits = best is not None and best[0] * k < 160
        w, h = sx / k, sy / k
        out.append({**r, "loose": True, "poly": best[1] if fits else box(at.x - w / 2, at.y - h / 2, at.x + w / 2, at.y + h / 2), "how": "written size, placed between walls" if fits else "written size, position is approximate"})
    placed = unary_union([r["poly"] for r in out if r.get("loose")])
    for i, s in enumerate(spaces):  # what is left: passages, stairs, shafts, and rooms whose size is not written
        if i in used:
            continue
        s = s.difference(placed)
        s = max(getattr(s, "geoms", [s]), key=lambda g: g.area)
        if s.is_empty or s.area * k * k < 1.2e6 or s.buffer(-250 / k).is_empty:
            continue
        inside = [w for w in text if PLACES.search(w["text"]) and not w["text"].upper().startswith(("FOR ", "REFER")) and s.contains(Point((w["box"][0] + w["box"][2]) / 2, (w["box"][1] + w["box"][3]) / 2))]
        name = max(inside, key=lambda w: (w["box"][2] - w["box"][0]) * (w["box"][3] - w["box"][1]))["text"] if inside else ""
        spare.append({"name": _clean(name)[:80], "said": None, "poly": s, "area": round(s.area * k * k / 1e6, 2), "how": "outline only, no size written"})
    return out + sorted(spare, key=lambda r: -r["area"]), plate


def _ring(p: Polygon):
    c = list(p.exterior.coords)
    return ((a[0], a[1], b[0], b[1]) for a, b in zip(c, c[1:]))


def _sides(w: dict):
    return _ring(_band(w))


# ---------------------------------------------------------------- symbols such as WCs and basins
def _symbols(shapes: list[dict], k: float) -> list[dict]:
    """Lines that touch belong to one symbol. Symbols of one size are one group for a person to name."""
    boxes = [d["rect"] for d in shapes if 20 / k < max(d["rect"].width, d["rect"].height) < 1600 / k]
    if not boxes:
        return []
    geo = [box(r.x0 - .35, r.y0 - .35, r.x1 + .35, r.y1 + .35) for r in boxes]
    blobs = unary_union(geo)
    found = []
    for g in getattr(blobs, "geoms", [blobs]):
        x0, y0, x1, y1 = g.bounds
        a, b = sorted(((x1 - x0 - .7) * k, (y1 - y0 - .7) * k))
        if 120 <= a and b <= 1500:
            found.append({"at": [round((x0 + x1) / 2, 1), round((y0 + y1) / 2, 1)], "size": [round(a), round(b)]})
    groups: list[dict] = []
    for f in sorted(found, key=lambda f: f["size"]):
        g = next((g for g in groups if abs(g["size"][0] - f["size"][0]) < 35 and abs(g["size"][1] - f["size"][1]) < 35), None)
        if g:
            g["points"].append(f["at"])
        else:
            groups.append({"size": f["size"], "points": [f["at"]]})
    return [g for g in sorted(groups, key=lambda g: -len(g["points"]))]


def guess(size: list[int], at: list[float], rooms: list[dict]) -> str | None:
    """A first idea from the size and the room. The person sees the symbol and decides."""
    a, b = size
    where = next((r["name"] for r in rooms if r["poly"].contains(Point(at))), "")
    if 340 <= a <= 660 and 735 <= b <= 830:
        return "wc"
    if 600 <= a <= 800 and 900 <= b <= 1050 and re.search(r"TOI|\bWC\b", where, re.I):  # a WC with grab rails
        return "wc"
    if 430 <= a <= 660 and 480 <= b < 735:
        return "sink" if re.search(r"LAB|PANTRY|KITCHEN|UTILITY|INSTRUMENT|PREPARATION", where, re.I) else "basin"
    if 330 <= a <= 430 and 380 <= b <= 480:
        return "urinal"
    return None


# ---------------------------------------------------------------- beams
def _beams(cols: list[dict], drawn: list, k: float) -> list[dict]:
    """A beam from each column to the next one in line, both ways. Sizes come from a person or the structural drawings."""
    c = [(p["poly"].centroid.x, p["poly"].centroid.y, p["poly"]) for p in cols if min(p["w"], p["d"]) * k >= 280 and max(p["w"], p["d"]) * k >= 450]
    tree = STRtree(drawn) if drawn else None
    out = []
    for i, (x, y, p) in enumerate(c):
        for axis in (0, 1):  # to the next one below, then to the right
            best = None
            for j, (u, v, q) in enumerate(c):
                along, off = (v - y, u - x) if axis == 0 else (u - x, v - y)
                if j != i and along > 0 and abs(off) * k < 420 and (best is None or along < best[0]):
                    best = (along, u, v, q)
            if best is None:
                continue
            line = LineString([(x, y), (x, best[2])] if axis == 0 else [(x, y), (best[1], y)]).difference(p).difference(best[3])
            if line.is_empty or line.geom_type != "LineString" or not 1000 < line.length * k < 14000:
                continue
            seen = bool(tree) and sum(tree.geometries[n].intersection(line.buffer(400 / k)).length for n in tree.query(line.buffer(400 / k))) > .5 * line.length
            out.append({"points": [list(map(float, q)) for q in line.coords], "mm": line.length * k, "drawn": seen})
    return out


# ---------------------------------------------------------------- the whole page
def _crop(ready, at: list[float], half: float) -> str:
    """A small picture of one symbol, so that a person can say what it is."""
    z = 48 / half
    pm = ready.get_pixmap(matrix=pymupdf.Matrix(z, z), clip=pymupdf.Rect(at[0] - half, at[1] - half, at[0] + half, at[1] + half), alpha=False)
    return base64.b64encode(pm.tobytes("png")).decode()


def read(path: str, page: int, helper: str | None, known: float | None = None) -> dict:
    """`known` is the scale a person set, in mm for one point. It is used only when the sheet does not prove its own."""
    doc = pymupdf.open(path)
    pg = doc[page]
    by = defaultdict(list)
    for d in pg.get_drawings():
        by[kind(d.get("layer"))].append(d)
    layered = bool(by.keys() - {"other"})
    rings, grid = [], []
    for d in by["tag"] + by["gridtag"]:
        r = d["rect"]
        if sum(i[0] == "c" for i in d["items"]) >= 4 and 6 < r.width < 45 and .8 < r.width / r.height < 1.25:
            name = d.get("layer") or ""
            if kind(name) == "gridtag":
                grid.append(r)
            elif not any(abs(r.x0 - o["box"][0]) + abs(r.y0 - o["box"][1]) < 3 for o in rings):
                rings.append({"box": [r.x0, r.y0, r.x1, r.y1], "fire": "FIRE" in name.upper()})
    text_only = words.text_only(doc)
    text = words.lines(text_only[page], helper, rings)
    marks = words.tags(text_only[page], rings, helper)

    cols = _columns(by["column"])
    from_cols = _scale_from_columns(cols)
    from_grid = _scale_from_grid(grid, text, from_cols[0] if from_cols else None)
    printed = next((int(m[1]) for w in text if (m := re.search(r"\b1\s*:\s*(\d{2,4})\b", w["text"])) and int(m[1]) in (20, 25, 50, 75, 100, 125, 150, 200, 250, 300, 400, 500)), None)
    k = from_grid[0] if from_grid else from_cols[0] if from_cols else known
    out = {"version": VERSION, "page": page, "layered": layered, "width": pg.rect.width, "height": pg.rect.height, "title": _title(text), "text": len(text), "says": sorted({m[1].title() + " floor" for w in [*text, *_title_block(pg, helper)] for m in re.finditer(r"\b(GROUND|FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH|STILT|TERRACE|BASEMENT) FLOOR\b", w["text"].upper())}),
           "scale": {"mm_per_point": k, "from_grid": [from_grid[1], round(from_grid[2] * 100, 3)] if from_grid else None, "from_columns": [from_cols[1], from_cols[0]] if from_cols else None,
                     "printed": printed, "printed_mm_per_point": printed * 25.4 / 72 if printed else None}}
    if k and not layered:
        by = defaultdict(list, pens.sort(by["other"], k, _segments, _straight))
        cols = _columns(by["column"])
    out["by_pen"] = bool(not layered and by["wall"])
    if not k or not (layered or out["by_pen"]):
        return {**out, "walls": [], "openings": [], "columns": [], "beams": [], "rooms": [], "symbols": [], "plate": None, "marks": [], "labels": [{"name": w["text"], "at": w["box"][:2]} for w in text if SIZE.search(w["text"])][:80]}

    lines = [s for d in by["wall"] for s in _segments(d)]
    walls = _walls(lines, cols, k)
    brick = STRtree([LineString([s[:2], s[2:]]) for d in by["brick"] for s in _segments(d)] or [Point(-9, -9)])
    for w in walls:
        w["material"] = "brick" if len(brick.query(_band(w), predicate="intersects")) >= max(2, (w["b"] - w["a"]) * k / 400) else "block"
    walls = _join(walls, k)
    line = lambda kinds: [LineString([s[:2], s[2:]]) for q in kinds for d in by[q] for s in _segments(d) if math.dist(s[:2], s[2:]) > .5]  # noqa: E731
    holes = _openings(walls, cols, line(["window"]), line(["door"]) + pens.swings(by["door"] if out["by_pen"] else []), line(["shaftdoor"]), marks, k)
    labels = [r for r in _labels(text, k) if not THINGS.search(r["name"])]
    beams = _beams(cols, line(["beam"]), k)
    rooms, plate = _rooms(labels, text, walls, holes, cols, [LineString(b["points"]).buffer(115 / k) for b in beams], k)
    mm = lambda v: round(v * k)  # noqa: E731
    flat = lambda p: [[round(x, 2), round(y, 2)] for x, y in list(p.simplify(.3).exterior.coords)[:-1]]  # noqa: E731
    ends = lambda w: [[round(w["p"], 2), round(w["a"], 2)], [round(w["p"], 2), round(w["b"], 2)]] if w["axis"] == 0 else [[round(w["a"], 2), round(w["p"], 2)], [round(w["b"], 2), round(w["p"], 2)]]  # noqa: E731
    out["columns"] = [{"minor": c["said"] is None and max(c["w"], c["d"]) * k < 450, "poly": flat(c["poly"]), "size": sorted((round(c["w"] * k / 5) * 5, round(c["d"] * k / 5) * 5))} for c in cols]
    out["walls"] = [{"points": ends(w), "mm": mm(w["b"] - w["a"]), "thick": mm(w["t"]), "material": w["material"]} for w in walls]
    out["openings"] = [{"kind": o["kind"], "tag": o["tag"], "points": ends(o), "width": mm(o["b"] - o["a"]), "wall": walls.index(o["wall"])} for o in holes]
    out["rooms"] = [{"name": r["name"], "said": r["said"], "area": r["area"] if r.get("area") else round(r["said"][0] * r["said"][1] / 1e6, 2), "poly": flat(r["poly"]), "how": r["how"]} for r in rooms]
    out["beams"] = [{"points": [[round(x, 2), round(y, 2)] for x, y in b["points"]], "mm": round(b["mm"]), "drawn": b["drawn"]} for b in beams]
    out["symbols"] = [{**g, "guess": guess(g["size"], g["points"][0], rooms)} for g in _symbols(by["plumbing"], k)[:24]]
    ready = pg.get_displaylist()
    for g in out["symbols"]:
        g["png"] = _crop(ready, g["points"][0], max(g["size"]) / k * .8)
    out["marks"] = [{"tag": m["tag"], "at": [round(v, 1) for v in m["at"]], "used": m["used"]} for m in marks]
    out["plate"] = {"poly": flat(plate), "area": round(plate.area * k * k / 1e6, 1)} if plate is not None else None
    out["layers"] = dict(Counter({q: len(v) for q, v in by.items()}))
    return out


def _title_block(page: pymupdf.Page, helper: str | None) -> list[dict]:
    """The corner that names the sheet. Its text may sit on a layer that is not a text layer."""
    r = page.rect
    corner = pymupdf.Rect(r.x0 + .8 * r.width, r.y0 + .6 * r.height, r.x1, r.y1)
    return words._ocr(page.get_pixmap(matrix=pymupdf.Matrix(3, 3), clip=corner, alpha=False).tobytes("png"), helper)


def _title(text: list[dict]) -> str:
    big = [w for w in text if re.search(r"\b(?:PLAN|FLOOR|LAYOUT|TERRACE|BASEMENT)\b", w["text"].upper()) and not w["up"] and len(w["text"]) < 60]
    return max(big, key=lambda w: w["box"][3] - w["box"][1])["text"].strip() if big else ""
