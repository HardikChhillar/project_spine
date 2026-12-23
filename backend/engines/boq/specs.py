"""Pull comparable specifications (thickness, mix ratio, grade, steel grade) out of free text,
and turn text into search tokens. Rule-based on purpose: numbers like 1:4 vs 1:6 must be
compared exactly, which embeddings are bad at."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional

# Colloquial inch sizes -> mm. Reviewers should confirm these for their region/site.
_INCH_TO_MM = {3.0: 75, 4.0: 115, 4.5: 115, 6.0: 150, 9.0: 230, 13.5: 345}
_STOP = {"in", "of", "with", "and", "the", "for", "to", "on", "at", "as", "per", "up",
         "below", "over", "or", "mm", "sq", "no", "nos", "inch", "inches", "cum", "sqm",
         "work", "works", "item", "items", "provide", "providing", "supply", "supplying",
         "including", "complete", "fixing", "laying"}


@dataclass(frozen=True)
class Specs:
    thickness_mm: Optional[int] = None
    ratio: Optional[str] = None
    grade: Optional[str] = None
    steel: Optional[str] = None


def extract_specs(text: str) -> Specs:
    t = text or ""
    up = t.upper()
    thickness = None
    m = re.search(r"(\d+(?:\.\d+)?)\s*mm\b", t, re.I)
    if m:
        thickness = int(round(float(m.group(1))))
    else:
        m = re.search(r"(\d+(?:\.\d+)?)\s*(?:inch|inches|\")", t, re.I)
        if m:
            inch = float(m.group(1))
            thickness = _INCH_TO_MM.get(inch, int(round(inch * 25.4)))
    ratio = None
    m = re.search(r"\b1\s*:\s*\d+(?:\s*:\s*\d+)*", t)
    if m:
        ratio = re.sub(r"\s+", "", m.group(0))
    grade = None
    m = re.search(r"\bM\s?(\d{2})\b", up)
    if m:
        grade = f"M{m.group(1)}"
    steel = None
    m = re.search(r"\bFE\s?(\d{3})\b", up)
    if m:
        steel = f"Fe{m.group(1)}"
    return Specs(thickness, ratio, grade, steel)


def conflicts(query: Specs, activity: Specs) -> List[str]:
    """Fields where BOTH sides state a value and the values differ -> hard reject."""
    out = []
    for f in ("thickness_mm", "ratio", "grade", "steel"):
        q, a = getattr(query, f), getattr(activity, f)
        if q is not None and a is not None and q != a:
            out.append(f"{f}: query={q} vs activity={a}")
    return out


def missing(query: Specs, activity: Specs) -> List[str]:
    """Fields the activity requires but the query never stated -> needs a human."""
    return [f for f in ("thickness_mm", "ratio", "grade", "steel")
            if getattr(activity, f) is not None and getattr(query, f) is None]


def _stem(w: str) -> str:
    if w.endswith("s") and not w.endswith("ss") and len(w) > 4:
        w = w[:-1]
    if w.endswith("ing") and len(w) - 3 >= 4:
        w = w[:-3]
    return w


def tokens(text: str) -> List[str]:
    low = (text or "").lower()
    words = re.findall(r"\d+x\d+|[a-z]{2,}", low)
    out = [_stem(w) for w in words if w not in _STOP]
    s = extract_specs(text)
    if s.ratio:
        out.append("ratio" + s.ratio.replace(":", "_"))
    if s.grade:
        out.append("grade" + s.grade.lower())
    if s.steel:
        out.append("steel" + s.steel.lower())
    if s.thickness_mm:
        out.append(f"thk{s.thickness_mm}")
    return out
