"""Reading labelled plans, learning from them, and drawing new layouts. The label files here are made up."""
import random
import uuid

import pytest
from PIL import Image

from backend.modules import design
from planbook import learn, make, read, shape
from spine_geometry import ops
from spine_geometry.build import TraceError, skeleton
from spine_rules.engine import run_rules

NS = uuid.uuid4()
SIZE = 1000  # one pixel is 10 mm: a door is 80 pixels, a bed 205


def line(c, x0, y0, x1, y1):
    return f"{c} {(x0 + x1) / 2 / SIZE} {(y0 + y1) / 2 / SIZE} {(x1 - x0) / SIZE} {(y1 - y0) / SIZE}\n"


WALLS = [(100, 100, 900, 120), (100, 680, 900, 700), (100, 100, 120, 700), (880, 100, 900, 700), (495, 120, 505, 300), (495, 380, 505, 680), (120, 395, 300, 405), (380, 395, 495, 405)]
DOORS = [(495, 300, 505, 380), (300, 395, 380, 405), (600, 680, 680, 700)]
ROOMS = [(0, 120, 120, 495, 395), (1, 120, 405, 495, 680), (3, 505, 120, 880, 680)]


@pytest.fixture
def folder(tmp_path):
    def put(n, walls=WALLS, doors=DOORS, rooms=ROOMS, bed=True):
        for d in ("images", "labels/structure", "labels/rooms", "labels/furniture"):
            (tmp_path / d).mkdir(parents=True, exist_ok=True)
        Image.new("L", (SIZE, SIZE), 255).save(tmp_path / "images" / f"floorplan_{n}.png")
        f = f"floorplan_{n}.txt"
        (tmp_path / "labels/structure" / f).write_text("".join(line(0, *w) for w in walls) + "".join(line(1, *d) for d in doors) + line(2, 200, 100, 380, 120))
        (tmp_path / "labels/rooms" / f).write_text("".join(line(*r) for r in rooms))
        (tmp_path / "labels/furniture" / f).write_text(line(0, 130, 130, 335, 290) if bed else "")
        (tmp_path / "data.yaml").write_text("nc: 2\nnames: ['bed', 'sofa']\n")
        return read.load(tmp_path, n, read.names(tmp_path))
    put.path = tmp_path
    return put


def kinds(plan):
    return sorted(r.props.room_kind for r in plan.rooms())


def test_drawing_becomes_a_plan_with_the_right_size(folder):
    s = folder(1)
    assert s.mm == pytest.approx(10, rel=.01) and s.scale_from == "doors and beds"
    plan, notes = read.to_plan(s, NS)
    assert kinds(plan) == ["bathroom", "bedroom", "living"] and notes == []
    assert plan.meta["footprint_mm"] == [pytest.approx(8000, abs=60), pytest.approx(6000, abs=60)]
    assert len(plan.doors()) == 3 and len(plan.windows()) == 1 and len(ops.reachable_rooms(plan)) == 3
    assert [d.props.door_kind for d in plan.doors()].count("main_entrance") == 1


def test_what_was_assumed_is_said(folder):
    plan, notes = read.to_plan(folder(2, walls=[], doors=[]), NS)
    text = " ".join(notes)
    assert kinds(plan) == ["bathroom", "bedroom", "living"] and len(ops.reachable_rooms(plan)) == 3
    assert "Walls assumed" in text and "Front door assumed" in text and "inside doors assumed" in text
    with pytest.raises(TraceError):
        read.to_plan(folder(3, walls=[], doors=[], rooms=[]), NS)


def test_open_kitchen_is_one_space(folder):
    rooms = [*ROOMS[:2], (3, 505, 120, 880, 400), (2, 505, 400, 880, 680)]
    plan, notes = read.to_plan(folder(4, rooms=rooms), NS)
    assert kinds(plan) == ["bathroom", "bedroom", "living_kitchen"] and "one space" in notes[0]


def test_a_long_wall_is_cut_where_the_room_changes():
    sk = skeleton(shape.walls([(0, 0, 4000, 3000), (4000, 0, 8000, 3000)]))
    outside = [p for p in shape.sides(sk) if p.exterior]
    assert all(len(p.rooms) == 1 for p in outside) and len(outside) == 6
    openings = []
    assert shape.light(sk, ["bedroom", "bedroom"], openings) == (2, [])


def test_learning_tells_a_real_plan_from_a_mixed_up_one(folder):
    known = []
    for n in range(12):
        s = folder(10 + n, rooms=[(k, x0, y0, x1, y1) for k, x0, y0, x1, y1 in ROOMS])
        known.append((learn.facts(read.to_plan(s, NS)[0]), learn.furniture(s)))
    m = learn.train(known)
    f = known[0][0]
    assert {r["kind"]: r["steps"] for r in f["rooms"]} == {"living": 0, "bedroom": 1, "bathroom": 2}
    assert learn.door_share(m, "bedroom", "living") > .8 and learn.door_share(m, "bathroom", "living") < .2
    assert learn.judge(m, f) > learn.judge(m, learn.shuffled(f, random.Random(1)))


