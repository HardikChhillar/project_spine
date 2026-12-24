"""Stairs: steps, landing and railing worked out from the space given and the height to climb. Millimetres.

`facing` is the way up at the start, turned anticlockwise from the top of the plan. `flip` puts the first flight on the other side.
Usual home sizes are used as a guide: risers up to 190, treads from 250, flights from 900 wide. A designer must confirm them.
"""
from __future__ import annotations

import math

RISER, TREAD, SLAB, WIDE = 175, 250, 150, 900
KINDS = ("Dog-legged stairs", "Straight stairs", "L-shaped stairs", "Spiral stairs")


def is_stairs(name: str) -> bool:
    return name in KINDS


def risers(height: int) -> int:
    return max(3, math.ceil((height + SLAB) / RISER))


def usual_size(name: str, height: int) -> tuple[int, int]:
    """Width and depth, before any turning, for a wall height."""
    n = risers(height)
    half = math.ceil(n / 2)
    if name == "Straight stairs":
        return WIDE, (n - 1) * TREAD
    if name == "Dog-legged stairs":
        return 2 * WIDE + 100, (half - 1) * TREAD + WIDE
    if name == "L-shaped stairs":
        return (n - half - 1) * TREAD + WIDE, (half - 1) * TREAD + WIDE
    return 2000, 2000


def layout(name: str, rect, facing: int, flip: bool, height: int) -> dict:
    """Steps as outlines with their top height, railing lines, and the sizes that go to the BOQ."""
    x0, y0, x1, y1 = rect
    turned = facing in (90, 270)
    w, d = (y1 - y0, x1 - x0) if turned else (x1 - x0, y1 - y0)
    n, rise = risers(height), (height + SLAB) / risers(height)
    c, s = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}[facing]

    def at(x, y):
        x, y = (w - x if flip else x) - w / 2, y - d / 2
        return [round((x0 + x1) / 2 + x * c - y * s), round((y0 + y1) / 2 + x * s + y * c)]

    def box(a, b, e, f):
        return [at(a, b), at(e, b), at(e, f), at(a, f)]
    steps, rail, flights, landing = [], [], [], None
    half = math.ceil(n / 2)
    if name == "Straight stairs":
        wide, tread = w, d / (n - 1)
        steps = [{"poly": box(0, i * tread, w, (i + 1) * tread), "z": round((i + 1) * rise)} for i in range(n - 1)]
        rail = [[*at(w - 40, 0), rise], [*at(w - 40, d), n * rise]]
        flights = [n - 1]
        way = [at(w / 2, 0), at(w / 2, d)]
    elif name == "Dog-legged stairs":
        wide = (w - 100) / 2 if w > 1300 else w / 2
        tread = (d - wide) / (half - 1)
        a, b = half - 1, n - half - 1
        steps = [{"poly": box(0, i * tread, wide, (i + 1) * tread), "z": round((i + 1) * rise)} for i in range(a)]
        steps.append({"poly": box(0, d - wide, w, d), "z": round(half * rise)})
        steps += [{"poly": box(w - wide, d - wide - (i + 1) * tread, w, d - wide - i * tread), "z": round((half + i + 1) * rise)} for i in range(b)]
        rail = [[*at(wide, 0), rise], [*at(wide, d - wide), half * rise], [*at(w - wide, d - wide), half * rise], [*at(w - wide, d - wide - b * tread), (n - 1) * rise]]
        flights, landing = [a, b], (w, wide)
        way = [at(wide / 2, 0), at(wide / 2, d - wide / 2), at(w - wide / 2, d - wide / 2), at(w - wide / 2, d - wide - b * tread)]
    elif name == "L-shaped stairs":
        wide = min(WIDE, w * .45, d * .45)
        a, b = half - 1, n - half - 1
        up, across = (d - wide) / a, (w - wide) / b
        tread = min(up, across)
        steps = [{"poly": box(0, i * up, wide, (i + 1) * up), "z": round((i + 1) * rise)} for i in range(a)]
        steps.append({"poly": box(0, d - wide, wide, d), "z": round(half * rise)})
        steps += [{"poly": box(wide + i * across, d - wide, wide + (i + 1) * across, d), "z": round((half + i + 1) * rise)} for i in range(b)]
        rail = [[*at(wide, 0), rise], [*at(wide, d - wide), half * rise], [*at(w, d - wide), (n - 1) * rise]]
        flights, landing = [a, b], (wide, wide)
        way = [at(wide / 2, 0), at(wide / 2, d - wide / 2), at(w, d - wide / 2)]
    else:
        r, count, sweep = min(w, d) / 2, n - 1, math.radians(330)
        wide, tread = r - 60, sweep / count * r * 2 / 3
        spoke = lambda i, k=r: (w / 2 + k * math.sin(-i * sweep / count), d / 2 - k * math.cos(-i * sweep / count))  # noqa: E731
        steps = [{"poly": [at(*spoke(i, 60)), at(*spoke(i)), at(*spoke(i + 1)), at(*spoke(i + 1, 60))], "z": round((i + 1) * rise)} for i in range(count)]
        rail = [[*at(*spoke(i, r - 30)), (i + .5) * rise] for i in range(count + 1)]
        way = [at(*spoke(i, r * .6)) for i in range(count + 1)]
    slopes = [math.hypot(k * tread, k * rise) for k in flights]
    out = {"steps": steps, "rail": [[x, y, round(z)] for x, y, z in rail], "way": way, "risers": n, "riser": round(rise), "tread": round(tread), "width": round(wide), "flights": flights, "slopes": [round(v) for v in slopes],
           "landing": [round(v) for v in landing] if landing else None, "round": name == "Spiral stairs", "rail_mm": round(sum(math.dist(a, b) for a, b in zip(rail, rail[1:]))), "warn": []}
    least = 220 if out["round"] else TREAD
    if out["tread"] < least - 1:
        out["warn"].append(f"treads are {out['tread']} mm deep, less than the usual {least} mm")
    if out["riser"] > 190:
        out["warn"].append(f"risers are {out['riser']} mm, more than the usual 190 mm")
    if out["width"] < (650 if out["round"] else 900) - 1:
        out["warn"].append(f"the flight is {out['width']} mm wide, less than the usual {650 if out['round'] else 900} mm")
    return out


def of(f, height: int) -> dict:
    return layout(f.props.name, f.geometry.rect, f.props.facing or 0, f.props.flip, height)
