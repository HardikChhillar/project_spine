"""Safety & Carbon: a structural (earthquake screening) rating and a sustainability rating, from the plan on the screen or from the BOQ."""
from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field, model_validator

from backend.core import db
from backend.core.auth import User
from backend.modules import boq
from safety_carbon import green, rvs

router = APIRouter(prefix="/api/projects/{pid}/ratings")
WALLS = {"brick": "Burnt clay brick", "flyash": "Fly ash brick (FaLG)", "aac": "AAC block"}
SWAP = {"flyash": {"ACT-009": "ACT-043", "ACT-010": "ACT-155"}, "aac": {"ACT-009": "ACT-337", "ACT-010": "ACT-042"}}
FLOORING = {a.activity_id for a in boq.CATALOG.activities.values() if a.unit == "sqm" and a.element_type == "floor"}
SAFE_NOTE = "A first screening for earthquakes, from a study of buildings in Himachal Pradesh. It is not a structural design, and the earthquake zone is not part of the score. A structural engineer must design and check the building."
GREEN_NOTE = "Spine's own scale, not a GRIHA, IGBC, LEED or EDGE certificate. Material values are Unverified."


def swap_walls(rows: list[dict], state: dict) -> list[dict]:
    """The wall material chosen in Safety & Carbon, for walls that come from the plan."""
    to = SWAP.get(state["ratings"].get("walls", ""), {})
    return [{**r, "activity_id": to.get(r["activity_id"], r["activity_id"])} for r in rows]


def recipe(aid: str) -> list[tuple[str, str, float]]:
    return [(m.material, m.material_unit, m.qty_per_unit) for m in boq.CATALOG.materials_by_rate.get(boq.CATALOG.default_rate(aid).rate_id, [])]


def of(state: dict, work: list[tuple[str, float]], plan=None, source: str = "plan") -> dict:
    """`work` is (activity, quantity). The plan, when there is one, answers what can be measured."""
    s = state["ratings"]
    kind, storeys, zone = s.get("type"), s.get("storeys"), s.get("zone")
    read = rvs.read_plan(plan, storeys, zone) if plan else {}
    floors = len(state["sheets"]["added"])
    if storeys:
        read["Stories"] = (rvs.storeys_band(storeys), f"{storeys} storey{'s' if storeys > 1 else ''}, typed in")
    elif floors:
        read["Stories"] = (rvs.storeys_band(floors), f"{floors} floor{'s' if floors > 1 else ''} added from the drawing")
    own = s.get("answers", {})
    got = rvs.rate(kind or "RC", {**{k: v[0] for k, v in read.items()}, **own})
    for r in got["items"]:
        r["why"] = "Your answer" if r["key"] in own else read[r["key"]][1] if r["key"] in read else ""
        r["from"] = "you" if r["key"] in own else ("you" if r["key"] == "Stories" and storeys else "plan") if r["key"] in read else None
        r["read"] = read[r["key"]][0] if r["key"] in read else None
    fixes = sorted((r for r in got["items"] if r["answer"] and r["points"] < 0), key=lambda r: r["points"] - r["best"])
    got |= {"assumed_type": kind is None, "type_name": rvs.TYPES[kind or "RC"], "fixes": [{"label": r["label"], "gain": min(0, r["points"]) * -1, "why": r["why"]} for r in fixes[:4]], "note": SAFE_NOTE,
            "missing": [r["label"] for r in got["items"] if r["answer"] is None]}

    comfort = green.comfort(plan) if plan else None
    ids = {a for a, q in work if q > 0}
    area, how = s.get("area"), "typed in"
    if not area and source == "plan" and comfort:
        area, how = comfort["area"], "outline of the plan"
    elif not area and (laid := sum(q for a, q in work if a in FLOORING)):
        area, how = laid, "flooring in the BOQ"
    pick = {k: v for k, v in (("cement", s.get("cement")), ("steel", s.get("steel")), ("concrete", s.get("concrete")), ("rebar", s.get("rebar"))) if v}
    m = green.materials(work, recipe, lambda a: boq.CATALOG.activities[a].element_type, area, **pick) if work else None
    extras = {k: bool(ids & acts) for k, (_, acts) in green.EXTRA.items()}
    out = green.rate(m, comfort, extras)
    out |= {"materials": m, "area_from": how if area else None, "note": GREEN_NOTE, "partial": out["of"] < 100, "source": source, "ideas": ideas(state, work, area, pick, m) if m else []}
    return {"structure": got, "green": out}


