"""Handover: the list of what is still open, the snag list, the papers to hand over, and one pack with a fingerprint for every file."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import sqlite3
import zipfile
from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from backend.core import approvals, audit, db, paper
from backend.core.auth import User, require
from backend.modules import bills, boq, design, papers, plan, schedule, site
from spine_procure.money import rupees

router = APIRouter(prefix="/api/projects/{pid}/handover")
WANTED = [k for k in papers.KINDS if k not in ("contract", "other")]
MAYBE = {"fire", "lift"}  # not every building needs these, so a person says whether this one does


# ---------------------------------------------------------------- snags
class Snag(BaseModel):
    place: str = Field(min_length=1, max_length=120)
    what: str = Field(min_length=3, max_length=500)
    photo: Optional[int] = None


def add_snag(con: sqlite3.Connection, pid: int, user: dict, place: str, what: str, photo: int | None) -> int:
    if photo is not None:
        site.photo_row(con, pid, photo)
    i = con.execute("insert into snags(project_id,place,what,photo_id,created_by,created_at) values(?,?,?,?,?,?)", (pid, place.strip(), what.strip(), photo, user["id"], db.now())).lastrowid
    audit.record(con, user, "snag.added", pid, snag=i, place=place.strip(), what=what.strip())
    return i


@router.post("/snags")
def new_snag(pid: int, data: Snag, user: User):
    require(user, "handover.edit")
    with db.tx() as con:
        boq.load(con, pid)
        return {"id": add_snag(con, pid, user, data.place, data.what, data.photo)}


class SnagStep(BaseModel):
    to: Literal["open", "fixed", "checked"]
    note: str = Field(default="", max_length=300)


@router.post("/snags/{snag}")
def step_snag(pid: int, snag: int, data: SnagStep, user: User):
    """Open, then fixed, then checked. A fault that is not really fixed goes back to open."""
    require(user, "handover.edit")
    with db.tx() as con:
        r = con.execute("select * from snags where id=? and project_id=?", (snag, pid)).fetchone()
        if r is None:
            raise HTTPException(404, "Snag not found")
        if (r["status"], data.to) not in {("open", "fixed"), ("fixed", "checked"), ("fixed", "open"), ("checked", "open")}:
            raise HTTPException(409, "Mark it as fixed first, then check it" if data.to == "checked" else f"This is already {r['status']}")
        log = [*json.loads(r["log"]), {"at": db.now(), "by": user["name"], "to": data.to, "note": data.note.strip()}]
        con.execute("update snags set status=?, log=? where id=?", (data.to, json.dumps(log), snag))
        audit.record(con, user, f"snag.{'reopened' if data.to == 'open' else data.to}", pid, snag=snag, note=data.note.strip())
    return {"ok": True}


def snags(con: sqlite3.Connection, pid: int) -> list[dict]:
    return [{**{k: r[k] for k in ("id", "place", "what", "photo_id", "status", "created_at", "writer")}, "log": json.loads(r["log"])} for r in con.execute("select s.*, u.name writer from snags s join users u on u.id=s.created_by where project_id=? order by status='checked', s.id desc", (pid,))]


# ---------------------------------------------------------------- papers to hand over
class Need(BaseModel):
    needed: Optional[bool] = None  # None: not decided
    reason: str = Field(default="", max_length=300)


@router.put("/papers/{kind}")
def set_need(pid: int, kind: str, data: Need, user: User):
    require(user, "handover.edit")
    if kind not in WANTED:
        raise HTTPException(404, "That paper is not on the list")
    if data.needed is False and len(data.reason.strip()) < 3:
        raise HTTPException(400, "Write why it is not needed")
    with db.tx() as con:
        boq.load(con, pid)
        con.execute("delete from checklist where project_id=? and kind=?", (pid, kind))
        if data.needed is not None:
            con.execute("insert into checklist values(?,?,?,?)", (pid, kind, int(data.needed), data.reason.strip()))
        audit.record(con, user, "paper.need", pid, paper=papers.KINDS[kind], needed={True: "yes", False: "no", None: "not decided"}[data.needed], reason=data.reason.strip())
    return {"ok": True}


def checklist(con: sqlite3.Connection, pid: int) -> list[dict]:
    said = {r["kind"]: r for r in con.execute("select * from checklist where project_id=?", (pid,))}
    have: dict[str, list] = {}
    for d in papers.listing(con, pid):
        have.setdefault(d["kind"], []).append({"id": d["id"], "name": d["name"]})
    out = []
    for k in WANTED:
        needed = bool(said[k]["needed"]) if k in said else None if k in MAYBE else True
        out.append({"kind": k, "name": papers.KINDS[k], "needed": needed, "maybe": k in MAYBE, "reason": said[k]["reason"] if k in said else "", "files": have.get(k, []), "ok": bool(have.get(k)) or needed is False})
    return out


# ---------------------------------------------------------------- what is still open
def facts(con: sqlite3.Connection, pid: int) -> dict:
    v = boq.view(con, pid)
    times = schedule.build(v, v["preview"], schedule.load(con, pid))
    bought = site.orders(con, pid, site.deliveries(con, pid))
    money = bills.totals(con, pid)
    count = lambda q: con.execute(f"select count(*) n from {q}", (pid,)).fetchone()["n"]  # noqa: E731
    return {"signed": v["signed"], "total": v["preview"]["total"], "lines": len(v["preview"]["boq"]), "samples": sum(x["is_sample"] for x in v["preview"]["boq"]), "percent": times["percent"] if v["preview"]["boq"] else 0,
            "orders": len(bought), "orders_open": sum(o["status"] in ("open", "waiting") for o in bought), "alerts": count("alerts where project_id=? and status<>'settled'"), "drafts": count("dprs where project_id=? and status='draft'"),
            "findings": count("findings where project_id=? and status='new'"), "snags": count("snags where project_id=?"), "snags_open": count("snags where project_id=? and status<>'checked'"),
            "bills": money, "unbilled": sum(1 for o in bought for x in o["lines"] if x["before"] > 0) if not money["count"] else 0, "approvals": count("approvals where project_id=? and status='pending' and action<>'handover.approve'"),
            "papers": [{"kind": c["kind"], "ok": c["ok"], "needed": c["needed"]} for c in checklist(con, pid)], "chain": audit.verify(con)["ok"]}


def blockers(f: dict) -> list[dict]:
    """Each with the section where it can be settled."""
    out: list[dict] = []
    add = lambda when, text, go: out.append({"text": text, "go": go}) if when else None  # noqa: E731
    s = lambda n, one, many=None: f"{n} {one if n == 1 else many or one + 's'}"  # noqa: E731
    add(not f["chain"], "The audit log was altered. This must be explained before a handover.", "audit")
    add(not f["signed"], "The BOQ is not signed off", "boq")
    add(f["signed"] and f["signed"]["changed"], "The BOQ changed after it was signed off", "boq")
    add(f["samples"], f"{s(f['samples'], 'BOQ line')} with a placeholder rate", "boq")
    add(f["percent"] < 100, f"Work is {f['percent']:g}% done", "mission")
    add(f["drafts"], f"{s(f['drafts'], 'daily report')} not submitted", "site")
    add(f["orders_open"], f"{s(f['orders_open'], 'order')} not finished or closed", "procure")
    add(f["alerts"], f"{s(f['alerts'], 'vendor alert')} not settled", "site")
    add(f["findings"], f"{s(f['findings'], 'Colab finding')} not looked at", "site")
    add(f["bills"]["open"], f"{s(f['bills']['open'], 'bill')} not approved or cancelled", "bills")
    add(f["bills"]["to_pay"] > 0, f"{rupees(f['bills']['to_pay'])} approved but not marked as paid", "bills")
    add(f["unbilled"], "Material was received but no bill is entered", "bills")
    add(f["snags_open"], f"{s(f['snags_open'], 'snag')} not fixed and checked", "bills")
    add(f["approvals"], f"{s(f['approvals'], 'request')} waiting for a decision", "mission")
    unsure = [c for c in f["papers"] if c["needed"] is None and not c["ok"]]
    missing = [c for c in f["papers"] if c["needed"] and not c["ok"]]
    add(missing, "Missing: " + ", ".join(papers.KINDS[c["kind"]] for c in missing), "bills")
    add(unsure, "Say if this building needs: " + ", ".join(papers.KINDS[c["kind"]] for c in unsure), "bills")
    return out


def checksum(con: sqlite3.Connection, pid: int, f: dict) -> str:
    more = {"boq": boq.checksum(boq.load(con, pid)), "papers": [[d["kind"], d["name"], d["sha"]] for d in papers.listing(con, pid)], "snags": [[x["id"], x["status"]] for x in snags(con, pid)]}
    return hashlib.sha256(audit.canonical({**f, "signed": f["signed"] and f["signed"]["version"], **more}).encode()).hexdigest()


class Ask(BaseModel):
    reason: str = Field(default="", max_length=1000)


@router.post("/ask")
def ask(pid: int, data: Ask, user: User):
    require(user, "handover.edit")
    with db.tx() as con:
        f = facts(con, pid)
        left, reason = blockers(f), data.reason.strip()
        if not f["chain"]:
            raise HTTPException(409, left[0]["text"])
        if left and len(reason) < 10:
            raise HTTPException(400, f"{len(left)} thing{'s are' if len(left) > 1 else ' is'} still open. Write why you hand over now and who will finish {'them' if len(left) > 1 else 'it'}.")
        name = con.execute("select name from projects where id=?", (pid,)).fetchone()["name"]
        approvals.request(con, user, pid, "handover.approve", f"Hand over {name}" + (f" with {len(left)} open point{'s' if len(left) > 1 else ''}" if left else ""), {"checksum": checksum(con, pid, f), "open": [b["text"] for b in left], "reason": reason, "facts": f})
    return {"ok": True}


def _approved(con: sqlite3.Connection, ask: dict, user: dict) -> None:
    pid, p = ask["project_id"], ask["payload"]
    if checksum(con, pid, facts(con, pid)) != p["checksum"]:
        raise HTTPException(409, "The project changed after this was requested. Reject it and ask again.")
    con.execute("insert into handovers(project_id,checksum,body,approval_id,created_at) values(?,?,?,?,?)", (pid, p["checksum"], json.dumps(p), ask["id"], db.now()))
    audit.record(con, user, "project.handed_over", pid, open_points=len(p["open"]), reason=p["reason"])


approvals.ON_APPROVE["handover.approve"] = _approved


def done(con: sqlite3.Connection, pid: int) -> dict | None:
    r = con.execute("select h.*, u.name approver, q.name asker from handovers h join approvals a on a.id=h.approval_id join users u on u.id=a.decided_by join users q on q.id=a.requested_by where h.project_id=? order by h.id desc limit 1", (pid,)).fetchone()
    if r is None:
        return None
    p = json.loads(r["body"])
    return {"at": r["created_at"], "approver": r["approver"], "asker": r["asker"], "open": p["open"], "reason": p["reason"], "checksum": r["checksum"], "changed": checksum(con, pid, facts(con, pid)) != r["checksum"]}


@router.get("")
def get_handover(pid: int, user: User):
    with db.read() as con:
        f = facts(con, pid)
        waiting = con.execute("select a.id, a.requested_by, u.name requester from approvals a join users u on u.id=a.requested_by where project_id=? and action='handover.approve' and status='pending'", (pid,)).fetchone()
        return {"facts": f, "blockers": blockers(f), "snags": snags(con, pid), "checklist": checklist(con, pid), "papers": papers.listing(con, pid), "kinds": papers.KINDS, "done": done(con, pid), "waiting": dict(waiting) if waiting else None}


# ---------------------------------------------------------------- the pack
def _csv(heads: list[str], data: list[list]) -> bytes:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(heads)
    w.writerows([[boq._safe(c) for c in r] for r in data])
    return out.getvalue().encode("utf-8-sig")


@router.get("/pack.zip")
def pack(pid: int, user: User):
    """Everything in one file. The manifest lists each file's SHA-256, so a later change shows."""
    with db.read() as con:
        f, got, left = facts(con, pid), done(con, pid), None
        left = blockers(f)
        project = dict(con.execute("select * from projects where id=?", (pid,)).fetchone())
        listed, faults = checklist(con, pid), snags(con, pid)
        days = [r["day"] for r in con.execute("select day from dprs where project_id=? and status='submitted' order by day", (pid,))]
        docs = [dict(r) for r in con.execute("select * from documents where project_id=? order by id", (pid,))]
        shots = [dict(r) for r in con.execute("select id, taken, kind, caption, file from photos where project_id=? order by id", (pid,))]
        paid, came, log = bills.listing(con, pid), site.deliveries(con, pid), audit.events(con, pid, 100000)
        version = con.execute("select max(version) n from designs where project_id=?", (pid,)).fetchone()["n"]
        drawing = boq.load(con, pid)["drawing"]
    files: dict[str, bytes] = {}
    good = got and not got["changed"]
    e = paper.e
    part = [f"<h1>Handover record</h1><p><b>{e(project['name'])}</b>" + "".join(f"<br/>{t}: {e(project[k])}" for t, k in (("Client", "client"), ("Location", "location")) if project[k]) + f"<br/>Made on {date.today():%d %b %Y}</p>",
            f"<p><b>{'Handed over on ' + got['at'][:10] + '. Asked by ' + e(got['asker']) + ', approved by ' + e(got['approver']) + '.' if good else 'DRAFT. This project is not handed over' + (' in its present state: it changed after the approval.' if got else '.')}</b></p>",
            paper.rows(["", ""], [["BOQ total", f"Rs {f['total']:,.2f}"], ["BOQ signed off", f"Version {f['signed']['version']} by {f['signed']['signed_by']}" if f["signed"] else "No"], ["Work done, by value", f"{f['percent']:g}%"], ["Supplier bills approved", rupees(f["bills"]["certified"])], ["Marked as paid", rupees(f["bills"]["paid"])], ["Daily reports", len(days)], ["Snags checked", f"{f['snags'] - f['snags_open']} of {f['snags']}"]])]
    points = got["open"] if good else [b["text"] for b in left]
    if points:
        part.append("<h2>Still open</h2><ul>" + "".join(f"<li>{e(x)}</li>" for x in points) + "</ul>" + (f"<p>Reason: {e(got['reason'])}</p>" if good and got["reason"] else ""))
    part.append("<h2>Papers</h2>" + paper.rows(["Paper", "Status"], [[c["name"], ", ".join(x["name"] for x in c["files"]) or (f"Not needed: {c['reason']}" if c["needed"] is False else "Missing" if c["needed"] else "Not decided")] for c in listed]))
    if faults:
        part.append("<h2>Snags</h2>" + paper.rows(["Place", "What", "Status"], [[x["place"], x["what"], x["status"]] for x in faults]))
    part.append("<p>This record collects what people entered. It is not a completion, safety or legal certificate.</p>")
    files["1 Handover record.pdf"] = paper.pdf(part)
    files["2 BOQ/BOQ.xlsx"] = boq.export_xlsx(pid, user).body
    if drawing:
        files["2 BOQ/BOQ report.pdf"] = boq.report_pdf(pid, user).body
    if version:
        files[f"3 Design/Plan version {version}.dxf"] = design.download(pid, version, "dxf", user).body
    for d in days:
        files[f"4 Daily reports/DPR-{d}.pdf"] = site.report_pdf(pid, d, user).body
    files["5 Money/Supplier bills.csv"] = _csv(["Bill", "Vendor", "Order", "Date", "Status", "Bill total", "Approved", "Still to pay", "Note"], [[b["number"], b["vendor"], b["order_number"], b["day"], b["status"], b["stated"] / 100, (b["certified"] or 0) / 100, (b["left"] or 0) / 100, b["note"]] for b in paid])
    files["5 Money/Deliveries.csv"] = _csv(["Day", "Order", "Vendor", "Slip", "Material", "Accepted", "Unit", "Crossed out"], [[d["day"], d["number"], d["vendor"], d["challan"], x["name"], x["accepted"], x["unit"], d.get("void") or ""] for d in came for x in d["verdict"]["lines"]])
    clean = lambda t: re.sub(r"[^\w .()-]", "_", t).strip(". ") or "file"  # noqa: E731
    gone = []
    for d in docs:
        path = db.uploads_dir() / d["file"]
        if path.is_file():
            files[f"6 Papers/{clean(papers.KINDS.get(d['kind'], 'Other'))}/{d['id']} {clean(d['name'])}"] = path.read_bytes()
        else:
            gone.append(d["name"])
    for s in shots:
        path = db.uploads_dir() / s["file"]
        if path.is_file():
            files[f"7 Photos/{s['taken']} {s['kind']} {s['id']}.jpg"] = path.read_bytes()
        else:
            gone.append(f"photo {s['id']}")
    files["8 Audit log.json"] = json.dumps(log, indent=1, ensure_ascii=False).encode()
    listing = [f"{hashlib.sha256(b).hexdigest()}  {n}" for n, b in files.items()]
    files["Fingerprints (SHA-256).txt"] = ("\n".join(listing + [f"MISSING FILE  {n}" for n in gone]) + "\n").encode()
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in files.items():
            z.writestr(n, b, zipfile.ZIP_STORED if n.endswith((".jpg", ".pdf", ".xlsx", ".png")) else None)
    return Response(out.getvalue(), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="handover-{pid}{"" if good else "-draft"}.zip"'})


def summary(con: sqlite3.Connection, pid: int) -> dict:
    got = done(con, pid)
    return {"done": bool(got and not got["changed"]), "changed": bool(got and got["changed"]), "open": len(blockers(facts(con, pid))), **bills.totals(con, pid)}