SHAPES = [(1, 1, "separate", 7000, 8000), (2, 2, "separate", 9144, 12192), (3, 2, "separate", 12192, 9754), (2, 2, "open", 6500, 15000)]


@pytest.mark.parametrize("bhk,baths,kitchen,w,d", SHAPES)
def test_learned_layouts_are_whole_and_pass(bhk, baths, kitchen, w, d):
    got = design.learned(1, design.Brief(bhk=bhk, baths=baths, kitchen=kitchen, width_mm=w, depth_mm=d))
    assert [o["key"] for o in got] == ["learned1", "learned2"]
    for o in got:
        p = o["plan"]
        k = kinds(p)
        assert k.count("bedroom") == bhk and k.count("bathroom") == baths and ("living_kitchen" in k) == (kitchen == "open")
        assert p.meta["footprint_mm"] == [w, d] and len(ops.reachable_rooms(p)) == len(p.rooms())
        assert not [i for i in run_rules(p, design.load_named("in-mh-2020"))[0] if i.severity == "error"]


def test_switching_it_off(monkeypatch):
    monkeypatch.setenv("SPINE_PLANBOOK", "off")
    make.model.cache_clear()
    try:
        assert design.learned(1, design.Brief(bhk=2, baths=2, width_mm=9144, depth_mm=12192)) == []
    finally:
        make.model.cache_clear()


def test_a_learned_layout_can_be_chosen(people):
    c = people["owner"]
    u = f"/api/projects/{c.post('/api/projects', json={'name': 'Flat'}).json()['id']}/design"
    body = {"bhk": 2, "baths": 2, "kitchen": "separate", "width_mm": 9144, "depth_mm": 12192}
    opts = c.post(u + "/options", json=body).json()["options"]
    assert [o["key"] for o in opts if o["learned"]] == ["learned1", "learned2"]
    r = c.post(u + "/choose", json={**body, "key": "learned1"})
    assert r.status_code == 200 and len(r.json()["plan"]["derived"]["rooms"]) == len(next(o for o in opts if o["key"] == "learned1")["derived"]["rooms"])
    assert c.post(u + "/to-boq", json={"version": 1, "accept_issues": True}).status_code == 200


def test_chat_uses_a_learned_layout_when_nothing_else_fits():
    steps, said, _ = design.first_plan(1, "2 bhk, 6.5 x 15 m, 2 bathrooms, separate kitchen", {})
    fixed = [o["key"] for o in design.candidates(1, design.Brief(bhk=2, baths=2, width_mm=6500, depth_mm=15000))[1:]]
    assert steps and (steps[0][0]["key"] == "asked") == ("asked" in fixed), said


def test_a_resplan_home_becomes_facts():
    """A made-up plan in the shape of the ResPlan file: 10 units are 1 m. One bath opens to the bedroom, one to the passage."""
    from shapely.geometry import MultiPolygon, box
    from planbook import resplan
    b = lambda *r: box(*[v * 10 for v in r])  # noqa: E731
    many = lambda *g: MultiPolygon(list(g))  # noqa: E731
    plan = {"id": 1, "area": 80.0, "wall_depth": 2.0, "land": many(b(0, 0, 10, 8)), "living": b(.2, .2, 5, 5).union(b(5, 2.2, 9.8, 3.4)), "bedroom": many(b(5.2, 3.6, 9.8, 7.8)), "bathroom": many(b(3, 5.2, 5, 7.8), b(7.5, .2, 9.8, 2)),
            "kitchen": b(.2, 5.2, 2.8, 7.8), "storage": many(), "door": many(b(5, 6, 5.2, 6.8), b(8, 2, 8.8, 2.2), b(6, 3.4, 6.9, 3.6), b(1, 5, 1.9, 5.2)), "window": many(b(9.8, 5, 10, 6)), "front_door": b(1, 0, 2, .2)}
    f = resplan.facts(plan)
    kind = [r["kind"] for r in f["rooms"]]
    assert sorted(kind) == ["bathroom", "bathroom", "bedroom", "kitchen", "living", "passage"] and f["rooms"][kind.index("bedroom")]["light"]
    assert resplan.habits([f] * 50)["2"] == {"homes": 50, "attached": 1.0, "attached_and_common": 1.0}
    assert resplan.facts({**plan, "front_door": None}) is None


def test_a_data_file_cannot_run_code(tmp_path):
    import io
    import os
    import pickle
    from planbook import resplan

    class Bad:
        def __reduce__(self):
            return os.system, ("echo no",)
    with pytest.raises(pickle.UnpicklingError):
        resplan._Plain(io.BytesIO(pickle.dumps(Bad()))).load()


def test_two_baths_give_one_to_the_bedroom_and_one_to_everybody():
    p, _ = make.layouts(NS, 2, 2, "separate", 9144, 12192)[0]
    f = learn.facts(p)
    kind = [r["kind"] for r in f["rooms"]]
    to = [{kind[a if b == i else b] for a, b in f["doors"] if i in (a, b)} for i, k in enumerate(kind) if k == "bathroom"]
    assert {"bedroom"} in to and any(x & set(learn.HUBS) for x in to)
    assert "ResPlan" in make.model()["source"]
