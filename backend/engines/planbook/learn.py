"""What a set of plans has in common, as plain numbers: room sizes and shapes, which rooms join, which get daylight, how far
they are from the front door, and what stands in them. No drawing or layout is kept.

    python -m planbook.learn <folder> <model.json>      trains on four plans in five and tests on the rest
"""
from __future__ import annotations

import json
import math
import random
import statistics as st
import sys
import uuid
from collections import Counter, defaultdict, deque
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from planbook import read
from spine_geometry import ops
from spine_geometry.build import TraceError
from spine_geometry.schema import Plan

VERSION = 1
HUBS = ("passage", "living", "living_kitchen")
# Labelled thing -> the item Spine draws.
ITEM = {"bed": "Double bed", "nightstand": "Bedside table", "wardrobe": "Wardrobe", "closet": "Wardrobe", "dressing table": "Dressing table", "sofa": "Sofa", "armchair": "Armchair", "coffee table": "Coffee table", "TV stand": "TV unit",
        "table": "Dining table", "workstation": "Desk", "fridge": "Fridge", "countertop": "Kitchen counter", "toilet": "WC", "sink": "Wash basin", "shower": "Shower", "bathtub": "Bathtub", "washing machine": "Washing machine", "bookcase": "Bookshelf"}


def facts(plan: Plan) -> dict:
    """One plan as rooms and the links between them. The same reading is used to learn, to test and to judge a new design."""
    rooms, ded = plan.rooms(), plan.settings.clear_deduction_mm.value
    at = {r.stable_id: i for i, r in enumerate(rooms)}
    out = []
    for r in rooms:
        shape = ops.room_shape(r)
        x0, y0, x1, y1 = shape.bounds
        out.append({"kind": r.props.room_kind, "area": ops.room_clear_area_mm2(r, ded) / 1e6, "long": max(x1 - x0, y1 - y0) / max(1, min(x1 - x0, y1 - y0)), "light": False, "outer": False, "steps": None, "rect": r.geometry.rect is not None})
    walls, doors, touch, start = {w.stable_id: w for w in plan.walls()}, set(), Counter(), None

    def beside(w, t):
        got = [ops.room_at(plan, *ops.point_on_wall(w, t, s * (w.geometry.thickness / 2 + 60))) for s in (1, -1)]
        return sorted({at[r.stable_id] for r in got if r})
    for w in walls.values():
        length = math.dist(w.geometry.p1, w.geometry.p2)
        for t in range(150, int(length), 300):
            n = beside(w, t)
            if len(n) == 2:
                touch[tuple(n)] += 300
            elif len(n) == 1 and w.props.wall_type == "exterior":
                out[n[0]]["outer"] = True
    for o in plan.windows():
        for i in beside(walls[o.geometry.wall_stable_id], o.geometry.offset):
            out[i]["light"] = True
    for o in plan.doors():
        n = beside(walls[o.geometry.wall_stable_id], o.geometry.offset)
        if len(n) == 2:
            doors.add(tuple(n))
        if o.props.door_kind == "main_entrance" and n:
            start = n[0]
    if start is not None:
        out[start]["steps"], line = 0, deque([start])
        while line:
            a = line.popleft()
            for d in doors:
                if a in d and out[b := d[0] if d[1] == a else d[1]]["steps"] is None:
                    out[b]["steps"] = out[a]["steps"] + 1
                    line.append(b)
    return {"rooms": out, "touch": {k: v for k, v in touch.items() if v >= 900}, "doors": doors, "total": sum(r["area"] for r in out)}


def pair(a: str, b: str) -> str:
    return "+".join(sorted((a, b)))


def _curve(xs: list[float], ys: list[float]) -> list[float]:
    """y = a + b x, and how far real values spread around it. The slope is held between 0 and 1.2."""
    mx, my = st.fmean(xs), st.fmean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    b = min(1.2, max(0.0, sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sxx + 1.0)))
    a = my - b * mx
    return [round(a, 4), round(b, 4), round(max(.12, math.sqrt(st.fmean([(y - a - b * x) ** 2 for x, y in zip(xs, ys)]))), 4)]


def train(plans: list[tuple[dict, list]]) -> dict:
    """`plans`: facts of each plan, and its furniture as (room kind, room size, item, long mm, short mm, gap to wall)."""
    area, shape, light, steps = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list)
    near, door = Counter(), Counter()
    has, count, size, wall = defaultdict(Counter), Counter(), defaultdict(list), defaultdict(list)
    for f, stuff in plans:
        for r in f["rooms"]:
            if r["area"] < .8:
                continue
            k = r["kind"]
            area[k].append((math.log(f["total"]), math.log(r["area"])))
            shape[k].append(math.log(r["long"]))
            light[k].append(r["light"])
            if r["steps"] is not None:
                steps[k].append(r["steps"])
        for a, b in f["touch"]:
            p = pair(f["rooms"][a]["kind"], f["rooms"][b]["kind"])
            near[p] += 1
            door[p] += (a, b) in f["doors"]
        for kind, items in stuff:
            count[kind] += 1
            for name in {i[0] for i in items}:
                has[kind][name] += 1
            for name, long, short, gap in items:
                size[name].append((long, short))
                wall[name].append(gap < 200)
    rooms = {k: {"area": _curve([x for x, _ in v], [y for _, y in v]), "long": [round(st.fmean(shape[k]), 4), round(max(.1, st.pstdev(shape[k])), 4)], "light": round(st.fmean(light[k]), 3),
                 "steps": round(st.fmean(steps[k]), 2) if steps[k] else 2, "seen": len(v)} for k, v in area.items() if len(v) >= 8}
    return {"version": VERSION, "plans": len(plans), "rooms": rooms, "doors": {p: [round((door[p] + 1) / (n + 2), 3), n] for p, n in near.items() if n >= 5},
            "items": {k: {n: round(c / count[k], 3) for n, c in v.most_common() if c / count[k] >= .1} for k, v in has.items() if count[k] >= 20},
            "sizes": {n: [round(st.median(x[0] for x in v) / 10) * 10, round(st.median(x[1] for x in v) / 10) * 10, round(st.fmean(wall[n]), 2)] for n, v in size.items() if len(v) >= 10}}


