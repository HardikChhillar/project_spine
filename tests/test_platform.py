import io
import sqlite3

import openpyxl
import pymupdf
import pytest

from backend.core import audit, db
from backend.modules import rates


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def new(c, name="House"):
    pid = ok(c.post("/api/projects", json={"name": name}))["id"]
    return pid, f"/api/projects/{pid}/boq"


def test_access(app, people):
    from fastapi.testclient import TestClient
    assert TestClient(app).get("/api/projects").status_code == 401
    assert people["viewer"].post("/api/projects", json={"name": "x"}).status_code == 403
    assert people["owner"].post("/api/auth/setup", json={"username": "zzz", "name": "z", "password": "password-1"}).status_code == 409
    assert people["owner"].post("/api/projects", json={"name": "x"}, headers={"x-app": "0"}).status_code == 403


def test_sample_items_match_the_known_answer(people):
    pid, u = new(people["owner"])
    v = ok(people["owner"].post(u + "/sample-items"))
    # clay or fly ash brick? The engine asks instead of guessing.
    assert [r["item_id"] for r in v["preview"]["review"]] == ["M09", "M10", "M11", "M23"]
    for i, aid in (("M09", "ACT-009"), ("M10", "ACT-009"), ("M11", "ACT-010"), ("M23", "ACT-009")):
        v = ok(people["owner"].post(f"{u}/items/{i}/link", json={"activity_id": aid}))
    assert v["preview"]["review"] == []
    # the old engine's 276,200.87 plus M23: 2 x 0.23 x 3 cum at 7,200
    # and IS 1200 Part 12 takes the 2.1 sqm door off one plaster face, not two: 2.1 x 380 stays in
    assert v["preview"]["total"] == pytest.approx(276200.87 + 9936 + 798)
    pid2, u2 = new(people["owner"], "Other")  # a decision in one project must not leak into another
    assert len(ok(people["owner"].post(u2 + "/sample-items"))["preview"]["review"]) == 4


def test_scan_reads_one_slab_as_one(people):
    c = people["owner"]
    pid, u = new(c)
    ok(c.post(u + "/drawing/sample"))
    found = ok(c.post(u + "/scan/0"))["suggestions"]
    slab = next(s for s in found if s["description"].startswith("SLAB S1"))
    assert slab["nos"] == 1
    v = ok(c.post(u + "/scan-accept", json={"page": 0, "items": found}))
    assert len(v["measurements"]) == len(found) and v["preview"]["items"][v["measurements"][0]["item_id"]]["quantity"] == pytest.approx(2.7735)
    assert c.get(u + "/page/0").content[:4] == b"\x89PNG"
    pdf = c.get(u + "/report.pdf")  # includes items still in review
    assert pdf.status_code == 200 and len(pymupdf.open(stream=pdf.content, filetype="pdf")) > 1


def test_marked_shapes(people):
    c = people["owner"]
    pid, u = new(c)
    ok(c.post(u + "/drawing/sample"))
    box = [[0, 0], [100, 0], [100, 50], [0, 50]]
    assert c.post(u + "/mark", json={"page_num": 0, "kind": "area", "points": box, "activity_id": "ACT-012"}).status_code == 400
    ok(c.post(u + "/scale", json={"page": 0, "points": [[0, 0], [100, 0]], "metres": 10}))
    for aid in ("ACT-012", "ACT-011"):  # a floor, and a plastered face whose formula uses H
        v = ok(c.post(u + "/mark", json={"page_num": 0, "kind": "area", "points": box, "activity_id": aid}))
        assert v["preview"]["items"][v["measurements"][-1]["item_id"]]["quantity"] == pytest.approx(50)
    v = ok(c.post(u + "/mark", json={"page_num": 0, "kind": "line", "points": [[0, 0], [100, 0]], "activity_id": "ACT-009",
                                     "breadth": 0.23, "height": 3}))
    assert v["preview"]["items"][v["measurements"][-1]["item_id"]]["quantity"] == pytest.approx(6.9)
    # Correcting the scale measures drawn shapes again; a typed size and a count stay.
    ok(c.post(u + "/mark", json={"page_num": 0, "kind": "count", "points": [[5, 5], [9, 9]], "activity_id": "ACT-020"}))
    v = ok(c.post(u + "/mark", json={"page_num": 0, "kind": "area", "points": box, "activity_id": "ACT-012"}))
    typed = v["measurements"][-1]
    ok(c.put(f"{u}/items/{typed['item_id']}", json={**{k: typed[k] for k in ("description", "measure_as", "element_type", "nos", "breadth")}, "length": 33, "activity_id": "ACT-012"}))
    v = ok(c.post(u + "/scale", json={"page": 0, "points": [[0, 0], [100, 0]], "metres": 5}))
    assert [v["preview"]["items"][m["item_id"]]["quantity"] for m in v["measurements"]] == pytest.approx([12.5, 12.5, 3.45, 2, 33])
    assert [a["label"].rsplit(": ")[-1] for a in v["annotations"]["0"]][:3] == ["12.500 sqm", "12.500 sqm", "5.000 m"]
    v = ok(c.post(u + "/scale", json={"page": 0, "ratio_scale": 0.1}))  # and back again, without drift
    assert [v["preview"]["items"][m["item_id"]]["quantity"] for m in v["measurements"]] == pytest.approx([50, 50, 6.9, 2, 33])
    assert "0" not in v["scale_refs"]


