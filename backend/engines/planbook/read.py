"""One labelled drawing to a Spine plan.

The labels are boxes in pixels: walls, doors, windows, railings and rooms. The drawings carry no scale, so it is taken from
things with a usual size: a door leaf (0.8 m) and a bed (2.05 m). Expect about 5 to 10% error in every length.
"""
from __future__ import annotations

import statistics
import uuid
from dataclasses import dataclass
from pathlib import Path

from PIL import Image
from shapely.geometry import Point, Polygon, box

from planbook import shape
from spine_agents.layout import default_settings
from spine_geometry.build import Problem, Trace, TracedOpening, TracedRoom, TracedWall, TraceError, _host, build_plan, skeleton
from spine_geometry.schema import Plan

STRUCTURE = ("wall", "door", "window", "railing", "link")
ROOMS = ("bedroom", "bathroom", "kitchen", "living", "dining", "entry", "store", "balcony", "terrace", "passage")
TITLE = {"bedroom": "Bedroom", "bathroom": "Bathroom", "kitchen": "Kitchen", "living": "Living room", "living_kitchen": "Living and kitchen", "dining": "Dining", "entry": "Entry", "store": "Store", "balcony": "Balcony", "terrace": "Terrace", "passage": "Passage"}
KIND = {"dining": "living", "entry": "passage", "terrace": "balcony"}  # Spine has no such kinds
DOOR, BED = 800, 2050
Box = tuple[float, float, float, float]


@dataclass
class Sheet:
    id: int
    width: int
    height: int
    structure: dict[str, list[Box]]
    rooms: list[tuple[str, Box]]
    furniture: list[tuple[str, Box]]
    mm: float  # millimetres in one pixel
    scale_from: str


def ids(folder: Path) -> list[int]:
    return sorted(int(p.stem.rsplit("_", 1)[1]) for p in (folder / "images").glob("floorplan_*.png"))


def names(folder: Path) -> list[str]:
    line = next(x for x in (folder / "data.yaml").read_text().splitlines() if x.startswith("names:"))
    return [x.strip().strip("'\"") for x in line.split("[", 1)[1].rsplit("]", 1)[0].split(",")]


def _boxes(path: Path, w: int, h: int) -> list[tuple[int, Box]]:
    out = []
    for line in path.read_text().splitlines() if path.is_file() else ():
        if line.strip():
            c, x, y, bw, bh = line.split()
            x, y, bw, bh = float(x) * w, float(y) * h, float(bw) * w, float(bh) * h
            out.append((int(c), (x - bw / 2, y - bh / 2, x + bw / 2, y + bh / 2)))
    return out


def load(folder: Path, n: int, things: list[str]) -> Sheet:
    with Image.open(folder / "images" / f"floorplan_{n}.png") as im:
        w, h = im.size
    f = f"floorplan_{n}.txt"
    s: dict[str, list[Box]] = {k: [] for k in STRUCTURE}
    for c, b in _boxes(folder / "labels/structure" / f, w, h):
        s[STRUCTURE[c]].append(b)
    rooms = [(ROOMS[c], b) for c, b in _boxes(folder / "labels/rooms" / f, w, h)]
    stuff = [(things[c], b) for c, b in _boxes(folder / "labels/furniture" / f, w, h)]
    long = lambda b: max(b[2] - b[0], b[3] - b[1])  # noqa: E731
    doors, beds = [long(b) for b in s["door"]], [long(b) for k, b in stuff if k == "bed"]
    guess = ([DOOR / statistics.median(doors)] if len(doors) >= 2 else []) + ([BED / statistics.median(beds)] if beds else [])
    how = " and ".join(x for x, ok in (("doors", len(doors) >= 2), ("beds", beds)) if ok)
    if len(guess) == 2 and max(guess) / min(guess) > 1.35:  # they disagree: a door label often covers a double door, a bed rarely lies
        guess, how = guess[1:], "beds"
    if not guess and s["window"]:
        guess, how = [1400 / statistics.median(map(long, s["window"]))], "windows"
    if not guess and (small := [min(b[2] - b[0], b[3] - b[1]) for k, b in rooms if k in ("bathroom", "entry")]):
        guess, how = [1650 / statistics.median(small)], "the width of small rooms"
    if not guess and rooms:
        guess, how = [3000 / statistics.median(min(b[2] - b[0], b[3] - b[1]) for _, b in rooms)], "the usual size of rooms (rough)"
    return Sheet(n, w, h, s, rooms, stuff, statistics.mean(guess) if guess else 0.0, how)


