"""Procurement: what the BOQ still needs, suppliers' quotes side by side, and priced orders that a second person approves.

Orders live in the same table as the Site section's, so a delivery is checked against them there. An order without a price can
still be made in Site for urgent material; its bill is then always sent to a person to check.
"""
from __future__ import annotations

import json
import math
import sqlite3
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from backend.core import approvals, audit, db, paper
from backend.core.auth import User, require
from backend.modules import boq, plan, schedule, site
from kaya.check import fmt
from spine_procure.money import line_amount_paise, paise, percent, rupees

router = APIRouter(prefix="/api/projects/{pid}/procure")
WAITING, REJECTED = "waiting", "rejected"


# ---------------------------------------------------------------- what is needed
def needs(con: sqlite3.Connection, pid: int, bought: list[dict] | None = None) -> list[dict]:
    """The BOQ's material list, less what finished work has used, less what is in the store or on an order."""
    state = boq.load(con, pid)
    pre = boq.preview(state)
    times = schedule.build(state, pre, schedule.load(con, pid))
    done, first = defaultdict(float), {}
    for t in times["tasks"]:
        for w in t["work"]:
            for m in boq.CATALOG.materials_by_rate.get(boq.CATALOG.default_rate(w["activity_id"]).rate_id, []):
                k = (m.material, m.material_unit)
                done[k] += w["done"] * m.qty_per_unit
                if t["percent"] < 100 and t["starts"]:
                    first[k] = min(first.get(k, t["starts"]), t["starts"])
    bought = site.orders(con, pid, site.deliveries(con, pid)) if bought is None else bought
    have = {(s["material"], s["unit"]): s for s in site.stock(con, pid, bought=bought)}
    asked = defaultdict(float)
    for o in bought:
        for x in o["lines"] if o["status"] == WAITING else ():
            asked[x["material"], x["base"]] += x["quantity"] * x["per"]
    out = []
    for b in pre["bom"]:
        k = (b["material"], b["unit"])
        left, s = max(0.0, b["quantity"] - done[k]), have.get(k, {"on_hand": 0, "coming": 0})
        buy = max(0.0, left - max(0, s["on_hand"]) - s["coming"] - asked[k])
        unit, per = site.PACK.get(k, (b["unit"], 1.0))
        step = 1 if unit in ("nos", "bag") else 100
        price, source = plan._price(state, b["material"], "")
        out.append({"material": b["material"], "base": b["unit"], "name": site.nice(b["material"]), "unit": unit, "per": per, "total": round(b["quantity"] / per, 2), "left": round(left / per, 2), "store": round(s["on_hand"] / per, 2),
                    "coming": round((s["coming"] + asked[k]) / per, 2), "buy": math.ceil(round(buy / per * step, 4)) / step, "by": first.get(k), "guide": round(price * per, 2) if price else None, "guide_source": source})
    return sorted(out, key=lambda r: (r["buy"] <= 0, r["by"] or "9", r["name"]))


# ---------------------------------------------------------------- quotes
class Quote(BaseModel):
    vendor: int
    material: str = Field(min_length=1, max_length=120)
    base: str = Field(max_length=12)
    unit: str = Field(min_length=1, max_length=12)
    per: float = Field(default=1, gt=0, le=1e6, allow_inf_nan=False)
    rate: Decimal = Field(gt=0, le=Decimal("1e9"), decimal_places=2, allow_inf_nan=False)  # before GST, for one bought unit
    gst: Decimal = Field(default=Decimal(18), ge=0, le=50, decimal_places=2, allow_inf_nan=False)
    valid: str = Field(default="", max_length=10)
    source: str = Field(default="", max_length=200)


