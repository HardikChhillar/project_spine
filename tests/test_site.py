"""Schedule, daily reports, deliveries, vendor alerts, and Kaya's local tools."""
import io
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pymupdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from backend import ROOT
from backend.modules import phone, schedule, site
from kaya import check, count, eyes, slip

TODAY = date.today().isoformat()
MODEL = ROOT / "data" / "models" / "kaya-eyes.onnx"


@pytest.fixture(autouse=True)
def built(monkeypatch):
    path = eyes.helper(ROOT / "data" / "bin")  # built once, not once for each test
    monkeypatch.setattr(site, "program", lambda: path)


@pytest.fixture
def job(people):
    c = people["owner"]
    pid = c.post("/api/projects", json={"name": "House"}).json()["id"]
    rows = [("ACT-004", "cum", 4, .3, 3), ("ACT-006", "cum", 12, 10, .15), ("ACT-009", "cum", 60, None, 3), ("ACT-009", "cum", 30, None, 3), ("ACT-011", "sqm", 60, None, 3)]
    for n, (aid, unit, length, breadth, height) in enumerate(rows):
        r = c.post(f"/api/projects/{pid}/boq/items", json={"item_id": f"T{n}", "description": f"Test {n}", "measure_as": unit, "length": length, "breadth": breadth, "height": height, "activity_id": aid})
        assert r.status_code == 200, r.text
    return c, f"/api/projects/{pid}", people


def shot(colour=(120, 90, 60), text="", exif=None, size=(640, 480)):
    im = Image.new("RGB", size, colour)
    if text:
        ImageDraw.Draw(im).text((30, 30), text, fill="white", font_size=48)
    out = io.BytesIO()
    im.save(out, "JPEG", **({"exif": exif} if exif else {}))
    return out.getvalue()


def send(c, base, data=None, kind="work", day=TODAY):
    return c.post(f"{base}/site/photos", files={"file": ("a.jpg", data or shot(), "image/jpeg")}, data={"kind": kind, "day": day})


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- schedule
def test_schedule_orders_work_and_dates(job):
    c, base, _ = job
    v = ok(c.get(base + "/schedule"))
    t = {x["stage"]: x for x in v["tasks"]}
    assert v["ends"] is None and v["days"] > 0 and any(x["critical"] for x in v["tasks"])
    for x in v["tasks"]:
        for n in x["need"]:
            first = next(y for y in v["tasks"] if y["key"] == n["key"])
            assert x["start"] >= first["finish"] + n["wait"]
        assert x["critical"] == (x["spare"] == 0)
    assert t["plaster"]["start"] >= t["walls"]["finish"]
    monday = "2027-01-04"
    v = ok(c.put(base + "/schedule", json={"start": monday, "off": [6], "holidays": ["2027-01-05"]}))
    assert min(x["starts"] for x in v["tasks"]) == monday
    days = [date.fromisoformat(d) for x in v["tasks"] for d in (x["starts"], x["ends"])]
    assert all(d.weekday() != 6 and d.isoformat() != "2027-01-05" for d in days)


def test_critical_path_by_hand():
    task = lambda k, need: {"key": k, "need": [{"key": a, "wait": w} for a, w in need]}  # noqa: E731
    start, finish, end = schedule.walk([task("a", []), task("b", [("a", 0)]), task("c", [("a", 5)]), task("d", [("b", 0), ("c", 0)])], {"a": 2, "b": 4, "c": 1, "d": 3}, {})
    assert (start["c"], finish["c"], start["d"], end) == (7, 8, 8, 11)


def test_fit_reaches_the_date_or_says_so(job):
    c, base, _ = job
    assert c.post(base + "/schedule/fit", json={"finish": "2027-06-01"}).status_code == 400  # no start yet
    before = ok(c.put(base + "/schedule", json={"start": "2027-01-04"}))
    want = date.fromisoformat("2027-01-04") + (date.fromisoformat(before["ends"]) - date.fromisoformat("2027-01-04")) * 0.8
    v = ok(c.post(base + "/schedule/fit", json={"finish": want.isoformat()}))
    assert v["met"] == (v["ends"] <= want.isoformat()) and v["days"] <= before["days"]
    assert ok(c.post(base + "/schedule/fit", json={"finish": "2027-01-05"}))["met"] is False


