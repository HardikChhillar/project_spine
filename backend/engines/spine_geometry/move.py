"""Move a whole straight wall line by hand. Rooms, joining walls, openings, furniture and the slab follow.

A line is every wall piece that must move together so each room keeps its shape. Input plans are never changed.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from shapely.geometry import Point as Pt
from shapely.geometry import Polygon

from spine_geometry.edit import EditError
from spine_geometry.schema import Plan, Room, Wall, Window

TOL, CORNER, LEAST_WINDOW, LEAST_PIECE = 2, 120, 450, 120
MIN_SIDE = {"kitchen": 1900, "bathroom": 1300, "wc": 1100, "passage": 1150, "store": 1200, "utility": 1200, "balcony": 1100}
LIVE_IN = 2400  # smallest centre-line side for other rooms; this tool's own limit, not a building rule
MOST_OUTSIDE = 20000


@dataclass
class Line:
    axis: int  # 0: a vertical wall that moves left and right. 1: a horizontal wall that moves up and down
    at: int
    a: int
    b: int
    walls: list[Wall]
    edges: list[tuple[Room, int, int, int, int]] = field(default_factory=list)  # room, corner i, corner j, side, far edge


def corners(r: Room) -> list[tuple[int, int]]:
    if r.geometry.rect:
        x0, y0, x1, y1 = r.geometry.rect
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return [tuple(p) for p in r.geometry.polygon]


def _edges(r: Room, axis: int):
    """(i, j, at, low, high) of every room edge that runs across `axis`."""
    pts = corners(r)
    for i, p in enumerate(pts):
        j = (i + 1) % len(pts)
        q = pts[j]
        if abs(p[axis] - q[axis]) <= TOL and p[1 - axis] != q[1 - axis]:
            yield i, j, p[axis], min(p[1 - axis], q[1 - axis]), max(p[1 - axis], q[1 - axis])


def _axis(w: Wall) -> int | None:
    p, q = w.geometry.p1, w.geometry.p2
    return 0 if abs(p[0] - q[0]) <= TOL else 1 if abs(p[1] - q[1]) <= TOL else None


def line_of(plan: Plan, wall_id: uuid.UUID) -> Line | None:
    """The full line this wall belongs to, or None when it is slanted or has no room beside it."""
    wall = next((w for w in plan.walls() if w.stable_id == wall_id), None)
    if wall is None:
        raise EditError("That wall is not in the plan.")
    axis = _axis(wall)
    if axis is None:
        return None
    at, along = wall.geometry.p1[axis], 1 - axis
    a, b = sorted((wall.geometry.p1[along], wall.geometry.p2[along]))
    pieces = [(w, *sorted((w.geometry.p1[along], w.geometry.p2[along]))) for w in plan.walls() if _axis(w) == axis and abs(w.geometry.p1[axis] - at) <= TOL]
    beside = [(r, i, j, lo, hi) for r in plan.rooms() for i, j, c, lo, hi in _edges(r, axis) if abs(c - at) <= TOL]
    while True:
        span = [(lo, hi) for *_, lo, hi in [*pieces, *beside] if lo < b - TOL and hi > a + TOL]
        na, nb = min([a, *(s[0] for s in span)]), max([b, *(s[1] for s in span)])
        if (na, nb) == (a, b):
            break
        a, b = na, nb
    line = Line(axis, at, a, b, [w for w, lo, hi in pieces if lo < b - TOL and hi > a + TOL])
    for r, i, j, lo, hi in beside:
        if not (lo < b - TOL and hi > a + TOL):
            continue
        shape, mid = Polygon(corners(r)), (lo + hi) / 2
        side = 1 if shape.contains(Pt((at - 20, mid) if axis == 0 else (mid, at - 20))) else -1  # 1: grows when the line moves up or right
        far = [c for _, _, c, l2, h2 in _edges(r, axis) if (at - c) * side > TOL and l2 < hi - TOL and h2 > lo + TOL]
        if far:
            line.edges.append((r, i, j, side, max(far) if side == 1 else min(far)))
    return line if line.edges else None


def _joining(plan: Plan, line: Line):
    """(wall, 0 or 1 for its end) for walls that end on this line."""
    mine = {w.stable_id for w in line.walls}
    for w in plan.walls():
        if w.stable_id in mine or _axis(w) == line.axis:  # a wall in line across a junction is not attached
            continue
        for k, p in enumerate((w.geometry.p1, w.geometry.p2)):
            if abs(p[line.axis] - line.at) <= max(x.geometry.thickness for x in line.walls) // 2 + TOL and line.a - TOL <= p[1 - line.axis] <= line.b + TOL:
                yield w, k


def _meets(plan: Plan, line: Line):
    """(ends that must follow the line, pairs of pieces that are really one wall running past its end).

    Where the line stops against a wall that carries on both ways, that wall stays still. Its two pieces become one,
    so the junction can slide along it, past other junctions too.
    """
    ends = list(_joining(plan, line))
    follow, pairs, used = [], [], set()
    for w, k in ends:
        if w.stable_id in used:
            continue
        p = (w.geometry.p1, w.geometry.p2)[k]
        twin = None
        if min(abs(p[1 - line.axis] - line.a), abs(p[1 - line.axis] - line.b)) <= TOL and _axis(w) == 1 - line.axis:
            for v, n in ends:
                q = (v.geometry.p1, v.geometry.p2)[n]
                if v is not w and v.stable_id not in used and _axis(v) == 1 - line.axis and abs(q[0] - p[0]) <= TOL and abs(q[1] - p[1]) <= TOL and v.geometry.thickness == w.geometry.thickness and v.props == w.props:
                    twin = v
        if twin:
            pairs.append((w, twin))
            used |= {w.stable_id, twin.stable_id}
        else:
            follow.append((w, k))
    return follow, pairs


def _join(plan: Plan, w: Wall, v: Wall) -> None:
    """Make two end-to-end pieces one wall. Openings keep their place and the side they open to."""
    al = 1 - _axis(w)
    pts = sorted([w.geometry.p1, w.geometry.p2, v.geometry.p1, v.geometry.p2], key=lambda p: p[al])
    fixed = w.geometry.p1[1 - al]
    start, end = pts[0][al], pts[-1][al]
    for o in [*plan.doors(), *plan.windows()]:
        host = w if o.geometry.wall_stable_id == w.stable_id else v if o.geometry.wall_stable_id == v.stable_id else None
        if host is None:
            continue
        sign = 1 if host.geometry.p2[al] > host.geometry.p1[al] else -1
        pos = host.geometry.p1[al] + sign * o.geometry.offset
        if sign == -1 and not isinstance(o, Window):
            o.geometry.hinge = "end" if o.geometry.hinge == "start" else "start"
            o.geometry.swing = -o.geometry.swing
        o.geometry.wall_stable_id, o.geometry.offset = w.stable_id, pos - start
    w.geometry.p1, w.geometry.p2 = ((start, fixed), (end, fixed)) if al == 0 else ((fixed, start), (fixed, end))
    plan.elements = [e for e in plan.elements if e.stable_id != v.stable_id]


def outside(plan: Plan) -> tuple[int, int, int, int]:
    pts = [(p, w.geometry.thickness // 2) for w in plan.walls() for p in (w.geometry.p1, w.geometry.p2)]
    return (min(p[0] - h for p, h in pts), min(p[1] - h for p, h in pts), max(p[0] + h for p, h in pts), max(p[1] + h for p, h in pts))


def limits(plan: Plan, line: Line) -> tuple[int, int]:
    """How far the line may move, as (least, most). A room already under its limit may grow but not shrink."""
    low, high = [], []
    for r, _, _, side, far in line.edges:
        room_for = max(0, abs(line.at - far) - MIN_SIDE.get(r.props.room_kind, LIVE_IN))
        (low if side == 1 else high).append(room_for)
    for w, k in _meets(plan, line)[0]:
        ends = (w.geometry.p1, w.geometry.p2)
        gap = ends[1 - k][line.axis] - ends[k][line.axis]
        if _axis(w) is None:
            return 0, 0
        (high if gap > 0 else low).append(max(0, abs(gap) - LEAST_PIECE))
    box = outside(plan)
    spare = max(0, MOST_OUTSIDE - (box[2 + line.axis] - box[line.axis]))
    sides = {s for *_, s, _ in line.edges}
    if sides == {1}:
        high.append(spare)
    if sides == {-1}:
        low.append(spare)
    return -min(low, default=0), min(high, default=0)


def move(plan: Plan, wall_id: uuid.UUID, by: int) -> Plan:
    new = plan.model_copy(deep=True)
    line = line_of(new, wall_id)
    if line is None:
        raise EditError("That wall cannot be moved. It is slanted, or no closed room touches it.")
    if by == 0:
        return new
    low, high = limits(new, line)
    if not low <= by <= high:
        raise EditError(f"That wall can move {-low} mm one way and {high} mm the other before a room gets too narrow, it meets another wall, or the flat passes 20 m.")
    follow, pairs = _meets(new, line)
    for w, v in pairs:
        _join(new, w, v)
    ax, walls = line.axis, {w.stable_id: w for w in new.walls()}

    def shift(p, axis=ax, d=by):
        return (p[0] + d, p[1]) if axis == 0 else (p[0], p[1] + d)

    def place(o):  # the opening's position along its wall's own axis
        g = walls[o.geometry.wall_stable_id].geometry
        al = 1 - (_axis(walls[o.geometry.wall_stable_id]) or 0)
        return al, g.p1[al], 1 if g.p2[al] > g.p1[al] else -1

    openings, before = [*new.doors(), *new.windows()], {}
    for o in openings:
        host = walls[o.geometry.wall_stable_id]
        if _axis(host) is None:
            continue
        al, start, sign = place(o)
        pos = start + sign * o.geometry.offset
        serves = [(r, i, j) for r in new.rooms() for i, j, c, lo, hi in _edges(r, 1 - al) if abs(c - host.geometry.p1[1 - al]) <= TOL and lo <= pos <= hi]
        before[o.stable_id] = (pos, serves)
    boxes = {r.stable_id: Polygon(corners(r)).bounds for r in new.rooms()}
    inside = [(f, next((r for r in new.rooms() if Polygon(corners(r)).contains(Pt((f.geometry.rect[0] + f.geometry.rect[2]) / 2, (f.geometry.rect[1] + f.geometry.rect[3]) / 2))), None)) for f in new.furniture()]

    for w in line.walls:
        w.geometry.p1, w.geometry.p2 = shift(w.geometry.p1), shift(w.geometry.p2)
    for w, k in follow:
        if k == 0:
            w.geometry.p1 = shift(w.geometry.p1)
        else:
            w.geometry.p2 = shift(w.geometry.p2)
    todo: dict[uuid.UUID, tuple[Room, set[int]]] = {}
    for r, i, j, *_ in line.edges:
        todo.setdefault(r.stable_id, (r, set()))[1].update((i, j))
    for r, idx in todo.values():
        pts = [shift(p) if n in idx else p for n, p in enumerate(corners(r))]
        if not Polygon(pts).is_valid:
            raise EditError(f"{r.props.name} would lose its shape.")
        if r.geometry.rect:
            r.geometry.rect = (pts[0][0], pts[0][1], pts[2][0], pts[2][1])
        else:
            r.geometry.polygon = pts

    for o in openings:
        if o.stable_id not in before:
            continue
        pos, serves = before[o.stable_id]
        al, start, sign = place(o)
        host = walls[o.geometry.wall_stable_id]
        spans = [sorted((host.geometry.p1[al], host.geometry.p2[al]))] + [sorted((corners(r)[i][al], corners(r)[j][al])) for r, i, j in serves]
        lo, hi = max(s[0] for s in spans) + CORNER, min(s[1] for s in spans) - CORNER
        width, name = o.geometry.width, " and ".join(r.props.name for r, *_ in serves) or "that wall"
        same = (o.geometry.offset, width) if start + sign * o.geometry.offset == pos else None
        if same and (pos - width / 2 >= lo or not {r.stable_id for r, *_ in serves} & set(todo)) and pos + width / 2 <= hi:
            continue
        if hi - lo < width:
            if not isinstance(o, Window) or hi - lo < min(LEAST_WINDOW, width):
                raise EditError(f"There would be no space left for the {o.kind} of {name}.")
            o.geometry.width = width = int((hi - lo) // 10 * 10)
        pos = min(max(pos, lo + width / 2), hi - width / 2)
        o.geometry.offset = round((pos - start) * sign)
    for n, o in enumerate(openings):
        for q in openings[n + 1:]:
            if o.geometry.wall_stable_id == q.geometry.wall_stable_id and abs(o.geometry.offset - q.geometry.offset) < (o.geometry.width + q.geometry.width) / 2 + 50:
                raise EditError(f"A {o.kind} and a {q.kind} on the same wall would touch.")

    for f, r in inside:
        if r is None or r.stable_id not in todo:
            continue
        old, now, rect = boxes[r.stable_id], Polygon(corners(r)).bounds, list(f.geometry.rect)
        lo_gap, hi_gap = rect[ax] - old[ax], old[2 + ax] - rect[2 + ax]  # stay against the nearer wall
        d = round(now[ax] - old[ax] if lo_gap <= hi_gap else now[2 + ax] - old[2 + ax])
        room, long = now[2 + ax] - now[ax], rect[2 + ax] - rect[ax]
        gap = min(115, max(0, (room - long) / 2))  # keep clear of the wall itself when there is space
        d = round(min(max(rect[ax] + d, now[ax] + gap), now[2 + ax] - gap - long)) - rect[ax]
        rect[ax] += d
        rect[2 + ax] += d
        f.geometry.rect = tuple(rect)

    box = outside(new)
    for s in new.slabs():
        s.geometry.rect = box
    if "footprint_mm" in new.meta:
        new.meta["footprint_mm"] = [box[2] - box[0], box[3] - box[1]]
    if box[0] or box[1]:
        _to_origin(new, -box[0], -box[1])
    try:
        return Plan.model_validate(new.model_dump(mode="json"))
    except ValueError as exc:
        raise EditError("That move would leave a door or window without space on its wall.") from exc


def _to_origin(plan: Plan, dx: int, dy: int) -> None:
    """Keep the outside south-west corner at 0,0 after the west or south wall moves."""
    def pt(p):
        return (p[0] + dx, p[1] + dy)

    def box(r):
        return (r[0] + dx, r[1] + dy, r[2] + dx, r[3] + dy)
    for w in plan.walls():
        w.geometry.p1, w.geometry.p2 = pt(w.geometry.p1), pt(w.geometry.p2)
    for r in plan.rooms():
        if r.geometry.rect:
            r.geometry.rect = box(r.geometry.rect)
        else:
            r.geometry.polygon = [pt(p) for p in r.geometry.polygon]
    for e in [*plan.furniture(), *plan.slabs()]:
        e.geometry.rect = box(e.geometry.rect)


def resize(plan: Plan, room_id: uuid.UUID, by: int, axis: int | None = None, outer: bool = False) -> tuple[Plan, str] | None:
    """Grow (or shrink) a room by moving the inside wall with the most space to spare. None when no wall can go that far."""
    best = None
    for h in handles(plan)["lines"]:
        ln = line_of(plan, uuid.UUID(h["wall"]))
        mine = [e for e in ln.edges if e[0].stable_id == room_id]
        if (h["outer"] is not None) != outer or not mine or axis not in (None, h["axis"]):
            continue
        d = by * mine[0][3]
        spare = h["high"] - d if d > 0 else d - h["low"]
        if spare < 0 or (best and spare <= best[0]):
            continue
        try:
            other = {e[0].props.name for e in ln.edges if e[3] != mine[0][3]}
            best = (spare, move(plan, uuid.UUID(h["wall"]), d), ", ".join(sorted(other)))
        except EditError:
            continue
    return best and best[1:]


def handles(plan: Plan) -> dict:
    """What the screen needs to let a person drag: each line, how far it goes, and the rooms it changes."""
    ded, box, lines, seen = plan.settings.clear_deduction_mm.value, outside(plan), [], set()
    for w in plan.walls():
        if w.stable_id in seen:
            continue
        ln = line_of(plan, w.stable_id)
        if ln is None:
            continue
        seen |= {x.stable_id for x in ln.walls}
        low, high = limits(plan, ln)
        rooms = []
        for r, i, j, side, far in ln.edges:
            c = corners(r)
            rooms.append({"name": r.props.name, "side": side, "far": far, "mid": (c[i][1 - ln.axis] + c[j][1 - ln.axis]) // 2, "size": abs(ln.at - far) - ded})
        lines.append({"wall": str(w.stable_id), "axis": ln.axis, "at": ln.at, "a": ln.a, "b": ln.b, "low": low, "high": high, "rooms": rooms,
                      "outer": box[2 + ln.axis] - box[ln.axis] if len({x["side"] for x in rooms}) == 1 else None})
    dots = [{"x": v["at"], "y": h["at"], "v": v["wall"], "h": h["wall"]} for v in lines if v["axis"] == 0 for h in lines if h["axis"] == 1
            and v["a"] - TOL <= h["at"] <= v["b"] + TOL and h["a"] - TOL <= v["at"] <= h["b"] + TOL]
    size = {}
    for r in plan.rooms():
        x0, y0, x1, y1 = Polygon(corners(r)).bounds
        size[str(r.stable_id)] = [round(x1 - x0) - ded, round(y1 - y0) - ded]
    return {"lines": lines, "dots": dots, "rooms": size}
