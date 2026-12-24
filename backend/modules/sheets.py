"""Reads every page of the project's drawing as one floor, and turns the floors a person checks into BOQ items.

Each page is read in its own process and kept on disk, so the app stays quick and a page is read only once.
"""
from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import sys
import threading
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend import ROOT
from backend.core import db
from backend.core.auth import User, require
from backend.modules import boq
from backend.modules.design import helper
from sheet_reader import bill
from sheet_reader.read import VERSION

router = APIRouter(prefix="/api/projects/{pid}/sheets")
POOL = ThreadPoolExecutor(2, thread_name_prefix="sheet")  # two at a time leaves the Mac usable
JOBS: dict[str, str] = {}  # reading, or why it failed
LOCK = threading.Lock()
MOST_PAGES, LIMIT_S = 60, 240


# ---------------------------------------------------------------- reading
def _target(state: dict, page: int, known: float | None = None) -> Path:
    tail = f"-s{known:.4f}" if known else ""
    return boq.cache_dir("sheets", 400) / f"{Path(state['drawing']['file']).stem}-{page}-v{VERSION}{tail}.json"


@lru_cache(maxsize=80)
def _open(path: str, stamp: float) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _known(state: dict, page: int) -> float | None:
    own = state["scales"].get(str(page))
    return own * 1000 if own else None


def result(state: dict, page: int) -> dict | None:
    """What was read on a page. A page that cannot prove its own scale is read again with the scale a person set."""
    if not state["drawing"]:
        return None
    path = _target(state, page)
    got = _open(str(path), path.stat().st_mtime) if path.is_file() else None
    if got and not got["layered"] and "by_pen" not in got:  # read before Spine could sort lines by pen
        got = None
    if got and not got["scale"]["mm_per_point"] and (known := _known(state, page)):
        path = _target(state, page, known)
        got = _open(str(path), path.stat().st_mtime) if path.is_file() else None
    return got


def _run(pdf: str, page: int, out: Path, known: float | None) -> None:
    try:
        done = subprocess.run([sys.executable, "-m", "sheet_reader", pdf, str(page), str(out), helper() or "", f"{known:.6f}" if known else ""], capture_output=True, text=True,
                              timeout=LIMIT_S, check=False, cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT / "backend" / "engines")})
        failed = "This page could not be read" if done.returncode else ""
        if failed:
            print(f"sheet {page + 1}: {done.stderr[-600:]}", file=sys.stderr)
    except subprocess.TimeoutExpired:
        failed = "This page took too long to read"
    except OSError:
        failed = "The reader could not start"
    with LOCK:
        if failed:
            JOBS[str(out)] = failed
        else:
            JOBS.pop(str(out), None)


def start(state: dict, again: bool = False) -> None:
    pdf = boq._pdf(state)
    for page in range(min(state["drawing"]["pages"], MOST_PAGES)):
        if result(state, page):
            continue
        base = _target(state, page)
        out, known = (_target(state, page, _known(state, page)), _known(state, page)) if base.is_file() else (base, None)
        with LOCK:
            if JOBS.get(str(out)) == "reading" or (str(out) in JOBS and not again):
                continue
            JOBS[str(out)] = "reading"
        POOL.submit(_run, pdf, page, out, known)


def _name(got: dict | None, page: int) -> str:
    m = re.search(r"\b(GROUND|FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH|STILT|TERRACE|BASEMENT)\b", (got or {}).get("title", "").upper())
    return m[1].title() + (" floor" if m[1] not in ("TERRACE", "BASEMENT") else "") if m else f"Page {page + 1}"


