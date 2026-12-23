"""Takeoff, measurement sheet, BOQ/BOM, rate choices, rule checks and sign-off. Everything is saved per project."""
from __future__ import annotations

import copy
import csv
import hashlib
import io
import json
import math
import os
import re
import sqlite3
import tempfile
import threading
import uuid
from dataclasses import asdict
from typing import Any, Callable, Literal, Optional

import pymupdf
from fastapi import APIRouter, File, HTTPException, Response, UploadFile
from openpyxl import Workbook
from pydantic import BaseModel, Field

from backend import ROOT
from backend.core import approvals, audit, db
from backend.core.auth import User, require
from backend.modules import location, rates
from boq.audit_pdf import build_audit_pdf
from boq.extractor import align_dimensions_for_formula, extract_page_suggestions, generate_sample_drawing_pdf
from boq.graph import ActivityGraph
from boq.matcher import Matcher
from boq.models import Measurement
from boq.pipeline import BoqPipeline
from boq.repository import Catalog, load_measurements
from boq.specs import extract_specs
from boq.takeoff import MarkInput, TakeoffError, _measurement_from_annotation
from flow.domains import DOMAINS
from flow.rules import RuleRegistry

router = APIRouter(prefix="/api/projects/{pid}/boq")
catalog_router = APIRouter(prefix="/api/catalog")
CATALOG_DIR = ROOT / "data" / "catalog"
CATALOG = Catalog.load(CATALOG_DIR)
GRAPH = ActivityGraph.load(CATALOG_DIR / "edges.csv", CATALOG)
MATCHER = Matcher(CATALOG, graph=GRAPH)
RULES = RuleRegistry()
MAX_PDF = 50 * 1024 * 1024
PDF_LOCK = threading.Lock()  # PyMuPDF is not safe to use from several threads at once
FIELDS = tuple(Measurement.__dataclass_fields__)
EMPTY: dict[str, Any] = {"drawing": None, "scales": {}, "scale_refs": {}, "annotations": {}, "measurements": [],
                         "overrides": {}, "rates": {}, "waivers": {}, "progress": {}, "norms": {}, "prices": {}, "markup": {"water": 1.0, "overhead": 15.0, "gst": 0.0}, "client_boq": None, "design_version": None}


# What each drawing tool can measure. A length is only ever priced per metre, and so on; volumes have their own tools.
TOOL_UNITS = {"line": {"m", "cum", "kg", "sqm"}, "area": {"sqm", "cum"}, "count": {"nos"}}


# ---------------------------------------------------------------- activities
def fixed_breadth(act) -> float | None:
    """Wall thickness written into the activity, such as 230 mm. It is part of what the rate pays for, so it cannot be changed."""
    mm = extract_specs(act.spec_text).thickness_mm if act and act.element_type == "wall" and act.unit == "cum" else None
    return round(mm / 1000, 4) if mm else None


def describe(act) -> dict:
    facts = re.findall(r"\d+x\d+|\d+(?::\d+)+|\b(?:M|Fe)\d+\b|\d+(?:\.\d+)?\s?(?:sq mm|mm|litre|km|W|A|m)\b(?:\s(?:thick|wide|high))?|\d+ coats?", act.spec_text)
    return {"activity_id": act.activity_id, "name": act.name, "unit": act.unit, "domain": act.domain, "spec": act.spec_text, "also": ", ".join(act.synonyms), "formula": act.formula,
            "element_type": act.element_type, "sides": act.default_sides, "fixed_breadth": fixed_breadth(act), "facts": facts, "source": act.source_ref,
            "verified": act.verified, "sample_rate": CATALOG.default_rate(act.activity_id).rate}


# ---------------------------------------------------------------- state
def load(con: sqlite3.Connection, pid: int) -> dict:
    if con.execute("select 1 from projects where id=?", (pid,)).fetchone() is None:
        raise HTTPException(404, "Project not found")
    row = con.execute("select rev, body from boq_state where project_id=?", (pid,)).fetchone()
    return {**copy.deepcopy(EMPTY), **json.loads(row["body"]), "rev": row["rev"]} if row else {**copy.deepcopy(EMPTY), "rev": 0}


