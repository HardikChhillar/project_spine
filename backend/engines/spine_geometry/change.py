"""Every change a person or the chat can make to a finished plan, as one list of small operations.

Each operation returns a new plan and a short plain sentence, or raises EditError with a reason a person can act on.
Lengths are millimetres. Operations replay in order, so a draft can be undone step by step.
"""
from __future__ import annotations

import math
import re
import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field
from shapely.geometry import LineString, Polygon, box
from shapely.geometry import Point as Pt
from shapely.ops import split, unary_union

from spine_geometry import move as mv
from spine_geometry import ops, stairs
from spine_geometry.edit import EditError
from spine_geometry.schema import (Door, DoorGeometry, DoorProps, Furniture, FurnitureGeometry, FurnitureProps, Plan, Room, RoomGeometry, RoomKind, RoomProps, Wall,
                                   WallGeometry, WallProps, Window, WindowGeometry, WindowProps, wall_length)

NEAR, CLEAR = 3, 100  # touching; space kept between an opening and a corner
HABITABLE = {"living", "living_kitchen", "bedroom", "study"}
FURNITURE = {"Double bed": (1800, 2000, 500), "King bed": (2000, 2100, 500), "Single bed": (900, 2000, 500), "Bunk bed": (1000, 2000, 1700), "Bedside table": (450, 400, 500), "Wardrobe": (1500, 600, 2100), "Dressing table": (1000, 450, 1400),
             "Sofa": (2000, 900, 800), "L-shaped sofa": (2600, 1800, 800), "Armchair": (850, 850, 800), "Coffee table": (1100, 600, 400), "TV unit": (1500, 400, 500), "Dining table": (1200, 800, 750), "Dining table, 6 seats": (1800, 900, 750),
             "Desk": (1200, 600, 750), "Bookshelf": (900, 350, 1800), "Shoe rack": (900, 350, 900), "Crockery unit": (1200, 450, 1800), "Pooja unit": (750, 450, 1500),
             "Kitchen counter": (1800, 600, 850), "Kitchen island": (1500, 800, 850), "Fridge": (700, 700, 1700), "Washing machine": (600, 600, 850), "WC": (400, 700, 750), "Wash basin": (500, 400, 850), "Shower": (900, 900, 50), "Bathtub": (1700, 750, 550),
             "Lift": (1900, 1900, 2400), **{k: (0, 0, 1) for k in stairs.KINDS}}  # stairs are sized from the wall height
FIXTURES = {"WC", "Wash basin", "Shower", "Bathtub", "Kitchen counter", "Kitchen island", "Lift", *stairs.KINDS}


class Op(BaseModel):
    model_config = ConfigDict(extra="forbid")


Mm = Annotated[int, Field(ge=-40000, le=40000)]


class Move(Op):
    do: Literal["move"]
    wall: uuid.UUID
    by: Mm


class Corner(Op):
    do: Literal["corner"]
    x: Mm
    y: Mm
    dx: Mm
    dy: Mm


class RoomSize(Op):
    do: Literal["room_size"]
    room: uuid.UUID
    x: int | None = Field(None, ge=600, le=20000)
    y: int | None = Field(None, ge=600, le=20000)


class Grow(Op):
    do: Literal["grow"]
    room: uuid.UUID
    by: Mm


class RoomSet(Op):
    do: Literal["room_set"]
    room: uuid.UUID
    name: str | None = Field(None, min_length=1, max_length=40)
    kind: RoomKind | None = None


class WallAdd(Op):
    do: Literal["wall_add"]
    x1: Mm
    y1: Mm
    x2: Mm
    y2: Mm
    name: str = Field("New room", min_length=1, max_length=40)
    kind: RoomKind = "store"


class WallRemove(Op):
    do: Literal["wall_remove"]
    x: Mm
    y: Mm


class WallThick(Op):
    do: Literal["wall_thick"]
    wall: uuid.UUID
    mm: Literal[115, 230]


class Slide(Op):
    do: Literal["slide"]
    id: uuid.UUID
    by: Mm


class OpeningSet(Op):
    do: Literal["opening_set"]
    id: uuid.UUID
    width: int | None = Field(None, ge=300, le=6000)
    height: int | None = Field(None, ge=300, le=3500)
    sill: int | None = Field(None, ge=0, le=2500)
    hinge: bool = False
    swing: bool = False


class OpeningAdd(Op):
    do: Literal["opening_add"]
    what: Literal["door", "window"]
    wall: uuid.UUID
    offset: Mm
    width: int = Field(ge=300, le=6000)


class DoorBetween(Op):
    do: Literal["door_between"]
    a: uuid.UUID
    b: uuid.UUID
    only: bool = False  # True: `a` keeps no other door, as in an attached bathroom


class Remove(Op):
    do: Literal["remove"]
    id: uuid.UUID


class Balcony(Op):
    do: Literal["balcony"]
    room: uuid.UUID
    depth: int = Field(1200, ge=900, le=3000)
    side: Literal["N", "S", "E", "W"] | None = None


class FurnitureAdd(Op):
    do: Literal["furniture_add"]
    what: str
    x: Mm
    y: Mm


class FurnitureSize(Op):
    do: Literal["furniture_size"]
    id: uuid.UUID
    w: int = Field(ge=200, le=8000)  # across the plan
    d: int = Field(ge=200, le=8000)  # up the plan


class FurnitureFlip(Op):
    do: Literal["furniture_flip"]
    id: uuid.UUID


class FurnitureMove(Op):
    do: Literal["furniture_move"]
    id: uuid.UUID
    dx: Mm = 0
    dy: Mm = 0
    turn: bool = False


class Height(Op):
    do: Literal["height"]
    mm: int = Field(ge=2100, le=4500)


class Turn(Op):
    do: Literal["turn"]
    how: Literal["left_right", "top_bottom", "quarter"]


class Swap(Op):
    do: Literal["swap"]
    a: uuid.UUID
    b: uuid.UUID


AnyOp = Annotated[Move | Corner | RoomSize | Grow | RoomSet | WallAdd | WallRemove | WallThick | Slide | OpeningSet | OpeningAdd | DoorBetween | Remove | Balcony | FurnitureAdd | FurnitureMove | FurnitureSize | FurnitureFlip | Height | Turn | Swap, Field(discriminator="do")]


# ---------------------------------------------------------------- helpers
def _get(plan: Plan, i: uuid.UUID, *kinds):
    e = plan.by_id().get(i)
    if e is None or not isinstance(e, kinds):
        raise EditError("That part is no longer in the plan.")
    return e


