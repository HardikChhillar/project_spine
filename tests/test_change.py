import uuid

import pytest
from pydantic import TypeAdapter

from backend.modules import design, planchat
from spine_geometry import change, ops
from spine_geometry import move as m
from spine_geometry.edit import EditError
from tests.test_design import FLAT, PUNE, job, ok  # noqa: F401

OP = TypeAdapter(change.AnyOp)


@pytest.fixture
def flat():
    return design.candidates(1, design.Brief(bhk=2, width_mm=9144, depth_mm=12192, baths=2))[1]["plan"]


def room(p, name):
    return next(r for r in p.rooms() if r.props.name == name)


def do(p, **o):
    q, said = change.apply(p, OP.validate_python(o))
    assert change._flaws(q) == 0
    return q, said


def size(p, name):
    return m.handles(p)["rooms"][str(room(p, name).stable_id)]


def doors_of(p, name):
    return planchat._beside(p, room(p, name), "door")


# ---------------------------------------------------------------- editing
def test_exact_room_size(flat):
    q, _ = do(flat, do="room_size", room=room(flat, "Bedroom 1").stable_id, x=4000, y=4800)
    assert size(q, "Bedroom 1") == [4000, 4800] and m.outside(q) == m.outside(flat)
    q, _ = do(flat, do="room_size", room=room(flat, "Bedroom 1").stable_id, x=9000)  # needs the outside wall
    assert size(q, "Bedroom 1")[0] == 9000 and m.outside(q)[2] > m.outside(flat)[2]
    with pytest.raises(EditError):
        do(flat, do="room_size", room=room(flat, "Kitchen").stable_id, x=19000)