def change(pid: int, user: dict, action: str, fn: Callable[[dict], dict], permission: str = "boq.edit") -> dict:
    """Read, change, save and log as one transaction. `fn` edits the state and returns what to log."""
    require(user, permission)
    with db.tx() as con:
        state = load(con, pid)
        try:
            detail = fn(state)
        except TakeoffError as exc:
            raise HTTPException(400, str(exc)) from exc
        rev = state.pop("rev") + 1
        con.execute("insert or replace into boq_state values(?,?,?)", (pid, rev, json.dumps(state)))
        audit.record(con, user, action, pid, **detail)
        return view(con, pid)


def checksum(state: dict) -> str:
    """Covers everything that affects the numbers, so a signature belongs to exactly one set of inputs."""
    keep = {k: state[k] for k in ("measurements", "overrides", "rates", "waivers", "scales", "annotations", "drawing")}
    return hashlib.sha256(audit.canonical(keep).encode()).hexdigest()


# ---------------------------------------------------------------- calculation
def preview(state: dict) -> dict:
    ms = [Measurement(**{k: v for k, v in row.items() if k in FIELDS}) for row in state["measurements"]]
    rep = BoqPipeline(CATALOG, matcher=MATCHER, overrides=state["overrides"], graph=GRAPH).run(ms)
    lines = []
    for line in rep.boq:
        row = asdict(line)
        chosen = state["rates"].get(line.activity_id)
        if chosen:
            row.update(rate=chosen["rate"], amount=round(line.quantity * chosen["rate"], 2),
                       rate_source=chosen["source"], is_sample=False)
        lines.append(row)
    rows = [asdict(a) for a in rep.audit]
    return {"boq": lines, "bom": [{"material": m, "unit": u, "quantity": q} for (m, u), q in rep.bom.items()],
            "items": {r["item_id"]: r for r in rows}, "review": [r for r in rows if r["status"] in ("review", "no_match", "error")],
            "warnings": rep.warnings, "total": round(sum(x["amount"] for x in lines), 2)}


def checks(state: dict, pre: dict) -> list[dict]:
    """Sample rule checks (UNVERIFIED). A waiver counts only while the finding it was written for is unchanged."""
    act_of = {i: r["activity_id"] for i, r in pre["items"].items() if r["quantity"] is not None}
    ms = [Measurement(**{k: v for k, v in row.items() if k in FIELDS}) for row in state["measurements"] if row["item_id"] in act_of]
    by_item: dict[str, dict] = {}
    for fn in DOMAINS.values():
        for r in fn(ms, act_of, RULES):
            by_item.setdefault(r["item_id"], {})[r["rule_id"]] = r
    found = []
    for item, rs in by_item.items():
        s, a = rs.get("STR-SLAB-LD"), rs.get("ARCH-SLAB-MAXT")
        if s and (s["ratio"] > s["limit"] or s["actual_thickness"] <= RULES.params("STR-SLAB-LD")["cover_m"]):
            found.append((f"span:{item}", item, f"Slab span/depth is {s['ratio']}, above the sample limit {s['limit']}. "
                                                f"The sample rule asks for at least {s['required_thickness']} m.", s["trace"]))
        if a and a["actual_thickness"] > a["max_thickness"]:
            found.append((f"thick:{item}", item, f"Slab is {a['actual_thickness']} m thick; the brief allows {a['max_thickness']} m.", a["trace"]))
    return [{"id": i, "item_id": item, "detail": d, "trace": t,
             "waiver": w if (w := state["waivers"].get(i)) and w["detail"] == d else None} for i, item, d, t in found]


