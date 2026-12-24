"""New layouts from what was learned. Cuts the flat into rooms again and again, keeps what looks most like a real home, then
draws it as a proper plan. The rule check judges the result separately."""
from __future__ import annotations

import json
import math
import os
import random
import uuid
from functools import lru_cache
from pathlib import Path

from shapely.geometry import box

from planbook import learn, shape
from spine_agents.layout import default_settings
from spine_geometry import change, ops
from spine_geometry.build import Trace, TracedRoom, build_plan, skeleton
from spine_geometry.schema import Furniture, FurnitureGeometry, FurnitureProps, Plan

FILE = Path(__file__).resolve().parents[3] / "data" / "planbook" / "model.json"
EXT, PART, HEIGHT = shape.EXT, shape.PART, 2750
# Least side, centre line to centre line, and least floor (sq m). DESIGN DEFAULTS an architect can change.
LEAST = {"bedroom": (2900, 9.5), "living": (3200, 12), "living_kitchen": (3300, 18), "kitchen": (2150, 5.5), "bathroom": (1500, 3.2), "passage": (1150, 2), "store": (1300, 2)}
NAME = {"living": "Living room", "living_kitchen": "Living and kitchen", "kitchen": "Kitchen", "bedroom": "Bedroom", "bathroom": "Bathroom", "passage": "Passage", "store": "Store"}
SHY = shape.SHY


@lru_cache(maxsize=1)
def model() -> dict | None:
    """None when the file is not there or SPINE_PLANBOOK=off."""
    if os.environ.get("SPINE_PLANBOOK", "").lower() == "off" or not FILE.is_file():
        return None
    m = json.loads(FILE.read_text())
    return m if m.get("version") == learn.VERSION else None


# ---------------------------------------------------------------- a cutting tree: a room number, or [upright?, share, one side, other side]
def _tree(ids: list[int], rng: random.Random):
    if len(ids) == 1:
        return ids[0]
    k = rng.randint(1, len(ids) - 1)
    return [rng.random() < .5, 1.0, _tree(ids[:k], rng), _tree(ids[k:], rng)]


def _cuts(t, out: list) -> list:
    if not isinstance(t, int):
        out.append(t)
        _cuts(t[2], out)
        _cuts(t[3], out)
    return out


def _copy(t):
    return t if isinstance(t, int) else [t[0], t[1], _copy(t[2]), _copy(t[3])]


def _weight(t, want: list[float]) -> float:
    return want[t] if isinstance(t, int) else _weight(t[2], want) + _weight(t[3], want)


def _place(t, r: tuple, want: list[float], out: list) -> None:
    if isinstance(t, int):
        out[t] = r
        return
    a = _weight(t[2], want) * t[1]
    f = a / (a + _weight(t[3], want))
    x0, y0, x1, y1 = r
    if t[0]:
        c = round((x0 + (x1 - x0) * f) / 50) * 50
        _place(t[2], (x0, y0, c, y1), want, out)
        _place(t[3], (c, y0, x1, y1), want, out)
    else:
        c = round((y0 + (y1 - y0) * f) / 50) * 50
        _place(t[2], (x0, y0, x1, c), want, out)
        _place(t[3], (x0, c, x1, y1), want, out)


def _swap(t, a: int, b: int):
    if isinstance(t, int):
        return b if t == a else a if t == b else t
    t[2], t[3] = _swap(t[2], a, b), _swap(t[3], a, b)
    return t


