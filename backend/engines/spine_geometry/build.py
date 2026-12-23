"""Turn traced lines into a Plan: used for an imported drawing and for new layouts.

A trace is what a person can see and correct on a drawing: wall centre lines, openings, and a name in
every room. This module joins the walls up, finds the rooms they enclose, decides which walls are
outside walls, and puts each opening on its wall. It never fills a gap by guessing: anything missing
comes back as a `Problem` with a place on the drawing, in words for the person who must fix it.

Only level and upright walls are handled. All lengths are millimetres.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import Field
from shapely.geometry import LineString, Polygon
from shapely.geometry import Point as ShapelyPoint
from shapely.ops import polygonize, unary_union

from spine_geometry import ops
from spine_geometry.schema import (
    Door,
    DoorGeometry,
    DoorProps,
    Level,
    Plan,
    PlanSettings,
    Point,
    Room,
    RoomGeometry,
    RoomKind,
    RoomProps,
    Slab,
    SlabGeometry,
    SlabProps,
    Strict,
    Wall,
    WallGeometry,
    WallProps,
    Window,
    WindowGeometry,
    WindowProps,
)

SAME_LINE_MM = 40  # two parallel centre lines closer than this are one wall drawn twice
SHAFT_MM2 = 500_000  # an enclosed space under half a square metre is a duct, not a room
THICK_MM = 200  # an inside wall this thick is treated as structural until an engineer says otherwise
MAX_SIDE_MM = 60_000
HABITABLE = {"living_kitchen", "living", "bedroom", "study"}


class TracedWall(Strict):
    p1: Point
    p2: Point
    thickness: int = Field(ge=50, le=600)


class TracedOpening(Strict):
    kind: Literal["door", "window"]
    at: Point
    width: int = Field(ge=300, le=6000)
    main: bool = False
    sill: int | None = Field(default=None, ge=0, le=2500)
    height: int | None = Field(default=None, ge=300, le=3500)


class TracedRoom(Strict):
    at: Point
    name: str = Field(min_length=1, max_length=60)
    room_kind: RoomKind


class Trace(Strict):
    walls: list[TracedWall] = Field(max_length=600)
    openings: list[TracedOpening] = Field(default_factory=list, max_length=300)
    rooms: list[TracedRoom] = Field(default_factory=list, max_length=150)
    wall_height: int = Field(ge=2000, le=6000)
    door_height: int = Field(ge=1800, le=3500)
    window_sill: int = Field(ge=0, le=2000)
    window_height: int = Field(ge=300, le=3000)


class Problem(Strict):
    message: str
    at: Point | None = None


class TraceError(ValueError):
    def __init__(self, problems: list[Problem]) -> None:
        self.problems = problems
        super().__init__("; ".join(p.message for p in problems))


@dataclass
class Run:
    """A straight wall: `pos` is its fixed coordinate, `a` to `b` its extent along the other axis."""

    vertical: bool
    pos: int
    a: int
    b: int
    t: int
    exterior: bool = False

    def ends(self) -> tuple[Point, Point]:
        return ((self.pos, self.a), (self.pos, self.b)) if self.vertical else (
            (self.a, self.pos), (self.b, self.pos))


@dataclass
class Skeleton:
    pieces: list[Run]
    rooms: list[Polygon]
    problems: list[Problem] = field(default_factory=list)


def _runs(walls: list[TracedWall], problems: list[Problem]) -> list[Run]:
    runs: list[Run] = []
    for w in walls:
        (x1, y1), (x2, y2) = w.p1, w.p2
        dx, dy = abs(x1 - x2), abs(y1 - y2)
        if max(dx, dy) < 50:
            continue
        if min(dx, dy) > max(30, 0.02 * max(dx, dy)):
            problems.append(Problem(message="This wall is slanted. Only level and upright walls can be used.",
                                    at=((x1 + x2) // 2, (y1 + y2) // 2)))
        elif dx < dy:
            runs.append(Run(True, (x1 + x2) // 2, min(y1, y2), max(y1, y2), w.thickness))
        else:
            runs.append(Run(False, (y1 + y2) // 2, min(x1, x2), max(x1, x2), w.thickness))
    return runs


def _align(runs: list[Run]) -> list[Run]:
    """Put nearly collinear walls on one line, then join the ones that touch."""
    out: list[Run] = []
    for vertical in (True, False):
        mine = sorted((r for r in runs if r.vertical == vertical), key=lambda r: r.pos)
        groups: list[list[Run]] = []
        for r in mine:
            if groups and r.pos - groups[-1][0].pos <= SAME_LINE_MM:
                groups[-1].append(r)
            else:
                groups.append([r])
        for g in groups:
            total = sum(r.b - r.a for r in g)
            pos = round(sum(r.pos * (r.b - r.a) for r in g) / total)
            joined: list[Run] = []
            for r in sorted(g, key=lambda r: r.a):
                last = joined[-1] if joined else None
                if last is not None and r.a <= last.b + 5 and (abs(r.t - last.t) <= 15 or r.b <= last.b):
                    last.b = max(last.b, r.b)
                else:
                    joined.append(Run(vertical, pos, max(r.a, last.b) if last else r.a, r.b, r.t))
            out += joined
    return out


def _snap(runs: list[Run]) -> None:
    """Pull each wall end onto the centre line of the wall it meets."""
    before = [(r.a, r.b) for r in runs]
    for i, r in enumerate(runs):
        for which in (0, 1):
            end = before[i][which]
            best: tuple[int, int] | None = None
            for j, o in enumerate(runs):
                if o.vertical == r.vertical:
                    continue
                reach = (o.t + r.t) // 2 + 60
                gap = abs(o.pos - end)
                if gap <= reach and before[j][0] - reach <= r.pos <= before[j][1] + reach and (
                        best is None or gap < best[0]):
                    best = (gap, o.pos)
            if best is not None:
                if which == 0:
                    r.a = best[1]
                else:
                    r.b = best[1]


def skeleton(walls: list[TracedWall]) -> Skeleton:
    """Join the walls, cut them where they meet, and find the spaces they enclose."""
    problems: list[Problem] = []
    runs = _align(_runs(walls, problems))
    _snap(runs)
    runs = [r for r in runs if r.b - r.a >= 50]
    pieces: list[Run] = []
    for r in runs:
        cuts = {r.a, r.b} | {o.pos for o in runs if o.vertical != r.vertical and r.a < o.pos < r.b
                             and o.a <= r.pos <= o.b}
        line = sorted(cuts)
        pieces += [Run(r.vertical, r.pos, a, b, r.t) for a, b in zip(line, line[1:], strict=False)]
    lines = [LineString(p.ends()) for p in pieces]
    spaces = [p for p in polygonize(unary_union(lines))] if lines else []
    for p in pieces:
        mid = (p.a + p.b) / 2
        sides = [(p.pos + s, mid) if p.vertical else (mid, p.pos + s) for s in (-20, 20)]
        inside = sum(any(sp.contains(ShapelyPoint(q)) for sp in spaces) for q in sides)
        p.exterior = inside < 2
    joined: list[Run] = []  # an outside wall stays one long wall; inside walls are cut at every corner
    for p in sorted(pieces, key=lambda p: (p.vertical, p.pos, p.a)):
        last = joined[-1] if joined else None
        if (last is not None and p.exterior and last.exterior and last.vertical == p.vertical
                and last.pos == p.pos and last.b == p.a and last.t == p.t):
            last.b = p.b
        else:
            joined.append(p)
    rooms = sorted((s for s in spaces if s.area >= SHAFT_MM2), key=lambda s: (s.bounds[1], s.bounds[0]))
    if walls and not rooms:
        problems.append(Problem(message="The walls do not close around any room yet. Join the open corners."))
    return Skeleton(joined, rooms, problems)


def _middle(p: Polygon) -> Point:
    c = p.representative_point()
    return (round(c.x), round(c.y))


def _host(pieces: list[Run], o: TracedOpening) -> tuple[Run, int] | None:
    best: tuple[int, Run, int] | None = None
    for p in pieces:
        along, across = (o.at[1], o.at[0]) if p.vertical else (o.at[0], o.at[1])
        away = abs(across - p.pos)
        if away <= p.t / 2 + 200 and p.a <= along <= p.b and (best is None or away < best[0]):
            best = (away, p, along)
    return (best[1], best[2]) if best else None


def build_plan(namespace: uuid.UUID, key: str, trace: Trace, settings: PlanSettings,
               meta: dict[str, Any]) -> Plan:
    """Raises TraceError listing everything a person still has to fix."""
    sk = skeleton(trace.walls)
    problems = list(sk.problems)

    named: list[tuple[Polygon, TracedRoom]] = []
    for space in sk.rooms:
        hits = [r for r in trace.rooms if space.contains(ShapelyPoint(r.at))]
        if not hits:
            problems.append(Problem(message="This room has no name yet.", at=_middle(space)))
        elif len(hits) > 1:
            names = " and ".join(h.name for h in hits)
            problems.append(Problem(message=f"This space has two names: {names}. Keep one, or draw the wall "
                                            "between them.", at=hits[1].at))
        else:
            named.append((space, hits[0]))

    placed: list[tuple[TracedOpening, Run, int]] = []
    for o in trace.openings:
        host = _host(sk.pieces, o)
        if host is None:
            problems.append(Problem(message=f"This {o.kind} is not on a wall.", at=o.at))
            continue
        run, along = host
        if run.b - run.a < o.width:
            problems.append(Problem(message=f"This {o.kind} is {o.width} mm wide but its wall is only "
                                            f"{run.b - run.a} mm long.", at=o.at))
            continue
        half = (o.width + 1) // 2
        along = min(max(along, run.a + half), run.b - half)
        if any(r is run and abs(a - along) < (p.width + o.width) / 2 for p, r, a in placed):
            problems.append(Problem(message=f"This {o.kind} overlaps another opening.", at=o.at))
            continue
        placed.append((o, run, along))
    outside = [p for p in placed if p[0].kind == "door" and p[1].exterior]
    if not outside:
        problems.append(Problem(message="No door leads outside. Add the main door on an outside wall."))
    if problems:
        raise TraceError(problems)

    marked = [p for p in outside if p[0].main]
    main = marked[0] if marked else max(outside, key=lambda p: p[0].width)
    # Move the origin to the outside south-west corner.
    ox = min(p.pos - p.t // 2 if p.vertical else p.a for p in sk.pieces)
    oy = min(p.a if p.vertical else p.pos - p.t // 2 for p in sk.pieces)
    top_x = max(p.pos + p.t // 2 if p.vertical else p.b for p in sk.pieces) - ox
    top_y = max(p.b if p.vertical else p.pos + p.t // 2 for p in sk.pieces) - oy
    if max(top_x, top_y) > MAX_SIDE_MM:
        raise TraceError([Problem(message=f"The plan comes out {max(top_x, top_y) / 1000:.0f} m long. "
                                          "Check the scale.")])

    def sid(kind: str, n: int) -> uuid.UUID:
        return uuid.uuid5(namespace, f"{key}:{kind}:{n}")

    walls: list[Wall] = []
    ids: dict[int, uuid.UUID] = {}
    for n, p in enumerate(sk.pieces):
        a, b = p.ends()
        ids[id(p)] = sid("wall", n)
        walls.append(Wall(stable_id=sid("wall", n), geometry=WallGeometry(
            p1=(a[0] - ox, a[1] - oy), p2=(b[0] - ox, b[1] - oy), thickness=p.t),
            props=WallProps(wall_type="exterior" if p.exterior else "partition",
                            structural=p.exterior or p.t >= THICK_MM, height=trace.wall_height)))
    rooms: list[Room] = []
    for n, (space, label) in enumerate(named):
        x0, y0, x1, y1 = (round(v) for v in space.bounds)
        if space.area >= 0.999 * (x1 - x0) * (y1 - y0):
            shape = RoomGeometry(rect=(x0 - ox, y0 - oy, x1 - ox, y1 - oy))
        else:
            shape = RoomGeometry(polygon=[(round(x) - ox, round(y) - oy)
                                          for x, y in space.simplify(1).exterior.coords[:-1]])
        rooms.append(Room(stable_id=sid("room", n), geometry=shape, props=RoomProps(
            name=label.name, room_kind=label.room_kind, habitable=label.room_kind in HABITABLE)))

    hosts = {w.stable_id: w for w in walls}
    by_kind = {r.stable_id: r for r in rooms}
    levels = [Level(id="L0", name="Ground floor", elevation_mm=0)]
    bare = Plan(levels=levels, settings=settings, elements=[*walls, *rooms])

    def swing_into(wall: Wall, offset: int) -> Literal[1, -1]:
        """Doors open into the private room, never out of the building."""
        def rank(sign: int) -> int:
            x, y = ops.point_on_wall(wall, offset, sign * (wall.geometry.thickness / 2 + 250))
            room = ops.room_at(bare, x, y)
            if room is None:
                return 0
            shared = by_kind[room.stable_id].props.room_kind in ("passage", "living", "living_kitchen")
            return 1 if shared else 2
        return 1 if rank(1) >= rank(-1) else -1

    openings: list[Door | Window] = []
    counts = {"door": 0, "window": 0}
    for o, run, along in placed:
        n = counts[o.kind]
        counts[o.kind] += 1
        wall = hosts[ids[id(run)]]
        offset = along - run.a
        if o.kind == "door":
            openings.append(Door(stable_id=sid("door", n), geometry=DoorGeometry(
                wall_stable_id=wall.stable_id, offset=offset, width=o.width,
                hinge="start" if offset <= (run.b - run.a) / 2 else "end", swing=swing_into(wall, offset)),
                props=DoorProps(door_kind="main_entrance" if o is main[0] else "internal",
                                height=o.height or trace.door_height, label=f"D{n + 1}")))
        else:
            openings.append(Window(stable_id=sid("window", n), geometry=WindowGeometry(
                wall_stable_id=wall.stable_id, offset=offset, width=o.width),
                props=WindowProps(sill=trace.window_sill if o.sill is None else o.sill,
                                  height=o.height or trace.window_height, label=f"W{n + 1}")))
    too_high = [w for w in openings if (w.props.height + (w.props.sill if isinstance(w, Window) else 0))
                > trace.wall_height]
    if too_high:
        raise TraceError([Problem(message="A door or window would be taller than the walls. "
                                          "Check the heights.")])
    elements: list[Any] = [*walls, *rooms, *openings]
    footprint = unary_union(sk.rooms)
    fx0, fy0, fx1, fy1 = footprint.bounds
    if footprint.area >= 0.99 * (fx1 - fx0) * (fy1 - fy0):  # a slab is a rectangle in this schema
        elements.append(Slab(stable_id=sid("slab", 0), geometry=SlabGeometry(rect=(0, 0, top_x, top_y)),
                             props=SlabProps(thickness=150, structural=True)))
    plan = Plan(levels=levels, settings=settings, elements=elements,
                meta={**meta, "footprint_mm": [top_x, top_y]})
    return Plan.model_validate(plan.model_dump(mode="json"))