def shape(r: Room) -> Polygon:
    return Polygon(mv.corners(r))


def _set_shape(r: Room, pts) -> None:
    """Store corners, without points that lie on a straight side. A plain box is stored as a box."""
    pts = [(round(x), round(y)) for x, y in pts]
    keep = [p for i, p in enumerate(pts) if p != pts[i - 1]]
    pts = [p for i, p in enumerate(keep) if LineString([keep[i - 1], keep[(i + 1) % len(keep)]]).distance(Pt(p)) > 1.5]
    if len(pts) < 3:
        raise EditError(f"{r.props.name} would lose its shape.")
    xs, ys = {p[0] for p in pts}, {p[1] for p in pts}
    if len(pts) == 4 and len(xs) == 2 and len(ys) == 2:
        r.geometry = RoomGeometry(rect=(min(xs), min(ys), max(xs), max(ys)))
    else:
        r.geometry = RoomGeometry(polygon=pts)


def _openings(plan: Plan):
    return [*plan.doors(), *plan.windows()]


def _sides(plan: Plan, host: Wall, offset: float, width: float):
    """The room on each side of an opening, or None when a side changes along its width (a wall runs into it)."""
    out = []
    for s in (1, -1):
        seen = {getattr(ops.room_at(plan, *ops.point_on_wall(host, t, s * (host.geometry.thickness / 2 + 150))), "stable_id", None) for t in (offset - width / 2 + 15, offset, offset + width / 2 - 15)}
        if len(seen) != 1:
            return None
        out.append(seen.pop())
    return tuple(out)


def _junctions(plan: Plan, host: Wall) -> list[tuple[float, float]]:
    """(position along the wall, half thickness) where other walls touch it."""
    line, L, out = LineString([host.geometry.p1, host.geometry.p2]), wall_length(host), []
    for w in plan.walls():
        if w.stable_id == host.stable_id:
            continue
        for p in (w.geometry.p1, w.geometry.p2):
            if line.distance(Pt(p)) <= host.geometry.thickness / 2 + NEAR:
                out.append((line.project(Pt(p)), w.geometry.thickness / 2))
        for t, p in ((0, host.geometry.p1), (L, host.geometry.p2)):
            if LineString([w.geometry.p1, w.geometry.p2]).distance(Pt(p)) <= w.geometry.thickness / 2 + NEAR:
                out.append((t, w.geometry.thickness / 2))
    return out


def free(plan: Plan, host: Wall, skip: uuid.UUID | None = None, gap: int = CLEAR) -> list[tuple[int, int]]:
    """Stretches of a wall where an opening can go: clear of corners, joining walls and other openings."""
    L, cuts = wall_length(host), []
    for t, half in _junctions(plan, host):
        cuts.append((t - half - gap / 2, t + half + gap / 2))
    for o in _openings(plan):
        if o.geometry.wall_stable_id == host.stable_id and o.stable_id != skip:
            a, b = ops.opening_interval(o)
            cuts.append((a - gap, b + gap))
    out, at = [], gap / 2
    for a, b in sorted(cuts):
        if a > at:
            out.append((math.ceil(at), math.floor(a)))
        at = max(at, b)
    if L - gap / 2 > at:
        out.append((math.ceil(at), math.floor(L - gap / 2)))
    return [(a, b) for a, b in out if b - a >= 300]


def _nearest(spots, want: float, width: int) -> int | None:
    good = [min(max(want, a + width / 2), b - width / 2) for a, b in spots if b - a >= width]
    return round(min(good, key=lambda x: abs(x - want))) if good else None


def _flaws(plan: Plan) -> int:
    """Gaps between rooms, plus room sides with no wall. A sound plan has none; a rough sketch may start with some."""
    whole = unary_union([shape(r).buffer(3, join_style="mitre") for r in plan.rooms()])
    parts = getattr(whole, "geoms", [whole])
    body = unary_union([ops.wall_polygon(w).buffer(4) for w in plan.walls()])
    return len(parts) - 1 + sum(len(g.interiors) for g in parts) + sum(shape(r).exterior.difference(body).length > 250 for r in plan.rooms())


def finish(plan: Plan, before: Plan | None = None) -> Plan:
    """Put the corner back at 0,0, refit the slab, and refuse any result that is not a sound plan."""
    rooms = plan.rooms()
    for r in rooms:
        s = shape(r)
        if not s.is_valid or s.area < 0.8e6:
            raise EditError(f"{r.props.name} would become too small or lose its shape.")
    for i, r in enumerate(rooms):
        for q in rooms[i + 1:]:
            if shape(r).intersection(shape(q)).area > 2e4:
                raise EditError(f"{r.props.name} and {q.props.name} would overlap.")
    if before is not None and _flaws(plan) > _flaws(before):
        raise EditError("That would leave a gap between rooms or a room without a wall. Move the whole wall instead.")
    walls = {w.stable_id: w for w in plan.walls()}
    if any(wall_length(w) < 50 for w in walls.values()):
        raise EditError("A wall would become too short.")
    old = {o.stable_id: o for o in _openings(before)} if before else {}
    for o in _openings(plan):
        host, g = walls[o.geometry.wall_stable_id], o.geometry
        a, b = ops.opening_interval(o)
        hit = any(a - half < t < b + half and 5 < t < wall_length(host) - 5 for t, half in _junctions(plan, host))
        if a < 0 or b > wall_length(host) or hit or _sides(plan, host, g.offset, g.width) is None:
            raise EditError(f"There would be no space for {_called(plan, o)}. Move or remove it first.")
        for q in _openings(plan):
            if q.stable_id != o.stable_id and q.geometry.wall_stable_id == g.wall_stable_id and abs(q.geometry.offset - g.offset) < (q.geometry.width + g.width) / 2:
                raise EditError(f"{_called(plan, o)} and {_called(plan, q)} would overlap.".capitalize())
        if o.props.height + getattr(o.props, "sill", 0) > host.props.height and o.stable_id not in old:
            raise EditError("That is taller than the wall.")
    whole = mv.outside(plan)
    if max(whole[2] - whole[0], whole[3] - whole[1]) > 25000:
        raise EditError("The plan would be longer than 25 m.")
    for s in plan.slabs():
        s.geometry.rect = whole
    main = [w for w in walls.values() if w.props.wall_type == "exterior"]
    if main and "footprint_mm" in plan.meta:
        x0, y0, x1, y1 = unary_union([ops.wall_polygon(w) for w in main]).bounds
        plan.meta["footprint_mm"] = [round(x1 - x0), round(y1 - y0)]
    if whole[0] or whole[1]:
        mv._to_origin(plan, -whole[0], -whole[1])
    try:
        return Plan.model_validate(plan.model_dump(mode="json"))
    except ValueError as exc:
        raise EditError("That change would leave a door or window without space on its wall.") from exc


