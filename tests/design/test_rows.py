"""Layouts for one to four bedrooms: each one drawn passes the configured rules, or a question is asked."""

import itertools
import uuid

import pytest
from spine_rules.engine import run_rules
from spine_rules.loader import DATA_DIR, load_named

from spine_agents.design import DesignRequest, RuleDesignAgent, footprint_mm

RULES = load_named("in-mh-2020", DATA_DIR)


def draw(text):
    return RuleDesignAgent().propose(DesignRequest(instruction=text, namespace=uuid.UUID(int=9)))


@pytest.mark.parametrize("beds,kitchen", itertools.product((1, 2, 3, 4), ("open", "separate")))
def test_every_row_layout_that_is_drawn_passes_every_configured_rule(beds, kitchen):
    drawn = 0
    for baths, w, d in itertools.product((1, 2, 3), (7, 8.4, 9.2, 11, 13, 16), (7, 7.6, 9, 12)):
        res = draw(f"{beds} bedroom flat, {kitchen} kitchen, {baths} bathrooms, {w} by {d} m")
        if res.plan is None:
            assert res.question.endswith("?")
            continue
        if "rows-flat" not in res.evidence[1]:
            continue
        drawn += 1
        issues, _ = run_rules(res.plan, RULES)
        assert not issues, (baths, w, d, [i.message for i in issues])
        kinds = [r.props.room_kind for r in res.plan.rooms()]
        assert kinds.count("bedroom") == beds and kinds.count("bathroom") == baths
        assert ("kitchen" in kinds) == (kitchen == "separate")
        assert res.plan.meta["footprint_mm"] == [round(w * 1000), round(d * 1000)]
    assert drawn >= 5


def test_what_was_not_said_is_said_back():
    res = draw("3 BHK flat, 40 x 30 ft")
    assert res.plan and "did not mention a kitchen" in res.summary and "how many bathrooms" in res.summary


def test_too_small_says_what_would_fit():
    res = draw("four-bedroom flat with a separate kitchen, 7 by 7 m")
    assert res.kind == "question" and "at least" in res.question


@pytest.mark.parametrize("text,size", [
    ("9 by 8.6 m", (9000, 8600)), ("30 x 40 ft", (9144, 12192)), ("30' x 40'", (9144, 12192)),
    ("9m x 8m", (9000, 8000)), ("30 feet by 12 m", (9144, 12000)), ("30 x 40", None), ("9 by 8 months", None)])
def test_a_size_needs_a_unit(text, size):
    assert footprint_mm(text) == size


def test_later_edits_work_on_these_layouts():
    first = draw("3 bedroom flat with a separate kitchen, 12 by 9 m").plan
    bed = next(r for r in first.rooms() if r.props.name == "Bedroom 1")
    res = RuleDesignAgent().propose(DesignRequest(
        instruction="Make Bedroom 1 smaller by 300 mm", plan=first, selection=[bed.stable_id],
        namespace=uuid.UUID(int=9)))
    assert res.kind == "plan", res.question
