"""A layout for one to four bedrooms: a living side, then rooms in two rows with a passage between.

Plain arithmetic, no language model. Every size here is a DESIGN DEFAULT an architect can change; the
rule check judges the result separately. When the rooms do not fit, it says what would.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from spine_geometry.build import Trace, TracedOpening, TracedRoom, TracedWall, build_plan
from spine_geometry.schema import (
    Furniture,
    FurnitureGeometry,
    FurnitureProps,
    Plan,
    Rect,
    RoomKind,
)

from spine_agents.layout import DEDUCTION, EXT, HEIGHT, PART, SAMPLE, default_settings

PASSAGE = 1200
MIN_DEPTH = 2900  # centre line to centre line, so a bed fits with the door open
DOOR_ROOM = 300  # wall a door needs beyond its own width
# Smallest width and share of spare width for each kind of room.
WIDTH: dict[str, tuple[int, float]] = {
    "bedroom": (2750, 1.0),
    "bathroom": (1500, 0.35),
    "kitchen": (2100, 0.6),
    "living": (3300, 1.3),
}


class DoesNotFit(ValueError):
    """The rooms do not fit. The message says what size would do."""


@dataclass
class _Cell:
    name: str
    kind: RoomKind
    x0: int
    x1: int


Named = tuple[str, RoomKind]


def _row(rooms: list[Named], x0: int, x1: int) -> list[_Cell]:
    sizes = [WIDTH["living" if kind == "living_kitchen" else kind] for _, kind in rooms]
    spare = (x1 - x0) - sum(s[0] for s in sizes)
    share = sum(s[1] for s in sizes)
    out: list[_Cell] = []
    x = x0
    for n, ((name, kind), (least, weight)) in enumerate(zip(rooms, sizes, strict=True)):
        end = x1 if n == len(rooms) - 1 else x + round((least + spare * weight / share) / 5) * 5
        out.append(_Cell(name, kind, x, end))
        x = end
    return out


def _least(rooms: list[tuple[str, RoomKind]]) -> int:
    return sum(WIDTH["living" if kind == "living_kitchen" else kind][0] for _, kind in rooms)


def _clear_corner(below: list[_Cell], above: list[_Cell]) -> None:
    """Move the end of the passage if it would leave a room with no stretch of wall for its door."""

    def works(hall: int) -> bool:
        parts = [max(hall - c.x0, c.x1 - hall) for c in above if c.x0 < hall < c.x1]
        fits = hall - below[0].x0 >= WIDTH["living"][0] and below[1].x1 - hall >= WIDTH[below[1].kind][0]
        # Nearly level with the wall opposite is worse than exactly level: the two would become one wall.
        near = any(0 < abs(hall - c.x0) < 200 for c in above)
        return fits and not near and all(p >= 800 + DOOR_ROOM for p in parts)

    now = below[0].x1
    for hall in sorted({now, *(c.x0 for c in above), *(c.x1 for c in above)}, key=lambda x: abs(x - now)):
        if works(hall):
            below[0].x1 = below[1].x0 = hall
            return
    raise DoesNotFit("I could not find a place for every door on this footprint. Make it a little wider?")


def rows_flat(
    namespace: uuid.UUID,
    width_mm: int,
    depth_mm: int,
    bedrooms: int,
    bathrooms: int,
    separate_kitchen: bool,
    brief: str,
) -> Plan:
    half = EXT // 2
    x0, y0, xe, ye = half, half, width_mm - half, depth_mm - half
    beds: list[tuple[str, RoomKind]] = [(f"Bedroom {n + 1}", "bedroom") for n in range(bedrooms)]
    baths: list[tuple[str, RoomKind]] = [
        (f"Bathroom {n + 1}" if bathrooms > 1 else "Bathroom", "bathroom") for n in range(bathrooms)
    ]
    living: tuple[str, RoomKind] = (
        ("Living room", "living") if separate_kitchen else ("Living and kitchen", "living_kitchen")
    )
    # Try every split of the bedrooms between the rows and keep the one that needs the least width.
    best: tuple[int, list[Named], list[Named]] | None = None
    for up in range(1, bedrooms + 1):
        north: list[tuple[str, RoomKind]] = []
        for n in range(max(up, bathrooms)):  # bathrooms sit between bedrooms
            north += beds[n : n + 1] if n < up else []
            north += baths[n : n + 1]
        kitchen: list[Named] = [("Kitchen", "kitchen")] if separate_kitchen else []
        south: list[Named] = [living, *kitchen, *beds[up:]]
        need = max(_least(north), _least(south))
        if best is None or need < best[0]:
            best = (need, north, south)
    assert best is not None
    need_w, top_row, low_row = best
    passage = PASSAGE if len(low_row) > 1 else 0
    need_d = 2 * MIN_DEPTH + passage
    if xe - x0 < need_w or ye - y0 < need_d:
        raise DoesNotFit(
            f"That does not fit on {width_mm / 1000:g} by {depth_mm / 1000:g} m. This layout needs at "
            f"least {(need_w + EXT) / 1000:.1f} m across and {(need_d + EXT) / 1000:.1f} m deep. "
            "Use a larger footprint, or fewer rooms?"
        )
    ys = y0 + round((ye - y0 - passage) * (0.5 if passage else 0.55) / 5) * 5  # top of the south rooms
    yn = ys + passage  # bottom of the north rooms
    below, above = _row(low_row, x0, xe), _row(top_row, x0, xe)
    if passage:
        _clear_corner(below, above)
    hall = below[0].x1  # the living side runs past the end of the passage

    def wall(p1: tuple[int, int], p2: tuple[int, int], t: int = PART) -> TracedWall:
        return TracedWall(p1=p1, p2=p2, thickness=t)

    walls = [
        wall((x0, y0), (xe, y0), EXT),
        wall((xe, y0), (xe, ye), EXT),
        wall((x0, ye), (xe, ye), EXT),
        wall((x0, y0), (x0, ye), EXT),
        wall((x0, yn), (xe, yn)),
    ]
    if passage:
        walls.append(wall((hall, ys), (xe, ys)))
    walls += [wall((c.x1, yn), (c.x1, ye)) for c in above[:-1]]
    walls += [wall((c.x1, y0), (c.x1, ys)) for c in below[:-1]]

    def lit(wide: int, deep: int, along: int, least: int) -> int:
        """Width of a 1200 mm high window with at least one tenth of the room's floor area."""
        floor = max(0, wide - DEDUCTION) * max(0, deep - DEDUCTION)
        need = max(least, -(-floor // 12000 // 50) * 50 + 50)
        if need > min(5000, along - 600):
            raise DoesNotFit(
                f"A {width_mm / 1000:g} by {depth_mm / 1000:g} m flat with {bedrooms} bedroom(s) would "
                "have a room too deep to light from its windows. Use a smaller footprint, or more "
                "bedrooms?"
            )
        return need

    openings = [TracedOpening(kind="door", at=(x0 + 1100, y0), width=1000, main=True)]
    rooms: list[TracedRoom] = []
    beds_at: list[tuple[str, _Cell, bool, bool]] = []  # name, cell, is north, door on the left
    for c in above:
        rooms.append(TracedRoom(at=((c.x0 + c.x1) // 2, ye - 1000), name=c.name, room_kind=c.kind))
        size = 750 if c.kind == "bathroom" else 800
        # The door must stand clear of the corner where the passage meets the living side.
        left = not (passage and c.x0 < hall < c.x0 + size + DOOR_ROOM)
        x = (c.x0 if left else hall) + 150 + size // 2
        left = x < (c.x0 + c.x1) // 2
        openings.append(TracedOpening(kind="door", at=(x, yn), width=size))
        if c.kind == "bathroom":
            openings.append(
                TracedOpening(kind="window", at=((c.x0 + c.x1) // 2, ye), width=600, sill=1500, height=600)
            )
        else:
            openings.append(
                TracedOpening(
                    kind="window",
                    at=((c.x0 + c.x1) // 2, ye),
                    width=lit(c.x1 - c.x0, ye - yn, c.x1 - c.x0, 1200),
                )
            )
            beds_at.append((c.name, c, True, left))
    for n, c in enumerate(below):
        rooms.append(TracedRoom(at=((c.x0 + c.x1) // 2, y0 + 1000), name=c.name, room_kind=c.kind))
        if n == 0:
            deep = yn - y0
            openings.append(
                TracedOpening(
                    kind="window", at=(x0, (y0 + yn) // 2), width=lit(c.x1 - c.x0, deep, deep, 1800)
                )
            )
            continue
        openings.append(
            TracedOpening(
                kind="window", at=((c.x0 + c.x1) // 2, y0), width=lit(c.x1 - c.x0, ys - y0, c.x1 - c.x0, 1200)
            )
        )
        if c.kind == "kitchen":
            openings.append(TracedOpening(kind="door", at=(c.x0, ys - 700), width=800))
        else:
            openings.append(TracedOpening(kind="door", at=(c.x0 + 650, ys), width=800))
            beds_at.append((c.name, c, False, True))
    if passage:
        rooms.append(TracedRoom(at=((hall + xe) // 2, (ys + yn) // 2), name="Passage", room_kind="passage"))
        # A doorway between the living side and the passage keeps each a space of its own.
        walls.append(wall((hall, ys), (hall, yn)))
        openings.append(TracedOpening(kind="door", at=(hall, (ys + yn) // 2), width=900))
    trace = Trace(
        walls=walls,
        openings=openings,
        rooms=rooms,
        wall_height=HEIGHT,
        door_height=2100,
        window_sill=900,
        window_height=1200,
    )
    plan = build_plan(
        namespace, "rows", trace, default_settings(), {"brief": brief, "layout": "rows-flat-v1"}
    )

    def item(key: str, name: str, rect: Rect, height: int, kind: str = "furniture") -> Furniture:
        return Furniture(
            stable_id=uuid.uuid5(namespace, f"rows:furniture:{key}"),
            geometry=FurnitureGeometry(rect=rect),
            props=FurnitureProps(name=name, furniture_kind=kind, height=height, source=SAMPLE),
        )

    gap = PART // 2 + 2
    for name, c, up, left in beds_at:  # the bed stands against the outside wall, away from the door
        wide = 1500 if c.x1 - c.x0 < 3300 else 1800
        bx = (
            c.x1 - (half + 2 if c.x1 == xe else gap) - wide
            if left
            else c.x0 + (half + 2 if c.x0 == x0 else gap)
        )
        rect = (
            (bx, ye - half - 2000, bx + wide, ye - half)
            if up
            else (bx, y0 + half, bx + wide, y0 + half + 2000)
        )
        plan.elements.append(item(name, f"Bed, {name}", rect, 500))
    for c in above:
        if c.kind == "bathroom":
            mid = (c.x0 + c.x1) // 2
            plan.elements.append(
                item(f"wc {c.name}", "WC", (mid - 200, ye - half - 700, mid + 200, ye - half), 400, "fixture")
            )
    return Plan.model_validate(plan.model_dump(mode="json"))
