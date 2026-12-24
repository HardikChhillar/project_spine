"""ResPlan (17,000 South Asian home plans, CC BY 4.0) as the facts that `learn.py` counts. Only counted numbers are kept, never a plan.

    python -m planbook.resplan data/training/resplan data/planbook/model.json      trains on the authors' training plans, tests on their test plans

What the data does not say, and how it is worked out here:
- Metres: the plan's area in sq m against its outline on the drawing. Doors then come out at about 0.9 m.
- Passage: a part of the living space narrower than 1.6 m. The data has one label for both.
- Open kitchen: a kitchen that meets the living space with no wall for 1.2 m or more.
- Furniture is not in the data, so Spine places its own usual things.
"""
from __future__ import annotations

import json
import math
import pickle
import random
import sys
import zipfile
from collections import deque
from pathlib import Path

from planbook import learn

NARROW, SOURCE = 1.6, "ResPlan (Abouagour and Garyfallidis, arXiv 2508.14006), CC BY 4.0"
SAFE = {("shapely.io", "from_wkb"), ("numpy._core.multiarray", "scalar"), ("numpy", "dtype")}


class _Plain(pickle.Unpickler):
    """A pickle can run code when it is opened. This one may only build shapes and numbers."""

    def find_class(self, module, name):
        if (module, name) in SAFE:
            return super().find_class(module, name)
        raise pickle.UnpicklingError(f"The file asks for {module}.{name}, which is not allowed")


def load(folder: Path) -> tuple[list[dict], dict[str, set[int]]]:
    with zipfile.ZipFile(folder / "ResPlan.zip") as z, z.open("ResPlan.pkl") as f:
        plans = _Plain(f).load()
    return plans, {k: set(v) for k, v in json.loads((folder / "split.json").read_text()).items() if isinstance(v, list)}


def _parts(shape, least: float = 0) -> list:
    return [] if shape is None else [g for g in getattr(shape, "geoms", [shape]) if g.geom_type == "Polygon" and g.area > least]


def facts(p: dict) -> dict | None:
    """The same facts as learn.facts, in metres. None when the plan is not a usable home."""
    if not p.get("area") or not p["land"].area or not _parts(p.get("living")) or not _parts(p.get("bedroom")) or not _parts(p.get("front_door")):
        return None
    k = math.sqrt(float(p["area"]) / p["land"].area)  # metres for one unit of the drawing
    gap = max(.12, min(.4, float(p["wall_depth"]) * k)) / k
    rooms = [(kind, g) for key, kind in (("bedroom", "bedroom"), ("bathroom", "bathroom"), ("kitchen", "kitchen"), ("storage", "store")) for g in _parts(p.get(key), .8 / k / k)]
    for g in _parts(p["living"], .8 / k / k):
        half = NARROW / k / 2
        core = g.buffer(-half, join_style=2).buffer(half * 1.02, join_style=2).intersection(g)
        thin = [t for t in _parts(g.difference(core), 1.5 / k / k)] if core.area * k * k > 6 else []
        rest = g
        for t in thin:
            rest = rest.difference(t)
            rooms.append(("passage", t))
        rooms += [("living", r) for r in _parts(rest, 1.5 / k / k)]
    # an open kitchen and the living space are one room
    for i, (kind, g) in enumerate(rooms):
        if kind == "kitchen":
            for j, (other, l) in enumerate(rooms):
                if other == "living" and g.distance(l) * k < .03 and g.buffer(.04 / k).intersection(l.boundary).length * k > 1.2:
                    rooms[j] = ("living_kitchen", l.union(g))
                    rooms[i] = ("gone", g)
                    break
    rooms = [r for r in rooms if r[0] != "gone"]
    if len(rooms) < 3 or len(rooms) > 16:
        return None
    glass, wide = _parts(p.get("window")), [g.buffer(gap * 1.15, join_style=2) for _, g in rooms]
    out = []
    for (kind, g), big in zip(rooms, wide):
        x0, y0, x1, y1 = g.bounds
        out.append({"kind": kind, "area": g.area * k * k, "long": max(x1 - x0, y1 - y0) / max(1e-6, min(x1 - x0, y1 - y0)), "light": any(big.intersects(w) and big.intersection(w).area > .2 * w.area for w in glass), "outer": False, "steps": None, "rect": g.area > .97 * (x1 - x0) * (y1 - y0)})
    touch, links = {}, set()
    for i in range(len(rooms)):
        for j in range(i):
            if wide[i].intersects(rooms[j][1]) and (run := wide[i].intersection(rooms[j][1].boundary).length * k) >= .9:
                touch[(j, i)] = run * 1000
                if {out[i]["kind"], out[j]["kind"]} <= {"living", "living_kitchen", "passage"} and rooms[i][1].distance(rooms[j][1]) * k < .03:
                    links.add((j, i))
    for d in _parts(p.get("door")):
        near = sorted(((d.buffer(gap * .6, join_style=2).intersection(g).area, i) for i, (_, g) in enumerate(rooms)), reverse=True)[:2]
        if len(near) == 2 and near[1][0] > 0:
            links.add(tuple(sorted((near[0][1], near[1][1]))))
    front = p["front_door"]
    start = min(range(len(rooms)), key=lambda i: (rooms[i][1].distance(front), out[i]["kind"] not in learn.HUBS))
    out[start]["steps"], line = 0, deque([start])
    while line:
        a = line.popleft()
        for d in links:
            if a in d and out[b := d[0] if d[1] == a else d[1]]["steps"] is None:
                out[b]["steps"] = out[a]["steps"] + 1
                line.append(b)
    if sum(r["steps"] is None for r in out) > 1:  # the doors were not read well enough
        return None
    return {"rooms": out, "touch": touch, "doors": links, "total": sum(r["area"] for r in out)}


