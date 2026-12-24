"""Safety & Carbon: the screening against the workbook's own examples, and the energy sums against sums done by hand."""
import copy

import pytest

from backend.modules import boq, design, ratings
from safety_carbon import green, rvs

# The five example rows of RVS_Prediction_Tool_2.0.xlsx with the totals and damage states Excel shows.
KEYS = ("Soil_Type", "Slope", "Plan_Irregularity", "Vertical_Irregularity", "Pounding", "Short_Columns", "Heavy_Overhangs", "Diaphragm", "Horizontal_Bands", "Corner_Openings", "Substantial_Openings", "Construction_Quality", "Min_Column_Size_mm")
SOFT = "Soft-storey/Mass-irreg"
BOOK = [("Adobe", 60.5, "Collapse", "Hard Flat-Mild Regular soft Yes Yes No Flexible Lintel+Roof No Yes Good 300-450"), ("Adobe", 116, "No damage", "Hard Flat-Mild Regular None No No No Rigid Complete No No Good >450"),
        ("Stone", 59, "Collapse", "Hard Medium Regular soft No Yes Yes Semi-rigid NA Yes Yes Poor >450"), ("RC", 74.5, "Collapse", "Hard Flat-Mild Regular None Yes No Yes Flexible Lintel+Roof Yes Yes Moderate 300-450"),
        ("Adobe", 88.5, "Severe", "Hard Flat-Mild Regular None No Yes No Semi-rigid Lintel+Roof No Yes Moderate >450")]


@pytest.mark.parametrize("kind,total,state,line", BOOK)
def test_screening_matches_the_workbook(kind, total, state, line):
    a = {k: SOFT if v == "soft" else v for k, v in zip(KEYS, line.split())}
    got = rvs.SPREAD[kind][0] + sum(rvs.ITEMS[k][1] * rvs.ITEMS[k][2][v] for k, v in a.items())
    assert (got, rvs.state_of(kind, got)) == (total, state)
    r = rvs.rate(kind, {**a, "Stories": "<=3"})
    left_out = sum(rvs.ITEMS[k][1] * rvs.ITEMS[k][2][a[k]] for k in ("Horizontal_Bands", "Min_Column_Size_mm") if not rvs.applies(kind, k))
    assert r["score"] == total - left_out and r["known"] == r["of"]


def test_storeys_count_and_open_points_make_a_range():
    full = {k: next(a for a, v in x[2].items() if v == 0 and a != "NA") for k, x in rvs.ITEMS.items()}
    low, high = rvs.rate("RC", {**full, "Stories": ">=6"}), rvs.rate("RC", full)
    assert high["score"] - low["score"] == 8 and high["state"] == "Moderate"  # exactly on the mean is the worse state, as in the workbook
    r = rvs.rate("RC", {k: v for k, v in full.items() if k != "Soil_Type"})
    assert (r["low"], r["high"], r["grade"], r["state"]) == (98, 110, "B–C", None)
    assert rvs.rate("RC", {})["grade"] == "B–E" and rvs.rate("RC", {})["top_grade"] == "B"


def flat(**more):
    return design.candidates(1, design.Brief(**{"bhk": 2, "baths": 2, "width_mm": 9144, "depth_mm": 12192, **more}))[1]["plan"]


def test_the_drawing_answers_what_it_can():
    p = flat()
    got = rvs.read_plan(p, 1, None)
    assert got["Plan_Irregularity"][0] == "Regular" and got["Heavy_Overhangs"][0] == "No"
    w = next(x for x in p.windows() if x.geometry.width >= 1200)
    host = next(x for x in p.walls() if x.stable_id == w.geometry.wall_stable_id)
    w.geometry.offset = host.geometry.thickness // 2 + 100 + w.geometry.width // 2 + 20  # push it to the end of its wall
    ends = rvs.read_plan(p, 1, "V")["Corner_Openings"]
    assert ends[0] == "Yes" and "450 mm" in ends[1]
    assert rvs.read_plan(p, 1, "II")["Corner_Openings"][0] == "No"  # category B has no least distance


def test_an_l_shape_is_irregular():
    from spine_geometry.build import Trace, TracedOpening, TracedRoom, TracedWall, build_plan
    from spine_agents.layout import default_settings
    import uuid
    wall = lambda a, b: TracedWall(p1=a, p2=b, thickness=230)  # noqa: E731
    walls = [wall((0, 0), (9000, 0)), wall((9000, 0), (9000, 4000)), wall((9000, 4000), (4000, 4000)), wall((4000, 4000), (4000, 9000)), wall((4000, 9000), (0, 9000)), wall((0, 9000), (0, 0))]
    t = Trace(walls=walls, openings=[TracedOpening(kind="door", at=(2000, 0), width=1000, main=True)], rooms=[TracedRoom(at=(2000, 2000), name="Hall", room_kind="living")], wall_height=3000, door_height=2100, window_sill=900, window_height=1200)
    assert rvs.read_plan(build_plan(uuid.uuid4(), "l", t, default_settings(), {}), 1, None)["Plan_Irregularity"][0] == "L/T/U or Setbacks"


