"""Edits to a plan. Each edit returns a NEW plan and leaves the input alone.

The design rule (spec 21.3): only the selected elements and their direct dependents may change.
`direct_dependents` computes the set of elements an edit of the selected rooms is allowed to touch;
the caller checks the real diff against it.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Literal

from spine_geometry.ops import opening_interval  # noqa: F401  (re-exported for callers)
from spine_geometry.schema import Door, Plan, Room, Wall, Window

Side = Literal["W", "E", "S", "N"]
TOL = 1  # millimetres of slack when deciding two coordinates are "the same"


class EditError(Exception):
    """The edit cannot be done. The message is written for the person who asked."""


@dataclass(frozen=True)
class ResizeResult:
    plan: Plan
    side: Side
    delta_mm: int
    moved_wall: uuid.UUID
    neighbour_room: uuid.UUID


def _is_vertical(w: Wall) -> bool:
    return w.geometry.p1[0] == w.geometry.p2[0]


def _is_horizontal(w: Wall) -> bool:
    return w.geometry.p1[1] == w.geometry.p2[1]


def _span(w: Wall) -> tuple[int, int]:
    """The wall's extent along its own direction."""
    if _is_vertical(w):
        return (min(w.geometry.p1[1], w.geometry.p2[1]), max(w.geometry.p1[1], w.geometry.p2[1]))
    return (min(w.geometry.p1[0], w.geometry.p2[0]), max(w.geometry.p1[0], w.geometry.p2[0]))


def _edge(room: Room, side: Side) -> tuple[int, int, int]:
    """(line coordinate, span start, span end) of one edge of a rectangular room."""
    if room.geometry.rect is None:
        raise EditError(f"{room.props.name} is not a rectangle; resizing only supports rectangular rooms")
    x0, y0, x1, y1 = room.geometry.rect
    if side == "W":
        return (x0, y0, y1)
    if side == "E":
        return (x1, y0, y1)
    if side == "S":
        return (y0, x0, x1)
    return (y1, x0, x1)


def _set_edge(room: Room, side: Side, value: int) -> None:
    assert room.geometry.rect is not None
    x0, y0, x1, y1 = room.geometry.rect
    if side == "W":
        x0 = value
    elif side == "E":
        x1 = value
    elif side == "S":
        y0 = value
    else:
        y1 = value
    room.geometry.rect = (x0, y0, x1, y1)


_OPPOSITE: dict[Side, Side] = {"W": "E", "E": "W", "S": "N", "N": "S"}


def find_neighbour(plan: Plan, room: Room, side: Side) -> Room | None:
    """The room on the other side of this edge, if its shared edge has exactly the same extent."""
    line, a, b = _edge(room, side)
    for other in plan.rooms():
        if other.stable_id == room.stable_id or other.geometry.rect is None:
            continue
        o_line, o_a, o_b = _edge(other, _OPPOSITE[side])
        if abs(o_line - line) <= TOL and abs(o_a - a) <= TOL and abs(o_b - b) <= TOL:
            return other
    return None


def find_edge_wall(plan: Plan, room: Room, side: Side) -> Wall | None:
    """The single wall whose centre line is this room edge, with the same extent."""
    line, a, b = _edge(room, side)
    vertical = side in ("W", "E")
    for w in plan.walls():
        if vertical != _is_vertical(w):
            continue
        coord = w.geometry.p1[0] if vertical else w.geometry.p1[1]
        lo, hi = _span(w)
        if abs(coord - line) <= TOL and abs(lo - a) <= TOL and abs(hi - b) <= TOL:
            return w
    return None


def resizable_sides(plan: Plan, room: Room) -> list[tuple[Side, Room, Wall]]:
    """Sides on which this room can grow or shrink: an interior partition wall shared exactly with
    one neighbour. Outside walls are structural and are never moved by this edit."""
    options: list[tuple[Side, Room, Wall]] = []
    if room.geometry.rect is None:
        return options
    for side in ("W", "E", "S", "N"):
        s: Side = side  # type: ignore[assignment]
        wall = find_edge_wall(plan, room, s)
        neighbour = find_neighbour(plan, room, s)
        if wall is not None and neighbour is not None and wall.props.wall_type == "partition":
            options.append((s, neighbour, wall))
    return options