def view(con: sqlite3.Connection, pid: int) -> dict:
    state = load(con, pid)
    pre = preview(state)
    found = checks(state, pre)
    blockers = []
    if not pre["boq"]:
        blockers.append("Add at least one measurement that can be priced")
    if pre["review"]:
        blockers.append(f"{len(pre['review'])} item(s) need a decision")
    if open_checks := [c for c in found if not c["waiver"]]:
        blockers.append(f"{len(open_checks)} rule check(s) need a fix or a written waiver")
    snap = con.execute("""select s.version, s.checksum, s.created_at, u.name signed_by from boq_snapshots s join approvals a on a.id=s.approval_id
                          join users u on u.id=a.decided_by where s.project_id=? order by version desc limit 1""", (pid,)).fetchone()
    ask = con.execute("select id from approvals where project_id=? and action='boq.signoff' and status='pending'", (pid,)).fetchone()
    signed = {**dict(snap), "changed": snap["checksum"] != checksum(state)} if snap else None
    return {**state, "preview": pre, "checks": found, "blockers": blockers, "signed": signed, "pending_signoff": ask["id"] if ask else None}


@router.get("")
def get_view(pid: int, user: User):
    with db.read() as con:
        return view(con, pid)


# ---------------------------------------------------------------- drawing
def _pdf(state: dict) -> str:
    path = db.uploads_dir() / state["drawing"]["file"] if state["drawing"] else None
    if path is None or not path.is_file():
        raise HTTPException(400, "Upload a PDF drawing first")
    return str(path)


def _check_page(state: dict, page: int) -> None:
    _pdf(state)
    if not 0 <= page < state["drawing"]["pages"]:
        raise HTTPException(404, "That page does not exist")


def _attach(pid: int, user: dict, name: str, content: bytes) -> dict:
    try:
        with PDF_LOCK, pymupdf.open(stream=content, filetype="pdf") as doc:
            if doc.needs_pass or not len(doc):
                raise ValueError
            pages = len(doc)
    except Exception as exc:
        raise HTTPException(400, "This is not a readable, unlocked PDF") from exc
    file = f"{uuid.uuid4().hex}.pdf"
    path = db.uploads_dir() / file
    path.write_bytes(content)

    def fn(s: dict) -> dict:
        marked = {a["id"] for marks in s["annotations"].values() for a in marks}  # they belong to the old drawing
        s["measurements"] = [m for m in s["measurements"] if m["item_id"] not in marked]
        s["overrides"] = {k: v for k, v in s["overrides"].items() if k not in marked}
        s["progress"] = {k: v for k, v in s["progress"].items() if k not in marked}
        s.update(drawing={"file": file, "name": name[:200], "pages": pages}, scales={}, scale_refs={}, annotations={})
        return {"name": name[:200], "pages": pages, "removed_marks": len(marked)}

    try:
        return change(pid, user, "drawing.attached", fn)
    except BaseException:
        path.unlink(missing_ok=True)
        raise


@router.post("/drawing")
def upload(pid: int, user: User, file: UploadFile = File(...)):
    require(user, "boq.edit")
    content = file.file.read(MAX_PDF + 1)
    if len(content) > MAX_PDF:
        raise HTTPException(413, "The PDF is larger than 50 MB")
    return _attach(pid, user, os.path.basename(file.filename or "drawing.pdf"), content)


@router.post("/drawing/sample")
def sample_drawing(pid: int, user: User):
    with PDF_LOCK:
        content = generate_sample_drawing_pdf()
    return _attach(pid, user, "Sample drawing.pdf", content)


@router.get("/page/{page}")
def page_image(pid: int, page: int, user: User, zoom: float = 1.5):
    with db.read() as con:
        state = load(con, pid)
    _check_page(state, page)
    with PDF_LOCK, pymupdf.open(_pdf(state)) as doc:
        p = doc[page]
        zoom = min(max(zoom, 0.25), 4, 5000 / max(p.rect.width, p.rect.height))
        png = p.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False).tobytes("png")
        return Response(png, media_type="image/png", headers={"X-Page-Width": str(p.rect.width), "Cache-Control": "no-store"})


class ScaleInput(BaseModel):
    page: int = Field(ge=0)
    points: list[tuple[float, float]] = Field(default=[], max_length=2)
    metres: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)
    ratio_scale: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)  # metres per PDF point, as read from the drawing