def floors(state: dict) -> list[dict]:
    out = []
    for page in range(min(state["drawing"]["pages"], MOST_PAGES) if state["drawing"] else 0):
        got = result(state, page)
        base = _target(state, page)
        job = JOBS.get(str(_target(state, page, _known(state, page)) if base.is_file() and _known(state, page) and not got else base))
        row: dict[str, Any] = {"page": page, "name": _name(got, page), "status": "read" if got else "reading" if job == "reading" else "failed" if job else "waiting", "error": job if job and job != "reading" else "",
                               "added": state["sheets"]["added"].get(str(page))}
        if got:
            k, own = got["scale"]["mm_per_point"], state["scales"].get(str(page))
            solid = [c for c in got["columns"] if not c["minor"]]
            other = [x for x in got.get("says", []) if x != row["name"]]
            printed = got["scale"].get("printed_mm_per_point")
            row.update(layered=got["layered"], by_pen=got.get("by_pen", False), printed=got["scale"].get("printed"), printed_off=round(100 * (printed / k - 1), 1) if printed and k else None, ready=bool(k and got["walls"]), size=[got["width"], got["height"]], scale=got["scale"], own_scale=own * 1000 if own else None,
                       off=round(100 * (own * 1000 / k - 1), 2) if own and k else None, says=other,
                       count={"columns": len(solid), "minor": len(got["columns"]) - len(solid), "beams": len(got["beams"]), "undrawn_beams": sum(not b["drawn"] for b in got["beams"]), "walls": round(sum(w["mm"] for w in got["walls"]) / 1000), "rooms": len(got["rooms"]),
                              "unsure_rooms": sum("approximate" in r["how"] for r in got["rooms"]), **{f"{n}s": sum(o["kind"] == n for o in got["openings"]) for n in ("door", "window")},
                              "shafts": sum(o["kind"] == "shaft door" for o in got["openings"]), "fixtures": sum(len(g["points"]) for g in got["symbols"] if g["guess"])},
                       area=got["plate"]["area"] if got["plate"] else None,
                       hand=sum(not boq.SHEET_ID.match(a["id"]) for a in state["annotations"].get(str(page), [])))
        out.append(row)
    return out


def questions(state: dict) -> dict:
    """What the plan does not say, asked once for all floors."""
    openings: dict[str, dict] = {}
    symbols: dict[str, dict] = {}
    types: dict[str, dict] = defaultdict(lambda: {"count": 0, "area": 0.0})
    walls: Counter = Counter()
    for page in range(min(state["drawing"]["pages"], MOST_PAGES) if state["drawing"] else 0):
        got = result(state, page)
        if not got or not got["walls"]:
            continue
        for o in got["openings"]:
            q = openings.setdefault(bill.opening_key(o), {"key": bill.opening_key(o), "kind": o["kind"], "tag": o["tag"], "width": round(o["width"] / 50) * 50, **bill.opening_default(o["kind"], o["tag"]), "floors": Counter()})
            q["floors"][page] += 1
        for g in got["symbols"]:
            q = symbols.setdefault(bill.symbol_key(g), {"key": bill.symbol_key(g), "size": g["size"], "guess": g["guess"], "png": g["png"], "floors": Counter()})
            q["floors"][page] += len(g["points"])
        for r in got["rooms"]:
            t = types[bill.room_type(r["name"])]
            t["count"] += 1
            t["area"] = round(t["area"] + r["area"], 1)
        for w in got["walls"]:
            walls[bill.wall_work(w)] += w["mm"] / 1000
    order = {"window": 0, "door": 1, "shaft door": 2}
    return {"openings": sorted(openings.values(), key=lambda q: (order[q["kind"]], q["tag"] is None, q["tag"] or "", q["width"])), "symbols": sorted(symbols.values(), key=lambda q: -sum(q["floors"].values())),
            "rooms": {t: {**v, "label": bill.LABEL[t]} for t, v in types.items()}, "walls": {a: round(v) for a, v in walls.items()}}


def _clean_openings(q: dict) -> dict:
    return {**q, "openings": [{**o, "floors": {str(k): v for k, v in o["floors"].items()}} for o in q["openings"]], "symbols": [{**o, "floors": {str(k): v for k, v in o["floors"].items()}} for o in q["symbols"]]}


def look(state: dict) -> dict:
    return {"drawing": state["drawing"], "floors": floors(state), "ask": _clean_openings(questions(state)), "settings": _settings(state["sheets"]["settings"]), "other_items": sum(not boq.SHEET_ID.match(m["item_id"]) for m in state["measurements"])}


@router.get("")
def get_sheets(pid: int, user: User):
    with db.read() as con:
        return look(boq.load(con, pid))


class Start(BaseModel):
    again: bool = False


