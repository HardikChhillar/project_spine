"""A fixed two-bedroom flat layout, scaled to a rectangular footprint.

Plain geometry, no language model: every wall, door and window is placed by the code below.
Every element id is uuid5(namespace, key), so the same brief in the same project always produces
the same plan. All sizes here are DESIGN DEFAULTS an architect can change.
The rule check judges them separately.
"""

from __future__ import annotations

import uuid

from spine_geometry import ops
from spine_geometry.schema import (
    Door,
    DoorGeometry,
    DoorProps,
    Furniture,
    FurnitureGeometry,
    FurnitureProps,
    Level,
    Plan,
    PlanSettings,
    Room,
    RoomGeometry,
    RoomProps,
    Slab,
    SlabGeometry,
    SlabProps,
    SourcedInt,
    Wall,
    WallGeometry,
    WallProps,
    Window,
    WindowGeometry,
    WindowProps,
)

EXT = 230  # exterior wall thickness, mm (spec default setting)
PART = 115  # partition wall thickness, mm (spec default setting)
HEIGHT = 2750  # floor to ceiling, mm; UDCPR-2020 Table 9A asks for at least this in a habitable room
DEDUCTION = 170  # clear-area deduction, mm (spec default setting)
SETTING_SOURCE = "Spec default for a project setting; an architect must confirm it"
SAMPLE = "Sample size from the design agent; replace with the real product"


def _round5(v: float) -> int:
    return int(round(v / 5.0)) * 5


def default_settings() -> PlanSettings:
    def s(v: int) -> SourcedInt:
        return SourcedInt(value=v, source=SETTING_SOURCE, status="Unverified")

    return PlanSettings(
        wall_height_mm=s(HEIGHT), exterior_thickness_mm=s(EXT), partition_thickness_mm=s(PART),
        clear_deduction_mm=s(DEDUCTION),
    )


