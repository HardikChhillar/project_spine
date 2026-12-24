import io
import sys
from pathlib import Path

import pytest

from backend.modules import design, location

PUNE = {"state": "MH", "authority": "Pune Municipal Corporation", "city": "Pune", "floor": 2, "plot_w": 15, "plot_d": 20, "road": 12}
FLAT = {"bhk": 2, "width_mm": 9144, "depth_mm": 9144, "kitchen": "separate", "baths": 2, "text": "2 BHK"}


def ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json()


@pytest.fixture
def job(people):
    c = people["owner"]
    return c, f"/api/projects/{ok(c.post('/api/projects', json={'name': 'Flat'}))['id']}"


def where(**k):
    return location.resolve(location.Place(**{**PUNE, **k}))


# ---------------------------------------------------------------- place
def test_place_sets_rules_margins_fsi_and_rate_addition():
    w = where()
    assert w["ruleset"] == "in-mh-2020" and w["uplift"]["percent"] == 7  # 5 corporation + 2 second floor
    assert w["plot"]["margins"] == {"front": 3.0, "side": 1.5, "rear": 1.5, "clause": "Reg. 6.2.1, Table 6-D", "applies_to": "G+2 or stilt+3"}
    assert w["plot"]["buildable"] == {"w": 12, "d": 15.5, "area": 186}
    assert (w["plot"]["fsi"]["basic"], w["plot"]["fsi"]["maximum"]) == (1.1, 2.25)
    council = where(authority="Municipal Council or Nagar Panchayat (any other town)", floor=0, extras=["tribal_hilly"])
    assert council["uplift"]["percent"] == 14 and council["plot"]["fsi"]["maximum"] == 2.0


@pytest.mark.parametrize("road,front", [(4, .25), (5, 0), (9, 1), (12, 2)])
def test_congested_front_margin(road, front):
    p = where(congested=True, road=road, plot_w=10, plot_d=20)["plot"]
    assert p["margins"]["front"] == front and p["margins"]["side"] == 0 and p["fsi"]["basic"] == (1.5 if road < 9 else 2.0)


@pytest.mark.parametrize("name", ["Greater Mumbai", "MIDC", "NAINA", "Lonavala", "Hill station", "Eco-sensitive"])
def test_places_outside_udcpr_never_get_its_rules(name):
    a = next(a["name"] for a in location.state_file("MH")["authorities"] if a["name"].startswith(name))
    w = where(authority=a)
    assert w["ruleset"] is None and w["plot"] is None and "not loaded" in w["rules_note"]
    plan = design.candidates(1, design.Brief(**FLAT))[1]["plan"]
    got = design.check(plan, w)
    assert not got["legal"] and all(x["clause"] is None for x in got["passed"] + got["issues"])


def test_other_states_say_they_are_not_loaded(job):
    c, u = job
    w = ok(c.put(u + "/place", json={"state": "KA"}))
    assert w["ruleset"] is None and w["book"] is None and "Karnataka" in w["rules_note"]
    assert len(ok(c.get("/api/places"))) == 36
    assert c.put(u + "/place", json={"state": "MH", "authority": "Nowhere"}).status_code == 400


def test_official_rate_is_worked_out_on_the_server(job):
    c, u = job
    ok(c.put(u + "/place", json=PUNE))
    got = ok(c.get(u + "/boq/rates/ACT-009"))["official"][0]
    assert (got["item"], got["base"], got["rate"], got["linked"]) == ("27.05", 7994, 8553.58, True)
    r = ok(c.post(u + "/boq/rates/ACT-009", json={"item": "27.05"}))["rates"]["ACT-009"]
    assert r["rate"] == 8553.58 and "item 27.05" in r["source"] and "Unverified" in r["source"]
    assert c.post(u + "/boq/rates/ACT-009", json={"item": "33.42"}).status_code == 400  # tiles cannot price a wall


def test_official_rates_in_one_step_keep_accepted_ones(job):
    c, u = job
    ok(c.post(u + "/boq/items", json={"description": "Wall", "measure_as": "cum", "activity_id": "ACT-009", "length": 2, "height": 1}))
    ok(c.post(u + "/boq/items", json={"description": "Floor", "measure_as": "sqm", "activity_id": "ACT-012", "length": 2, "breadth": 2}))
    assert c.post(u + "/boq/rates-official").status_code == 400  # no place yet
    ok(c.put(u + "/place", json=PUNE))
    ok(c.post(u + "/boq/rates/ACT-009", json={"rate": 9000, "source": "quote"}))
    r = ok(c.post(u + "/boq/rates-official"))["rates"]
    assert r["ACT-009"]["rate"] == 9000 and r["ACT-012"]["rate"] == 1712


def test_every_linked_item_exists_in_the_same_unit():
    from backend.modules import boq
    meta, items = location.book("mh-ssr-2022-23")
    for aid, (item, note) in meta["links"].items():
        assert items[item]["unit"] == boq.CATALOG.activities[aid].unit and note


