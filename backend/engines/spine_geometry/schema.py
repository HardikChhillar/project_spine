"""The plan schema (plan_json). All lengths are integer millimetres.

A plan is a list of elements. Every element has a `stable_id` that stays the same across versions
for the same real-world thing, so a diff can say "this wall moved" instead of "one wall vanished and
another appeared".

Coordinates: x to the right (east), y up the page (north), origin at the outside south-west corner.
Walls are described by their centre line and a thickness.
"""

from __future__ import annotations

import hashlib
import json
import math
import uuid
from typing import Annotated, Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

Point = tuple[int, int]
Rect = tuple[int, int, int, int]  # x0, y0, x1, y1 with x0 < x1 and y0 < y1

RoomKind = Literal[
    "living_kitchen", "living", "kitchen", "bedroom", "bathroom", "wc", "passage", "study",
    "balcony", "utility", "store",
]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourcedInt(Strict):
    """A number plus where it came from (rule 0.3). Nothing here is a regulation by default."""

    value: int = Field(gt=0)
    source: str = Field(min_length=1)
    status: Literal["Unverified", "Verified"] = "Unverified"


class PlanSettings(Strict):
    wall_height_mm: SourcedInt
    exterior_thickness_mm: SourcedInt
    partition_thickness_mm: SourcedInt
    clear_deduction_mm: SourcedInt


class Level(Strict):
    id: str
    name: str
    elevation_mm: int


# ---- geometry and props per kind -------------------------------------------------------------


class WallGeometry(Strict):
    p1: Point
    p2: Point
    thickness: int = Field(gt=0)


class WallProps(Strict):
    wall_type: Literal["exterior", "partition"]
    structural: bool
    height: int = Field(gt=0)


class RoomGeometry(Strict):
    """Either an axis-aligned rectangle between wall centre lines, or a polygon."""

    rect: Rect | None = None
    polygon: list[Point] | None = None

    @model_validator(mode="after")
    def _one_shape(self) -> RoomGeometry:
        if (self.rect is None) == (self.polygon is None):
            raise ValueError("a room needs exactly one of rect or polygon")
        if self.rect is not None and not (self.rect[0] < self.rect[2] and self.rect[1] < self.rect[3]):
            raise ValueError("room rect must have x0 < x1 and y0 < y1")
        if self.polygon is not None and len(self.polygon) < 3:
            raise ValueError("room polygon needs at least 3 points")
        return self


class RoomProps(Strict):
    name: str = Field(min_length=1)
    room_kind: RoomKind
    habitable: bool
    label: str | None = None


class DoorGeometry(Strict):
    wall_stable_id: uuid.UUID
    offset: int  # distance from the wall's p1 to the door centre, along the wall
    width: int = Field(gt=0)
    hinge: Literal["start", "end"]  # which jamb carries the hinge
    swing: Literal[1, -1]  # +1 swings to the left of p1->p2, -1 to the right


class DoorProps(Strict):
    door_kind: Literal["main_entrance", "internal"]
    height: int = Field(gt=0)
    label: str | None = None


class WindowGeometry(Strict):
    wall_stable_id: uuid.UUID
    offset: int
    width: int = Field(gt=0)


class WindowProps(Strict):
    sill: int = Field(ge=0)
    height: int = Field(gt=0)
    label: str | None = None


class FurnitureGeometry(Strict):
    rect: Rect

    @model_validator(mode="after")
    def _ordered(self) -> FurnitureGeometry:
        if not (self.rect[0] < self.rect[2] and self.rect[1] < self.rect[3]):
            raise ValueError("furniture rect must have x0 < x1 and y0 < y1")
        return self


class FurnitureProps(Strict):
    name: str
    furniture_kind: Literal["furniture", "fixture"]
    height: int = Field(gt=0)
    source: str = "Sample size; replace with the real product"
    facing: Optional[Literal[0, 90, 180, 270]] = None  # where the front points (stairs: the way up), turned anticlockwise from the top of the plan. None: away from the nearest wall
    flip: bool = False