@router.post("/read")
def read_all(pid: int, data: Start, user: User):
    """Start reading. Nothing is added to the project."""
    require(user, "boq.edit")
    with db.read() as con:
        state = boq.load(con, pid)
    start(state, data.again)
    return look(state)


@router.get("/{page}")
def one(pid: int, page: int, user: User):
    """Everything read on one page, for showing on top of the drawing."""
    with db.read() as con:
        state = boq.load(con, pid)
    boq._check_page(state, page)
    got = result(state, page)
    return {"page": page, "read": bool(got), **({k: v for k, v in got.items() if k not in ("symbols", "marks", "layers")} if got else {}), "symbols": [{k: v for k, v in g.items() if k != "png"} for g in got["symbols"]] if got else []}


# ---------------------------------------------------------------- settings
class OpeningSize(BaseModel):
    width: int = Field(ge=200, le=20000)
    height: int = Field(ge=200, le=12000)
    sill: int = Field(ge=0, le=6000)
    activity: str = Field(max_length=32)


class RoomRule(BaseModel):
    floor: str = Field(max_length=32)
    ceiling: str = Field(max_length=32)
    light: float = Field(ge=0, le=1000, allow_inf_nan=False)
    fan: float = Field(ge=0, le=1000, allow_inf_nan=False)
    socket: float = Field(ge=0, le=1000, allow_inf_nan=False)
    power: float = Field(ge=0, le=1000, allow_inf_nan=False)


class Settings(BaseModel):
    storey: float = Field(default=4.0, ge=2, le=12, allow_inf_nan=False)
    wall_height: float = Field(default=3.4, ge=1, le=12, allow_inf_nan=False)
    slab: int = Field(default=150, ge=75, le=600)
    beam_width: int = Field(default=300, ge=150, le=1500)
    beam_depth: int = Field(default=0, ge=0, le=3000)
    undrawn_beams: bool = True  # count a beam between two columns even when the plan shows none
    steel: dict[Literal["column", "beam", "slab"], float] = bill.DEFAULTS["steel"]
    openings: dict[str, OpeningSize] = Field(default={}, max_length=600)
    symbols: dict[str, Literal["wc", "basin", "urinal", "sink", "skip"]] = Field(default={}, max_length=600)
    rooms: dict[str, RoomRule] = Field(default={k: RoomRule(**v) for k, v in bill.ROOMS.items()}, max_length=20)
    pipes: dict[Literal["wc", "basin", "urinal", "sink"], dict[str, float]] = bill.PIPES
    include: dict[Literal["frame", "walls", "openings", "finishes", "plumbing", "electrical"], bool] = bill.DEFAULTS["include"]


def _settings(saved: dict | None) -> dict:
    return Settings(**(saved or {})).model_dump()


def _checked(data: Settings) -> dict:
    s = data.model_dump()
    s["include"] = {**bill.DEFAULTS["include"], **s["include"]}
    s["steel"] = {**bill.DEFAULTS["steel"], **s["steel"]}
    if s["wall_height"] > s["storey"]:
        raise HTTPException(400, "The wall height cannot be more than the floor to floor height")
    if s["beam_depth"] and s["beam_depth"] <= s["slab"]:
        raise HTTPException(400, "The beam depth must be more than the slab thickness, or 0 to work it out from the span")
    if any(not 0 <= v <= 1000 for v in [*s["steel"].values(), *(x for p in s["pipes"].values() for x in p.values())]):
        raise HTTPException(400, "An allowance is out of range")
    used = [(o["activity"], {"L", "H"}) for o in s["openings"].values()] + [(r[k], {"L", "B"}) for r in s["rooms"].values() for k in ("floor", "ceiling")]
    for aid, needs in used:
        if aid:
            act = boq._activity(aid)
            if act.unit != "sqm" or not needs <= set(re.findall(r"[A-Z]", act.formula)):
                raise HTTPException(400, f"{act.name} does not fit there")
    for p in s["pipes"].values():
        for aid in p:
            boq._activity(aid)
    return s


# ---------------------------------------------------------------- adding floors to the BOQ
class Add(BaseModel):
    pages: list[int] = Field(min_length=1, max_length=MOST_PAGES)
    settings: Settings


