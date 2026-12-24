"""Mission Control's building: every page is a floor, stacked on the one below, plus how each trade runs from drawing to BOQ."""
from __future__ import annotations

from collections import defaultdict

from fastapi import APIRouter

from backend.core import db
from backend.core.auth import User
from backend.modules import boq, plan, sheets

router = APIRouter(prefix="/api/projects/{pid}/tower")
TRADES = ["Frame", "Walls", "Doors and windows", "Finishes", "Plumbing", "Electrical", "Other"]
ELEMENT = {**dict.fromkeys(("column", "beam", "slab", "lintel", "reinforcement", "stair", "footing", "chajja"), "Frame"), "opening": "Doors and windows",
           **dict.fromkeys(("fixture", "plumbing"), "Plumbing"), "electrical": "Electrical"}


def trade(act) -> str:
    if act is None:
        return "Other"
    if act.activity_id in ("ACT-225", "ACT-233"):
        return "Plumbing"
    if act.domain == "Masonry":
        return "Walls"
    if act.element_type in ELEMENT:
        return ELEMENT[act.element_type]
    if act.element_type in ("floor", "ceiling", "wall", "railing"):
        return "Frame" if act.domain.startswith(("Concrete", "Structur", "RCC")) else "Finishes"
    return "Other"


def _metres(points, k: float, dx: float, dy: float) -> list:
    return [[round(x * k + dx, 2), round(y * k + dy, 2)] for x, y in points]


def _middles(got: dict, k: float) -> list[tuple[float, float]]:
    return [(sum(p[0] for p in c["poly"]) / len(c["poly"]) * k, sum(p[1] for p in c["poly"]) / len(c["poly"]) * k) for c in got["columns"] if not c["minor"]]


def shift(base: list, other: list) -> tuple[float, float]:
    """How far a floor must move so that its columns stand on the columns below. The offset most columns agree on wins."""
    votes: dict = defaultdict(list)
    for x, y in base:
        for u, v in other:
            votes[round((x - u) * 4), round((y - v) * 4)].append((x - u, y - v))
    if not votes:
        return 0.0, 0.0
    a, b = max(votes, key=lambda c: sum(len(votes.get((c[0] + i, c[1] + j), ())) for i in (-1, 0, 1) for j in (-1, 0, 1)))
    near = [p for i in (-1, 0, 1) for j in (-1, 0, 1) for p in votes.get((a + i, b + j), ())]
    return sum(p[0] for p in near) / len(near), sum(p[1] for p in near) / len(near)


def build(state: dict, pre: dict) -> dict:
    done = plan.progress(state, pre)
    info, rows = {i["item_id"]: i for i in done["items"]}, {m["item_id"]: m for m in state["measurements"]}
    settings = sheets._settings(state["sheets"]["settings"])
    storey, out, base, level = settings["storey"], [], None, 0.0
    for f in sheets.floors(state):
        page, got = f["page"], sheets.result(state, f["page"])
        notes = state["annotations"].get(str(page), [])
        own = state["scales"].get(str(page))
        k_read = got["scale"]["mm_per_point"] / 1000 if got and got["scale"]["mm_per_point"] else None
        if not (notes and own) and not (k_read and got["walls"]):
            continue
        dx = dy = 0.0
        if k_read and got["columns"]:
            here = _middles(got, k_read)
            if base is None:
                base = here
            else:
                dx, dy = shift(base, here)
        floor = {"page": page, "name": f["name"], "level": round(level, 2), "added": bool(f["added"]), "elements": [], "ghost": None}
        level += storey
        for a in notes:
            row, item = rows.get(a["id"]), info.get(a["id"])
            k = k_read if boq.SHEET_ID.match(a["id"]) and k_read else own
            if row is None or item is None or not k:
                continue
            act = boq.CATALOG.activities.get(item["activity_id"] or "")
            kind = {"line": "lines", "area": "areas", "count": "points"}.get(a["kind"], a["kind"])
            parts = a.get("parts") or ([[p] for p in a["points"]] if kind == "points" else [a["points"]])
            unit = row["measure_as"]
            tall = a.get("tall") or (row["height"] if row["height"] and (unit == "cum" or a["kind"] == "line") else .06 if unit != "nos" else .5)
            low = a["base"] if "base" in a else plan._level((act.element_type if act else row["element_type"]) or "", f"{row['description']} {item['activity']}".lower(), tall, storey)
            floor["elements"].append({"item_id": a["id"], "trade": trade(act), "kind": kind, "parts": [_metres(p, k, dx, dy) for p in parts], "thick": a.get("thick") or (row["breadth"] if kind == "lines" and row["breadth"] else .3 if kind == "points" else .06),
                                      "tall": round(min(tall, storey), 3), "base": round(low, 3)})
        if k_read and got["walls"] and not f["added"]:  # read from the drawing but not in the BOQ yet
            solid = [c for c in got["columns"] if not c["minor"]]
            floor["ghost"] = {"columns": [_metres(c["poly"], k_read, dx, dy) for c in solid], "walls": [_metres(w["points"], k_read, dx, dy) for w in got["walls"]], "beams": [_metres(b["points"], k_read, dx, dy) for b in got["beams"]],
                              "openings": [_metres(o["points"], k_read, dx, dy) for o in got["openings"]]}
        floor["plate"] = _metres(got["plate"]["poly"], k_read, dx, dy) if k_read and got["plate"] else None
        out.append(floor)
    return {"floors": out, "storey": storey, "progress": done, "trades": {i["item_id"]: trade(boq.CATALOG.activities.get(i["activity_id"] or "")) for i in done["items"]}, "flow": flow(state, pre, done)}


def flow(state: dict, pre: dict, done: dict) -> list[dict]:
    """For each trade: what is on the drawing, what is measured, what it costs, how much is built."""
    read = defaultdict(int)
    for f in sheets.floors(state):
        c = f.get("count")
        if c:
            read["Frame"] += c["columns"] + c["beams"]
            read["Walls"] += c["walls"]
            read["Doors and windows"] += c["doors"] + c["windows"] + c["shafts"]
            read["Plumbing"] += c["fixtures"]
            read["Finishes"] += c["rooms"]
    out = {t: {"trade": t, "read": read[t], "items": 0, "review": 0, "amount": 0.0, "done": 0.0, "placeholder": 0} for t in TRADES}
    for i in done["items"]:
        r = out[trade(boq.CATALOG.activities.get(i["activity_id"] or ""))]
        r["items"] += 1
        r["review"] += i["activity_id"] is None
        r["done"] += i["value"] * i["percent"] / 100
    gross: dict = defaultdict(float)
    for i in done["items"]:
        gross[trade(boq.CATALOG.activities.get(i["activity_id"] or ""))] += i["value"]
    for x in pre["boq"]:
        r = out[trade(boq.CATALOG.activities[x["activity_id"]])]
        r["amount"] += x["amount"]
        r["placeholder"] += x["is_sample"]
    return [{**r, "amount": round(r["amount"], 2), "percent": round(100 * r["done"] / gross[t], 1) if gross[t] else 0.0} for t, r in out.items() if r["items"] or r["read"]]


@router.get("")
def get_tower(pid: int, user: User):
    with db.read() as con:
        state = boq.load(con, pid)
    return build(state, boq.preview(state))
