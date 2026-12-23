"""Versioned rule registry.

A rule is DATA (parameters + source + status), not model weights. An engineer's correction
changes a rule through propose -> second-person approval -> new version. Every calculation result
records the registry version it used, so any past number can be reproduced and explained.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Any, Dict, List


@dataclass(frozen=True)
class Rule:
    rule_id: str
    domain: str
    description: str
    params: Dict[str, float]
    source_ref: str
    verified: bool = False  # becomes True only after a human checks the rule against the code
    rev: int = 1


def default_rules() -> List[Rule]:
    # SAMPLE parameters for demonstrating the flow. UNVERIFIED: check against current IS 456 / project brief.
    return [
        Rule("STR-SLAB-LD", "structural",
             "Slab span/effective-depth limit = basic_ratio x mod_factor; effective depth = thickness - cover",
             {"basic_ratio": 20.0, "mod_factor": 1.0, "cover_m": 0.03},
             "IS 456 span/depth check (UNVERIFIED sample)"),
        Rule("ARCH-SLAB-MAXT", "architecture",
             "Maximum slab thickness allowed by the architectural brief (headroom/services)",
             {"max_thickness_m": 0.15}, "project brief (sample)"),
        Rule("SUS-RUNOFF-RATIONAL", "sustainability",
             "Rational method Q = C*i*A/360 (Q m3/s, i mm/h, A hectares)",
             {"C": 0.9, "i_mm_hr": 100.0}, "rational method; use local rainfall data (sample)"),
    ]


class RuleRegistry:
    def __init__(self, rules: List[Rule] | None = None):
        self._rules: Dict[str, Rule] = {r.rule_id: r for r in (rules or default_rules())}
        self.version = 1
        self.history: List[Dict[str, Any]] = []

    def get(self, rule_id: str) -> Rule:
        return self._rules[rule_id]

    def params(self, rule_id: str) -> Dict[str, float]:
        return dict(self._rules[rule_id].params)

    def propose(self, rule_id: str, changes: Dict[str, float], reason: str, proposer: str) -> Dict[str, Any]:
        """Pure: builds a proposal and its diff. Nothing changes until `activate`."""
        old = self.get(rule_id)
        unknown = set(changes) - set(old.params)
        if unknown:
            raise ValueError(f"{rule_id} has no parameter(s) {sorted(unknown)}")
        if not reason.strip():
            raise ValueError("a rule change needs a written reason (it becomes training/audit content)")
        new_params = {**old.params, **changes}
        return {"rule_id": rule_id, "from_rev": old.rev, "old_params": dict(old.params),
                "new_params": new_params, "reason": reason, "proposer": proposer}

    def activate(self, proposal: Dict[str, Any], approver: str) -> Rule:
        if approver == proposal["proposer"]:
            raise ValueError("approver must be a different person from the proposer")
        old = self.get(proposal["rule_id"])
        if old.rev != proposal["from_rev"]:
            raise ValueError("rule changed since this proposal was made; re-propose")
        new = replace(old, params=dict(proposal["new_params"]), rev=old.rev + 1, verified=False)
        self._rules[new.rule_id] = new
        self.version += 1
        self.history.append({"version": self.version, "rule_id": new.rule_id, "rev": new.rev,
                             "old_params": proposal["old_params"], "new_params": proposal["new_params"],
                             "reason": proposal["reason"], "proposer": proposal["proposer"],
                             "approver": approver, "ts": datetime.now(timezone.utc).isoformat()})
        return new

    def describe(self) -> Dict[str, Any]:
        """JSON-friendly view for the UI."""
        return {"version": self.version, "history": list(self.history),
                "rules": {k: {"domain": r.domain, "description": r.description, "params": dict(r.params),
                              "source_ref": r.source_ref, "verified": r.verified, "rev": r.rev}
                          for k, r in self._rules.items()}}

    def snapshot(self) -> Dict[str, Dict[str, float]]:
        return copy.deepcopy({k: r.params for k, r in self._rules.items()})
