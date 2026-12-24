"""Floors read from a layered plan: the reader on a small drawing made here, then the BOQ, the simple tools and the tower."""
import time

import pymupdf
import pytest

from backend.modules import boq, sheets, tower
from sheet_reader import bill
from sheet_reader.read import read

MM = 50.0  # one point is 50 mm


def plan_pdf(path, pages=1, layers=True):
    """12 x 8 m room, 230 mm walls, four 600 mm columns, a 1.5 m window, a 1 m door, a WC. Grid at 12 m and 8 m."""
    doc = pymupdf.open()
    for _ in range(pages):
        page = doc.new_page(width=600, height=500)
        oc = {n: doc.add_ocg(f"X|{n}") if layers else 0 for n in ("WALL", "COLUMN 600 X 600", "WINDOW", "DOOR", "GRID TAGS", "TEXT", "FIXTURE")}
        x0, y0 = 100, 100
        p = lambda x, y: pymupdf.Point(x0 + x / MM, y0 + y / MM)  # noqa: E731

        def line(name, *pts):
            s = page.new_shape()
            for a, b in zip(pts, pts[1:]):
                s.draw_line(p(*a), p(*b))
            s.finish(width=.3, oc=oc[name], closePath=False)
            s.commit()
        for y in (0, 8000):  # level walls between columns, with a gap in each
            gap = (5000, 6500) if y == 0 else (4000, 5000)
            for off in (-115, 115):
                line("WALL", (300, y + off), (gap[0], y + off))
                line("WALL", (gap[1], y + off), (11700, y + off))
        for x in (0, 12000):
            for off in (-115, 115):
                line("WALL", (x + off, 300), (x + off, 7700))
        for off in (-60, 0, 60):
            line("WINDOW", (5000, off), (6500, off))
        line("DOOR", (4000, 8000), (4000, 7000))
        for i in range(8):
            line("DOOR", (4000 + i * 125, 7000 + i * 120), (4125 + i * 125, 7120 + i * 120))
        for x in (0, 12000):
            for y in (0, 8000):
                s = page.new_shape()
                s.draw_rect(pymupdf.Rect(p(x - 300, y - 300), p(x + 300, y + 300)))
                s.finish(oc=oc["COLUMN 600 X 600"], width=.3)
                s.commit()
        page.insert_text(p(5000, 4000), "LAB", fontsize=9, oc=oc["TEXT"])
        page.insert_text(p(4700, 4500), "11770 x 7770", fontsize=9, oc=oc["TEXT"])
        page.insert_text((200, 400), "GROUND FLOOR PLAN", fontsize=16, oc=oc["TEXT"])
    doc.save(path)
    return path


@pytest.fixture(scope="module")
def got(tmp_path_factory):
    return read(str(plan_pdf(tmp_path_factory.mktemp("p") / "plan.pdf")), 0, None)


def test_reads_scale_walls_openings_and_room(got):
    assert got["scale"]["mm_per_point"] == pytest.approx(MM, rel=.002)
    assert len(got["columns"]) == 4 and len(got["beams"]) == 4
    assert {o["kind"]: o["width"] for o in got["openings"]} == {"window": pytest.approx(1500, abs=15), "door": pytest.approx(1000, abs=15)}
    assert sum(w["mm"] for w in got["walls"]) == pytest.approx(2 * 7400 + 2 * 11400 - 2500, abs=60)
    room = next(r for r in got["rooms"] if r["said"])
    assert room["name"] == "LAB" and room["area"] == pytest.approx(11.77 * 7.77, rel=.02)


def test_bill_takes_openings_off_and_marks_guesses(got):
    s = sheets._settings(None)
    items = {i["code"]: i for i in bill.bill(got, s, "Ground floor")}
    assert items["C600x600"]["nos"] == 4 and items["C600x600"]["height"] == 4.0
    wall = next(i for c, i in items.items() if c.startswith("W") and i["group"] == "Walls")
    off = next(i for c, i in items.items() if c.startswith("D") and i["group"] == "Walls")
    assert wall["length"] == pytest.approx(35.1, abs=.1) and off["deduct"] and off["length"] == pytest.approx(1.5 * 1.5 + 1 * 2.1, abs=.02)
    assert all(i["how"] == "allowance" for i in items.values() if i["group"] == "Electrical")
    s["include"]["electrical"] = False
    assert not any(i["group"] == "Electrical" for i in bill.bill(got, s, "Ground floor"))


def attach(c, tmp_path, pages=1, layers=True):
    pid = c.post("/api/projects", json={"name": "Block"}).json()["id"]
    f = plan_pdf(tmp_path / "up.pdf", pages, layers)
    assert c.post(f"/api/projects/{pid}/boq/drawing", files={"file": ("plan.pdf", f.read_bytes(), "application/pdf")}).status_code == 200
    return pid


