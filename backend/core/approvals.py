"""Requests that a second person must decide. The person who asks can never be the one who approves."""
from __future__ import annotations

import json
import sqlite3
from typing import Callable

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import audit, db
from .auth import User, require

# action -> what happens on approval, run in the same transaction as the decision
ON_APPROVE: dict[str, Callable[[sqlite3.Connection, dict, dict], None]] = {}


def request(con: sqlite3.Connection, user: dict, project_id: int, action: str, title: str, payload: dict) -> int:
    if con.execute("select 1 from approvals where project_id=? and action=? and status='pending'", (project_id, action)).fetchone():
        raise HTTPException(409, "A request for this is already waiting for a decision")
    aid = con.execute("insert into approvals(project_id,action,title,payload,requested_by,requested_at) values(?,?,?,?,?,?)",
                      (project_id, action, title, json.dumps(payload), user["id"], db.now())).lastrowid
    audit.record(con, user, "approval.requested", project_id, approval_id=aid, request=action, title=title)
    return aid


def listing(con: sqlite3.Connection, project_id: int) -> list[dict]:
    rows = con.execute("""select a.*, r.name requester, d.name decider from approvals a join users r on r.id=a.requested_by
                          left join users d on d.id=a.decided_by where project_id=? order by a.id desc""", (project_id,))
    return [{**dict(r), "payload": json.loads(r["payload"])} for r in rows]


class Decision(BaseModel):
    approve: bool
    reason: str = Field(default="", max_length=500)


router = APIRouter(prefix="/api/approvals")


@router.post("/{approval_id}/decide")
def decide(approval_id: int, data: Decision, user: User):
    with db.tx() as con:
        row = con.execute("select * from approvals where id=?", (approval_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Request not found")
        if row["status"] != "pending":
            raise HTTPException(409, f"This was already {row['status']}")
        mine = row["requested_by"] == user["id"]
        if data.approve and mine:
            raise HTTPException(403, "You asked for this, so someone else must approve it")
        if not mine:
            require(user, row["action"])
        if not data.approve and not data.reason.strip():
            raise HTTPException(400, "Write a reason")
        status = "approved" if data.approve else ("withdrawn" if mine else "rejected")
        con.execute("update approvals set status=?, decided_by=?, decided_at=?, reason=? where id=?",
                    (status, user["id"], db.now(), data.reason.strip(), approval_id))
        if data.approve:
            ON_APPROVE[row["action"]](con, {**dict(row), "payload": json.loads(row["payload"])}, user)
        audit.record(con, user, f"approval.{status}", row["project_id"], approval_id=approval_id,
                     request=row["action"], reason=data.reason.strip())
    return {"status": status}
