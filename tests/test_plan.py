import pytest

from backend.modules import boq, plan
from tests.test_platform import new, ok


@pytest.fixture
def drawn(people):
    c = people["owner"]
    pid, u = new(c)
    ok(c.post(u + "/drawing/sample"))
    ok(c.post(u + "/scale", json={"page": 0, "points": [[60, 775], [201.7323, 775]], "metres": 5}))
    return c, u, f"/api/projects/{pid}/plan", pid


def mark(c, u, **kw):
    return c.post(u + "/mark", json={"page_num": 0, "points": [[0, 0], [100, 0]], "kind": "line", **kw})


def test_tools_only_measure_their_own_units(drawn):
    c, u, *_ = drawn
    box = [[0, 0], [100, 0], [100, 50]]
    assert mark(c, u, activity_id="ACT-013").status_code == 200  # skirting, per metre
    assert mark(c, u, activity_id="ACT-018").status_code == 400  # counted
    assert mark(c, u, activity_id="ACT-012").status_code == 400  # floor area
    assert mark(c, u, activity_id="ACT-013", kind="area", points=box).status_code == 400
    assert mark(c, u, activity_id="ACT-013", kind="count").status_code == 400
    assert "height" in mark(c, u, activity_id="ACT-009").json()["detail"]


def test_wall_thickness_comes_from_the_activity(drawn):
    c, u, *_ = drawn
    assert {a: boq.fixed_breadth(boq.CATALOG.activities[a]) for a in ("ACT-009", "ACT-041", "ACT-046", "ACT-005")} == {
        "ACT-009": .23, "ACT-041": .2, "ACT-046": .345, "ACT-005": None}
    v = ok(mark(c, u, activity_id="ACT-009", height=3, breadth=9))
    assert v["measurements"][-1]["breadth"] == .23
    # a door written as 1.00 x 2.10 in a 230 wall takes out 1 x 0.23 x 2.1
    ok(c.post(u + "/items", json={"item_id": "D", "description": "door", "measure_as": "cum", "length": 1, "breadth": 2.1, "deduct": True, "activity_id": "ACT-009"}))
    assert ok(c.get(u))["preview"]["items"]["D"]["quantity"] == pytest.approx(-.483)


def test_every_activity_has_a_sheet_that_adds_up():
    state = {**boq.EMPTY, "rev": 0}
    for aid, act in boq.CATALOG.activities.items():
        s = plan.sheet(state, boq.preview(state), aid)
        assert sum(x["per_unit"] for x in s["cost"]) == pytest.approx(s["rate"]), aid
        for m in s["materials"]:
            row = plan.PRICES.get((m["material"], aid)) or plan.PRICES.get((m["material"], ""))
            assert row is None or row["unit"] == m["unit"], (aid, m["material"])


def test_sheet_follows_quantity_pace_and_price(drawn, people):
    c, u, p, _ = drawn
    ok(c.post(u + "/items", json={"item_id": "W", "description": "wall", "measure_as": "cum", "length": 10, "height": 3, "activity_id": "ACT-009"}))
    s = ok(c.get(p + "/activity/ACT-009"))
    assert s["quantity"] == 6.9 and s["duration"]["days"] == 2.8  # 6.9 / 2.5 a day
    assert next(m for m in s["materials"] if m["material"] == "bricks")["quantity"] == 3450
    s = ok(c.put(p + "/activity/ACT-009/pace", json={"output": 3.45, "crews": 2}))
    assert s["duration"]["days"] == 1.0
    s = ok(c.put(p + "/activity/ACT-009/price/bricks", json={"price": 10, "source": "quote"}))
    assert next(m for m in s["materials"] if m["material"] == "bricks")["cost_per_unit"] == 5000
    assert c.put(p + "/activity/ACT-009/price/gold", json={"price": 10, "source": "x"}).status_code == 404
    assert people["viewer"].put(p + "/progress/W", json={"percent": 50}).status_code == 403
    assert people["estimator"].put(p + "/progress/W", json={"percent": 50}).status_code == 403
    assert ok(people["engineer"].put(p + "/progress/W", json={"percent": 50}))["percent"] == 50
    assert ok(c.get(p + "/activity/ACT-009"))["duration"]["days_left"] == 0.5
    ok(c.delete(u + "/items/W"))
    assert ok(c.get(u))["progress"] == {}


def test_model_puts_scanned_items_on_their_outlines(drawn):
    c, u, p, pid = drawn
    ok(c.post(u + "/scan-accept", json={"page": 0, "items": ok(c.post(u + "/scan/0"))["suggestions"]}))
    ok(mark(c, u, activity_id="ACT-013"))
    m = ok(c.get(p + "/model"))
    at = {e["description"][:12]: e for e in m["elements"]}
    slab, wall = at["SLAB S1: RCC"], at["230mm brick "]
    assert slab["points"][0] == [pytest.approx(110 * m["scale"], abs=.01), pytest.approx(120 * m["scale"], abs=.01)]
    assert slab["base"] == 3 and wall["height"] == 3 and wall["base"] == 0
    assert any(e["how"] == "marked" for e in m["elements"])
    assert m["unplaced"] and len(m["unplaced"]) + len(m["elements"]) == len(m["progress"]["items"])
    assert not any(e["description"].startswith("Door") for e in m["elements"])
    assert ok(c.get(f"/api/projects/{pid}/mission"))["days_left"] > 0


def test_progress_does_not_undo_a_signature(people):
    from tests.test_platform import new
    eng, owner = people["engineer"], people["owner"]
    pid, u = new(eng)
    ok(eng.post(u + "/items", json={"item_id": "A", "description": "tiles", "measure_as": "sqm", "length": 2, "breadth": 2, "activity_id": "ACT-012"}))
    ask = ok(eng.post(u + "/signoff", json={"accept_sample_rates": True}))["pending_signoff"]
    ok(owner.post(f"/api/approvals/{ask}/decide", json={"approve": True}))
    assert ok(eng.put(f"/api/projects/{pid}/plan/progress/A", json={"percent": 100}))["percent"] == 100
    assert not ok(eng.get(u))["signed"]["changed"]


def test_model_opens_on_the_page_with_work(people):
    import pymupdf
    c = people["owner"]
    pid, u = new(c)
    doc = pymupdf.open(); doc.new_page(); doc.new_page()
    ok(c.post(u + "/drawing", files={"file": ("two.pdf", doc.tobytes())}))
    ok(c.post(u + "/scale", json={"page": 1, "points": [[0, 0], [100, 0]], "metres": 5}))
    ok(c.post(u + "/mark", json={"page_num": 1, "points": [[0, 0], [100, 0]], "kind": "line", "activity_id": "ACT-013"}))
    m = ok(c.get(f"/api/projects/{pid}/plan/model"))
    assert m["page"] == 1 and len(m["elements"]) == 1
