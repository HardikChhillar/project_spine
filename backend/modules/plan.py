"""Activity sheets (cost, time, materials), work progress, and the 3D model of the drawing.

Material prices and wages come from the CPWD list; crew sizes and daily output are planning assumptions. All unverified.
"""
from __future__ import annotations

import csv
import json
import math
import re
from functools import lru_cache
from typing import Optional

import pymupdf
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend import ROOT
from backend.core import db
from backend.core.auth import User
from backend.modules import boq

router = APIRouter(prefix="/api/projects/{pid}/plan")
WAGES = {"skilled": (897, "First-class worker", "CPWD list item 0111"), "semi_skilled": (816, "Second-class worker", "CPWD list item 0124"),
         "helpers": (736, "Helper (beldar)", "CPWD list item 0114")}


def _rows(name: str) -> list[dict]:
    with open(ROOT / "data" / "rates" / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


NORMS = {r["activity_id"]: {k: float(v) for k, v in r.items() if k != "activity_id"} for r in _rows("work-norms.csv")}
MACHINES: dict[str, list[dict]] = {}
for _r in _rows("machine-use.csv"):
    MACHINES.setdefault(_r["activity_id"], []).append({"machine": _r["machine"], "per_day": float(_r["per_day"]), "price": float(_r["price"]), "source": _r["source"]})
PRICES = {(r["material"], r["activity_id"]): r for r in _rows("material-prices.csv")}


# ---------------------------------------------------------------- rules
RULEBOOK = json.loads((ROOT / "data" / "rules" / "rulebook.json").read_text(encoding="utf-8"))
with open(ROOT / "data" / "rules" / "activity-rules.csv", newline="", encoding="utf-8") as _f:
    RULES_OF = {r["activity_id"]: r for r in csv.DictReader(_f)}


def rules(aid: str) -> dict:
    """How this work is measured (IS 1200) and carried out (SP 62). `auto` rules are applied by the app; the rest are for people."""
    link = RULES_OF[aid]
    measure = [{"text": r[0], "ref": r[1] if r[1].startswith("Not") else "IS 1200 " + r[1], "auto": len(r) > 2} for r in RULEBOOK["measure"][link["measure"]]]
    practice = [{"text": r[0], "ref": "SP 62:1997 " + r[1], "wait": r[2] if len(r) > 2 else 0} for r in RULEBOOK["practice"][link["practice"]]]
    return {"measure": measure, "practice": practice, "note": RULEBOOK["note"]}


# ---------------------------------------------------------------- activity sheet
def _price(state: dict, material: str, aid: str) -> tuple[Optional[float], str]:
    if own := state["prices"].get(material):
        return own["price"], f"{own['source']} (set by {own['by']})"
    row = PRICES.get((material, aid)) or PRICES.get((material, ""))
    return (float(row["price"]), row["source"]) if row else (None, "")


def pace(state: dict, aid: str) -> dict:
    norm, own = NORMS[aid], state["norms"].get(aid, {})
    return {"output": own.get("output", norm["output_per_day"]), "crews": own.get("crews", 1), "changed": bool(own),
            "crew": [{"role": label, "count": int(norm[k]), "wage": wage, "source": src} for k, (wage, label, src) in WAGES.items() if norm[k]]}


def analysis(state: dict, aid: str, product: dict | None = None) -> dict:
    """Rate analysis for one unit in CPWD order: materials, labour, machines, total, water charges, overheads and profit, cost.
    A chosen product takes the place of the materials it replaces. The rest of the build-up stays."""
    p, up, lines = pace(state, aid), state["markup"], []

    def add(block: str, name: str, unit: str, qty: float, price: Optional[float], source: str) -> None:
        code = re.search(r"item (\d{4})", source or "")
        lines.append({"block": block, "code": code.group(1) if code else "", "name": name, "unit": unit, "quantity": round(qty, 5), "rate": price,
                      "amount": None if price is None else round(qty * price, 2)})
    for m in boq.CATALOG.materials_by_rate.get(boq.CATALOG.default_rate(aid).rate_id, []):
        if product and m.material in product["replaces"]:
            if not any(x["block"] == "Materials" and x["name"] == product["title"] for x in lines):
                # Shop prices include GST. When the build-up adds GST at the end, it is taken out here so it is not charged twice.
                add("Materials", product["title"], product["unit"], product.get("use") or m.qty_per_unit, round(product["unit_price"] / (1 + up["gst"] / 100 * product["gst_in"]), 4), product["source"])
            continue
        add("Materials", m.material.replace("_", " "), m.material_unit, m.qty_per_unit, *_price(state, m.material, aid))
    for c in p["crew"]:
        add("Labour", c["role"], "day", c["count"] / p["output"], c["wage"], c["source"])
    for m in MACHINES.get(aid, []):
        add("Machines", m["machine"], "day", m["per_day"] / p["output"], m["price"], m["source"])
    base = round(sum(x["amount"] or 0 for x in lines), 2)
    water = round(base * up["water"] / 100, 2)
    overhead = round((base + water) * up["overhead"] / 100, 2)
    gst = round((base + water + overhead) * up["gst"] / 100, 2)
    return {"lines": lines, "base": base, "water": water, "overhead": overhead, "gst": gst, "rate": round(base + water + overhead + gst, 2), "markup": up,
            "unpriced": [x["name"] for x in lines if x["amount"] is None]}


def sheet(state: dict, pre: dict, aid: str) -> dict:
    act, base = boq.CATALOG.activities[aid], boq.CATALOG.default_rate(aid)
    same = [x for x in pre["boq"] if x["activity_id"] == aid]  # one line for each chosen product
    line = {"quantity": round(sum(x["quantity"] for x in same), 3)} if same else None
    chosen = state["rates"].get(aid)
    qty, rate = (line["quantity"] if line else 0.0), (chosen["rate"] if chosen else base.rate)
    materials = []
    for m in boq.CATALOG.materials_by_rate.get(base.rate_id, []):
        price, source = _price(state, m.material, aid)
        materials.append({"material": m.material, "unit": m.material_unit, "per_unit": m.qty_per_unit, "quantity": round(m.qty_per_unit * qty, 3),
                          "price": price, "source": source, "cost_per_unit": None if price is None else round(m.qty_per_unit * price, 2),
                          "cost": None if price is None else round(m.qty_per_unit * qty * price, 2)})
    p = pace(state, aid)
    mat = round(sum(m["cost_per_unit"] or 0 for m in materials), 2)
    lab = round(sum(c["count"] * c["wage"] for c in p["crew"]) / p["output"], 2)
    unpriced = [m["material"] for m in materials if m["price"] is None]
    kit = [{**m, "cost_per_unit": round(m["per_day"] * m["price"] / p["output"], 2)} for m in MACHINES.get(aid, [])]
    mac = round(sum(m["cost_per_unit"] for m in kit), 2)
    rest = round(rate - mat - lab - mac, 2)
    book = rules(aid)
    wait = max((r["wait"] for r in book["practice"]), default=0)
    crew_days = max(qty, 0) / p["output"]
    items = [r for r in pre["items"].values() if r["activity_id"] == aid and r["quantity"] is not None]
    left = sum(r["quantity"] * (1 - pct(state, r["item_id"]) / 100) for r in items if r["quantity"] > 0)
    gross = sum(r["quantity"] for r in items if r["quantity"] > 0)
    share = left / gross if gross else 1
    return {"activity": boq.describe(act), "quantity": qty, "rate": rate, "is_sample": not chosen, "amount": round(sum(x["amount"] for x in same), 2), "products": [{"name": x["name"], "quantity": x["quantity"], "rate": x["rate"], "amount": x["amount"]} for x in same if x.get("product")],
            "rate_source": chosen["source"] if chosen else base.rate_source if base.rate_source.startswith("Built up") else "Placeholder",
            "cost": [{"part": "Materials", "per_unit": mat, "total": round(mat * qty, 2)}, {"part": "Labour", "per_unit": lab, "total": round(lab * qty, 2)},
                     *([{"part": "Machines", "per_unit": mac, "total": round(mac * qty, 2)}] if kit else []),
                     {"part": ("" if kit else "Machines, ") + "wastage, overhead, profit" + (" and unpriced materials" if unpriced else ""), "per_unit": rest, "total": round(rest * qty, 2)}],
            "analysis": analysis(state, aid), "rules": book, "machines": kit, "unpriced": unpriced, "materials": materials, "pace": p,
            "duration": {"crew_days": round(crew_days, 1), "days": round(crew_days / p["crews"], 1), "days_left": round(crew_days * share / p["crews"], 1), "wait": wait},
            "items": [{"item_id": r["item_id"], "description": r["description"], "quantity": r["quantity"], "percent": pct(state, r["item_id"])} for r in items]}


class Pace(BaseModel):
    output: float = Field(gt=0, le=1e6, allow_inf_nan=False)
    crews: int = Field(ge=1, le=200)


class Price(BaseModel):
    price: float = Field(gt=0, le=1e9, allow_inf_nan=False)
    source: str = Field(min_length=1, max_length=160)


def _sheet(pid: int, aid: str) -> dict:
    boq._activity(aid)
    with db.read() as con:
        state = boq.load(con, pid)
    return sheet(state, boq.preview(state), aid)


@router.get("/activity/{aid}")
def get_sheet(pid: int, aid: str, user: User):
    return _sheet(pid, aid)


@router.put("/activity/{aid}/pace")
def set_pace(pid: int, aid: str, data: Pace, user: User):
    boq._activity(aid)

    def fn(s: dict) -> dict:
        s["norms"][aid] = data.model_dump()
        return {"activity_id": aid, "output_per_day": str(data.output), "crews": data.crews}
    boq.change(pid, user, "pace.changed", fn)
    return _sheet(pid, aid)


class Markup(BaseModel):
    water: float = Field(ge=0, le=10, allow_inf_nan=False)
    overhead: float = Field(ge=0, le=100, allow_inf_nan=False)
    gst: float = Field(ge=0, le=50, allow_inf_nan=False)


@router.put("/activity/{aid}/markup")
def set_markup(pid: int, aid: str, data: Markup, user: User):
    """Percentages for the whole project. Rates already accepted do not move."""
    boq.change(pid, user, "markup.changed", lambda s: (s.update(markup=data.model_dump()), {k: str(v) for k, v in data.model_dump().items()})[1], "rate.accept")
    return _sheet(pid, aid)


@router.post("/activity/{aid}/use-rate")
def use_rate(pid: int, aid: str, user: User):
    """Accept the worked-out rate for this project. It is worked out again here, not taken from the browser."""
    boq._activity(aid)

    def fn(s: dict) -> dict:
        a = analysis(s, aid)
        if a["unpriced"]:
            raise HTTPException(409, "First set a price for " + ", ".join(a["unpriced"]))
        up = a["markup"]
        source = f"Rate analysis: water {up['water']:g}%, overhead and profit {up['overhead']:g}%, GST {up['gst']:g}% - Unverified"
        s["rates"][aid] = {"rate": a["rate"], "source": source, "by": user["name"], "at": db.now()}
        return {"activity_id": aid, "rate": str(a["rate"]), "source": source}
    boq.change(pid, user, "rate.accepted", fn, "rate.accept")
    return _sheet(pid, aid)


@router.put("/activity/{aid}/price/{material}")
def set_price(pid: int, aid: str, material: str, data: Price, user: User):
    boq._activity(aid)
    if not any(m.material == material for m in boq.CATALOG.materials_by_rate.get(boq.CATALOG.default_rate(aid).rate_id, [])):
        raise HTTPException(404, "That material is not used by this activity")

    def fn(s: dict) -> dict:
        s["prices"][material] = {"price": data.price, "source": data.source.strip(), "by": user["name"], "at": db.now()}
        return {"material": material, "price": str(data.price), "source": data.source.strip()}
    boq.change(pid, user, "price.changed", fn, "rate.accept")
    return _sheet(pid, aid)


# ---------------------------------------------------------------- progress
def pct(state: dict, item_id: str) -> float:
    return state["progress"].get(item_id, {}).get("percent", 0)


def progress(state: dict, pre: dict) -> dict:
    """How much of the measured work is done, weighted by its value. Openings that are deducted are not work."""
    rate = {(x["activity_id"], (x.get("product") or {}).get("key")): x["rate"] for x in pre["boq"]}
    items, total, done = [], 0.0, 0.0
    for m in state["measurements"]:
        if m["deduct"]:
            continue
        r, p = pre["items"][m["item_id"]], pct(state, m["item_id"])
        ready = r["quantity"] is not None
        value = r["quantity"] * (rate.get((r["activity_id"], state["products"].get(m["item_id"], {}).get("key"))) or rate.get((r["activity_id"], None), 0)) if ready else 0.0
        total, done = total + value, done + value * p / 100
        items.append({"item_id": m["item_id"], "description": m["description"], "activity_id": r["activity_id"] if ready else None,
                      "activity": boq.CATALOG.activities[r["activity_id"]].name if ready else "Not decided",
                      "quantity": r["quantity"], "unit": m["measure_as"], "value": round(value, 2), "percent": p})
    return {"items": items, "percent": round(100 * done / total, 1) if total else 0.0, "value": round(total, 2), "done": round(done, 2),
            "finished": sum(i["percent"] == 100 for i in items), "started": sum(0 < i["percent"] < 100 for i in items)}


class Progress(BaseModel):
    percent: int = Field(ge=0, le=100)


@router.put("/progress/{item_id}")
def set_progress(pid: int, item_id: str, data: Progress, user: User):
    def fn(s: dict) -> dict:
        if not any(m["item_id"] == item_id and not m["deduct"] for m in s["measurements"]):
            raise HTTPException(404, "Item not found")
        s["progress"][item_id] = {"percent": data.percent, "by": user["name"], "at": db.now()}
        return {"item_id": item_id, "percent": data.percent}
    view = boq.change(pid, user, "progress.updated", fn, "progress.edit")
    return progress(view, view["preview"])


# ---------------------------------------------------------------- 3D model
@lru_cache(maxsize=16)
def _outlines(path: str, page: int) -> tuple[tuple[float, float, list[tuple[float, float, float, float]]], ...] | tuple:
    """Page size and every rectangle drawn on it, in PDF points."""
    with boq.PDF_LOCK, pymupdf.open(path) as doc:
        p = doc[page]
        turn = p.rotation_matrix
        rects = {tuple(round(v, 2) for v in pymupdf.Rect(d["rect"]) * turn) for d in p.get_drawings()
                 if any(i[0] in ("re", "qu") for i in d["items"]) or (d.get("closePath") and len(d["items"]) in (3, 4))}
        return p.rect.width, p.rect.height, sorted(r for r in rects if r[2] > r[0] and r[3] > r[1])[:20000]


def _locate(row: dict, note: dict, rects: list, scale: float) -> Optional[tuple]:
    """A scanned item knows its size but its marker is only the text box. Find the drawn outline of that size nearby."""
    length, breadth = row["length"], row["breadth"]
    if not length:
        return None
    xs, ys = [p[0] for p in note["points"]], [p[1] for p in note["points"]]
    cx, cy, best = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, None

    def near(a: float, b: float) -> bool:
        return abs(a - b) <= max(0.02, b * 0.02)
    for r in rects:
        w, h = (r[2] - r[0]) * scale, (r[3] - r[1]) * scale
        long, short = max(w, h), min(w, h)
        if breadth:
            fits = near(long, max(length, breadth)) and near(short, min(length, breadth))
            if not fits and row["height"] and breadth < 0.5:  # a wall drawn thicker or thinner than written
                fits = near(long, length) and short <= 0.5
        else:
            fits = bool(row["height"]) and near(long, length) and short <= 0.8
        gap = math.hypot(max(r[0] - cx, 0, cx - r[2]), max(r[1] - cy, 0, cy - r[3])) * scale
        if fits and gap <= 3 and (best is None or gap < best[0]):
            best = (gap, r)
    return best[1] if best else None


def _level(kind: str, name: str, height: float, storey: float) -> float:
    """Height of an item's underside. The plan does not say this, so usual positions are assumed."""
    if kind in ("foundation", "footing"):
        return -height
    if kind == "beam":
        return 0.0 if "plinth" in name else max(storey - height, 0)
    if kind in ("slab", "chajja"):
        return storey
    if kind == "roof":
        return storey + 0.16
    if kind == "ceiling":
        return storey - 0.03
    if kind == "lintel":
        return 2.1
    if kind == "opening":
        return 0.9 if "window" in name or "grill" in name else 0.0
    return 0.0


def model(state: dict, pre: dict, page: int) -> dict:
    done = progress(state, pre)
    out = {"page": page, "pages": 0, "scale": None, "elements": [], "unplaced": [i["item_id"] for i in done["items"]], "progress": done}
    if not state["drawing"]:
        return out
    boq._check_page(state, page)
    scale = state["scales"].get(str(page))
    width, height, rects = _outlines(boq._pdf(state), page)
    out.update(pages=state["drawing"]["pages"], scale=scale, width=width, height=height)
    if not scale:
        return out
    rows, info = {m["item_id"]: m for m in state["measurements"]}, {i["item_id"]: i for i in done["items"]}
    walls = [m["height"] for m in rows.values() if m["height"] and 2 <= m["height"] <= 6 and (m["element_type"] or "") in ("wall", "column")]
    storey = max(walls, default=3.0)
    placed = set()
    for notes in state["annotations"].values():
        for note in notes:  # an item on another page has a position too, just not on this one
            if note["id"] in rows and rows[note["id"]]["source"] != "scanned":
                placed.add(note["id"])
    for note in state["annotations"].get(str(page), []):
        row, item = rows.get(note["id"]), info.get(note["id"])
        if row is None or item is None:
            continue
        act = boq.CATALOG.activities.get(item["activity_id"] or "")
        needs, unit = (act.formula if act else ""), row["measure_as"]
        kind = note["kind"]
        points = note["points"]
        thick = row["breadth"] if kind == "line" and row["breadth"] else 0.06
        tall = row["height"] if row["height"] and (unit == "cum" or kind == "line") else (0.04 if unit != "nos" else 0.4)
        how = "marked"
        if row["source"] == "scanned":
            if kind == "count" or (r := _locate(row, note, rects, scale)) is None:
                continue
            grow = 0.02 / scale if not row["breadth"] else 0  # a skin such as plaster sits just outside its wall
            points = [[r[0] - grow, r[1] - grow], [r[2] + grow, r[1] - grow], [r[2] + grow, r[3] + grow], [r[0] - grow, r[3] + grow]]
            kind, how = "area", "matched"
            tall = row["height"] or 0.04
        elif kind == "area" and unit == "sqm" and "H" in needs:
            tall = 0.04
        element = (act.element_type if act else row["element_type"]) or ""
        out["elements"].append({"item_id": note["id"], "name": item["activity"], "description": row["description"], "kind": kind, "how": how, "percent": item["percent"],
                                "points": [[round(x * scale, 4), round(y * scale, 4)] for x, y in points], "thickness": thick, "height": round(tall, 4),
                                "base": round(_level(element, row["description"].lower() + " " + item["activity"].lower(), tall, storey), 4)})
        placed.add(note["id"])
    out["unplaced"] = [i for i in info if i not in placed]
    return out


@router.get("/model")
def get_model(pid: int, user: User, page: Optional[int] = None):
    with db.read() as con:
        state = boq.load(con, pid)
    if page is None:  # open on the page that has the most work marked on it
        page = max((int(p) for p in state["annotations"]), key=lambda p: (len(state["annotations"][str(p)]), -p), default=0)
    return model(state, boq.preview(state), page)