def cost(m: dict, kinds: list[str], rects: list[tuple], w: int, d: int) -> float:
    """Low is good. What a home cannot do without weighs far more than what is merely usual."""
    n, bad, soft = len(kinds), 0.0, 0.0
    lt = math.log(w * d / 1e6 * .9)
    outer = []
    for k, (x0, y0, x1, y1) in zip(kinds, rects):
        a, b = x1 - x0, y1 - y0
        side, area = min(a, b), a * b / 1e6
        least, floor = LEAST[k]
        if side < least:
            bad += 1 + (least - side) / 300
        if area < floor:
            bad += 1 + (floor - area) / 2
        if side <= 0:
            return 1e6
        c0, c1, s = m["rooms"][k]["area"]
        mean, spread = m["rooms"][k]["long"]
        z, q = (math.log(area) - c0 - c1 * lt) / s, (math.log(max(a, b) / side) - mean) / spread
        soft += .5 * min(z * z, 16) + .3 * min(q * q, 16)
        out = max(b if x0 == 0 else 0, b if x1 == w else 0, a if y0 == 0 else 0, a if y1 == d else 0)
        run = (b if x0 == 0 else 0) + (b if x1 == w else 0) + (a if y0 == 0 else 0) + (a if y1 == d else 0)
        outer.append(out)
        if k == "bathroom":
            bad += 1.5 if out < 1100 else 0
        elif k in shape.LIGHT:
            need = max(1200, area * 1e6 / 12000) + 500
            bad += 1.5 + (need - run) / 2000 if run < need else 0
    links = {}
    for i in range(n):
        a0, b0, a1, b1 = rects[i]
        for j in range(i):
            c0, d0, c1, d1 = rects[j]
            if a1 == c0 or c1 == a0:
                s = min(b1, d1) - max(b0, d0)
            elif b1 == d0 or d1 == b0:
                s = min(a1, c1) - max(a0, c0)
            else:
                continue
            if s >= 1150:
                links[i, j] = learn.door_share(m, kinds[i], kinds[j])
    # Walk in from the front door, always through the most usual door next, never on through a bedroom or bathroom.
    # The exception: with two or more baths, a bedroom may have its own, as long as one bath is left for everybody.
    starts = [i for i in range(n) if kinds[i] in learn.HUBS and outer[i] >= 1300]
    if not starts:
        return 100 * (bad + n) + soft
    start = min(starts, key=lambda i: kinds[i] != "passage")
    steps, used, own, spare = {start: 0}, [0] * n, set(), kinds.count("bathroom") - 1
    while len(steps) < n:
        best = None
        for (i, j), p in links.items():
            if (i in steps) != (j in steps):
                a, b = (i, j) if i in steps else (j, i)
                suite = kinds[a] == "bedroom" and kinds[b] == "bathroom" and a not in own and len(own) < spare
                if (kinds[a] in SHY and not suite) or kinds[a] == "kitchen":
                    continue
                worth = p - .15 * steps[a]
                if best is None or worth > best[0]:
                    best = worth, a, b, p
        if best is None:
            bad += 2 * (n - len(steps))
            break
        steps[best[2]] = steps[best[1]] + 1
        if kinds[best[1]] == "bedroom":
            own.add(best[1])
        used[best[1]] += 1
        used[best[2]] += 1
        soft -= math.log(max(.05, best[3]))
    soft += 2.5 * (spare > 0 and not own)  # DESIGN DEFAULT: most homes with two baths have an attached one (model.json, baths)
    for i, s in steps.items():
        soft += .3 * min(3, abs(s - m["rooms"][kinds[i]]["steps"]))
    soft += sum(4 for i in range(n) if kinds[i] == "passage" and used[i] < 2 and i != start)  # a passage to nowhere
    # Bathrooms beside each other or beside the kitchen share pipes.
    wet = [i for i in range(n) if kinds[i] in ("bathroom", "kitchen", "living_kitchen")]
    soft += .4 * sum(not any((max(i, j), min(i, j)) in links for j in wet if j != i) for i in wet if len(wet) > 1)
    return 100 * bad + soft


def programs(bhk: int, baths: int, kitchen: str) -> list[list[str]]:
    base = (["living_kitchen"] if kitchen == "open" else ["living", "kitchen"]) + ["bedroom"] * bhk + ["bathroom"] * baths
    return [[*base, "passage"], [*base, "passage", "store"]] + ([base] if bhk == 1 else [])


def search(m: dict, kinds: list[str], w: int, d: int, seed: int, rounds: int = 4000) -> tuple[float, list[tuple]]:
    rng, n = random.Random(seed), len(kinds)
    total = w * d / 1e6
    want = [math.exp(m["rooms"][k]["area"][0] + m["rooms"][k]["area"][1] * math.log(total * .9)) for k in kinds]
    ids = list(range(n))
    rng.shuffle(ids)
    tree, rects = _tree(ids, rng), [()] * n
    _place(tree, (0, 0, w, d), want, rects)
    now = cost(m, kinds, rects, w, d)
    best = now, list(rects)
    for i in range(rounds):
        heat = 60 * (1 - i / rounds) ** 3 + .15
        new, cuts = _copy(tree), []
        _cuts(new, cuts)
        c, r = rng.choice(cuts), rng.random()
        if r < .45:
            c[1] = min(6, max(.16, c[1] * math.exp(rng.gauss(0, .3))))
        elif r < .62:
            a, b = rng.sample(ids, 2)
            new = _swap(new, a, b)
        elif r < .74:
            c[0] = not c[0]
        elif r < .84:
            c[2], c[3], c[1] = c[3], c[2], 1 / c[1]
        elif r < .97 and not isinstance(c[2], int):  # (a|b)|c becomes a|(b|c)
            a, b, e = c[2][2], c[2][3], c[3]
            c[2], c[3] = a, [rng.random() < .5, 1.0, b, e]
        elif not isinstance(c[3], int):
            a, b, e = c[2], c[3][2], c[3][3]
            c[2], c[3] = [rng.random() < .5, 1.0, a, b], e
        rects = [()] * n
        _place(new, (0, 0, w, d), want, rects)
        got = cost(m, kinds, rects, w, d)
        if got <= now or rng.random() < math.exp((now - got) / heat):
            tree, now = new, got
            if got < best[0]:
                best = got, list(rects)
    return best