def resize_room(
    plan: Plan, room_id: uuid.UUID, side: Side, delta_mm: int, min_dimension_mm: int
) -> ResizeResult:
    """Move one interior wall so the room grows (delta > 0) or shrinks (delta < 0) on `side`.

    The neighbour across the wall gives or takes the space. Walls that end on the moved wall are
    stretched or shortened to follow it. Nothing else moves.
    """
    new = plan.model_copy(deep=True)
    rooms = {r.stable_id: r for r in new.rooms()}
    room = rooms.get(room_id)
    if room is None:
        raise EditError("That room is not in the plan.")
    wall = find_edge_wall(new, room, side)
    neighbour = find_neighbour(new, room, side)
    if wall is None or neighbour is None:
        raise EditError(
            f"The {side} side of {room.props.name} is not one clean wall shared with one room, "
            "so it cannot be moved automatically."
        )
    if wall.props.wall_type != "partition":
        raise EditError(
            f"The {side} wall of {room.props.name} is an outside wall. Moving it is a structural "
            "change that an architect must design."
        )
    line, a, b = _edge(room, side)
    sign = -1 if side in ("W", "S") else 1
    new_line = line + sign * delta_mm
    # Both rooms must stay big enough.
    _set_edge(room, side, new_line)
    _set_edge(neighbour, _OPPOSITE[side], new_line)
    for r in (room, neighbour):
        assert r.geometry.rect is not None
        x0, y0, x1, y1 = r.geometry.rect
        if x1 - x0 < min_dimension_mm or y1 - y0 < min_dimension_mm:
            raise EditError(
                f"{r.props.name} would become narrower than {min_dimension_mm} mm, "
                "so I did not make the change."
            )
    vertical = side in ("W", "E")
    # Move the wall.
    p1, p2 = wall.geometry.p1, wall.geometry.p2
    if vertical:
        wall.geometry.p1, wall.geometry.p2 = (new_line, p1[1]), (new_line, p2[1])
    else:
        wall.geometry.p1, wall.geometry.p2 = (p1[0], new_line), (p2[0], new_line)
    # Walls that end on the old position of the moved wall follow it.
    for other in new.walls():
        if other.stable_id == wall.stable_id:
            continue
        if vertical and _is_horizontal(other):
            for attr in ("p1", "p2"):
                px, py = getattr(other.geometry, attr)
                if abs(px - line) <= TOL and a - TOL <= py <= b + TOL:
                    setattr(other.geometry, attr, (new_line, py))
        if not vertical and _is_vertical(other):
            for attr in ("p1", "p2"):
                px, py = getattr(other.geometry, attr)
                if abs(py - line) <= TOL and a - TOL <= px <= b + TOL:
                    setattr(other.geometry, attr, (px, new_line))
    try:
        checked = Plan.model_validate(new.model_dump(mode="json"))
    except ValueError as exc:
        raise EditError(
            "That change would leave a door or window without room on its wall. "
            f"Details: {str(exc).splitlines()[0][:160]}"
        ) from exc
    return ResizeResult(checked, side, delta_mm, wall.stable_id, neighbour.stable_id)


def _walls_along(plan: Plan, room: Room, side: Side) -> list[Wall]:
    """Every wall whose centre line lies on this room edge and overlaps it. An outside wall that
    runs past the room's corners counts, so a change to it is seen as inside the selection's reach
    (and then stopped at the structural gate)."""
    line, a, b = _edge(room, side)
    vertical = side in ("W", "E")
    found: list[Wall] = []
    for w in plan.walls():
        if vertical != _is_vertical(w):
            continue
        coord = w.geometry.p1[0] if vertical else w.geometry.p1[1]
        lo, hi = _span(w)
        if abs(coord - line) <= TOL and min(hi, b) - max(lo, a) > 0:
            found.append(w)
    return found


def direct_dependents(plan: Plan, selected_room_ids: set[uuid.UUID]) -> set[uuid.UUID]:
    """Everything an edit of the selected rooms is allowed to change:
    the rooms themselves, rooms sharing a wall with them, the walls on their edges, walls that end
    on those walls, openings in those walls, and furniture inside the rooms."""
    from shapely.geometry import box as shapely_box

    from spine_geometry.ops import room_shape

    rooms = {r.stable_id: r for r in plan.rooms()}
    selected = [rooms[i] for i in selected_room_ids if i in rooms]
    allowed: set[uuid.UUID] = {r.stable_id for r in selected}

    edge_walls: dict[uuid.UUID, Wall] = {}
    for r in selected:
        if r.geometry.rect is None:
            continue
        for side in ("W", "E", "S", "N"):
            s: Side = side  # type: ignore[assignment]
            for wall in _walls_along(plan, r, s):
                edge_walls[wall.stable_id] = wall
            neighbour = find_neighbour(plan, r, s)
            if neighbour is not None:
                allowed.add(neighbour.stable_id)
    allowed |= set(edge_walls)

    for w in plan.walls():
        if w.stable_id in allowed:
            continue
        for ew in edge_walls.values():
            if _touches_end(w, ew):
                allowed.add(w.stable_id)
    openings: list[Door | Window] = [*plan.doors(), *plan.windows()]
    for opening in openings:
        if opening.geometry.wall_stable_id in allowed:
            allowed.add(opening.stable_id)
    area = [room_shape(r) for r in selected]
    for f in plan.furniture():
        fb = shapely_box(*f.geometry.rect)
        if any(a.intersects(fb) for a in area):
            allowed.add(f.stable_id)
    return allowed


def _touches_end(w: Wall, other: Wall) -> bool:
    """True if an end of `w` lies on the centre line of `other` (perpendicular T-joint)."""
    if _is_vertical(w) == _is_vertical(other):
        return False
    lo, hi = _span(other)
    for px, py in (w.geometry.p1, w.geometry.p2):
        if _is_vertical(other):
            if abs(px - other.geometry.p1[0]) <= TOL and lo - TOL <= py <= hi + TOL:
                return True
        elif abs(py - other.geometry.p1[1]) <= TOL and lo - TOL <= px <= hi + TOL:
            return True
    return False
