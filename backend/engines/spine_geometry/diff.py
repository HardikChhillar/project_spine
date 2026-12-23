"""Compare two plans element by element, using stable ids."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from spine_geometry.schema import Plan


@dataclass
class PlanDiff:
    added: list[uuid.UUID] = field(default_factory=list)
    removed: list[uuid.UUID] = field(default_factory=list)
    changed: list[uuid.UUID] = field(default_factory=list)

    @property
    def touched(self) -> set[uuid.UUID]:
        return set(self.added) | set(self.removed) | set(self.changed)

    def to_json(self) -> dict[str, list[str]]:
        return {
            "added": sorted(str(i) for i in self.added),
            "removed": sorted(str(i) for i in self.removed),
            "changed": sorted(str(i) for i in self.changed),
        }


def _content(plan: Plan) -> dict[uuid.UUID, dict[str, Any]]:
    return {e.stable_id: e.model_dump(mode="json") for e in plan.elements}


def diff_plans(old: Plan, new: Plan) -> PlanDiff:
    before, after = _content(old), _content(new)
    result = PlanDiff()
    for sid in after.keys() - before.keys():
        result.added.append(sid)
    for sid in before.keys() - after.keys():
        result.removed.append(sid)
    for sid in before.keys() & after.keys():
        if before[sid] != after[sid]:
            result.changed.append(sid)
    return result
