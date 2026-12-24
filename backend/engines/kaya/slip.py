"""Reads a delivery slip (challan) or receipt from the words found on its photo. Values are suggestions: a person checks them."""
from __future__ import annotations

import re
from datetime import date

from rapidfuzz import fuzz

UNITS = {"nos": "nos", "no": "nos", "pcs": "nos", "pieces": "nos", "bags": "bag", "bag": "bag", "kg": "kg", "kgs": "kg", "mt": "tonne", "ton": "tonne", "tons": "tonne", "tonne": "tonne", "cum": "cum", "m3": "cum", "cft": "cft",
         "sqm": "sqm", "sqft": "sqft", "m": "m", "mtr": "m", "rmt": "m", "ltr": "litre", "litre": "litre", "l": "litre", "brass": "brass"}
HEADS = [("damaged", r"damag|broken|reject"), ("accepted", r"accept|\bnet\b"), ("quantity", r"q(uanti)?ty|received|\bnos\.?$"), ("unit", r"^units?$"), ("rate", r"\brate\b|price"), ("amount", r"amount|total")]
PLATE = re.compile(r"\b([A-Z]{2})\s?-?(\d{1,2})\s?-?([A-Z]{1,3})\s?-?(\d{4})\b")


def _num(text: str) -> float | None:
    t = text.replace(",", "").strip()
    return float(t) if re.fullmatch(r"\d{1,9}(\.\d{1,3})?", t) else None


def _after(words: list[dict], pattern: str) -> str:
    """The value written after a printed label, in the same box or the next one to the right."""
    for w in words:
        m = re.search(pattern, w["text"], re.I)
        if not m:
            continue
        rest = w["text"][m.end():].strip(" :.-_")
        if rest:
            return rest
        y, h = (w["box"][1] + w["box"][3]) / 2, w["box"][3] - w["box"][1]
        right = [o for o in words if o["box"][0] >= w["box"][2] - 5 and abs((o["box"][1] + o["box"][3]) / 2 - y) < 1.2 * h]
        if right:
            return min(right, key=lambda o: o["box"][0])["text"].strip()
    return ""


def _date(text: str) -> str | None:
    for d, m, y in re.findall(r"(\d{1,2})\s*[/.-]\s*(\d{1,2})\s*[/.-]\s*(\d{4}|\d{2})\b", text):
        try:
            return date(int(y) + (2000 if len(y) == 2 else 0), int(m), int(d)).isoformat()
        except ValueError:
            continue
    return None


def read(words: list[dict], wanted: list[dict]) -> dict:
    """`words`: text with its box. `wanted`: the order lines, each with a `name`."""
    text = "\n".join(w["text"] for w in words)
    plate = PLATE.search(text.upper())
    out = {"challan": _after(words, r"(challan|invoice|bill|slip)[\w /.]*?no\.?s?\s*:?")[:60], "vehicle": " ".join(plate.groups()) if plate else "", "date": _date(text), "order": "", "rows": [], "text": text[:4000]}
    if po := re.search(r"\bP\.?\s?O\.?\s*(?:no\.?|#|:)?\s*[:#-]?\s*([A-Z0-9/-]*\d[A-Z0-9/-]*)", text, re.I):
        out["order"] = po.group(1)
    mid = lambda w: ((w["box"][0] + w["box"][2]) / 2, (w["box"][1] + w["box"][3]) / 2, w["box"][3] - w["box"][1])  # noqa: E731
    heads = [(name, *mid(w)[:2]) for w in words for name, p in HEADS if re.search(p, w["text"], re.I) and _num(w["text"]) is None and len(w["text"]) < 24]
    used: set[int] = set()
    for n, line in enumerate(wanted):
        plain = re.sub(r"[^a-z0-9 ]", " ", line["name"].lower())
        best = max(((max(fuzz.token_set_ratio(plain, w["text"].lower()), fuzz.partial_ratio(plain.split()[0] if plain.split() else "~", w["text"].lower()) - 8), i) for i, w in enumerate(words)
                    if i not in used and len(w["text"]) < 60 and any(_num(o["text"]) is not None and abs(mid(o)[1] - mid(w)[1]) < 1.1 * mid(w)[2] and mid(o)[0] > w["box"][2] - 5 for o in words)), default=(0, -1))
        if best[0] < 72:
            continue
        used.add(best[1])
        w = words[best[1]]
        _, y, h = mid(w)
        row = {"line": n, "says": w["text"], "quantity": None, "damaged": None, "accepted": None, "unit": ""}
        loose = []
        for o in sorted(words, key=lambda o: o["box"][0]):
            x, oy, _ = mid(o)
            if o is w or abs(oy - y) > 1.1 * h or o["box"][0] < w["box"][2] - 5:
                continue
            value, unit = _num(o["text"]), UNITS.get(re.sub(r"[^a-z0-9]", "", o["text"].lower()))
            both = re.fullmatch(r"([\d,]+(?:\.\d+)?)\s*([A-Za-z]{1,6})\.?", o["text"].strip())
            if both and value is None and both.group(2).lower() in UNITS:
                value, unit = _num(both.group(1)), UNITS[both.group(2).lower()]
            if unit:
                row["unit"] = row["unit"] or unit
            if value is not None:
                above = [(abs(hx - x), name) for name, hx, hy in heads if hy < oy]
                name = min(above)[1] if above else ""
                if name in ("quantity", "damaged", "accepted") and row[name] is None:
                    row[name] = value
                elif name not in ("rate", "amount"):
                    loose.append(value)
        if row["quantity"] is None and loose:
            row["quantity"] = loose[0]
        out["rows"].append(row)
    return out