def test_task_edit_baseline_and_rights(job):
    c, base, people = job
    v = ok(c.put(base + "/schedule", json={"start": "2027-01-04"}))
    first = next(x for x in v["tasks"] if x["critical"])
    ok(c.post(base + "/schedule/baseline", json={}))
    w = ok(c.put(f"{base}/schedule/task/{first['key']}", json={"days": first["days"] + 10}))
    assert w["days"] == v["days"] + 10 and next(x for x in w["tasks"] if x["key"] == first["key"])["slip"] == 10
    assert ok(c.put(f"{base}/schedule/task/{first['key']}", json={}))["days"] == v["days"]
    assert c.put(f"{base}/schedule/task/no-such", json={"days": 2}).status_code == 404
    assert people["viewer"].put(base + "/schedule", json={"start": TODAY}).status_code == 403
    assert c.put(base + "/schedule", json={"off": [0, 1, 2, 3, 4, 5, 6]}).status_code in (400, 422)


# ---------------------------------------------------------------- photos
def test_photo_is_cleaned_and_cannot_be_added_twice(job):
    c, base, people = job
    ex = Image.Exif()
    ex[0x010F] = "SecretCam"
    ex.get_ifd(0x8825)[1] = "N"
    raw = shot(text="LEVEL 2", exif=ex)
    p = ok(send(c, base, raw))["photo"]
    kept = c.get(f"{base}/site/photos/{p['id']}.jpg").content
    assert b"SecretCam" in raw and b"SecretCam" not in kept and not Image.open(io.BytesIO(kept)).getexif()
    assert send(c, base, raw).status_code == 409
    assert send(c, base, b"not a photo at all").status_code == 400
    assert send(people["viewer"], base, shot((1, 2, 3))).status_code == 403
    assert Image.open(io.BytesIO(c.get(f"{base}/site/photos/{p['id']}.jpg?small=1").content)).width <= 420
    assert ok(c.delete(f"{base}/site/photos/{p['id']}"))["ok"] and c.get(f"{base}/site/photos/{p['id']}.jpg").status_code == 404


def test_suggestion_uses_looks_and_schedule():
    t = lambda k, stage, state: {"key": k, "name": stage, "floor": "0", "floor_name": "Ground floor", "stage": stage, "state": state, "percent": 0}  # noqa: E731
    tasks = [t("a", "walls", "next"), t("b", "plaster", "now"), t("c", "paint", "done")]
    photo = {"words": [], "like": {"work": {"walls": .9, "plaster": .05}}}
    assert site.suggest(photo, tasks)[0]["task"] == "a"
    assert [x["task"] for x in site.suggest({"words": [], "like": None}, tasks)] == ["b"]


def test_faces_are_hidden():
    im = Image.fromarray(np.random.default_rng(0).integers(0, 255, (200, 200, 3), dtype=np.uint8))
    before = np.asarray(im).copy()
    eyes.hide_faces(im, [[50, 50, 100, 100]])
    after = np.asarray(im)
    assert after[60:90, 60:90].std() < before[60:90, 60:90].std() / 3 and (after[150:, 150:] == before[150:, 150:]).all()


# ---------------------------------------------------------------- daily report
def report(c, base, share=.5, **more):
    t = next(x for x in ok(c.get(base + "/site"))["tasks"] if x["work"][0]["left"] > 0)
    w = t["work"][0]
    body = {"work": [{"task": t["key"], "activity_id": w["activity_id"], "quantity": w["left"] * share}], "labour": [{"trade": "Mason", "count": 4}], **more}
    return t, w, body