def _called(plan: Plan, o) -> str:
    host = next(w for w in plan.walls() if w.stable_id == o.geometry.wall_stable_id)
    near = [r.props.name for s in (1, -1) if (r := ops.room_at(plan, *ops.point_on_wall(host, o.geometry.offset, s * (host.geometry.thickness / 2 + 150))))]
    return f"the {o.kind} of {' and '.join(near) or 'that wall'}"


def _cross(p, d, q, e):
    """Where the line p+td meets q+ue, or None when they are parallel."""
    k = d[0] * e[1] - d[1] * e[0]
    if abs(k) < 1e-6 * math.hypot(*d) * math.hypot(*e):
        return None
    t = ((q[0] - p[0]) * e[1] - (q[1] - p[1]) * e[0]) / k
    return p[0] + d[0] * t, p[1] + d[1] * t


def _dir(w: Wall):
    return w.geometry.p2[0] - w.geometry.p1[0], w.geometry.p2[1] - w.geometry.p1[1]


def _remap(plan: Plan, to: dict) -> None:
    """Move wall ends and room corners from old points to new ones. Walls that end part-way along a changed wall stay in line with themselves."""
    def new_of(p, table):
        return next((v for k, v in table.items() if abs(k[0] - p[0]) <= NEAR and abs(k[1] - p[1]) <= NEAR), None)

    points = [p for w in plan.walls() for p in (w.geometry.p1, w.geometry.p2)] + [p for r in plan.rooms() for p in mv.corners(r)]
    more = {}
    for w in plan.walls():
        p, q = w.geometry.p1, w.geometry.p2
        a, b = new_of(p, to) or p, new_of(q, to) or q
        if (a, b) == (p, q):
            continue
        L = math.dist(p, q)
        for x in points:
            along = ((x[0] - p[0]) * (q[0] - p[0]) + (x[1] - p[1]) * (q[1] - p[1])) / L
            if not (NEAR < along < L - NEAR) or LineString([p, q]).distance(Pt(x)) > NEAR or new_of(x, to):
                continue
            joint = next((j for j in plan.walls() if j is not w and any(math.dist(e, x) <= NEAR for e in (j.geometry.p1, j.geometry.p2)) and _cross(p, _dir(w), x, _dir(j))), None)
            at = _cross(a, (b[0] - a[0], b[1] - a[1]), x, _dir(joint)) if joint else None
            more[x] = at or (a[0] + (b[0] - a[0]) * along / L, a[1] + (b[1] - a[1]) * along / L)
    table = {k: (round(v[0]), round(v[1])) for k, v in {**more, **to}.items()}
    for w in plan.walls():
        L, g = wall_length(w), w.geometry
        a, b = new_of(g.p1, table) or g.p1, new_of(g.p2, table) or g.p2
        if (a, b) == (g.p1, g.p2):
            continue
        fixed_end = a == g.p1
        g.p1, g.p2 = a, b
        now = wall_length(w)
        for o in _openings(plan):
            if o.geometry.wall_stable_id == w.stable_id:
                at = o.geometry.offset if fixed_end else now - (L - o.geometry.offset) if b == w.geometry.p2 and now else o.geometry.offset
                half = o.geometry.width / 2
                o.geometry.offset = round(min(max(at, half + CLEAR), now - half - CLEAR)) if now > 2 * half + 2 * CLEAR else round(now / 2)
    for r in plan.rooms():
        pts = mv.corners(r)
        fresh = [new_of(p, table) or p for p in pts]
        if fresh != pts:
            _set_shape(r, fresh)


# ---------------------------------------------------------------- walls
def _do_move(p: Plan, o: Move):
    if mv.line_of(p, o.wall) is not None:
        return mv.move(p, o.wall, o.by), "Moved a wall."
    w = _get(p, o.wall, Wall)  # slanted, or standing free inside a room: slide it sideways
    nx, ny = ops.wall_left_normal(w)
    d, to = _dir(w), {}
    for end in (w.geometry.p1, w.geometry.p2):
        moved = (end[0] + nx * o.by, end[1] + ny * o.by)
        rest = [j for j in p.walls() if j.stable_id != w.stable_id and LineString([j.geometry.p1, j.geometry.p2]).distance(Pt(end)) <= NEAR]
        to[tuple(end)] = next((c for j in rest if (c := _cross(moved, d, end, _dir(j)))), None) or moved
    if any(LineString([j.geometry.p1, j.geometry.p2]).distance(Pt(end)) <= NEAR and min(math.dist(end, j.geometry.p1), math.dist(end, j.geometry.p2)) > NEAR for end in to for j in p.walls() if j.stable_id != w.stable_id):
        for end, new in to.items():  # the end slides along another wall, so only this wall and the rooms change
            for j in p.walls():
                if j.stable_id != w.stable_id and LineString([j.geometry.p1, j.geometry.p2]).distance(Pt(end)) <= NEAR and LineString([j.geometry.p1, j.geometry.p2]).distance(Pt(new)) > NEAR + 2:
                    raise EditError("That wall would come off the wall it joins.")
    _remap(p, to)
    return p, "Moved a wall."


def _do_corner(p: Plan, o: Corner):
    at = (o.x, o.y)
    ends = [w for w in p.walls() if min(math.dist(w.geometry.p1, at), math.dist(w.geometry.p2, at)) <= NEAR]
    if not ends:
        raise EditError("There is no wall corner there.")
    if any(LineString([w.geometry.p1, w.geometry.p2]).distance(Pt(at)) <= NEAR for w in p.walls() if w not in ends):
        raise EditError("Another wall runs through that point, so it can only move with its walls.")
    _remap(p, {at: (o.x + o.dx, o.y + o.dy)})
    return p, "Moved a corner."


def _do_wall_thick(p: Plan, o: WallThick):
    line = mv.line_of(p, o.wall)
    for w in line.walls if line else [_get(p, o.wall, Wall)]:
        if w.props.height < 2000:
            raise EditError("That is a balcony parapet.")
        w.geometry.thickness = o.mm
    return p, f"Wall is now {o.mm} mm thick."


