"""Projects and the Mission Control summary."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.core import approvals, audit, db
from backend.core.auth import User, require
from backend.modules import boq, plan

router = APIRouter(prefix="/api")
LATER = [("safety", "Safety & Carbon", 4), ("schedule", "Schedule", 3),
         ("procurement", "Procurement", 5), ("site", "Site", 6), ("handover", "Bills & Handover", 5)]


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
        asks, log, chain = approvals.listing(con, pid), audit.events(con, pid, 12), audit.verify(con)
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
    stages += [{"id": i, "title": t, "status": "later", "detail": f"Arrives in build step {n}"} for i, t, n in LATER]
    left = sum(plan.sheet(view, view["preview"], x["activity_id"])["duration"]["days_left"] for x in lines)
    return {"project": dict(project), "days_left": round(left, 1), "drawing": bool(view["drawing"]), "stages": stages, "total": view["preview"]["total"],
            "sample_lines": sum(x["is_sample"] for x in lines), "blockers": blockers, "signed": signed,
            "warnings": view["preview"]["warnings"], "approvals": asks, "events": log, "chain": chain}


@router.get("/projects/{pid}/audit")
def project_audit(pid: int, user: User):
    with db.read() as con:
        return {"events": audit.events(con, pid), "chain": audit.verify(con)}