def quotes(con: sqlite3.Connection, pid: int) -> list[dict]:
    """The newest quote of each vendor for each material, cheapest first. Compared with GST in, because that is what is paid."""
    today, out, seen = date.today().isoformat(), [], set()
    for r in con.execute("select q.*, v.name vendor from quotes q join vendors v on v.id=q.vendor_id where q.project_id=? order by q.id desc", (pid,)):
        k = (r["vendor_id"], r["material"], r["base"])
        if k in seen:
            continue
        seen.add(k)
        gst = Decimal(r["gst"])
        full = r["rate"] + percent(r["rate"], gst)
        out.append({**{x: r[x] for x in ("id", "vendor_id", "vendor", "material", "base", "unit", "per", "rate", "valid", "source", "created_at")}, "name": site.nice(r["material"]), "gst": float(gst), "full": full, "each": full / r["per"], "old": bool(r["valid"]) and r["valid"] < today})
    for q in out:
        q["best"] = not q["old"] and q["each"] <= min(x["each"] for x in out if (x["material"], x["base"]) == (q["material"], q["base"]) and not x["old"])
    return sorted(out, key=lambda q: (q["name"], q["old"], q["each"]))


@router.post("/quotes")
def add_quote(pid: int, data: Quote, user: User):
    require(user, "order.edit")
    valid = site._day(data.valid) if data.valid else ""
    with db.tx() as con:
        boq.load(con, pid)
        v = con.execute("select name from vendors where id=?", (data.vendor,)).fetchone()
        if v is None:
            raise HTTPException(404, "Choose a vendor")
        i = con.execute("insert into quotes(project_id,vendor_id,material,base,unit,per,rate,gst,valid,source,created_by,created_at) values(?,?,?,?,?,?,?,?,?,?,?,?)",
                        (pid, data.vendor, data.material, data.base, data.unit, data.per, paise(data.rate), str(data.gst), valid, data.source.strip(), user["id"], db.now())).lastrowid
        audit.record(con, user, "quote.added", pid, vendor=v["name"], material=data.material, rate=str(data.rate), unit=data.unit)
    return {"id": i}


# ---------------------------------------------------------------- orders
class Line(BaseModel):
    material: str = Field(min_length=1, max_length=120)
    base: str = Field(max_length=12)
    unit: str = Field(min_length=1, max_length=12)
    per: float = Field(default=1, gt=0, le=1e6, allow_inf_nan=False)
    quantity: Decimal = Field(gt=0, le=Decimal("1e9"), decimal_places=3, allow_inf_nan=False)
    rate: Decimal = Field(gt=0, le=Decimal("1e9"), decimal_places=2, allow_inf_nan=False)
    gst: Decimal = Field(default=Decimal(18), ge=0, le=50, decimal_places=2, allow_inf_nan=False)
    name: str = Field(default="", max_length=120)


class Order(BaseModel):
    vendor: int
    due: str = ""
    lines: list[Line] = Field(min_length=1, max_length=60)
    place: str = Field(default="", max_length=300)
    terms: str = Field(default="", max_length=1000)


def total(lines: list[dict]) -> dict | None:
    """Goods, GST and total in paise, or None when a line has no price."""
    if any(x.get("rate") is None for x in lines):
        return None
    goods = [line_amount_paise(Decimal(str(x["quantity"])), x["rate"]) for x in lines]
    tax = [percent(a, Decimal(str(x["gst"]))) for a, x in zip(goods, lines)]
    return {"goods": sum(goods), "gst": sum(tax), "total": sum(goods) + sum(tax)}


def committed(con: sqlite3.Connection, pid: int) -> int:
    """Value of approved, priced orders. A closed order counts only what was accepted."""
    out = 0
    for o in site.orders(con, pid, site.deliveries(con, pid)):
        if o["status"] in (WAITING, REJECTED) or total(o["lines"]) is None:
            continue
        out += total([{**x, "quantity": x["before"] if o["status"] == "closed" else x["quantity"]} for x in o["lines"]])["total"]
    return out


def _payload(number: str, vendor: str, lines: list[dict]) -> dict:
    return {"number": number, "vendor": vendor, "total": total(lines)["total"], "checksum": boq.hashlib.sha256(audit.canonical(lines).encode()).hexdigest()}


