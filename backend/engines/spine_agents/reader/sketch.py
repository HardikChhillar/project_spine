"""Extra steps for pictures and hand sketches: walls drawn as two pen lines, walls read twice, and doors beside a corner.

Everything added here is a suggestion marked "please check". A person sees it over the picture before it becomes a plan.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from PIL import Image

from spine_agents.reader.model import Lines, SeenOpening, SeenWall
from spine_agents.reader.walls import find_walls

DOOR_MM, WINDOW_MM = 1500, 3600


def _box(grid: np.ndarray[Any, Any], r: int, axis: int) -> np.ndarray[Any, Any]:
    """How many inked pixels lie within r of each pixel along one axis."""
    pad = [(0, 0), (0, 0)]
    pad[axis] = (r + 1, r)
    c = np.cumsum(np.pad(grid.astype(np.int32), pad), axis=axis)
    n = grid.shape[axis]
    return np.take(c, np.arange(2 * r + 1, 2 * r + 1 + n), axis) - np.take(c, np.arange(n), axis)


def close_gaps(img: Image.Image, r: int) -> Image.Image:
    """Ink over any white gap narrower than about 2r pixels, so two pen lines become one thick wall."""
    dark = np.pad(np.asarray(img.convert("L")) < 128, r)
    grown = _box(_box(dark, r, 0) > 0, r, 1) > 0
    kept = _box(_box(grown, r, 0) == 2 * r + 1, r, 1) == 2 * r + 1
    return Image.fromarray(np.where(kept[r:-r, r:-r], 0, 255).astype(np.uint8)).convert("RGB")


class _W:
    """A wall as position and extent, easy to stretch."""

    def __init__(self, w: SeenWall) -> None:
        self.v = w.p1[0] == w.p2[0]
        self.pos = w.p1[0] if self.v else w.p1[1]
        self.a, self.b = sorted((w.p1[1], w.p2[1]) if self.v else (w.p1[0], w.p2[0]))
        self.t, self.basis = w.thickness, w.basis

    def out(self) -> SeenWall:
        p, q = ((self.pos, self.a), (self.pos, self.b)) if self.v else ((self.a, self.pos), (self.b, self.pos))
        return SeenWall(p1=p, p2=q, thickness=self.t, basis=self.basis)


def _once(walls: list[_W]) -> list[_W]:
    """One wall read as two close parallel ones becomes one again."""
    out: list[_W] = []
    for w in sorted(walls, key=lambda w: w.a - w.b):
        twin = next((o for o in out if o.v == w.v and abs(o.pos - w.pos) < 0.9 * max(o.t, w.t) and w.a <= o.b + w.t and w.b >= o.a - w.t), None)
        if twin:
            twin.a, twin.b = min(twin.a, w.a), max(twin.b, w.b)
        else:
            out.append(w)
    return out


def close_corners(walls: list[SeenWall], openings: list[SeenOpening], lines: Lines, mm: float) -> tuple[list[SeenWall], list[SeenOpening]]:
    """Run each loose wall end on to the wall it points at, and call the gap a door or a window."""
    ws, new = _once([_W(w) for w in walls]), []

    def glass(w: _W, a: float, b: float) -> bool:
        return sum(max(0.0, min(s.b, b) - max(s.a, a)) for s in lines.strokes if s.vertical == w.v and abs(s.pos - w.pos) <= w.t and s.t < 0.6 * w.t) >= 0.5 * (b - a)

    def held(w: _W, end: float) -> bool:
        return any(o.v != w.v and abs(o.pos - end) <= (o.t + w.t) and o.a - w.t <= w.pos <= o.b + w.t for o in ws)

    for _ in range(2):  # the second pass uses corners made by the first
        todo = []
        for w in ws:
            for sign, end in ((-1, w.a), (1, w.b)):
                if held(w, end):
                    continue
                for o in ws:
                    gap = (o.pos - end) * sign
                    if o.v == w.v or gap <= 0:
                        continue
                    miss = max(o.a - w.pos, w.pos - o.b, 0.0)  # how far the other wall is from reaching this line
                    lo, hi = sorted((end, o.pos))
                    limit = (WINDOW_MM if glass(w, lo, hi) else DOOR_MM) / mm
                    if gap <= limit and miss <= DOOR_MM / mm * (1 if miss > o.t else 9):
                        todo.append((gap + miss, w, sign, end, o, miss))
        used: set[tuple[int, int]] = set()
        for _, w, sign, end, o, miss in sorted(todo, key=lambda t: t[0]):
            if (id(w), sign) in used:
                continue
            used.add((id(w), sign))
            pairs = [(w, end, o.pos)]
            if miss > o.t:  # the other wall also stops short: run both to the corner
                near, far = (o.a, 0) if w.pos < o.a else (o.b, 1)
                if (id(o), 1 if far else -1) in used:
                    continue
                used.add((id(o), 1 if far else -1))
                pairs.append((o, near, w.pos))
            for x, was, to in pairs:
                lo, hi = sorted((was, to))
                if (hi - lo) * mm > 500:
                    kind = "window" if glass(x, lo, hi) else "door"
                    at = (x.pos, (lo + hi) / 2) if x.v else ((lo + hi) / 2, x.pos)
                    new.append(SeenOpening(kind=kind, at=at, width=min(hi - lo - x.t / 2, (WINDOW_MM if kind == "window" else 1000) / mm), basis="a gap beside a corner; please check"))
                x.a, x.b = min(x.a, to), max(x.b, to)
    kept: list[SeenOpening] = []
    for op in [*openings, *new]:  # the same gap seen twice counts once
        if not any(abs(op.at[0] - k.at[0]) < (op.width + k.width) / 2 and abs(op.at[1] - k.at[1]) < (op.width + k.width) / 2 for k in kept):
            kept.append(op)
    return [w.out() for w in ws], kept


def best_walls(img: Image.Image, lines: Lines, mm_per_unit: float | None, spaces: Any, from_picture: Any) -> tuple[list[SeenWall], list[SeenOpening], bool]:
    """Read the picture as drawn and with double lines filled in. Keep the reading that closes the most rooms."""
    best: tuple[int, list[SeenWall], list[SeenOpening], bool] | None = None
    size = max(img.size)
    for r in (0, *(max(2, round(size * f)) for f in (0.003, 0.006, 0.01))):
        seen = lines if r == 0 else from_picture(close_gaps(img, r))
        try:
            walls, openings = find_walls(seen, mm_per_unit)
        except (ValueError, ZeroDivisionError):
            continue
        if not walls:
            continue
        k = mm_per_unit or 230 / max(w.thickness for w in walls)
        walls, openings = close_corners(walls, openings, seen, k)
        rooms = sum(1 for s in spaces(walls, k) if s.area > 1_500_000)
        if best is None or rooms > best[0]:
            best = (rooms, walls, openings, r > 0)
    return (best[1], best[2], best[3]) if best else ([], [], False)
