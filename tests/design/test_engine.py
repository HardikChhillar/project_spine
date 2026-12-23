"""Rules engine tests. Rule kinds without a spec-given number use TEST-ONLY values defined here;
they are never shipped as sample values."""

from __future__ import annotations

import time
import uuid

import pytest
from spine_agents.design import DesignRequest, RuleDesignAgent
from spine_agents.layout import two_bedroom_flat
from spine_geometry.schema import (
    Furniture,
    FurnitureGeometry,
    FurnitureProps,
    Plan,
    Window,
    WindowGeometry,
    WindowProps,
)

from spine_rules.engine import run_rules
from spine_rules.loader import load_named
from spine_rules.model import Rule, Ruleset

NS = uuid.UUID("33333333-3333-3333-3333-333333333333")


def flat() -> Plan:
    return two_bedroom_flat(NS, 9000, 8600, "test")


def test_ruleset(*rules: Rule) -> Ruleset:  # not a test; pytest ignores via name guard below
    return Ruleset(id="test-only", name="TEST ONLY", version="0", jurisdiction="none", rules=list(rules))


test_ruleset.__test__ = False  # type: ignore[attr-defined]


def rule(kind: str, params: dict, severity: str = "error") -> Rule:  # type: ignore[type-arg]
    return Rule(id=f"t-{kind}", kind=kind, title=kind, severity=severity, params=params,  # type: ignore[arg-type]
                status="Unverified", source="TEST ONLY value, not a building rule")


def run(plan: Plan, *rules: Rule):  # type: ignore[no-untyped-def]
    return run_rules(plan, test_ruleset(*rules))


def test_sample_ruleset_loads_and_every_rule_is_unverified_with_a_source() -> None:
    rs = load_named("sample-unverified")
    assert rs.rules and all(r.status == "Unverified" and r.source for r in rs.rules)


def test_reference_flat_passes_the_sample_rules_and_results_carry_status() -> None:
    issues, results = run_rules(flat(), load_named("sample-unverified"))
    assert issues == []
    assert len(results) == 5 and all(r.passed and r.rule_status == "Unverified" for r in results)


def test_no_message_ever_claims_compliance() -> None:
    plan = flat()
    data = plan.to_json()
    for e in data["elements"]:
        if e["kind"] == "door" and e["props"]["label"] == "D5":
            e["geometry"]["width"] = 600
    issues, _ = run_rules(Plan.from_json(data), load_named("sample-unverified"))
    assert issues
    for i in issues:
        assert "complies" not in i.message.lower() and "compliant" not in i.message.lower()


def test_narrow_bath_door_is_reported_in_plain_words_with_status_and_source() -> None:
    data = flat().to_json()
    for e in data["elements"]:
        if e["kind"] == "door" and e["props"]["label"] == "D5":
            e["geometry"]["width"] = 600
    issues, results = run_rules(Plan.from_json(data), load_named("sample-unverified"))
    (issue,) = [i for i in issues if i.rule_id == "door-width-min"]
    assert issue.message == ("Door D5 is 600 mm wide; the configured minimum for a bathroom door "
                             "is 750 mm.")
    assert issue.rule_status == "Unverified" and issue.source and issue.location
    assert next(r for r in results if r.rule_id == "door-width-min").passed is False


def test_habitable_door_needs_800_and_main_entrance_1000() -> None:
    data = flat().to_json()
    for e in data["elements"]:
        if e["kind"] == "door" and e["props"]["label"] in ("D2", "D1"):
            e["geometry"]["width"] = 750 if e["props"]["label"] == "D2" else 900
    issues, _ = run_rules(Plan.from_json(data), load_named("sample-unverified"))
    msgs = sorted(i.message for i in issues if i.rule_id == "door-width-min")
    assert len(msgs) == 2 and "main entrance" in msgs[0] + msgs[1]


def test_small_bathroom_is_flagged_on_area_and_width() -> None:
    two_bedroom_flat(NS, 6000, 6000, "smallest supported footprint")  # must still be a valid plan
    r = rule("bathroom_min_size", {"min_area_m2": 50.0, "min_width_mm": 9000})
    found, _ = run(flat(), r)
    assert len(found) == 1 and "m²" in found[0].message and "mm wide" in found[0].message


