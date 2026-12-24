"""One delivery against its order: right item, right quantity, right condition. Adapted from Kaya Sight's delivery check.

It fails closed: a line that nobody counted is never "ok". What is accepted is what was counted, less what was damaged.
"""
from __future__ import annotations

from typing import Any


def fmt(n: float) -> str:
    return f"{n:,.3f}".rstrip("0").rstrip(".")


def verify(ordered: list[dict], lines: list[dict], wrong: list[dict], tolerance: float = 2.0) -> dict[str, Any]:
    """`ordered`: name, unit, quantity, before (already accepted). `lines`: line, slip, counted, damaged, note."""
    out, problems = [], []
    for got in lines:
        o = ordered[got["line"]]
        slip, counted, damaged = got.get("slip"), got["counted"], got.get("damaged") or 0
        left, accepted = max(0.0, o["quantity"] - o["before"]), counted - damaged
        row = {"line": got["line"], "name": o["name"], "unit": o["unit"], "slip": slip, "counted": counted, "damaged": damaged, "accepted": round(accepted, 3), "left_after": round(max(0.0, left - accepted), 3), "issues": []}

        def flag(kind: str, text: str) -> None:
            row["issues"].append(kind)
            problems.append({"kind": kind, "line": got["line"], "text": text})
        name, unit = o["name"], o["unit"]
        if slip is not None and counted < slip * (1 - tolerance / 100):
            flag("short", f"{name}: the slip says {fmt(slip)} {unit}, we counted {fmt(counted)}. Short by {fmt(slip - counted)} {unit}.")
        elif slip is not None and counted > slip * (1 + tolerance / 100):
            flag("slip_low", f"{name}: the slip says {fmt(slip)} {unit}, we counted {fmt(counted)}. Please correct the slip.")
        if damaged:
            flag("damaged", f"{name}: {fmt(damaged)} {unit} damaged" + (f" ({got['note']})" if got.get("note") else "") + ". Not accepted.")
        if counted > left * (1 + tolerance / 100):
            flag("over", f"{name}: {fmt(counted - left)} {unit} more than is still due on this order.")
        out.append(row)
    for w in wrong:
        problems.append({"kind": "wrong", "line": None, "text": f"{w['name']}: {fmt(w['quantity'])} {w['unit']} came, but it is not on this order."})
    part = [r for r in out if r["left_after"] > 0]
    return {"lines": out, "wrong": wrong, "problems": problems, "ok": not problems, "complete": not part, "tolerance": tolerance,
            "checks": {"item": not wrong, "quantity": not any(p["kind"] in ("short", "over", "slip_low") for p in problems), "condition": not any(p["kind"] == "damaged" for p in problems)}}
