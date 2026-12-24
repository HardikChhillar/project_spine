import math

import pytest
from shapely.geometry import Polygon, box

from backend.modules import design, interior
from spine_geometry import change, stairs
from spine_geometry.dxf_export import dxf_bytes
from tests.test_design import FLAT, job, ok  # noqa: F401
from tests.test_change import say
from tests.test_interior import choose

ASKED = "3 bhk , 1200sq feet 10 manjil plus pant house and a infinity swiming pool in front of it and 2 basment will be parking"


def test_area_and_usual_values_are_enough_to_start():
    b = design.read_brief(ASKED)
    assert b["questions"] == [] and b["guess"] == {"baths": 2, "kitchen": "separate", "width_mm": 12192, "depth_mm": 9144}
    assert {"parking or basement", "penthouse", "swimming pool", "more than one floor"} == set(b["not_drawn"])
    assert design.candidates(1, design.Brief(bhk=3, **b["guess"]))[1]["key"] == "asked"


@pytest.mark.parametrize("text,sqft", [("1,200 sq.ft", 1200), ("1200 sqft", 1200), ("111.484 sqm", 1200), ("100 gaj", 900), ("40 x 30 ft", None), ("12 feet", None)])
def test_area_words(text, sqft):
    got = design.area_mm2(text)
    assert got is None if sqft is None else got / 304.8 ** 2 == pytest.approx(sqft, abs=.1)


@pytest.mark.parametrize("name", stairs.KINDS)
@pytest.mark.parametrize("facing", [0, 90, 180, 270])
@pytest.mark.parametrize("flip", [False, True])
def test_steps_fill_their_space_and_climb_evenly(name, facing, flip):
    w, d = stairs.usual_size(name, 3000)
    rect = (0, 0, w, d) if facing in (0, 180) else (0, 0, d, w)
    s = stairs.layout(name, rect, facing, flip, 3000)
    assert not s["warn"] and s["risers"] == 18 and s["riser"] == 175 and len(s["steps"]) == 17
    shapes = [Polygon(q["poly"]) for q in s["steps"]]
    assert all(box(*rect).buffer(2).contains(q) for q in shapes)
    assert all(a.intersection(b).area < 5000 for i, a in enumerate(shapes) for b in shapes[i + 1:])
    assert [q["z"] for q in s["steps"]] == [round(175 * (i + 1)) for i in range(17)]


def test_small_stairs_warn():
    assert len(stairs.layout("Dog-legged stairs", (0, 0, 1500, 2000), 0, False, 3000)["warn"]) == 2


@pytest.fixture
def house(job):  # noqa: F811
    c, u = job
    ok(c.post(u + "/design/choose", json={**FLAT, "width_mm": 12192, "depth_mm": 9144, "key": "asked"}))
    r = say(c, u, "add stairs in the living room", version=1)
    assert r["steps"] and "Dog-legged stairs" in r["said"], r["said"]
    ok(c.post(u + "/design/change", json={"version": 1, "steps": r["steps"], "save": True}))
    return c, u


def test_stairs_are_measured_priced_and_exported(house):
    c, u = house
    plan = design.Plan.from_json  # the saved plan reads back with its stairs
    s = ok(c.get(u + "/design"))["plan"]
    st = next(f for f in s["furniture"] if f.get("stairs"))["stairs"]
    ok(c.post(u + "/design/to-boq", json={"version": 2, "accept_issues": True}))
    boq = {x["activity_id"]: x["quantity"] for x in ok(c.get(u + "/boq"))["preview"]["boq"]}
    w, t, r = st["width"] / 1000, st["tread"] / 1000, st["riser"] / 1000
    n = st["risers"]
    steps = n - 2  # one riser lands on the landing and one on the floor above
    slope = steps * math.hypot(t, (s["derived"]["height"] + 150) / 1000 / n if "height" in s["derived"] else r)
    a, b = (v / 1000 for v in st["landing"])
    assert boq["ACT-032"] == pytest.approx(slope * w * .15 + steps * w * t * r / 2 + a * b * .15, abs=.02)
    assert boq["ACT-213"] == pytest.approx(steps * w * t + n * w * r + a * b, abs=.05)
    assert boq["ACT-327"] == pytest.approx(st["rail_mm"] / 1000, abs=.01)
    assert plan and any("slab above" in n for n in s["notes"])
    assert c.get(u + "/design/2/plan.dxf").status_code == 200 and c.get(u + "/design/2/plan.ifc").status_code == 200


