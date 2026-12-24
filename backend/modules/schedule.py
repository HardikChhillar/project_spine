"""Schedule: tasks from the BOQ, floor by floor, with the critical path, real dates and a forecast from progress.

Quantities come from the BOQ, daily output from the activity sheets. The order of work and the waiting times are common
practice and can be changed. Nothing gets a calendar date until a person gives a start date.
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.core import audit, db
from backend.core.auth import User, require
from backend.modules import boq, plan

router = APIRouter(prefix="/api/projects/{pid}/schedule")
STAGES = [("ground", "Ground and foundation"), ("columns", "Columns"), ("slab", "Beams and slab"), ("walls", "Walls"), ("services", "Pipes and wiring in walls"), ("plaster", "Plaster"),
          ("proofing", "Waterproofing"), ("openings", "Doors and windows"), ("floors", "Floors"), ("ceilings", "Ceilings"), ("paint", "Paint"), ("fixtures", "Fixtures and fittings"), ("outside", "Outside work")]
TITLE = dict(STAGES)
ORDER = [k for k, _ in STAGES]
# On one floor: what must finish first, and how many working days to wait after it.
WITHIN = {"columns": [("ground", 0)], "slab": [("columns", 1)], "walls": [("slab", 12)], "services": [("walls", 0)], "plaster": [("services", 0)], "proofing": [("services", 0)], "openings": [("plaster", 2)],
          "floors": [("plaster", 2), ("proofing", 2)], "ceilings": [("plaster", 2)], "paint": [("floors", 0), ("ceilings", 0), ("openings", 0)], "fixtures": [("paint", 0)], "outside": [("walls", 0)]}
UP = {"columns": ("slab", 2)}  # columns stand on the slab below; every other gang moves up one floor at a time
MOST_GANGS = 40


def stage(act, text: str = "") -> str:
    e, d, n = act.element_type, act.domain, act.name.lower()
    if e == "reinforcement" or e == "formwork":
        low = text.lower()
        return "columns" if "column" in low else "ground" if re.search(r"foot|found|raft", low) else "slab"
    if n.startswith("pcc") or "retaining wall" in n:
        return "ground"
    if n == "wall formwork":
        return "columns"
    if "stair tread" in n:
        return "floors"
    if d in ("Earthwork & Foundation", "Piling", "Demolition") or e in ("foundation", "footing", "plinth", "trench", "pile"):
        return "ground"
    if d == "External & Sustainability" or e in ("external", "drain"):
        return "outside"
    if e == "column" or "shear wall" in n:
        return "columns"
    if e in ("beam", "slab", "stair", "chajja"):
        return "slab"
    if d == "Masonry" or e == "lintel":
        return "walls"
    if "waterproof" in n or "damp" in n or e in ("roof", "basement"):
        return "proofing"
    if "paint" in n or "putty" in n or "polish" in n or "varnish" in n or re.search(r"white ?wash|colour wash|distemper", n):
        return "paint"
    if e == "ceiling":
        return "plaster" if "plaster" in n else "ceilings"
    if e == "floor":
        return "floors"
    if e == "opening":
        return "openings"
    if e == "wall":
        return "floors" if "tile" in n or "dado" in n else "plaster"
    if e == "electrical":
        return "services" if re.search(r"wiring|conduit|cable|socket|point|earth", n) else "fixtures"
    if e == "plumbing":
        return "fixtures" if re.search(r"cock|heater|shower|\btap\b|water tank|valve", n) else "services"
    if d == "RCC Structure":
        return "slab"
    return "fixtures"


# ---------------------------------------------------------------- saved choices
DEFAULT: dict[str, Any] = {"start": None, "off": [6], "holidays": [], "gangs": {}, "tasks": {}, "baseline": None}


def load(con: sqlite3.Connection, pid: int) -> dict:
    row = con.execute("select body from schedules where project_id=?", (pid,)).fetchone()
    return {**json.loads(json.dumps(DEFAULT)), **(json.loads(row["body"]) if row else {})}


def _save(con: sqlite3.Connection, pid: int, s: dict) -> None:
    con.execute("insert or replace into schedules values(?,?)", (pid, json.dumps(s)))


class Calendar:
    def __init__(self, s: dict):
        self.off, self.closed = set(s["off"]), set(s["holidays"])
        self.start = date.fromisoformat(s["start"]) if s["start"] else None
        self.days: list[date] = []

    def _works(self, d: date) -> bool:
        return d.weekday() not in self.off and d.isoformat() not in self.closed

    def at(self, n: int) -> date | None:
        """The date of working day `n`, counted from 0."""
        if not self.start:
            return None
        d = self.days[-1] + timedelta(1) if self.days else self.start
        while len(self.days) <= n:
            if self._works(d):
                self.days.append(d)
            d += timedelta(1)
        return self.days[n]

    def index(self, d: date) -> int:
        """Working days before `d`. Negative before the start."""
        if not self.start or d < self.start:
            return -1
        n = 0
        while self.at(n) < d:
            n += 1
        return n


# ---------------------------------------------------------------- tasks
def _floor(m: dict) -> str:
    return "general" if m["page_num"] is None else str(m["page_num"])


def tasks_of(state: dict, pre: dict, s: dict) -> list[dict]:
    """One task for each stage on each floor. Work with no floor stands on its own."""
    from backend.modules import sheets  # it builds on this module's neighbours
    rate = {(x["activity_id"], (x.get("product") or {}).get("key")): x["rate"] for x in pre["boq"]}
    names = {str(f["page"]): f["name"] for f in sheets.floors(state)}
    out: dict[tuple, dict] = {}
    for m in state["measurements"]:
        r = pre["items"][m["item_id"]]
        if r["quantity"] is None or not r["activity_id"]:
            continue
        act = boq.CATALOG.activities[r["activity_id"]]
        k = (_floor(m), stage(act, m["description"]))
        t = out.setdefault(k, {"work": {}, "items": []})
        w = t["work"].setdefault(act.activity_id, {"activity_id": act.activity_id, "name": act.name, "unit": act.unit, "quantity": 0.0, "value": 0.0, "done": 0.0, "gross": 0.0})
        price = rate.get((act.activity_id, state["products"].get(m["item_id"], {}).get("key"))) or rate.get((act.activity_id, None), 0)
        w["quantity"] += r["quantity"]
        w["value"] += r["quantity"] * price
        if r["quantity"] > 0:
            w["gross"] += r["quantity"]
            w["done"] += r["quantity"] * plan.pct(state, m["item_id"]) / 100
            t["items"].append(m["item_id"])
    tasks = []
    for (floor, st), t in out.items():
        key, days, basis = f"{floor}-{st}", 0.0, []
        own = s["tasks"].get(key, {})
        for w in t["work"].values():
            pace = plan.pace(state, w["activity_id"])
            each = max(w["quantity"], 0) / (pace["output"] * pace["crews"])
            days += each
            w["percent"] = round(100 * w["done"] / w["gross"], 2) if w["gross"] else 0.0
            basis.append({"name": w["name"], "days": round(each, 1)})
        gangs = own.get("gangs") or s["gangs"].get(st, 1)
        value = sum(max(w["value"], 0) for w in t["work"].values())
        done = sum(max(w["value"], 0) * w["percent"] / 100 for w in t["work"].values())
        level = 1 + int(floor) if floor != "general" else 0
        tasks.append({"key": key, "floor": floor, "floor_name": names.get(floor, f"Page {int(floor) + 1}") if floor != "general" else "Work with no floor", "level": level, "stage": st, "name": TITLE[st], "gangs": gangs, "own": own,
                      "days": own.get("days") or max(1, math.ceil(days / gangs)), "gang_days": round(days, 1), "basis": sorted(basis, key=lambda b: -b["days"]), "work": list(t["work"].values()), "items": t["items"],
                      "value": round(value, 2), "percent": round(100 * done / value, 1) if value else 0.0, "need": []})
    keys = {(t["floor"], t["stage"]): t for t in tasks}
    levels = sorted({int(t["floor"]) for t in tasks if t["floor"] != "general"})

    def first(floor: str, st: str, seen: frozenset = frozenset()) -> list[tuple[str, int]]:
        """Skips stages that have no work, and waits on what came before them."""
        found = []
        for p, wait in WITHIN.get(st, []):
            if (floor, p) in keys:
                found.append((keys[floor, p]["key"], wait))
            elif p not in seen:
                found += first(floor, p, seen | {p})
        return found
    for t in tasks:
        need = dict(first(t["floor"], t["stage"]))
        if t["floor"] != "general" and (n := levels.index(int(t["floor"]))):
            p, wait = UP.get(t["stage"], (t["stage"], 0))
            for lower in reversed(levels[:n]):
                if (str(lower), p) in keys:
                    k = keys[str(lower), p]["key"]
                    need[k] = max(need.get(k, 0), wait)
                    break
        t["need"] = [{"key": k, "wait": w} for k, w in need.items()]
    return sorted(tasks, key=lambda t: (t["level"], ORDER.index(t["stage"])))


def walk(tasks: list[dict], days: dict[str, float], earliest: dict[str, float]) -> tuple[dict, dict, float]:
    """Forward pass: start and finish of each task, in working days."""
    by, start, finish = {t["key"]: t for t in tasks}, {}, {}

    def go(k: str) -> float:
        if k not in finish:
            start[k] = max([earliest.get(k, 0), *(go(n["key"]) + n["wait"] for n in by[k]["need"])])
            finish[k] = start[k] + days[k]
        return finish[k]
    return start, finish, max((go(k) for k in by), default=0)


def build(state: dict, pre: dict, s: dict, today: date | None = None) -> dict:
    tasks, cal, today = tasks_of(state, pre, s), Calendar(s), today or date.today()
    earliest = {t["key"]: max(0, cal.index(date.fromisoformat(t["own"]["not_before"]))) for t in tasks if cal.start and t["own"].get("not_before")}
    start, finish, end = walk(tasks, {t["key"]: t["days"] for t in tasks}, earliest)
    late_by: dict[str, list] = defaultdict(list)
    for t in tasks:
        for n in t["need"]:
            late_by[n["key"]].append((t["key"], n["wait"]))
    last: dict[str, float] = {}

    def latest(k: str) -> float:
        if k not in last:
            last[k] = min((latest(c) - days_of[c] - wait for c, wait in late_by[k]), default=end)
        return last[k]
    days_of = {t["key"]: t["days"] for t in tasks}
    now = cal.index(today) if cal.start else None
    total = sum(t["value"] for t in tasks) or 1
    for t in tasks:
        a, b = int(start[t["key"]]), int(finish[t["key"]])
        t.update(start=a, finish=b, spare=int(latest(t["key"]) - b), critical=latest(t["key"]) - b < 1, starts=_iso(cal.at(a)), ends=_iso(cal.at(b - 1)) if cal.start else None)
        t["planned"] = None if now is None else round(100 * min(1, max(0, (now + 1 - a) / t["days"])), 1)
        t["state"] = "done" if t["percent"] >= 100 else "late" if t["planned"] is not None and t["planned"] - t["percent"] > 5 else "now" if now is not None and a <= now < b else "next"
        base = (s["baseline"] or {}).get("tasks", {}).get(t["key"])
        t["slip"] = None if not base else b - base[1]
    out = {"settings": {k: s[k] for k in ("start", "off", "holidays", "gangs")}, "stages": [{"key": k, "name": n, "gangs": s["gangs"].get(k, 1)} for k, n in STAGES if any(t["stage"] == k for t in tasks)], "tasks": tasks, "days": int(end), "today": now,
           "ends": _iso(cal.at(int(end) - 1)) if cal.start and end else None, "percent": round(sum(t["value"] * t["percent"] for t in tasks) / total, 1),
           "planned": None if now is None else round(sum(t["value"] * t["planned"] for t in tasks) / total, 1), "baseline": {k: v for k, v in s["baseline"].items() if k != "tasks"} if s["baseline"] else None, "forecast": None, "curve": []}
    if cal.start and tasks:
        here = max(now, 0)
        _, _, new_end = walk(tasks, {t["key"]: t["days"] * (1 - t["percent"] / 100) for t in tasks}, {t["key"]: 0 if t["percent"] >= 100 else max(here, earliest.get(t["key"], 0)) for t in tasks})
        n = max(1, math.ceil(new_end))
        out["forecast"] = {"ends": _iso(cal.at(n - 1)), "late": n - int(end)}
        step = max(1, math.ceil(end / 60))
        out["curve"] = [{"day": _iso(cal.at(min(d, int(end) - 1))), "planned": round(sum(t["value"] * min(1, max(0, (d + 1 - t["start"]) / t["days"])) for t in tasks) / total * 100, 1)} for d in range(0, int(end) + step, step)]
        out["months"] = _months(cal, int(end))
    return out


def _iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def _months(cal: Calendar, end: int) -> list[dict]:
    out: list[dict] = []
    for n in range(end):
        m = cal.at(n).isoformat()[:7]
        if not out or out[-1]["month"] != m:
            out.append({"month": m, "at": n})
    return out


def view(con: sqlite3.Connection, pid: int, today: date | None = None) -> dict:
    state = boq.load(con, pid)
    pre = boq.preview(state)
    out = build(state, pre, load(con, pid), today)
    out["actual"] = [dict(r) for r in con.execute("select day, percent from dprs where project_id=? and status='submitted' and percent is not null order by day", (pid,))]
    out["materials"] = materials(con, pid, out)
    return out


def materials(con: sqlite3.Connection, pid: int, v: dict, ahead: int = 14) -> list[dict]:
    """What the work of the next two weeks needs, less what is in stock and on order."""
    from backend.modules import site
    if v["today"] is None:
        return []
    need: dict[tuple, dict] = {}
    here = max(v["today"], 0)
    for t in v["tasks"]:
        if t["percent"] >= 100 or t["start"] >= here + ahead or (t["finish"] <= here and t["state"] != "late"):
            continue
        share = 1 - t["percent"] / 100 if t["finish"] <= here + ahead else min(1 - t["percent"] / 100, (here + ahead - max(t["start"], here)) / t["days"])
        for w in t["work"]:
            for m in boq.CATALOG.materials_by_rate.get(boq.CATALOG.default_rate(w["activity_id"]).rate_id, []):
                row = need.setdefault((m.material, m.material_unit), {"material": m.material, "unit": m.material_unit, "need": 0.0, "by": t["starts"], "for": []})
                row["need"] += max(w["quantity"], 0) * share * m.qty_per_unit
                row["by"] = min(row["by"], t["starts"])
                if t["name"] not in row["for"]:
                    row["for"].append(t["name"])
    stock = {(r["material"], r["unit"]): r for r in site.stock(con, pid)}
    out = []
    for k, r in need.items():
        have = stock.get(k, {"on_hand": 0, "coming": 0})
        if r["unit"] == "nos":
            r["need"] = math.ceil(round(r["need"], 3))
        short = r["need"] - max(0, have["on_hand"]) - have["coming"]
        out.append({**r, "need": round(r["need"], 2), "on_hand": have["on_hand"], "coming": have["coming"], "short": round(max(0, short), 2)})
    return sorted(out, key=lambda r: (r["short"] <= 0, r["by"], r["material"]))


@router.get("")
def get_schedule(pid: int, user: User):
    with db.read() as con:
        return view(con, pid)


def _day(text: str | None) -> str | None:
    if text is None:
        return None
    try:
        d = date.fromisoformat(text)
    except ValueError as exc:
        raise HTTPException(400, "Enter a real date") from exc
    if not 2000 <= d.year <= 2100:
        raise HTTPException(400, "Enter a date between 2000 and 2100")
    return d.isoformat()


class Settings(BaseModel):
    start: Optional[str] = None
    off: list[int] = Field(default=[6], max_length=6)
    holidays: list[str] = Field(default=[], max_length=400)
    gangs: dict[str, int] = {}


@router.put("")
def set_settings(pid: int, data: Settings, user: User):
    require(user, "schedule.edit")
    if any(d not in range(7) for d in data.off) or len(set(data.off)) > 6:
        raise HTTPException(400, "At least one day of the week must be a working day")
    if any(k not in TITLE or not 1 <= v <= MOST_GANGS for k, v in data.gangs.items()):
        raise HTTPException(400, f"Use 1 to {MOST_GANGS} gangs")
    with db.tx() as con:
        boq.load(con, pid)
        s = load(con, pid)
        s.update(start=_day(data.start), off=sorted(set(data.off)), holidays=sorted({_day(h) for h in data.holidays}), gangs={**s["gangs"], **data.gangs})
        _save(con, pid, s)
        audit.record(con, user, "schedule.changed", pid, start=s["start"] or "not set", gangs=", ".join(f"{TITLE[k]} {v}" for k, v in data.gangs.items()) or "unchanged")
        return view(con, pid)


class TaskEdit(BaseModel):
    days: Optional[int] = Field(default=None, ge=1, le=3000)
    gangs: Optional[int] = Field(default=None, ge=1, le=MOST_GANGS)
    not_before: Optional[str] = None


@router.put("/task/{key}")
def set_task(pid: int, key: str, data: TaskEdit, user: User):
    """Leave a value empty to go back to the worked-out one."""
    require(user, "schedule.edit")
    with db.tx() as con:
        state, s = boq.load(con, pid), load(con, pid)
        if key not in {t["key"] for t in tasks_of(state, boq.preview(state), s)}:
            raise HTTPException(404, "That task is not in the schedule")
        own = {k: v for k, v in {"days": data.days, "gangs": data.gangs, "not_before": _day(data.not_before)}.items() if v is not None}
        s["tasks"] = {k: v for k, v in {**s["tasks"], key: own}.items() if v}
        _save(con, pid, s)
        audit.record(con, user, "schedule.task_changed", pid, task=key, **{k: str(v) for k, v in own.items()})
        return view(con, pid)


class Fit(BaseModel):
    finish: str


@router.post("/fit")
def fit(pid: int, data: Fit, user: User):
    """Add gangs, one at a time, where they shorten the job most, until the wanted date is met."""
    require(user, "schedule.edit")
    want = date.fromisoformat(_day(data.finish))
    with db.tx() as con:
        state, s = boq.load(con, pid), load(con, pid)
        cal = Calendar(s)
        if not cal.start:
            raise HTTPException(400, "Set the start date first")
        if want <= cal.start:
            raise HTTPException(400, "The finish must be after the start")
        goal = cal.index(want + timedelta(1))
        tasks = tasks_of(state, boq.preview(state), s)
        if not tasks:
            raise HTTPException(400, "There is no work in the BOQ to schedule")
        gangs = {t["stage"]: 1 for t in tasks}
        fixed = {t["key"] for t in tasks if t["own"].get("days") or t["own"].get("gangs")}
        early = {t["key"]: max(0, cal.index(date.fromisoformat(t["own"]["not_before"]))) for t in tasks if t["own"].get("not_before")}
        length = lambda g: walk(tasks, {t["key"]: t["days"] if t["key"] in fixed else max(1, math.ceil(t["gang_days"] / g[t["stage"]])) for t in tasks}, early)[2]  # noqa: E731
        end = length(gangs)
        while end > goal:
            tries = [(length({**gangs, k: gangs[k] + 1}), gangs[k], k) for k in gangs if gangs[k] < MOST_GANGS]
            best = min(tries, default=None)
            if best is None or best[0] >= end:
                # One gang alone may not help when two run side by side, so raise the slowest pair before giving up.
                both = [(length({**gangs, a: gangs[a] + 1, b: gangs[b] + 1}), a, b) for a in gangs for b in gangs if a < b and max(gangs[a], gangs[b]) < MOST_GANGS]
                pair = min(both, default=None)
                if pair is None or pair[0] >= end:
                    break
                end = pair[0]
                gangs[pair[1]] += 1
                gangs[pair[2]] += 1
            else:
                end = best[0]
                gangs[best[2]] += 1
        s["gangs"] = {**s["gangs"], **gangs}
        _save(con, pid, s)
        audit.record(con, user, "schedule.fitted", pid, wanted=want.isoformat(), reached=cal.at(int(end) - 1).isoformat())
        return {**view(con, pid), "met": end <= goal}


class Baseline(BaseModel):
    clear: bool = False


@router.post("/baseline")
def baseline(pid: int, data: Baseline, user: User):
    """Keep today's plan to compare against later."""
    require(user, "schedule.edit")
    with db.tx() as con:
        s = load(con, pid)
        v = view(con, pid)
        if not data.clear and (not v["ends"] or not v["tasks"]):
            raise HTTPException(400, "Set the start date first")
        s["baseline"] = None if data.clear else {"at": db.now(), "by": user["name"], "ends": v["ends"], "tasks": {t["key"]: [t["start"], t["finish"]] for t in v["tasks"]}}
        _save(con, pid, s)
        audit.record(con, user, "schedule.baseline_cleared" if data.clear else "schedule.baseline_kept", pid, ends=v["ends"] or "")
        return view(con, pid)
