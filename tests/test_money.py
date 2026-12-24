"""Budget, quotes, orders, bills and the handover, up to one full run from the first words to the pack."""
import hashlib
import io
import json
import zipfile
from datetime import date

import pytest

from backend.modules import budget, handover
from spine_bills import match
from spine_procure.money import paise, rupees
from decimal import Decimal as D

TODAY = date.today().isoformat()


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- budget
def test_budget_by_hand():
    e = budget.estimate(budget.Inputs(area=1000, storeys=4, contingency=0, fees=False))
    core = 1000 * 24410
    assert e["total"] == round(core * (1 + (9 + 12.5 + 4 + 3.75 + 1.25 + 1.25) / 100))
    fees = budget.estimate(budget.Inputs(area=1000, storeys=4, contingency=0))
    assert fees["total"] == pytest.approx(e["total"] * 1.0275, abs=2)


def test_budget_storeys_height_and_level():
    get = lambda **k: {x["name"]: x["amount"] for x in budget.estimate(budget.Inputs(area=1500, contingency=0, **k))["lines"]}  # noqa: E731
    assert get(storeys=15)["Extra for more than six storeys"] == 100 * (6 * 123 + 3 * 246)  # the example printed in the CPWD list
    assert get(storeys=6).get("Extra for more than six storeys") is None
    assert get(height=3.6)["Floor height"] == 2 * 434 * 1500 and get(height=2.9)["Floor height"] == -434 * 1500
    a, b = (budget.estimate(budget.Inputs(area=1500, foundation=f, contingency=0, fees=False))["total"] for f in ("normal", "raft"))
    assert b - a == 1500 * 12765  # services are not a share of the raft
    assert budget.estimate(budget.Inputs(area=1500, index=110, contingency=0))["total"] == pytest.approx(1.1 * budget.estimate(budget.Inputs(area=1500, contingency=0))["total"], abs=2)
    with pytest.raises(ValueError):
        budget.Inputs(area=100, storeys=8, structure="composite")


def test_a_tower_is_not_the_size_of_its_flat(people, monkeypatch):
    from backend.core import db
    from backend.modules import boq
    c = people["owner"]
    base = f"/api/projects/{ok(c.post('/api/projects', json={'name': 'Tower'}))['id']}"
    brief = {"bhk": 2, "baths": 2, "width_mm": 9144, "depth_mm": 12192}
    ok(c.post(base + "/design/options", json=brief))
    ok(c.post(base + "/design/choose", json={**brief, "key": "asked"}))
    ok(c.post(f"{base}/boq/items", json={"item_id": "F1", "description": "Floor", "measure_as": "sqm", "length": 100, "breadth": 20, "activity_id": "ACT-012"}))
    load = boq.load
    monkeypatch.setattr(boq, "load", lambda con, pid: {**load(con, pid), "sheets": {"settings": None, "added": {"0": {}, "1": {}}}})
    with db.read() as con:
        assert budget.suggest(con, 1) == {"area": pytest.approx(2000, rel=.01), "storeys": 2}


# ---------------------------------------------------------------- matching a bill
def row(**k):
    return {"name": "Cement", "unit": "bag", "rate": 38000, "gst": D(18), "accepted": D(100), "billed": D(0), **k}


def bill(q=100, rate=38000, gst=18):
    return [{"line": 0, "quantity": D(str(q)), "rate": rate, "gst": D(str(gst))}]


