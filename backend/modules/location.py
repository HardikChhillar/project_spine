"""Where a project is, and what follows from it: planning authority, building rules, plot margins, FSI and the official rate book.

Each state is one file, data/location/in-<code>.json. A place whose rules are not loaded says so; another place's rules are never used instead.
"""
from __future__ import annotations

import csv
import json
import re
from functools import lru_cache
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend import ROOT
from backend.core import audit, db
from backend.core.auth import User, require
from boq.specs import extract_specs, tokens

router = APIRouter(prefix="/api")
DATA, RATES = ROOT / "data" / "location", ROOT / "data" / "rates"
DRAWING_ONLY = {"habitable-room-reachable", "furniture-no-overlap"}  # sense checks on the drawing, not law


class Place(BaseModel):
    state: str = Field(pattern=r"^[A-Z]{2}$")
    authority: str = Field(default="", max_length=160)
    city: str = Field(default="", max_length=80)
    congested: bool = False
    floor: int = Field(default=0, ge=0, le=60)
    extras: list[str] = Field(default=[], max_length=5)
    plot_w: Optional[float] = Field(default=None, gt=2, le=500, allow_inf_nan=False)
    plot_d: Optional[float] = Field(default=None, gt=2, le=500, allow_inf_nan=False)
    road: Optional[float] = Field(default=None, gt=0, le=200, allow_inf_nan=False)


@lru_cache(maxsize=None)
def states() -> list[dict]:
    return [{**s, "loaded": (DATA / f"in-{s['code'].lower()}.json").is_file()} for s in json.loads((DATA / "india.json").read_text())]


@lru_cache(maxsize=None)
def state_file(code: str) -> dict | None:
    f = DATA / f"in-{code.lower()}.json"
    return json.loads(f.read_text()) if re.fullmatch("[A-Z]{2}", code) and f.is_file() else None


@lru_cache(maxsize=None)
def book(book_id: str) -> tuple[dict, dict[str, dict]]:
    with (RATES / f"{book_id}.csv").open(encoding="utf-8") as f:
        items = {r["item"]: {**r, "rate": float(r["rate"])} for r in csv.DictReader(f)}
    return json.loads((RATES / f"{book_id}.json").read_text(encoding="utf-8")), items


def plot_rules(data: dict, auth: dict, p: Place) -> dict | None:
    if not (p.plot_w and p.plot_d and p.road):
        return None
    big = auth["kind"] in ("corporation", "cidco")
    area, out, notes = p.plot_w * p.plot_d, {}, []
    table = data["fsi_congested" if p.congested else "fsi"]
    if p.congested and area > 4000:
        notes.append("Land over 0.40 hectare in a congested area follows the non-congested margins (Reg. 6.0).")
    row = [r for r in table["rows"] if p.road >= r[0]][-1]
    prem, tdr, top = row[2:5] if big else row[5:8]
    out["fsi"] = {"basic": row[1], "premium": prem, "tdr": tdr, "maximum": top, "basic_area": round(area * row[1], 1), "clause": table["clause"]}
    notes.append("Ancillary area FSI, premium and TDR need payment and approval. Only the basic FSI area is worked out here.")
    if p.congested and area <= 4000:
        front = 2.0 if p.road >= 12 else 1.0 if p.road >= 6 else 0.0 if p.road >= 4.5 else round(max(0, 2.25 - p.road / 2), 2)
        side = 0.0 if area <= 1000 or p.plot_w <= 7 else 1.0
        rear, clause, upto = (0.0 if area <= 1000 else 1.0), "Reg. 6.1.1, Tables 6B and 6C", "under 15 m high"
    else:
        m = next(r for r in data["margins"]["rows"] if p.road >= r["road_from"])
        front = m.get("front_other", m["front"]) if not big else m["front"]
        side, rear, clause, upto = m["side"], m["rear"], data["margins"]["clause"], m["upto"]
        if big and "front_other" in m:
            notes.append(f"{m['front']} m in front is for A, B and C class corporations. In a D class corporation it is {m['front_other']} m.")
        if area < m["plot"] or p.plot_w < m["width"]:
            notes.append(f"The table asks for at least {m['plot']} sq m and {m['width']} m width on this road. A smaller plot keeps the same margins (note 18).")
    w, d = round(p.plot_w - 2 * side, 2), round(p.plot_d - front - rear, 2)
    out["margins"] = {"front": front, "side": side, "rear": rear, "clause": clause, "applies_to": upto}
    out["buildable"] = {"w": w, "d": d, "area": round(w * d, 1)} if w > 0 and d > 0 else None
    notes.append("Taller buildings, corner plots, highways, row houses and special buildings have other margins.")
    return {**out, "notes": notes}


def mismatch(p: Place, authorities: list[dict]) -> str | None:
    """A city typed next to another city's corporation is nearly always a wrong pick, and it changes the rules and rates."""
    def own(a):
        words = set(re.findall(r"[a-z]{4,}", a["name"].lower())) - {"municipal", "corporation", "greater", "mcgm"}
        return words if "Corporation" in a["name"] and "outside" not in a["name"] or a["name"].startswith("Greater Mumbai") else set()
    typed = set(re.findall(r"[a-z]{4,}", p.city.lower()))
    chosen = next((a for a in authorities if a["name"] == p.authority), None)
    match = [a["name"] for a in authorities if own(a) & typed]
    if chosen and own(chosen) and match and p.authority not in match:
        return f"The city is \"{p.city}\" but the planning authority is {p.authority}. Did you mean {match[0]}? The authority decides the rules and rates, so please check it in Place & plot."
    return None


