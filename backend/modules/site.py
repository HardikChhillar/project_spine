"""Site: photos, the daily progress report (DPR), purchase orders, deliveries, stock and vendor alerts.

Kaya (engines/kaya) only suggests. Nothing changes progress, stock or an alert until a person confirms the numbers.
Messages to vendors are written here and sent by the person, from their own WhatsApp or email.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Literal, Optional

import pymupdf
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from PIL import Image
from pydantic import BaseModel, Field, field_validator

from backend.core import audit, db, paper
from backend.core.auth import User, require
from backend.modules import boq, plan, schedule
from kaya import check, count, eyes, slip

router = APIRouter(prefix="/api/projects/{pid}/site")
WEATHER = ("Clear", "Cloudy", "Light rain", "Heavy rain", "Very hot", "Windy")
PACK = {("cement", "kg"): ("bag", 50.0), ("white_cement", "kg"): ("bag", 50.0), ("wall_putty", "kg"): ("bag", 40.0), ("block_adhesive", "kg"): ("bag", 40.0), ("steel_fe500", "kg"): ("tonne", 1000.0), ("structural_steel", "kg"): ("tonne", 1000.0)}


def nice(material: str) -> str:
    return material.replace("_", " ").capitalize()


def model() -> Path:
    return db.data_dir() / "models" / "kaya-eyes.onnx"


def program() -> str | None:
    return eyes.helper(db.data_dir() / "bin")


def _day(text: str) -> str:
    return schedule._day(text) or date.today().isoformat()


# ---------------------------------------------------------------- photos
def _photo(r: sqlite3.Row) -> dict:
    return {**{k: r[k] for k in ("id", "kind", "taken", "caption", "source", "created_at")}, **json.loads(r["body"])}


def photo_row(con: sqlite3.Connection, pid: int, photo: int) -> sqlite3.Row:
    r = con.execute("select * from photos where id=? and project_id=?", (photo, pid)).fetchone()
    if r is None:
        raise HTTPException(404, "Photo not found")
    return r


def add_photo(pid: int, user: dict, data: bytes, kind: str, day: str, source: str, task: str = "") -> dict:
    """Cleans, looks, blurs faces, saves. The camera's original is not kept, only its fingerprint."""
    try:
        im, clock = eyes.open_photo(data)
    except eyes.PhotoError as exc:
        raise HTTPException(400, str(exc)) from exc
    seen = eyes.look(im, program())
    if seen is None and kind != "slip":  # never keep a photo whose faces were not looked for
        raise HTTPException(503, "This Mac could not check the photo for faces, so it was not saved. Try again.")
    found = seen["found"] if seen else []
    people = eyes.once([f["box"] for f in found if f["kind"] == "person" and f["confidence"] >= 0.5])
    faces = eyes.once([f["box"] for f in found if f["kind"] == "face"]) if kind != "slip" else []
    words = [{"text": f["text"], "box": f["box"]} for f in found if f["kind"] == "text"][:400]
    like = eyes.recognise(im, model()) if kind != "slip" else None
    eyes.hide_faces(im, faces)
    clean, name = eyes.jpeg(im), f"{uuid.uuid4().hex}.jpg"
    body = {"width": im.width, "height": im.height, "clock": clock, "people": len(people) if seen else None, "faces_hidden": len(faces), "words": words, "like": like, "task": task, "looked": bool(seen),
            "sha_original": hashlib.sha256(data).hexdigest(), "sha": hashlib.sha256(clean).hexdigest()}
    path = db.uploads_dir() / name
    path.write_bytes(clean)
    try:
        with db.tx() as con:
            boq.load(con, pid)
            same = next((r for r in con.execute("select id, taken, body from photos where project_id=?", (pid,)) if json.loads(r["body"])["sha_original"] == body["sha_original"]), None)
            if same:
                raise HTTPException(409, f"This photo was already added on {same['taken']}")
            i = con.execute("insert into photos(project_id,file,kind,taken,body,source,created_by,created_at) values(?,?,?,?,?,?,?,?)", (pid, name, kind, day, json.dumps(body), source, user["id"], db.now())).lastrowid
            audit.record(con, user, "photo.added", pid, photo=i, kind=kind, day=day, source=source, fingerprint=body["sha"])
            return _photo(photo_row(con, pid, i))
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def suggest(photo: dict, tasks: list[dict]) -> list[dict]:
    """Which work the photo most likely shows: what it looks like, what is due now, and any floor name written in it."""
    like, text = (photo.get("like") or {}).get("work"), " ".join(w["text"] for w in photo["words"]).lower()
    out = []
    for t in tasks:
        score, why = {"now": .3, "late": .25, "next": .08, "done": 0}[t["state"]], []
        if t["state"] in ("now", "late"):
            why.append("due now" if t["state"] == "now" else "running late")
        if 0 < t["percent"] < 100:
            score += .1
            why.append("already started")
        if like and like.get(t["stage"], 0) >= .12:
            score += .6 * like[t["stage"]]
            why.insert(0, "looks like this work")
        if t["floor"] != "general" and len(t["floor_name"]) > 4 and t["floor_name"].lower() in text:
            score += .35
            why.append("floor name is in the photo")
        if why:
            out.append({"task": t["key"], "name": f"{t['name']}, {t['floor_name']}", "score": round(score, 2), "why": why})
    return sorted(out, key=lambda x: -x["score"])[:4]