def _do_wall_add(p: Plan, o: WallAdd):
    a, b = (o.x1, o.y1), (o.x2, o.y2)
    if math.dist(a, b) < 500:
        raise EditError("Draw a wall of at least 0.5 m.")
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    room = ops.room_at(p, *mid)
    if room is None:
        raise EditError("Draw the wall inside a room.")
    dx, dy = b[0] - a[0], b[1] - a[1]
    if abs(dx) < abs(dy) * .12:  # nearly upright or level is meant to be straight
        a, b = (round(mid[0]), a[1]), (round(mid[0]), b[1])
    elif abs(dy) < abs(dx) * .12:
        a, b = (a[0], round(mid[1])), (b[0], round(mid[1]))
    s = shape(room)
    L = math.dist(a, b)
    u = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
    far = LineString([(mid[0] - u[0] * 1e5, mid[1] - u[1] * 1e5), (mid[0] + u[0] * 1e5, mid[1] + u[1] * 1e5)])
    if a[0] == b[0] or a[1] == b[1]:
        m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        far = LineString([(m[0] - u[0] * 1e5, m[1] - u[1] * 1e5), (m[0] + u[0] * 1e5, m[1] + u[1] * 1e5)])
        mid = m
    inside = far.intersection(s)
    run = next((g for g in getattr(inside, "geoms", [inside]) if g.length and g.distance(Pt(mid)) < 1), None)
    if run is None:
        raise EditError("Draw the wall inside a room.")
    e0, e1 = run.coords[0], run.coords[-1]
    if math.dist(e0, a) > math.dist(e1, a):
        e0, e1 = e1, e0
    snap = lambda e, q: (round(e[0]), round(e[1])) if math.dist(e, q) <= max(600, run.length * .2) or not s.contains(Pt(q)) else (round(q[0]), round(q[1]))
    p1, p2 = snap(e0, a), snap(e1, b)
    full = all(s.exterior.distance(Pt(q)) <= 2 for q in (p1, p2))
    tall = max(w.props.height for w in p.walls())
    key = f"wall {p1} {p2}"
    wall = Wall(stable_id=uuid.uuid5(room.stable_id, key), geometry=WallGeometry(p1=p1, p2=p2, thickness=p.settings.partition_thickness_mm.value), props=WallProps(wall_type="partition", structural=False, height=tall))
    p.elements.append(wall)
    body = ops.wall_polygon(wall)
    gone = [f for f in p.furniture() if ops.furniture_shape(f).intersects(body)]
    p.elements = [e for e in p.elements if e not in gone]
    said = f" Removed {', '.join(f.props.name for f in gone)}, which stood in the way." if gone else ""
    if not full:
        return p, f"Added a wall in {room.props.name}. It does not divide the room." + said
    parts = sorted(split(s, LineString([(p1[0] - u[0] * 9, p1[1] - u[1] * 9), (p2[0] + u[0] * 9, p2[1] + u[1] * 9)])).geoms, key=lambda g: -g.area)
    if len(parts) != 2:
        raise EditError("That wall would cut the room into more than two parts. Draw it somewhere simpler.")
    first = room.props.name
    _set_shape(room, list(parts[0].exterior.coords)[:-1])
    names, name, n = {r.props.name.lower() for r in p.rooms()}, o.name, 2
    while name.lower() in names:
        name, n = f"{o.name} {n}", n + 1
    new = Room(stable_id=uuid.uuid5(room.stable_id, key + " room"), geometry=RoomGeometry(rect=(0, 0, 1, 1)), props=RoomProps(name=name, room_kind=o.kind, habitable=o.kind in HABITABLE))
    _set_shape(new, list(parts[1].exterior.coords)[:-1])
    p.elements.append(new)
    width = 750 if o.kind in ("bathroom", "wc", "store", "utility") else 800
    at = _new_door(p, wall, free(p, wall), wall_length(wall) / 2, width)
    if at:
        p.elements.append(at)
    return p, f"Divided {first} and made {name}" + (" with a door between them." if at else ". It still needs a door.") + said


def _next(plan: Plan, letter: str) -> str:
    used = {getattr(o.props, "label", None) for o in _openings(plan)}
    return next(f"{letter}{n}" for n in range(1, 500) if f"{letter}{n}" not in used)


def _new_door(plan: Plan, wall: Wall, spots, want: float, width: int) -> Door | None:
    """A door in the free stretch, placed and hung so its swing misses furniture, walls and other doors where possible."""
    walls = {w.stable_id: w for w in plan.walls()}

    def sweep(host, d):
        s = ops.door_swing(host, d)
        return Polygon([s.hinge, *s.arc]).buffer(-20)
    busy = [ops.furniture_shape(f) for f in plan.furniture()] + [sweep(walls[d.geometry.wall_stable_id], d) for d in plan.doors()] + [ops.wall_polygon(w) for w in walls.values() if w.stable_id != wall.stable_id]
    best = None
    for a, b in spots:
        if b - a < width:
            continue
        lo, hi = math.ceil(a + width / 2), math.floor(b - width / 2)
        for at in {*range(lo, hi + 1, 100), hi, round(min(max(want, lo), hi))}:
            for hinge in ("start", "end"):
                for swing in (1, -1):
                    d = _door(wall, at, width)
                    d.geometry.hinge, d.geometry.swing = hinge, swing
                    zone = sweep(wall, d)
                    score = (sum(zone.intersection(x).area > 1500 for x in busy), abs(at - want))
                    if best is None or score < best[0]:
                        best = (score, d)
    if best:
        best[1].props.label = _next(plan, "D")
    return best and best[1]


def _door(wall: Wall, at: int, width: int) -> Door:
    return Door(stable_id=uuid.uuid5(wall.stable_id, f"door {at} {width}"), geometry=DoorGeometry(wall_stable_id=wall.stable_id, offset=at, width=width, hinge="start", swing=1), props=DoorProps(door_kind="internal", height=2100))


def _shared(a: Room, b: Room):
    """The straight stretches two rooms have in common, longest first."""
    c = shape(a).exterior.intersection(shape(b).buffer(2, join_style="mitre"))
    out = []
    for g in getattr(c, "geoms", [c]):
        if g.geom_type != "LineString":
            continue
        pts = list(g.coords)
        out += [LineString([p, q]) for p, q in zip(pts, pts[1:]) if math.dist(p, q) > 50]
    return sorted(out, key=lambda g: -g.length)