def two_bedroom_flat(namespace: uuid.UUID, width_mm: int, depth_mm: int, brief: str) -> Plan:
    def sid(key: str) -> uuid.UUID:
        return uuid.uuid5(namespace, key)

    x0, y0 = EXT // 2, EXT // 2
    xe, ye = width_mm - EXT // 2, depth_mm - EXT // 2
    wi, di = xe - x0, ye - y0
    # Positions are proportions of the reference layout (9000 x 8600 mm), rounded to 5 mm.
    xa = x0 + _round5(wi * 5600 / 8770)  # east edge of the living room
    xb = x0 + _round5(wi * 3800 / 8770)  # east edge of bedroom 1
    ys = y0 + _round5(di * 4600 / 8370)  # dividing line between the south and north rows
    yp = ys + _round5((ye - ys) * 1800 / 3770)  # top of the passage

    def wall(key: str, p1: tuple[int, int], p2: tuple[int, int], exterior: bool) -> Wall:
        return Wall(
            stable_id=sid(f"wall:{key}"),
            geometry=WallGeometry(p1=p1, p2=p2, thickness=EXT if exterior else PART),
            props=WallProps(wall_type="exterior" if exterior else "partition",
                            structural=exterior, height=HEIGHT),
        )

    walls = {
        "S": wall("S", (x0, y0), (xe, y0), True),
        "E": wall("E", (xe, y0), (xe, ye), True),
        "N": wall("N", (x0, ye), (xe, ye), True),
        "W": wall("W", (x0, y0), (x0, ye), True),
        "H1": wall("H1", (x0, ys), (xb, ys), False),
        "H2": wall("H2", (xb, ys), (xa, ys), False),
        "H3": wall("H3", (xa, ys), (xe, ys), False),
        "V1": wall("V1", (xb, ys), (xb, ye), False),
        "V2": wall("V2", (xa, y0), (xa, ys), False),
        "V3": wall("V3", (xa, ys), (xa, ye), False),
        "H4": wall("H4", (xb, yp), (xa, yp), False),
    }

    def room(key: str, name: str, kind: str, habitable: bool, rect: tuple[int, int, int, int]) -> Room:
        return Room(
            stable_id=sid(f"room:{key}"),
            geometry=RoomGeometry(rect=rect),
            props=RoomProps(name=name, room_kind=kind, habitable=habitable),
        )

    rooms = {
        "living": room("living", "Living and kitchen", "living_kitchen", True, (x0, y0, xa, ys)),
        "bed1": room("bed1", "Bedroom 1", "bedroom", True, (x0, ys, xb, ye)),
        "bed2": room("bed2", "Bedroom 2", "bedroom", True, (xa, y0, xe, ys)),
        "study": room("study", "Study", "study", True, (xa, ys, xe, ye)),
        "passage": room("passage", "Passage", "passage", False, (xb, ys, xa, yp)),
        "bath": room("bath", "Bathroom", "bathroom", False, (xb, yp, xa, ye)),
    }

    def door(key: str, label: str, host: str, centre: int, width: int, hinge: str, swing: int,
             kind: str = "internal") -> Door:
        return Door(
            stable_id=sid(f"door:{key}"),
            geometry=DoorGeometry(wall_stable_id=walls[host].stable_id, offset=centre, width=width,
                                  hinge=hinge, swing=swing),
            props=DoorProps(door_kind=kind, height=2100, label=label),
        )

    doors = [
        door("main", "D1", "S", 1300, 1000, "start", 1, "main_entrance"),
        door("bed1", "D2", "H1", (xb - x0) - 700, 800, "end", 1),
        door("passage", "D3", "H2", min(600, (xa - xb) // 2), 800, "start", 1),
        door("bed2", "D4", "V2", (ys - y0) - 700, 800, "end", -1),
        door("bath", "D5", "H4", min(900, (xa - xb) // 2), 750, "start", 1),
        door("study", "D6", "V3", 900, 800, "start", -1),
    ]

    def window(key: str, label: str, host: str, centre: int, width: int, sill: int = 900,
               height: int = 1200) -> Window:
        return Window(
            stable_id=sid(f"window:{key}"),
            geometry=WindowGeometry(wall_stable_id=walls[host].stable_id, offset=centre, width=width),
            props=WindowProps(sill=sill, height=height, label=label),
        )

    def lit(a: int, b: int, along: int, at_least: int) -> int:
        """Width of a 1200 mm high window with at least one tenth of the room's floor area."""
        floor = max(0, a - DEDUCTION) * max(0, b - DEDUCTION)
        return min(max(at_least, -(-floor // 12000 // 50) * 50 + 50), along - 600)

    windows = [
        window("living", "W1", "W", (ys - y0) // 2, lit(xa - x0, ys - y0, ys - y0, 1800)),
        window("bed1", "W2", "W", (ys - y0) + (ye - ys) // 2, lit(xb - x0, ye - ys, ye - ys, 1500)),
        window("bed2", "W3", "E", (ys - y0) // 2, lit(xe - xa, ys - y0, ys - y0, 1500)),
        window("study", "W4", "E", (ys - y0) + (ye - ys) // 2, lit(xe - xa, ye - ys, ye - ys, 1500)),
        window("bath", "W5", "N", (xb + xa) // 2 - x0, 600, sill=1500, height=600),
    ]

    plan_walls = list(walls.values())
    plan = Plan(
        levels=[Level(id="L0", name="Ground floor", elevation_mm=0)],
        settings=default_settings(),
        elements=[*plan_walls, *rooms.values(), *doors, *windows],
        meta={"brief": brief, "footprint_mm": [width_mm, depth_mm], "layout": "two-bedroom-flat-v1"},
    )
    # Furniture goes inside each room's clear boundary (centre-line rect pulled in by the wall
    # half-thicknesses on its edges) so nothing overlaps a wall.
    inner: dict[str, tuple[int, int, int, int]] = {}
    for key, r in rooms.items():
        assert r.geometry.rect is not None
        left, bot, right, top = ops.edge_inset(plan, r)
        rx0, ry0, rx1, ry1 = r.geometry.rect
        inner[key] = (int(rx0 + left), int(ry0 + bot), int(rx1 - right), int(ry1 - top))

    def item(key: str, name: str, kind: str, rect: tuple[int, int, int, int], height: int) -> Furniture:
        return Furniture(
            stable_id=sid(f"furniture:{key}"),
            geometry=FurnitureGeometry(rect=rect),
            props=FurnitureProps(name=name, furniture_kind=kind, height=height, source=SAMPLE),
        )

    lx0, ly0, lx1, ly1 = inner["living"]
    b1x0, b1y0, b1x1, b1y1 = inner["bed1"]
    b2x0, b2y0, b2x1, b2y1 = inner["bed2"]
    sx0, sy0, sx1, sy1 = inner["study"]
    tx0, ty0, tx1, ty1 = inner["bath"]
    b1mid = (b1y0 + b1y1) // 2
    b2mid = (b2y0 + b2y1) // 2
    furniture = [
        item("counter", "Kitchen counter", "fixture", (lx0, ly1 - 600, lx0 + 2700, ly1), 900),
        item("sofa", "Sofa", "furniture", (lx0 + 2300, ly0, lx0 + 4400, ly0 + 900), 800),
        item("table", "Dining table", "furniture", (lx0 + 2800, ly0 + 1800, lx0 + 4400, ly0 + 2700), 750),
        item("bed1", "Bed 1", "furniture", (b1x0, b1mid - 900, b1x0 + 2000, b1mid + 900), 500),
        item("ward1", "Wardrobe 1", "furniture", (b1x1 - 1800, b1y1 - 600, b1x1, b1y1), 2100),
        item("bed2", "Bed 2", "furniture", (b2x1 - 2000, b2mid - 900, b2x1, b2mid + 900), 500),
        item("ward2", "Wardrobe 2", "furniture", (b2x1 - 1800, b2y1 - 600, b2x1, b2y1), 2100),
        item("desk", "Desk", "furniture", (sx0 + 1000, sy1 - 700, sx0 + 2400, sy1), 750),
        item("wc", "WC", "fixture", (tx0 + 600, ty1 - 700, tx0 + 1000, ty1), 400),
        item("basin", "Wash basin", "fixture", (tx1 - 400, ty1 - 1400, tx1, ty1 - 900), 850),
    ]
    slab = Slab(
        stable_id=sid("slab:floor"),
        geometry=SlabGeometry(rect=(0, 0, width_mm, depth_mm)),
        props=SlabProps(thickness=150, structural=True),
    )
    plan.elements.extend([*furniture, slab])
    # Re-validate once everything is in.
    return Plan.model_validate(plan.model_dump(mode="json"))
