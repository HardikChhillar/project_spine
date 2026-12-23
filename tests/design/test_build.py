"""Tracing to plan: joins, rooms, openings, and every problem a person must fix."""

import uuid

import pytest

from spine_geometry.build import Trace, TracedOpening, TracedRoom, TracedWall, TraceError, build_plan
from spine_geometry.schema import PlanSettings, SourcedInt

S = {"value": 1, "source": "test"}
SETTINGS = PlanSettings(**{k: SourcedInt(value=v, source="test") for k, v in {
    "wall_height_mm": 2750, "exterior_thickness_mm": 230, "partition_thickness_mm": 115,
    "clear_deduction_mm": 170}.items()})
H = {"wall_height": 2750, "door_height": 2100, "window_sill": 900, "window_height": 1200}


def w(x1, y1, x2, y2, t=230):
    return TracedWall(p1=(x1, y1), p2=(x2, y2), thickness=t)


# Ends stop short of the corners and lines are a little off, as they are when read from a picture.
WALLS = [w(120, 0, 7900, 6), w(8000, 90, 8006, 5880), w(110, 6000, 7890, 6000), w(0, 120, 0, 5900),
         w(4000, 110, 4000, 5890, 115)]
ROOMS = [TracedRoom(at=(1000, 1000), name="Hall", room_kind="living"),
         TracedRoom(at=(6000, 1000), name="Bed", room_kind="bedroom")]
DOORS = [TracedOpening(kind="door", at=(1500, 20), width=1000), TracedOpening(kind="door", at=(3990, 3000), width=800)]


def build(walls=WALLS, rooms=ROOMS, openings=DOORS):
    return build_plan(uuid.UUID(int=1), "t", Trace(walls=walls, rooms=rooms, openings=openings, **H), SETTINGS, {})


def problems(**kw):
    with pytest.raises(TraceError) as e:
        build(**kw)
    return [p.message for p in e.value.problems]


def test_loose_ends_are_joined_and_rooms_found():
    p = build()
    assert len(p.walls()) == 5 and len(p.rooms()) == 2 and len(p.slabs()) == 1
    assert sorted(x.props.wall_type for x in p.walls()) == ["exterior"] * 4 + ["partition"]
    assert p.meta["footprint_mm"][0] == pytest.approx(8233, abs=5)
    assert min(min(x.geometry.p1) for x in p.walls()) == 115  # the origin is the outside corner
    kinds = {d.props.door_kind: d for d in p.doors()}
    assert set(kinds) == {"main_entrance", "internal"}


def test_the_same_trace_gives_the_same_ids():
    assert [e.stable_id for e in build().elements] == [e.stable_id for e in build().elements]


def test_an_l_shape_is_a_polygon_and_gets_no_rectangular_slab():
    walls = [w(0, 0, 8000, 0), w(8000, 0, 8000, 3000), w(8000, 3000, 4000, 3000), w(4000, 3000, 4000, 6000),
             w(4000, 6000, 0, 6000), w(0, 6000, 0, 0)]
    p = build(walls=walls, rooms=[ROOMS[0]], openings=DOORS[:1])
    assert p.rooms()[0].geometry.polygon and not p.slabs() and all(x.props.structural for x in p.walls())


def test_a_thick_inside_wall_is_structural_until_an_engineer_says_otherwise():
    p = build(walls=[*WALLS[:4], w(4000, 110, 4000, 5890, 230)])
    inside = next(x for x in p.walls() if x.props.wall_type == "partition")
    assert inside.props.structural


@pytest.mark.parametrize("change,words", [
    ({"rooms": ROOMS[:1]}, "no name yet"),
    ({"rooms": [*ROOMS, TracedRoom(at=(2000, 2000), name="Kitchen", room_kind="kitchen")]}, "two names"),
    ({"openings": DOORS[1:]}, "No door leads outside"),
    ({"openings": [*DOORS, TracedOpening(kind="window", at=(2000, 3000), width=900)]}, "not on a wall"),
    ({"openings": [*DOORS, TracedOpening(kind="window", at=(1900, 0), width=900)]}, "overlaps another"),
    ({"walls": [*WALLS, w(1000, 1000, 2500, 2500)]}, "slanted"),
    ({"walls": WALLS[:3]}, "do not close"),
])
def test_each_gap_is_said_plainly(change, words):
    assert any(words in m for m in problems(**change)), problems(**change)
