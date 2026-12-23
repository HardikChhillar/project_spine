"""Plain data containers. No logic here, so every other layer can import them safely."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple


@dataclass(frozen=True)
class Activity:
    activity_id: str
    name: str
    spec_text: str
    element_type: str
    unit: str
    formula: str
    default_sides: int = 1
    min_deduct_sqm: Optional[float] = None
    one_face_upto_sqm: Optional[float] = None  # openings up to this size come off one face only
    source_ref: str = ""
    synonyms: Tuple[str, ...] = ()
    verified: bool = False  # True only after a human checked the rule against the code
    domain: str = ""
    subdomain: str = ""

    @property
    def search_text(self) -> str:
        return " ".join([self.name, self.spec_text, " ".join(self.synonyms), self.element_type])


@dataclass(frozen=True)
class Rate:
    rate_id: str
    activity_id: str
    unit: str
    rate: float
    rate_source: str
    rate_year: int
    is_default: bool = False
    is_sample: bool = True


@dataclass(frozen=True)
class MaterialUse:
    rate_id: str
    material: str
    qty_per_unit: float
    material_unit: str
    is_sample: bool = True


@dataclass(frozen=True)
class Measurement:
    item_id: str
    description: str
    measure_as: str  # unit the user wants the item measured in
    element_type: Optional[str] = None
    nos: float = 1.0
    length: Optional[float] = None
    breadth: Optional[float] = None
    height: Optional[float] = None
    dia_mm: Optional[float] = None
    sides: Optional[int] = None
    deduct: bool = False


@dataclass(frozen=True)
class Query:
    description: str
    unit: str
    element_type: Optional[str] = None


@dataclass(frozen=True)
class MatchResult:
    status: str  # auto | judged | human | review | no_match
    activity_id: Optional[str] = None
    score: float = 0.0
    candidates: Tuple[Tuple[str, float], ...] = ()
    reasons: Tuple[str, ...] = ()

    @property
    def accepted(self) -> bool:
        return self.status in ("auto", "judged", "human")


@dataclass(frozen=True)
class QuantityLine:
    item_id: str
    activity_id: str
    unit: str
    quantity: float  # signed: deductions are negative
    note: str = ""


@dataclass(frozen=True)
class BoqLine:
    activity_id: str
    name: str
    unit: str
    quantity: float
    rate_id: str
    rate: float
    amount: float
    rate_source: str
    is_sample: bool


@dataclass
class AuditRow:
    item_id: str
    description: str
    status: str
    activity_id: str = ""
    score: float = 0.0
    quantity: Optional[float] = None
    unit: str = ""
    note: str = ""
    candidates: List[Tuple[str, float]] = field(default_factory=list)
