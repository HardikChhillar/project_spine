import io
import json

import pytest
from PIL import Image

from backend.core import web
from backend.modules import interior
from tests.test_design import FLAT, PUNE, ok


@pytest.fixture
def flat(people):
    c = people["owner"]
    u = f"/api/projects/{ok(c.post('/api/projects', json={'name': 'Flat'}))['id']}"
    ok(c.put(u + "/place", json=PUNE)) if c.put(u + "/place", json=PUNE).status_code == 200 else None
    r = ok(c.post(u + "/design/change", json={"version": 0, "steps": [[{"do": "layout", **{k: FLAT[k] for k in ("bhk", "width_mm", "depth_mm", "kitchen", "baths")}}]], "save": True}))
    return c, u


def by(s, name):
    return next(r for r in s["rooms"] if r["name"] == name)


def choose(c, u, s, room, slot, code=200, **k):
    return ok(c.post(u + "/interior/choose", json={"version": s["version"], "room": by(s, room)["id"], "slot": slot, **k}), code)


def test_needs_a_saved_plan(people):
    c = people["owner"]
    u = f"/api/projects/{ok(c.post('/api/projects', json={'name': 'Empty'}))['id']}"
    assert ok(c.get(u + "/interior")) == {"version": None}


def test_choice_splits_the_line_and_builds_the_rate(flat):
    c, u = flat
    ok(c.post(u + "/design/to-boq", json={"version": 1, "accept_issues": True}))
    before = ok(c.get(u + "/boq"))["preview"]
    tiles = next(x for x in before["boq"] if x["activity_id"] == "ACT-012")
    s = choose(c, u, ok(c.get(u + "/interior")), "Bedroom 1", "floor", product="s01")
    after = ok(c.get(u + "/boq"))["preview"]
    a, b = [x for x in after["boq"] if x["activity_id"] == "ACT-012"]
    assert "Orientbell PGVT Istan Ivory, 600 x 600 mm, polished (Bedroom 1)" in b["name"] and not b["is_sample"] and "2026-12-23" in b["rate_source"]
    assert a["quantity"] + b["quantity"] == pytest.approx(tiles["quantity"], abs=.002)
    # tile 107 x 10.7639 with 5% wastage, cement, sand, grout, labour, then 1% water and 15% overheads
    base = round(1.05 * 107 * 10.7639, 2) + 41.25 + 36.25 + 4.8 + 89.7 + 73.6
    assert b["rate"] == pytest.approx(base * 1.01 * 1.15, abs=.05)
    assert after["total"] == pytest.approx(sum(x["amount"] for x in after["boq"]), abs=.01)
    bom = {x["material"]: x["quantity"] for x in after["bom"]}
    old = next(x["quantity"] for x in before["bom"] if x["material"] == "vitrified_tile")  # skirting uses this tile too
    assert old - bom["vitrified_tile"] == pytest.approx(b["quantity"] * 1.05, abs=.01) and bom[b["product"]["title"]] == pytest.approx(b["quantity"] * 1.05, abs=.01)
    assert s["lines"][0]["was"] and s["total"] == b["amount"]
    s = choose(c, u, s, "Bedroom 1", "floor")
    assert ok(c.get(u + "/boq"))["preview"]["boq"] == before["boq"] and s["lines"] == []


def test_gst_is_not_charged_twice(flat):
    c, u = flat
    state = {**interior.boq.EMPTY, "markup": {"water": 0, "overhead": 0, "gst": 18}}
    p = interior.snapshot(next(x for x in interior.STARTER["products"] if x["slot"] == "fan"), "Hall", None, "")
    a = interior.sheets.analysis(state, "ACT-324", p)
    assert a["lines"][0]["amount"] * 1.18 == pytest.approx(p["price"], abs=.02)


def test_fixtures_add_and_remove_lines_and_stand_in_free_space(flat):
    c, u = flat
    ok(c.post(u + "/design/to-boq", json={"version": 1, "accept_issues": True}))
    s = ok(c.get(u + "/interior"))
    choose(c, u, s, "Kitchen", "wc", 400, standard=True)
    choose(c, u, s, "Bathroom 1", "wc", 400, product="s01")
    for slot in ("wc", "basin", "tap"):
        pid = next(p["id"] for p in s["products"] if p["slot"] == slot)
        s = choose(c, u, s, "Bathroom 1", slot, product=pid)
    s = choose(c, u, s, "Kitchen", "sink", standard=True)
    s = choose(c, u, s, "Living room", "light", product=next(p["id"] for p in s["products"] if p["slot"] == "light"), count=4)
    assert by(s, "Bathroom 1")["spots"]["wc"] and by(s, "Bathroom 1")["spots"]["basin"] and "sink" in by(s, "Kitchen")["spots"]
    boq = ok(c.get(u + "/boq"))["preview"]["boq"]
    light = next(x for x in boq if x["activity_id"] == "ACT-325")
    assert light["quantity"] == 4 and "Star Lord" in light["name"]
    wall = next(p["id"] for p in s["products"] if p["slot"] == "wc" and p["mount"] == "wall")
    s = choose(c, u, s, "Bathroom 1", "wc", product=wall)
    ids = {x["activity_id"] for x in ok(c.get(u + "/boq"))["preview"]["boq"]}
    assert "ACT-279" in ids and "ACT-018" not in ids
    s = choose(c, u, s, "Bathroom 1", "wc")
    assert "ACT-279" not in {x["activity_id"] for x in ok(c.get(u + "/boq"))["preview"]["boq"]}


