"""Local accounts: scrypt passwords, cookie sessions, one role per person."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from . import audit, db, hosting

COOKIE, HOURS = "build_session", 12
ROLES = ("owner", "engineer", "estimator", "procurement", "site_engineer", "accountant", "viewer")
CAN = {
    "team.manage": {"owner"},
    "project.create": {"owner", "engineer", "estimator"},
    "boq.edit": {"owner", "engineer", "estimator"},
    "design.edit": {"owner", "engineer", "estimator"},
    "rate.accept": {"owner", "engineer", "estimator"},
    "progress.edit": {"owner", "engineer", "site_engineer"},
    "safety.edit": {"owner", "engineer", "estimator"},
    "schedule.edit": {"owner", "engineer"},
    "site.edit": {"owner", "engineer", "site_engineer", "procurement"},
    "order.edit": {"owner", "engineer", "procurement"},
    "rule.waive": {"owner", "engineer"},
    "boq.signoff": {"owner", "engineer"},
    "budget.edit": {"owner", "engineer", "estimator"},
    "order.approve": {"owner", "engineer"},
    "bill.edit": {"owner", "engineer", "procurement", "accountant"},
    "bill.certify": {"owner", "engineer", "accountant"},
    "bill.pay": {"owner", "accountant"},
    "document.edit": {"owner", "engineer", "estimator", "procurement", "site_engineer", "accountant"},
    "handover.edit": {"owner", "engineer", "site_engineer"},
    "handover.approve": {"owner", "engineer"},
}
_failures: dict[str, list[float]] = {}
_DUMMY_SALT = secrets.token_bytes(16)


def hash_password(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def _token_hash(request: Request) -> str:
    return hashlib.sha256(request.cookies.get(COOKIE, "").encode()).hexdigest()


def require(user: dict, permission: str) -> None:
    if user["role"] not in CAN[permission]:
        raise HTTPException(403, f"Your role ({user['role']}) cannot do this. It needs: {', '.join(sorted(CAN[permission]))}.")


def current_user(request: Request) -> dict:
    with db.read() as con:
        row = con.execute("""select u.id, u.username, u.name, u.role from sessions s join users u on u.id = s.user_id
                             where s.token_hash=? and s.expires_at>? and u.active=1""",
                          (_token_hash(request), db.now())).fetchone()
    if row is None:
        raise HTTPException(401, "Please sign in")
    return dict(row)


User = Annotated[dict, Depends(current_user)]


class Credentials(BaseModel):
    username: str = Field(min_length=1, max_length=40)
    password: str = Field(min_length=1, max_length=200)


class NewUser(BaseModel):
    username: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9._-]+$")
    name: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=8, max_length=200)
    role: str = "viewer"


class Owner(NewUser):
    code: str = Field(default="", max_length=200)


def _add_user(con, data: NewUser, role: str) -> dict:
    if role not in ROLES:
        raise HTTPException(400, f"Role must be one of: {', '.join(ROLES)}")
    if con.execute("select 1 from users where username=?", (data.username,)).fetchone():
        raise HTTPException(409, "That username is taken")
    salt = secrets.token_bytes(16)
    uid = con.execute("insert into users(username,name,role,salt,pw_hash,created_at) values(?,?,?,?,?,?)",
                      (data.username, data.name.strip(), role, salt, hash_password(data.password, salt), db.now())).lastrowid
    return {"id": uid, "username": data.username, "name": data.name.strip(), "role": role}


def _open_session(con, response: Response, user_id: int) -> None:
    token = secrets.token_urlsafe(32)
    con.execute("delete from sessions where expires_at<?", (db.now(),))
    expires = (datetime.now(timezone.utc) + timedelta(hours=HOURS)).isoformat(timespec="seconds")
    con.execute("insert into sessions values(?,?,?)", (hashlib.sha256(token.encode()).hexdigest(), user_id, expires))
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=bool(hosting.names()), max_age=HOURS * 3600)


router = APIRouter(prefix="/api/auth")


@router.get("/status")
def status(request: Request):
    with db.read() as con:
        empty = con.execute("select 1 from users limit 1").fetchone() is None
    try:
        user = current_user(request)
    except HTTPException:
        user = None
    return {"needs_setup": empty, "needs_code": empty and bool(hosting.names()), "user": user, "can": sorted(p for p, r in CAN.items() if user and user["role"] in r)}


@router.post("/setup")
def setup(data: Owner, response: Response):
    """The first person to open the app becomes its owner. Works once. On a web host it also needs the setup code."""
    if hosting.names():
        if not hosting.setup_code():
            raise HTTPException(503, "Set SPINE_SETUP_CODE on the web host first, then create the owner account.")
        if not hmac.compare_digest(data.code.strip().encode(), hosting.setup_code().encode()):
            raise HTTPException(403, "Wrong setup code")
    with db.tx() as con:
        if con.execute("select 1 from users limit 1").fetchone():
            raise HTTPException(409, "The app is already set up. Sign in instead.")
        user = _add_user(con, data, "owner")
        audit.record(con, user, "team.setup", username=user["username"])
        _open_session(con, response, user["id"])
    return {"user": user}


@router.post("/login")
def login(data: Credentials, response: Response):
    key, t = data.username.lower(), time.monotonic()
    recent = _failures[key] = [x for x in _failures.get(key, []) if t - x < 300]
    if len(recent) >= 8:
        raise HTTPException(429, "Too many failed attempts. Try again in five minutes.")
    with db.read() as con:
        row = con.execute("select * from users where username=? and active=1", (data.username,)).fetchone()
    given = hash_password(data.password, row["salt"] if row else _DUMMY_SALT)
    if row is None or not hmac.compare_digest(given, row["pw_hash"]):
        recent.append(t)
        raise HTTPException(401, "Wrong username or password")
    _failures.pop(key, None)
    with db.tx() as con:
        _open_session(con, response, row["id"])
    return {"user": {k: row[k] for k in ("id", "username", "name", "role")}}


@router.post("/logout")
def logout(request: Request, response: Response):
    with db.tx() as con:
        con.execute("delete from sessions where token_hash=?", (_token_hash(request),))
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/team")
def team(user: User):
    with db.read() as con:
        return {"roles": ROLES, "team": [dict(r) for r in con.execute("select id, username, name, role from users order by id")]}


@router.post("/team")
def add_member(data: NewUser, user: User):
    require(user, "team.manage")
    with db.tx() as con:
        made = _add_user(con, data, data.role)
        audit.record(con, user, "team.added", username=made["username"], role=made["role"])
    return made