def now(c, base, t, w):
    return next(x for x in next(y for y in ok(c.get(base + "/site"))["tasks"] if y["key"] == t["key"])["work"] if x["activity_id"] == w["activity_id"])


def test_report_moves_progress_exactly_and_can_be_taken_back(job):
    c, base, _ = job
    p = ok(send(c, base))["photo"]["id"]
    t, w, body = report(c, base, photos=[p], weather="Clear", delays="Rain <b>stopped</b> work")
    ok(c.put(f"{base}/site/report/{TODAY}", json=body))
    assert now(c, base, t, w)["left"] == w["left"]  # a draft changes nothing
    r = ok(c.post(f"{base}/site/report/{TODAY}/submit"))
    assert r["status"] == "submitted" and r["percent"] > 0
    assert now(c, base, t, w)["left"] == pytest.approx(w["left"] / 2, rel=1e-3)
    assert ok(c.get(base + "/schedule"))["actual"] == [{"day": TODAY, "percent": r["percent"]}]
    m = ok(c.get(base + "/mission"))
    assert m["site"]["today"] == "submitted" and m["site"]["workers"] == 4 and m["times"]["percent"] == r["percent"]
    assert c.put(f"{base}/site/report/{TODAY}", json=body).status_code == 409 and c.delete(f"{base}/site/photos/{p}").status_code == 409
    text = "".join(page.get_text() for page in pymupdf.open(stream=c.get(f"{base}/site/report/{TODAY}.pdf").content))
    assert "Daily progress report" in text and "Rain <b>stopped</b> work" in text and "Mason" in text
    ok(c.post(f"{base}/site/report/{TODAY}/take-back", json={"reason": "wrong quantity"}))
    assert now(c, base, t, w)["left"] == pytest.approx(w["left"])


def test_report_limits(job):
    c, base, people = job
    t, w, body = report(c, base, share=1.5)
    ok(c.put(f"{base}/site/report/{TODAY}", json=body))
    r = c.post(f"{base}/site/report/{TODAY}/submit")
    assert r.status_code == 400 and "left in the BOQ" in r.json()["detail"] and now(c, base, t, w)["left"] == w["left"]
    ok(c.put(f"{base}/site/report/{TODAY}", json=report(c, base, share=1)[2]))
    ok(c.post(f"{base}/site/report/{TODAY}/submit"))
    assert now(c, base, t, w)["left"] == 0
    ahead = (date.today() + timedelta(1)).isoformat()
    ok(c.put(f"{base}/site/report/{ahead}", json={"labour": [{"trade": "Mason", "count": 1}]}))
    assert c.post(f"{base}/site/report/{ahead}/submit").status_code == 400
    assert people["estimator"].put(f"{base}/site/report/{TODAY}", json={}).status_code == 403


# ---------------------------------------------------------------- deliveries
@pytest.fixture
def order(job):
    c, base, _ = job
    v = ok(c.post(base + "/site/vendors", json={"name": "Shree Cement", "phone": "98765 43210", "email": "a@b.in"}))["id"]
    return ok(c.post(base + "/site/orders", json={"vendor": v, "lines": [{"material": "cement", "base": "kg", "unit": "bag", "per": 50, "quantity": 200}]}))["id"]


