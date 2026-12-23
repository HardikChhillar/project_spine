"""Measurements and shapes derived from a plan. Pure functions; nothing here changes a plan."""

from __future__ import annotations

import math
import uuid
from collections import defaultdict
from dataclasses import dataclass

from shapely.geometry import LineString, Point, Polygon, box

from spine_geometry.schema import Door, Furniture, Plan, Room, Wall, Window, wall_length


def wall_unit(w: Wall) -> tuple[float, float]:
    length = wall_length(w)
    return (
        (w.geometry.p2[0] - w.geometry.p1[0]) / length,
        (w.geometry.p2[1] - w.geometry.p1[1]) / length,
    )


def wall_left_normal(w: Wall) -> tuple[float, float]:
    ux, uy = wall_unit(w)
    return (-uy, ux)


def point_on_wall(w: Wall, t: float, across: float = 0.0) -> tuple[float, float]:
    """The point `t` mm along the wall centre line, `across` mm to its left."""
    ux, uy = wall_unit(w)
    nx, ny = wall_left_normal(w)
    return (
        w.geometry.p1[0] + ux * t + nx * across,
        w.geometry.p1[1] + uy * t + ny * across,
    )


def wall_polygon(w: Wall) -> Polygon:
    """The wall's footprint. Square end caps so walls meet cleanly at corners."""
    line = LineString([w.geometry.p1, w.geometry.p2])
    poly: Polygon = line.buffer(w.geometry.thickness / 2, cap_style="square")
    return poly


def room_shape(room: Room) -> Polygon:
    g = room.geometry
    if g.rect is not None:
        return box(*g.rect)
    assert g.polygon is not None
    return Polygon(g.polygon)


def room_clear_dims(room: Room, deduction: int) -> tuple[float, float]:
    """Clear width and depth of a rectangular room: each side minus the deduction (default 170 mm,
    the half-thicknesses of an exterior and a partition wall). For other shapes, the smaller side
    of the minimum rotated rectangle of the inward-buffered polygon."""
    g = room.geometry
    if g.rect is not None:
        return (g.rect[2] - g.rect[0] - deduction, g.rect[3] - g.rect[1] - deduction)
    inner = room_shape(room).buffer(-deduction / 2)
    if inner.is_empty:
        return (0.0, 0.0)
    mrr = inner.minimum_rotated_rectangle
    xs, ys = mrr.exterior.coords.xy
    a = math.hypot(xs[1] - xs[0], ys[1] - ys[0])
    b = math.hypot(xs[2] - xs[1], ys[2] - ys[1])
    return (max(a, b), min(a, b))


def room_clear_area_mm2(room: Room, deduction: int) -> float:
    """Rectangles: (width - deduction) x (depth - deduction), as the project setting says.
    Other shapes: polygon area after pulling every edge in by half the deduction (spec 13.4)."""
    g = room.geometry
    if g.rect is not None:
        w, d = room_clear_dims(room, deduction)
        return max(w, 0.0) * max(d, 0.0)
    inner = room_shape(room).buffer(-deduction / 2)
    return 0.0 if inner.is_empty else float(inner.area)


def opening_interval(op: Door | Window) -> tuple[float, float]:
    half = op.geometry.width / 2
    return (op.geometry.offset - half, op.geometry.offset + half)


def opening_rect(host: Wall, op: Door | Window) -> Polygon:
    """The gap an opening makes in its wall, slightly thicker than the wall so cuts are clean."""
    t0, t1 = opening_interval(op)
    half = host.geometry.thickness / 2 + 1
    pts = [point_on_wall(host, t0, -half), point_on_wall(host, t1, -half),
           point_on_wall(host, t1, half), point_on_wall(host, t0, half)]
    return Polygon(pts)


@dataclass(frozen=True)
class WallPiece:
    """One solid block of a wall, in wall coordinates: along the wall from t0 to t1 and in height
    from z0 to z1. Walls are cut into pieces so no wall material crosses a doorway or window."""

    wall_id: uuid.UUID
    t0: float
    t1: float
    z0: float
    z1: float


def wall_pieces(plan: Plan, wall: Wall) -> list[WallPiece]:
    length = wall_length(wall)
    height = float(wall.props.height)
    openings: list[tuple[float, float, float, float]] = []  # t0, t1, z0, z1 of each hole
    for d in plan.doors():
        if d.geometry.wall_stable_id == wall.stable_id:
            t0, t1 = opening_interval(d)
            openings.append((t0, t1, 0.0, float(d.props.height)))
    for win in plan.windows():
        if win.geometry.wall_stable_id == wall.stable_id:
            t0, t1 = opening_interval(win)
            openings.append((t0, t1, float(win.props.sill), float(win.props.sill + win.props.height)))
    openings.sort()
    pieces: list[WallPiece] = []
    cursor = 0.0
    for t0, t1, z0, z1 in openings:
        if t0 > cursor:
            pieces.append(WallPiece(wall.stable_id, cursor, t0, 0.0, height))
        if z0 > 0:
            pieces.append(WallPiece(wall.stable_id, t0, t1, 0.0, z0))  # under a window
        if z1 < height:
            pieces.append(WallPiece(wall.stable_id, t0, t1, z1, height))  # over a door or window
        cursor = max(cursor, t1)
    if cursor < length:
        pieces.append(WallPiece(wall.stable_id, cursor, length, 0.0, height))
    return pieces