def ideas(state: dict, work: list, area: float | None, pick: dict, now: dict) -> list[dict]:
    """Greener choices, each tried alone on this building."""
    out = []
    test = lambda label, w, **more: out.append({"label": label, "saves": round(100 * (1 - green.materials(w, recipe, lambda a: boq.CATALOG.activities[a].element_type, area, **{**pick, **more})["energy_gj"] / now["energy_gj"]), 1)}) if now["energy_gj"] else None  # noqa: E731
    for k in ("flyash", "aac"):
        w = [(SWAP[k].get(a, a), q) for a, q in work]
        if w != work:
            test(f"{WALLS[k]} walls", w)
    if pick.get("cement", "opc") == "opc":
        test(green.CEMENT["ppc"], work, cement="ppc")
    if pick.get("steel", "average") == "average":
        test(green.STEEL["recycled"], work, steel="recycled")
    return sorted((x for x in out if x["saves"] >= .5), key=lambda x: -x["saves"])


def of_lines(state: dict, lines: list[dict], plan=None, source: str = "plan") -> dict:
    return of(state, [(x["activity_id"], float(x["quantity"])) for x in lines], plan, source)


def short(r: dict) -> dict:
    s, g = r["structure"], r["green"]
    return {"structure": {k: s[k] for k in ("grade", "state", "best", "worst", "known", "of", "type_name", "assumed_type", "top_grade")}, "green": {"grade": g["grade"], "score": g["score"], "partial": g["partial"], "saving": (g["materials"] or {}).get("saving"),
            "per_sqm": (g["materials"] or {}).get("per_sqm"), "energy_gj": (g["materials"] or {}).get("energy_gj"), "carbon_t": (g["materials"] or {}).get("carbon_t")}}


def of_project(con, pid: int, state: dict, pre: dict | None = None) -> dict:
    """The BOQ when it has work in it, else the latest plan."""
    from backend.modules import design, interior  # both build on this module
    cur = design._load(con, pid)
    plan = cur[1] if cur else None
    lines = (pre or boq.preview(state))["boq"]
    if lines:
        same = plan is not None and state.get("design_version") is not None and not state["sheets"]["added"]  # one flat's plan says nothing about a whole tower
        return {**of_lines(state, lines, plan if same else None, "boq"), "stale": bool(cur and same and cur[0] != state["design_version"])}
    if plan is None:
        return {**of(state, [], None, "none"), "stale": False}
    rows, _, tags = design.measure(plan)
    more, products = interior.apply(plan, tags, state["interior"])
    return {**of_lines(state, design.estimate(state, swap_walls(rows, state) + more, {}, products)["lines"], plan), "stale": False}


def view(con, pid: int) -> dict:
    state = boq.load(con, pid)
    return {**of_project(con, pid, state), "inputs": state["ratings"], "choices": {"type": rvs.TYPES, "walls": WALLS, "cement": green.CEMENT, "steel": green.STEEL, "concrete": green.CONCRETE, "rebar": green.REBAR},
            "values": {k: green.DATA[k] for k in ("source", "url", "note", "compare")}, "in_boq": state.get("design_version")}


@router.get("")
def get_ratings(pid: int, user: User):
    with db.read() as con:
        return view(con, pid)


class Inputs(BaseModel):
    """Everything a person can set. Left empty means not answered."""
    type: Optional[Literal["RC", "Brick", "Stone", "Adobe", "Hybrid"]] = None
    storeys: Optional[int] = Field(default=None, ge=1, le=100)
    zone: Optional[Literal["II", "III", "IV", "V"]] = None
    answers: dict[str, str] = {}
    walls: Literal["brick", "flyash", "aac"] = "brick"
    cement: Literal["opc", "ppc", "psc"] = "opc"
    steel: Literal["average", "recycled"] = "average"
    area: Optional[float] = Field(default=None, gt=0, le=1e7, allow_inf_nan=False)
    concrete: Optional[float] = Field(default=None, gt=0, le=3, allow_inf_nan=False)
    rebar: Optional[float] = Field(default=None, gt=0, le=400, allow_inf_nan=False)

    @model_validator(mode="after")
    def real(self):
        for k, v in self.answers.items():
            if k not in rvs.ITEMS or k == "Stories" or v not in rvs.ITEMS[k][2] or v == "NA":
                raise ValueError("That answer is not one of the choices")
        return self


@router.put("")
def set_ratings(pid: int, data: Inputs, user: User):
    new = {k: v for k, v in data.model_dump().items() if v not in (None, {})}

    def fn(s: dict) -> dict:
        old = s["ratings"]
        flat = lambda d: {**{k: v for k, v in d.items() if k != "answers"}, **d.get("answers", {})}  # noqa: E731
        a, b = flat(old), flat(new)
        s["ratings"] = new
        return {k: f"{a.get(k, 'not set')} to {b.get(k, 'not set')}" for k in sorted({*a, *b}) if a.get(k) != b.get(k)}
    boq.change(pid, user, "ratings.changed", fn, "safety.edit")
    with db.read() as con:
        return view(con, pid)