def _drop(s: dict, page: int) -> None:
    """Take one floor's items out. Progress is left for the same item if it comes back."""
    gone = {m["item_id"] for m in s["measurements"] if (x := boq.SHEET_ID.match(m["item_id"])) and int(x[1]) == page + 1}
    s["measurements"] = [m for m in s["measurements"] if m["item_id"] not in gone]
    s["overrides"] = {k: v for k, v in s["overrides"].items() if k not in gone}
    s["annotations"] = {p: left for p, marks in s["annotations"].items() if (left := [a for a in marks if a["id"] not in gone])}


def put(s: dict, pages: list[int], settings: dict) -> dict[str, dict]:
    """Add or replace floors in a project state. Returns the group and origin of each item."""
    about = {}
    for page in sorted(set(pages)):
        boq._check_page(s, page)
        got = result(s, page)
        if not got or not got["walls"]:
            raise HTTPException(409, f"Page {page + 1} has not been read as a floor plan yet")
        _drop(s, page)
        for it in bill.bill(got, settings, _name(got, page)):
            act = boq.CATALOG.activities[it["activity_id"]]
            iid = f"SH{page + 1}-{it['code']}"
            s["measurements"].append({"item_id": iid, "description": it["description"], "measure_as": act.unit, "element_type": act.element_type, "nos": it["nos"], "length": it["length"], "breadth": it["breadth"],
                                      "height": it["height"], "dia_mm": it["dia_mm"], "sides": it["sides"], "deduct": it["deduct"], "source": "sheet", "page_num": page})
            s["overrides"][iid] = it["activity_id"]
            about[iid] = {"group": it["group"], "how": it["how"], "page": page}
            if it["kind"] != "none":
                first = it["parts"][0]
                s["annotations"].setdefault(str(page), []).append({"id": iid, "kind": it["kind"], "points": first[:1], "parts": it["parts"], "label": it["description"].split(": ", 1)[1][:60], "label_pos": first[0], "audit_status": "pending",
                                                                   "base": it["base"], "tall": it["tall"], "thick": it["thick"], "group": it["group"], "how": it["how"]})
        if not s["scales"].get(str(page)):
            s["scales"][str(page)] = got["scale"]["mm_per_point"] / 1000
        s["sheets"]["added"][str(page)] = {"items": sum(v["page"] == page for v in about.values()), "at": db.now()}
    s["sheets"]["settings"] = settings
    return about


@router.post("/preview")
def preview(pid: int, data: Add, user: User):
    """What would be added, with quantities and cost. Nothing is saved."""
    with db.read() as con:
        state = boq.load(con, pid)
    before = boq.preview(state)["total"]
    trial = copy.deepcopy(state)
    about = put(trial, data.pages, _checked(data.settings))
    pre = boq.preview(trial)
    rate = {x["activity_id"]: x for x in pre["boq"] if not x.get("product")}
    rows: dict[tuple, dict] = {}
    for iid, a in about.items():
        r = pre["items"][iid]
        line = rate.get(r["activity_id"])
        act = boq.CATALOG.activities[r["activity_id"]]
        row = rows.setdefault((a["group"], r["activity_id"]), {"group": a["group"], "activity_id": r["activity_id"], "name": act.name, "unit": act.unit, "quantity": 0.0, "amount": 0.0, "how": Counter(), "placeholder": bool(line and line["is_sample"]), "floors": defaultdict(float)})
        q = r["quantity"] or 0
        row["quantity"] += q
        row["amount"] += q * (line["rate"] if line else 0)
        row["floors"][str(a["page"])] += q
        if q > 0:
            row["how"][a["how"].split(",")[0]] += 1
    return {"rows": [{**r, "quantity": round(r["quantity"], 2), "amount": round(r["amount"], 2), "how": [k for k, _ in r["how"].most_common()], "floors": {k: round(v, 2) for k, v in r["floors"].items()}} for r in rows.values()],
            "items": len(about), "total": pre["total"], "before": before}


@router.post("/add")
def add(pid: int, data: Add, user: User):
    settings = _checked(data.settings)

    def fn(s: dict) -> dict:
        about = put(s, data.pages, settings)
        return {"pages": ", ".join(str(p + 1) for p in sorted(set(data.pages))), "count": len(about)}
    return boq.change(pid, user, "sheets.added", fn)


