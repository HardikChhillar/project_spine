"""Suggest a rate for a BOQ activity from the local 452-row list. Word matching and arithmetic only: nothing leaves this Mac.

A suggestion never becomes a price by itself; a person accepts it. Units that cannot be converted are dropped, not guessed.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from functools import lru_cache

from backend import ROOT
from boq.models import Activity
from boq.specs import extract_specs, tokens

FT = 0.3048
# written unit -> (our unit, how many of our units one written unit is)
UNITS = {
    **dict.fromkeys(["sqft", "sft"], ("sqm", FT**2)), **dict.fromkeys(["sqm", "sqmt", "sqmtr", "m2"], ("sqm", 1.0)),
    **dict.fromkeys(["cuft", "cft"], ("cum", FT**3)), **dict.fromkeys(["cum", "m3"], ("cum", 1.0)),
    **dict.fromkeys(["rft", "ft"], ("m", FT)), **dict.fromkeys(["rmt", "mtr", "m", "metre"], ("m", 1.0)),
    **dict.fromkeys(["nos", "no", "no's", "each"], ("nos", 1.0)),
    "kg": ("kg", 1.0), "quintal": ("kg", 100.0), **dict.fromkeys(["ton", "tonne", "mt"], ("kg", 1000.0)),
}
NOTE = "From your own rate list, which gives no date or place. Check before use."


def convert(rate: float, unit: str, want: str, thickness_mm: int | None = None, text: str = "") -> tuple[float, str] | None:
    """Rate per wanted unit with the sum written out, or None when the units cannot be joined."""
    known = UNITS.get(re.sub(r"[.\s]", "", unit.lower()))
    if known is None:
        return None
    base, size = known
    per_base = rate / size
    how = "same unit" if size == 1 else f"{rate:g} per {unit.strip()} = {per_base:.2f} per {base}"
    if base == want:
        return round(per_base, 2), how
    if base == "sqm" and want == "cum" and thickness_mm and re.search(rf"\b{thickness_mm}\s*mm", text):
        return round(per_base * 1000 / thickness_mm, 2), f"{how}; ÷ {thickness_mm} mm thickness"
    return None


@lru_cache(maxsize=1)
def _index():
    rows = json.loads((ROOT / "data" / "rates" / "owner-dataset.json").read_text(encoding="utf-8"))["rows"]
    docs = [Counter(tokens(r["description"])) for r in rows]
    df = Counter(t for d in docs for t in d)
    return rows, docs, {t: math.log(1 + len(rows) / n) for t, n in df.items()}


def suggest_text(text: str, unit: str, size: float, most: int = 5) -> list[dict]:
    """The same list searched with a client's own words. Rates come back per unit as the client wrote it."""
    rows, docs, idf = _index()
    words, want, out = set(tokens(text[:400])), extract_specs(text), []
    full = sum(idf.get(t, 0) for t in words) or 1
    for r, doc in zip(rows, docs):
        got = extract_specs(r["description"])
        if any(getattr(want, f) and getattr(got, f) and getattr(want, f) != getattr(got, f) for f in ("thickness_mm", "ratio", "grade", "steel")):
            continue
        sized = convert(float(r["rate"]), r["unit"], unit)
        score = sum(idf[t] for t in words if t in doc) / full
        if sized and score >= 0.4:
            out.append({"row": r["row"], "description": r["description"][:260], "listed": f"{r['rate']} per {r['unit'].strip()}",
                        "rate": round(sized[0] * size, 2), "conversion": sized[1], "match": min(99, round(score * 100)), "note": NOTE})
    return sorted(out, key=lambda s: -s["match"])[:most]


def suggest(act: Activity, most: int = 5) -> list[dict]:
    rows, docs, idf = _index()
    name, spec = set(tokens(act.name)), set(tokens(act.search_text))
    want, out = extract_specs(act.spec_text), []
    full = sum(idf.get(t, 0) * (3 if t in name else 1) for t in name | spec) or 1
    for r, doc in zip(rows, docs):
        head = set(tokens(r["description"][:140]))
        shared = [t for t in name | spec if t in doc]
        if not name & head:
            continue
        got = extract_specs(r["description"])
        if any(getattr(want, f) and getattr(got, f) and getattr(want, f) != getattr(got, f) for f in ("ratio", "grade", "steel")):
            continue
        sized = convert(float(r["rate"]), r["unit"], act.unit, want.thickness_mm, r["description"])
        if sized is None:
            continue
        score = sum(idf[t] * (3 if t in name else 1) * (1 if t in head else 0.4) for t in shared) / full
        if want.thickness_mm and re.search(rf"\b{want.thickness_mm}\s*mm", r["description"]):
            score += 0.15
        out.append({"row": r["row"], "description": r["description"][:260], "listed": f"{r['rate']} per {r['unit'].strip()}",
                    "rate": sized[0], "unit": act.unit, "conversion": sized[1], "match": min(99, round(score * 100)), "note": NOTE})
    out.sort(key=lambda s: -s["match"])
    return [s for s in out if s["match"] >= 40][:most]
