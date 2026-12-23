"""Hash-chained log. Each event's hash covers the one before it, so a later edit shows up in verify().

It shows the saved record was not edited afterwards. It is not proof of who a person really is.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any

from .db import now

GENESIS = "0" * 64


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _hash(prev: str, *fields: Any) -> str:
    return hashlib.sha256((prev + canonical(fields)).encode()).hexdigest()


def record(con: sqlite3.Connection, user: dict, action: str, project_id: int | None = None, **payload: Any) -> None:
    """Call inside tx(), so the change and its event are saved together."""
    last = con.execute("select seq, hash from audit order by seq desc limit 1").fetchone()
    seq, prev = (last["seq"] + 1, last["hash"]) if last else (1, GENESIS)
    body, ts = canonical(payload), now()
    h = _hash(prev, seq, project_id, user["id"], user["name"], action, body, ts)
    con.execute("insert into audit values(?,?,?,?,?,?,?,?,?)",
                (seq, project_id, user["id"], user["name"], action, body, prev, h, ts))


def verify(con: sqlite3.Connection) -> dict:
    prev, count = GENESIS, 0
    for r in con.execute("select * from audit order by seq"):
        good = _hash(prev, r["seq"], r["project_id"], r["actor_id"], r["actor"], r["action"], r["payload"], r["created_at"])
        if r["seq"] != count + 1 or r["previous_hash"] != prev or r["hash"] != good:
            return {"ok": False, "events": count, "broken_at": r["seq"]}
        prev, count = r["hash"], count + 1
    return {"ok": True, "events": count, "broken_at": None}


def events(con: sqlite3.Connection, project_id: int, limit: int = 200) -> list[dict]:
    rows = con.execute("select seq, actor, action, payload, created_at from audit where project_id=? order by seq desc limit ?",
                       (project_id, limit))
    return [{**dict(r), "payload": json.loads(r["payload"])} for r in rows]