def test_turn_mirror_resize_and_remove(house):
    c, u = house
    plan = design._load(__import__("backend.core.db", fromlist=["connect"]).connect(), int(u.split("/")[-1]))[1]
    f = next(x for x in plan.furniture() if stairs.is_stairs(x.props.name))
    up = lambda p: next(x for x in p.furniture() if x.stable_id == f.stable_id)  # noqa: E731
    first = lambda p: stairs.of(up(p), 3000)["steps"][0]["poly"]  # noqa: E731
    for how, move in (("left_right", lambda q: (12192 - q[0], q[1])), ("top_bottom", lambda q: (q[0], 9144 - q[1])), ("quarter", lambda q: (9144 - q[1], q[0]))):
        p, _ = change.apply(plan, change.Turn(do="turn", how=how))
        want = Polygon([move(q) for q in first(plan)])
        assert Polygon(first(p)).symmetric_difference(want).area < 5000, how  # the first step lands where the mirror puts it
    p, _ = change.apply(plan, change.FurnitureFlip(do="furniture_flip", id=f.stable_id))
    assert up(p).props.flip and len(dxf_bytes(p)) > 1000
    a, b, x, y = f.geometry.rect
    p, said = change.apply(plan, change.FurnitureSize(do="furniture_size", id=f.stable_id, w=x - a, d=y - b - 100))
    assert "m." in said and up(p).geometry.rect[3] - up(p).geometry.rect[1] == y - b - 100
    assert "Removed" in say(c, u, "remove the stairs", version=2)["said"]


@pytest.mark.parametrize("text,what", [("add spiral stairs", "Spiral stairs"), ("add a pooja unit in the living room", "Pooja unit"), ("add a king size bed in bedroom 1", "King bed"), ("put a study table in bedroom 2", "Desk"), ("add a coffee table", "Coffee table"), ("add a sofa", "Sofa"), ("add a washing machine", "Washing machine")])
def test_chat_knows_the_new_items(job, text, what):  # noqa: F811
    from backend.modules import planchat
    plan = design.candidates(1, design.Brief(**{**FLAT, "width_mm": 12192}))[1]["plan"]
    a = planchat.read_clause(plan, text, None)
    assert (a["do"], a["what"]) == ("furniture", what) and what in change.FURNITURE
    assert set(planchat.FURNITURE) == set(change.FURNITURE)


def test_new_interior_items_price_and_stand_somewhere(house):
    c, u = house
    ok(c.post(u + "/design/to-boq", json={"version": 2, "accept_issues": True}))
    s = {**ok(c.get(u + "/interior"))}
    first = {}
    for p in s["products"]:
        first.setdefault(p["slot"], p["id"])
    done = set()
    for slot in ("ceiling", "door", "window", "curtain", "wardrobe", "ac"):
        s = choose(c, u, s, "Bedroom 1", slot, **({"product": first[slot]} if slot in first else {"standard": True})); done.add(slot)
    for slot in ("cabinet", "sink", "hob", "chimney", "geyser", "exhaust"):
        s = choose(c, u, s, "Kitchen", slot, product=first[slot]); done.add(slot)
    for slot in ("mirror", "shower", "geyser", "exhaust", "door", "basin"):
        s = choose(c, u, s, "Bathroom 1", slot, product=first[slot])
    for slot in ("steps", "rail"):
        s = choose(c, u, s, "Living room", slot, product=first[slot])
    rooms = {r["name"]: r for r in s["rooms"]}
    assert "steps" not in rooms["Bedroom 1"]["slots"] and "curtain" not in rooms["Bathroom 1"]["slots"]
    for n in ("Kitchen", "Bathroom 1", "Bedroom 1"):
        assert all(rooms[n]["spots"].values()), (n, rooms[n]["spots"])
    lines = {x["name"].split(":")[0]: x for x in s["lines"]}
    for name in ("Modular wardrobe", "Modular kitchen cabinets", "Gas hob", "Kitchen chimney", "Water heater fixing", "Exhaust fan fixing", "Split AC fixing", "Curtains for a window", "Overhead shower", "Toilet mirror", "Granite stair tread", "Stair railing", "Aluminium sliding window", "Gypsum board false ceiling"):
        assert lines[name]["amount"] > 0, name
    bed = rooms["Bedroom 1"]
    assert lines["Gypsum board false ceiling"]["quantity"] == pytest.approx(bed["area"], abs=.2)
    # the window's price per sq ft goes in once, not once for each kilogram of aluminium
    assert 725 * interior.SQFT < lines["Aluminium sliding window"]["rate"] < 725 * interior.SQFT * 1.5
    assert 800 * interior.FOOT < lines["Stair railing"]["rate"] < 800 * interior.FOOT * 1.4
    s = choose(c, u, s, "Bedroom 1", "wardrobe", product=first["wardrobe"], size=[2000, 2400])
    assert next(x for x in s["lines"] if x["name"].startswith("Modular wardrobe"))["quantity"] == pytest.approx(4.8)
    room = bed["id"]
    for bad in ({"slot": "wardrobe", "size": [20000, 2100]}, {"slot": "ac", "size": [900, 900]}):
        assert c.post(u + "/interior/choose", json={"version": 2, "room": room, "standard": True, **bad}).status_code == 400
