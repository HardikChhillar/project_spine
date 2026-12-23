"""A client's own BOQ: reading, linking, filling and handing back."""
import io

import openpyxl
import pytest

from backend.modules import clientboq as cb
from tests.test_platform import new, ok


def book(extra=()):
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in [["TENDER FOR A HOUSE"], [], ["S. No.", "Description of Item", "Base rate", "Unit", "Qty.", "Rate (Rs.)", "Amount (Rs.)"], ["A", "CIVIL WORK"],
              [1, "Providing and laying 150mm thick AAC block masonry in thin bed adhesive", None, "Sft.", "1,000"],
              [2, "RCC M25 slab, incl. formwork and steel", None, "cum", 10], [3, "Dismantling and disposal", None, "LS", 1],
              [4, "Providing and laying kota stone slab flooring in all areas of the building as follows", None], [None, "25mm thick kota stone flooring", None, "Sqm", 50],
              [5, "Gypsum plaster on internal walls 12 mm thick", None, "sqm", 100, None, "=E10*F10"], [None, "Grand Total", None, None, None, None, "=SUM(G5:G10)"], *extra]:
        ws.append(r)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


@pytest.fixture
def loaded(people):
    c = people["owner"]
    pid, _ = new(c)
    u = f"/api/projects/{pid}/client-boq"
    return c, u, ok(c.post(u, files={"file": ("client.xlsx", book())})), pid


def by(v):
    return {r["row"]: r for r in v["rows"]}


def test_reads_headings_subitems_units_and_totals(loaded):
    _, _, v, _ = loaded
    r = by(v)
    assert list(r) == [5, 6, 7, 9, 10]
    assert r[5]["quantity"] == 1000 and r[5]["section"] == "CIVIL WORK"
    assert r[9]["description"].startswith("Providing and laying kota") and "25mm" in r[9]["description"]
    assert "not a measured unit" in r[7]["note"]


def test_square_feet_of_wall_becomes_volume_and_nothing_is_priced_until_confirmed(loaded):
    c, u, v, _ = loaded
    r = by(v)[5]
    assert r["match"] == "auto" and r["parts"][0]["activity_id"] == "ACT-157"
    assert r["parts"][0]["per_unit"] == pytest.approx(.3048**2 * .15, abs=1e-6)
    assert ok(c.post(u + "/fill"))["filled"] == 0
    ok(c.post(u + "/confirm", json={"ids": ["R5"]}))
    r = by(ok(c.post(u + "/fill")))[5]
    assert r["rate"] == pytest.approx(cb.plan.analysis(cb.boq.EMPTY, "ACT-157")["rate"] * .3048**2 * .15, abs=.02)


def test_a_line_with_more_work_inside_is_not_filled_with_part_of_it(loaded):
    c, u, v, _ = loaded
    assert by(v)[6]["match"] == "check" and "formwork" in by(v)[6]["note"]
    assert c.post(u + "/confirm", json={"ids": ["R6"]}).status_code == 409
    assert c.put(u + "/rows/R6/works", json={"parts": [{"activity_id": "ACT-007"}]}).status_code == 400  # how many kg in a cum?
    assert "steel" in by(ok(c.put(u + "/rows/R6/works", json={"parts": [{"activity_id": "ACT-006"}]})))[6]["note"]
    assert by(ok(c.post(u + "/fill")))[6]["rate"] is None  # concrete alone must never price concrete + formwork + steel
    v = ok(c.put(u + "/rows/R6/works", json={"parts": [{"activity_id": "ACT-006"}, {"activity_id": "ACT-007", "per_unit": 100}, {"activity_id": "ACT-139", "per_unit": 7}]}))
    assert by(v)[6]["note"] == ""
    a = {x: cb.plan.analysis(cb.boq.EMPTY, x)["rate"] for x in ("ACT-006", "ACT-007", "ACT-139")}
    if by(v)[6]["can_fill"]:
        assert by(v)[6]["can_fill"] == pytest.approx(a["ACT-006"] + 100 * a["ACT-007"] + 7 * a["ACT-139"], abs=.02)


