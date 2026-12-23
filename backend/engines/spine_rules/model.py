"""Rule tables (data) and the issues the engine reports."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

RuleStatus = Literal["Unverified", "Verified", "Superseded"]
Severity = Literal["error", "warning"]
RuleKind = Literal[
    "min_room_area",
    "min_room_width",
    "min_door_width_by_room_kind",
    "door_height",
    "opening_to_floor_ratio",
    "clear_walkway_width",
    "room_reachable_from_entrance",
    "furniture_overlap",
    "window_present_in_habitable_room",
    "bathroom_min_size",
    "room_height",
    "bathroom_ventilation",
]


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    kind: RuleKind
    title: str
    severity: Severity = "error"
    params: dict[str, Any] = Field(default_factory=dict)
    status: RuleStatus
    source: str = Field(min_length=1)  # where the number came from; required (spec: every rule has a source)
    clause: str | None = None
    note: str | None = None


class Ruleset(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    version: str
    jurisdiction: str
    note: str | None = None
    rules: list[Rule]


class Issue(BaseModel):
    """One finding. Always names the rule, its status and its source (R10)."""

    model_config = ConfigDict(extra="forbid")

    rule_id: str
    rule_kind: RuleKind
    rule_status: RuleStatus
    source: str
    clause: str | None
    severity: Severity
    message: str
    element_ids: list[uuid.UUID]
    location: tuple[float, float] | None  # plan millimetres, for the pin on the drawing


class RuleResult(BaseModel):
    """What running one rule found. `passed` means no issue; it does not mean 'compliant'."""

    model_config = ConfigDict(extra="forbid")

    rule_id: str
    rule_status: RuleStatus
    source: str
    clause: str | None
    passed: bool
    issue_count: int