# ---------------------------------------------------------------- rectangles to a plan
def draw(m: dict, ns: uuid.UUID, kinds: list[str], rects: list[tuple], brief: str) -> Plan:
    half = EXT // 2
    rects = [tuple(v + half for v in r) for r in rects]
    walls = shape.walls(rects)
    sk = skeleton(walls)
    order = [max(range(len(rects)), key=lambda i: s.intersection(box(*rects[i])).area) for s in sk.rooms]
    if sorted(order) != list(range(len(rects))):
        raise ValueError("The rooms did not close")
    kind = [kinds[i] for i in order]
    openings: list = []
    door = shape.front_door(sk, ["entry" if k == "passage" else k for k in kind], openings)
    start = shape.where(sk, _step_in(sk, door.at)) if door else None
    if start is None or kind[start] not in learn.HUBS:
        raise ValueError("There is no good place for the front door")
    openings.append(door)
    shape.connect(sk, kind, openings, start, lambda a, b: learn.door_share(m, a, b) - (.5 if a == "kitchen" else 0), kind.count("bathroom") - 1)
    shape.light(sk, kind, openings)
    seen: dict[str, int] = {}
    rooms = []
    for i in sorted(range(len(kind)), key=lambda i: -sk.rooms[i].area):
        k = kind[i]
        seen[k] = seen.get(k, 0) + 1
        c = sk.rooms[i].representative_point()
        rooms.append(TracedRoom(at=(round(c.x), round(c.y)), name=NAME[k] + (f" {seen[k]}" if kind.count(k) > 1 else ""), room_kind=k))
    trace = Trace(walls=walls, openings=openings, rooms=rooms, wall_height=HEIGHT, door_height=2100, window_sill=900, window_height=1200)
    plan = build_plan(ns, "planbook", trace, default_settings(), {"layout": "learned", "brief": brief[:1000], "learned_from": m["source"]})
    furnish(m, ns, plan)
    return plan


def _step_in(sk, at) -> tuple[float, float]:
    return next(((at[0] + dx, at[1] + dy) for dx, dy in ((200, 0), (-200, 0), (0, 200), (0, -200)) if shape.where(sk, (at[0] + dx, at[1] + dy)) is not None), at)


USUAL = {"bedroom": {"Bedside table": .6}, "living": {"Coffee table": .6}, "living_kitchen": {"Fridge": .9}}  # DESIGN DEFAULT
NEED = {"bedroom": ("Double bed", "Wardrobe"), "bathroom": ("WC", "Wash basin", "Shower"), "kitchen": ("Kitchen counter", "Fridge"), "living_kitchen": ("Kitchen counter", "Sofa", "Dining table", "TV unit"), "living": ("Sofa", "TV unit", "Dining table")}


def furnish(m: dict, ns: uuid.UUID, plan: Plan) -> None:
    """The usual things of each room, backs to a wall, clear of doors. What does not fit is left out."""
    hosts = {w.stable_id: w for w in plan.walls()}
    swings = [box(*box_.bounds) for d in plan.doors() for box_ in [_swing(hosts[d.geometry.wall_stable_id], d)]]
    glass = [ops.opening_rect(hosts[w.geometry.wall_stable_id], w).buffer(80) for w in plan.windows()]
    solid = [ops.wall_polygon(w) for w in plan.walls()]
    for r in plan.rooms():
        if r.geometry.rect is None:
            continue
        usual = [i for i, p in USUAL.get(r.props.room_kind, {}).items() if p >= .5 and i in change.FURNITURE and not (r.props.room_kind == "kitchen" and i in ("Wash basin", "Dining table")) and not (r.props.room_kind == "bedroom" and i == "Dining table")]
        x0, y0, x1, y1 = r.geometry.rect
        near = [s for s in solid if s.distance(box(x0, y0, x1, y1)) < 1]
        put: list = []
        for name in dict.fromkeys([*NEED.get(r.props.room_kind, ()), *usual]):
            w, d, tall = change.FURNITURE[name]
            spot = _spot((x0, y0, x1, y1), w, d, near, [*swings, *(glass if tall > 1200 else []), *put], put, name)
            if spot is None:
                continue
            put.append(box(*spot))
            plan.elements.append(Furniture(stable_id=uuid.uuid5(ns, f"planbook:furniture:{r.stable_id}:{name}"), geometry=FurnitureGeometry(rect=spot),
                                           props=FurnitureProps(name=name, furniture_kind="fixture" if name in change.FIXTURES else "furniture", height=tall)))