def _do_wall_remove(p: Plan, o: WallRemove):
    at = Pt(o.x, o.y)
    w = min(p.walls(), key=lambda w: LineString([w.geometry.p1, w.geometry.p2]).distance(at))
    line = LineString([w.geometry.p1, w.geometry.p2])
    if line.distance(at) > 400:
        raise EditError("There is no wall there.")
    t = min(max(line.project(at), 30), line.length - 30)
    a, b = (ops.room_at(p, *ops.point_on_wall(w, t, s * (w.geometry.thickness / 2 + 100))) for s in (1, -1))
    for r in (a, b):
        if r is not None and r.props.room_kind == "balcony":
            return _drop_balcony(p, r)
    if a is None or b is None:
        raise EditError("That is an outside wall, so it cannot be removed. You can move it.")
    if a.stable_id == b.stable_id:  # it stands inside one room
        p.elements = [e for e in p.elements if e.stable_id != w.stable_id and getattr(e.geometry, "wall_stable_id", None) != w.stable_id]
        return p, "Removed a wall."
    if w.props.wall_type == "exterior" or w.props.structural:
        raise EditError("That wall is marked as structural. An engineer must decide before it is removed.")
    whole = unary_union([shape(a).buffer(1.5, join_style="mitre"), shape(b).buffer(1.5, join_style="mitre")]).buffer(-1.5, join_style="mitre")
    if whole.geom_type != "Polygon" or whole.interiors:
        raise EditError("Those two rooms cannot be joined into one shape.")
    cut = unary_union([g.buffer(5, cap_style="flat") for g in _shared(a, b)])
    for x in list(p.walls()):
        xl = LineString([x.geometry.p1, x.geometry.p2])
        if xl.intersection(cut).length < 60:
            continue
        keep = xl.difference(cut)
        left = [g for g in getattr(keep, "geoms", [keep]) if not g.is_empty and g.length > 60]
        mine = [q for q in _openings(p) if q.geometry.wall_stable_id == x.stable_id]
        spots = [(q, Pt(ops.point_on_wall(x, q.geometry.offset))) for q in mine]
        dead = {q.stable_id for q, _ in spots}
        fresh = []
        for n, g in enumerate(left):
            c = [(round(u), round(v)) for u, v in (g.coords[0], g.coords[-1])]
            if xl.project(Pt(c[0])) > xl.project(Pt(c[1])):
                c.reverse()
            piece = x.model_copy(deep=True)
            piece.geometry.p1, piece.geometry.p2 = c
            piece.stable_id = x.stable_id if n == 0 else uuid.uuid5(x.stable_id, f"piece {c}")
            fresh.append(piece)
            for q, where in spots:
                if g.distance(where) < 2:
                    q.geometry.wall_stable_id, q.geometry.offset = piece.stable_id, round(math.dist(c[0], (where.x, where.y)))
                    dead.discard(q.stable_id)
        p.elements = [e for e in p.elements if e.stable_id not in dead and e.stable_id != x.stable_id] + fresh
    big, small = (a, b) if shape(a).area >= shape(b).area else (b, a)
    said = f"Joined {a.props.name} and {b.props.name}."
    if {a.props.room_kind, b.props.room_kind} == {"living", "kitchen"}:
        big.props.name, big.props.room_kind, big.props.habitable = "Living and kitchen", "living_kitchen", True
    _set_shape(big, list(whole.exterior.coords)[:-1])
    p.elements = [e for e in p.elements if e.stable_id != small.stable_id]
    return p, said


# ---------------------------------------------------------------- rooms
def _do_room_size(p: Plan, o: RoomSize):
    r = _get(p, o.room, Room)
    if r.geometry.rect is None:
        raise EditError(f"{r.props.name} is not a plain rectangle, so it has no single width and depth. Drag its walls instead.")
    ded, done = p.settings.clear_deduction_mm.value, []
    for axis, want in ((0, o.x), (1, o.y)):
        if want is None:
            continue
        r = _get(p, o.room, Room)
        now = r.geometry.rect[2 + axis] - r.geometry.rect[axis] - ded
        if want == now:
            continue
        got = mv.resize(p, o.room, want - now, axis) or mv.resize(p, o.room, want - now, axis, outer=True)
        if not got:
            raise EditError(f"{r.props.name} cannot become {want / 1000:.2f} m {'wide' if axis == 0 else 'deep'}. The rooms beside it would get too narrow, or a wall is in the way.")
        p = got[0]
        done.append(f"{want / 1000:.2f} m {'wide' if axis == 0 else 'deep'}")
    return p, f"{r.props.name} is now {' and '.join(done)}." if done else f"{r.props.name} already has that size."


def _do_grow(p: Plan, o: Grow):
    r = _get(p, o.room, Room)
    got = mv.resize(p, o.room, o.by)
    if not got:
        raise EditError(f"I cannot make {r.props.name} {'larger' if o.by > 0 else 'smaller'} by {abs(o.by)} mm. The rooms beside it would get too narrow. Try a smaller step, or move an outside wall.")
    return got[0], f"{'Enlarged' if o.by > 0 else 'Reduced'} {r.props.name} by {abs(o.by)} mm; {got[1]} {'gave up' if o.by > 0 else 'gained'} the space."


def _do_room_set(p: Plan, o: RoomSet):
    r = _get(p, o.room, Room)
    was = r.props.name
    if o.name:
        name = o.name.strip()
        if not name or any(q.props.name.lower() == name.lower() for q in p.rooms() if q is not r):
            raise EditError("Another room already has that name.")
        r.props.name = name
    if o.kind:
        if "balcony" in (o.kind, r.props.room_kind) and o.kind != r.props.room_kind:
            raise EditError("A balcony is outside the flat. Add or remove it instead of renaming a room.")
        r.props.room_kind, r.props.habitable = o.kind, o.kind in HABITABLE
    return p, f"{was} is now {r.props.name}" + (f", used as {o.kind.replace('_', ' ')}" if o.kind else "") + "."


def _do_swap(p: Plan, o: Swap):
    a, b = _get(p, o.a, Room), _get(p, o.b, Room)
    if "balcony" in (a.props.room_kind, b.props.room_kind) or a is b:
        raise EditError("Choose two different rooms inside the flat.")
    a.props, b.props = b.props, a.props
    gone = [f for f in p.furniture() if any(shape(r).contains(ops.furniture_shape(f).centroid) for r in (a, b))]
    p.elements = [e for e in p.elements if e not in gone]
    return p, f"Swapped {b.props.name} and {a.props.name}." + (" Their furniture and fittings were removed." if gone else "")


