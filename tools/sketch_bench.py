"""How well does the sketch reader work? Ten real flats are redrawn as sketches in three styles, read, and compared with the truth.

    python tools/sketch_bench.py [folder for the pictures] [text reader program] [folder of plans]

These sketches are SYNTHETIC: real layouts (ResPlan), computer-made pen lines. Real hand sketches will usually be harder.
Scale is given, because in the app a person sets one known length.
"""
import concurrent.futures as cf
import io
import json
import math
import random
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend" / "engines")]
from PIL import Image, ImageDraw, ImageFilter, ImageFont  # noqa: E402
from shapely.geometry import LineString, Polygon  # noqa: E402
from shapely.ops import unary_union  # noqa: E402

from spine_agents.reader import read_plan  # noqa: E402
from spine_geometry.build import TracedWall, skeleton  # noqa: E402

PX, PAD = 100, 130  # pixels in a metre, margin
STYLES = {"marker": (1.0, 0.0), "pen": (1.5, 0.4), "rough": (4.0, 1.3)}  # wobble in pixels, tilt in degrees


def wobbly(rng, a, b, amount):
    n = max(2, int(math.dist(a, b) / 25))
    dx, dy, off, out = (b[0] - a[0]) / n, (b[1] - a[1]) / n, 0.0, []
    long = math.dist(a, b) or 1
    for i in range(n + 1):
        off = 0.7 * off + rng.uniform(-amount, amount) * 0.7
        out.append((a[0] + dx * i - dy * n / long * off, a[1] + dy * i + dx * n / long * off))
    return out


def draw(plan, style):
    rng, (wob, tilt) = random.Random(f"{plan['id']}{style}"), STYLES[style]
    pts = [p for w in plan["wall"] for p in w["outer"]]
    w, h = max(p[0] for p in pts) * PX + 2 * PAD, max(p[1] for p in pts) * PX + 2 * PAD
    img = Image.new("L", (int(w), int(h)), 255 if style == "marker" else 246)
    d, at = ImageDraw.Draw(img), lambda p: (p[0] * PX + PAD, h - PAD - p[1] * PX)
    for wall in plan["wall"]:
        for k, ring in enumerate([wall["outer"], *wall["holes"]]):
            line = [q for a, b in zip(ring, ring[1:] + ring[:1]) for q in wobbly(rng, at(a), at(b), wob)]
            if style == "pen":
                d.line(line + line[:1], fill=40, width=3)
            else:
                d.polygon(line, fill=30 if k == 0 else 246)
    for kind in ("window", "door", "front_door"):
        for o in plan[kind]:
            x0, y0, x1, y1 = Polygon(o["outer"]).bounds
            (a, b), (c, e) = at((x0, y0)), at((x1, y1))
            d.rectangle([min(a, c), min(b, e), max(a, c), max(b, e)], fill=246 if style != "marker" else 255)
            if kind == "window":
                mid = ((a + c) / 2, (b + e) / 2)
                ends = ((a, mid[1]), (c, mid[1])) if abs(c - a) > abs(e - b) else ((mid[0], b), (mid[0], e))
                d.line(wobbly(rng, *ends, wob / 2), fill=60, width=3)
    font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Bradley Hand Bold.ttf", 34)
    for kind, text in (("bedroom", "Bedroom"), ("bathroom", "Toilet"), ("kitchen", "Kitchen"), ("living", "Living"), ("balcony", "Balcony")):
        for r in plan[kind]:
            c = Polygon(r["outer"]).representative_point()
            d.text(at((c.x, c.y)), text, fill=50, font=font, anchor="mm")
    if style == "rough":
        shade = Image.linear_gradient("L").resize(img.size).point(lambda v: 205 + v // 6)
        img = Image.composite(img, shade, img.point(lambda v: 255 if v < 150 else 90))
        img = img.filter(ImageFilter.GaussianBlur(1.1))
    return img.rotate(tilt, expand=False, fillcolor=246, resample=Image.BICUBIC) if tilt else img


def score(job):
    path, style, folder, helper = job
    plan = json.loads(Path(path).read_text())
    img = draw(plan, style)
    buf = io.BytesIO(); img.save(buf, "PNG")
    if folder:
        Path(folder, f"{plan['id']}-{style}.png").write_bytes(buf.getvalue())
    true_rooms = [Polygon(r["outer"], r["holes"]) for k in ("bedroom", "bathroom", "kitchen", "living") for r in plan[k]]
    try:
        got = read_plan(buf.getvalue(), 1, helper)
    except Exception as exc:  # a failed read counts as zero
        return plan["id"], plan["bhk"], style, 0.0, 0, len(true_rooms), 0, str(exc)[:60]
    k = img.width / got.width / PX  # metres in one page unit
    off = PAD / PX
    pt = lambda p: (p[0] * k - off, p[1] * k - off)  # noqa: E731
    truth = unary_union([Polygon(w["outer"], w["holes"]).buffer(0) for w in plan["wall"]] + [Polygon(o["outer"]).buffer(0) for n in ("door", "window", "front_door") for o in plan[n]])
    seen = unary_union([LineString([pt(w.p1), pt(w.p2)]).buffer(max(w.thickness * k, .08) / 2, cap_style="square") for w in got.walls]) if got.walls else Polygon()
    near = lambda a, b: a.intersection(b.buffer(.15)).area / a.area if a.area else 0  # noqa: E731
    p, r = near(seen, truth), near(truth, seen)
    f1 = 2 * p * r / (p + r) if p + r else 0
    spaces = []
    if got.walls:
        sk = skeleton([TracedWall(p1=tuple(round(v * 1000) for v in pt(w.p1)), p2=tuple(round(v * 1000) for v in pt(w.p2)), thickness=max(50, min(600, round(w.thickness * k * 1000)))) for w in got.walls])
        spaces = [Polygon([(x / 1000, y / 1000) for x, y in s.exterior.coords]) for s in sk.rooms]
    hit = sum(any(s.intersection(t).area / s.union(t).area > .6 for s in spaces) for t in true_rooms)
    return plan["id"], plan["bhk"], style, f1, hit, len(true_rooms), len(got.rooms), ""


def main(folder=None, helper=None, plans=ROOT / "data" / "samples" / "plans"):
    jobs = [(str(p), s, folder, helper) for p in sorted(Path(plans).glob("resplan-*.json")) for s in STYLES]
    with cf.ProcessPoolExecutor(4) as pool:
        rows = list(pool.map(score, jobs))
    for r in rows:
        print(f"{r[0]:>6} {r[1]} BHK {r[2]:<7} walls {r[3]:.0%}  rooms closed {r[4]}/{r[5]}  named {r[6]} {r[7]}")
    for s in STYLES:
        mine = [r for r in rows if r[2] == s]
        print(f"{s:<7} walls {statistics.mean(r[3] for r in mine):.0%}, rooms closed {sum(r[4] for r in mine)}/{sum(r[5] for r in mine)}, rooms named {sum(r[6] for r in mine)}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