@dataclass(frozen=True)
class Swing:
    hinge: tuple[float, float]
    closed_end: tuple[float, float]
    open_end: tuple[float, float]
    arc: list[tuple[float, float]]
    polygon: Polygon


def door_swing(host: Wall, door: Door, steps: int = 12) -> Swing:
    """A quarter circle from the hinge. Radius = leaf length = door width."""
    t0, t1 = opening_interval(door)
    ux, uy = wall_unit(host)
    nx, ny = wall_left_normal(host)
    if door.geometry.hinge == "start":
        hinge = point_on_wall(host, t0)
        direction = (ux, uy)
    else:
        hinge = point_on_wall(host, t1)
        direction = (-ux, -uy)
    open_dir = (nx * door.geometry.swing, ny * door.geometry.swing)
    r = float(door.geometry.width)
    a0 = math.atan2(direction[1], direction[0])
    a1 = math.atan2(open_dir[1], open_dir[0])
    delta = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
    arc = [
        (hinge[0] + r * math.cos(a0 + delta * i / steps), hinge[1] + r * math.sin(a0 + delta * i / steps))
        for i in range(steps + 1)
    ]
    closed_end = arc[0]
    open_end = arc[-1]
    return Swing(hinge, closed_end, open_end, arc, Polygon([hinge, *arc]))


def furniture_shape(f: Furniture) -> Polygon:
    return box(*f.geometry.rect)


def rooms_in_box(plan: Plan, selection_box: tuple[int, int, int, int], min_overlap: int = 300) -> list[Room]:
    """Rooms the drag rectangle covers by at least `min_overlap` mm in both directions (spec 23.5)."""
    bx0, by0, bx1, by1 = (min(selection_box[0], selection_box[2]), min(selection_box[1], selection_box[3]),
                          max(selection_box[0], selection_box[2]), max(selection_box[1], selection_box[3]))
    hits: list[Room] = []
    for room in plan.rooms():
        minx, miny, maxx, maxy = room_shape(room).bounds
        ow = min(maxx, bx1) - max(minx, bx0)
        oh = min(maxy, by1) - max(miny, by0)
        if ow >= min_overlap and oh >= min_overlap:
            hits.append(room)
    return hits


def room_at(plan: Plan, x: float, y: float) -> Room | None:
    p = Point(x, y)
    for room in plan.rooms():
        if room_shape(room).buffer(1).contains(p):
            return room
    return None


@dataclass(frozen=True)
class Connection:
    door_id: uuid.UUID
    room_a: uuid.UUID | None  # None means outside the building
    room_b: uuid.UUID | None


def door_connections(plan: Plan) -> list[Connection]:
    """Which two rooms (or outside) each door joins. We step 250 mm out of the wall on both sides."""
    walls = {w.stable_id: w for w in plan.walls()}
    result: list[Connection] = []
    for door in plan.doors():
        host = walls[door.geometry.wall_stable_id]
        reach = host.geometry.thickness / 2 + 250
        sides: list[uuid.UUID | None] = []
        for sign in (1, -1):
            x, y = point_on_wall(host, door.geometry.offset, sign * reach)
            room = room_at(plan, x, y)
            sides.append(room.stable_id if room else None)
        result.append(Connection(door.stable_id, sides[0], sides[1]))
    return result


def reachable_rooms(plan: Plan) -> set[uuid.UUID]:
    """Rooms you can walk to starting outside and going through the main entrance door(s)."""
    graph: dict[uuid.UUID | None, set[uuid.UUID | None]] = defaultdict(set)
    for c in door_connections(plan):
        graph[c.room_a].add(c.room_b)
        graph[c.room_b].add(c.room_a)
    seen: set[uuid.UUID | None] = {None}
    stack: list[uuid.UUID | None] = [None]
    while stack:
        here = stack.pop()
        for nxt in graph[here]:
            if nxt not in seen:
                seen.add(nxt)
                stack.append(nxt)
    return {r for r in seen if r is not None}


def room_name_of_point(plan: Plan, x: float, y: float) -> str | None:
    room = room_at(plan, x, y)
    return room.props.name if room else None


def edge_inset(plan: Plan, room: Room) -> tuple[float, float, float, float]:
    """For a rectangular room: how far the room's clear boundary sits inside its centre-line rect
    on the west, south, east and north sides (half the thickness of the wall on that edge)."""
    assert room.geometry.rect is not None
    x0, y0, x1, y1 = room.geometry.rect
    insets = [0.0, 0.0, 0.0, 0.0]
    for w in plan.walls():
        (ax, ay), (bx, by) = w.geometry.p1, w.geometry.p2
        half = w.geometry.thickness / 2
        lo_x, hi_x = min(ax, bx), max(ax, bx)
        lo_y, hi_y = min(ay, by), max(ay, by)
        if ax == bx:  # vertical wall
            overlaps = min(hi_y, y1) - max(lo_y, y0) > 0
            if overlaps and ax == x0:
                insets[0] = max(insets[0], half)
            if overlaps and ax == x1:
                insets[2] = max(insets[2], half)
        elif ay == by:  # horizontal wall
            overlaps = min(hi_x, x1) - max(lo_x, x0) > 0
            if overlaps and ay == y0:
                insets[1] = max(insets[1], half)
            if overlaps and ay == y1:
                insets[3] = max(insets[3], half)
    return (insets[0], insets[1], insets[2], insets[3])