def _swing(host, door):
    s = ops.door_swing(host, door)
    from shapely.geometry import MultiPoint
    return MultiPoint([s.hinge, s.closed_end, s.open_end, *s.arc])


def _spot(room: tuple, w: int, d: int, walls: list, taken: list, put: list, name: str) -> tuple | None:
    x0, y0, x1, y1 = room
    best = None
    inset = [next((g for g in (60, 118, 125, 240, 305) if not any(s.intersects(box(*e(g))) for s in walls)), 125) for e in (
        lambda g: (x0 + g, (y0 + y1) / 2 - 50, x0 + g + 5, (y0 + y1) / 2 + 50), lambda g: (x1 - g - 5, (y0 + y1) / 2 - 50, x1 - g, (y0 + y1) / 2 + 50),
        lambda g: ((x0 + x1) / 2 - 50, y0 + g, (x0 + x1) / 2 + 50, y0 + g + 5), lambda g: ((x0 + x1) / 2 - 50, y1 - g - 5, (x0 + x1) / 2 + 50, y1 - g))]
    a0, a1, b0, b1 = x0 + inset[0], x1 - inset[1], y0 + inset[2], y1 - inset[3]
    for along, lo, hi in (("x", a0, a1), ("y", b0, b1)):
        for t in range(math.ceil(lo), int(hi) - w + 1, 100):
            for far in (False, True):
                if along == "x":
                    r = (t, round(b1 - d) if far else math.ceil(b0), t + w, int(b1) if far else math.ceil(b0) + d)
                else:
                    r = (round(a1 - d) if far else math.ceil(a0), t, int(a1) if far else math.ceil(a0) + d, t + w)
                if r[0] < a0 - 1 or r[2] > a1 + 1 or r[1] < b0 - 1 or r[3] > b1 + 1 or r[0] >= r[2] or r[1] >= r[3]:
                    continue
                me = box(*r)
                if any(me.intersects(q) for q in taken) or any(me.intersection(s).area > 1 for s in walls):
                    continue
                front = box(*(r[0], r[1] - 600, r[2], r[3] + 600)) if along == "x" else box(r[0] - 600, r[1], r[2] + 600, r[3])
                crowd = sum(front.intersection(q).area for q in put) / 1e6
                corner = min(t - lo, hi - w - t) / 1000
                worth = crowd * 3 + (abs(t + w / 2 - (lo + hi) / 2) / 1000 if name in ("Double bed", "Sofa", "TV unit") else corner)
                if best is None or worth < best[0]:
                    best = worth, r
    return best[1] if best else None


@lru_cache(maxsize=64)
def _found(bhk: int, baths: int, kitchen: str, w: int, d: int) -> tuple:
    m = model()
    tries = []
    for p, kinds in enumerate(programs(bhk, baths, kitchen)):
        for seed in range(8 if p == 0 else 3):
            c, rects = search(m, kinds, w - EXT, d - EXT, seed * 31 + p)
            if c < 100:  # nothing a home cannot do without is missing
                tries.append((c / len(kinds), tuple(kinds), tuple(rects)))
    return tuple(sorted(tries))


def layouts(ns: uuid.UUID, bhk: int, baths: int, kitchen: str, w: int, d: int, brief: str = "", most: int = 2) -> list[tuple[Plan, float]]:
    """The best learned layouts that are clearly different from each other. An empty list when none works."""
    m, out, kept = model(), [], []
    if m is None:
        return []
    for score, kinds, rects in _found(bhk, baths, kitchen, w, d):
        same = lambda o: sum(box(*a).intersection(box(*b)).area for ka, a in zip(kinds, rects) for kb, b in zip(*o) if ka == kb) / (w * d) > .8  # noqa: E731, B023
        if any(same(o) for o in kept):
            continue
        try:
            plan = draw(m, uuid.uuid5(ns, f"learned{len(out)}"), list(kinds), list(rects), brief)
        except ValueError:  # includes TraceError and pydantic's error
            continue
        kept.append((kinds, rects))
        out.append((plan, score))
        if len(out) == most:
            break
    return out