# ---------------------------------------------------------------- brief
def test_brief_is_read_and_gaps_become_questions():
    b = design.read_brief("3 BHK 30x40 ft with separate kitchen, pooja room and balcony")
    assert (b["bhk"], b["width_mm"], b["depth_mm"], b["kitchen"], b["baths"]) == (3, 9144, 12192, "separate", None)
    assert b["questions"] == [] and b["guess"] == {"baths": 2} and "2 bathrooms" in b["assumed"][0] and b["not_drawn"] == ["balcony", "pooja room"]
    assert len(design.read_brief("a nice flat")["questions"]) == 4


@pytest.mark.parametrize("text,want", [
    ("mujhe 2 bedroom ka flat chahiye, 30 feet chaudai aur 35 feet gehrai, rasoi alag ho, do bathroom", (2, 9144, 10668, "separate", 2)),
    ("teen kamre, 12 meter by 10 meter, khuli rasoi, 2 toilets", (3, 12000, 10000, "open", 2)),
    ("1 BHK 8 m wide and 7 m deep, open kitchen, one bathroom", (1, 8000, 7000, "open", 1))])
def test_hinglish_and_worded_sizes(text, want):
    b = design.read_brief(text)
    assert (b["bhk"], b["width_mm"], b["depth_mm"], b["kitchen"], b["baths"]) == want and not b["questions"]


def test_ai_cannot_add_facts_the_person_did_not_say(monkeypatch):
    monkeypatch.setattr(design.localai, "fill", lambda *a, **k: {"bedrooms": 3, "bathrooms": 2, "width": 30, "depth": 40, "unit": "ft", "kitchen": "open"})
    b = design.read_brief("do bathroom ka flat chahiye", ai=True)
    assert b["bhk"] is None and b["width_mm"] is None and b["kitchen"] is None and b["baths"] == 2  # only "do" (two) was said
    c = design.read_brief("teen wala, 30 aur 40 feet, khuli si rasoi", ai=True)
    assert c["bhk"] == 3 and c["width_mm"] == 9144 and c["kitchen"] == "open" and c["baths"] is None


# ---------------------------------------------------------------- plans
@pytest.mark.parametrize("bhk,w,d", [(1, 8000, 7000), (2, 9500, 8500), (3, 12000, 9500)])
def test_layouts_pass_the_maharashtra_room_rules(bhk, w, d):
    head, *found = design.candidates(1, design.Brief(bhk=bhk, width_mm=w, depth_mm=d, baths=min(2, bhk)))
    assert found
    for o in found:
        assert design.check(o["plan"], where())["issues"] == []
        assert sum(r.props.room_kind == "bedroom" for r in o["plan"].rooms()) == bhk


def test_quantities_match_a_hand_count():
    plan = design.candidates(1, design.Brief(bhk=1, width_mm=8000, depth_mm=7000, baths=1))[1]["plan"]
    rows, _ = design.measured(plan)
    wall = sum(r["length"] * .23 * r["height"] * (-1 if r["deduct"] else 1) for r in rows if r["activity_id"] == "ACT-009")
    out = [w for w in plan.walls() if w.props.wall_type == "exterior"]
    holes = [o for o in [*plan.doors(), *plan.windows()] if o.geometry.wall_stable_id in {w.stable_id for w in out}]
    around = 2 * (8 - .23 + 7 - .23)
    assert wall == pytest.approx(around * .23 * 2.75 - sum(o.geometry.width * o.props.height for o in holes) / 1e6 * .23, abs=.02)
    floor = sum(r["length"] * r["breadth"] for r in rows if r["item_id"].endswith("-FL"))
    assert floor == pytest.approx(design.show_plan(plan, where(), {**design.boq.EMPTY})["clear_area_sqm"], abs=.1)
    assert sum(r["item_id"].endswith("-D") for r in rows) == len(plan.doors())


@pytest.fixture
def flat():
    return design.candidates(1, design.Brief(bhk=2, width_mm=9144, depth_mm=12192, baths=2))[1]["plan"]


def test_city_and_authority_that_disagree_are_flagged():
    assert "Did you mean Pune" in where(authority="Greater Mumbai (MCGM / BMC)", city="pune")["mismatch"]
    assert where(city="Baner, Pune")["mismatch"] is None and where(authority="MIDC area", city="Pune")["mismatch"] is None
    assert where(authority="Navi Mumbai Municipal Corporation", city="Navi Mumbai")["mismatch"] is None


def test_size_out_of_range_is_explained_in_plain_words(job):
    c, u = job
    r = c.post(u + "/design/options", json={**FLAT, "width_mm": 30000, "depth_mm": 40000})
    assert r.status_code == 422 and r.json()["detail"].startswith("The flat is 30 x 40 m. Each side must be 6 to 20 m") and "feet" in r.json()["detail"]
    assert ok(c.post(u + "/design/options", json={**FLAT, "width_mm": 9144, "depth_mm": 12192}))["options"]


