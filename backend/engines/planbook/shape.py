"""From room rectangles to walls, and from closed walls to doors and windows. Used for drawings without labelled walls and for new designs."""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

from shapely.geometry import LineString, Point, Polygon

from spine_geometry.build import TracedOpening, TracedWall, _host

EXT, PART = 230, 115
Rect = tuple[int, int, int, int]
SHY = {"bedroom", "bathroom", "wc", "store"}  # rooms people do not walk through
LIGHT = {"living", "living_kitchen", "bedroom", "study", "kitchen", "dining"}


def snap(rects: list[tuple[float, float, float, float]], reach: float = 350) -> list[Rect]:
    """Rooms are drawn with the wall between them as a gap. Move facing edges to the middle of that gap."""
    out = [list(r) for r in rects]
    for lo, hi, o0, o1 in ((0, 2, 1, 3), (1, 3, 0, 2)):
        edges = sorted((r[side], i, side) for i, r in enumerate(rects) for side in (lo, hi))
        groups: list[list[tuple[float, int, int]]] = []
        for e in edges:
            g = groups[-1] if groups else None
            mine = {i for _, i, _ in g} if g else set()
            if g and e[0] - g[0][0] <= reach and e[1] not in mine:
                g.append(e)
            else:
                groups.append([e])
        for g in groups:
            sides = {s for _, _, s in g}
            at = (min(v for v, _, _ in g) + max(v for v, _, _ in g)) / 2
            if len(sides) == 1:  # an outside face: the wall stands beyond it
                at += EXT / 2 if hi in sides else -EXT / 2
            for _, i, side in g:
                out[i][side] = round(at / 5) * 5
    return [tuple(r) for r in out]


def walls(rects: list[Rect]) -> list[TracedWall]:
    """A wall on every room edge: thin where two rooms meet, thick where only one does."""
    out = []
    for up in (True, False):
        a, b = (0, 1) if up else (1, 0)
        cuts = sorted({v for r in rects for v in (r[b], r[b + 2])})
        for at in sorted({v for r in rects for v in (r[a], r[a + 2])}):
            run: list | None = None
            for p, q in zip(cuts, cuts[1:]):
                on = any(at in (r[a], r[a + 2]) and r[b] <= p and q <= r[b + 2] for r in rects)
                n = sum(any(r[a] < at + d < r[a + 2] and r[b] < (p + q) / 2 < r[b + 2] for r in rects) for d in (-20, 20))
                t = EXT if n == 1 else PART
                if not on:
                    run = None
                elif run and run[2] == t:
                    run[1] = q
                else:
                    run = [p, q, t, at]
                    out.append((up, run))
    return [TracedWall(p1=(r[3], r[0]) if up else (r[0], r[3]), p2=(r[3], r[1]) if up else (r[1], r[3]), thickness=r[2]) for up, r in out]


@dataclass(frozen=True)
class Part:
    """A stretch of wall with the same room or rooms along all of it."""
    vertical: bool
    pos: int
    a: int
    b: int
    exterior: bool
    rooms: tuple[int, ...]


def sides(sk) -> list[Part]:
    """The walls, cut wherever the room beside them changes."""
    out = []
    bounds = [s.bounds for s in sk.rooms]
    for p in sk.pieces:
        cuts = {p.a, p.b}
        for s in sk.rooms:
            for x, y in [c for ring in (s.exterior, *s.interiors) for c in ring.coords]:
                across, along = (x, y) if p.vertical else (y, x)
                if abs(across - p.pos) <= 30 and p.a < along < p.b:
                    cuts.add(round(along))
        cuts = sorted(cuts)
        for a, b in zip(cuts, cuts[1:]):
            if b - a < 40:
                continue
            mid = (a + b) / 2
            spots = [Point((p.pos + d, mid) if p.vertical else (mid, p.pos + d)) for d in (-35, 35)]
            rooms = tuple(sorted({i for i, s in enumerate(sk.rooms) for q in spots if bounds[i][0] <= q.x <= bounds[i][2] and bounds[i][1] <= q.y <= bounds[i][3] and s.contains(q)}))
            last = out[-1] if out else None
            if last and (last.vertical, last.pos, last.b, last.rooms) == (p.vertical, p.pos, a, rooms):
                out[-1] = Part(p.vertical, p.pos, last.a, b, p.exterior, rooms)
            else:
                out.append(Part(p.vertical, p.pos, a, b, p.exterior, rooms))
    return out


def part_of(parts: list[Part], sk, o: TracedOpening) -> Part | None:
    """The stretch of wall an opening stands in."""
    h = _host(sk.pieces, o)
    if h is None:
        return None
    return min((p for p in parts if (p.vertical, p.pos) == (h[0].vertical, h[0].pos)), key=lambda p: max(p.a - h[1], h[1] - p.b, 0), default=None)