def test_typed_rate_survives_fill_and_needs_a_source_and_permission(loaded, people):
    c, u, _, _ = loaded
    assert c.put(u + "/rows/R5/rate", json={"rate": 90}).status_code == 400
    assert people["viewer"].put(u + "/rows/R5/rate", json={"rate": 90, "source": "x"}).status_code == 403
    ok(c.put(u + "/rows/R5/rate", json={"rate": 90, "source": "quote"}))
    ok(c.post(u + "/confirm", json={"ids": ["R5"]}))
    assert by(ok(c.post(u + "/fill")))[5]["rate"] == 90


def test_download_changes_only_rate_and_empty_amount_cells(loaded):
    c, u, _, _ = loaded
    ok(c.put(u + "/rows/R5/rate", json={"rate": 90, "source": "quote"}))
    ok(c.put(u + "/rows/R10/rate", json={"rate": 250, "source": "=bad()"}))
    before = openpyxl.load_workbook(io.BytesIO(book())).active
    wb = openpyxl.load_workbook(io.BytesIO(c.get(u + "/export.xlsx").content))
    changed = {x.coordinate: x.value for row in wb.active.iter_rows() for x in row if x.value != before[x.coordinate].value}
    assert changed == {"F5": 90, "G5": "=E5*F5", "F10": 250} and len(wb.sheetnames) == 1
    note = openpyxl.load_workbook(io.BytesIO(c.get(u + "/export.xlsx?sources=true").content))["Rate sources"]
    assert note["F6"].value == "NOT FILLED" or note["F2"].value.startswith("quote")


def test_compares_the_clients_quantity_with_the_drawing_and_assigns_many(loaded):
    c, u, _, pid = loaded
    b = f"/api/projects/{pid}/boq"
    ok(c.put(u + "/rows/R9/works", json={"parts": [{"activity_id": "ACT-200"}]}))
    for i in ("A", "B"):
        ok(c.post(b + "/items", json={"item_id": i, "description": "room", "measure_as": "sqm", "length": 5, "breadth": 4}))
    ok(c.post(b + "/assign", json={"item_ids": ["A", "B"], "activity_id": "ACT-200"}))
    assert by(ok(c.get(u)))[9]["measured"] == 40
    assert c.post(b + "/assign", json={"item_ids": ["A", "B"], "activity_id": "ACT-009"}).status_code == 400


def test_bad_files_are_refused(people):
    c = people["owner"]
    pid, _ = new(c, "Bad")
    u = f"/api/projects/{pid}/client-boq"
    for name, data in (("a.xls", b"\xd0\xcf\x11\xe0junk"), ("a.xlsx", b"PKjunk"), ("a.csv", b"hello,world\n1,2")):
        assert c.post(u, files={"file": (name, data)}).status_code == 400
    assert ok(c.get(u)) == {"loaded": False}


@pytest.mark.parametrize("text,unit", [("Exhaust air grille with VCD size 400 x 400 mm, supply, installation and testing", "Nos"), ("Granite door frame 200mm wide with double patti", "RMT"),
                                       ("Hand-made terracotta tile flooring outdoor", "sqm"), ("Prefab hot-dip galvanised steel frame column", "nos"), ("Constructing 150mm thk brick wall", "sqm"),
                                       ("50W LED flood light IP65", "nos"), ("Breaking existing wall dado and clearing the debris", "sqm")])
def test_real_tender_lines_that_once_fooled_it_are_not_called_sure(text, unit):
    row = {"description": text, "unit": unit}
    cb.match(row)
    assert row["match"] != "auto", row


def test_rate_analysis_follows_cpwd_order_and_can_be_accepted(people):
    c = people["owner"]
    pid, _ = new(c, "RA")
    p = f"/api/projects/{pid}/plan/activity/ACT-170"
    a = ok(c.get(p))["analysis"]
    assert a["water"] == pytest.approx(a["base"] * .01, abs=.01) and a["overhead"] == pytest.approx((a["base"] + a["water"]) * .15, abs=.01)
    assert a["rate"] == pytest.approx(240.58, abs=.1)
    b = ok(c.put(p + "/markup", json={"water": 1, "overhead": 20, "gst": 18}))["analysis"]
    assert b["rate"] > a["rate"] and b["gst"] > 0
    s = ok(c.post(p + "/use-rate"))
    assert s["rate"] == b["rate"] and not s["is_sample"]
