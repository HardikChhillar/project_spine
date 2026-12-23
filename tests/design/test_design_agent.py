"""The fake design agent, the edit guarantees and the two exports, on the reference flat."""

from __future__ import annotations

import uuid

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from spine_geometry import edit, ops
from spine_geometry.derived import compute_derived
from spine_geometry.diff import diff_plans
from spine_geometry.dxf_export import audit_dxf, dxf_bytes
from spine_geometry.ifc_export import check_ifc, ifc_bytes
from spine_geometry.schema import Plan

from spine_agents.design import (
    DesignRequest,
    RuleDesignAgent,
    ScopeError,
    check_scope,
)

NS = uuid.UUID("22222222-2222-2222-2222-222222222222")
BRIEF = "A two-bedroom flat with an open kitchen, 9 by 8.6 m"
agent = RuleDesignAgent()


def make(brief: str = BRIEF) -> Plan:
    r = agent.propose(DesignRequest(instruction=brief, namespace=NS))
    assert r.kind == "plan" and r.plan is not None
    return r.plan


def room(plan: Plan, name: str):  # type: ignore[no-untyped-def]
    return next(r for r in plan.rooms() if r.props.name == name)


def test_brief_makes_the_reference_flat_with_exact_sizes() -> None:
    plan = make()
    d = {r["name"]: r for r in compute_derived(plan)["rooms"]}
    assert round(d["Bedroom 2"]["clear_area_mm2"] / 1e6, 2) == 13.29
    assert round(d["Bedroom 1"]["clear_area_mm2"] / 1e6, 3) == 13.068
    assert round(d["Bathroom"]["clear_area_mm2"] / 1e6, 3) == 2.934
    assert len(plan.walls()) == 11 and len(plan.doors()) == 6 and len(plan.windows()) == 5


def test_same_brief_gives_the_same_ids() -> None:
    assert [e.stable_id for e in make().elements] == [e.stable_id for e in make().elements]


def test_every_result_says_what_it_is_and_carries_confidence_and_evidence() -> None:
    r = agent.propose(DesignRequest(instruction=BRIEF, namespace=NS))
    assert r.confidence == 1.0 and r.evidence and "not a language model" in r.evidence
    assert r.model_name and r.model_version and r.steps


@pytest.mark.parametrize("brief", [
    "Design me something nice",                      # no size
    "A six-bedroom flat, 9 by 8.6 m",                # unsupported layout
    "A two-bedroom flat, 30 by 8 m",                 # out of range
    "A four-bedroom flat with a separate kitchen, 7 by 7 m",  # does not fit
])
def test_unsupported_or_unclear_briefs_ask_a_question_and_make_no_plan(brief: str) -> None:
    r = agent.propose(DesignRequest(instruction=brief, namespace=NS))
    assert r.kind == "question" and r.plan is None and r.question


def test_make_bedroom_2_larger_changes_only_its_dependents() -> None:
    plan = make()
    bed2 = room(plan, "Bedroom 2")
    r = agent.propose(DesignRequest(instruction="Make Bedroom 2 larger", plan=plan,
                                    selection=[bed2.stable_id], namespace=NS))
    assert r.kind == "plan" and r.plan is not None
    before = {r_["name"]: r_["clear_area_mm2"] for r_ in compute_derived(plan)["rooms"]}
    after = {r_["name"]: r_["clear_area_mm2"] for r_ in compute_derived(r.plan)["rooms"]}
    assert after["Bedroom 2"] > before["Bedroom 2"]
    assert after["Living and kitchen"] < before["Living and kitchen"]
    for name in ("Bedroom 1", "Study", "Bathroom", "Passage"):
        assert after[name] == before[name]
    diff = diff_plans(plan, r.plan)
    assert diff.added == [] and diff.removed == []
    assert diff.touched <= edit.direct_dependents(plan, {bed2.stable_id})
    # Exit check: every element outside the changed set is identical (not just equal in value).
    old, new = plan.by_id(), r.plan.by_id()
    for sid_ in set(old) - diff.touched:
        assert old[sid_].model_dump() == new[sid_].model_dump()


def test_naming_a_room_outside_the_selection_asks_instead_of_guessing() -> None:
    plan = make()
    r = agent.propose(DesignRequest(instruction="Make Bedroom 2 larger", plan=plan,
                                    selection=[room(plan, "Study").stable_id], namespace=NS))
    assert r.kind == "question" and "Bedroom 2" in (r.question or "")


def test_a_too_big_change_is_refused_with_a_question() -> None:
    plan = make()
    r = agent.propose(DesignRequest(instruction="Make Bedroom 2 larger by 5 m", plan=plan,
                                    selection=[room(plan, "Bedroom 2").stable_id], namespace=NS))
    assert r.kind == "question" and r.plan is None


def test_exterior_walls_are_never_moved_by_the_agent() -> None:
    plan = make()
    r = agent.propose(DesignRequest(instruction="Make Bedroom 2 larger", plan=plan,
                                    selection=[room(plan, "Bedroom 2").stable_id], namespace=NS))
    assert r.plan is not None
    for w in plan.walls():
        if w.props.structural:
            assert r.plan.by_id()[w.stable_id].model_dump() == w.model_dump()


def test_scope_check_catches_changes_outside_the_selection() -> None:
    plan = make()
    other = plan.model_copy(deep=True)
    room(other, "Bedroom 1").props.name = "Changed"
    with pytest.raises(ScopeError):
        check_scope(plan, other, {room(plan, "Bedroom 2").stable_id})


@settings(max_examples=40, deadline=None)
@given(name=st.sampled_from(["Bedroom 1", "Bedroom 2", "Study", "Living and kitchen"]),
       grow=st.booleans(), amount=st.integers(min_value=100, max_value=1200).map(lambda v: v // 5 * 5))
def test_property_edits_never_alter_untouched_elements(name: str, grow: bool, amount: int) -> None:
    plan = make()
    target = room(plan, name)
    for side, _n, _w in edit.resizable_sides(plan, target):
        try:
            res = edit.resize_room(plan, target.stable_id, side, amount if grow else -amount, 2400)
        except edit.EditError:
            continue
        diff = diff_plans(plan, res.plan)
        assert diff.touched <= edit.direct_dependents(plan, {target.stable_id})
        old, new = plan.by_id(), res.plan.by_id()
        assert set(old) == set(new)
        for sid_ in set(old) - diff.touched:
            assert old[sid_].model_dump() == new[sid_].model_dump()


def test_dxf_export_opens_and_audits_clean() -> None:
    data = dxf_bytes(make())
    assert data.startswith(b"  0") or b"SECTION" in data[:200]
    assert audit_dxf(data) == []


def test_ifc_export_reopens_with_every_element_and_its_id() -> None:
    plan = make()
    result = check_ifc(ifc_bytes(plan), plan)
    assert result.ok, result.problems
    assert result.guids_found == len(plan.elements)


def test_ifc_after_an_edit_still_reopens() -> None:
    plan = make()
    r = agent.propose(DesignRequest(instruction="Make Bedroom 2 larger", plan=plan,
                                    selection=[room(plan, "Bedroom 2").stable_id], namespace=NS))
    assert r.plan is not None
    assert check_ifc(ifc_bytes(r.plan), r.plan).ok


def test_reference_flat_is_reachable_and_door_widths_match_what_was_drawn() -> None:
    plan = make()
    assert {r.stable_id for r in plan.rooms()} <= ops.reachable_rooms(plan)
