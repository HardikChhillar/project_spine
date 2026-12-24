"""Projects and the Mission Control summary."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.core import approvals, audit, db
from backend.core.auth import User, require
from backend.modules import bills, boq, budget, handover, plan, procure, ratings, schedule, site

router = APIRouter(prefix="/api")


class ProjectInput(BaseModel):
    name: str = Field(min_length=1, max_length=140)
    code: str = Field(default="", max_length=60)
    client: str = Field(default="", max_length=120)
    location: str = Field(default="", max_length=120)
    description: str = Field(default="", max_length=500)


@router.get("/projects")
def list_projects(user: User):
    with db.read() as con:
        return [dict(r) for r in con.execute("select * from projects order by id desc")]


@router.post("/projects")
def create_project(data: ProjectInput, user: User):
    require(user, "project.create")
    with db.tx() as con:
        pid = con.execute("insert into projects(name,code,client,location,description,created_by,created_at) values(?,?,?,?,?,?,?)",
                          (data.name.strip(), data.code, data.client, data.location, data.description, user["id"], db.now())).lastrowid
        audit.record(con, user, "project.created", pid, name=data.name.strip())
    return {"id": pid}


@router.get("/projects/{pid}/mission")
def mission(pid: int, user: User):
    with db.read() as con:
        project = con.execute("select * from projects where id=?", (pid,)).fetchone()
        if project is None:
            raise HTTPException(404, "Project not found")
        view = boq.view(con, pid)
        con_design = con.execute("select max(version) n from designs where project_id=?", (pid,)).fetchone()
        times, ground = schedule.view(con, pid), site.summary(con, pid)
        state = boq.load(con, pid)
        cash, buying, ending = budget.money(con, pid, state, view["preview"]), procure.summary(con, pid), handover.summary(con, pid)
        marks = ratings.of_project(con, pid, state, view["preview"])
        asks = [{**a, "facts": procure.price_facts(con, pid, int(a["action"].split(":")[1])) if a["status"] == "pending" and a["action"].startswith("order.approve:") else []} for a in approvals.listing(con, pid)]
        log, chain = audit.events(con, pid, 12), audit.verify(con)
    items, blockers = view["measurements"], view["blockers"]
    signed = view["signed"]
    takeoff = "done" if signed and not signed["changed"] else ("active" if items or view["drawing"] else "ready")
    lines = view["preview"]["boq"]
    drawn = con_design["n"]
    stages = [{"id": "design", "title": "Design", "status": "done" if drawn and view.get("design_version") == drawn else "active" if drawn else "ready",
               "detail": f"Version {drawn}" + (", sent to the BOQ" if view.get("design_version") == drawn else "") if drawn else "Start from a brief or a sketch"},
              {"id": "boq", "title": "Takeoff & BOQ", "status": takeoff,
               "detail": f"{len(items)} items, {len(view['preview']['review'])} need review"},
              {"id": "rates", "title": "Rates", "status": "ready" if not lines else
               ("done" if not any(x["is_sample"] for x in lines) else "active"),
               "detail": f"{sum(not x['is_sample'] for x in lines)} of {len(lines)} lines have an accepted rate"}]
    safe, eco = marks["structure"], marks["green"]
    stages.append({"id": "safety", "title": "Safety & Carbon", "status": "ready" if not state["ratings"] else "done" if not safe["missing"] and eco["grade"] else "active",
                   "detail": f"{len(safe['missing'])} questions open" if safe["missing"] else "All questions answered"})
    late = [t for t in times["tasks"] if t["state"] == "late"]
    stages += [{"id": "schedule", "title": "Schedule", "status": "ready" if not times["ends"] else "done" if times["percent"] >= 100 else "active",
                "detail": f"{len(times['tasks'])} tasks, {times['days']} working days" + (f", {len(late)} late" if late else "") if times["tasks"] else "Made from the BOQ"},
               {"id": "site", "title": "Site and daily reports", "status": "active" if ground["reports"] or ground["today"] else "ready", "detail": f"{ground['reports']} reports, {len(ground['alerts'])} open vendor alerts"}]
    count = lambda n, one: f"{n} {one}{'' if n == 1 else 's'}"  # noqa: E731
    stages += [{"id": "procurement", "title": "Procurement", "status": "active" if buying["orders"] or buying["quotes"] else "ready", "detail": count(buying["orders"], "order") + (f", {buying['waiting']} waiting for approval" if buying["waiting"] else "")},
               {"id": "handover", "title": "Bills & Handover", "status": "done" if ending["done"] else "active" if ending["count"] else "ready",
                "detail": "Handed over" if ending["done"] else ("Changed after the handover, " if ending["changed"] else "") + f"{count(ending['count'], 'bill')}, {count(ending['open'], 'open point')}"}]
    left = sum(plan.sheet(view, view["preview"], a)["duration"]["days_left"] for a in {x["activity_id"]: 1 for x in lines})
    return {"project": dict(project), "days_left": round(left, 1), "money": cash, "site": ground,
            "times": {k: times[k] for k in ("ends", "forecast", "percent", "planned", "days")} | {"late": [{"name": t["name"], "floor": t["floor_name"], "percent": t["percent"], "planned": t["planned"]} for t in late[:5]], "now": [{"name": t["name"], "floor": t["floor_name"], "percent": t["percent"]} for t in times["tasks"] if t["state"] == "now"][:5]}, "drawing": bool(view["drawing"]), "stages": stages, "total": view["preview"]["total"],
            "sample_lines": sum(x["is_sample"] for x in lines), "blockers": blockers, "signed": signed,
            "warnings": view["preview"]["warnings"], "approvals": asks, "events": log, "chain": chain}


@router.get("/projects/{pid}/audit")
def project_audit(pid: int, user: User):
    with db.read() as con:
        return {"events": audit.events(con, pid), "chain": audit.verify(con)}