def _drop_balcony(p: Plan, r: Room):
    s = shape(r)
    dead = {w.stable_id for w in p.walls() if w.props.height < 2000 and s.buffer(5).contains(LineString([w.geometry.p1, w.geometry.p2]))} | {r.stable_id}
    for d in p.doors():  # the door that led to it would open into the air
        if d.props.door_kind != "main_entrance" and s.distance(Pt(ops.point_on_wall(_get(p, d.geometry.wall_stable_id, Wall), d.geometry.offset))) < 5:
            dead.add(d.stable_id)
    p.elements = [e for e in p.elements if e.stable_id not in dead and getattr(e.geometry, "wall_stable_id", None) not in dead]
    return p, f"Removed {r.props.name} and its door."


def _do_balcony(p: Plan, o: Balcony):
    r = _get(p, o.room, Room)
    walls = {w.stable_id: w for w in p.walls()}
    spots = []
    for axis in (0, 1):
        for _, _, at, lo, hi in mv._edges(r, axis):
            for sign in (1, -1):
                pt = lambda d, m=(lo + hi) / 2: (at + sign * d, m) if axis == 0 else (m, at + sign * d)
                if ops.room_at(p, *pt(300)) or not shape(r).contains(Pt(pt(-300))):
                    continue
                name = {(0, 1): "E", (0, -1): "W", (1, 1): "N", (1, -1): "S"}[axis, sign]
                out = (at, lo, at + o.depth, hi) if (axis, sign) == (0, 1) else (at - o.depth, lo, at, hi) if axis == 0 else (lo, at, hi, at + o.depth) if sign == 1 else (lo, at - o.depth, hi, at)
                host = next((w for w in walls.values() if mv._axis(w) == axis and abs(w.geometry.p1[axis] - at) <= NEAR and LineString([w.geometry.p1, w.geometry.p2]).distance(Pt(pt(0))) < 5), None)
                if host is None or hi - lo < 1500 or (o.side and o.side != name) or any(shape(q).intersection(box(*out)).area > 1e4 for q in p.rooms()):
                    continue
                here = [q for q in _openings(p) if q.geometry.wall_stable_id == host.stable_id and shape(r).distance(Pt(ops.point_on_wall(host, q.geometry.offset))) < 5]
                main = any(isinstance(q, Door) and q.props.door_kind == "main_entrance" for q in here)
                spots.append((main, -(hi - lo), axis, at, lo, hi, out, host, here))
    spots = [s for s in spots if not s[0]] or ([] if not o.side else [])
    if not spots:
        raise EditError(f"{r.props.name} has no free outside wall for a balcony" + (" on that side" if o.side else "") + ". The main door cannot open through one.")
    _, _, axis, at, lo, hi, out, host, here = min(spots, key=lambda s: s[:2])
    x0, y0, x1, y1 = out
    names, name, n = {q.props.name for q in p.rooms()}, "Balcony", 2
    while name in names:
        name, n = f"Balcony {n}", n + 1
    room = Room(stable_id=uuid.uuid5(r.stable_id, f"balcony {out}"), geometry=RoomGeometry(rect=out), props=RoomProps(name=name, room_kind="balcony", habitable=False))
    p.elements.append(room)
    ring = [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]
    for a, b in ring:
        if abs(a[axis] - at) <= NEAR and abs(b[axis] - at) <= NEAR:
            continue
        p.elements.append(Wall(stable_id=uuid.uuid5(room.stable_id, f"{a}{b}"), geometry=WallGeometry(p1=a, p2=b, thickness=115), props=WallProps(wall_type="partition", structural=False, height=1050)))
    al = 1 - axis
    base, sg = host.geometry.p1[al], 1 if host.geometry.p2[al] > host.geometry.p1[al] else -1
    lo_t, hi_t = sorted(((lo - base) * sg, (hi - base) * sg))
    span = lambda: [(max(a, lo_t + 160), min(b, hi_t - 160)) for a, b in free(p, host)]
    where = _nearest(span(), (lo_t + hi_t) / 2, 900)
    if where is None:  # make space beside the window
        win = max((q for q in here if isinstance(q, Window)), key=lambda q: q.geometry.width, default=None)
        spare = hi_t - lo_t - 320 - 900 - CLEAR
        if win is None or spare < 600:
            raise EditError(f"There is no space for a balcony door in {r.props.name}. Remove or narrow its window first.")
        win.geometry.width = int(min(win.geometry.width, spare) // 10 * 10)
        win.geometry.offset = round(lo_t + 160 + win.geometry.width / 2)
        where = _nearest(span(), hi_t, 900)
        if where is None:
            raise EditError(f"There is no space for a balcony door in {r.props.name}.")
    p.elements.append(_new_door(p, host, span(), where, 900))
    return p, f"Added {name}, {o.depth / 1000:.2f} m deep, outside {r.props.name}, with a door."


def _do_door_between(p: Plan, o: DoorBetween):
    a, b = _get(p, o.a, Room), _get(p, o.b, Room)
    width = 750 if {"bathroom", "wc"} & {a.props.room_kind, b.props.room_kind} else 800
    walls = {w.stable_id: w for w in p.walls()}
    joins = {d.stable_id: set(filter(None, _sides(p, walls[d.geometry.wall_stable_id], d.geometry.offset, d.geometry.width) or ())) for d in p.doors()}
    both = {a.stable_id, b.stable_id}
    has, said = any(s == both for s in joins.values()), ""
    if not has:
        for g in _shared(a, b):
            m = g.interpolate(.5, normalized=True)
            host = min(p.walls(), key=lambda w: LineString([w.geometry.p1, w.geometry.p2]).distance(m))
            hl = LineString([host.geometry.p1, host.geometry.p2])
            lo, hi = sorted((hl.project(Pt(g.coords[0])), hl.project(Pt(g.coords[-1]))))
            at = _new_door(p, host, [(max(u, lo + 60), min(v, hi - 60)) for u, v in free(p, host)], (lo + hi) / 2, width)
            if at:
                p.elements.append(at)
                has, said = True, f"Added a door between {a.props.name} and {b.props.name}."
                break
    if not has:
        raise EditError(f"{a.props.name} and {b.props.name} do not share a wall with space for a door.")
    if o.only:
        dead = {i for i, s in joins.items() if a.stable_id in s and s != both}
        p.elements = [e for e in p.elements if e.stable_id not in dead]
        said = f"{a.props.name} is now attached to {b.props.name}." + (" Its other door was closed." if dead else "")
    return p, said or f"{a.props.name} and {b.props.name} already have a door between them."


# ---------------------------------------------------------------- doors, windows, furniture, whole plan
def _do_slide(p: Plan, o: Slide):
    q = _get(p, o.id, Door, Window)
    host = _get(p, q.geometry.wall_stable_id, Wall)
    at = _nearest(free(p, host, q.stable_id), q.geometry.offset + o.by, q.geometry.width)
    if at is None:
        raise EditError(f"There is no other place on that wall for this {q.kind}.")
    q.geometry.offset = at
    return p, f"Moved {_called(p, q)}."


def _do_opening_set(p: Plan, o: OpeningSet):
    q = _get(p, o.id, Door, Window)
    host = _get(p, q.geometry.wall_stable_id, Wall)
    if o.width:
        at = _nearest(free(p, host, q.stable_id, 60), q.geometry.offset, o.width)
        if at is None:
            raise EditError(f"A {o.width} mm {q.kind} does not fit on that wall.")
        q.geometry.width, q.geometry.offset = o.width, at
    if o.height:
        q.props.height = o.height
    if o.sill is not None and isinstance(q, Window):
        q.props.sill = o.sill
    if q.props.height + getattr(q.props, "sill", 0) > host.props.height:
        raise EditError("That is taller than the wall.")
    if isinstance(q, Door):
        if o.hinge:
            q.geometry.hinge = "end" if q.geometry.hinge == "start" else "start"
        if o.swing:
            q.geometry.swing = -q.geometry.swing
    return p, f"Changed {_called(p, q)}."


def _do_opening_add(p: Plan, o: OpeningAdd):
    host = _get(p, o.wall, Wall)
    if host.props.height < 2000:
        raise EditError("A balcony parapet cannot have a door or window.")
    at = _nearest(free(p, host), o.offset, o.width)
    if at is None:
        raise EditError(f"There is no space for a {o.width} mm {o.what} on that wall.")
    sides = _sides(p, host, at, o.width)
    if o.what == "window" and sides and None not in sides:
        raise EditError("A window needs an outside wall.")
    if o.what == "door":
        q = _new_door(p, host, [(at - o.width / 2, at + o.width / 2)], at, o.width)
    else:
        tall = min(1200, host.props.height - 900)
        q = Window(stable_id=uuid.uuid5(host.stable_id, f"window {at} {o.width}"), geometry=WindowGeometry(wall_stable_id=host.stable_id, offset=at, width=o.width), props=WindowProps(sill=900, height=tall, label=_next(p, "W")))
    if q.stable_id in p.by_id():
        q.stable_id = uuid.uuid5(q.stable_id, "again")
    p.elements.append(q)
    return p, f"Added {_called(p, q)}."


def _do_remove(p: Plan, o: Remove):
    q = _get(p, o.id, Door, Window, Furniture, Room)
    if isinstance(q, Room):
        if q.props.room_kind != "balcony":
            raise EditError("To remove a room, remove a wall and join it to the room beside it.")
        return _drop_balcony(p, q)
    said = f"Removed {_called(p, q)}." if not isinstance(q, Furniture) else f"Removed {q.props.name}."
    p.elements = [e for e in p.elements if e.stable_id != q.stable_id]
    return p, said


def _inside(p: Plan, f: Furniture, x: float, y: float) -> None:
    r = ops.room_at(p, x, y)
    if r is None:
        raise EditError("Put it inside a room.")
    s, (a, b, c, d) = shape(r), f.geometry.rect
    x0, y0, x1, y1 = s.bounds
    w, h = c - a, d - b
    gap = max(t.geometry.thickness for t in p.walls()) // 2
    if w > x1 - x0 - 120 or h > y1 - y0 - 120:
        raise EditError(f"{f.props.name} does not fit in {r.props.name}.")
    gx, gy = min(gap, (x1 - x0 - w) / 2), min(gap, (y1 - y0 - h) / 2)
    a, b = round(min(max(a, x0 + gx), x1 - gx - w)), round(min(max(b, y0 + gy), y1 - gy - h))
    f.geometry.rect = (a, b, a + w, b + h)
    if not s.buffer(2).contains(box(*f.geometry.rect)):
        raise EditError(f"{f.props.name} does not fit there.")


def _do_furniture_add(p: Plan, o: FurnitureAdd):
    if o.what not in FURNITURE:
        raise EditError("That furniture is not in the list.")
    w, h, tall = FURNITURE[o.what]
    climbs = stairs.is_stairs(o.what)
    if climbs:
        tall = max(t.props.height for t in p.walls())
        w, h = stairs.usual_size(o.what, tall)
    r = ops.room_at(p, o.x, o.y)
    f = Furniture(stable_id=uuid.uuid5(r.stable_id if r else uuid.NAMESPACE_OID, f"{o.what} {o.x} {o.y} {len(p.elements)}"), geometry=FurnitureGeometry(rect=(o.x - w // 2, o.y - h // 2, o.x - w // 2 + w, o.y - h // 2 + h)),
                  props=FurnitureProps(name=o.what, furniture_kind="fixture" if o.what in FIXTURES else "furniture", height=tall))
    try:
        _inside(p, f, o.x, o.y)
    except EditError:
        f.geometry.rect = (o.x - h // 2, o.y - w // 2, o.x - h // 2 + h, o.y - w // 2 + w)  # try it turned
        if climbs:
            f.props.facing = 90
        _inside(p, f, o.x, o.y)
    p.elements.append(f)
    return p, f"Added {o.what}."


def front(p: Plan, f: Furniture) -> int:
    """Where a piece faces. Until someone rotates it, its back is to the nearest wall along its depth."""
    if f.props.facing is not None or stairs.is_stairs(f.props.name):
        return f.props.facing or 0
    a, b, c, d = f.geometry.rect
    w, h, _ = FURNITURE.get("Double bed" if re.match(r"Bed\b", f.props.name) else f.props.name, (c - a, d - b, 0))
    upright, sideways = abs(c - a - w) + abs(d - b - h), abs(c - a - h) + abs(d - b - w)
    ways = [0, 180] if upright < sideways else [90, 270] if sideways < upright else [0, 180, 90, 270]
    r = ops.room_at(p, (a + c) // 2, (b + d) // 2)
    if r is None:
        return ways[0]
    x0, y0, x1, y1 = ops.room_shape(r).bounds
    return min(ways, key={0: b - y0, 180: y1 - d, 90: x1 - c, 270: a - x0}.get)


def _do_furniture_move(p: Plan, o: FurnitureMove):
    f = _get(p, o.id, Furniture)
    a, b, c, d = f.geometry.rect
    if o.turn:
        cx, cy, w, h = (a + c) // 2, (b + d) // 2, d - b, c - a
        a, b, c, d = cx - w // 2, cy - h // 2, cx - w // 2 + w, cy - h // 2 + h
        f.props.facing = (front(p, f) + 90) % 360
        if not (o.dx or o.dy):  # beside a wall it may need a nudge to fit after turning
            k = abs(w - h) // 2 + 1
            for dx, dy in ((0, 0), (k, 0), (-k, 0), (0, k), (0, -k), (k, k), (k, -k), (-k, k), (-k, -k)):
                f.geometry.rect = (a + dx, b + dy, c + dx, d + dy)
                try:
                    _inside(p, f, (a + c) / 2 + dx, (b + d) / 2 + dy)
                    return p, f"Rotated {f.props.name}."
                except EditError:
                    continue
            raise EditError(f"There is no room to rotate {f.props.name} here. Move it away from the wall first.")
    f.geometry.rect = (a + o.dx, b + o.dy, c + o.dx, d + o.dy)
    _inside(p, f, (a + c) / 2 + o.dx, (b + d) / 2 + o.dy)
    return p, f"{'Rotated' if o.turn else 'Moved'} {f.props.name}."


def _do_furniture_size(p: Plan, o: FurnitureSize):
    f = _get(p, o.id, Furniture)
    a, b, c, d = f.geometry.rect
    x, y = (a + c) // 2, (b + d) // 2
    f.geometry.rect = (x - o.w // 2, y - o.d // 2, x - o.w // 2 + o.w, y - o.d // 2 + o.d)
    _inside(p, f, x, y)
    return p, f"{f.props.name} is now {o.w / 1000:.2f} x {o.d / 1000:.2f} m."


def _do_furniture_flip(p: Plan, o: FurnitureFlip):
    f = _get(p, o.id, Furniture)
    f.props.flip = not f.props.flip
    return p, f"Mirrored {f.props.name}."


def _do_height(p: Plan, o: Height):
    if any(q.props.height + getattr(q.props, "sill", 0) > o.mm for q in _openings(p)):
        raise EditError("A door or window is taller than that.")
    for w in p.walls():
        if w.props.height >= 2000:
            w.props.height = o.mm
    return p, f"Walls are now {o.mm / 1000:.2f} m high."


def _do_turn(p: Plan, o: Turn):
    f = {"left_right": lambda q: (-q[0], q[1]), "top_bottom": lambda q: (q[0], -q[1]), "quarter": lambda q: (-q[1], q[0])}[o.how]

    def bx(r):
        (a, b), (c, d) = f(r[:2]), f(r[2:])
        return min(a, c), min(b, d), max(a, c), max(b, d)
    for w in p.walls():
        w.geometry.p1, w.geometry.p2 = f(w.geometry.p1), f(w.geometry.p2)
    for r in p.rooms():
        _set_shape(r, [f(q) for q in mv.corners(r)])
    for e in [*p.furniture(), *p.slabs()]:
        e.geometry.rect = bx(e.geometry.rect)
    for q in p.furniture():
        if q.props.facing is None and not stairs.is_stairs(q.props.name):
            q.props.flip = q.props.flip != (o.how != "quarter")
            continue
        q.props.facing = q.props.facing or 0
        q.props.facing = {"left_right": -q.props.facing, "top_bottom": 180 - q.props.facing, "quarter": q.props.facing + 90}[o.how] % 360
        q.props.flip = q.props.flip != (o.how != "quarter")
    if o.how != "quarter":
        for d in p.doors():
            d.geometry.swing = -d.geometry.swing
    return p, {"left_right": "Mirrored the plan left to right.", "top_bottom": "Mirrored the plan top to bottom.", "quarter": "Turned the plan a quarter turn."}[o.how]


def apply(plan: Plan, op) -> tuple[Plan, str]:
    new, said = globals()[f"_do_{op.do}"](plan.model_copy(deep=True), op)
    return finish(new, plan), said


def handles(plan: Plan) -> dict:
    """Everything the screen needs to let a person pick and drag parts of the plan."""
    out, walls = mv.handles(plan), {w.stable_id: w for w in plan.walls()}
    straight = {str(w.stable_id) for w in plan.walls() if (ln := mv.line_of(plan, w.stable_id)) for w in ln.walls}
    out["loose"] = [{"wall": str(w.stable_id), "p1": w.geometry.p1, "p2": w.geometry.p2, "normal": ops.wall_left_normal(w)} for w in walls.values() if str(w.stable_id) not in straight]
    out["openings"] = [{"id": str(o.stable_id), "kind": o.kind, "main": getattr(o.props, "door_kind", "") == "main_entrance", "p1": walls[o.geometry.wall_stable_id].geometry.p1, "unit": ops.wall_unit(walls[o.geometry.wall_stable_id]),
                        "offset": o.geometry.offset, "width": o.geometry.width, "height": o.props.height, "sill": getattr(o.props, "sill", None), "name": _called(plan, o),
                        "free": free(plan, walls[o.geometry.wall_stable_id], o.stable_id)} for o in _openings(plan)]
    out["walls"] = [{"id": str(w.stable_id), "p1": w.geometry.p1, "p2": w.geometry.p2, "thickness": w.geometry.thickness, "outside": w.props.wall_type == "exterior", "low": w.props.height < 2000, "length": round(wall_length(w))} for w in walls.values()]
    out["shapes"] = [{"id": str(r.stable_id), "name": r.props.name, "kind": r.props.room_kind, "points": mv.corners(r), "box": r.geometry.rect is not None} for r in plan.rooms()]
    out["furniture"] = [{"id": str(f.stable_id), "name": f.props.name, "rect": f.geometry.rect, "front": front(plan, f), "flip": f.props.flip} for f in plan.furniture()]
    out["height"] = max((w.props.height for w in walls.values()), default=0)
    for f, q in zip(plan.furniture(), out["furniture"]):
        if stairs.is_stairs(f.props.name):
            q["stairs"] = {k: v for k, v in stairs.of(f, out["height"]).items() if k in ("risers", "riser", "tread", "width", "warn")}
    return out