def wait(c, pid):
    r = c.post(f"/api/projects/{pid}/sheets/read", json={})
    assert r.status_code == 200
    for _ in range(120):
        v = c.get(f"/api/projects/{pid}/sheets").json()
        if all(f["status"] in ("read", "failed") for f in v["floors"]):
            return v
        time.sleep(.5)
    raise AssertionError("not read in time")


def test_floors_to_boq_and_back(people, tmp_path, monkeypatch):
    monkeypatch.setattr(sheets, "helper", lambda: None)
    c = people["owner"]
    pid = attach(c, tmp_path, 2)
    u = f"/api/projects/{pid}"
    v = wait(c, pid)
    assert [f["ready"] for f in v["floors"]] == [True, True] and v["ask"]["openings"]
    s = v["settings"]
    before = c.get(u + "/boq").json()
    p = c.post(u + "/sheets/preview", json={"pages": [0, 1], "settings": s}).json()
    assert p["total"] > 0 and {"Frame", "Walls", "Finishes", "Electrical"} <= {r["group"] for r in p["rows"]}
    assert c.get(u + "/boq").json()["rev"] == before["rev"]  # a preview saves nothing
    assert people["viewer"].post(u + "/sheets/add", json={"pages": [0], "settings": s}).status_code == 403

    b = c.post(u + "/sheets/add", json={"pages": [0, 1], "settings": s}).json()
    assert b["preview"]["total"] == pytest.approx(p["total"]) and not b["preview"]["review"]
    n = len(b["measurements"])
    c.put(u + "/plan/progress/SH1-C600x600", json={"percent": 50})
    b = c.post(u + "/sheets/add", json={"pages": [0], "settings": {**s, "storey": 3.5, "wall_height": 3}}).json()
    assert len(b["measurements"]) == n and b["progress"]["SH1-C600x600"]["percent"] == 50  # replaced, not doubled
    assert next(m for m in b["measurements"] if m["item_id"] == "SH1-C600x600")["height"] == 3.5

    t = c.get(u + "/tower").json()
    assert [f["level"] for f in t["floors"]] == [0, 3.5] and all(f["added"] and not f["ghost"] for f in t["floors"])
    assert {e["trade"] for e in t["floors"][0]["elements"]} >= {"Frame", "Walls", "Doors and windows"}
    assert sum(x["amount"] for x in t["flow"]) == pytest.approx(b["preview"]["total"], abs=1)
    assert c.get(u + "/plan/model?page=0").status_code == 200 and c.get(u + "/boq/report.pdf").content[:4] == b"%PDF"

    b = c.delete(u + "/sheets/1").json()
    assert "1" not in b["sheets"]["added"] and not any(m["item_id"].startswith("SH2-") for m in b["measurements"])
    b = c.post(u + "/boq/undo", json={"rev": b["rev"]}).json()
    assert len(b["measurements"]) == n and "1" in b["sheets"]["added"]
    b = c.delete(u + "/boq/marks/0").json()
    assert not any(m["item_id"].startswith("SH1-") for m in b["measurements"]) and "0" not in b["sheets"]["added"]


def test_settings_are_checked(people, tmp_path, monkeypatch):
    monkeypatch.setattr(sheets, "helper", lambda: None)
    c = people["owner"]
    pid = attach(c, tmp_path)
    s = wait(c, pid)["settings"]
    post = lambda x: c.post(f"/api/projects/{pid}/sheets/preview", json={"pages": [0], "settings": {**s, **x}}).status_code  # noqa: E731
    assert post({"wall_height": 5}) == 400 and post({"beam_depth": 100}) == 400 and post({"storey": 99}) == 422
    assert post({"openings": {"door|1000": {"width": 1000, "height": 2100, "sill": 0, "activity": "ACT-018"}}}) == 400
    assert post({"openings": {"door|1000": {"width": 1000, "height": 2100, "sill": 0, "activity": ""}}}) == 200


def test_plain_pdf_is_said_to_have_no_layers(people, tmp_path, monkeypatch):
    monkeypatch.setattr(sheets, "helper", lambda: None)
    c = people["owner"]
    pid = attach(c, tmp_path, layers=False)
    f = wait(c, pid)["floors"][0]
    assert f["status"] == "read" and not f["layered"] and not f["ready"]
    assert c.post(f"/api/projects/{pid}/sheets/add", json={"pages": [0], "settings": sheets._settings(None)}).status_code == 409


