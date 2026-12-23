import json
import random
import uuid
from pathlib import Path

import pytest
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from backend.modules import design
from spine_geometry import move as m
from spine_geometry.derived import compute_derived
from spine_geometry.edit import EditError
from tests.test_design import FLAT, PUNE, job, ok  # noqa: F401

BIG = {**FLAT, "depth_mm": 12192}


def flats():
    for bhk, w, d, baths in ((1, 8000, 7000, 1), (2, 9144, 12192, 2), (3, 12000, 9500, 2), (4, 16000, 12000, 3)):
        yield from (o["plan"] for o in design.candidates(1, design.Brief(bhk=bhk, width_mm=w, depth_mm=d, baths=baths))[1:])


def line(plan, axis, *rooms):
    return next(x for x in m.handles(plan)["lines"] if x["axis"] == axis and set(rooms) <= {r["name"] for r in x["rooms"]} and x["outer"] is None)


def sound(p):
    b, rooms = m.outside(p), [Polygon(m.corners(r)) for r in p.rooms()]
    whole = (b[2] - 230) * (b[3] - 230)
    assert b[:2] == (0, 0) and tuple(p.slabs()[0].geometry.rect) == b
    assert abs(sum(r.area for r in rooms) - whole) < 1e4 and abs(unary_union(rooms).area - whole) < 1e4  # no gap, no overlap
    assert all(any(r.buffer(1).contains(box(*f.geometry.rect)) for r in rooms) for f in p.furniture())
    walls = {w.stable_id: w for w in p.walls()}
    for o in p.windows():
        host = walls[o.geometry.wall_stable_id]
        ax = 1 - m._axis(host)
        mid, half = host.geometry.p1[ax] + o.geometry.offset, o.geometry.width / 2
        crossing = [w.geometry.p1[ax] for w in p.walls() if m._axis(w) == ax and any(abs(q[1 - ax] - host.geometry.p1[1 - ax]) < 5 for q in (w.geometry.p1, w.geometry.p2))]
        assert all(abs(c - mid) >= half for c in crossing), "a wall runs into a window"
    compute_derived(p)


def test_many_random_drags_keep_every_plan_whole():
    rnd, moved = random.Random(7), 0
    for first in flats():
        sound(first)
        for _ in range(5):
            p = first
            for _ in range(6):
                h = rnd.choice(m.handles(p)["lines"])
                try:
                    p = m.move(p, uuid.UUID(h["wall"]), rnd.randint(h["low"], h["high"]))
                except EditError:
                    continue
                moved += 1
                sound(p)
    assert moved > 150


def test_inside_wall_moves_only_its_rooms_by_the_exact_amount():
    p = next(x for x in flats() if len(x.rooms()) == 7)
    was, h = m.handles(p)["rooms"], line(p, 0, "Living room", "Kitchen")
    q = m.move(p, uuid.UUID(h["wall"]), 300)
    now, name = m.handles(q)["rooms"], {str(r.stable_id): r.props.name for r in p.rooms()}
    assert {name[k]: [now[k][i] - was[k][i] for i in (0, 1)] for k in now if now[k] != was[k]} == {"Living room": [300, 0], "Kitchen": [-300, 0], "Passage": [-300, 0]}
    assert m.outside(q) == m.outside(p) and p == next(x for x in flats() if len(x.rooms()) == 7)
    assert m.move(q, uuid.UUID(h["wall"]), -300).rooms() == p.rooms()
    with pytest.raises(EditError):
        m.move(p, uuid.UUID(h["wall"]), h["high"] + 1)