@router.post("/photos")
def upload_photo(pid: int, user: User, file: UploadFile = File(...), kind: Literal["work", "delivery", "slip"] = Form("work"), day: str = Form(...), source: Literal["camera", "upload"] = Form("upload"), task: str = Form("", max_length=60)):
    require(user, "site.edit")
    p = add_photo(pid, user, file.file.read(eyes.MAX_BYTES + 1), kind, _day(day), source, task)
    return {"photo": p, "suggest": _suggest_for(pid, p)}


def _suggest_for(pid: int, p: dict) -> list[dict]:
    if p["kind"] != "work":
        return []
    with db.read() as con:
        state = boq.load(con, pid)
        return suggest(p, schedule.build(state, boq.preview(state), schedule.load(con, pid))["tasks"])


@router.get("/photos/{photo}/suggest")
def photo_suggest(pid: int, photo: int, user: User):
    with db.read() as con:
        p = _photo(photo_row(con, pid, photo))
    return _suggest_for(pid, p)


@router.get("/photos")
def new_photos(pid: int, user: User, after: int = 0):
    """Photos that arrived since the last look, for example from the phone."""
    with db.read() as con:
        return [_photo(r) for r in con.execute("select * from photos where project_id=? and id>? order by id limit 100", (pid, after))]


@router.get("/photos/{photo}.jpg")
def photo_file(pid: int, photo: int, user: User, small: bool = False):
    with db.read() as con:
        path = db.uploads_dir() / photo_row(con, pid, photo)["file"]
    if not path.is_file():
        raise HTTPException(404, "The photo file is missing")
    keep = {"Cache-Control": "private, max-age=604800, immutable"}
    if small:
        tiny = boq.cache_dir("thumbs", 600) / path.name
        if not tiny.is_file():
            with Image.open(path) as im:
                im.thumbnail((420, 420))
                tiny.write_bytes(eyes.jpeg(im, 78))
        path = tiny
    return FileResponse(path, media_type="image/jpeg", headers=keep)


class PhotoEdit(BaseModel):
    caption: str = Field(default="", max_length=300)
    task: str = Field(default="", max_length=60)
    kind: Literal["work", "delivery", "slip"] = "work"


def _locked(con: sqlite3.Connection, pid: int, photo: int) -> str | None:
    for r in con.execute("select day, body from dprs where project_id=? and status='submitted'", (pid,)):
        if photo in json.loads(r["body"])["photos"]:
            return f"the report of {r['day']}"
    for r in con.execute("select day, body from deliveries where project_id=?", (pid,)):
        if photo in json.loads(r["body"])["photos"]:
            return f"the delivery of {r['day']}"
    return None


@router.put("/photos/{photo}")
def edit_photo(pid: int, photo: int, data: PhotoEdit, user: User):
    require(user, "site.edit")
    with db.tx() as con:
        r = photo_row(con, pid, photo)
        if where := _locked(con, pid, photo):
            raise HTTPException(409, f"This photo is part of {where}, so it stays as it is")
        con.execute("update photos set caption=?, kind=?, body=? where id=?", (data.caption.strip(), data.kind, json.dumps({**json.loads(r["body"]), "task": data.task}), photo))
        audit.record(con, user, "photo.changed", pid, photo=photo, kind=data.kind, task=data.task)
        return _photo(photo_row(con, pid, photo))


@router.delete("/photos/{photo}")
def drop_photo(pid: int, photo: int, user: User):
    require(user, "site.edit")
    with db.tx() as con:
        r = photo_row(con, pid, photo)
        if where := _locked(con, pid, photo):
            raise HTTPException(409, f"This photo is evidence for {where}, so it cannot be removed")
        for d in con.execute("select id, body from dprs where project_id=?", (pid,)).fetchall():
            b = json.loads(d["body"])
            if photo in b["photos"]:
                con.execute("update dprs set body=? where id=?", (json.dumps({**b, "photos": [x for x in b["photos"] if x != photo]}), d["id"]))
        con.execute("delete from photos where id=?", (photo,))
        audit.record(con, user, "photo.removed", pid, photo=photo, fingerprint=json.loads(r["body"])["sha"])
    (db.uploads_dir() / r["file"]).unlink(missing_ok=True)
    return {"ok": True}


def _open(pid: int, photo: int) -> tuple[Image.Image, dict]:
    with db.read() as con:
        r = photo_row(con, pid, photo)
    try:
        return Image.open(db.uploads_dir() / r["file"]).convert("RGB"), _photo(r)
    except OSError as exc:
        raise HTTPException(404, "The photo file is missing") from exc


class Box(BaseModel):
    box: tuple[float, float, float, float]


