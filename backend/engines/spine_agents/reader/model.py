"""What the plan reader hands to a person: everything it saw, in the drawing's own units.

Positions are in page units with y going UP, and `scale` says how many millimetres one unit is, when
that could be worked out. Nothing here is a plan yet. A person checks it, corrects it and confirms it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from spine_geometry.schema import RoomKind

Pt = tuple[float, float]


@dataclass
class Stroke:
    """A straight level or upright line: `pos` is its fixed coordinate, `a` to `b` its extent."""

    vertical: bool
    pos: float
    a: float
    b: float
    t: float = 0.0  # drawn thickness
    layer: str = ""

    @property
    def length(self) -> float:
        return self.b - self.a


@dataclass
class Lines:
    """Raw drawing content, whatever file it came from."""

    width: float
    height: float
    strokes: list[Stroke] = field(default_factory=list)
    curves: list[tuple[float, float, float, float]] = field(default_factory=list)  # boxes around arcs
    texts: list[TextItem] = field(default_factory=list)
    slanted: int = 0


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TextItem(_Out):
    text: str
    x: float  # centre
    y: float
    w: float
    h: float
    upright: bool = False  # reads up the page
    confidence: float = Field(default=1.0, ge=0, le=1)


class Dimension(_Out):
    text: str
    mm: int
    p1: Pt
    p2: Pt
    confidence: float


class Scale(_Out):
    mm_per_unit: float = Field(gt=0)
    basis: str
    agree: int  # how many separate printed facts agree with it


class SeenWall(_Out):
    p1: Pt
    p2: Pt
    thickness: float
    basis: str


class SeenOpening(_Out):
    kind: Literal["door", "window"]
    at: Pt
    width: float
    basis: str


class SeenRoom(_Out):
    at: Pt
    name: str
    room_kind: RoomKind | None = None
    printed_mm: tuple[int, int] | None = None
    confidence: float = 1.0


class Reading(_Out):
    kind: Literal["dxf", "pdf", "image"]
    method: str
    page: int = 1
    pages: int = 1
    width: float
    height: float
    image_png_base64: str | None = None
    backdrop: list[tuple[float, float, float, float]] = Field(default_factory=list)
    scale: Scale | None = None
    dimensions: list[Dimension] = Field(default_factory=list)
    walls: list[SeenWall] = Field(default_factory=list)
    openings: list[SeenOpening] = Field(default_factory=list)
    rooms: list[SeenRoom] = Field(default_factory=list)
    questions: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    text_items: int = 0
    lowest_text_confidence: float | None = None


class ReadError(ValueError):
    """The file cannot be read. The message is written for the person who sent it."""