def test_walls_exactly_in_line_move_apart_pass_and_come_back():
    p = design.candidates(1, design.Brief(bhk=3, width_mm=12192, depth_mm=9754, baths=2))[1]["plan"]
    h, upper = line(p, 0, "Living room", "Kitchen"), line(p, 0, "Bedroom 1", "Bathroom 1")
    assert h["at"] == upper["at"] and h["low"] < -1000 and h["high"] > 1000
    wall = lambda q: sum(r["length"] * r["height"] * (-1 if r["deduct"] else 1) for r in design.measured(q)[0] if r["activity_id"] == "ACT-010")
    left = m.move(p, uuid.UUID(h["wall"]), -300)
    right = m.move(left, uuid.UUID(h["wall"]), 600)
    back = m.move(right, uuid.UUID(h["wall"]), -300)
    for q in (left, right, back):
        sound(q)
        assert next(x for x in m.handles(q)["lines"] if x["wall"] == upper["wall"])["at"] == upper["at"]
    assert m.handles(back)["rooms"] == m.handles(p)["rooms"] and wall(back) == pytest.approx(wall(p), abs=.02)
    assert wall(p) - wall(right) == pytest.approx(.3 * 2.75, abs=.02)  # the passage wall that ends on it is 300 mm shorter
    names = lambda q: sorted((o.geometry.width, o.geometry.hinge, o.geometry.swing) for o in q.doors())
    assert names(back) == names(p)


def test_drag_preview_undo_and_save(job, people):  # noqa: F811
    c, u = job
    ok(c.put(u + "/place", json=PUNE))
    v = ok(c.post(u + "/design/choose", json={**BIG, "key": "asked"}))
    lines = v["plan"]["handles"]["lines"]
    west = next(x for x in lines if x["axis"] == 0 and x["outer"] and x["rooms"][0]["side"] == -1)
    south = next(x for x in lines if x["axis"] == 1 and x["outer"] and x["rooms"][0]["side"] == -1)
    step = [{"do": "move", "wall": west["wall"], "by": -500}, {"do": "move", "wall": south["wall"], "by": -300}]
    r = ok(c.post(u + "/design/change", json={"version": 1, "steps": [step]}))
    assert r["plan"]["outside_mm"] == [9644, 12492] and r["plan"]["cost"]["total"] > v["plan"]["cost"]["total"]
    assert ok(c.get(u + "/design"))["version"] == 1
    assert ok(c.post(u + "/design/change", json={"version": 1, "steps": []}))["plan"]["outside_mm"] == [9144, 12192]
    assert c.post(u + "/design/change", json={"version": 1, "steps": [], "save": True}).status_code == 400
    s = ok(c.post(u + "/design/change", json={"version": 1, "steps": [step], "save": True}))
    assert s["version"] == 2 and s["plan"] == r["plan"] and "Living room 3.47 x 6.41 to 3.97 x 6.71 m" in s["versions"][0]["label"]
    assert c.post(u + "/design/change", json={"version": 1, "steps": [step]}).status_code == 409
    assert c.post(u + "/design/change", json={"version": 2, "steps": [[{"do": "move", "wall": west["wall"], "by": 9000}]]}).status_code == 400
    assert people["viewer"].post(u + "/design/change", json={"version": 2, "steps": [step]}).status_code == 403


def test_sketch_shapes_that_are_not_boxes(job):  # noqa: F811
    c, u = job
    pts = [(0, 0), (900, 0), (900, 400), (600, 400), (600, 700), (0, 700)]
    walls = [{"p1": a, "p2": b, "mm": 230} for a, b in zip(pts, pts[1:] + pts[:1])]
    v = ok(c.post(u + "/design/sketch/build", json={"mm_per_unit": 10, "walls": walls, "rooms": [{"at": (200, 200), "name": "Hall", "room_kind": "living"}], "openings": [{"kind": "door", "at": (200, 0), "mm": 1000, "main": True}]}))
    h = v["plan"]["handles"]["lines"]
    assert len(h) == 6
    before = v["plan"]["clear_area_sqm"]
    step = max(h, key=lambda x: x["at"] if x["axis"] == 0 else -1)
    r = ok(c.post(u + "/design/change", json={"version": 1, "steps": [[{"do": "move", "wall": step["wall"], "by": 500}]]}))
    assert r["plan"]["outside_mm"][0] == v["plan"]["outside_mm"][0] + 500 and r["plan"]["clear_area_sqm"] > before