@router.post("/photos/{photo}/count")
def count_photo(pid: int, photo: int, data: Box, user: User):
    im, _ = _open(pid, photo)
    x0, y0, x1, y1 = data.box
    try:
        return {"points": count.alike(im, (max(0, min(x0, x1)), max(0, min(y0, y1)), min(im.width, max(x0, x1)), min(im.height, max(y0, y1))))}
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


class DamageAsk(BaseModel):
    material: str = Field(max_length=80)


@router.post("/photos/{photo}/damage")
def damage_photo(pid: int, photo: int, data: DamageAsk, user: User):
    im, _ = _open(pid, photo)
    got = eyes.damage(im, eyes.looks_like(data.material), model())
    return got or {"level": "cannot", "spots": [], "score": None, "says": "", "kind": None}


class SlipAsk(BaseModel):
    order: int


@router.post("/photos/{photo}/slip")
def read_slip(pid: int, photo: int, data: SlipAsk, user: User):
    with db.read() as con:
        p, o = _photo(photo_row(con, pid, photo)), order_row(con, pid, data.order)
    if not p["words"]:
        raise HTTPException(400, "No text could be read in that photo. Take it closer, flat and in good light, or type the numbers.")
    return {**slip.read(p["words"], json.loads(o["lines"])), "order_number": o["number"]}


@router.post("/eyes")
def get_eyes(pid: int, user: User):
    """Fetch the recognition model once (83 MB). No photo or project detail leaves this computer."""
    require(user, "site.edit")
    if not model().is_file():
        try:
            eyes.fetch(model())
        except eyes.PhotoError as exc:
            raise HTTPException(502, str(exc)) from exc
    return {"model": True}