def _mark(f: dict) -> tuple:
    """Two plans with the same rooms of the same size are copies."""
    return tuple(sorted((r["kind"], round(r["area"], 1)) for r in f["rooms"]))


def habits(plans: list[dict]) -> dict:
    """How often homes with a given number of baths have one that opens only to a bedroom, and still keep one for everybody."""
    n: dict[int, list[int]] = {}
    for f in plans:
        kind = [r["kind"] for r in f["rooms"]]
        own = shared = 0
        for i, k in enumerate(kind):
            if k == "bathroom":
                to = {kind[a if b == i else b] for a, b in f["doors"] if i in (a, b)}
                own += to == {"bedroom"}
                shared += bool(to & set(learn.HUBS))
        c = n.setdefault(kind.count("bathroom"), [0, 0, 0])
        c[0] += 1
        c[1] += own > 0
        c[2] += own > 0 and shared > 0
    return {str(k): {"homes": v[0], "attached": round(v[1] / v[0], 3), "attached_and_common": round(v[2] / v[0], 3)} for k, v in sorted(n.items()) if k and v[0] >= 50}


def main(folder: Path, target: Path) -> dict:
    plans, split = load(folder)
    known, hidden, seen = [], [], set()
    for p in sorted(plans, key=lambda p: int(p["id"]) in split["train"]):  # the test plans first, so that no copy of one is learned from
        n = int(p["id"])
        if not (n in split["test"] or n in split["train"]) or (f := facts(p)) is None or (m := _mark(f)) in seen:
            continue
        seen.add(m)
        (hidden if n in split["test"] else known).append(f)
    m = learn.train([(f, []) for f in known])
    random.Random(2026).shuffle(hidden)
    m |= {"test": learn.test(m, [(f, []) for f in hidden]), "baths": habits(known), "source": SOURCE, "area_from": "outline and stated area"}
    target.write_text(json.dumps(m, indent=1, ensure_ascii=False))
    return m


if __name__ == "__main__":
    got = main(Path(sys.argv[1]), Path(sys.argv[2]))
    print(json.dumps({k: got[k] for k in ("plans", "test", "rooms", "doors", "baths")}))