def test_short_and_damaged_delivery_writes_an_alert(job, order):
    c, base, _ = job
    p = ok(send(c, base, kind="delivery"))["photo"]["id"]
    d = {"order": order, "day": TODAY, "challan": "C-9", "lines": [{"line": 0, "slip": 120, "counted": 110, "damaged": 6, "note": "torn"}], "photos": [p]}
    seen = ok(c.post(base + "/site/deliveries/check", json=d))
    assert [x["kind"] for x in seen["problems"]] == ["short", "damaged"] and seen["checks"] == {"item": True, "quantity": False, "condition": False}
    assert ok(c.get(base + "/site"))["deliveries"] == []  # checking saves nothing
    got = ok(c.post(base + "/site/deliveries", json=d))
    v = ok(c.get(base + "/site"))
    s = v["stock"][0]
    assert (s["accepted"], s["coming"], s["on_hand"]) == (104 * 50, 96 * 50, 104 * 50)
    a = v["alerts"][0]
    assert a["id"] == got["alert"] and "Short by 10 bag" in a["message"] and "6 bag damaged (torn)" in a["message"] and a["status"] == "open"
    assert c.post(base + "/site/deliveries", json=d).status_code == 409  # the same slip again
    assert len(ok(c.get(base + "/mission"))["site"]["alerts"]) == 1
    ok(c.post(f"{base}/site/alerts/{a['id']}", json={"did": "sent", "via": "WhatsApp"}))
    ok(c.post(f"{base}/site/alerts/{a['id']}", json={"did": "settled", "note": "replaced"}))
    assert c.post(f"{base}/site/alerts/{a['id']}", json={"did": "sent"}).status_code == 409
    ok(c.post(f"{base}/site/deliveries/{got['id']}/void", json={"reason": "wrong entry"}))
    assert ok(c.get(base + "/site"))["stock"][0]["accepted"] == 0
    assert ok(c.get(base + "/audit"))["chain"]["ok"]


def test_good_delivery_closes_the_order_and_work_uses_stock(job, order):
    c, base, _ = job
    r = ok(c.post(base + "/site/deliveries", json={"order": order, "day": TODAY, "lines": [{"line": 0, "slip": 200, "counted": 200}]}))
    assert r["alert"] is None and r["verdict"]["ok"] and r["verdict"]["complete"]
    v = ok(c.get(base + "/site"))
    assert v["orders"][0]["status"] == "received" and v["stock"][0]["on_hand"] == 10000
    walls = next((t, w) for t in v["tasks"] for w in t["work"] if "masonry" in w["name"].lower() and w["left"])
    ok(c.put(f"{base}/site/report/{TODAY}", json={"work": [{"task": walls[0]["key"], "activity_id": walls[1]["activity_id"], "quantity": walls[1]["left"] / 2}]}))
    ok(c.post(f"{base}/site/report/{TODAY}/submit"))
    s = ok(c.get(base + "/site"))["stock"][0]
    assert s["used"] > 0 and s["on_hand"] == pytest.approx(10000 - s["used"], abs=.02)


def test_delivery_rules():
    o = [{"name": "Bricks", "unit": "nos", "quantity": 1000, "before": 900}]
    v = check.verify(o, [{"line": 0, "slip": 300, "counted": 300, "damaged": 0}], [{"name": "Blocks", "quantity": 5, "unit": "nos"}])
    assert [p["kind"] for p in v["problems"]] == ["over", "wrong"] and not v["checks"]["item"]
    assert check.verify(o, [{"line": 0, "slip": 100, "counted": 99, "damaged": 0}], [])["ok"]  # inside 2%
    assert not check.verify(o, [{"line": 0, "slip": 100, "counted": 90, "damaged": 0}], [])["ok"]


def test_order_rights_and_input(job, order):
    c, base, people = job
    assert people["estimator"].post(base + "/site/orders", json={"vendor": 1, "lines": [{"material": "sand", "base": "cum", "unit": "cum", "quantity": 1}]}).status_code == 403
    d = {"order": order, "day": TODAY, "lines": [{"line": 0, "counted": 5, "damaged": 9}]}
    assert c.post(base + "/site/deliveries", json=d).status_code == 422
    assert c.post(base + "/site/deliveries", json={**d, "lines": [{"line": 4, "counted": 5}]}).status_code == 400
    assert c.post(base + "/site/deliveries", json={**d, "lines": []}).status_code == 400
    assert c.post(base + "/site/vendors", json={"name": "X", "email": "a@b.in?bcc=c@d.in"}).status_code == 422


