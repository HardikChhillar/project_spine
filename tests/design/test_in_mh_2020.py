"""The Maharashtra rules. Expected values are the regulation's own, typed here a second time."""

import uuid

import pytest
from spine_agents.layout import two_bedroom_flat
from spine_geometry.schema import Plan

from spine_rules.engine import run_rules
from spine_rules.loader import load_named

RULES = load_named("in-mh-2020")


def plan(change=None, w=9000, d=8600) -> Plan:
    data = two_bedroom_flat(uuid.UUID(int=7), w, d, "test").to_json()
    if change:
        change(data)
    return Plan.from_json(data)


def element(data, label):
    return next(e for e in data["elements"] if e["props"].get("label") == label)


def hits(p):
    return {i.rule_id for i in run_rules(p, RULES)[0]}


def test_values_match_the_regulation_and_none_is_marked_verified():
    got = {r.id: r.params for r in RULES.rules}
    assert got["room-height"] == {"habitable_mm": 2750, "bathroom_mm": 2100}
    assert got["bathroom-min-size"] == {"min_area_m2": 1.5, "min_width_mm": 1000}
    assert got["bathroom-ventilation"] == {"min_area_m2": 0.3, "min_side_mm": 300}
    assert got["light-ventilation"] == {"min_ratio": 0.1}
    assert got["door-width-min"]["main_exit_mm"] == 900 and got["door-height-min"] == {"min_mm": 2000}
    assert all(r.status == "Unverified" and r.source for r in RULES.rules)
    assert all(r.clause for r in RULES.rules if "UDCPR" in r.source)


@pytest.mark.parametrize("w,d", [(9000, 8600), (12000, 10000)])
def test_the_drawn_flat_raises_nothing(w, d):
    assert hits(plan(w=w, d=d)) == set()


def test_each_number_is_enforced():
    def low(d):
        d["settings"]["wall_height_mm"]["value"] = 2700
    assert hits(plan(low)) == {"room-height"}
    assert "bathroom-ventilation" in hits(plan(lambda d: element(d, "W5")["geometry"].update(width=250)))
    assert "light-ventilation" in hits(plan(lambda d: element(d, "W3")["geometry"].update(width=900)))
    assert "door-width-min" in hits(plan(lambda d: element(d, "D1")["geometry"].update(width=850)))
    assert "door-width-min" in hits(plan(lambda d: element(d, "D5")["geometry"].update(width=700)))
    assert "door-height-min" in hits(plan(lambda d: element(d, "D2")["props"].update(height=1950)))