@router.post("/scale")
def set_scale(pid: int, data: ScaleInput, user: User):
    def fn(s: dict) -> dict:
        _check_page(s, data.page)
        if any(s["annotations"].get(str(data.page), [])) and str(data.page) in s["scales"]:
            raise HTTPException(409, "This page already has measurements at its current scale. Delete them before changing the scale.")
        if data.metres and len(data.points) == 2 and math.dist(*data.points) > 0.01:
            scale = data.metres / math.dist(*data.points)
            s["scale_refs"][str(data.page)] = {"points": data.points, "label": f"{data.metres:g} m"}
        elif data.ratio_scale:
            scale = data.ratio_scale
        else:
            raise HTTPException(400, "Click two different points and enter the real distance")
        s["scales"][str(data.page)] = scale
        return {"page": data.page + 1, "metres_per_point": f"{scale:.8f}"}
    return change(pid, user, "scale.set", fn)


@router.post("/scan/{page}")
def scan(pid: int, page: int, user: User):
    with db.read() as con:
        state = load(con, pid)
    _check_page(state, page)
    with PDF_LOCK, pymupdf.open(_pdf(state)) as doc:
        return extract_page_suggestions(doc[page], scale=state["scales"].get(str(page), 0.0), matcher=MATCHER)


# ---------------------------------------------------------------- measurements
class Row(BaseModel):
    item_id: str = Field(default="", max_length=64)
    description: str = Field(min_length=1, max_length=500)
    measure_as: Literal["cum", "sqm", "m", "kg", "nos"]
    element_type: Optional[str] = Field(default=None, max_length=64)
    nos: float = Field(default=1, ge=0, allow_inf_nan=False)
    length: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    breadth: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    height: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    dia_mm: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    sides: Optional[int] = Field(default=None, ge=1, le=10)
    deduct: bool = False
    activity_id: Optional[str] = None


class ScanAccept(BaseModel):
    page: int = Field(ge=0)
    items: list[dict] = Field(min_length=1, max_length=300)


def _activity(aid: str | None):
    if not aid:
        return None
    if aid not in CATALOG.activities:
        raise HTTPException(400, "That activity is not in the catalog")
    return CATALOG.activities[aid]


def _put(state: dict, data: Row, source: str, page: int | None = None, replace: str | None = None) -> str:
    act = _activity(data.activity_id)
    row = data.model_dump(exclude={"activity_id"})
    if act:
        if act.unit != data.measure_as:
            raise HTTPException(400, f"{act.name} is measured in {act.unit}, not {data.measure_as}")
        row = align_dimensions_for_formula(row, act.formula)
        if fixed := fixed_breadth(act):
            if row["height"] is None and row["breadth"] and row["breadth"] != fixed:
                row["height"] = row["breadth"]  # "1.00 x 2.10" on a wall opening is width x height
            row["breadth"] = fixed
    row["item_id"] = replace or data.item_id.strip() or f"M-{uuid.uuid4().hex[:6].upper()}"
    if replace:
        i = next((i for i, m in enumerate(state["measurements"]) if m["item_id"] == replace), None)
        if i is None:
            raise HTTPException(404, "Item not found")
        old = state["measurements"][i]
        state["measurements"][i] = {**row, "source": old["source"], "page_num": old["page_num"]}
    else:
        if any(m["item_id"] == row["item_id"] for m in state["measurements"]):
            raise HTTPException(409, f"Item {row['item_id']} already exists")
        state["measurements"].append({**row, "source": source, "page_num": page})
    state["overrides"].pop(row["item_id"], None)
    if act:
        state["overrides"][row["item_id"]] = act.activity_id
    return row["item_id"]


@router.post("/scan-accept")
def scan_accept(pid: int, data: ScanAccept, user: User):
    def fn(s: dict) -> dict:
        _check_page(s, data.page)
        for it in data.items:
            # An unsure match stays unlinked, so it lands in the review list instead of being priced.
            aid = it.get("suggested_activity_id") if it.get("match_status") == "auto" else None
            try:
                row = Row(**{k: it.get(k) for k in Row.model_fields if k in it and k not in ("item_id", "activity_id") and it[k] is not None},
                          item_id=f"PDF-{uuid.uuid4().hex[:6].upper()}", activity_id=aid)
                pts = [[float(x), float(y)] for x, y in it["points"]][:100]
            except (ValueError, TypeError, KeyError) as exc:
                raise HTTPException(400, f"Could not add '{str(it.get('item_name'))[:40]}': check its values") from exc
            iid = _put(s, row, "scanned", data.page)
            s["annotations"].setdefault(str(data.page), []).append({
                "id": iid, "kind": it.get("kind") if it.get("kind") in ("line", "area", "count") else "area", "points": pts,
                "label": str(it.get("item_name") or row.description)[:60], "audit_status": "pending",
                "label_pos": [sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)]})
        return {"page": data.page + 1, "count": len(data.items)}
    return change(pid, user, "scan.accepted", fn)