def _line(b: Box, k: float, height: int) -> tuple[tuple[int, int], tuple[int, int], int, bool]:
    """A box to its centre line in millimetres, y upwards."""
    x0, x1, y0, y1 = b[0] * k, b[2] * k, (height - b[3]) * k, (height - b[1]) * k
    if y1 - y0 > x1 - x0:
        x = round((x0 + x1) / 2)
        return (x, round(y0)), (x, round(y1)), round(x1 - x0), True
    y = round((y0 + y1) / 2)
    return (round(x0), y), (round(x1), y), round(y1 - y0), False


def _straight(parts: list[list]) -> None:
    """Pieces of one wall are often drawn a little off each other. Put pieces that touch end to end on one line."""
    for upright in (True, False):
        mine = [p for p in parts if p[3] is upright]
        c, a = (0, 1) if upright else (1, 0)
        group = list(range(len(mine)))

        def top(i: int) -> int:
            while group[i] != i:
                i = group[i]
            return i
        for i, p in enumerate(mine):
            for j, q in enumerate(mine[:i]):
                gap = max(p[0][a], q[0][a]) - min(p[1][a], q[1][a])
                if gap <= 120 and abs(p[0][c] - q[0][c]) <= max(60, abs(p[2] - q[2]) / 2 + 40):
                    group[top(i)] = top(j)
        for g in {top(i) for i in range(len(mine))}:
            same = [p for i, p in enumerate(mine) if top(i) == g]
            size = sum(p[1][a] - p[0][a] for p in same) or 1
            at = round(sum(p[0][c] * (p[1][a] - p[0][a]) for p in same) / size)
            thick = round(sum(p[2] * (p[1][a] - p[0][a]) for p in same) / size)
            for p in same:
                for end in (0, 1):
                    q = list(p[end])
                    q[c] = at
                    p[end] = tuple(q)
                p[2] = thick


