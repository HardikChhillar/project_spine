"""Early budget from the floor area, and how it compares with the BOQ, the orders and the bills as the job goes on."""
from __future__ import annotations

import json
import math
from typing import Literal, Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field, model_validator

from backend import ROOT
from backend.core import audit, db
from backend.core.auth import User, require
from backend.modules import boq

router = APIRouter(prefix="/api/projects/{pid}/budget")
PAR = json.loads((ROOT / "data" / "budget" / "par-2025.json").read_text(encoding="utf-8"))
SPREAD = 20  # percent either side. DESIGN DEFAULT for an estimate made before there is a drawing


class Inputs(BaseModel):
    use: Literal["home", "hostel", "office", "hospital", "school"] = "home"
    structure: Literal["rcc", "composite"] = "rcc"
    area: float = Field(gt=0, le=2e6, allow_inf_nan=False)       # all floors above ground, sq m
    storeys: int = Field(default=1, ge=1, le=60)
    height: Optional[float] = Field(default=None, ge=2.4, le=8, allow_inf_nan=False)
    basement: float = Field(default=0, ge=0, le=1e6, allow_inf_nan=False)
    stilt: float = Field(default=0, ge=0, le=1e6, allow_inf_nan=False)
    foundation: Literal["normal", "raft", "pile"] = "normal"
    fire: Literal["none", "downcomer", "riser", "sprinkler"] = "none"
    lifts: int = Field(default=0, ge=0, le=60)
    fees: bool = True
    index: float = Field(default=100, ge=50, le=300, allow_inf_nan=False)  # local cost index; Delhi, April 2025 = 100
    contingency: float = Field(default=5, ge=0, le=30, allow_inf_nan=False)

    @model_validator(mode="after")
    def low(self):
        if self.structure == "composite" and self.storeys > 6:
            raise ValueError("The rate for a part load-bearing building is only for up to six storeys")
        return self