def resolve(p: Place | None) -> dict:
    """Everything known about this place, and plainly what is not."""
    if p is None:
        return {"set": False, "ruleset": None, "rules_note": "Set the project's place first.", "uplift": None, "book": None, "plot": None}
    data = state_file(p.state)
    name = next((s["name"] for s in states() if s["code"] == p.state), None)
    if name is None:
        raise HTTPException(400, "That state is not in the list")
    base = {"set": True, "place": p.model_dump(), "state_name": name}
    if data is None:
        return {**base, "ruleset": None, "rules_note": f"Building rules and official rates for {name} are not loaded yet. Only drawing checks run.", "uplift": None, "book": None, "plot": None}
    auth = next((a for a in data["authorities"] if a["name"] == p.authority), None)
    if auth is None:
        raise HTTPException(400, "Choose the planning authority")
    meta, _ = book(data["rate_book"])
    bad = [e for e in p.extras if e not in meta["extra_percent"]]
    if bad:
        raise HTTPException(400, "Unknown special area")
    parts = [(f"{auth['rate_area']} area", meta["area_percent"][auth["rate_area"]])] + [(meta["extra_percent"][e][0], meta["extra_percent"][e][1]) for e in dict.fromkeys(p.extras)]
    parts += [(f"floor {p.floor}", meta["floor_percent"].get(str(p.floor), 4))]
    notes = ["Above the fourth floor the PWD office decides the addition. 4% is used until you know it."] if p.floor > 4 else []
    if "gadchiroli" in f"{p.city} {p.authority}".lower():
        notes.append(meta["gadchiroli_note"])
    return {**base, "authority": auth, "mismatch": mismatch(p, data["authorities"]), "ruleset": auth["rules"], "rules_note": auth.get("why") or f"{data['source']}. Unverified until a licensed architect confirms it.",
            "uplift": {"percent": sum(x for _, x in parts), "parts": [{"why": w, "percent": x} for w, x in parts if x], "notes": notes},
            "book": {k: meta[k] for k in ("id", "name", "effective", "gst", "url", "note", "status")}, "plot": plot_rules(data, auth, p) if auth["rules"] else None}


def of_project(con, pid: int) -> dict:
    row = con.execute("select body from places where project_id=?", (pid,)).fetchone()
    return resolve(Place(**json.loads(row["body"])) if row else None)


# ---------------------------------------------------------------- official rates
def official(act, where: dict, most: int = 5) -> list[dict]:
    """Items in the state's rate book that read like this activity, with the area and floor additions worked in."""
    if not where.get("book"):
        return []
    meta, items = book(where["book"]["id"])
    pct, link, want, found = where["uplift"]["percent"], meta["links"].get(act.activity_id), extract_specs(act.spec_text), []
    name, words = set(tokens(act.name)), set(tokens(act.search_text))
    for it in items.values():
        linked = bool(link and link[0] == it["item"])
        if it["unit"] != act.unit:
            continue
        text = set(tokens(it["description"]))
        if not linked:
            got = extract_specs(it["description"])
            if any(getattr(want, f) and getattr(got, f) and getattr(want, f) != getattr(got, f) for f in ("ratio", "grade", "steel", "thickness_mm")):
                continue
            if len(name & text) < max(2, len(name) - 1) or not words:
                continue
        found.append({"item": it["item"], "description": it["description"][:420], "base": it["rate"], "percent": pct, "rate": round(it["rate"] * (1 + pct / 100), 2), "unit": it["unit"],
                      "linked": linked, "note": link[1] if linked else "Found by matching words. Read it before use.", "match": 100 if linked else round(100 * len(words & text) / len(words)),
                      "source": f"{meta['name']}, item {it['item']}" + (f", +{pct}% area and floor" if pct else "")})
    return sorted(found, key=lambda s: -s["match"])[:most]


# ---------------------------------------------------------------- routes
@router.get("/places")
def places(user: User):
    out = []
    for s in states():
        d = state_file(s["code"])
        out.append({**s, "authorities": [{k: a.get(k) for k in ("name", "kind", "rules", "why")} for a in d["authorities"]] if d else [],
                    "extras": [{"id": k, "name": v[0], "percent": v[1]} for k, v in book(d["rate_book"])[0]["extra_percent"].items()] if d else []})
    return out


@router.get("/projects/{pid}/place")
def get_place(pid: int, user: User):
    with db.read() as con:
        return of_project(con, pid)


@router.put("/projects/{pid}/place")
def set_place(pid: int, data: Place, user: User):
    require(user, "design.edit")
    got = resolve(data)
    with db.tx() as con:
        if con.execute("select 1 from projects where id=?", (pid,)).fetchone() is None:
            raise HTTPException(404, "Project not found")
        con.execute("insert or replace into places values(?,?)", (pid, data.model_dump_json()))
        audit.record(con, user, "place.set", pid, state=data.state, authority=data.authority, city=data.city)
    return got