@router.post("/orders")
def ask_order(pid: int, data: Order, user: User):
    """Saves the order and asks a second person to approve it. Nothing can be received against it before that."""
    require(user, "order.edit")
    lines = [{"material": x.material, "base": x.base, "unit": x.unit, "per": x.per, "quantity": float(x.quantity), "name": x.name.strip() or site.nice(x.material), "rate": paise(x.rate), "gst": float(x.gst)} for x in data.lines]
    if len({(x["material"], x["base"]) for x in lines}) < len(lines):
        raise HTTPException(400, "The same material is on this order twice")
    with db.tx() as con:
        boq.load(con, pid)
        v = con.execute("select name from vendors where id=?", (data.vendor,)).fetchone()
        if v is None:
            raise HTTPException(404, "Choose a vendor")
        number = site.next_number(con, pid)
        extra = {"place": data.place.strip(), "terms": data.terms.strip()}
        i = con.execute("insert into orders(project_id,number,vendor_id,due,lines,status,created_by,created_at,extra) values(?,?,?,?,?,?,?,?,?)",
                        (pid, number, data.vendor, site._day(data.due) if data.due else "", json.dumps(lines), WAITING, user["id"], db.now(), json.dumps(extra))).lastrowid
        p = _payload(number, v["name"], lines)
        audit.record(con, user, "order.drafted", pid, order=number, vendor=v["name"], total=rupees(p["total"]))
        approvals.request(con, user, pid, f"order.approve:{i}", f"Order {number} to {v['name']}, {rupees(p['total'])}", p)
        return {"id": i, "number": number}


def price_facts(con: sqlite3.Connection, pid: int, order: int) -> list[str]:
    """What the approver should see next to the price: the guide price, and what other vendors asked."""
    o = site.order_row(con, pid, order)
    guide, asked, out = {(n["material"], n["base"]): n for n in needs(con, pid)}, quotes(con, pid), []
    for x in json.loads(o["lines"]):
        if x.get("rate") is None:
            continue
        g, each = guide.get((x["material"], x["base"])), x["rate"] / x["per"]
        said = f"{x['name']}: {rupees(x['rate'])} for 1 {x['unit']}, before GST."
        if g and g["guide"]:
            off = round(100 * (each / (g["guide"] * 100 / g["per"]) - 1))
            said += f" Guide price {rupees(round(g['guide'] * 100 / g['per'] * x['per']))}, so this is {abs(off)}% {'above' if off > 0 else 'below'} it (unverified)." if off else " Same as the guide price (unverified)."
        else:
            said += " No guide price."
        rest = [q for q in asked if (q["material"], q["base"]) == (x["material"], x["base"]) and q["vendor_id"] != o["vendor_id"]]
        said += " Other quotes: " + ", ".join(f"{q['vendor']} {rupees(round(q['rate'] / q['per'] * x['per']))}{' (expired)' if q['old'] else ''}" for q in rest) + "." if rest else " No other quote was entered."
        out.append(said)
    return out


def _approved(con: sqlite3.Connection, ask: dict, user: dict) -> None:
    i = int(ask["action"].split(":")[1])
    o = site.order_row(con, ask["project_id"], i)
    if o["status"] != WAITING or _payload(o["number"], o["vendor"], json.loads(o["lines"])) != ask["payload"]:
        raise HTTPException(409, "The order changed after this was requested. Reject it and make a new one.")
    con.execute("update orders set status='open', extra=? where id=?", (json.dumps({**json.loads(o["extra"]), "approved_by": user["name"], "approved_at": db.now()}), i))
    audit.record(con, user, "order.approved", ask["project_id"], order=o["number"], total=rupees(ask["payload"]["total"]))


def _refused(con: sqlite3.Connection, ask: dict, user: dict) -> None:
    con.execute("update orders set status=? where id=? and project_id=?", (REJECTED, int(ask["action"].split(":")[1]), ask["project_id"]))


