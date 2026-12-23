"""Pick ten flats (1, 2 and 3 BHK) from ResPlan's TEST split and save them as plain JSON.

    python tools/resplan_samples.py ResPlan.zip split.json

ResPlan is a Python pickle, and a pickle can run code when opened. The loader below allows only shapes and numbers.
"""
import json
import math
import pickle
import sys
import zipfile
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "data" / "samples" / "plans"
ALLOWED = {("shapely.io", "from_wkb"), ("numpy", "dtype"), ("numpy._core.multiarray", "scalar"), ("numpy.core.multiarray", "scalar")}


class Safe(pickle.Unpickler):
    def find_class(self, module, name):
        if (module, name) not in ALLOWED:
            raise pickle.UnpicklingError(f"refused {module}.{name}")
        return super().find_class(module, name)


def parts(shape):
    return [g for g in getattr(shape, "geoms", [shape]) if g.geom_type == "Polygon" and not g.is_empty]


def main(source, split):
    with zipfile.ZipFile(source).open("ResPlan.pkl") as f:
        plans = {p["id"]: p for p in Safe(f).load()}
    chosen, want = [], {1: 3, 2: 4, 3: 3}
    for pid in sorted(json.loads(Path(split).read_text())["test"]):
        p = plans.get(pid)
        if p is None:
            continue
        beds, baths = parts(p["bedroom"]), parts(p["bathroom"])
        n, area = len(beds), float(p["net_area"])
        x0, y0, x1, y1 = p["inner"].bounds
        m = math.sqrt(area / p["inner"].area)  # metres in one drawing unit
        straight = all(abs(a[0] - b[0]) < .6 or abs(a[1] - b[1]) < .6 for g in parts(p["wall"]) for a, b in zip(g.exterior.coords, g.exterior.coords[1:]))
        size_ok = {1: (28, 60), 2: (45, 90), 3: (65, 130)}.get(n, (0, 0))
        if not want.get(n) or not baths or p["kitchen"].is_empty or p["living"].is_empty or p["front_door"].is_empty or not straight or not size_ok[0] <= area <= size_ok[1] or max(x1 - x0, y1 - y0) * m > 16:
            continue
        want[n] -= 1
        ring = lambda g: [[round((x - x0) * m, 3), round((y - y0) * m, 3)] for x, y in g.exterior.coords[:-1]]  # noqa: E731
        names = ("bedroom", "bathroom", "kitchen", "living", "balcony", "wall", "door", "window", "front_door")
        OUT.joinpath(f"resplan-{pid}.json").write_text(json.dumps({"id": pid, "bhk": n, "net_area_sqm": round(area, 2), "units": "m", "source": "ResPlan (CC BY 4.0), test split, https://github.com/m-agour/ResPlan",
                                                                 **{k: [{"outer": ring(g), "holes": [[[round((x - x0) * m, 3), round((y - y0) * m, 3)] for x, y in h.coords[:-1]] for h in g.interiors]} for g in (parts(p[k]) if k in p else [])] for k in names}}))
        chosen.append((pid, n, round(area, 1)))
        if not any(want.values()):
            break
    print(chosen)


if __name__ == "__main__":
    main(*sys.argv[1:3])
