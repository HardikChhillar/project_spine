"""Find walls, openings, printed sizes and the scale in raw lines.

A wall is either one thick bar or two thin lines a wall's width apart. A break in a wall is a door or a
window. The scale comes only from facts printed on the drawing or stored in the file; when there are
none it stays unknown and the person sets it.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from spine_agents.reader import words
from spine_agents.reader.model import Dimension, Lines, Scale, SeenOpening, SeenWall, Stroke, TextItem

WALL_MM = (70, 450)
OPENING_MM = 3600


@dataclass
class Piece:
    vertical: bool
    pos: float
    a: float
    b: float
    t: float
    basis: str
    glazed: list[tuple[float, float]] = field(default_factory=list)  # stretches with lines inside the wall


def _merge(strokes: list[Stroke], tol: float) -> list[Stroke]:
    """Join lines drawn in several touching parts."""
    out: list[Stroke] = []
    for s in sorted(strokes, key=lambda s: (s.vertical, round(s.pos / tol), s.a)):
        last = out[-1] if out else None
        if (
            last
            and last.vertical == s.vertical
            and abs(last.pos - s.pos) <= tol
            and s.a <= last.b + tol
            and abs(last.t - s.t) <= tol
        ):
            last.b = max(last.b, s.b)
        else:
            out.append(Stroke(s.vertical, s.pos, s.a, s.b, s.t, s.layer))
    return out


def _pairs(lines: list[Stroke], low: float, high: float) -> list[Piece]:
    out: list[tuple[Piece, Stroke, Stroke]] = []
    for vertical in (True, False):
        mine = sorted((s for s in lines if s.vertical == vertical), key=lambda s: s.pos)
        for i, s in enumerate(mine):
            for j in range(i + 1, len(mine)):
                o = mine[j]
                gap = o.pos - s.pos
                if gap > high:
                    break
                a, b = max(s.a, o.a), min(s.b, o.b)
                if gap < low or b - a < 1.3 * gap:
                    continue
                between = [
                    (max(m.a, a), min(m.b, b))
                    for m in mine[i + 1 : j]
                    if m.pos - s.pos > 0.08 * gap
                    and o.pos - m.pos > 0.08 * gap
                    and min(m.b, b) - max(m.a, a) > 0.5 * gap
                ]
                if sum(y - x for x, y in between) > 0.75 * (b - a) * max(1, len(between)):
                    continue  # lines run all the way through: a stair, a cupboard or a cavity
                out.append(
                    (Piece(vertical, (s.pos + o.pos) / 2, a, b, gap, "two parallel lines", between), s, o)
                )
    # The longest pair wins. A line is the face of one wall only, so furniture standing against a wall
    # cannot borrow that wall's face to look like a second wall.
    kept: list[tuple[Piece, Stroke, Stroke]] = []
    for p, s, o in sorted(out, key=lambda f: f[0].a - f[0].b):
        if not any(
            k.vertical == p.vertical
            and min(k.b, p.b) - max(k.a, p.a) > 0.5 * (p.b - p.a)
            and (abs(k.pos - p.pos) < 0.75 * max(k.t, p.t) or s in (ks, ko) or o in (ks, ko))
            for k, ks, ko in kept
        ):
            kept.append((p, s, o))
    return [k[0] for k in kept]


def _span(strokes: list[Stroke]) -> float:
    xs = [v for s in strokes for v in ((s.pos,) if s.vertical else (s.a, s.b))]
    ys = [v for s in strokes for v in ((s.a, s.b) if s.vertical else (s.pos,))]
    return max(max(xs) - min(xs), max(ys) - min(ys)) if xs and ys else 0.0


def _touches(p: Piece, others: list[Piece], a: float, b: float) -> bool:
    """A crossing wall fills this stretch of `p`."""
    return any(
        o.vertical != p.vertical
        and o.pos - o.t / 2 <= a + 0.6 * o.t
        and o.pos + o.t / 2 >= b - 0.6 * o.t
        and o.a - p.t <= p.pos <= o.b + p.t
        for o in others
    )


def _largest_group(walls: list[SeenWall]) -> list[SeenWall]:
    """The walls that hang together. Loose bars are usually a title block, a scale bar or furniture."""

    def meet(o: SeenWall, w: SeenWall) -> bool:
        reach = (o.thickness + w.thickness) * 0.75
        return (
            min(o.p1[0], o.p2[0]) - reach <= max(w.p1[0], w.p2[0])
            and min(w.p1[0], w.p2[0]) - reach <= max(o.p1[0], o.p2[0])
            and min(o.p1[1], o.p2[1]) - reach <= max(w.p1[1], w.p2[1])
            and min(w.p1[1], w.p2[1]) - reach <= max(o.p1[1], o.p2[1])
        )

    left, best = list(walls), list[SeenWall]()
    while left:
        group = [left.pop()]
        for g in group:  # grows while it is walked
            near = [w for w in left if meet(g, w)]
            group += near
            left = [w for w in left if not any(w is n for n in near)]
        if sum(_long(w) for w in group) > sum(_long(w) for w in best):
            best = group
    return [w for w in walls if any(w is b for b in best)]


def _long(w: SeenWall) -> float:
    return abs(w.p1[0] - w.p2[0]) + abs(w.p1[1] - w.p2[1])


def find_walls(lines: Lines, mm_per_unit: float | None) -> tuple[list[SeenWall], list[SeenOpening]]:
    layered = [s for s in lines.strokes if "wall" in s.layer]
    pool = layered if len(layered) >= 8 else lines.strokes
    size = _span(pool)
    if not size:
        return [], []
    low, high = (
        (WALL_MM[0] / mm_per_unit, WALL_MM[1] / mm_per_unit) if mm_per_unit else (0.0045 * size, 0.045 * size)
    )
    merged = _merge(pool, 0.0008 * size)
    pieces = [
        Piece(s.vertical, s.pos, s.a, s.b, s.t, "one thick line")
        for s in merged
        if low <= s.t <= high and s.length >= 1.2 * s.t
    ]
    thin = [s for s in merged if s.t < low and s.length > low]
    pieces += [
        p
        for p in _pairs(thin, low, high)
        if not any(k.vertical == p.vertical and abs(k.pos - p.pos) < k.t for k in pieces)
    ]
    if not pieces:
        return [], []
    # Only for telling a doorway from a room-wide gap when no scale is known: the thickest common wall is
    # taken as about 230 mm. It is never used as the drawing's scale.
    weight: dict[int, float] = defaultdict(float)
    for p in pieces:
        weight[round(p.t / (0.004 * size))] += p.b - p.a
    common = [k for k, v in weight.items() if v >= 0.08 * sum(weight.values())]
    mm = mm_per_unit or 230 / (max(common) * 0.004 * size)

    walls: list[SeenWall] = []
    openings: list[SeenOpening] = []
    outline = {
        v: (
            min((p.pos for p in pieces if p.vertical == v), default=0.0),
            max((p.pos for p in pieces if p.vertical == v), default=0.0),
        )
        for v in (True, False)
    }

    digits = max(2, 6 - len(str(int(max(1, size)))))  # a drawing in metres needs more places than one in mm

    def near(v: float) -> float:
        return round(v, digits)

    def point(p: Piece, along: float) -> tuple[float, float]:
        return (near(p.pos), near(along)) if p.vertical else (near(along), near(p.pos))

    def glazed(p: Piece, a: float, b: float, reach: float) -> bool:
        cover = 0.0
        for s in lines.strokes:
            if s.vertical == p.vertical and abs(s.pos - p.pos) <= reach * p.t and s.t < 0.5 * p.t:
                cover = max(cover, (min(s.b, b) - max(s.a, a)) / (b - a))
        return cover >= 0.6

    def swings(p: Piece, a: float, b: float) -> bool:
        g = b - a
        x0, x1 = (p.pos - 1.3 * g, p.pos + 1.3 * g) if p.vertical else (a - 0.3 * g, b + 0.3 * g)
        y0, y1 = (a - 0.3 * g, b + 0.3 * g) if p.vertical else (p.pos - 1.3 * g, p.pos + 1.3 * g)
        if any(x0 <= (c[0] + c[2]) / 2 <= x1 and y0 <= (c[1] + c[3]) / 2 <= y1 for c in lines.curves):
            return True
        return any(
            ("door" in s.layer)
            and x0 <= (s.pos if s.vertical else (s.a + s.b) / 2) <= x1
            and y0 <= ((s.a + s.b) / 2 if s.vertical else s.pos) <= y1
            for s in lines.strokes
        )

    groups: list[list[Piece]] = []
    for p in sorted(pieces, key=lambda p: (p.vertical, p.pos)):
        g = groups[-1] if groups else None
        if g and g[0].vertical == p.vertical and abs(p.pos - g[0].pos) <= 0.35 * max(p.t, g[0].t):
            g.append(p)
        else:
            groups.append([p])
    for g in groups:
        thick = max(g, key=lambda p: p.b - p.a).t
        # Lines much thinner than the wall they sit in are glass, not wall.
        row = sorted((p for p in g if p.t >= 0.7 * thick), key=lambda p: p.a)
        now: Piece | None = None
        found: list[tuple[str, float, float, str]] = []

        def close(p: Piece | None, found: list[tuple[str, float, float, str]]) -> None:
            if p is None or p.b - p.a < 2.0 * p.t:
                return
            walls.append(SeenWall(p1=point(p, p.a), p2=point(p, p.b), thickness=near(p.t), basis=p.basis))
            for kind, a, b, why in found:
                openings.append(
                    SeenOpening(
                        kind="door" if kind == "door" else "window",
                        at=point(p, (a + b) / 2),
                        width=near(b - a),
                        basis=why,
                    )
                )

        for p in row:
            inside = [("window", a, b, "lines drawn inside the wall") for a, b in p.glazed]
            if inside:  # several lines make one window
                inside = (
                    [("window", min(i[1] for i in inside), max(i[2] for i in inside), inside[0][3])]
                    if (
                        max(i[2] for i in inside) - min(i[1] for i in inside)
                        < 1.5 * max(i[2] - i[1] for i in inside)
                    )
                    else inside
                )
            if now is None:
                now, found = Piece(p.vertical, p.pos, p.a, p.b, p.t, p.basis), list(inside)
                continue
            gap = p.a - now.b
            join: tuple[str, str] | None = None
            if gap > 0 and not _touches(now, pieces, now.b, p.a) and gap * mm > 300:
                edge = now.pos in outline[now.vertical]
                if gap * mm <= OPENING_MM and glazed(now, now.b, p.a, 0.4):
                    join = ("window", "thin lines across a gap in the wall")
                elif gap * mm <= 1700 and swings(now, now.b, p.a):
                    join = ("door", "a gap in the wall with a door swing")
                elif gap * mm <= OPENING_MM and glazed(now, now.b, p.a, 0.6):
                    join = ("window", "lines across a gap in the wall; please check")
                elif gap * mm <= 1300:
                    join = ("door", "a gap in the wall; nothing else is drawn there")
                elif gap * mm <= OPENING_MM and edge:
                    join = ("window", "a wide gap in an outside wall; please check")
                if join is None:
                    close(now, found)
                    now, found = Piece(p.vertical, p.pos, p.a, p.b, p.t, p.basis), list(inside)
                    continue
                found.append((join[0], now.b, p.a, join[1]))
            found += inside
            now.b = max(now.b, p.b)
        close(now, found)
    walls = _largest_group(walls)
    held = [
        o
        for o in openings
        if any(
            min(w.p1[0], w.p2[0]) - w.thickness <= o.at[0] <= max(w.p1[0], w.p2[0]) + w.thickness
            and min(w.p1[1], w.p2[1]) - w.thickness <= o.at[1] <= max(w.p1[1], w.p2[1]) + w.thickness
            for w in walls
        )
    ]
    return walls, held


# -- printed sizes ----------------------------------------------------------------------------


def _candidates(t: TextItem, strokes: list[Stroke]) -> list[tuple[float, float, Stroke]]:
    """Stretches of a line beside this text that its number could be measuring."""
    size = t.w if t.upright else t.h
    along, across = (t.y, t.x) if t.upright else (t.x, t.y)
    out: list[tuple[float, float, Stroke]] = []
    for s in strokes:
        if (
            s.vertical != t.upright
            or abs(s.pos - across) > 2.6 * size
            or not s.a - size <= along <= s.b + size
        ):
            continue
        marks = sorted(
            {
                o.pos
                for o in strokes
                if o.vertical != s.vertical
                and s.a - size <= o.pos <= s.b + size
                and o.a - size <= s.pos <= o.b + size
            }
        )
        left = [m for m in marks if m < along][-3:]
        right = [m for m in marks if m > along][:3]
        out += [(a, b, s) for a in left for b in right]
        if not (left and right and left[0] - s.a <= size and s.b - right[-1] <= size):
            out.append((s.a, s.b, s))  # no end marks to go by; tick strokes can make this a little long
    return [c for c in out if c[1] - c[0] > 2 * size]


def find_scale(lines: Lines, known: float | None) -> tuple[Scale | None, list[Dimension]]:
    """The scale most printed sizes agree on. Two different printed sizes must agree before it is offered."""
    votes: list[tuple[float, int, TextItem, int, float, float, Stroke]] = []
    for n, t in enumerate(lines.texts):
        mm = words.length_mm(t.text)
        if mm is None:
            continue
        for a, b, s in _candidates(t, lines.strokes):
            votes.append((mm / (b - a), n, t, mm, a, b, s))
    best: list[tuple[float, int, TextItem, int, float, float, Stroke]] = []
    centres = [known] if known else sorted(v[0] for v in votes)
    for centre in centres:
        near = [v for v in votes if abs(v[0] / centre - 1) <= 0.015]
        if (len({v[1] for v in near}), len({v[3] for v in near})) > (
            len({v[1] for v in best}),
            len({v[3] for v in best}),
        ):
            best = near
    dims: list[Dimension] = []
    centre = known or (sorted(v[0] for v in best)[len(best) // 2] if best else 0)
    for n in sorted({v[1] for v in best}):
        ratio, _, t, mm, a, b, s = min((v for v in best if v[1] == n), key=lambda v: abs(v[0] / centre - 1))
        ends = ((s.pos, a), (s.pos, b)) if s.vertical else ((a, s.pos), (b, s.pos))
        dims.append(Dimension(text=t.text, mm=mm, p1=ends[0], p2=ends[1], confidence=t.confidence))
    if known:
        return None, dims
    if len({d.mm for d in dims}) < 2:
        return None, []
    total = sum(max(abs(d.p2[0] - d.p1[0]), abs(d.p2[1] - d.p1[1])) for d in dims)
    shown = ", ".join(d.text for d in dims[:4])
    return Scale(
        mm_per_unit=sum(d.mm for d in dims) / total,
        agree=len(dims),
        basis=f"{len(dims)} printed sizes agree ({shown})",
    ), dims