@router.delete("/{page}")
def remove(pid: int, page: int, user: User):
    def fn(s: dict) -> dict:
        boq._check_page(s, page)
        if s["sheets"]["added"].pop(str(page), None) is None:
            raise HTTPException(400, "That floor is not in the BOQ")
        _drop(s, page)
        return {"page": page + 1}
    return boq.change(pid, user, "sheets.removed", fn)


# ---------------------------------------------------------------- simple tools: wall, floor, opening, frame
class Simple(BaseModel):
    page: int = Field(ge=0)
    kind: Literal["wall", "floor", "opening", "frame"]
    points: list[tuple[float, float]] = Field(min_length=1, max_length=400)
    activity_id: Optional[str] = Field(default=None, max_length=32)
    height: Optional[float] = Field(default=None, gt=0, le=30, allow_inf_nan=False)
    width: Optional[float] = Field(default=None, gt=0, le=30, allow_inf_nan=False)
    sill: float = Field(default=0, ge=0, le=20, allow_inf_nan=False)
    column: Optional[tuple[float, float]] = None
    beam: Optional[tuple[float, float]] = None
    plaster: bool = False
    paint: bool = False
    skirting: bool = False
    formwork: bool = False
    wall: Optional[str] = Field(default=None, max_length=64)


def _near_wall(s: dict, page: int, at: tuple[float, float], scale: float) -> dict | None:
    from shapely.geometry import LineString, Point
    best, rows = None, {m["item_id"]: m for m in s["measurements"]}
    for a in s["annotations"].get(str(page), []):
        act = boq.CATALOG.activities.get(s["overrides"].get(a["id"], ""))
        row = rows.get(a["id"])
        if not act or not row or act.element_type != "wall" or act.domain != "Masonry" and "wall" not in act.name.lower():
            continue
        for part in (a["parts"] if a.get("parts") and a["kind"] == "lines" else [a["points"]] if a["kind"] == "line" else []):
            for p, q in zip(part, part[1:]):
                if p == q:
                    continue
                line = LineString([p, q])
                d = line.distance(Point(at)) * scale
                if d < .6 and (best is None or d < best["far"]):
                    on = line.interpolate(line.project(Point(at)))
                    best = {"far": d, "act": act, "row": row, "at": (on.x, on.y), "way": ((q[0] - p[0]) / line.length, (q[1] - p[1]) / line.length)}
    return best


