"""Reads printed sizes and room names. Fixed patterns only: a text that does not fit is left alone."""

from __future__ import annotations

import re

from spine_geometry.schema import RoomKind

_FT = r"(\d{1,3})\s*'\s*-?\s*(?:(\d{1,2})(?:\s+(\d)/(\d))?\s*(?:\"|''))?"
_FEET = re.compile(_FT)
_METRIC = re.compile(r"(\d{1,2}(?:[.,]\d{1,3})?|\d{1,3}(?:,\d{3})|\d{3,5})\s*(mm|cm|m|mtr|mts)?\.?", re.I)
_PAIR = re.compile(r"\s*[xX×*]\s*")
_SCALE = re.compile(r"\b1\s*[:/]\s*(20|25|50|75|100|125|150|200|250|500)\b")

# First match wins, so the longer names come first.
_KINDS: list[tuple[str, RoomKind]] = [
    (r"living\s*(?:/|&|and|\+|cum)\s*(?:dining\s*(?:/|&|and|\+)\s*)?kitchen|open kitchen", "living_kitchen"),
    (r"bath|toilet|\btoi\b|shower|powder|washroom", "bathroom"),
    (r"\bw\.?\s?c\b", "wc"),
    (r"kitchen|kitchenette|pantry", "kitchen"),
    (r"bed\s*-?\s*room|\bbed\b|\bbr\b|guest|master", "bedroom"),
    (r"living|drawing|hall\b|lounge|dining|family|sitting", "living"),
    (r"study|office|library", "study"),
    (r"balcony|terrace|verandah?|sit\s*-?\s*out|deck", "balcony"),
    (r"utility|wash\b|laundry", "utility"),
    (r"store|dress|closet|wardrobe|puja|pooja", "store"),
    (r"passage|corridor|lobby|foyer|entrance|entry", "passage"),
]


def _tidy(text: str) -> str:
    out = text.strip()
    for bad, good in (
        ("’", "'"),
        ("‘", "'"),
        ("′", "'"),
        ("`", "'"),
        ("“", '"'),
        ("”", '"'),
        ("″", '"'),
        ("–", "-"),
        ("—", "-"),
    ):
        out = out.replace(bad, good)
    return out


def length_mm(text: str) -> int | None:
    """'3600', '3.60 m', "12'-6\\"" to millimetres. None unless the whole text is one length."""
    t = _tidy(text)
    ft = _FEET.fullmatch(t)
    if ft:
        inches = int(ft[2] or 0) + (int(ft[3]) / int(ft[4]) if ft[3] and int(ft[4]) else 0)
        mm = (int(ft[1]) * 12 + inches) * 25.4 if inches < 12 else 0
    else:
        m = _METRIC.fullmatch(t)
        if not m:
            return None
        unit, raw = (m[2] or "").lower(), m[1]
        thousands = re.fullmatch(r"\d{1,3},\d{3}", raw) is not None and unit in ("", "mm")
        value = float(raw.replace(",", "" if thousands else "."))
        if unit:
            mm = value * {"mm": 1, "cm": 10}.get(unit, 1000)
        elif thousands or (value >= 300 and "." not in raw):
            mm = value
        elif re.search(r"[.,]\d{2,3}$", raw):  # 3.60 on a plan is metres; a bare 12 could be anything
            mm = value * 1000
        else:
            return None
    return round(mm) if 300 <= mm <= 60_000 else None


def size_mm(text: str) -> tuple[int, int] | None:
    """A room size such as 12'0" x 10'6" or 3.6 x 3.0 m."""
    parts = _PAIR.split(_tidy(text).strip("()[] "))
    if len(parts) != 2:
        return None
    unit = re.search(r"(mm|cm|m|mtr)\.?$", parts[1], re.I)
    if unit and re.fullmatch(r"[\d.,]+", parts[0]):
        parts[0] += unit[1]
    elif all(re.fullmatch(r"\d{1,2}\.\d", p) for p in parts):  # 3.6 x 3.0 with no unit is metres
        parts = [p + "m" for p in parts]
    a, b = length_mm(parts[0]), length_mm(parts[1])
    return (a, b) if a and b else None


def scale_note(text: str) -> int | None:
    m = _SCALE.search(text)
    return int(m[1]) if m else None


def room_kind(text: str) -> RoomKind | None:
    low = _tidy(text).lower()
    if len(re.findall(r"[a-z]", low)) < 2 or len(low) > 40:
        return None
    return next((kind for pattern, kind in _KINDS if re.search(pattern, low)), None)


def room_name(text: str) -> str:
    t = re.sub(r"\s+", " ", _tidy(text)).strip(" .:-")
    return t.capitalize() if t.isupper() or t.islower() else t