approvals.ON_APPROVE["order.approve"] = _approved
approvals.ON_REFUSE["order.approve"] = _refused


@router.get("/orders/{order}.pdf")
def order_pdf(pid: int, order: int, user: User):
    with db.read() as con:
        o = site.order_row(con, pid, order)
        p = con.execute("select name, client, location from projects where id=?", (pid,)).fetchone()
        maker = con.execute("select name from users where id=?", (o["created_by"],)).fetchone()["name"]
    lines, x, e = json.loads(o["lines"]), json.loads(o["extra"]), paper.e
    t = total(lines)
    good = o["status"] in ("open", "closed")
    part = [f"<h1>Purchase order {e(o['number'])}</h1>" + ("" if good else f"<p><b>{'REJECTED. Do not supply.' if o['status'] == REJECTED else 'DRAFT, not approved. Do not supply against this paper.'}</b></p>"),
            f"<p><b>To: {e(o['vendor'])}</b>" + "".join(f"<br/>{e(z)}" for z in (o["phone"], o["email"]) if z) + f"</p><p>Project: {e(p['name'])}" + (f", {e(p['location'])}" if p["location"] else "") + f"<br/>Order date: {e(o['created_at'][:10])}" + (f"<br/>Needed by: {e(o['due'])}" if o["due"] else "") + (f"<br/>Deliver to: {e(x['place'])}" if x.get("place") else "") + "</p>",
            paper.rows(["No.", "Material", "Quantity", "Rate", "GST", "Amount before GST"], [[n + 1, y["name"], f"{fmt(y['quantity'])} {y['unit']}", rupees(y["rate"]) if y.get("rate") is not None else "to be agreed", f"{fmt(y['gst'])}%" if y.get("rate") is not None else "", rupees(line_amount_paise(Decimal(str(y["quantity"])), y["rate"])) if y.get("rate") is not None else ""] for n, y in enumerate(lines)])]
    if t:
        part.append(f"<p>Goods {rupees(t['goods'])}<br/>GST {rupees(t['gst'])}<br/><b>Total {rupees(t['total'])}</b></p>")
    if x.get("terms"):
        part.append(f"<h2>Terms</h2><p>{e(x['terms'])}</p>")
    part.append(f"<p>Write the order number on the delivery slip and the bill. We pay for what is accepted at site.</p><p>Made by {e(maker)}." + (f" Approved by {e(x['approved_by'])} on {e(x['approved_at'][:10])}." if x.get("approved_by") else "") + "</p>")
    return Response(paper.pdf(part), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{o["number"]}.pdf"'})


@router.get("")
def get_procure(pid: int, user: User):
    with db.read() as con:
        bought = site.orders(con, pid, site.deliveries(con, pid))
        ask = {a["action"].split(":")[1]: a for a in approvals.listing(con, pid) if a["action"].startswith("order.approve:")}
        for o in bought:
            a = ask.get(str(o["id"]))
            o |= {"money": total(o["lines"]), "approval": {k: a[k] for k in ("id", "status", "requester", "requested_by", "decider", "reason")} if a else None, "facts": price_facts(con, pid, o["id"]) if o["status"] == WAITING else []}
        project = con.execute("select name, location from projects where id=?", (pid,)).fetchone()
        return {"needs": needs(con, pid, bought), "quotes": quotes(con, pid), "orders": bought, "vendors": [dict(v) for v in con.execute("select id, name, phone, email, note from vendors order by name")], "committed": committed(con, pid), "place": ", ".join(x for x in (project["name"], project["location"]) if x)}


def summary(con: sqlite3.Connection, pid: int) -> dict:
    n = {r["status"]: r["n"] for r in con.execute("select status, count(*) n from orders where project_id=? group by status", (pid,))}
    return {"orders": sum(v for k, v in n.items() if k != REJECTED), "waiting": n.get(WAITING, 0), "quotes": con.execute("select count(*) n from quotes where project_id=?", (pid,)).fetchone()["n"]}
