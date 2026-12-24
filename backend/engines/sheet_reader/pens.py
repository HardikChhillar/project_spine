"""For a PDF without layers. CAD programs still draw each kind of thing with its own pen, so lines are sorted by pen (colour, width,
fill) and each pen is judged by the shapes it makes. It is a guess: the sheet is marked as read without layers."""
from __future__ import annotations

import math
from collections import defaultdict

from shapely.geometry import LineString

LOW, HIGH = 90, 400  # wall thickness in mm


def _pen(d: dict) -> tuple:
    colour = lambda c: tuple(round(v, 2) for v in c) if c else None  # noqa: E731
    return colour(d.get("color")), round(d.get("width") or 0, 2), colour(d.get("fill")), (d.get("dashes") or "")[:12] not in ("", "[] 0")


def paired(rows: dict, k: float) -> tuple[float, float]:
    """Length of lines that have a parallel partner one wall away, and the length of all long lines."""
    lo, hi, long, both = LOW / k, HIGH / k, 0.0, 0.0
    for lines in rows.values():
        lines = sorted(x for x in lines if x[2] - x[1] > 300 / k)
        long += sum(b - a for _, a, b in lines)
        for n, (p, a, b) in enumerate(lines):
            for q, c, d in lines[n + 1:]:
                if q - p > hi:
                    break
                if q - p >= lo and min(b, d) - max(a, c) > 300 / k:
                    both += 2 * (min(b, d) - max(a, c))
                    break
    return min(both, long), long


def sort(drawings: list[dict], k: float, segments, straight) -> dict[str, list[dict]]:
    """The drawing's paths as {"wall": [...], "column": [...], "door": [...], "window": [...]}. Empty when no pen looks like a wall pen."""
    pens: dict[tuple, list[dict]] = defaultdict(list)
    for d in drawings:
        pens[_pen(d)].append(d)
    score = []
    for pen, paths in pens.items():
        colour, width, fill, dashed = pen
        if colour is None or fill is not None or dashed or min(colour) > .75:  # a light, filled or dashed pen draws hatches and hidden things
            continue
        both, long = paired(straight([s for d in paths for s in segments(d)]), k)
        if both * k > 4000:
            score.append((width, both / long, both, pen))
    if not score:
        return {}
    most = max(b for *_, b, _ in score)
    good = [s for s in score if s[1] > .35 and s[2] > .1 * most]
    if not good:
        return {}
    heavy = max(w for w, *_ in good)  # walls are drawn heavier than what stands beside them
    dark = sum(s[2] for s in score)
    if heavy == 0 or (len(score) < 3 and dark * k > 1_500_000):  # a big sheet plotted with one pen: nothing tells a wall from a table
        return {}
    walls = {pen for w, _, _, pen in good if w >= .86 * heavy}
    out: dict[str, list[dict]] = {"wall": [], "column": [], "door": [], "window": []}
    for pen, paths in pens.items():
        for d in paths:
            r, i = d["rect"], d["items"]
            a, b = sorted((r.width * k, r.height * k))
            if len(i) == 1 and i[0][0] in ("re", "qu") and 200 <= a and b <= 2500 and b / max(a, 1) < 6 and (pen in walls or (pen[2] is not None and max(pen[2]) < .6)):
                out["column"].append(d)
            elif pen in walls:
                out["wall"].append(d)
            elif pen[0] is not None and pen[2] is None and b < 7000:
                bend = any(x[0] == "c" for x in i) or len(i) >= 6
                if bend and 500 <= b <= 1800 and a > .5 * b:
                    out["door"].append(d)
                elif not bend and max(math.dist(s[:2], s[2:]) for s in segments(d)) * k > 300 if i else False:
                    out["window"].append(d)
    return out


def swings(doors: list[dict]) -> list:
    """The curves of door swings as short lines, so that they are measured like the many small lines of a CAD arc."""
    out = []
    for d in doors:
        for i in d["items"]:
            if i[0] == "c":
                q = [(i[1].x, i[1].y), (i[2].x, i[2].y), (i[3].x, i[3].y), (i[4].x, i[4].y)]
                at = [tuple(sum(w * p[n] for w, p in zip(((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3), q)) for n in (0, 1)) for t in (0, .25, .5, .75, 1)]
                out += [LineString([a, b]) for a, b in zip(at, at[1:])]
    return out