def to_plan(s: Sheet, key: uuid.UUID, height: int = 2750) -> tuple[Plan, list[str]]:
    """The plan, and what was joined, assumed or left out. Uses the labelled walls; when they do not close, the room outlines."""
    if not s.mm:
        raise TraceError([Problem(message="There is nothing with a known size to take the scale from.")])
    rooms = [(n, box(b[0] * s.mm, (s.height - b[3]) * s.mm, b[2] * s.mm, (s.height - b[1]) * s.mm)) for n, b in s.rooms]
    first, open_ = None, 99
    if s.structure["wall"]:
        try:
            walls, holes = _drawn(s)
            plan, notes, open_ = _finish(s, key, height, walls, holes, rooms)
            if not open_:
                return plan, notes
            first = plan, notes
        except (TraceError, ValueError):  # pydantic's error is a ValueError
            pass
    if rooms:
        try:
            _, holes = _drawn(s)
            big = [r for r in rooms if min(r[1].bounds[2] - r[1].bounds[0], r[1].bounds[3] - r[1].bounds[1]) > 500]
            plan, notes, still = _finish(s, key, height, shape.walls(shape.snap([r[1].bounds for r in big])), holes, big)
            if first is not None and open_ <= max(still, len(rooms) // 8):
                return first
            return plan, ["Walls assumed from the room outlines" if not s.structure["wall"] else "Labelled walls do not close, so the room outlines were used", *notes]
        except (TraceError, ValueError):
            if first is None:
                raise
    if first is None:
        raise TraceError([Problem(message="The walls do not close around any room.")])
    return first


def _drawn(s: Sheet) -> tuple[list[TracedWall], list[TracedOpening]]:
    parts, holes = [], []
    for kind in ("wall", "railing", "door", "window"):
        for b in s.structure[kind]:
            p1, p2, t, up = _line(b, s.mm, s.height)
            long = max(abs(p2[0] - p1[0]), abs(p2[1] - p1[1]))
            if long < 1.15 * t and kind == "wall":
                continue  # a column or a corner block
            parts.append([p1, p2, min(600, max(75, t)), up])
            if kind in ("door", "window"):
                holes.append((kind, parts[-1], long))
    _straight(parts)
    for p in parts:  # reach over small breaks, to the wall each end points at
        a, c = (1, 0) if p[3] else (0, 1)
        for end, sign in ((0, -1), (1, 1)):
            best = None
            for q in parts:
                gap = sign * (q[0][a] - p[end][a])
                if q[3] is not p[3] and -q[2] <= gap <= 450 and q[0][c] - 200 <= p[end][c] <= q[1][c] + 200 and (best is None or abs(gap) < abs(best[0])):
                    best = (gap, q[0][a])
            if best:
                v = list(p[end])
                v[a] = best[1]
                p[end] = tuple(v)
    walls = [TracedWall(p1=p[0], p2=p[1], thickness=p[2]) for p in parts if max(abs(p[1][0] - p[0][0]), abs(p[1][1] - p[0][1])) >= 50]
    return walls, [TracedOpening(kind=kind, at=((p[0][0] + p[1][0]) // 2, (p[0][1] + p[1][1]) // 2), width=min(6000, max(300, long))) for kind, p, long in holes]


def _finish(s: Sheet, key: uuid.UUID, height: int, walls: list[TracedWall], holes: list[TracedOpening], rooms: list) -> tuple[Plan, list[str], int]:
    """Names the spaces, places the openings, and adds what a home cannot do without. Also returns how many rooms stayed open."""
    sk, notes = skeleton(walls), []
    if not sk.rooms:
        raise TraceError(sk.problems or [Problem(message="The walls do not close around any room.")])
    kinds = []
    for space in sk.rooms:
        found = [n for _, n in sorted(((space.intersection(r).area, n) for n, r in rooms if space.intersection(r).area > 0.4 * min(space.area, r.area)), reverse=True)]
        if not found:
            kinds.append("store" if space.area < 2.5e6 else "passage")
        elif "kitchen" in found and ("living" in found or "dining" in found):
            kinds.append("living_kitchen")
        else:
            kinds.append(found[0] if len(found) == 1 else next((x for x in ("bedroom", "living", "kitchen", "bathroom") if x in found), found[0]))
        if len(found) > 1:
            notes.append(f"No wall between {', '.join(TITLE[x].lower() for x in found)}: one space")
    seen: dict[str, int] = {}
    named = []
    for space, kind in zip(sk.rooms, kinds):
        seen[kind] = seen.get(kind, 0) + 1
        named.append(TracedRoom(at=_inside(space), name=TITLE[kind] + (f" {seen[kind]}" if kinds.count(kind) > 1 else ""), room_kind=KIND.get(kind, kind)))
    open_ = sum(not any(sp.intersection(r).area > 0.4 * min(sp.area, r.area) for sp in sk.rooms) for _, r in rooms)
    if open_:
        notes.append(f"{open_} labelled room{'s' if open_ > 1 else ''} not closed by walls")
    openings, lost = _fit(sk, [h.model_copy() for h in holes])
    if lost:
        notes.append(f"{lost} opening{'s' if lost > 1 else ''} could not be placed")
    entry = next((r for n, r in rooms if n == "entry"), None)
    parts = shape.sides(sk)
    outside = [o for o in openings if o.kind == "door" and (h := shape.part_of(parts, sk, o)) and h.exterior and h.rooms and kinds[h.rooms[0]] not in ("balcony", "terrace")]
    if outside:
        main = min(outside, key=lambda o: entry.distance(Point(o.at)) if entry is not None else -o.width)
        main.main = True
    else:
        main = shape.front_door(sk, kinds, openings, entry)
        if main is None:
            raise TraceError([Problem(message="There is no outside wall free for a front door.")])
        openings.append(main)
        notes.append("Front door assumed")
    start = shape.part_of(parts, sk, main).rooms[0]
    if n := shape.connect(sk, kinds, openings, start):
        notes.append(f"{n} inside door{'s' if n > 1 else ''} assumed")
    if not s.structure["window"]:
        n, _ = shape.light(sk, kinds, openings)
        notes.append(f"{n} windows assumed")
    wet = [r for r, k in zip(sk.rooms, kinds) if k == "bathroom"]
    for o in openings:  # a small window beside a bathroom is a high ventilator
        if o.kind == "window" and o.width <= 750 and any(r.distance(Point(o.at)) < 50 for r in wet):
            o.sill, o.height = 1500, 600
    trace = Trace(walls=walls, openings=openings, rooms=named, wall_height=height, door_height=2100, window_sill=900, window_height=1200)
    return build_plan(key, "book", trace, default_settings(), {"layout": "traced", "source": f"AntPlan {s.id}", "notes": notes}), notes, open_


def _inside(p: Polygon) -> tuple[int, int]:
    c = p.representative_point()
    return round(c.x), round(c.y)


def _fit(sk, openings: list[TracedOpening]) -> tuple[list[TracedOpening], int]:
    """Keep what fits on its wall. A wide opening is made as wide as its wall allows."""
    good, placed, lost = [], [], 0
    for o in sorted(openings, key=lambda o: (o.kind != "door", -o.width)):
        host = _host(sk.pieces, o)
        if host is None:
            lost += 1
            continue
        run, along = host
        o.width = min(o.width, run.b - run.a - 20) // 2 * 2
        half = (o.width + 1) // 2
        at = min(max(along, run.a + half), run.b - half) if run.b - run.a >= 2 * half else along
        if o.width < 300 or any(r is run and abs(a - at) < (w + o.width) / 2 for r, a, w in placed):
            lost += 1
            continue
        placed.append((run, at, o.width))
        good.append(o)
    return good, lost