class SlabGeometry(Strict):
    rect: Rect


class SlabProps(Strict):
    thickness: int = Field(gt=0)
    structural: bool = True


class _ElementBase(Strict):
    stable_id: uuid.UUID
    level: str = "L0"


class Wall(_ElementBase):
    kind: Literal["wall"] = "wall"
    geometry: WallGeometry
    props: WallProps


class Room(_ElementBase):
    kind: Literal["room"] = "room"
    geometry: RoomGeometry
    props: RoomProps


class Door(_ElementBase):
    kind: Literal["door"] = "door"
    geometry: DoorGeometry
    props: DoorProps


class Window(_ElementBase):
    kind: Literal["window"] = "window"
    geometry: WindowGeometry
    props: WindowProps


class Furniture(_ElementBase):
    kind: Literal["furniture"] = "furniture"
    geometry: FurnitureGeometry
    props: FurnitureProps


class Slab(_ElementBase):
    kind: Literal["slab"] = "slab"
    geometry: SlabGeometry
    props: SlabProps


Element = Annotated[
    Wall | Room | Door | Window | Furniture | Slab, Field(discriminator="kind")
]


def wall_length(w: Wall) -> float:
    return math.hypot(w.geometry.p2[0] - w.geometry.p1[0], w.geometry.p2[1] - w.geometry.p1[1])


class Plan(Strict):
    schema_version: Literal[1] = 1
    units: Literal["mm"] = "mm"
    levels: list[Level]
    settings: PlanSettings
    elements: list[Element]
    meta: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _consistent(self) -> Plan:
        seen: set[uuid.UUID] = set()
        for e in self.elements:
            if e.stable_id in seen:
                raise ValueError(f"duplicate stable_id {e.stable_id}")
            seen.add(e.stable_id)
        walls = {e.stable_id: e for e in self.elements if isinstance(e, Wall)}
        for e in self.elements:
            if isinstance(e, Door | Window):
                host = walls.get(e.geometry.wall_stable_id)
                if host is None:
                    raise ValueError(f"{e.kind} {e.stable_id} refers to a wall that does not exist")
                length = wall_length(host)
                half = e.geometry.width / 2
                if e.geometry.offset - half < 0 or e.geometry.offset + half > length:
                    raise ValueError(
                        f"{e.kind} {e.stable_id} does not fit its wall: it needs "
                        f"{e.geometry.width} mm centred at {e.geometry.offset} mm on a wall "
                        f"{round(length)} mm long"
                    )
        levels = {lv.id for lv in self.levels}
        for e in self.elements:
            if e.level not in levels:
                raise ValueError(f"element {e.stable_id} is on unknown level {e.level}")
        return self

    # -- convenience lookups (cheap; plans are small) --
    def by_id(self) -> dict[uuid.UUID, Wall | Room | Door | Window | Furniture | Slab]:
        return {e.stable_id: e for e in self.elements}

    def walls(self) -> list[Wall]:
        return [e for e in self.elements if isinstance(e, Wall)]

    def rooms(self) -> list[Room]:
        return [e for e in self.elements if isinstance(e, Room)]

    def doors(self) -> list[Door]:
        return [e for e in self.elements if isinstance(e, Door)]

    def windows(self) -> list[Window]:
        return [e for e in self.elements if isinstance(e, Window)]

    def furniture(self) -> list[Furniture]:
        return [e for e in self.elements if isinstance(e, Furniture)]

    def slabs(self) -> list[Slab]:
        return [e for e in self.elements if isinstance(e, Slab)]

    def to_json(self) -> dict[str, Any]:
        """JSON-safe dict. Tuples become lists; UUIDs become strings."""
        data: dict[str, Any] = self.model_dump(mode="json")
        return data

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Plan:
        return cls.model_validate(data)


def canonical_checksum(data: dict[str, Any]) -> str:
    """SHA-256 of canonical JSON (sorted keys, no spaces), the same recipe as the audit chain."""
    text = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
