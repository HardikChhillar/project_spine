"""How well does Takeoff read a drawing once its layers are gone? The layered reading of the same page is the answer key.

    .venv/bin/python tools/sheet_bench.py drawing.pdf [more.pdf]

Use drawings you may use. This compares two readings by Spine. It does not prove that the layered reading is right: only a person who measures the sheet can.
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import backend  # noqa: E402, F401
import pymupdf  # noqa: E402
from shapely.geometry import LineString, box  # noqa: E402
from shapely.ops import unary_union  # noqa: E402

from sheet_reader import read as reader  # noqa: E402


def one(job: tuple[str, int]) -> dict:
    path, page = job
    whole = reader.read(path, page, None)
    k = whole["scale"]["mm_per_point"]
    if not whole["layered"] or not k:
        return {"page": f"{Path(path).name[:12]} p{page + 1}", "skip": "no layers or no scale"}
    get = pymupdf.Page.get_drawings
    pymupdf.Page.get_drawings = lambda self, *a, **q: [{**d, "layer": None} for d in get(self, *a, **q)]
    try:
        bare = reader.read(path, page, None, k)
    finally:
        pymupdf.Page.get_drawings = get
    band = lambda w: LineString(w["points"]).buffer(max(w["thick"], 100) / k / 2, cap_style=2)  # noqa: E731
    length = lambda walls: sum(w["mm"] for w in walls) / 1000  # noqa: E731

    def share(a, b):  # how much of a's walls lie on b's
        area = unary_union([band(w) for w in b]) if b else box(0, 0, 0, 0)
        return sum(LineString(w["points"]).intersection(area).length for w in a) * k / 1000 / max(1e-9, length(a))

    def hits(a, b, n):  # openings or columns of a that stand on one of b
        at = lambda o: LineString(o["points"]).centroid if "points" in o else box(min(x for x, _ in o["poly"]), min(y for _, y in o["poly"]), max(x for x, _ in o["poly"]), max(y for _, y in o["poly"])).centroid  # noqa: E731
        near = [at(o) for o in b[n]]
        return sum(any(at(o).distance(p) * k < 300 for p in near) for o in a[n]), len(a[n])
    return {"page": f"p{page + 1}", "wall_m": [round(length(whole["walls"])), round(length(bare["walls"]))], "wall_found": share(whole["walls"], bare["walls"]), "wall_right": share(bare["walls"], whole["walls"]),
            **{f"{n}_{w}": hits(*(x, y), n) for n in ("openings", "columns") for w, x, y in (("found", whole, bare), ("right", bare, whole))}}


if __name__ == "__main__":
    jobs = [(p, n) for p in sys.argv[1:] for n in range(pymupdf.open(p).page_count)]
    with ProcessPoolExecutor(3) as pool:
        for r in pool.map(one, jobs):
            print(r["page"], r.get("skip") or f"walls {r['wall_m'][0]} m, without layers {r['wall_m'][1]} m, found {r['wall_found']:.0%}, right {r['wall_right']:.0%} | " + " | ".join(f"{n} found {r[n + '_found'][0]}/{r[n + '_found'][1]}, right {r[n + '_right'][0]}/{r[n + '_right'][1]}" for n in ("openings", "columns")))