def test_room_with_no_door_is_unreachable() -> None:
    data = flat().to_json()
    data["elements"] = [e for e in data["elements"] if not (e["kind"] == "door" and e["props"]["label"] == "D5")]
    issues, _ = run_rules(Plan.from_json(data), load_named("sample-unverified"))
    assert any(i.rule_id == "habitable-room-reachable" and "Bathroom" in i.message for i in issues)


def test_window_missing_in_habitable_room() -> None:
    data = flat().to_json()
    data["elements"] = [e for e in data["elements"] if not (e["kind"] == "window" and e["props"]["label"] == "W3")]
    issues, _ = run_rules(Plan.from_json(data), load_named("sample-unverified"))
    assert [i.message for i in issues if i.rule_id == "habitable-window-present"] == [
        "Bedroom 2 is a habitable room with no window."]


def test_furniture_overlapping_a_wall_and_a_door_swing_is_found() -> None:
    plan = flat()
    bed2 = next(r for r in plan.rooms() if r.props.name == "Bedroom 2")
    x0, y0, _, _ = bed2.geometry.rect  # type: ignore[misc]
    extra = Furniture(stable_id=uuid.uuid4(), geometry=FurnitureGeometry(rect=(x0 - 300, y0 + 400, x0 + 900, y0 + 1200)),
                      props=FurnitureProps(name="Chest", furniture_kind="furniture", height=500,
                                           source="test"))
    plan.elements.append(extra)
    plan = Plan.from_json(plan.to_json())
    issues, _ = run_rules(plan, load_named("sample-unverified"))
    assert any(i.rule_id == "furniture-no-overlap" and "Chest" in i.message for i in issues)


def test_min_room_area_and_width_with_test_only_values() -> None:
    found, _ = run(flat(), rule("min_room_area", {"min_area_m2": 20.0, "room_kinds": ["bedroom"]}),
                   rule("min_room_width", {"min_width_mm": 3200, "room_kinds": ["bedroom"]}))
    assert {i.rule_kind for i in found} == {"min_room_area", "min_room_width"}
    assert all(i.rule_status == "Unverified" for i in found)


def test_door_height_with_test_only_value() -> None:
    found, _ = run(flat(), rule("door_height", {"min_mm": 2200}))
    assert len(found) == 6 and all("2100 mm high" in i.message for i in found)


def test_opening_to_floor_ratio_with_test_only_value() -> None:
    found, results = run(flat(), rule("opening_to_floor_ratio", {"min_ratio": 0.5}))
    assert found and not results[0].passed
    ok, _ = run(flat(), rule("opening_to_floor_ratio", {"min_ratio": 0.01}))
    assert ok == []


def test_clear_walkway_width_with_test_only_value() -> None:
    assert run(flat(), rule("clear_walkway_width", {"min_mm": 600}))[0] == []
    found, _ = run(flat(), rule("clear_walkway_width", {"min_mm": 2500}))
    assert found


def test_superseded_rules_are_skipped() -> None:
    r = rule("door_height", {"min_mm": 2200}).model_copy(update={"status": "Superseded"})
    found, results = run(flat(), r)
    assert found == [] and results == []


def test_rule_without_a_source_is_refused() -> None:
    with pytest.raises(ValueError):
        Rule(id="x", kind="door_height", title="x", params={"min_mm": 1}, status="Unverified", source="")


def test_runs_in_under_a_second_for_200_elements() -> None:
    plan = flat()
    base = plan.to_json()
    living = next(r for r in plan.rooms() if r.props.name == "Living and kitchen")
    x0, y0, x1, y1 = living.geometry.rect  # type: ignore[misc]
    for i in range(170):
        base["elements"].append({
            "kind": "furniture", "stable_id": str(uuid.uuid4()), "level": "L0",
            "geometry": {"rect": [x0 + 400 + (i % 40) * 20, y0 + 300 + (i // 40) * 20,
                                  x0 + 420 + (i % 40) * 20, y0 + 320 + (i // 40) * 20]},
            "props": {"name": f"Box {i}", "furniture_kind": "furniture", "height": 100, "source": "perf test"},
        })
    big = Plan.from_json(base)
    assert len(big.elements) >= 200
    start = time.perf_counter()
    run_rules(big, load_named("sample-unverified"))
    assert time.perf_counter() - start < 1.0
    assert RuleDesignAgent and DesignRequest and Window and WindowGeometry and WindowProps
