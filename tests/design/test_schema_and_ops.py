"""Schema validation and basic measurements on a hand-built one-room plan."""

from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from spine_geometry import ops
from spine_geometry.derived import compute_derived
from spine_geometry.diff import diff_plans
from spine_geometry.schema import (
    Door,
    DoorGeometry,
    DoorProps,
    Level,
    Plan,
    PlanSettings,
    Room,
    RoomGeometry,
    RoomProps,
    SourcedInt,
    Wall,
    WallGeometry,
    WallProps,
)

NS = uuid.UUID("11111111-1111-1111-1111-111111111111")


def sid(k: str) -> uuid.UUID:
    return uuid.uuid5(NS, k)


def settings() -> PlanSettings:
    def s(v: int) -> SourcedInt:
        return SourcedInt(value=v, source="test setting", status="Unverified")

    return PlanSettings(wall_height_mm=s(2700), exterior_thickness_mm=s(230),
                        partition_thickness_mm=s(115), clear_deduction_mm=s(170))


def box_plan(with_door: bool = True) -> Plan:
    """A 4000 x 3000 mm room whose walls have their centre lines on the room rectangle."""
    pts = [((0, 0), (4000, 0)), ((4000, 0), (4000, 3000)), ((0, 3000), (4000, 3000)), ((0, 0), (0, 3000))]
    els: list[object] = [
        Wall(stable_id=sid(f"w{i}"), geometry=WallGeometry(p1=a, p2=b, thickness=230),
             props=WallProps(wall_type="exterior", structural=True, height=2700))
        for i, (a, b) in enumerate(pts)
    ]
    els.append(Room(stable_id=sid("r"), geometry=RoomGeometry(rect=(0, 0, 4000, 3000)),
                    props=RoomProps(name="Hall", room_kind="living", habitable=True)))
    if with_door:
        els.append(Door(stable_id=sid("d"),
                        geometry=DoorGeometry(wall_stable_id=sid("w0"), offset=1000, width=900,
                                              hinge="start", swing=1),
                        props=DoorProps(door_kind="main_entrance", height=2100, label="D1")))
    return Plan(levels=[Level(id="L0", name="Ground", elevation_mm=0)], settings=settings(),
                elements=els)  # type: ignore[arg-type]


def test_clear_area_is_width_minus_deduction_times_depth_minus_deduction() -> None:
    plan = box_plan()
    room = plan.rooms()[0]
    assert ops.room_clear_area_mm2(room, 170) == (4000 - 170) * (3000 - 170)


def test_round_trip_through_json_keeps_everything() -> None:
    plan = box_plan()
    assert Plan.from_json(plan.to_json()) == plan


def test_duplicate_stable_ids_are_refused() -> None:
    plan = box_plan(with_door=False)
    data = plan.model_dump(mode="json")
    data["elements"].append(data["elements"][0])
    with pytest.raises(ValidationError):
        Plan.model_validate(data)


def test_door_must_sit_on_an_existing_wall() -> None:
    data = box_plan().model_dump(mode="json")
    for e in data["elements"]:
        if e["kind"] == "door":
            e["geometry"]["wall_stable_id"] = str(sid("nope"))
    with pytest.raises(ValidationError):
        Plan.model_validate(data)


def test_door_must_fit_inside_its_wall() -> None:
    data = box_plan().model_dump(mode="json")
    for e in data["elements"]:
        if e["kind"] == "door":
            e["geometry"]["offset"] = 3900
    with pytest.raises(ValidationError):
        Plan.model_validate(data)


def test_room_needs_exactly_one_shape() -> None:
    with pytest.raises(ValidationError):
        RoomGeometry(rect=(0, 0, 10, 10), polygon=[(0, 0), (1, 0), (1, 1)])
    with pytest.raises(ValidationError):
        RoomGeometry()


def test_walls_are_cut_at_the_door() -> None:
    plan = box_plan()
    pieces = ops.wall_pieces(plan, plan.by_id()[sid("w0")])  # type: ignore[arg-type]
    covered = sum(p.t1 - p.t0 for p in pieces if p.z0 == 0 and p.z1 > 2100)
    assert covered == pytest.approx(4000 - 900, abs=1)  # the wall minus the door opening


def test_door_swing_stays_a_quarter_circle_of_the_door_width() -> None:
    plan = box_plan()
    door = plan.doors()[0]
    sw = ops.door_swing(plan.by_id()[door.geometry.wall_stable_id], door)  # type: ignore[arg-type]
    hx, hy = sw.hinge
    for x, y in sw.arc:
        assert ((x - hx) ** 2 + (y - hy) ** 2) ** 0.5 == pytest.approx(900, abs=1)


def test_derived_totals_come_from_the_same_numbers() -> None:
    d = compute_derived(box_plan())
    room = d["rooms"][0]
    assert room["clear_area_mm2"] == (4000 - 170) * (3000 - 170)
    assert d["bbox"]


def test_diff_reports_only_what_changed() -> None:
    a = box_plan()
    b = a.model_copy(deep=True)
    b.rooms()[0].props.name = "Renamed"
    d = diff_plans(a, b)
    assert d.touched == {sid("r")} and d.added == [] and d.removed == []
