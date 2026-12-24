"""Scores the learned layouts on a fixed list of made-up briefs. Run it before and after any change to the designer.

    .venv/bin/python tools/design_bench.py [model.json]

It counts what can be counted: did a layout come out, can every room be reached, does it pass the loaded room rules, is there an
attached bath next to a common one. It does not say whether an architect would like the plan.
"""
from __future__ import annotations

import json
import sys
import time
import uuid
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import backend  # noqa: E402, F401

# bhk, baths, kitchen, width, depth in mm. Common Indian plot and flat sizes, some of them hard.
BRIEFS = [(b, t, k, w, d) for b, t, w, d in (
    (1, 1, 6096, 7620), (1, 1, 5500, 9000), (1, 1, 7000, 8000), (1, 2, 7620, 9144), (2, 1, 7620, 9144), (2, 1, 6096, 12192), (2, 2, 7620, 10668), (2, 2, 9144, 9144), (2, 2, 9144, 12192), (2, 2, 6500, 15000),
    (2, 2, 6096, 15240), (3, 2, 9144, 12192), (3, 2, 12192, 9754), (3, 2, 7620, 15240), (3, 3, 9144, 15240), (3, 3, 12192, 12192), (3, 3, 10668, 13716), (4, 3, 12192, 15240), (4, 4, 12192, 15240), (4, 3, 10668, 15240)) for k in ("separate", "open")]


def one(job) -> dict:
    model, (bhk, baths, kitchen, w, d) = job
    from planbook import learn, make
    make.FILE = Path(model)
    make.model.cache_clear()
    from backend.modules import design
    from spine_geometry import ops
    from spine_rules.engine import run_rules
    t = time.time()
    got = make.layouts(uuid.NAMESPACE_URL, bhk, baths, kitchen, w, d)
    out = {"brief": f"{bhk} BHK, {baths} bath, {kitchen} kitchen, {w} x {d}", "layouts": len(got), "seconds": time.time() - t, "whole": 0, "clean": 0, "suite": 0}
    for p, _ in got:
        f = learn.facts(p)
        kind = [r["kind"] for r in f["rooms"]]
        to = [{kind[a if b == i else b] for a, b in f["doors"] if i in (a, b)} for i, k in enumerate(kind) if k == "bathroom"]
        out["whole"] += len(ops.reachable_rooms(p)) == len(p.rooms())
        out["clean"] += not any(i.severity == "error" for i in run_rules(p, design.load_named("in-mh-2020"))[0])
        out["suite"] += any(x == {"bedroom"} for x in to) and any(x & set(learn.HUBS) for x in to)
    return out


if __name__ == "__main__":
    model = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[1] / "data" / "planbook" / "model.json")
    with ProcessPoolExecutor(4) as pool:
        rows = list(pool.map(one, [(model, b) for b in BRIEFS]))
    n, two = sum(r["layouts"] for r in rows), [r for r, b in zip(rows, BRIEFS) if b[1] > 1]
    print(json.dumps({"briefs": len(rows), "with_a_layout": sum(r["layouts"] > 0 for r in rows), "layouts": n, "every_room_reached": sum(r["whole"] for r in rows), "pass_room_rules": sum(r["clean"] for r in rows),
                      "attached_and_common_bath": f"{sum(r['suite'] for r in two)} of {sum(r['layouts'] for r in two)}", "seconds_each": round(sum(r["seconds"] for r in rows) / len(rows), 1), "none_for": [r["brief"] for r in rows if not r["layouts"]]}, indent=1))