def test_rate_conversion():
    assert rates.convert(10, "Sqft", "sqm")[0] == pytest.approx(107.64, abs=.01)
    assert rates.convert(100, "R.ft.", "m")[0] == pytest.approx(328.08, abs=.01)
    assert rates.convert(100, "Nos", "sqm") is None
    assert rates.convert(100, "sqft", "cum", 230, "a 115mm wall") is None


def test_rates_and_signoff_need_two_people(people):
    est, eng, owner = people["estimator"], people["engineer"], people["owner"]
    pid, u = new(est)
    ok(est.post(u + "/sample-items"))
    assert est.post(u + "/signoff", json={}).status_code == 409
    for i, aid in (("M09", "ACT-009"), ("M10", "ACT-009"), ("M11", "ACT-010"), ("M23", "ACT-009")):
        v = ok(est.post(f"{u}/items/{i}/link", json={"activity_id": aid}))
    check = v["checks"][0]["id"]
    assert est.post(u + "/waive", json={"check_id": check, "reason": "engineer agreed"}).status_code == 403
    for ch in v["checks"]:
        ok(eng.post(u + "/waive", json={"check_id": ch["id"], "reason": "two-way slab, checked"}))
    # the list only has 230 mm brick in 1:3 mortar, which is not the rate for 1:6
    assert ok(est.get(u + "/rates/ACT-009"))["suggestions"] == []
    s = ok(est.get(u + "/rates/ACT-012"))["suggestions"]
    assert "itrified" in s[0]["description"]
    v = ok(est.post(u + "/rates/ACT-012", json={"row": s[0]["row"]}))
    line = next(x for x in v["preview"]["boq"] if x["activity_id"] == "ACT-012")
    assert line["rate"] == s[0]["rate"] and not line["is_sample"]
    assert est.post(u + "/signoff", json={}).status_code == 409  # placeholder rates must be acknowledged
    ask = ok(eng.post(u + "/signoff", json={"accept_sample_rates": True}))["pending_signoff"]
    assert eng.post(f"/api/approvals/{ask}/decide", json={"approve": True}).status_code == 403
    assert est.post(f"/api/approvals/{ask}/decide", json={"approve": True}).status_code == 403
    ok(est.post(u + "/items", json={"description": "RCC M25 column", "measure_as": "cum", "length": .3, "breadth": .3, "height": 3}))
    assert owner.post(f"/api/approvals/{ask}/decide", json={"approve": True}).status_code == 409  # changed since asked
    ok(owner.post(f"/api/approvals/{ask}/decide", json={"approve": False, "reason": "changed"}))
    ask = ok(eng.post(u + "/signoff", json={"accept_sample_rates": True}))["pending_signoff"]
    ok(owner.post(f"/api/approvals/{ask}/decide", json={"approve": True}))
    v = ok(owner.get(u))
    assert v["signed"]["version"] == 1 and not v["signed"]["changed"]
    assert ok(est.delete(u + "/items/M01"))["signed"]["changed"]
    m = ok(owner.get(f"/api/projects/{pid}/mission"))
    assert m["chain"]["ok"] and m["stages"][1]["status"] == "active"


def test_tampering_is_noticed(people):
    new(people["owner"])
    with db.read() as con:
        assert audit.verify(con)["ok"]
        with pytest.raises(sqlite3.IntegrityError):
            con.execute("update audit set actor='x'")
        con.execute("drop trigger audit_no_update")
        con.execute("update audit set actor='x' where seq=2")
        assert audit.verify(con)["broken_at"] == 2


def test_csv_and_excel(people):
    c = people["owner"]
    pid, u = new(c)
    good = "item_id,description,measure_as,nos,length_m,breadth_m,height_m,sides,deduct\nA1,=1+1 RCC M25 slab,cum,1,2,3,0.1,,0\n"
    assert len(ok(c.post(u + "/import-csv", files={"file": ("a.csv", good)}))["measurements"]) == 1
    assert "line 2" in c.post(u + "/import-csv", files={"file": ("a.csv", good.replace("A1", "A2").replace("cum", "bags"))}).json()["detail"]
    wb = openpyxl.load_workbook(io.BytesIO(c.get(u + "/export.xlsx").content))
    assert wb["Measurements"]["B2"].value.startswith("'=")