def estimate(i: Inputs) -> dict:
    """Follows the order of the CPWD list: building, services as a share of the building, then fees."""
    lines, ground = [], i.area / i.storeys
    add = lambda name, amount, how, item: lines.append({"name": name, "amount": round(amount), "how": how, "item": item}) if amount else None  # noqa: E731
    rate, normal = PAR["rate"][i.structure][i.use], PAR["height_m"][i.use]
    add("Building", i.area * rate, f"{i.area:,.0f} sq m at Rs {rate:,}", "1.1" if i.structure == "rcc" else "1.2")
    tall = sum(PAR["six_storeys"] * ((s - 1) // 6) for s in range(1, i.storeys + 1)) * ground
    add("Extra for more than six storeys", tall, f"{i.storeys} storeys", "1.3.1")
    if i.height and abs(i.height - normal) > .001:
        steps = math.ceil(round(abs(i.height - normal) / .3, 6)) * (1 if i.height > normal else -1)
        add("Floor height", steps * PAR["height_step"] * i.area, f"{i.height:g} m, the normal height is {normal:g} m", "1.3.2")
    add("Basement", i.basement * PAR["basement"], f"{i.basement:,.0f} sq m at Rs {PAR['basement']:,}", "1.4.1")
    add("Open parking floor (stilt)", i.stilt * PAR["stilt"], f"{i.stilt:,.0f} sq m at Rs {PAR['stilt']:,}", "1.8.1")
    core = sum(x["amount"] for x in lines)  # services are a share of this; foundations and fire are left out, as the list says
    if i.foundation != "normal":
        add("Raft foundation" if i.foundation == "raft" else "Pile foundation", ground * PAR[i.foundation], f"{ground:,.0f} sq m of ground floor", "1.3.6" if i.foundation == "raft" else "1.3.7")
    name, r = PAR["fire"][i.fire]
    add(f"Fire fighting: {name.lower()}", (i.area + i.basement + i.stilt) * r, f"Rs {r:,} for 1 sq m", "1.5")
    for name, pct, item in PAR["services"]:
        pct = pct[i.use] if isinstance(pct, dict) else pct
        add(name, core * pct / 100, f"{pct:g}% of the building", item)
    if i.fees:
        base = sum(x["amount"] for x in lines)
        for name, pct, item in PAR["fees"]:
            add(name, base * pct / 100, f"{pct:g}% of building and services", item)
    lift = PAR["lift"]
    add(f"Lift{'s' if i.lifts > 1 else ''}", i.lifts * (lift["base"] + max(0, i.storeys - lift["floors"]) * lift["extra_floor"]), f"{i.lifts} for 8 people", lift["item"])
    subtotal = sum(x["amount"] for x in lines)
    add("Local price level", subtotal * (i.index / 100 - 1), f"index {i.index:g}, Delhi in April 2025 is 100", "")
    subtotal = sum(x["amount"] for x in lines)
    add("Unexpected costs", subtotal * i.contingency / 100, f"{i.contingency:g}%, your choice", "")
    total, all_area = sum(x["amount"] for x in lines), i.area + i.basement + i.stilt
    return {"lines": lines, "total": total, "low": round(total * (1 - SPREAD / 100)), "high": round(total * (1 + SPREAD / 100)), "spread": SPREAD, "per_sqm": round(total / all_area), "per_sqft": round(total / all_area / 10.7639)}


def saved(con, pid: int) -> dict | None:
    r = con.execute("select body from budgets where project_id=?", (pid,)).fetchone()
    return json.loads(r["body"]) if r else None


def suggest(con, pid: int) -> dict:
    """What the plan or the drawing already tells."""
    from backend.modules import design, ratings
    state, cur = boq.load(con, pid), design._load(con, pid)
    out: dict = {}
    if state["ratings"].get("area"):
        out["area"] = state["ratings"]["area"]
    elif cur and not state["sheets"]["added"]:  # one flat's plan says nothing about a whole tower
        w, d = cur[1].meta["footprint_mm"]
        out["area"] = round(w * d / 1e6, 1)
    elif state["measurements"]:
        got = ratings.of_project(con, pid, state)["green"]["materials"]
        if got and got["area"]:
            out["area"] = got["area"]
    if n := state["ratings"].get("storeys") or len(state["sheets"]["added"]):
        out["storeys"] = n
    return out


def draft(state: dict, pre: dict) -> dict:
    """What keeps the BOQ total from being final. Every screen that shows the total shows this too."""
    return {"rates": sum(x["is_sample"] for x in pre["boq"]), "lines": len(pre["boq"]), "review": len(pre["review"]), "gst": state["markup"]["gst"] > 0}


def money(con, pid: int, state: dict, pre: dict) -> dict:
    """Planned, promised and spent. Orders and bills are kept in paise."""
    from backend.modules import bills, procure
    b = saved(con, pid)
    spent = bills.totals(con, pid)
    return {"budget": estimate(Inputs(**b))["total"] if b else None, "boq": pre["total"], "draft": draft(state, pre), "ordered": procure.committed(con, pid) / 100, "billed": spent["certified"] / 100, "paid": spent["paid"] / 100}


@router.get("")
def get_budget(pid: int, user: User):
    with db.read() as con:
        state, mine = boq.load(con, pid), saved(con, pid)
        return {"inputs": mine, "estimate": estimate(Inputs(**mine)) if mine else None, "suggest": suggest(con, pid), "money": money(con, pid, state, boq.preview(state)), "choices": {"use": PAR["uses"], "structure": PAR["structures"], "fire": {k: v[0] for k, v in PAR["fire"].items()}, "height": PAR["height_m"]},
                "source": {k: PAR[k] for k in ("name", "effective", "status", "note")}}


@router.post("/try")
def try_budget(pid: int, data: Inputs, user: User):
    return estimate(data)


@router.put("")
def set_budget(pid: int, data: Inputs, user: User):
    require(user, "budget.edit")
    with db.tx() as con:
        boq.load(con, pid)
        con.execute("insert or replace into budgets values(?,?)", (pid, data.model_dump_json()))
        audit.record(con, user, "budget.set", pid, area=data.area, storeys=data.storeys, total=estimate(data)["total"])
    return get_budget(pid, user)