def test_wall_divides_and_removing_it_joins_again(flat):
    x0, y0, x1, y1 = room(flat, "Living room").geometry.rect
    y = y0 + 1600
    q, said = do(flat, do="wall_add", x1=x0 + 100, y1=y + 40, x2=x1 - 100, y2=y - 40, name="Pooja room")  # drawn a little crooked and short
    assert room(q, "Pooja room").geometry.rect and len(q.rooms()) == len(flat.rooms()) + 1 and "with a door" in said
    assert change.shape(room(q, "Pooja room")).area + change.shape(room(q, "Living room")).area == pytest.approx(change.shape(room(flat, "Living room")).area)
    w = next(w for w in q.walls() if w.stable_id not in flat.by_id())
    back, _ = do(q, do="wall_remove", x=(w.geometry.p1[0] + w.geometry.p2[0]) // 2 + 400, y=w.geometry.p1[1])
    assert len(back.rooms()) == len(flat.rooms()) and len(back.walls()) == len(flat.walls()) and len(back.doors()) == len(flat.doors())
    with pytest.raises(EditError, match="outside wall"):
        do(flat, do="wall_remove", x=3000, y=115)


def test_short_wall_inside_a_room_can_be_added_moved_and_removed(flat):
    q, said = do(flat, do="wall_add", x1=1500, y1=3000, x2=2700, y2=3000)
    w = next(w for w in q.walls() if w.stable_id not in flat.by_id())
    assert "does not divide" in said and len(q.rooms()) == len(flat.rooms())
    q, _ = do(q, do="move", wall=w.stable_id, by=250)
    assert abs(q.by_id()[w.stable_id].geometry.p1[1] - 3000) == 250
    assert do(q, do="wall_remove", x=2000, y=q.by_id()[w.stable_id].geometry.p1[1])[0].walls() == flat.walls()


def test_open_kitchen_by_joining_keeps_everything_else(flat):
    q, _ = do(flat, **planchat.to_ops(flat, {"do": "join", "room": "Living room", "room2": "Kitchen"})[0])
    r = room(q, "Living and kitchen")
    assert r.props.room_kind == "living_kitchen" and r.geometry.polygon and len(q.rooms()) == len(flat.rooms()) - 1
    assert len(q.windows()) == len(flat.windows()) and len(q.doors()) == len(flat.doors()) - 1
    assert design.check(q, {"ruleset": "in-mh-2020", "rules_note": ""})["issues"] == []


def test_slanted_corner_and_slanted_wall_move(flat):
    x0, y0, x1, y1 = m.outside(flat)
    q, _ = do(flat, do="corner", x=x1 - 115, y=y1 - 115, dx=600, dy=0)
    w = next(w for w in q.walls() if m._axis(w) is None)
    assert room(q, "Bathroom 2").geometry.polygon and ops.wall_unit(w)[0] != 0
    a = change.shape(room(q, "Bathroom 2")).area
    for by in (300, -300):
        r, _ = do(q, do="move", wall=w.stable_id, by=by)
        assert change.shape(room(r, "Bathroom 2")).area != a and m._axis(r.by_id()[w.stable_id]) is None
    assert design.show_plan(q, {"ruleset": "in-mh-2020", "rules_note": ""}, {**design.boq.EMPTY})["handles"]["loose"]
    assert design.dxf_bytes(q)


def test_openings_slide_resize_turn_add_and_remove(flat):
    win, host, _ = max(planchat._beside(flat, room(flat, "Kitchen"), "window"), key=lambda x: x[0].geometry.width)
    q, _ = do(flat, do="slide", id=win.stable_id, by=9000)  # stops at the last free place, never on another wall
    moved = q.by_id()[win.stable_id]
    assert moved.geometry.offset != win.geometry.offset and change._sides(q, host, moved.geometry.offset, moved.geometry.width)
    q, _ = do(flat, do="opening_set", id=win.stable_id, width=900, height=1000, sill=1000)
    assert (q.by_id()[win.stable_id].geometry.width, q.by_id()[win.stable_id].props.sill) == (900, 1000)
    with pytest.raises(EditError):
        do(flat, do="opening_set", id=win.stable_id, width=6000)
    d = flat.doors()[1]
    q, _ = do(flat, do="opening_set", id=d.stable_id, hinge=True, swing=True)
    assert q.by_id()[d.stable_id].geometry.hinge != d.geometry.hinge and q.by_id()[d.stable_id].geometry.swing == -d.geometry.swing
    inside = next(w for w in flat.walls() if w.props.wall_type == "partition")
    with pytest.raises(EditError, match="outside wall"):
        do(flat, do="opening_add", what="window", wall=inside.stable_id, offset=1000, width=600)
    q, _ = do(flat, do="remove", id=win.stable_id)
    assert len(q.windows()) == len(flat.windows()) - 1


def test_attached_bathroom_balcony_and_furniture(flat):
    q, said = do(flat, **planchat.to_ops(flat, {"do": "attach", "room": None, "room2": None})[0])
    assert "attached to Bedroom 1" in said and len(doors_of(q, "Bathroom 1")) == 1
    b, _ = do(flat, **planchat.to_ops(flat, {"do": "balcony", "room": "Bedroom 1"})[0])
    r = room(b, "Balcony")
    assert r.props.room_kind == "balcony" and len(doors_of(b, "Balcony")) == 1 and len([w for w in b.walls() if w.props.height == 1050]) == 3
    assert design.facts(b) == design.facts(flat)  # the flat itself did not grow
    rows = [x for x in design.measured(b)[0] if x["description"].startswith("Balcony,")]
    assert {x["activity_id"] for x in rows} == {"ACT-210", "ACT-051", "ACT-052", "ACT-053"} and next(x for x in rows if x["activity_id"] == "ACT-052")["height"] == 1.05
    gone, _ = do(b, do="remove", id=r.stable_id)
    assert (len(gone.walls()), len(gone.rooms()), len(gone.doors())) == (len(flat.walls()), len(flat.rooms()), len(flat.doors()))
    f, _ = do(flat, **planchat.to_ops(flat, {"do": "furniture", "what": "Sofa", "room": "Living room"})[0])
    s = next(x for x in f.furniture() if x.props.name == "Sofa")
    t, _ = do(f, do="furniture_move", id=s.stable_id, turn=True, dx=200)
    a, z = s.geometry.rect, t.by_id()[s.stable_id].geometry.rect
    assert (z[2] - z[0], z[3] - z[1]) == (a[3] - a[1], a[2] - a[0])


def test_new_doors_swing_clear_of_furniture(flat):
    q, _ = do(flat, **planchat.to_ops(flat, {"do": "attach", "room": None, "room2": "Bedroom 1"})[0])
    assert design.check(q, {"ruleset": "in-mh-2020", "rules_note": ""})["issues"] == []
    assert len({d.props.label for d in q.doors()}) == len(q.doors())


def test_whole_plan_turns_and_swap(flat):
    area = lambda p: sorted(round(change.shape(r).area / 1e4) for r in p.rooms())
    for how, times in (("left_right", 2), ("top_bottom", 2), ("quarter", 4)):
        q = flat
        for _ in range(times):
            q, _ = do(q, do="turn", how=how)
            assert area(q) == area(flat)
        assert {str(r.stable_id): m.corners(r)[0] for r in q.rooms()}.keys() == {str(r.stable_id): 0 for r in flat.rooms()}.keys()
        assert sorted(map(str, m.handles(q)["rooms"].values())) == sorted(map(str, m.handles(flat)["rooms"].values()))
        assert [d.geometry for d in q.doors()] == [d.geometry for d in flat.doors()]
    q, _ = do(flat, do="swap", a=room(flat, "Kitchen").stable_id, b=room(flat, "Bedroom 2").stable_id)
    assert change.shape(room(q, "Kitchen")).equals(change.shape(room(flat, "Bedroom 2")))


# ---------------------------------------------------------------- chat
@pytest.mark.parametrize("text,want", [
    ("make hall bigger", [("larger", "Living room")]), ("bedroom 2 ko chota karo", [("larger", "Bedroom 2")]), ("बेडरूम 1 को बड़ा करो", [("larger", "Bedroom 1")]), ("bedroom 1 feels too small", [("larger", "Bedroom 1")]),
    ("make bedroom 1 12 x 12 ft", [("size", "Bedroom 1")]), ("increase width of bedroom 2 by 1 ft", [("larger", "Bedroom 2")]), ("bedroom 1 width 14 ft", [("size", "Bedroom 1")]), ("make it 3 bhk", [("bhk", None)]), ("open kitchen", [("kitchen", None)]),
    ("make the flat 35 x 40 ft", [("flat_size", None)]), ("make the kitchen window wider", [("window_size", "Kitchen")]), ("move the kitchen window left by 300 mm", [("move_window", "Kitchen")]), ("add a door between living room and kitchen", [("add_door", "Living room")]),
    ("divide the living room to make a pooja room", [("divide", "Living room")]), ("rename bedroom 2 to kids room", [("rename", "Bedroom 2")]), ("add a sofa in the hall", [("furniture", "Living room")]), ("remove one bathroom", [("baths", None)]),
    ("make bedroom 1 bigger and add a balcony", [("larger", "Bedroom 1"), ("balcony", None)]), ("make bedroom 2 bigger and add a window in it", [("larger", "Bedroom 2"), ("add_window", "Bedroom 2")]), ("masala smell comes to the hall", None)])
def test_common_wording_needs_no_ai(flat, text, want):
    got = planchat.read(flat, design.plain(text), design.footprint_mm)
    assert (got and [(a["do"], a.get("room")) for a in got]) == want


def say(c, u, text, steps=(), version=0, brief=None):
    return ok(c.post(u + "/design/chat", json={"version": version, "steps": list(steps), "text": text, "brief": brief or {}}))


def test_chat_creates_the_first_plan_then_changes_it(job, monkeypatch):  # noqa: F811
    c, u = job
    ok(c.put(u + "/place", json=PUNE))
    monkeypatch.setattr(design.localai, "fill", lambda *a, **k: {})
    r = say(c, u, "I need a flat with a balcony")
    assert r["steps"] == [] and "How many bedrooms" in r["said"]
    r = say(c, u, "2 bhk", brief=r["brief"])  # the balcony is remembered; the rest is assumed and said
    assert "I assumed a size of 30'0\" x 35'0\", 2 bathrooms, a separate kitchen" in r["said"] and any(x["room_kind"] == "balcony" for x in r["plan"]["derived"]["rooms"])
    steps = r["steps"]
    r = say(c, u, "make hall bigger and attach a bathroom to bedroom 1", steps)
    assert "Enlarged Living room" in r["said"] and "is now attached to Bedroom 1" in r["said"] and not r["ai"]
    steps += r["steps"]
    assert ok(c.get(u + "/design"))["version"] is None
    v = ok(c.post(u + "/design/change", json={"version": 0, "steps": steps, "save": True}))
    assert v["version"] == 1 and v["plan"] == r["plan"] and "Laid out 2 BHK" in v["versions"][0]["label"]
    assert "priced part" in say(c, u, "how much will it cost?", version=1)["said"]
    r = say(c, u, "make it 3 bhk, 40 x 32 ft", version=1)
    assert r["steps"] and "3 BHK" in r["said"]
    ok(c.post(u + "/design/to-boq", json={"version": 1, "accept_issues": True}))


def test_ai_stays_inside_the_list_and_can_be_off(job, monkeypatch):  # noqa: F811
    c, u = job
    ok(c.post(u + "/design/choose", json={**FLAT, "depth_mm": 12192, "key": "asked"}))
    monkeypatch.setattr(design.localai, "fill", lambda *a, **k: {"actions": [{"do": "room_larger", "room": "Kitchen", "room2": "NONE", "name": ""}, {"do": "rm -rf", "room": "x"}, {"do": "add_door", "room": "Garage", "room2": "NONE", "name": ""}]})
    r = say(c, u, "our cook has no space", version=1)
    assert r["ai"] and "Enlarged Kitchen" in r["said"] and "Which two rooms" in r["said"] and len(r["steps"][0]) == 1
    assert ok(c.get(u + "/design"))["version"] == 1

    def down(*a, **k):
        raise design.HTTPException(503, "Open Ollama")
    monkeypatch.setattr(design.localai, "fill", down)
    assert "Open Ollama" in say(c, u, "something unusual please", version=1)["said"]
    assert "more floors" in say(c, u, "add 3 floors", version=1)["said"]


def test_rupees_use_indian_grouping():
    assert [design.rupees(n) for n in (950, 8522.4, 852271, 12345678)] == ["950", "8,522", "8,52,271", "1,23,45,678"]


def test_change_route_limits(job, people):  # noqa: F811
    c, u = job
    ok(c.post(u + "/design/choose", json={**FLAT, "key": "asked"}))
    turn = [{"do": "turn", "how": "quarter"}]
    assert c.post(u + "/design/change", json={"version": 1, "steps": [[]]}).status_code == 422
    assert c.post(u + "/design/change", json={"version": 1, "steps": [[{"do": "explode"}]]}).status_code == 422
    assert c.post(u + "/design/change", json={"version": 1, "steps": [[{"do": "remove", "id": str(uuid.uuid4())}]]}).status_code == 400
    assert people["viewer"].post(u + "/design/change", json={"version": 1, "steps": [turn]}).status_code == 403
    assert people["viewer"].post(u + "/design/chat", json={"version": 1, "text": "open kitchen"}).status_code == 403
    r = ok(c.post(u + "/design/change", json={"version": 1, "steps": [turn], "save": True}))
    assert r["version"] == 2 and r["versions"][0]["label"].startswith("Turned the plan")
    assert c.get(u + "/design/2/plan.ifc").content.startswith(b"ISO-10303-21")