@router.post("/mark")
def mark(pid: int, data: MarkInput, user: User):
    def fn(s: dict) -> dict:
        _check_page(s, data.page_num)
        if any(len(p) != 2 or not all(map(math.isfinite, p)) for p in data.points):
            raise HTTPException(400, "The marked points are not valid")
        act = _activity(data.activity_id)
        if act:
            names = set(re.findall(r"[A-Z]", act.formula))
            if act.unit not in TOOL_UNITS[data.kind] or (data.kind != "count" and "L" not in names) or (data.kind == "line" and act.unit == "sqm" and "B" in names):
                raise HTTPException(400, f"{act.name} is measured in {act.unit}, so this tool cannot measure it")
            if data.kind == "line":
                data.breadth = fixed_breadth(act) or data.breadth
            missing = [label for key, label, value in (("B", "breadth", data.breadth if data.kind == "line" else 1), ("D", "bar diameter", data.dia_mm),
                       ("H", "height or depth", data.height or (act.unit == "sqm" and data.kind == "area"))) if key in names and not value]
            if missing:
                raise HTTPException(400, "Enter the " + " and ".join(missing))
        row, note = _measurement_from_annotation(data, act, data.points, s["scales"].get(str(data.page_num), 0.0))
        row.pop("activity_id")
        s["measurements"].append(row)
        if act:
            s["overrides"][row["item_id"]] = act.activity_id
        s["annotations"].setdefault(str(data.page_num), []).append(note)
        return {"item_id": row["item_id"], "label": note["label"], "page": data.page_num + 1}
    return change(pid, user, "drawing.marked", fn)


@router.post("/items")
def add_item(pid: int, data: Row, user: User):
    return change(pid, user, "item.added", lambda s: {"item_id": _put(s, data, "manual"), "description": data.description})


@router.put("/items/{item_id}")
def edit_item(pid: int, item_id: str, data: Row, user: User):
    return change(pid, user, "item.changed", lambda s: {"item_id": _put(s, data, "", replace=item_id), "description": data.description,
                                                        "dimensions": audit.canonical([str(x) for x in (data.nos, data.length, data.breadth, data.height)])})


class Link(BaseModel):
    activity_id: str


@router.post("/items/{item_id}/link")
def link_item(pid: int, item_id: str, data: Link, user: User):
    """A person decides which activity an item is."""
    def fn(s: dict) -> dict:
        row = next((m for m in s["measurements"] if m["item_id"] == item_id), None)
        if row is None:
            raise HTTPException(404, "Item not found")
        _put(s, Row(**{k: row.get(k) for k in Row.model_fields if k != "activity_id"}, activity_id=data.activity_id), "", replace=item_id)
        return {"item_id": item_id, "activity_id": data.activity_id}
    return change(pid, user, "item.linked", fn)


class Assign(BaseModel):
    item_ids: list[str] = Field(min_length=1, max_length=500)
    activity_id: str


@router.post("/assign")
def assign(pid: int, data: Assign, user: User):
    """Give one activity to many measured sizes at once. All or nothing."""
    def fn(s: dict) -> dict:
        for iid in dict.fromkeys(data.item_ids):
            row = next((m for m in s["measurements"] if m["item_id"] == iid), None)
            if row is None:
                raise HTTPException(404, f"Item {iid} not found")
            _put(s, Row(**{k: row.get(k) for k in Row.model_fields if k != "activity_id"}, activity_id=data.activity_id), "", replace=iid)
        return {"activity_id": data.activity_id, "count": len(set(data.item_ids))}
    return change(pid, user, "items.assigned", fn)