def test_paint_everywhere_colour_and_exports(flat):
    c, u = flat
    s = choose(c, u, ok(c.get(u + "/interior")), "Living room", "paint", color="#efe3cb")
    assert s["lines"] == [] and s["in_boq"] is None  # a colour alone prices nothing
    paint = next(p["id"] for p in s["products"] if p["slot"] == "paint")
    s = choose(c, u, s, "Living room", "paint", product=paint, color="#efe3cb", shade="L101 Ivory", everywhere=True)
    s = choose(c, u, s, "Living room", "floor", product="s02", everywhere=True)
    assert "floor" not in s["chosen"].get(by(s, "Bathroom 1")["id"], {}) and "floor" in s["chosen"][by(s, "Bedroom 1")["id"]]
    ok(c.post(u + "/design/to-boq", json={"version": 1, "accept_issues": True}))
    b = ok(c.get(u + "/boq"))["preview"]["boq"]
    paints = [x for x in b if x["activity_id"] == "ACT-015"]
    assert len(paints) == 1 and "shade L101 Ivory" in paints[0]["name"]
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(c.get(u + "/boq/export.xlsx").content))
    assert any("Royale" in str(r[1]) for r in wb["BOQ"].iter_rows(values_only=True)) and any("Royale" in str(r[2]) for r in wb["Rate analysis"].iter_rows(values_only=True))
    for path in ("/mission", "/design", "/boq/client", "/plan/activity/ACT-012"):
        r = c.get(u + path)
        assert r.status_code in (200, 404), path


def test_roles_and_stale_version(flat, people):
    c, u = flat
    s = ok(c.get(u + "/interior"))
    body = {"version": 1, "room": s["rooms"][0]["id"], "slot": "floor", "product": "s01"}
    assert people["viewer"].post(u + "/interior/choose", json=body).status_code == 403
    assert people["viewer"].post(u + "/interior/link", json={"url": "https://example.com/x", "slot": "floor"}).status_code == 403
    assert c.post(u + "/interior/choose", json={**body, "version": 9}).status_code == 409


PAGE = """<title>Buy 600x600 Test Tile</title><meta property="og:site_name" content="Shop">
<script type="application/ld+json">{"@type":"Product","name":"Test <b>Tile</b>","brand":{"name":"Acme"},"image":["https://img.example.com/a.jpg","javascript:x"],"offers":{"price":"1,104.50","priceCurrency":"INR","itemOffered":"/sqft"}}</script><script>alert(1)</script>"""


def test_link_is_read_checked_saved_and_drawn(flat, monkeypatch):
    c, u = flat
    raw = io.BytesIO(); Image.new("RGB", (2000, 1500), "red").save(raw, "PNG")
    monkeypatch.setattr(web, "get", lambda url, **k: (raw.getvalue(), "image/png", url) if "img." in url else (PAGE.encode(), "text/html", url))
    got = ok(c.post(u + "/interior/link", json={"url": "https://www.example.com/t", "slot": "floor"}))
    assert (got["name"], got["brand"], got["price"], got["per"], got["size"], got["images"]) == ("Test Tile", "Acme", 1104.5, "sqft", [600, 600], ["https://img.example.com/a.jpg"])
    body = {k: got[k] for k in ("slot", "name", "brand", "price", "per", "size", "images", "url", "source")}
    s = ok(c.post(u + "/interior/products", json=body))
    im = c.get(f"{u}/interior/image/{s['id']}")
    assert im.headers["content-type"] == "image/jpeg" and max(Image.open(io.BytesIO(im.content)).size) == 1024
    s2 = choose(c, u, s, "Bedroom 1", "floor", product=s["id"])
    assert ok(c.post(u + "/interior/products", json={**body, "price": 90}))["id"] == s["id"]
    assert s2["chosen"][by(s2, "Bedroom 1")["id"]]["floor"]["product"]["price"] == 1104.5
    ok(c.delete(f"{u}/interior/products/{s['id']}"))
    assert c.delete(f"{u}/interior/products/s01").status_code == 404
    assert c.post(u + "/interior/products", json={**body, "url": "javascript:alert(1)"}).status_code == 422
    assert c.post(u + "/interior/products", json={**body, "size": None}).status_code == 422


@pytest.mark.parametrize("url,address", [("http://example.com", None), ("https://127.0.0.1/", None), ("https://localhost/", None), ("https://[::1]/", None), ("https://example.com:8100/", None), ("https://a:b@example.com/", None),
                                         ("https://inside.example.com/", "192.168.1.5"), ("https://meta.example.com/", "169.254.169.254"), ("https://m.example.com/", "::ffff:127.0.0.1"), ("ftp://x", None)])
def test_private_links_are_refused(url, address, monkeypatch):
    if address:
        monkeypatch.setattr(web.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (address, 443))])
    with pytest.raises(web.WebError):
        web.get(url)


def test_odd_pages_do_not_break_the_reader():
    for body in (b"", b"<title></title>", b'<script type="application/ld+json">{bad</script>'):
        with pytest.raises(web.WebError):
            interior.read_page(body, "floor", "https://x.com/")
    d = interior.read_page(b'<title>Fan</title><script type="application/ld+json">[{"@graph":[{"@type":["Product"],"name":"F","offers":[{"price":0,"priceCurrency":"USD"}]}]}]</script>', "fan", "https://x.com/")
    assert d["price"] is None and d["name"] == "F"


def test_starter_products_are_valid():
    ids = [p["id"] for p in interior.STARTER["products"]]
    assert len(set(ids)) == len(ids) and {p["slot"] for p in interior.STARTER["products"]} | {"ceiling"} == set(interior.SLOTS)
    for p in interior.STARTER["products"]:
        interior.Product(**{k: v for k, v in p.items() if k in interior.Product.model_fields}); assert p["seen"] and p["url"]