def door_share(m: dict, a: str, b: str) -> float:
    return m["doors"].get(pair(a, b), [.2, 0])[0]


def judge(m: dict, f: dict) -> float:
    """How usual a plan is, on average for each room. Higher is better; real plans mostly score between -1.5 and 0."""
    total, n = 0.0, 0
    for r in f["rooms"]:
        k = m["rooms"].get(r["kind"])
        if k is None or r["area"] < .8:
            continue
        a, b, s = k["area"]
        z, q = (math.log(r["area"]) - a - b * math.log(f["total"])) / s, (math.log(r["long"]) - k["long"][0]) / k["long"][1]
        p = min(.97, max(.03, k["light"]))
        total += -.5 * min(z * z, 16) - .3 * min(q * q, 16) + math.log(p if r["light"] else 1 - p) * .5
        total -= .3 * min(3, abs((r["steps"] if r["steps"] is not None else 6) - k["steps"]))
        n += 1
    for t in f["touch"]:
        p = min(.95, max(.03, door_share(m, *(f["rooms"][i]["kind"] for i in t))))
        total += .5 * math.log(p if t in f["doors"] else 1 - p)
    return total / max(1, n)


# ---------------------------------------------------------------- reading the folder
def furniture(s: read.Sheet) -> list[tuple[str, list]]:
    out = []
    for kind, (x0, y0, x1, y1) in s.rooms:
        kind, items = read.KIND.get(kind, kind), []
        for name, b in s.furniture:
            if (t := ITEM.get(name)) and x0 <= (b[0] + b[2]) / 2 <= x1 and y0 <= (b[1] + b[3]) / 2 <= y1:
                w, h = (b[2] - b[0]) * s.mm, (b[3] - b[1]) * s.mm
                items.append((t, max(w, h), min(w, h), max(0.0, min(b[0] - x0, b[1] - y0, x1 - b[2], y1 - b[3]) * s.mm)))
        out.append((kind, items))
    return out


def collect(folder: Path) -> dict[int, tuple[dict, list]]:
    with ProcessPoolExecutor(4) as pool:
        got = pool.map(_one, [(folder, n) for n in read.ids(folder)], chunksize=8)
        return {n: x for n, x in got if x is not None}


def _one(job: tuple[Path, int]) -> tuple[int, tuple[dict, list] | None]:
    folder, n = job
    s = read.load(folder, n, read.names(folder))
    try:
        plan, _ = read.to_plan(s, uuid.NAMESPACE_URL)
    except (TraceError, ValueError):
        return n, None
    return n, (facts(plan), furniture(s))


def shuffled(f: dict, rng: random.Random) -> dict:
    """The same rooms with their uses mixed up: a plan nobody would draw."""
    kinds = [r["kind"] for r in f["rooms"]]
    for _ in range(20):
        new = kinds[:]
        rng.shuffle(new)
        if new != kinds:
            break
    return {**f, "rooms": [{**r, "kind": k} for r, k in zip(f["rooms"], new)]}


def test(m: dict, plans: list[tuple[dict, list]]) -> dict:
    """On plans the model has not seen: does it tell a real plan from a mixed-up one, and how well does it guess room sizes?"""
    rng, wins, tries, err, flat = random.Random(7), 0, 0, [], []
    mean = {k: math.exp(v["area"][0] + v["area"][1] * math.log(70)) for k, v in m["rooms"].items()}
    for f, _ in plans:
        if len({r["kind"] for r in f["rooms"]}) >= 3:
            for _ in range(5):
                wins += judge(m, f) > judge(m, shuffled(f, rng))
                tries += 1
        for r in f["rooms"]:
            if r["kind"] in m["rooms"] and r["area"] >= .8:
                a, b, _ = m["rooms"][r["kind"]]["area"]
                err.append(abs(math.exp(a + b * math.log(f["total"])) - r["area"]) / r["area"])
                flat.append(abs(mean[r["kind"]] - r["area"]) / r["area"])
    return {"plans": len(plans), "real_beats_mixed_up": round(wins / max(1, tries), 3), "tries": tries, "room_size_error": round(st.median(err), 3), "room_size_error_one_size_for_all": round(st.median(flat), 3), "score_of_real_plans": round(st.median(judge(m, f) for f, _ in plans), 2)}


def main(folder: Path, target: Path) -> dict:
    got = collect(folder)
    order = sorted(got)
    random.Random(2026).shuffle(order)
    hidden = sorted(order[:100])
    known = [i for i in got if i not in set(hidden)]
    m = train([got[i] for i in known])
    m["test"], m["hidden"] = test(m, [got[i] for i in hidden]), hidden
    m["source"] = "AntPlan (Rodionov, Cvejic, Birsak, Femiani, Wonka), annotations CC BY-NC 4.0. Non-commercial use only."
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(m, indent=1, ensure_ascii=False))
    return m


if __name__ == "__main__":
    got = main(Path(sys.argv[1]), Path(sys.argv[2]))
    print(json.dumps({k: got[k] for k in ("plans", "test", "rooms", "doors")}, indent=None))