# ---------------------------------------------------------------- vendors and orders
class Vendor(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    phone: str = Field(default="", max_length=20, pattern=r"^\+?[0-9 -]*$")
    email: str = Field(default="", max_length=120, pattern=r"^([^@\s,;?&]+@[^@\s,;?&]+\.[^@\s,;?&]+)?$")
    note: str = Field(default="", max_length=300)


@router.post("/vendors")
def save_vendor(pid: int, data: Vendor, user: User, vendor: int = 0):
    require(user, "order.edit")
    name = data.name.strip()
    if not name:
        raise HTTPException(400, "Enter the vendor's name")
    with db.tx() as con:
        boq.load(con, pid)
        if con.execute("select 1 from vendors where name=? and id<>?", (name, vendor)).fetchone():
            raise HTTPException(409, "That vendor is already in the list")
        if vendor:
            if not con.execute("update vendors set name=?, phone=?, email=?, note=? where id=?", (name, data.phone.strip(), data.email, data.note, vendor)).rowcount:
                raise HTTPException(404, "Vendor not found")
        else:
            vendor = con.execute("insert into vendors(name,phone,email,note,created_at) values(?,?,?,?,?)", (name, data.phone.strip(), data.email, data.note, db.now())).lastrowid
        audit.record(con, user, "vendor.saved", pid, vendor=vendor, name=name)
        return {"id": vendor}


class OrderLine(BaseModel):
    material: str = Field(min_length=1, max_length=80)
    base: str = Field(max_length=12)            # the unit used by the BOQ and stock
    unit: str = Field(min_length=1, max_length=12)  # the unit it is bought in
    per: float = Field(default=1, gt=0, le=1e6)     # base units in one bought unit
    quantity: float = Field(gt=0, le=1e9)
    name: str = Field(default="", max_length=120)


class Order(BaseModel):
    vendor: int
    due: str = ""
    lines: list[OrderLine] = Field(min_length=1, max_length=60)


def order_row(con: sqlite3.Connection, pid: int, order: int) -> sqlite3.Row:
    r = con.execute("select o.*, v.name vendor, v.phone, v.email from orders o join vendors v on v.id=o.vendor_id where o.id=? and o.project_id=?", (order, pid)).fetchone()
    if r is None:
        raise HTTPException(404, "Order not found")
    return r


def next_number(con: sqlite3.Connection, pid: int) -> str:
    return f"PO-{pid}-{con.execute('select count(*) n from orders where project_id=?', (pid,)).fetchone()['n'] + 1:03d}"


@router.post("/orders")
def add_order(pid: int, data: Order, user: User):
    require(user, "order.edit")
    lines = [{**x.model_dump(), "name": x.name.strip() or nice(x.material)} for x in data.lines]
    if len({(x["material"], x["base"]) for x in lines}) < len(lines):
        raise HTTPException(400, "The same material is on this order twice")
    with db.tx() as con:
        boq.load(con, pid)
        if not con.execute("select 1 from vendors where id=?", (data.vendor,)).fetchone():
            raise HTTPException(404, "Choose a vendor")
        number = next_number(con, pid)
        i = con.execute("insert into orders(project_id,number,vendor_id,due,lines,created_by,created_at) values(?,?,?,?,?,?,?)", (pid, number, data.vendor, _day(data.due) if data.due else "", json.dumps(lines), user["id"], db.now())).lastrowid
        audit.record(con, user, "order.made", pid, order=number, lines=len(lines))
        return {"id": i, "number": number}


@router.delete("/orders/{order}")
def cancel_order(pid: int, order: int, user: User):
    """Stops waiting for the rest. What already arrived stays in stock."""
    require(user, "order.edit")
    with db.tx() as con:
        o = order_row(con, pid, order)
        if o["status"] != "open":
            raise HTTPException(409, "Only an open order can be closed. Withdraw the request if it still waits for approval.")
        con.execute("update orders set status='closed' where id=?", (order,))
        audit.record(con, user, "order.closed", pid, order=o["number"])
    return {"ok": True}


def deliveries(con: sqlite3.Connection, pid: int) -> list[dict]:
    rows = con.execute("select d.*, o.number, v.name vendor from deliveries d join orders o on o.id=d.order_id join vendors v on v.id=o.vendor_id where d.project_id=? order by d.id desc", (pid,))
    return [{**{k: r[k] for k in ("id", "order_id", "day", "number", "vendor", "created_at")}, **json.loads(r["body"]), "verdict": json.loads(r["verdict"])} for r in rows]


def orders(con: sqlite3.Connection, pid: int, came: list[dict]) -> list[dict]:
    before: dict[tuple, float] = defaultdict(float)
    for d in came:
        for x in d["verdict"]["lines"] if not d.get("void") else ():
            before[d["order_id"], x["line"]] += x["accepted"]
    out = []
    for r in con.execute("select o.*, v.name vendor from orders o join vendors v on v.id=o.vendor_id where project_id=? order by o.id desc", (pid,)):
        lines = [{**x, "before": round(before[r["id"], n], 3)} for n, x in enumerate(json.loads(r["lines"]))]
        full = all(x["before"] >= x["quantity"] - 1e-6 for x in lines)
        out.append({**{k: r[k] for k in ("id", "number", "vendor_id", "vendor", "due", "created_at")}, "lines": lines, "status": "received" if full and r["status"] == "open" else r["status"],
                    "late": bool(r["due"]) and not full and r["status"] == "open" and r["due"] < date.today().isoformat()})
    return out


def stock(con: sqlite3.Connection, pid: int, came: list[dict] | None = None, bought: list[dict] | None = None) -> list[dict]:
    """In the store = accepted from deliveries, less what the reported work should have used."""
    came = deliveries(con, pid) if came is None else came
    bought = orders(con, pid, came) if bought is None else bought
    rows: dict[tuple, dict] = {}
    at = lambda m, u: rows.setdefault((m, u), {"material": m, "unit": u, "name": nice(m), "accepted": 0.0, "used": 0.0, "coming": 0.0})  # noqa: E731
    for o in bought:
        for x in o["lines"]:
            r = at(x["material"], x["base"])
            r["accepted"] += x["before"] * x["per"]
            if o["status"] == "open":
                r["coming"] += max(0.0, x["quantity"] - x["before"]) * x["per"]
    for d in con.execute("select body from dprs where project_id=? and status='submitted'", (pid,)):
        for m, u, q in json.loads(d["body"]).get("used", []):
            if (m, u) in rows:
                rows[m, u]["used"] += q
    return [{**r, "accepted": round(r["accepted"], 2), "used": round(r["used"], 2), "coming": round(r["coming"], 2), "on_hand": round(r["accepted"] - r["used"], 2)} for r in sorted(rows.values(), key=lambda r: r["name"])]


# ---------------------------------------------------------------- deliveries
class Line(BaseModel):
    line: int = Field(ge=0, le=59)
    slip: Optional[float] = Field(default=None, ge=0, le=1e9)
    counted: float = Field(ge=0, le=1e9)
    damaged: float = Field(default=0, ge=0, le=1e9)
    how: Literal["counted by hand", "counted on the photo", "measured", "weighed"] = "counted by hand"
    note: str = Field(default="", max_length=200)


class Wrong(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    quantity: float = Field(gt=0, le=1e9)
    unit: str = Field(default="nos", max_length=12)


class Delivery(BaseModel):
    order: int
    day: str
    challan: str = Field(default="", max_length=60)
    vehicle: str = Field(default="", max_length=20)
    lines: list[Line] = Field(default=[], max_length=60)
    wrong: list[Wrong] = Field(default=[], max_length=20)
    photos: list[int] = Field(default=[], max_length=30)

    @field_validator("lines")
    @classmethod
    def sound(cls, v: list[Line]) -> list[Line]:
        if len({x.line for x in v}) < len(v):
            raise ValueError("The same line is entered twice")
        if any(x.damaged > x.counted for x in v):
            raise ValueError("Damaged cannot be more than what was counted")
        return v


def _verdict(con: sqlite3.Connection, pid: int, data: Delivery) -> tuple[sqlite3.Row, dict]:
    if not data.lines and not data.wrong:
        raise HTTPException(400, "Enter what arrived")
    o = order_row(con, pid, data.order)
    mine = next(x for x in orders(con, pid, deliveries(con, pid)) if x["id"] == data.order)
    if any(x.line >= len(mine["lines"]) for x in data.lines):
        raise HTTPException(400, "That line is not on the order")
    return o, check.verify(mine["lines"], [x.model_dump() for x in data.lines], [x.model_dump() for x in data.wrong])


@router.post("/deliveries/check")
def check_delivery(pid: int, data: Delivery, user: User):
    """The verdict without saving anything."""
    with db.read() as con:
        return _verdict(con, pid, data)[1]


def letter(con: sqlite3.Connection, pid: int, user: dict, o: sqlite3.Row, data: Delivery, verdict: dict) -> str:
    kinds = {p["kind"] for p in verdict["problems"]}
    ask = [t for k, t in (("short", "send the missing quantity or correct the bill"), ("damaged", "replace the damaged material or give credit for it"), ("wrong", "take back what we did not order"),
                          ("over", "take back the extra quantity or confirm its price"), ("slip_low", "send a corrected slip")) if k in kinds]
    project = con.execute("select name from projects where id=?", (pid,)).fetchone()["name"]
    where = ", ".join(x for x in (f"slip {data.challan}" if data.challan else "", f"vehicle {data.vehicle}" if data.vehicle else "") if x)
    return "\n".join([f"Dear {o['vendor']},", "", f"Order {o['number']} for {project}: delivery received on {date.fromisoformat(data.day):%d %b %Y}" + (f" ({where})" if where else "") + ". We found:", "",
                      *(f"- {p['text']}" for p in verdict["problems"]), "", f"Please {'; '.join(ask)}. " + (f"We have {len(data.photos)} photo{'s' if len(data.photos) > 1 else ''} as evidence. " if data.photos else "") + "Kindly reply with the date.", "", user["name"]])


@router.post("/deliveries")
def add_delivery(pid: int, data: Delivery, user: User):
    require(user, "site.edit")
    data.day = _day(data.day)
    with db.tx() as con:
        o, verdict = _verdict(con, pid, data)
        if o["status"] != "open":
            raise HTTPException(409, {"waiting": "This order is not approved yet", "rejected": "This order was rejected"}.get(o["status"], "This order is closed"))
        for p in data.photos:
            photo_row(con, pid, p)
        if data.challan and any(d["order_id"] == data.order and d["challan"].strip().lower() == data.challan.strip().lower() and not d.get("void") for d in deliveries(con, pid)):
            raise HTTPException(409, f"Slip {data.challan} is already entered for {o['number']}")
        body = {**data.model_dump(exclude={"order", "day"}), "by": user["name"]}
        i = con.execute("insert into deliveries(project_id,order_id,day,body,verdict,created_by,created_at) values(?,?,?,?,?,?,?)", (pid, data.order, data.day, json.dumps(body), json.dumps(verdict), user["id"], db.now())).lastrowid
        audit.record(con, user, "delivery.received", pid, delivery=i, order=o["number"], day=data.day, accepted="; ".join(f"{x['name']} {check.fmt(x['accepted'])} {x['unit']}" for x in verdict["lines"]), problems=len(verdict["problems"]))
        alert = None
        if verdict["problems"]:
            alert = con.execute("insert into alerts(project_id,vendor_id,delivery_id,message,created_at) values(?,?,?,?,?)", (pid, o["vendor_id"], i, letter(con, pid, user, o, data, verdict), db.now())).lastrowid
            audit.record(con, user, "alert.written", pid, alert=alert, vendor=o["vendor"], problems="; ".join(p["kind"] for p in verdict["problems"]))
        return {"id": i, "verdict": verdict, "alert": alert}


class Reason(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


@router.post("/deliveries/{delivery}/void")
def void_delivery(pid: int, delivery: int, data: Reason, user: User):
    """A wrong entry is crossed out, not deleted."""
    require(user, "order.edit")
    with db.tx() as con:
        r = con.execute("select * from deliveries where id=? and project_id=?", (delivery, pid)).fetchone()
        if r is None:
            raise HTTPException(404, "Delivery not found")
        body = json.loads(r["body"])
        if body.get("void"):
            raise HTTPException(409, "Already crossed out")
        from backend.modules import bills  # bills build on this module
        if used := bills.relies_on(con, pid, r):
            raise HTTPException(409, f"Bill {used} was approved for this material, so the delivery stays as it is")
        con.execute("update deliveries set body=? where id=?", (json.dumps({**body, "void": data.reason}), delivery))
        for a in con.execute("select id, log from alerts where delivery_id=? and status<>'settled'", (delivery,)).fetchall():
            con.execute("update alerts set status='settled', log=? where id=?", (json.dumps([*json.loads(a["log"]), {"at": db.now(), "by": user["name"], "did": "settled", "note": "The delivery entry was crossed out"}]), a["id"]))
        audit.record(con, user, "delivery.crossed_out", pid, delivery=delivery, reason=data.reason)
    return {"ok": True}


class AlertStep(BaseModel):
    did: Literal["sent", "answered", "settled"]
    via: str = Field(default="", max_length=20)
    note: str = Field(default="", max_length=500)
    message: Optional[str] = Field(default=None, max_length=4000)


@router.post("/alerts/{alert}")
def step_alert(pid: int, alert: int, data: AlertStep, user: User):
    require(user, "site.edit")
    with db.tx() as con:
        r = con.execute("select * from alerts where id=? and project_id=?", (alert, pid)).fetchone()
        if r is None:
            raise HTTPException(404, "Alert not found")
        if r["status"] == "settled":
            raise HTTPException(409, "This alert is already settled")
        log = [*json.loads(r["log"]), {"at": db.now(), "by": user["name"], "did": data.did, "via": data.via, "note": data.note}]
        con.execute("update alerts set status=?, log=?, message=? where id=?", (data.did, json.dumps(log), data.message or r["message"], alert))
        audit.record(con, user, f"alert.{data.did}", pid, alert=alert, via=data.via, note=data.note)
    return {"ok": True}


def alerts(con: sqlite3.Connection, pid: int) -> list[dict]:
    rows = con.execute("select a.*, v.name vendor, v.phone, v.email, d.body delivery, o.number, o.id order_id from alerts a join vendors v on v.id=a.vendor_id join deliveries d on d.id=a.delivery_id join orders o on o.id=d.order_id where a.project_id=? order by a.id desc", (pid,))
    return [{**{k: r[k] for k in ("id", "vendor_id", "vendor", "phone", "email", "message", "status", "created_at", "number", "delivery_id")}, "log": json.loads(r["log"]), "photos": json.loads(r["delivery"])["photos"]} for r in rows]


# ---------------------------------------------------------------- daily report
class Crew(BaseModel):
    trade: str = Field(min_length=1, max_length=40)
    count: int = Field(ge=0, le=5000)


class Done(BaseModel):
    task: str = Field(max_length=60)
    activity_id: str = Field(max_length=20)
    quantity: float = Field(gt=0, le=1e9)
    note: str = Field(default="", max_length=200)


class Report(BaseModel):
    weather: Literal["", "Clear", "Cloudy", "Light rain", "Heavy rain", "Very hot", "Windy"] = ""
    hours_lost: float = Field(default=0, ge=0, le=24)
    labour: list[Crew] = Field(default=[], max_length=30)
    work: list[Done] = Field(default=[], max_length=80)
    delays: str = Field(default="", max_length=2000)
    safety: str = Field(default="", max_length=2000)
    tomorrow: str = Field(default="", max_length=2000)
    photos: list[int] = Field(default=[], max_length=60)

    @field_validator("work")
    @classmethod
    def once(cls, v: list[Done]) -> list[Done]:
        if len({(x.task, x.activity_id) for x in v}) < len(v):
            raise ValueError("The same work is entered twice")
        return v


def report_row(con: sqlite3.Connection, pid: int, day: str) -> sqlite3.Row | None:
    return con.execute("select r.*, u.name writer from dprs r join users u on u.id=r.created_by where project_id=? and day=?", (pid, day)).fetchone()


def _report(r: sqlite3.Row | None) -> dict | None:
    return None if r is None else {**{k: r[k] for k in ("day", "status", "percent", "updated_at", "writer")}, **json.loads(r["body"])}


@router.put("/report/{day}")
def save_report(pid: int, day: str, data: Report, user: User):
    require(user, "progress.edit")
    day = _day(day)
    with db.tx() as con:
        boq.load(con, pid)
        r = report_row(con, pid, day)
        if r and r["status"] == "submitted":
            raise HTTPException(409, "This report is submitted. Take it back first to change it.")
        for p in data.photos:
            photo_row(con, pid, p)
        con.execute("insert into dprs(project_id,day,body,created_by,updated_at) values(?,?,?,?,?) on conflict(project_id,day) do update set body=excluded.body, created_by=excluded.created_by, updated_at=excluded.updated_at", (pid, day, data.model_dump_json(), user["id"], db.now()))
        return _report(report_row(con, pid, day))


@router.post("/report/{day}/submit")
def submit_report(pid: int, day: str, user: User):
    """Adds the day's quantities to the progress of the BOQ items. Report and progress are saved together."""
    require(user, "progress.edit")
    day = _day(day)
    if day > date.today().isoformat():
        raise HTTPException(400, "A report cannot be for a day that has not happened yet")
    with db.read() as con:
        r, s = report_row(con, pid, day), schedule.load(con, pid)
    if r is None or r["status"] == "submitted":
        raise HTTPException(409, "Save the report first" if r is None else "This report is already submitted")
    body = json.loads(r["body"])
    if not (body["work"] or body["labour"] or body["photos"] or body["delays"] or body["safety"]):
        raise HTTPException(400, "The report is empty")
    applied: dict[str, list[float]] = {}

    def fn(state: dict) -> dict:
        pre = boq.preview(state)
        tasks = {t["key"]: t for t in schedule.tasks_of(state, pre, s)}
        used: dict[tuple, float] = defaultdict(float)
        for w in body["work"]:
            t = tasks.get(w["task"])
            items = [i for i in t["items"] if pre["items"][i]["activity_id"] == w["activity_id"]] if t else []
            if not items:
                raise HTTPException(409, "Some work in this report is no longer in the BOQ. Remove that line and submit again.")
            left = sum(pre["items"][i]["quantity"] * (1 - plan.pct(state, i) / 100) for i in items)
            name, unit = boq.CATALOG.activities[w["activity_id"]].name, boq.CATALOG.activities[w["activity_id"]].unit
            if w["quantity"] > left * 1.001 + 1e-6:
                raise HTTPException(400, f"{name}, {t['floor_name']}: only {check.fmt(round(left, 2))} {unit} is left in the BOQ, but the report says {check.fmt(w['quantity'])}. Correct the quantity, or add the extra work to the BOQ first.")
            part = min(1.0, w["quantity"] / left) if left > 1e-9 else 1.0
            for i in items:
                old = plan.pct(state, i)
                new = 100 if part >= 0.9995 else round(old + (100 - old) * part, 3)
                applied[i] = [old, new]
                state["progress"][i] = {"percent": new, "by": user["name"], "at": db.now()}
            w.update(name=name, unit=unit, floor=t["floor_name"], stage=t["name"], total=round(sum(pre["items"][i]["quantity"] for i in items), 3), left=round(max(0.0, left - w["quantity"]), 3))
            for m in boq.CATALOG.materials_by_rate.get(boq.CATALOG.default_rate(w["activity_id"]).rate_id, []):
                used[m.material, m.material_unit] += w["quantity"] * m.qty_per_unit
        body["used"], body["applied"] = [[m, u, round(q, 3)] for (m, u), q in used.items()], applied
        return {"day": day, "lines": len(body["work"]), "workers": sum(c["count"] for c in body["labour"]), "photos": len(body["photos"])}

    def also(con: sqlite3.Connection, state: dict) -> None:
        now = report_row(con, pid, day)
        if now is None or now["status"] != r["status"] or now["body"] != r["body"]:
            raise HTTPException(409, "The report was changed by someone else just now. Open it again.")
        percent = schedule.build(state, boq.preview(state), s)["percent"]
        con.execute("update dprs set status='submitted', body=?, percent=?, created_by=?, updated_at=? where project_id=? and day=?", (json.dumps(body), percent, user["id"], db.now(), pid, day))
    boq.change(pid, user, "report.submitted", fn, "progress.edit", also)
    with db.read() as con:
        return _report(report_row(con, pid, day))


@router.post("/report/{day}/take-back")
def take_back(pid: int, day: str, data: Reason, user: User):
    """Reopens the last report and takes its quantities off again."""
    require(user, "progress.edit")
    day = _day(day)
    with db.read() as con:
        r = report_row(con, pid, day)
        last = con.execute("select max(day) d from dprs where project_id=? and status='submitted'", (pid,)).fetchone()["d"]
    if r is None or r["status"] != "submitted":
        raise HTTPException(409, "This report is not submitted")
    if last != day:
        raise HTTPException(409, f"Take back the report of {last} first, because it builds on this one")
    body = json.loads(r["body"])

    def fn(state: dict) -> dict:
        for i, (old, new) in body.pop("applied", {}).items():
            if i in state["progress"] and abs(plan.pct(state, i) - new) > 0.01:
                raise HTTPException(409, "Progress was changed by hand after this report, so it cannot be taken back. Correct the progress in Mission Control.")
            if any(m["item_id"] == i for m in state["measurements"]):
                state["progress"][i] = {"percent": old, "by": user["name"], "at": db.now()}
        body.pop("used", None)
        return {"day": day, "reason": data.reason}

    def also(con: sqlite3.Connection, _: dict) -> None:
        if con.execute("update dprs set status='draft', percent=null, body=?, updated_at=? where project_id=? and day=? and status='submitted'", (json.dumps(body), db.now(), pid, day)).rowcount != 1:
            raise HTTPException(409, "The report was changed by someone else just now. Open it again.")
    boq.change(pid, user, "report.taken_back", fn, "progress.edit", also)
    with db.read() as con:
        return _report(report_row(con, pid, day))


@router.get("/report/{day}.pdf")
def report_pdf(pid: int, day: str, user: User):
    day = _day(day)
    with db.read() as con:
        r = _report(report_row(con, pid, day))
        if r is None:
            raise HTTPException(404, "There is no report for that day")
        name = con.execute("select name from projects where id=?", (pid,)).fetchone()["name"]
        shots = [photo_row(con, pid, p) for p in r["photos"][:12]]
        came = [d for d in deliveries(con, pid) if d["day"] == day and not d.get("void")]
    return Response(_pdf(name, day, r, shots, came), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="DPR-{day}.pdf"'})


def _pdf(name: str, day: str, r: dict, shots: list[sqlite3.Row], came: list[dict]) -> bytes:
    e, rows, files = paper.e, paper.rows, pymupdf.Archive()
    part = [f"<h1>Daily progress report</h1><p><b>{e(name)}</b><br/>{date.fromisoformat(day):%A, %d %B %Y}<br/>Prepared by {e(r['writer'])}. " + ("Submitted." if r["status"] == "submitted" else "<b>DRAFT, not submitted.</b>") + (f" Work done so far, by value: {r['percent']}%." if r["percent"] is not None else "") + "</p>",
            f"<p>Weather: {e(r['weather'] or 'not entered')}. Hours lost: {check.fmt(r['hours_lost'])}.</p>"]
    if r["work"]:
        part.append("<h2>Work done today</h2>" + rows(["Work", "Where", "Today", "Left", "Note"], [[w.get("name", w["activity_id"]), w.get("floor", w["task"]), f"{check.fmt(w['quantity'])} {w.get('unit', '')}", f"{check.fmt(w['left'])} {w['unit']}" if "left" in w else "", w["note"]] for w in r["work"]]))
    if r["labour"]:
        part.append(f"<h2>People on site: {sum(c['count'] for c in r['labour'])}</h2>" + rows(["Trade", "Number"], [[c["trade"], c["count"]] for c in r["labour"]]))
    if came:
        part.append("<h2>Material received</h2>" + rows(["Order", "Vendor", "Accepted", "Problems"], [[d["number"], d["vendor"], "; ".join(f"{x['name']} {check.fmt(x['accepted'])} {x['unit']}" for x in d["verdict"]["lines"]), "; ".join(p["text"] for p in d["verdict"]["problems"]) or "none"] for d in came]))
    for title, key in (("Delays and problems", "delays"), ("Safety", "safety"), ("Plan for tomorrow", "tomorrow")):
        if r[key]:
            part.append(f"<h2>{title}</h2><p>{e(r[key])}</p>")
    if shots:
        part.append("<h2>Photos</h2>")
        for n, s in enumerate(shots):
            path = db.uploads_dir() / s["file"]
            if path.is_file():
                with Image.open(path) as im:
                    im.thumbnail((900, 900))
                    files.add(eyes.jpeg(im, 80), f"p{n}.jpg")
                    w = 300 if im.width >= im.height else 190
                part.append(f"<p><img src=\"p{n}.jpg\" width=\"{w}\"/><br/>{e(s['caption'] or 'Photo')} (no. {s['id']}, fingerprint {json.loads(s['body'])['sha'][:12]})</p>")
    return paper.pdf(part, files)


# ---------------------------------------------------------------- the whole screen
@router.get("")
def get_site(pid: int, user: User, day: str = ""):
    from backend.modules import phone
    day = _day(day) if day else date.today().isoformat()
    with db.read() as con:
        plan_view = schedule.view(con, pid)
        came = deliveries(con, pid)
        bought = orders(con, pid, came)
        reports = [dict(r) for r in con.execute("select day, status, percent from dprs where project_id=? order by day desc limit 60", (pid,))]
        previous = con.execute("select body from dprs where project_id=? and day<? order by day desc limit 1", (pid, day)).fetchone()
        shots = [_photo(r) for r in con.execute("select * from photos where project_id=? order by id desc limit 400", (pid,))]
        materials = sorted({(m.material, m.material_unit) for ms in boq.CATALOG.materials_by_rate.values() for m in ms})
        return {"day": day, "report": _report(report_row(con, pid, day)), "reports": reports, "labour_before": json.loads(previous["body"])["labour"] if previous else [],
                "tasks": [{k: t[k] for k in ("key", "name", "floor_name", "stage", "percent", "state", "starts", "ends")} | {"work": [{"activity_id": w["activity_id"], "name": w["name"], "unit": w["unit"], "left": round(max(0.0, w["gross"] - w["done"]), 3), "total": round(w["gross"], 3)} for w in t["work"] if w["gross"] > 0]} for t in plan_view["tasks"]],
                "photos": shots, "vendors": [dict(v) for v in con.execute("select id, name, phone, email, note from vendors order by name")], "orders": bought, "deliveries": came, "alerts": alerts(con, pid), "stock": stock(con, pid, came, bought),
                "short": [m for m in plan_view["materials"] if m["short"] > 0], "started": plan_view["today"] is not None, "materials": [{"material": m, "base": u, "name": nice(m), "unit": PACK.get((m, u), (u, 1))[0], "per": PACK.get((m, u), (u, 1.0))[1]} for m, u in materials],
                "weather": WEATHER, "eyes": {"model": model().is_file(), "reader": bool(program())}, "phone": phone.status(pid, user)}


def summary(con: sqlite3.Connection, pid: int) -> dict:
    """For Mission Control."""
    today = date.today().isoformat()
    r = report_row(con, pid, today)
    body = json.loads(r["body"]) if r else {}
    waiting = [a for a in alerts(con, pid) if a["status"] != "settled"]
    last = con.execute("select id from photos where project_id=? and kind='work' order by id desc limit 6", (pid,)).fetchall()
    return {"today": r["status"] if r else None, "workers": sum(c["count"] for c in body.get("labour", [])), "alerts": [{"id": a["id"], "vendor": a["vendor"], "number": a["number"], "status": a["status"]} for a in waiting],
            "late_orders": sum(o["late"] for o in orders(con, pid, deliveries(con, pid))), "photos": [p["id"] for p in last], "reports": con.execute("select count(*) n from dprs where project_id=? and status='submitted'", (pid,)).fetchone()["n"]}
