"""Suppliers' bills: checked against the order and what was accepted, approved by a second person, then marked as paid.

This app never moves money. A payment here is a note of what a person paid through their own bank.
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import date
from decimal import Decimal
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.core import approvals, audit, db
from backend.core.auth import User, require
from backend.modules import boq, site
from spine_bills import match
from spine_procure.money import paise, rupees

router = APIRouter(prefix="/api/projects/{pid}/bills")
LIVE = ("entered", "waiting", "certified")
Rupees = Decimal


class Line(BaseModel):
    line: int = Field(ge=0, le=59)
    quantity: Decimal = Field(gt=0, le=Decimal("1e9"), decimal_places=3, allow_inf_nan=False)
    rate: Rupees = Field(gt=0, le=Decimal("1e9"), decimal_places=2, allow_inf_nan=False)
    gst: Decimal = Field(default=Decimal(18), ge=0, le=50, decimal_places=2, allow_inf_nan=False)


class Bill(BaseModel):
    order: int
    number: str = Field(min_length=1, max_length=60)
    day: str
    lines: list[Line] = Field(min_length=1, max_length=60)
    extra: Rupees = Field(default=Decimal(0), ge=0, le=Decimal("1e9"), decimal_places=2, allow_inf_nan=False)
    stated: Rupees = Field(gt=0, le=Decimal("1e11"), decimal_places=2, allow_inf_nan=False)


def _dec(v) -> Decimal:
    return Decimal(str(v))


def check(con: sqlite3.Connection, pid: int, body: dict, order: int, but: int = 0) -> dict:
    """`body` holds money in paise. `but` is the bill itself, so it is not counted as billed before."""
    mine = next((o for o in site.orders(con, pid, site.deliveries(con, pid)) if o["id"] == order), None)
    if mine is None:
        raise HTTPException(404, "Order not found")
    if any(x["line"] >= len(mine["lines"]) for x in body["lines"]):
        raise HTTPException(400, "That line is not on the order")
    billed = [Decimal(0)] * len(mine["lines"])
    for r in con.execute(f"select body from bills where order_id=? and id<>? and status in ({','.join('?' * len(LIVE))})", (order, but, *LIVE)):
        for x in json.loads(r["body"])["lines"]:
            billed[x["line"]] += _dec(x["quantity"])
    rows = [{"name": x["name"], "unit": x["unit"], "rate": x.get("rate"), "gst": _dec(x["gst"]) if x.get("gst") is not None else None, "accepted": _dec(x["before"]), "billed": billed[n]} for n, x in enumerate(mine["lines"])]
    got = match(rows, [{**x, "quantity": _dec(x["quantity"]), "gst": _dec(x["gst"])} for x in body["lines"]], body["stated"], body["extra"])
    if mine["status"] in ("waiting", "rejected"):
        got["problems"].append(f"Order {mine['number']} is not approved.")
        got |= {"ok": False, "fair": 0}
    return got


def _body(data: Bill) -> dict:
    if len({x.line for x in data.lines}) < len(data.lines):
        raise HTTPException(400, "The same line is entered twice")
    return {"lines": [{"line": x.line, "quantity": str(x.quantity), "rate": paise(x.rate), "gst": str(x.gst)} for x in data.lines], "extra": paise(data.extra), "stated": paise(data.stated)}


@router.post("/check")
def try_bill(pid: int, data: Bill, user: User):
    with db.read() as con:
        return check(con, pid, _body(data), data.order)


def _plain(number: str) -> str:
    return re.sub(r"[^a-z0-9]", "", number.lower())


@router.post("")
def add_bill(pid: int, data: Bill, user: User):
    require(user, "bill.edit")
    day, body = site._day(data.day), _body(data)
    if day > date.today().isoformat():
        raise HTTPException(400, "The bill date is in the future")
    with db.tx() as con:
        o = site.order_row(con, pid, data.order)
        for r in con.execute(f"select b.number, b.day from bills b join orders o on o.id=b.order_id where o.vendor_id=? and b.status in ({','.join('?' * len(LIVE))})", (o["vendor_id"], *LIVE)):
            if (_plain(r["number"]) or r["number"]) == (_plain(data.number) or data.number):
                raise HTTPException(409, f"Bill {r['number']} of {o['vendor']} is already entered, dated {r['day']}")
        got = check(con, pid, body, data.order)
        i = con.execute("insert into bills(project_id,order_id,number,day,body,created_by,created_at) values(?,?,?,?,?,?,?)", (pid, data.order, data.number.strip(), day, json.dumps(body), user["id"], db.now())).lastrowid
        audit.record(con, user, "bill.entered", pid, bill=data.number.strip(), vendor=o["vendor"], order=o["number"], total=rupees(body["stated"]), problems=len(got["problems"]))
    return {"id": i, "match": got}


def _row(con: sqlite3.Connection, pid: int, bill: int) -> sqlite3.Row:
    r = con.execute("select b.*, o.number order_number, v.name vendor from bills b join orders o on o.id=b.order_id join vendors v on v.id=o.vendor_id where b.id=? and b.project_id=?", (bill, pid)).fetchone()
    if r is None:
        raise HTTPException(404, "Bill not found")
    return r


class Ask(BaseModel):
    amount: Rupees = Field(gt=0, le=Decimal("1e11"), decimal_places=2, allow_inf_nan=False)
    note: str = Field(default="", max_length=500)


@router.post("/{bill}/ask")
def ask_approval(pid: int, bill: int, data: Ask, user: User):
    """Asks a second person to approve paying `amount`."""
    require(user, "bill.edit")
    with db.tx() as con:
        r = _row(con, pid, bill)
        if r["status"] != "entered":
            raise HTTPException(409, "This bill is already waiting or decided")
        got, amount, note = check(con, pid, json.loads(r["body"]), r["order_id"], bill), paise(data.amount), data.note.strip()
        if amount > got["stated"]:
            raise HTTPException(400, "The amount is more than the bill")
        if (got["problems"] or amount != got["stated"]) and len(note) < 3:
            raise HTTPException(400, "Write a note, because the bill does not match" if got["problems"] else "Write why you pay less than the bill")
        con.execute("update bills set status='waiting', note=? where id=?", (note, bill))
        approvals.request(con, user, pid, f"bill.certify:{bill}", f"Pay {rupees(amount)} on bill {r['number']} of {r['vendor']}", {"amount": amount, "stated": got["stated"], "fair": got["fair"], "problems": got["problems"], "note": note})
    return {"ok": True}


def _approved(con: sqlite3.Connection, ask: dict, user: dict) -> None:
    pid, i, p = ask["project_id"], int(ask["action"].split(":")[1]), ask["payload"]
    r = _row(con, pid, i)
    got = check(con, pid, json.loads(r["body"]), r["order_id"], i)
    if r["status"] != "waiting" or got["problems"] != p["problems"] or got["fair"] != p["fair"]:
        raise HTTPException(409, "Deliveries or other bills changed after this was requested. Reject it and check the bill again.")
    con.execute("update bills set status='certified', certified=? where id=?", (p["amount"], i))
    audit.record(con, user, "bill.approved", pid, bill=r["number"], vendor=r["vendor"], amount=rupees(p["amount"]), note=p["note"])


def _refused(con: sqlite3.Connection, ask: dict, user: dict) -> None:
    con.execute("update bills set status='entered' where id=? and status='waiting'", (int(ask["action"].split(":")[1]),))


approvals.ON_APPROVE["bill.certify"] = _approved
approvals.ON_REFUSE["bill.certify"] = _refused


@router.post("/{bill}/cancel")
def cancel_bill(pid: int, bill: int, data: site.Reason, user: User):
    """For a bill typed wrongly or sent back to the supplier. It stays in the list, crossed out."""
    require(user, "bill.edit")
    with db.tx() as con:
        r = _row(con, pid, bill)
        if r["status"] != "entered":
            raise HTTPException(409, "Only a bill that is not waiting or approved can be cancelled")
        con.execute("update bills set status='cancelled', note=? where id=?", (data.reason, bill))
        audit.record(con, user, "bill.cancelled", pid, bill=r["number"], vendor=r["vendor"], reason=data.reason)
    return {"ok": True}


class Payment(BaseModel):
    day: str
    amount: Rupees = Field(gt=0, le=Decimal("1e11"), decimal_places=2, allow_inf_nan=False)
    how: Literal["Bank transfer", "UPI", "Cheque", "Cash"] = "Bank transfer"
    reference: str = Field(default="", max_length=80)


@router.post("/{bill}/pay")
def note_payment(pid: int, bill: int, data: Payment, user: User):
    require(user, "bill.pay")
    day, amount = site._day(data.day), paise(data.amount)
    if day > date.today().isoformat():
        raise HTTPException(400, "The payment date is in the future")
    with db.tx() as con:
        r = _row(con, pid, bill)
        if r["status"] != "certified":
            raise HTTPException(409, "A second person must approve this bill first")
        left = r["certified"] - con.execute("select coalesce(sum(amount),0) n from payments where bill_id=?", (bill,)).fetchone()["n"]
        if amount > left:
            raise HTTPException(400, f"Only {rupees(left)} is still to pay on this bill")
        con.execute("insert into payments(project_id,bill_id,day,amount,how,reference,created_by,created_at) values(?,?,?,?,?,?,?,?)", (pid, bill, day, amount, data.how, data.reference.strip(), user["id"], db.now()))
        audit.record(con, user, "payment.noted", pid, bill=r["number"], vendor=r["vendor"], amount=rupees(amount), how=data.how, reference=data.reference.strip())
    return {"ok": True}


def relies_on(con: sqlite3.Connection, pid: int, delivery: sqlite3.Row) -> str | None:
    """The number of an approved bill that would no longer be covered without this delivery."""
    took = {x["line"]: _dec(x["accepted"]) for x in json.loads(delivery["verdict"])["lines"]}
    order = next(o for o in site.orders(con, pid, site.deliveries(con, pid)) if o["id"] == delivery["order_id"])
    billed: dict[int, Decimal] = {}
    for r in con.execute("select number, body from bills where order_id=? and status in ('waiting','certified') order by id", (delivery["order_id"],)):
        for x in json.loads(r["body"])["lines"]:
            n = x["line"]
            billed[n] = billed.get(n, Decimal(0)) + _dec(x["quantity"])
            if n in took and billed[n] > _dec(order["lines"][n]["before"]) - took[n]:
                return r["number"]
    return None


def listing(con: sqlite3.Connection, pid: int) -> list[dict]:
    asks = {a["action"].split(":")[1]: a for a in reversed(approvals.listing(con, pid)) if a["action"].startswith("bill.certify:")}
    out = []
    for r in con.execute("select b.id from bills b where project_id=? order by id desc", (pid,)).fetchall():
        r = _row(con, pid, r["id"])
        paid = [dict(p) for p in con.execute("select day, amount, how, reference from payments where bill_id=? order by id", (r["id"],))]
        a, done = asks.get(str(r["id"])), sum(p["amount"] for p in paid)
        body = json.loads(r["body"])
        out.append({**{k: r[k] for k in ("id", "order_id", "order_number", "vendor", "number", "day", "status", "certified", "note")}, "stated": body["stated"], "match": check(con, pid, body, r["order_id"], r["id"]) if r["status"] in LIVE else None,
                    "paid": paid, "left": r["certified"] - done if r["status"] == "certified" else None, "approval": {k: a[k] for k in ("id", "status", "requester", "requested_by", "decider", "reason")} | {"amount": a["payload"]["amount"]} if a else None})
    return out


def totals(con: sqlite3.Connection, pid: int) -> dict:
    get = lambda q: con.execute(q, (pid,)).fetchone()["n"]  # noqa: E731
    certified, paid = get("select coalesce(sum(certified),0) n from bills where project_id=? and status='certified'"), get("select coalesce(sum(amount),0) n from payments where project_id=?")
    return {"certified": certified, "paid": paid, "to_pay": certified - paid, "count": get("select count(*) n from bills where project_id=? and status<>'cancelled'"), "open": get("select count(*) n from bills where project_id=? and status in ('entered','waiting')")}


@router.get("")
def get_bills(pid: int, user: User):
    with db.read() as con:
        boq.load(con, pid)
        orders = [o for o in site.orders(con, pid, site.deliveries(con, pid)) if o["status"] not in ("waiting", "rejected")]
        return {"bills": listing(con, pid), "orders": orders, "totals": totals(con, pid)}