def test_plan_to_boq_and_update(job):
    c, u = job
    ok(c.put(u + "/place", json=PUNE))
    opts = ok(c.post(u + "/design/options", json=FLAT))["options"]
    v = ok(c.post(u + "/design/choose", json={**FLAT, "key": opts[0]["key"]}))
    assert v["version"] == 1 and v["plan"]["cost"]["total"] > 100000 and "Tile skirting" in v["plan"]["cost"]["no_rate"]
    ok(c.post(u + "/boq/items", json={"description": "Brick wall by hand", "measure_as": "cum", "activity_id": "ACT-009", "length": 2, "height": 1, "breadth": .23}))
    v = ok(c.post(u + "/design/to-boq", json={"version": 1}))
    b = ok(c.get(u + "/boq"))
    assert v["in_boq"] == 1 and not b["preview"]["review"] and len({m["item_id"] for m in b["measurements"]}) == len(b["measurements"])
    lines = {x["activity_id"]: x["quantity"] for x in b["preview"]["boq"]}
    for x in v["plan"]["cost"]["lines"]:
        assert lines[x["activity_id"]] == pytest.approx(x["quantity"] + (.46 if x["activity_id"] == "ACT-009" else 0), abs=.02)
    r = ok(c.post(u + "/design/chat", json={"version": 1, "text": "Make Bedroom 1 larger by 300 mm"}))
    assert r["plan"]["check"]["issues"] == [] and "Widened the Bedroom 1 window" in r["said"] and ok(c.get(u + "/design"))["version"] == 1
    v = ok(c.post(u + "/design/change", json={"version": 1, "steps": r["steps"], "save": True}))
    assert v["version"] == 2 and v["plan"] == r["plan"]
    assert c.post(u + "/design/change", json={"version": 1, "steps": r["steps"]}).status_code == 409
    ok(c.post(u + "/design/to-boq", json={"version": 2}))
    again = ok(c.get(u + "/boq"))
    assert sum(m["source"] != "design" for m in again["measurements"]) == 1 and len(again["measurements"]) == 1 + len(design.measured(design.Plan.model_validate(_saved(c, u)))[0])
    assert ok(c.post(u + "/design/restore/1"))["version"] == 3
    assert ok(c.get(u + "/mission"))["stages"][0]["id"] == "design"


def _saved(c, u):
    from backend.core import db
    with db.read() as con:
        return design.json.loads(con.execute("select body from designs where project_id=? order by version desc", (u.split("/")[3],)).fetchone()[0])


def test_downloads_and_roles(job, people):
    c, u = job
    ok(c.post(u + "/design/choose", json={**FLAT, "key": "asked"}))
    assert c.get(u + "/design/1/plan.dxf").content[:20].strip().startswith(b"0")
    assert c.get(u + "/design/1/plan.ifc").content.startswith(b"ISO-10303-21")
    assert people["viewer"].post(u + "/design/choose", json={**FLAT, "key": "asked"}).status_code == 403
    assert people["viewer"].get(u + "/design").status_code == 200
    assert c.get(u + "/design/9/plan.dxf").status_code == 404


# ---------------------------------------------------------------- sketch
def test_sketch_to_plan(job, monkeypatch):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    import json

    import sketch_bench
    monkeypatch.setattr(design, "helper", lambda: None)  # wall finding only; reading text needs macOS
    c, u = job
    truth = json.loads((sketch_bench.ROOT / "data/samples/plans/resplan-4861.json").read_text())
    buf = io.BytesIO(); sketch_bench.draw(truth, "marker").save(buf, "PNG")
    r = ok(c.post(u + "/design/sketch", files={"file": ("rough.png", buf.getvalue(), "image/png")}))["sketch"]["reading"]
    assert len(r["walls"]) >= 8 and any("please check" in o["basis"] for o in r["openings"])
    assert c.post(u + "/design/sketch", files={"file": ("x.png", b"not a picture", "image/png")}).status_code == 400
    box = [((0, 0), (900, 0)), ((900, 0), (900, 600)), ((900, 600), (0, 600)), ((0, 600), (0, 0)), ((500, 0), (500, 600))]
    body = {"mm_per_unit": 10, "walls": [{"p1": a, "p2": b, "mm": 115 if a[0] == 500 else 230} for a, b in box], "rooms": [{"at": (200, 300), "name": "Living", "room_kind": "living"}]}
    got = ok(c.post(u + "/design/sketch/build", json=body))
    assert any("no name" in p["message"] for p in got["problems"])
    body["rooms"].append({"at": (700, 300), "name": "Bedroom", "room_kind": "bedroom"})
    body["openings"] = [{"kind": "door", "at": (200, 0), "mm": 1000, "main": True}, {"kind": "door", "at": (500, 300), "mm": 900}]
    v = ok(c.post(u + "/design/sketch/build", json=body))
    assert v["version"] == 1 and v["plan"]["outside_mm"] == [9230, 6230]
    assert ok(c.get(u + "/design"))["plan"]["check"]["legal"] is False  # no place set yet