@router.delete("/items/{item_id}")
def delete_item(pid: int, item_id: str, user: User):
    def fn(s: dict) -> dict:
        if not any(m["item_id"] == item_id for m in s["measurements"]):
            raise HTTPException(404, "Item not found")
        s["measurements"] = [m for m in s["measurements"] if m["item_id"] != item_id]
        s["overrides"].pop(item_id, None)
        s["progress"].pop(item_id, None)
        s["annotations"] = {p: [a for a in marks if a["id"] != item_id] for p, marks in s["annotations"].items()}
        return {"item_id": item_id}
    return change(pid, user, "item.deleted", fn)


@router.post("/sample-items")
def sample_items(pid: int, user: User):
    def fn(s: dict) -> dict:
        have, n = {m["item_id"] for m in s["measurements"]}, 0
        for m in load_measurements(CATALOG_DIR / "measurements.csv"):
            if m.item_id not in have:
                s["measurements"].append({**asdict(m), "source": "sample", "page_num": None})
                n += 1
        return {"count": n}
    return change(pid, user, "items.sample_loaded", fn)


@router.post("/import-csv")
def import_csv(pid: int, user: User, file: UploadFile = File(...)):
    require(user, "boq.edit")
    try:
        lines = list(csv.DictReader(io.StringIO(file.file.read(5_000_000).decode("utf-8-sig"))))
    except (UnicodeDecodeError, csv.Error) as exc:
        raise HTTPException(400, "This is not a readable CSV file") from exc
    names = {"length_m": "length", "breadth_m": "breadth", "height_m": "height"}

    def fn(s: dict) -> dict:
        if not lines:
            raise HTTPException(400, "The CSV has no rows")
        for n, raw in enumerate(lines, 2):
            vals = {names.get(k, k): v.strip() for k, v in raw.items() if k and isinstance(v, str) and v.strip()}
            try:
                _put(s, Row(**{k: v for k, v in vals.items() if k in Row.model_fields}), "csv")
            except HTTPException as exc:
                raise HTTPException(exc.status_code, f"CSV line {n}: {exc.detail}") from exc
            except ValueError as exc:
                raise HTTPException(400, f"CSV line {n}: check the description, unit and numbers") from exc
        return {"count": len(lines), "file": (file.filename or "")[:120]}
    return change(pid, user, "items.imported", fn)


# ---------------------------------------------------------------- rates
class RateChoice(BaseModel):
    row: Optional[int] = None  # a row of the local rate list, or:
    item: str = Field(default="", max_length=20)  # an item of the state's official rate book, or:
    rate: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)
    source: str = Field(default="", max_length=160)


@router.get("/rates/{activity_id}")
def rate_suggestions(pid: int, activity_id: str, user: User):
    act = _activity(activity_id)
    with db.read() as con:
        where = location.of_project(con, pid)
    return {"suggestions": rates.suggest(act), "official": location.official(act, where), "place": where}


@router.post("/rates/{activity_id}")
def accept_rate(pid: int, activity_id: str, data: RateChoice, user: User):
    act = _activity(activity_id)
    if data.row is not None:  # the price is worked out again here; the browser only names the row
        hit = next((s for s in rates.suggest(act, most=50) if s["row"] == data.row), None)
        if hit is None:
            raise HTTPException(400, "That row cannot be used for this activity")
        value, source = hit["rate"], f"Own list row {data.row} ({hit['listed']}; {hit['conversion']}) - Unverified"
    elif data.item:
        with db.read() as con:
            where = location.of_project(con, pid)
        hit = next((s for s in location.official(act, where, most=200) if s["item"] == data.item), None)
        if hit is None:
            raise HTTPException(400, "That item cannot be used for this activity")
        value, source = hit["rate"], f"{hit['source']} - Unverified"
    elif data.rate and data.source.strip():
        value, source = data.rate, f"{data.source.strip()} - Unverified"
    else:
        raise HTTPException(400, "Enter a rate and where it came from")

    def fn(s: dict) -> dict:
        s["rates"][activity_id] = {"rate": value, "source": source, "by": user["name"], "at": db.now()}
        return {"activity_id": activity_id, "rate": str(value), "source": source}
    return change(pid, user, "rate.accepted", fn, "rate.accept")