# ---------------------------------------------------------------- Kaya's tools
def test_counts_bags_that_look_alike():
    rng, im = np.random.default_rng(1), Image.new("RGB", (1200, 900), (90, 80, 70))
    d = ImageDraw.Draw(im)
    for r in range(9):
        for k in range(6):
            x, y = 60 + k * 180 + int(rng.integers(-4, 5)), 40 + r * 92 + int(rng.integers(-4, 5))
            d.rounded_rectangle((x, y, x + 165, y + 80), 18, (196 + int(rng.integers(-15, 15)), 186, 170))
            d.text((x + 50, y + 30), "CEMENT 53", fill=(40, 60, 150))
    noisy = Image.fromarray(np.clip(np.asarray(im, float) + rng.normal(0, 9, (900, 1200, 1)), 0, 255).astype("uint8"))
    assert abs(sum(p["score"] >= .6 for p in count.alike(noisy, (58, 38, 228, 123))) - 54) <= 1
    with pytest.raises(ValueError, match="too small"):
        count.alike(noisy, (58, 38, 90, 48))
    with pytest.raises(ValueError):
        count.alike(Image.new("RGB", (400, 400), "grey"), (10, 10, 90, 90))


def test_slip_rows_follow_their_headings():
    w = lambda t, x, y, n=80: {"text": t, "box": [x, y, x + n, y + 20]}  # noqa: E731
    words = [w("Challan No.: C/77", 10, 10, 160), w("MH 12 AB 1234", 300, 10), w("Date: 05/11/2026", 500, 10), w("P.O. No: PO-1-002", 10, 40), w("Material", 60, 100), w("Quantity", 300, 100), w("Damaged", 450, 100), w("Rate", 600, 100),
             w("1", 10, 140, 10), w("OPC Cement 53", 60, 140, 140), w("120 Bags", 300, 140), w("4", 470, 140, 20), w("380", 610, 140, 40)]
    r = slip.read(words, [{"name": "Sand"}, {"name": "Cement"}])
    assert (r["challan"], r["vehicle"], r["date"], r["order"]) == ("C/77", "MH 12 AB 1234", "2026-11-05", "PO-1-002")
    assert r["rows"] == [{"line": 1, "says": "OPC Cement 53", "quantity": 120, "damaged": 4, "accepted": None, "unit": "bag"}]


@pytest.mark.skipif(not MODEL.is_file(), reason="the recognition model is not downloaded")
def test_recognition_runs_and_plain_photo_is_not_site_work():
    got = eyes.recognise(Image.new("RGB", (640, 480), "white"), MODEL)
    assert sum(got["work"].values()) == pytest.approx(1, abs=.02) and eyes.damage(Image.new("RGB", (640, 480)), None, MODEL) is None
    assert eyes.looks_like("fly_ash_brick") == "bricks" and eyes.looks_like("swr_pipe_110") == "pipes" and eyes.looks_like("lime") is None


# ---------------------------------------------------------------- phone link
def test_phone_link_takes_photos_and_nothing_else(job, monkeypatch):
    c, base, people = job
    monkeypatch.setattr(phone, "address", lambda: "127.0.0.1")
    monkeypatch.setattr(phone, "PORT", 8197)
    assert people["viewer"].post(base + "/site/phone").status_code == 403
    on = ok(c.post(base + "/site/phone"))
    try:
        path = on["url"].split("8197", 1)[1]
        assert on["on"] and "<svg" in on["qr"] and ok(people["engineer"].get(base + "/site"))["phone"] == {"on": False}
        with TestClient(phone.small) as p:
            assert p.get(path).status_code == 200 and p.get("/p/wrong").status_code == 404
            assert p.get("/api/projects").status_code == 404 and p.get("/").status_code == 404
            f = {"file": ("a.jpg", shot((9, 99, 9)), "image/jpeg")}
            assert p.post(path + "/photo", files=f).status_code == 403  # another website cannot post
            assert p.post(path + "/photo", files=f, headers={"x-app": "1"}).json()["count"] == 1
            assert [x["source"] for x in ok(c.get(base + "/site/photos?after=0"))] == ["phone"]
            ok(c.delete(base + "/site/phone"))
            assert p.get(path).status_code == 404
    finally:
        phone.close()
