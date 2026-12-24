import pytest

from backend.modules import design, interior, planchat
from spine_geometry import change
from spine_geometry.dxf_export import dxf_bytes
from tests.test_change import say
from tests.test_design import FLAT, job, ok  # noqa: F401
from tests.test_interior import choose


def flat():
    return design.candidates(1, design.Brief(**{**FLAT, "width_mm": 12192, "depth_mm": 9144}))[1]["plan"]


def test_items_start_with_their_back_to_the_wall():
    p = flat()
    for f in p.furniture():
        r = change.shape(next(r for r in p.rooms() if change.shape(r).contains(change.ops.furniture_shape(f).centroid))).bounds
        a, b, c, d = f.geometry.rect
        gap = {0: b - r[1], 180: r[3] - d, 90: r[2] - c, 270: a - r[0]}
        way = change.front(p, f)
        assert gap[way] <= gap[(way + 180) % 360], f.props.name


@pytest.mark.parametrize("name", ["WC", "Bed, Bedroom 1"])
def test_four_rotations_come_back_and_stay_in_the_room(name):
    p = flat()
    f = next(f for f in p.furniture() if f.props.name == name)
    start, size, seen = change.front(p, f), sorted((f.geometry.rect[2] - f.geometry.rect[0], f.geometry.rect[3] - f.geometry.rect[1])), []
    for _ in range(4):
        p, said = change.apply(p, change.FurnitureMove(do="furniture_move", id=f.stable_id, turn=True))
        g = next(x for x in p.furniture() if x.stable_id == f.stable_id)
        a, b, c, d = g.geometry.rect
        assert "Rotated" in said and sorted((c - a, d - b)) == size
        seen.append(change.front(p, g))
    assert seen == [(start + k) % 360 for k in (90, 180, 270, 360)]
    assert len(dxf_bytes(p)) > 1000


def test_mirroring_the_plan_mirrors_the_front():
    p = flat()
    f = next(f for f in p.furniture() if f.props.name == "Bed, Bedroom 1")
    p, _ = change.apply(p, change.FurnitureMove(do="furniture_move", id=f.stable_id, turn=True))
    at = lambda q: change.front(q, next(x for x in q.furniture() if x.stable_id == f.stable_id))  # noqa: E731
    was = at(p)
    for how, want in (("left_right", -was % 360), ("top_bottom", (180 - was) % 360), ("quarter", (was + 90) % 360)):
        assert at(change.apply(p, change.Turn(do="turn", how=how))[0]) == want


@pytest.mark.parametrize("text,do", [("rotate the wc", "rotate_furniture"), ("turn the bed", "rotate_furniture"), ("rotate the plan", "turn"), ("rotate the flat", "turn")])
def test_chat_knows_an_item_from_the_whole_plan(text, do):
    assert planchat.read_clause(flat(), text, None)["do"] == do


def test_interior_rotate_moves_the_view_and_not_the_price(job):  # noqa: F811
    c, u = job
    ok(c.post(u + "/design/choose", json={**FLAT, "width_mm": 12192, "depth_mm": 9144, "key": "asked"}))
    assert "Rotated" in say(c, u, "rotate the wc", version=1)["said"]
    ok(c.post(u + "/design/to-boq", json={"version": 1, "accept_issues": True}))
    s = ok(c.get(u + "/interior"))
    first = {}
    for p in s["products"]:
        first.setdefault(p["slot"], p["id"])
    pairs = [("Bathroom 1", x) for x in ("wc", "basin", "mirror", "shower", "geyser", "exhaust")] + [("Bedroom 1", x) for x in ("wardrobe", "ac")] + [("Kitchen", x) for x in ("cabinet", "sink", "hob", "chimney")]
    for room, slot in pairs:
        s = choose(c, u, s, room, slot, product=first[slot])
    lines, ids = s["lines"], {r["name"]: r["id"] for r in s["rooms"]}
    spot = lambda q, room, slot: next(r for r in q["rooms"] if r["name"] == room)["spots"][slot]  # noqa: E731
    for room, slot in pairs:
        was = spot(s, room, slot)
        s = ok(c.post(u + "/interior/rotate", json={"version": 1, "room": ids[room], "slot": slot}))
        now = spot(s, room, slot)
        assert now and now["n"] != was["n"], (room, slot)
    assert s["lines"] == lines
    assert spot(s, "Kitchen", "sink")["n"] == spot(s, "Kitchen", "hob")["n"] == spot(s, "Kitchen", "counter")["n"]
    assert spot(s, "Bathroom 1", "mirror") == spot(s, "Bathroom 1", "basin")
    was = spot(s, "Bathroom 1", "wc")
    s = choose(c, u, s, "Bathroom 1", "wc", product=[p["id"] for p in s["products"] if p["slot"] == "wc"][1])
    assert spot(s, "Bathroom 1", "wc") == was  # another product keeps the direction
    for slot in ("fan", "floor"):
        assert c.post(u + "/interior/rotate", json={"version": 1, "room": ids["Bedroom 1"], "slot": slot}).status_code == 400
    assert c.post(u + "/interior/rotate", json={"version": 9, "room": ids["Bedroom 1"], "slot": "ac"}).status_code == 409