@router.post("/rates-official")
def accept_official(pid: int, user: User):
    """Accept the state book's rate for every line that has a checked link to it and no accepted rate yet."""
    with db.read() as con:
        where = location.of_project(con, pid)
    if not where.get("book"):
        raise HTTPException(400, "Set the project's place first. Official rates are loaded for Maharashtra only.")

    def fn(s: dict) -> dict:
        got = []
        for line in preview(s)["boq"]:
            aid = line["activity_id"]
            hit = next((o for o in location.official(CATALOG.activities[aid], where) if o["linked"]), None) if aid not in s["rates"] else None
            if hit:
                s["rates"][aid] = {"rate": hit["rate"], "source": f"{hit['source']} - Unverified", "by": user["name"], "at": db.now()}
                got.append(aid)
        if not got:
            raise HTTPException(400, "No line without a rate has a matching item in the official book")
        return {"activities": ", ".join(got), "book": where["book"]["name"], "added_percent": where["uplift"]["percent"]}
    return change(pid, user, "rates.official_accepted", fn, "rate.accept")


@router.delete("/rates/{activity_id}")
def drop_rate(pid: int, activity_id: str, user: User):
    return change(pid, user, "rate.removed", lambda s: (s["rates"].pop(activity_id, None), {"activity_id": activity_id})[1], "rate.accept")


# ---------------------------------------------------------------- checks and sign-off
class Waiver(BaseModel):
    check_id: str
    reason: str = Field(min_length=5, max_length=500)


@router.post("/waive")
def waive(pid: int, data: Waiver, user: User):
    def fn(s: dict) -> dict:
        hit = next((c for c in checks(s, preview(s)) if c["id"] == data.check_id), None)
        if hit is None:
            raise HTTPException(404, "That check is no longer open")
        s["waivers"][data.check_id] = {"detail": hit["detail"], "reason": data.reason.strip(), "by": user["name"], "at": db.now()}
        return {"check": data.check_id, "reason": data.reason.strip(), "finding": hit["detail"]}
    return change(pid, user, "check.waived", fn, "rule.waive")


class SignoffAsk(BaseModel):
    accept_sample_rates: bool = False


@router.post("/signoff")
def ask_signoff(pid: int, data: SignoffAsk, user: User):
    require(user, "boq.edit")
    with db.tx() as con:
        v = view(con, pid)
        if v["blockers"]:
            raise HTTPException(409, "Not ready: " + "; ".join(v["blockers"]))
        samples = sum(x["is_sample"] for x in v["preview"]["boq"])
        if samples and not data.accept_sample_rates:
            raise HTTPException(409, f"{samples} line(s) still use placeholder rates")
        approvals.request(con, user, pid, "boq.signoff", f"Sign off the BOQ, total {v['preview']['total']:,.2f}",
                          {"checksum": checksum(v), "total": v["preview"]["total"], "sample_lines": samples})
        return view(con, pid)


def _on_signoff(con: sqlite3.Connection, ask: dict, user: dict) -> None:
    v = view(con, ask["project_id"])
    if checksum(v) != ask["payload"]["checksum"]:
        raise HTTPException(409, "The BOQ changed after this was requested. Reject it and ask again.")
    version = (v["signed"]["version"] if v["signed"] else 0) + 1
    body = {k: v[k] for k in ("measurements", "overrides", "rates", "waivers", "drawing", "scales", "annotations", "preview")}
    con.execute("insert into boq_snapshots(project_id,version,checksum,body,approval_id,created_at) values(?,?,?,?,?,?)",
                (ask["project_id"], version, checksum(v), json.dumps(body), ask["id"], db.now()))


approvals.ON_APPROVE["boq.signoff"] = _on_signoff


# ---------------------------------------------------------------- exports
def _safe(value: Any) -> Any:
    """Text starting with = + - @ would run as a formula in a spreadsheet."""
    return "'" + value if isinstance(value, str) and value[:1] in "=+-@" and value else value