@router.post("/simple")
def simple(pid: int, data: Simple, user: User):
    """One click-through adds everything that belongs together, as one step that can be undone."""
    def fn(s: dict) -> dict:
        boq._check_page(s, data.page)
        scale = s["scales"].get(str(data.page))
        if not scale:
            raise HTTPException(400, "Set the scale of this page first")
        made: list[str] = []

        def mark(kind: str, points, aid: str, name: str, **sizes) -> dict:
            base, thick, extra = sizes.pop("base", 0), sizes.pop("thick", None), {k: sizes.pop(k) for k in ("fixed", "less") if k in sizes}
            m = boq.MarkInput(page_num=data.page, kind=kind, points=[list(p) for p in points], activity_id=aid, item_name=name, description=sizes.pop("text", f"{name}: {boq.CATALOG.activities[aid].spec_text}"), **sizes)
            row, note = boq._measurement_from_annotation(m, boq.CATALOG.activities[aid], m.points, scale)
            row.pop("activity_id")
            note.update(base=round(base, 3), **({"thick": thick} if thick else {}), **extra)
            s["measurements"].append(row)
            s["overrides"][row["item_id"]] = aid
            s["annotations"].setdefault(str(data.page), []).append(note)
            made.append(row["item_id"])
            return row

        def need(value, what: str):
            if not value:
                raise HTTPException(400, f"Enter the {what}")
            return value
        if data.kind == "wall":
            act, h = boq._activity(need(data.activity_id, "kind of wall")), need(data.height, "wall height")
            if act.element_type != "wall" or "H" not in act.formula:
                raise HTTPException(400, f"{act.name} is not a wall")
            mark("line", data.points, act.activity_id, act.name, height=h, breadth=boq.fixed_breadth(act) or data.width)
            for on, aid, name in ((data.plaster, "ACT-011", "Plaster on both sides"), (data.paint, "ACT-015", "Paint on both sides")):
                if on:
                    mark("line", data.points, aid, name, height=h, sides=2)
        elif data.kind == "floor":
            act = boq._activity(need(data.activity_id, "kind of floor"))
            if act.element_type != "floor" or act.unit != "sqm":
                raise HTTPException(400, f"{act.name} is not a floor finish")
            mark("area", data.points, act.activity_id, act.name)
            if data.skirting:
                mark("line", [*data.points, data.points[0]], "ACT-013", "Skirting around the room")
        elif data.kind == "opening":
            act, w, h = boq._activity(need(data.activity_id, "kind of door or window")), need(data.width, "width"), need(data.height, "height")
            if act.element_type != "opening" or act.unit != "sqm":
                raise HTTPException(400, f"{act.name} is not a door or window")
            wall = _near_wall(s, data.page, data.points[0], scale)
            if wall is None:
                raise HTTPException(400, "Click on a wall. Openings sit in a wall, so draw the wall first")
            tall = wall["row"]["height"]
            if tall and data.sill + h > tall + 1e-6:
                raise HTTPException(400, f"Sill {data.sill:g} m plus height {h:g} m is more than the {tall:g} m wall")
            (x, y), (dx, dy), half = wall["at"], wall["way"], w / 2 / scale
            line = [(x - dx * half, y - dy * half), (x + dx * half, y + dy * half)]
            size = f"{w:g} x {h:g} m, sill {data.sill:g} m"
            mark("line", line, act.activity_id, act.name, length=w, height=h, base=data.sill, thick=.12, fixed=True, text=f"{act.name}: {size}")
            own = wall["row"]["item_id"]
            less = [(wall["act"].activity_id, wall["act"].name)]
            pair = {a["id"] for a in s["annotations"][str(data.page)] if a["kind"] == "line" and a["points"] == next((b["points"] for b in s["annotations"][str(data.page)] if b["id"] == own), None)}
            less += [(aid, boq.CATALOG.activities[aid].name) for aid in ("ACT-011", "ACT-015") if any(s["overrides"].get(i) == aid for i in pair)]
            for aid, name in less:
                mark("line", line, aid, f"Take off from {name}", length=w, height=h, breadth=boq.fixed_breadth(boq.CATALOG.activities[aid]) or wall["row"]["breadth"], deduct=True, sides=2 if aid in ("ACT-011", "ACT-015") else 1, base=data.sill, fixed=True, text=f"Opening {size} in {own}")
        else:
            if len(data.points) < 2:
                raise HTTPException(400, "Click at least two columns")
            (a, b), (w, d), h = need(data.column, "column size"), need(data.beam, "beam size"), need(data.height, "floor to floor height")
            if min(a, b, w, d) <= 0 or max(a, b, w, d) > 6 or d >= h:
                raise HTTPException(400, "Check the column and beam sizes. They are in metres")
            run = full = 0.0
            for p, q in zip(data.points, data.points[1:]):
                x, y = abs(q[0] - p[0]) * scale, abs(q[1] - p[1]) * scale
                full += (x * x + y * y) ** .5
                run += (x * x + y * y) ** .5 - (a if x > y else b)  # beams run between column faces
            if run <= 0:
                raise HTTPException(400, "The columns are closer together than their own size")
            spots = list(dict.fromkeys(data.points))
            mark("count", spots, "ACT-004", f"Columns {a:g} x {b:g} m", length=a, breadth=b, height=h, thick=max(a, b))
            mark("line", data.points, "ACT-005", f"Beams {w:g} x {d:g} m", length=round(run, 3), breadth=w, height=d, base=h - d, less=round(full - run, 4))
            if data.formwork:
                mark("count", spots, "ACT-137", "Column formwork", length=2 * (a + b), height=h)
                mark("line", data.points, "ACT-138", "Beam formwork, two sides and soffit", length=round(run, 3), height=2 * d + w, base=h - d, less=round(full - run, 4))
        return {"page": data.page + 1, "kind": data.kind, "count": len(made)}
    return boq.change(pid, user, "simple.added", fn)