def free_spot(sk, p, width: int, openings: list[TracedOpening], near: tuple[float, float] | None = None, corner: bool = False) -> tuple[int, int] | None:
    """A place on this wall with room for the opening: near a point, at a corner, or in the middle."""
    taken = [(h[1], o.width) for o in openings if (h := _host(sk.pieces, o)) and (h[0].vertical, h[0].pos) == (p.vertical, p.pos)]
    lo, hi = p.a + 100 + width // 2, p.b - 100 - width // 2
    spots = [x for x in range(lo, hi + 1, 50) if all(abs(x - a) >= (w + width) / 2 + 60 for a, w in taken)]
    if not spots:
        return None
    if corner:  # two doors in one corner would hit each other
        doors = [o.at for o in openings if o.kind == "door"]
        spots = [x for x in spots if all(math.dist((p.pos, x) if p.vertical else (x, p.pos), d) > 1250 for d in doors)] or spots
    if near is not None:
        want = near[1] if p.vertical else near[0]
        x = min(spots, key=lambda s: abs(s - want))
    else:
        x = min(spots, key=lambda s: min(s - lo, hi - s) if corner else abs(s - (lo + hi) / 2))
    return (p.pos, x) if p.vertical else (x, p.pos)


def connect(sk, kinds: list[str], openings: list[TracedOpening], start: int, liking=None, suites: int = 0) -> int:
    """Give every room that cannot be reached a door, from the most fitting neighbour. Returns how many were added.
    `suites`: how many bathrooms may open only to a bedroom, one for each bedroom."""
    around, links = sides(sk), {i: set() for i in range(len(sk.rooms))}
    for o in openings:
        if o.kind == "door" and (h := part_of(around, sk, o)):
            ab = h.rooms
            if len(ab) == 2:
                links[ab[0]].add(ab[1])
                links[ab[1]].add(ab[0])
    usual = lambda a, b: {("passage", "passage"): .9, ("living", "passage"): .9}.get(tuple(sorted((a, b))), .15 if a in SHY and b in SHY else .8 if "passage" in (a, b) else .5)  # noqa: E731
    score, added, own = liking or usual, 0, set()
    while True:
        seen, line = {start}, deque([start])
        while line:
            for n in links[line.popleft()] - seen:
                seen.add(n)
                line.append(n)
        if len(seen) == len(sk.rooms):
            return added
        best = None
        for p in around:
            ab = p.rooms
            if len(ab) == 2 and (ab[0] in seen) != (ab[1] in seen):
                a, b = ab if ab[0] in seen else ab[::-1]
                w = 750 if kinds[b] in ("bathroom", "wc", "store") else 800
                at = free_spot(sk, p, w, openings, corner=True)
                worth = score(kinds[a], kinds[b]) - (.6 if kinds[a] in SHY and a != start and not (kinds[a] == "bedroom" and kinds[b] == "bathroom" and a not in own and len(own) < suites) else 0)
                if at and (best is None or worth > best[0]):
                    best = (worth, a, b, TracedOpening(kind="door", at=at, width=w))
        if best is None:
            return added
        openings.append(best[3])
        if kinds[best[1]] == "bedroom" and kinds[best[2]] == "bathroom":
            own.add(best[1])
        links[best[1]].add(best[2])
        links[best[2]].add(best[1])
        added += 1


def light(sk, kinds: list[str], openings: list[TracedOpening]) -> tuple[int, list[int]]:
    """A window for every room without one: a tenth of the floor for living rooms, a ventilator for bathrooms. Returns the count and the dark rooms."""
    around, has, added, dark = sides(sk), set(), 0, []
    for o in openings:
        if o.kind == "window" and (h := part_of(around, sk, o)):
            has |= set(h.rooms)
    for i, room in enumerate(sk.rooms):
        wet = kinds[i] in ("bathroom", "wc")
        if i in has or not (wet or kinds[i] in LIGHT):
            continue
        outer = sorted((p for p in around if p.rooms == (i,) and p.exterior), key=lambda p: p.a - p.b)
        need = 600 if wet else max(1200, -(-room.area // 12000 // 50) * 50 + 50)
        for p in outer:
            w = int(need) if wet else int(min(need, 5000, (p.b - p.a - 400) // 50 * 50))
            at = free_spot(sk, p, w, openings) if w >= 600 else None
            while at is None and w > 1200 and not wet:
                w -= 200
                at = free_spot(sk, p, w, openings)
            if at:
                openings.append(TracedOpening(kind="window", at=at, width=w, **({"sill": 1500, "height": 600} if wet else {})))
                added += 1
                need -= w
                if wet or need <= 0:
                    break
        if not any(o.kind == "window" and (h := part_of(around, sk, o)) and i in h.rooms for o in openings):
            dark.append(i)
    return added, dark


def where(sk, point) -> int | None:
    return next((i for i, s in enumerate(sk.rooms) if s.contains(Point(point))), None)


def front_door(sk, kinds: list[str], openings: list[TracedOpening], near: Polygon | None = None) -> TracedOpening | None:
    """On an outside wall of the entry, else of a passage or living room."""
    best = None
    order = {"entry": 0, "passage": 1, "living": 2, "living_kitchen": 2, "dining": 3}
    for p in sides(sk):
        ab = p.rooms
        if not p.exterior or len(ab) != 1 or p.b - p.a < 1150:
            continue
        for width in (1000, 900):
            at = free_spot(sk, p, width, openings, corner=True) if near is None else free_spot(sk, p, width, openings, near=near.centroid.coords[0])
            if at:
                away = near.distance(LineString([at, (at[0] + 1, at[1])])) if near is not None else 0
                rank = (away, order.get(kinds[ab[0]], 9), -(p.b - p.a))
                if best is None or rank < best[0]:
                    best = (rank, TracedOpening(kind="door", at=at, width=width, main=True))
                break
    return best[1] if best else None