def test_match_clean_and_each_problem():
    full = 100 * 38000 * 118 // 100
    m = match([row()], bill(), full)
    assert m["ok"] and m["fair"] == full == 4484000
    assert match([row()], bill(), full + 60)["ok"]  # rounded to a rupee
    m = match([row(accepted=D(90))], bill(), full)
    assert "only 90 was accepted" in m["problems"][0] and m["fair"] == 90 * 38000 * 118 // 100
    m = match([row()], bill(rate=40000), 100 * 40000 * 118 // 100)
    assert "Rs 400.00" in m["problems"][0] and m["fair"] == full
    m = match([row(billed=D(100))], bill(), full)
    assert m["fair"] == 0 and not m["ok"]
    assert not match([row(rate=None, gst=None)], bill(), full)["ok"]
    assert "GST" in match([row()], bill(gst=28), 100 * 38000 * 128 // 100)["problems"][0]
    assert "add up to" in match([row()], bill(), full + 50000)["problems"][0]
    assert "freight" in match([row()], bill(), full + 100, 100)["problems"][0]


def test_money_is_exact():
    assert paise(D("9.50")) == 950 and rupees(123456050) == "Rs 12,34,560.50" and rupees(5) == "Rs 0.05" and rupees(99900) == "Rs 999.00"


# ---------------------------------------------------------------- orders
@pytest.fixture
def job(people):
    c = people["owner"]
    base = f"/api/projects/{ok(c.post('/api/projects', json={'name': 'House', 'location': 'Pune'}))['id']}"
    ok(c.post(f"{base}/boq/items", json={"item_id": "W1", "description": "Wall", "measure_as": "cum", "length": 60, "height": 3, "activity_id": "ACT-009"}))
    a, b = (ok(c.post(base + "/site/vendors", json={"name": n}))["id"] for n in ("Shree Cement", "Patil Traders"))
    return c, base, people, a, b


LINE = {"material": "cement", "base": "kg", "unit": "bag", "per": 50, "quantity": 100, "rate": 380, "gst": 18}


def decide(c, base, action, approve=True, reason=""):
    a = next(x for x in ok(c.get(base + "/mission"))["approvals"] if x["action"].startswith(action) and x["status"] == "pending")
    return c.post(f"/api/approvals/{a['id']}/decide", json={"approve": approve, "reason": reason})


def test_quotes_compare_with_gst_in(job):
    c, base, people, a, b = job
    q = lambda v, rate, **k: ok(c.post(base + "/procure/quotes", json={"vendor": v, "material": "cement", "base": "kg", "unit": "bag", "per": 50, "rate": rate, **k}))  # noqa: E731
    q(a, 380, gst=18)
    q(b, 370, gst=28)
    got = ok(c.get(base + "/procure"))["quotes"]
    assert [(x["vendor"], x["best"]) for x in got] == [("Shree Cement", True), ("Patil Traders", False)]
    q(b, "350.50", gst=18, valid="2020-01-01")  # too old to win
    got = ok(c.get(base + "/procure"))["quotes"]
    assert len(got) == 2 and got[0]["vendor"] == "Shree Cement" and got[1]["old"] and got[1]["rate"] == 35050
    assert c.post(base + "/procure/quotes", json={"vendor": a, "material": "x", "base": "kg", "unit": "kg", "rate": "1.234"}).status_code == 422
    assert people["viewer"].post(base + "/procure/quotes", json={"vendor": a, "material": "x", "base": "kg", "unit": "kg", "rate": 1}).status_code == 403


def test_order_needs_a_second_person(job):
    c, base, people, a, b = job
    need = next(x for x in ok(c.get(base + "/procure"))["needs"] if x["material"] == "cement")
    assert need["unit"] == "bag" and need["buy"] > 0
    o = ok(c.post(base + "/procure/orders", json={"vendor": a, "lines": [LINE]}))["id"]
    other = ok(c.post(base + "/procure/orders", json={"vendor": b, "lines": [{**LINE, "material": "sand", "base": "cum", "unit": "cum", "per": 1}]}))["id"]  # two may wait at once
    v = ok(c.get(base + "/procure"))
    assert v["committed"] == 0 and next(x for x in v["needs"] if x["material"] == "cement")["coming"] == 100
    assert b"%PDF" == c.get(f"{base}/procure/orders/{o}.pdf").content[:4]
    d = {"order": o, "day": TODAY, "lines": [{"line": 0, "counted": 100}]}
    assert c.post(base + "/site/deliveries", json=d).status_code == 409
    assert c.delete(f"{base}/site/orders/{o}").status_code == 409
    ok(c.post(base + "/procure/quotes", json={"vendor": b, "material": "cement", "base": "kg", "unit": "bag", "per": 50, "rate": 372.5}))
    facts = next(x for x in ok(c.get(base + "/mission"))["approvals"] if x["action"] == f"order.approve:{o}")["facts"]
    assert len(facts) == 1 and "380.00 for 1 bag" in facts[0] and "Guide price" in facts[0] and "Patil Traders Rs 372.50" in facts[0]
    pid = base.split("/")[-1]
    assert ok(c.get("/api/approvals/waiting")) == {} and ok(people["engineer"].get("/api/approvals/waiting")) == {pid: 2} and ok(people["viewer"].get("/api/approvals/waiting")) == {}
    assert decide(c, base, f"order.approve:{o}").status_code == 403
    assert decide(people["estimator"], base, f"order.approve:{o}").status_code == 403
    ok(decide(people["engineer"], base, f"order.approve:{o}"))
    ok(decide(people["engineer"], base, f"order.approve:{other}", False, "Too dear"))
    v = ok(c.get(base + "/procure"))
    assert {x["id"]: x["status"] for x in v["orders"]} == {o: "open", other: "rejected"} and v["committed"] == 4484000
    ok(c.post(base + "/site/deliveries", json=d))
    assert c.post(base + "/site/deliveries", json={**d, "order": other}).status_code == 409


# ---------------------------------------------------------------- bills
def received(job, counted=100):
    c, base, people, a, _ = job
    o = ok(c.post(base + "/procure/orders", json={"vendor": a, "lines": [LINE]}))["id"]
    ok(decide(people["engineer"], base, "order.approve"))
    d = ok(c.post(base + "/site/deliveries", json={"order": o, "day": TODAY, "lines": [{"line": 0, "counted": counted}]}))["id"]
    return o, d


def test_bill_from_entry_to_paid(job):
    c, base, people, *_ = job
    o, d = received(job)
    b = {"order": o, "number": "INV-7", "day": TODAY, "lines": [{"line": 0, "quantity": 100, "rate": 380, "gst": 18}], "stated": 44840}
    assert ok(c.post(base + "/bills/check", json=b))["ok"]
    i = ok(c.post(base + "/bills", json=b))["id"]
    assert c.post(base + "/bills", json={**b, "number": "inv 7"}).status_code == 409  # the same bill typed another way
    assert c.post(f"{base}/bills/{i}/pay", json={"day": TODAY, "amount": 10}).status_code == 409
    assert c.post(f"{base}/bills/{i}/ask", json={"amount": 50000}).status_code == 400
    ok(c.post(f"{base}/bills/{i}/ask", json={"amount": 44840}))
    assert decide(c, base, "bill.certify").status_code == 403
    ok(decide(people["engineer"], base, "bill.certify"))
    assert people["engineer"].post(f"{base}/bills/{i}/pay", json={"day": TODAY, "amount": 10}).status_code == 403
    ok(c.post(f"{base}/bills/{i}/pay", json={"day": TODAY, "amount": 40000, "reference": "UTR1"}))
    assert c.post(f"{base}/bills/{i}/pay", json={"day": TODAY, "amount": 5000}).status_code == 400
    ok(c.post(f"{base}/bills/{i}/pay", json={"day": TODAY, "amount": 4840}))
    v = ok(c.get(base + "/bills"))
    assert v["totals"]["to_pay"] == 0 and v["bills"][0]["left"] == 0 and v["bills"][0]["match"]["ok"]
    assert c.post(f"{base}/site/deliveries/{d}/void", json={"reason": "typed twice"}).status_code == 409  # the paid bill needs it
    m = ok(c.get(base + "/mission"))["money"]
    assert (m["ordered"], m["billed"], m["paid"]) == (44840, 44840, 44840)


def test_bill_with_problems_needs_a_note_and_is_checked_again(job):
    c, base, people, *_ = job
    o, d = received(job, 90)
    b = {"order": o, "number": "9", "day": TODAY, "lines": [{"line": 0, "quantity": 100, "rate": 380, "gst": 18}], "stated": 44840}
    got = ok(c.post(base + "/bills", json=b))
    i, fair = got["id"], got["match"]["fair"] / 100
    assert fair == 40356 and c.post(f"{base}/bills/{i}/ask", json={"amount": fair}).status_code == 400
    ok(c.post(f"{base}/bills/{i}/ask", json={"amount": fair, "note": "Pay for 90 bags"}))
    ok(c.post(base + "/site/deliveries", json={"order": o, "day": TODAY, "lines": [{"line": 0, "counted": 10}]}))
    assert decide(people["engineer"], base, "bill.certify").status_code == 409  # the rest came in the meantime
    ok(decide(people["engineer"], base, "bill.certify", False, "Check again"))
    assert ok(c.get(base + "/bills"))["bills"][0]["match"]["ok"]
    ok(c.post(f"{base}/bills/{i}/cancel", json={"reason": "Vendor sends a new one"}))
    ok(c.post(base + "/bills", json={**b, "number": "9"}))  # a cancelled number may be used again


# ---------------------------------------------------------------- papers and handover
def paper(c, base, kind, text, name="p.txt"):
    return c.post(base + "/papers", files={"file": (name, text.encode() if isinstance(text, str) else text, "text/plain")}, data={"kind": kind})


def test_papers_and_snags(job):
    c, base, people, *_ = job
    i = ok(paper(c, base, "tests", "Cube test 28 days: 31.2 N/mm2"))["id"]
    assert paper(c, base, "tests", "Cube test 28 days: 31.2 N/mm2").status_code == 409
    assert paper(c, base, "tests", b"\xff\xfe\x00bad").status_code == 400 and paper(c, base, "tests", "x", "run.html").status_code == 400
    assert paper(c, base, "tests", "not a pdf", "a.pdf").status_code == 400 and paper(people["viewer"], base, "tests", "y").status_code == 403
    r = c.get(f"{base}/papers/{i}/file")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/plain") and "28 days" in r.text
    s = ok(c.post(base + "/handover/snags", json={"place": "Kitchen", "what": "Tile is loose"}))["id"]
    assert c.post(f"{base}/handover/snags/{s}", json={"to": "checked"}).status_code == 409
    for to in ("fixed", "open", "fixed", "checked"):
        ok(c.post(f"{base}/handover/snags/{s}", json={"to": to}))
    v = ok(c.get(base + "/handover"))
    assert v["snags"][0]["status"] == "checked" and len(v["snags"][0]["log"]) == 4
    assert next(x for x in v["checklist"] if x["kind"] == "tests")["ok"] and next(x for x in v["checklist"] if x["kind"] == "lift")["needed"] is None
    assert c.put(base + "/handover/papers/lift", json={"needed": False}).status_code == 400
    ok(c.put(base + "/handover/papers/lift", json={"needed": False, "reason": "No lift"}))
    assert next(x for x in ok(c.get(base + "/handover"))["checklist"] if x["kind"] == "lift")["ok"]


def test_from_first_words_to_handover(people):
    """Brief, plan, BOQ, sign-off, schedule, order, delivery, bill, payment, work done, papers, handover."""
    c, eng = people["owner"], people["engineer"]
    base = f"/api/projects/{ok(c.post('/api/projects', json={'name': 'Asha Villa'}))['id']}"
    brief = {"bhk": 2, "baths": 2, "width_mm": 9144, "depth_mm": 12192}
    ok(c.post(base + "/design/options", json=brief))
    ok(c.post(base + "/design/choose", json={**brief, "key": "asked"}))
    b = ok(c.get(base + "/budget"))
    assert b["suggest"]["area"] == pytest.approx(111.5, abs=.1) and b["estimate"] is None
    ok(c.put(base + "/budget", json={"area": b["suggest"]["area"]}))
    ok(c.post(base + "/design/to-boq", json={"version": 1, "accept_issues": True}))
    v = ok(c.get(base + "/boq"))
    for x in v["preview"]["boq"]:
        ok(c.post(f"{base}/boq/rates/{x['activity_id']}", json={"rate": x["rate"], "source": "Test quote"})) if x["is_sample"] else None
    ok(c.post(base + "/boq/signoff", json={"accept_sample_rates": True}))
    ok(decide(eng, base, "boq.signoff"))
    ok(c.put(base + "/schedule", json={"start": TODAY}))
    vendor = ok(c.post(base + "/site/vendors", json={"name": "Shree"}))["id"]
    n = next(x for x in ok(c.get(base + "/procure"))["needs"] if x["material"] == "cement")
    line = {k: n[k] for k in ("material", "base", "unit", "per")} | {"quantity": n["buy"], "rate": 380, "gst": 18}
    o = ok(c.post(base + "/procure/orders", json={"vendor": vendor, "lines": [line]}))["id"]
    ok(decide(eng, base, "order.approve"))
    assert next(x for x in ok(c.get(base + "/procure"))["needs"] if x["material"] == "cement")["buy"] == 0
    ok(c.post(base + "/site/deliveries", json={"order": o, "day": TODAY, "lines": [{"line": 0, "counted": n["buy"]}]}))
    total = round(n["buy"] * 380 * 1.18, 2)
    i = ok(c.post(base + "/bills", json={"order": o, "number": "A1", "day": TODAY, "lines": [{"line": 0, "quantity": n["buy"], "rate": 380, "gst": 18}], "stated": total}))["id"]
    ok(c.post(f"{base}/bills/{i}/ask", json={"amount": total}))
    ok(decide(eng, base, "bill.certify"))
    ok(c.post(f"{base}/bills/{i}/pay", json={"day": TODAY, "amount": total}))
    work = [{"task": t["key"], "activity_id": w["activity_id"], "quantity": w["left"]} for t in ok(c.get(base + "/site"))["tasks"] for w in t["work"] if w["left"] > 0]
    ok(c.put(f"{base}/site/report/{TODAY}", json={"work": work}))
    ok(c.post(f"{base}/site/report/{TODAY}/submit"))
    v = ok(c.get(base + "/handover"))
    assert [x["go"] for x in v["blockers"]] == ["bills", "bills"], v["blockers"]  # only papers are left
    assert c.post(base + "/handover/ask", json={}).status_code == 400
    draft = zipfile.ZipFile(io.BytesIO(c.get(base + "/handover/pack.zip").content))
    for k in handover.WANTED:
        if k in ("lift", "fire"):
            ok(c.put(f"{base}/handover/papers/{k}", json={"needed": False, "reason": "Small house"}))
        else:
            ok(paper(c, base, k, f"Paper for {k}"))
    assert ok(c.get(base + "/handover"))["blockers"] == []
    ok(c.post(base + "/handover/ask", json={}))
    assert decide(c, base, "handover.approve").status_code == 403
    ok(decide(eng, base, "handover.approve"))
    v = ok(c.get(base + "/handover"))
    assert v["done"] and not v["done"]["changed"]
    assert next(x for x in ok(c.get(base + "/mission"))["stages"] if x["id"] == "handover")["status"] == "done"
    z = zipfile.ZipFile(io.BytesIO(c.get(base + "/handover/pack.zip").content))
    names = set(z.namelist())
    assert {"1 Handover record.pdf", "2 BOQ/BOQ.xlsx", "3 Design/Plan version 1.dxf", f"4 Daily reports/DPR-{TODAY}.pdf", "8 Audit log.json"} <= names and len(names) > len(draft.namelist())
    listed = [x.split("  ", 1) for x in z.read("Fingerprints (SHA-256).txt").decode().splitlines()]
    assert len(listed) == len(names) - 1 and all(hashlib.sha256(z.read(n)).hexdigest() == h for h, n in listed)
    assert any(e["action"] == "project.handed_over" for e in json.loads(z.read("8 Audit log.json")))
    ok(c.post(base + "/handover/snags", json={"place": "Hall", "what": "Crack in plaster"}))
    v = ok(c.get(base + "/handover"))
    assert v["done"]["changed"] and v["blockers"] and ok(c.get(base + "/mission"))["chain"]["ok"]
