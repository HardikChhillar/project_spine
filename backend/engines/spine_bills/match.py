"""Three-way match: what was ordered, what was accepted at the gate, what the supplier billed.

Money is whole paise and quantities are exact decimals. The match never pays anything: it lists what is wrong and works out the
amount that the order and the accepted goods support.
"""
from __future__ import annotations

from decimal import Decimal

from spine_procure.money import line_amount_paise, percent, rupees


def _n(q: Decimal) -> str:
    return f"{q.normalize():,f}"


def match(order: list[dict], bill: list[dict], stated: int, extra: int = 0) -> dict:
    """`order`: name, unit, rate (paise or None), gst, accepted, billed. `bill`: line, quantity, rate (paise), gst. `extra`: freight and other charges."""
    out, problems, seen = [], [], {}
    for b in bill:
        o, q = order[b["line"]], b["quantity"]
        before = o["billed"] + seen.get(b["line"], Decimal(0))
        seen[b["line"]] = seen.get(b["line"], Decimal(0)) + q
        free = max(o["accepted"] - before, Decimal(0))
        issues = []
        if q > free:
            issues.append(f"{o['name']}: billed {_n(q)} {o['unit']}, but only {_n(free)} was accepted and not billed before (accepted {_n(o['accepted'])}, billed before {_n(before)}).")
        if o["rate"] is None:
            issues.append(f"{o['name']}: no price was agreed on the order. Check {rupees(b['rate'])} for 1 {o['unit']} yourself.")
        elif b["rate"] != o["rate"]:
            issues.append(f"{o['name']}: billed at {rupees(b['rate'])} for 1 {o['unit']}, the order says {rupees(o['rate'])}.")
        if o["gst"] is not None and b["gst"] != o["gst"]:
            issues.append(f"{o['name']}: billed with {_n(b['gst'])}% GST, the order says {_n(o['gst'])}%.")
        amount = line_amount_paise(q, b["rate"])
        good = line_amount_paise(min(q, free), b["rate"] if o["rate"] is None else min(b["rate"], o["rate"]))
        tax = b["gst"] if o["gst"] is None else min(b["gst"], o["gst"])
        out.append({"line": b["line"], "name": o["name"], "unit": o["unit"], "quantity": float(q), "rate": b["rate"], "gst": float(b["gst"]), "order_rate": o["rate"], "accepted": float(o["accepted"]), "billed_before": float(before),
                    "amount": amount, "tax": percent(amount, b["gst"]), "fair": good + percent(good, tax), "ok": not issues})
        problems += issues
    total = sum(x["amount"] + x["tax"] for x in out) + extra
    if extra:
        problems.append(f"The bill adds {rupees(extra)} for freight or other charges that are not on the order.")
    if abs(total - stated) > 100:  # bills are usually rounded to a rupee
        problems.append(f"The bill says {rupees(stated)}, but its lines add up to {rupees(total)}.")
    fair = min(sum(x["fair"] for x in out), stated)
    if not problems:
        fair = stated
    return {"lines": out, "total": total, "stated": stated, "extra": extra, "fair": fair, "problems": problems, "ok": not problems}