@router.get("/export.xlsx")
def export_xlsx(pid: int, user: User):
    with db.read() as con:
        v = view(con, pid)
    p, wb = v["preview"], Workbook()
    state = "SIGNED OFF" if v["signed"] and not v["signed"]["changed"] else "DRAFT"
    ws = wb.active
    ws.title = "BOQ"
    ws.append([f"{state}. Rates and quantities must be checked by a qualified person."])
    ws.append(["Activity", "Description", "Unit", "Quantity", "Rate", "Amount", "Rate source", "Placeholder rate"])
    for x in p["boq"]:
        ws.append([_safe(c) for c in (x["activity_id"], x["name"], x["unit"], x["quantity"], x["rate"], x["amount"], x["rate_source"],
                                      "YES" if x["is_sample"] else "")])
    ws.append(["", "TOTAL", "", "", "", p["total"]])
    from backend.modules import plan  # plan builds on this module
    analysed = []
    for x in p["boq"]:
        a = plan.analysis(v, x["activity_id"])
        analysed += [(f"{x['name']}, details for 1 {x['unit']}",), *[(n["code"], n["block"], n["name"], n["unit"], n["quantity"], n["rate"], n["amount"]) for n in a["lines"]],
                     ("", "", "Total", "", "", "", a["base"]), ("", "", f"Water charges {a['markup']['water']:g}%", "", "", "", a["water"]),
                     ("", "", f"Overheads and profit {a['markup']['overhead']:g}%", "", "", "", a["overhead"]), ("", "", f"GST {a['markup']['gst']:g}%", "", "", "", a["gst"]),
                     ("", "", "Cost" + (" (NOT COMPLETE: some prices missing)" if a["unpriced"] else ""), x["unit"], 1, "", a["rate"]), ("",)]
    for title, head, rows in (
        ("Rate analysis", ["Code", "Block", "Description", "Unit", "Quantity", "Rate", "Amount"], analysed), ("BOM", ["Material", "Unit", "Quantity"], [(b["material"], b["unit"], b["quantity"]) for b in p["bom"]]),
        ("Measurements", ["Item", "Description", "Nos", "L", "B", "H", "Dia mm", "Sides", "Deduct", "Activity", "Quantity", "Unit", "Status", "Note"],
         [(m["item_id"], m["description"], m["nos"], m["length"], m["breadth"], m["height"], m["dia_mm"], m["sides"], m["deduct"],
           (r := p["items"][m["item_id"]])["activity_id"], r["quantity"], r["unit"], r["status"], r["note"]) for m in v["measurements"]])):
        sheet = wb.create_sheet(title)
        sheet.append(head)
        for row in rows:
            sheet.append([_safe(c) for c in row])
    for sheet in wb:
        for col, width in zip("ABCDEFGH", (14, 46, 12, 12, 12, 14, 60, 16)):
            sheet.column_dimensions[col].width = width
    out = io.BytesIO()
    wb.save(out)
    return Response(out.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="boq-project-{pid}.xlsx"'})


@router.get("/report.pdf")
def report_pdf(pid: int, user: User):
    with db.read() as con:
        v, log = view(con, pid), audit.events(con, pid, 500)
        project = dict(con.execute("select * from projects where id=?", (pid,)).fetchone())
    path, p = _pdf(v), v["preview"]
    with tempfile.TemporaryDirectory() as tmp, PDF_LOCK:
        out = os.path.join(tmp, "report.pdf")
        build_audit_pdf(path, out, v["annotations"], v["measurements"], v["scales"],
                        project={**project, "project_id": pid, "pdf_name": v["drawing"]["name"]}, boq=p["boq"],
                        bom={f"{b['material']}|{b['unit']}": b["quantity"] for b in p["bom"]},
                        audit_events=[{"ts": e["created_at"], "actor": e["actor"], "type": e["action"],
                                       "detail": ", ".join(f"{k}: {x}" for k, x in e["payload"].items())} for e in reversed(log)],
                        qty_by_item=p["items"], rule_version=RULES.version,
                        flow_status="signed_off" if v["signed"] and not v["signed"]["changed"] else "draft")
        content = open(out, "rb").read()
    return Response(content, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="boq-report-{pid}.pdf"'})


@catalog_router.get("")
def catalog(user: User):
    return [describe(a) for a in CATALOG.activities.values()]