def total(work, **more):
    return green.materials(work, ratings.recipe, lambda a: boq.CATALOG.activities[a].element_type, more.pop("area", None), **more)


def test_energy_by_hand():
    m = total([("ACT-009", 10)])
    use = {x: q for x, _, q in ratings.recipe("ACT-009")}
    by_hand = 10 * (use["bricks"] * 2.71 * 4.4 + use["cement"] * 6.4 + use["sand"] * 1600 * .11) / 1000
    assert m["energy_gj"] == pytest.approx(by_hand, abs=.06) and m["saving"] == 0 and m["structure_missing"]
    f = total([("ACT-043", 10)])  # fly ash bricks are called "bricks" in the catalogue, but count as fly ash
    assert f["usual_gj"] == pytest.approx(m["usual_gj"], rel=.01) and f["saving"] > 50
    assert total([("ACT-009", 10)], cement="ppc")["energy_gj"] < m["energy_gj"]


def test_allowance_only_when_the_structure_is_missing():
    m = total([("ACT-009", 10)], area=100)
    assert m["allowed"] == ["concrete 0.4 m³", "steel 40 kg"]
    frame = next(g for g in m["groups"] if "allowance" in g["name"])
    assert frame["gj"] == pytest.approx(100 * (.4 * 2200 * .87 + 40 * 30) / 1000, abs=.1)
    assert total([("ACT-006", 10), ("ACT-007", 900)], area=100)["allowed"] == []


def test_every_value_is_used_with_a_known_key():
    d = green.DATA
    for row in [*d["use"].values(), *(r for a in d["in_activity"].values() for r in a.values())]:
        assert row[1] in d["per_kg"] and row[2] > 0
    for a, b in ratings.SWAP.items():
        assert all(boq.CATALOG.activities[x].unit == boq.CATALOG.activities[y].unit for x, y in b.items()), a


def test_design_rating_and_wall_choice():
    s, where = copy.deepcopy(boq.EMPTY), {"ruleset": None, "rules_note": ""}
    a = design.show_plan(flat(), where, s)
    s["ratings"] = {"walls": "aac"}
    b = design.show_plan(flat(), where, s)
    assert "ratings" not in a and "ratings" not in b  # shown only in Safety & Carbon
    assert "AAC" in " ".join(x["name"] for x in b["cost"]["lines"]) and "Brick masonry" not in " ".join(x["name"] for x in b["cost"]["lines"])
    said = design.answer(b, "what is the earthquake rating?")
    assert "Safety & Carbon" in said and "B–E" not in said


def test_from_plan_to_mission(people):
    c = people["owner"]
    pid = c.post("/api/projects", json={"name": "Flat"}).json()["id"]
    u = f"/api/projects/{pid}"
    v = c.get(u + "/ratings").json()
    assert v["green"]["grade"] is None and v["structure"]["grade"] == "B–E" and v["green"]["source"] == "none"
    assert "ratings" not in c.get(u + "/mission").json()
    opts = c.post(u + "/design/options", json={"bhk": 2, "baths": 2, "width_mm": 9144, "depth_mm": 12192}).json()["options"]
    assert all("ratings" not in o for o in opts)
    c.post(u + "/design/choose", json={"bhk": 2, "baths": 2, "width_mm": 9144, "depth_mm": 12192, "key": "asked"})
    assert c.get(u + "/ratings").json()["green"]["source"] == "plan"
    answers = {"Soil_Type": "Hard", "Slope": "Flat-Mild", "Vertical_Irregularity": "None", "Pounding": "No", "Short_Columns": "No", "Diaphragm": "Rigid", "Construction_Quality": "Good", "Min_Column_Size_mm": "300-450"}
    r = c.put(u + "/ratings", json={"type": "RC", "storeys": 2, "zone": "III", "walls": "flyash", "answers": answers})
    assert r.status_code == 200 and r.json()["structure"]["grade"] == "B" and r.json()["structure"]["score"] == 110
    c.post(u + "/design/to-boq", json={"version": 1, "accept_issues": True})
    m = c.get(u + "/mission").json()
    v = c.get(u + "/ratings").json()
    assert "ratings" not in m and v["green"]["source"] == "boq" and v["green"]["materials"]["saving"] > 25 and v["structure"]["grade"] == "B"
    assert next(x for x in m["stages"] if x["id"] == "safety")["status"] == "done"
    assert any(e["action"] == "ratings.changed" for e in m["events"]) and m["chain"]["ok"]
    names = [x["name"] for x in c.get(u + "/boq").json()["preview"]["boq"]]
    assert any("Fly ash" in n for n in names) and "Brick masonry 230" not in names


def test_input_and_rights(people):
    c = people["owner"]
    u = f"/api/projects/{c.post('/api/projects', json={'name': 'Flat'}).json()['id']}/ratings"
    for bad in ({"answers": {"Soil_Type": "Jelly"}}, {"answers": {"Nope": "No"}}, {"answers": {"Horizontal_Bands": "NA"}}, {"type": "Straw"}, {"storeys": 0}, {"zone": "VI"}, {"area": -5}):
        assert c.put(u, json=bad).status_code == 422, bad
    assert people["viewer"].put(u, json={}).status_code == 403 and people["viewer"].get(u).status_code == 200