def test_simple_tools(people):
    c = people["owner"]
    pid = c.post("/api/projects", json={"name": "Simple"}).json()["id"]
    u = f"/api/projects/{pid}"
    c.post(u + "/boq/drawing/sample")
    go = lambda **x: c.post(u + "/sheets/simple", json={"page": 0, **x})  # noqa: E731
    wall = dict(kind="wall", points=[[100, 100], [300, 100]], activity_id="ACT-009", height=3, plaster=True, paint=True)
    c.post(u + "/boq/scale", json={"page": 0, "ratio_scale": .05})
    assert go(kind="opening", points=[[200, 100]], activity_id="ACT-017", width=1.5, height=1.2, sill=.9).status_code == 400  # no wall yet
    b = go(**wall).json()
    assert [m["length"] for m in b["measurements"]] == [10, 10, 10]
    assert go(kind="opening", points=[[200, 103]], activity_id="ACT-017", width=1.5, height=1.2, sill=2.5).status_code == 400  # above the wall
    b = go(kind="opening", points=[[200, 103]], activity_id="ACT-017", width=1.5, height=1.2, sill=.9).json()
    q = {x["activity_id"]: x["quantity"] for x in b["preview"]["boq"]}
    assert q["ACT-009"] == pytest.approx(10 * 3 * .23 - 1.5 * 1.2 * .23, abs=.01) and q["ACT-017"] == pytest.approx(1.8)
    assert q["ACT-011"] == pytest.approx(60 - 1.8, abs=.01)  # under 3 sqm: one face only
    b = go(kind="frame", points=[[100, 300], [200, 300], [300, 300]], column=[.4, .4], beam=[.3, .6], height=4, formwork=True).json()
    q = {x["activity_id"]: x["quantity"] for x in b["preview"]["boq"]}
    assert q["ACT-004"] == pytest.approx(3 * .16 * 4) and q["ACT-005"] == pytest.approx((10 - .8) * .18, abs=.001)
    b = c.post(u + "/boq/scale", json={"page": 0, "ratio_scale": .06}).json()
    q = {x["activity_id"]: x["quantity"] for x in b["preview"]["boq"]}
    assert q["ACT-005"] == pytest.approx((12 - .8) * .18, abs=.001) and q["ACT-017"] == pytest.approx(1.8)  # a typed window keeps its size
    b = c.post(u + "/boq/undo", json={"rev": b["rev"]}).json()
    assert c.post(u + "/boq/undo", json={"rev": b["rev"]}).json()["preview"]["total"] < b["preview"]["total"]


def test_floors_line_up_by_their_columns():
    base = [(0, 0), (6, 0), (12, 0), (0, 8), (6, 8)]
    assert tower.shift(base, [(x + 3.1, y - 2) for x, y in base[1:]] + [(40, 40)]) == pytest.approx((-3.1, 2), abs=.02)


def test_page_picture_is_kept(people, tmp_path):
    c = people["owner"]
    pid = attach(c, tmp_path)
    u = f"/api/projects/{pid}/boq"
    file = c.get(u).json()["drawing"]["file"]
    r = c.get(f"{u}/page/0?zoom=1&file={file}")
    assert r.headers["x-page-width"] == "600.000" and "immutable" in r.headers["cache-control"]
    assert c.get(f"{u}/page/0?zoom=1").headers["cache-control"] == "no-store"
    assert len(list(boq.cache_dir("pages").iterdir())) == 1


def test_without_layers_the_pens_tell_what_a_line_is(tmp_path):
    """The same room, its walls and columns drawn with a heavy pen and no layers at all."""
    from sheet_reader import read as reader
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=500)
    p = lambda x, y: pymupdf.Point(100 + x / MM, 100 + y / MM)  # noqa: E731

    def line(width, *pts):
        for a, b in zip(pts, pts[1:]):
            page.draw_line(p(*a), p(*b), width=width)
    for off in (-115, 115):
        line(.9, (300, off), (5000, off))
        line(.9, (6500, off), (11700, off))
        line(.9, (300, 8000 + off), (11700, 8000 + off))
        for x in (0, 12000):
            line(.9, (x + off, 300), (x + off, 7700))
    for off in (-60, 0, 60):
        line(.2, (5000, off), (6500, off))
    for n in range(12):  # a table with thin parallel lines, as far apart as a wall is thick
        line(.2, (3000, 3000 + n * 200), (6000, 3000 + n * 200))
    for x in (0, 12000):
        for y in (0, 8000):
            page.draw_rect(pymupdf.Rect(p(x - 300, y - 300), p(x + 300, y + 300)), width=.9)
    doc.save(tmp_path / "pens.pdf")
    bare = reader.read(str(tmp_path / "pens.pdf"), 0, None)
    assert not bare["by_pen"] and bare["walls"] == []  # no scale, no guess
    got = reader.read(str(tmp_path / "pens.pdf"), 0, None, MM)
    assert not got["layered"] and got["by_pen"] and len(got["columns"]) == 4
    assert sum(w["mm"] for w in got["walls"]) == pytest.approx(2 * 7400 + 11400 + 4700 + 5200, rel=.02)
    assert [(o["kind"], round(o["width"], -1)) for o in got["openings"]] == [("window", 1500)]


def test_beams_the_plan_does_not_draw_can_be_left_out(got):
    s = sheets._settings(None)
    assert got["beams"] and not any(b["drawn"] for b in got["beams"])
    work = lambda s: {i["activity_id"] for i in sheets.bill.bill(got, s, "Ground floor")}  # noqa: E731
    assert "ACT-005" in work(s) and "ACT-005" not in work({**s, "undrawn_beams": False})
