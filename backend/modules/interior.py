"""Interior: real products chosen for each room of the saved plan. Each choice becomes a BOQ line with its own description and rate.

Prices come from a brand page, a price list or the person. They carry their source and date and stay Unverified.
"""
from __future__ import annotations

import hashlib
import html
import io
import json
import math
import re
import warnings
from html.parser import HTMLParser
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException, Response
from PIL import Image
from pydantic import BaseModel, Field, model_validator
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

from backend import ROOT
from backend.core import db, web
from backend.core.auth import User, require
from backend.modules import boq, design, plan as sheets
from spine_geometry import change, ops, stairs
from spine_geometry.schema import Plan, Room

router = APIRouter(prefix="/api/projects/{pid}/interior")
STARTER = json.loads((ROOT / "data" / "products" / "starter.json").read_text(encoding="utf-8"))
SQFT, FOOT = 10.7639, 3.28084  # square feet in a square metre, feet in a metre
WET, LIVED, COOK = ("bathroom", "wc"), ("living", "living_kitchen", "bedroom", "kitchen", "study"), ("kitchen", "living_kitchen")
SLOTS = {  # per: units a price may be in. `code` marks fixture rows in the BOQ.
    "floor": {"label": "Floor tiles", "per": ["sqft", "sqm"], "replaces": ["vitrified_tile", "ceramic_floor_tile"], "search": "floor tiles 600x600 price"},
    "walltile": {"label": "Wall tiles", "per": ["sqft", "sqm"], "replaces": ["ceramic_tile"], "search": "bathroom wall tiles 300x450 price"},
    "paint": {"label": "Wall paint", "per": ["pack"], "replaces": ["emulsion_paint"], "search": "interior emulsion paint 20 litre price"},
    "ceiling": {"label": "False ceiling", "per": ["sqft", "sqm"], "replaces": ["gypsum_board", "ceiling_section"], "code": "FC", "activity": "ACT-229", "rooms": (*LIVED, "passage"), "area": True, "search": "gypsum false ceiling price per sq ft"},
    "door": {"label": "Doors", "per": ["sqft", "sqm"], "replaces": ["flush_door_shutter", "pvc_door"], "search": "laminated flush door price per sq ft"},
    "window": {"label": "Windows", "per": ["sqft", "sqm"], "replaces": ["aluminium_section", "glass"], "use": 1, "search": "upvc sliding window price per sq ft"},
    "curtain": {"label": "Curtains", "per": ["nos"], "replaces": ["curtain_pair"], "code": "CU", "activity": "ACT-335", "rooms": LIVED, "needs": "window", "search": "curtains 1 pair 250 cm price"},
    "wardrobe": {"label": "Wardrobe", "per": ["sqft", "sqm"], "replaces": ["modular_wardrobe"], "code": "WR", "activity": "ACT-328", "rooms": ("bedroom", "store", "study"), "size": (1800, 2100), "search": "modular wardrobe price per sq ft"},
    "cabinet": {"label": "Kitchen cabinets", "per": ["sqft", "sqm"], "replaces": ["kitchen_cabinet"], "code": "KC", "activity": "ACT-329", "rooms": COOK, "size": (2400, 1500), "search": "modular kitchen price per sq ft"},
    "hob": {"label": "Hob", "per": ["nos"], "replaces": ["gas_hob"], "code": "HO", "activity": "ACT-331", "rooms": COOK, "search": "built in gas hob 3 burner price"},
    "chimney": {"label": "Chimney", "per": ["nos"], "replaces": ["kitchen_chimney"], "code": "CH", "activity": "ACT-330", "rooms": COOK, "search": "kitchen chimney 60 cm price"},
    "mirror": {"label": "Mirror", "per": ["nos"], "replaces": ["mirror"], "code": "MI", "activity": "ACT-281", "rooms": WET, "search": "bathroom mirror price"},
    "shower": {"label": "Shower", "per": ["nos"], "replaces": ["overhead_shower"], "code": "SH", "activity": "ACT-336", "rooms": ("bathroom",), "search": "overhead rain shower price"},
    "geyser": {"label": "Geyser", "per": ["nos"], "replaces": ["water_heater"], "code": "GE", "activity": "ACT-332", "rooms": ("bathroom", *COOK), "search": "storage water heater 15 litre price"},
    "exhaust": {"label": "Exhaust fan", "per": ["nos"], "replaces": ["exhaust_fan"], "code": "EX", "activity": "ACT-333", "rooms": (*WET, *COOK), "search": "exhaust fan 150 mm price"},
    "ac": {"label": "Air conditioner", "per": ["nos"], "replaces": ["split_ac"], "code": "AC", "activity": "ACT-334", "rooms": ("living", "living_kitchen", "bedroom", "study"), "search": "1.5 ton 5 star split AC price"},
    "steps": {"label": "Stair steps", "per": ["sqft", "sqm"], "replaces": ["granite"], "search": "granite stair steps price per sq ft"},
    "rail": {"label": "Stair railing", "per": ["rft"], "replaces": ["stair_railing"], "search": "stainless steel staircase railing price per foot"},
    "wc": {"label": "WC", "per": ["nos"], "replaces": ["ewc_pan", "seat_cover", "flush_cistern", "wall_hung_wc"], "code": "WC", "activity": "ACT-018", "rooms": WET, "search": "western commode price"},
    "basin": {"label": "Wash basin", "per": ["nos"], "replaces": ["basin", "cp_tap"], "code": "BA", "activity": "ACT-071", "rooms": WET, "search": "wash basin price"},
    "tap": {"label": "Basin tap", "per": ["nos"], "replaces": ["basin_tap"], "code": "TA", "activity": "ACT-326", "rooms": WET, "search": "basin mixer tap price"},
    "sink": {"label": "Kitchen sink", "per": ["nos"], "replaces": ["ss_sink"], "code": "SI", "activity": "ACT-072", "rooms": ("kitchen", "living_kitchen"), "search": "stainless steel kitchen sink price"},
    "fan": {"label": "Ceiling fan", "per": ["nos"], "replaces": ["ceiling_fan"], "code": "FA", "activity": "ACT-324", "rooms": LIVED, "search": "ceiling fan 1200 mm price"},
    "light": {"label": "Ceiling lights", "per": ["nos"], "replaces": ["led_panel"], "code": "LI", "activity": "ACT-325", "rooms": None, "search": "LED ceiling panel light 15 W price"},
}
Slot = Literal["floor", "walltile", "paint", "ceiling", "door", "window", "curtain", "wardrobe", "cabinet", "sink", "hob", "chimney", "wc", "basin", "tap", "mirror", "shower", "geyser", "exhaust", "fan", "light", "ac", "steps", "rail"]


# ---------------------------------------------------------------- products
class Product(BaseModel):
    slot: Slot
    brand: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=140)
    price: float = Field(gt=0, le=1e7, allow_inf_nan=False)
    per: Literal["sqft", "sqm", "rft", "nos", "pack"]
    gst_in: bool = True
    pack_l: Optional[float] = Field(default=None, gt=0, le=100)
    coverage: Optional[float] = Field(default=None, ge=20, le=400)
    size: Optional[tuple[int, int]] = None
    finish: str = Field(default="", max_length=80)
    color: Optional[str] = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    mount: Optional[Literal["floor", "wall"]] = None
    images: list[str] = Field(default_factory=list, max_length=1)
    url: str = Field(default="", max_length=800)
    source: str = Field(default="", max_length=160)

    @model_validator(mode="after")
    def _fits(self):
        if self.per not in SLOTS[self.slot]["per"]:
            raise ValueError(f"{SLOTS[self.slot]['label']} cannot be priced that way")
        if self.per == "pack" and not (self.pack_l and self.coverage):
            raise ValueError("Paint needs the pack size and how many sq ft one litre covers in two coats")
        if self.size and not all(20 <= x <= 3000 for x in self.size):
            raise ValueError("Give the size in mm, between 20 and 3000")
        if self.slot in ("floor", "walltile") and not self.size:
            raise ValueError("Give the tile size in mm")
        if any(not x.startswith("https://") for x in [*self.images, *([self.url] if self.url else [])]):
            raise ValueError("Links must start with https://")
        if not self.url and not self.source.strip():
            raise ValueError("Say where the price comes from, for example the shop and date")
        return self


def library(con) -> dict[str, dict]:
    own = {r["id"]: json.loads(r["body"]) for r in con.execute("select id, body from products order by created_at desc")}
    return {**own, **{p["id"]: p for p in STARTER["products"]}}


def snapshot(p: dict, room: str, color: str | None, shade: str) -> dict:
    """What the BOQ keeps. A later price change in the library does not alter a line silently."""
    slot, size = p["slot"], p.get("size")
    bits = [p["brand"] + " " + p["name"], f"{size[0]} x {size[1]} mm" if size else "", p.get("finish") or "", f"shade {shade}" if shade else f"colour {color.upper()}" if color and slot == "paint" else ""]
    keep = p.get("keep", [])
    out = {"id": p["id"], "title": ", ".join(b for b in bits if b), "room": room, "replaces": [x for x in SLOTS[slot]["replaces"] if x not in keep], "gst_in": p.get("gst_in", True),
           "source": f"{p.get('source') or 'web page'}, {p['seen']}", "color": color or p.get("color"), "size": size, "image": bool(p.get("images")), "mount": p.get("mount"), "note": p.get("note", ""), "url": p.get("url", ""), "price": p["price"], "per": p["per"]}
    if p["per"] == "pack":
        out.update(unit="litre", unit_price=round(p["price"] / p["pack_l"], 4), use=round(SQFT / p["coverage"], 5))
    elif p["per"] == "sqft":
        out.update(unit="sqm", unit_price=round(p["price"] * SQFT, 4))
    elif p["per"] == "rft":
        out.update(unit="m", unit_price=round(p["price"] * FOOT, 4))
    else:
        out.update(unit=p["per"], unit_price=p["price"])
    if SLOTS[slot].get("use"):
        out["use"] = SLOTS[slot]["use"]
    out["key"] = hashlib.sha256(json.dumps([out["title"], out["unit_price"], out.get("use")]).encode()).hexdigest()[:12]
    return out


# ---------------------------------------------------------------- choices to BOQ rows
def key(r: Room) -> str:
    return r.stable_id.hex[:10]


def slots_of(r: Room, tags: dict) -> list[str]:
    kind = r.props.room_kind
    have = {slot for room, slot in tags.values() if room == key(r)}
    return [s for s, d in SLOTS.items() if s in have or ("code" in d and (d["rooms"] is None or kind in d["rooms"]) and d.get("needs", "") in ("", *have))]


def usual_size(plan: Plan, r: Room, slot: str) -> tuple[int, int]:
    """Length from the plan's own symbol when there is one, never longer than the room."""
    length, height = SLOTS[slot]["size"]
    s, symbol = ops.room_shape(r), {"wardrobe": "Wardrobe", "cabinet": "Kitchen counter"}[slot]
    x0, y0, x1, y1 = s.bounds
    if f := next((f for f in plan.furniture() if f.props.name == symbol and s.contains(ops.furniture_shape(f).centroid)), None):
        a, b, c, d = f.geometry.rect
        length = max(c - a, d - b)
    return min(length, int(max(x1 - x0, y1 - y0) - 250) // 50 * 50), height


def size_of(plan: Plan, r: Room) -> tuple[float, float]:
    """Inside length and equal-area breadth in metres, as the floor is measured."""
    inner = ops.room_shape(r).buffer(-plan.settings.clear_deduction_mm.value / 2, join_style="mitre")
    x0, _, x1, _ = inner.bounds
    L = round((x1 - x0) / 1000, 3)
    return L, round(inner.area / 1e6 / L, 3)


def apply(plan: Plan, tags: dict, chosen: dict) -> tuple[list[dict], dict]:
    """Extra BOQ rows for chosen fixtures, and the product behind each measured row."""
    rows, products, names = [], {}, {key(r): r.props.name for r in plan.rooms()}
    for item, (room, slot) in tags.items():
        if p := chosen.get(room, {}).get(slot, {}).get("product"):
            products[item] = {**p, "room": names[room]}
    for r in plan.rooms():
        for slot, c in chosen.get(key(r), {}).items():
            d = SLOTS[slot]
            if "code" not in d or slot not in slots_of(r, tags):
                continue
            p = c.get("product")
            aid = "ACT-279" if slot == "wc" and p and p["mount"] == "wall" else d["activity"]
            act, item, (L, B, H) = boq.CATALOG.activities[aid], f"DS-{key(r)}-{d['code']}", (None, None, None)
            if "size" in d:
                L, H = (round(v / 1000, 3) for v in c.get("size") or usual_size(plan, r, slot))
            elif d.get("area"):
                L, B = size_of(plan, r)
            rows.append({"item_id": item, "description": f"{r.props.name}, {d['label'].lower()}", "measure_as": act.unit, "element_type": act.element_type, "nos": c["count"], "length": L, "breadth": B, "height": H, "deduct": False, "sides": 1, "activity_id": aid})
            if p:
                products[item] = {**p, "room": r.props.name}
    return rows, products


# ---------------------------------------------------------------- the room in 3D
def scene(plan: Plan, tags: dict, chosen: dict) -> list[dict]:
    """Inside faces of every room with their openings, and a free spot for each fixture. Sizes in mm."""
    walls = {w.stable_id: w for w in plan.walls()}
    solid = unary_union([ops.wall_polygon(w) for w in walls.values()])
    openings = [*plan.doors(), *plan.windows()]
    out, tall = [], max((w.props.height for w in walls.values()), default=3000)
    for r in plan.rooms():
        inner = ops.room_shape(r).difference(solid)
        inner = max(getattr(inner, "geoms", [inner]), key=lambda g: g.area)
        if inner.is_empty or inner.area < 1e4:
            continue
        ring = list(Polygon(inner.exterior.simplify(2)).exterior.coords)[:-1]
        if not inner.exterior.is_ccw:
            ring = ring[::-1]
        poly, faces = Polygon(ring), []
        for (ax, ay), (bx, by) in zip(ring, ring[1:] + ring[:1]):
            L = math.dist((ax, ay), (bx, by))
            if L < 20:
                continue
            ux, uy = (bx - ax) / L, (by - ay) / L
            nx, ny = -uy, ux  # points into the room
            hit = LineString([(ax - nx * 40, ay - ny * 40), (bx - nx * 40, by - ny * 40)]).intersection(solid)
            for part in getattr(hit, "geoms", [hit]):
                if part.is_empty or part.geom_type != "LineString" or part.length < 20:
                    continue  # open side, no wall here
                u0, u1 = sorted((x - ax) * ux + (y - ay) * uy for x, y in (part.coords[0], part.coords[-1]))
                mid = Point(ax + ux * (u0 + u1) / 2 - nx * 40, ay + uy * (u0 + u1) / 2 - ny * 40)
                behind = min(walls.values(), key=lambda w: ops.wall_polygon(w).distance(mid))
                holes = []
                for o in openings:
                    host = walls[o.geometry.wall_stable_id]
                    x, y = ops.point_on_wall(host, o.geometry.offset)
                    if abs((x - ax) * nx + (y - ay) * ny) > host.geometry.thickness / 2 + 60:
                        continue
                    wx, wy = ops.wall_unit(host)
                    if abs(wx * ux + wy * uy) < .99:
                        continue
                    u, half = (x - ax) * ux + (y - ay) * uy, o.geometry.width / 2
                    a, b = max(u - half, u0), min(u + half, u1)
                    if b - a > 50:
                        sill = getattr(o.props, "sill", 0)
                        holes.append({"kind": o.kind, "u0": round(a - u0), "u1": round(b - u0), "z0": sill, "z1": min(sill + o.props.height, behind.props.height - 20)})
                faces.append({"a": [round(ax + ux * u0), round(ay + uy * u0)], "b": [round(ax + ux * u1), round(ay + uy * u1)], "n": [round(nx, 5), round(ny, 5)], "height": behind.props.height, "holes": holes})
        stuff = [f for f in plan.furniture() if poly.buffer(30).contains(ops.furniture_shape(f).centroid)]
        out.append({"id": key(r), "name": r.props.name, "kind": r.props.room_kind, "poly": [[round(x), round(y)] for x, y in ring], "faces": faces, "height": max((f["height"] for f in faces), default=3000), "slots": slots_of(r, tags),
                    "area": round(inner.area / 1e6, 2), "furniture": [{"name": f.props.name, "rect": f.geometry.rect, "height": f.props.height, "front": change.front(plan, f), "flip": f.props.flip, **({"stairs": stairs.of(f, tall)} if stairs.is_stairs(f.props.name) else {})} for f in stuff if f.props.name not in ("WC", "Wash basin")],
                    "windows": sum(1 for f in faces for h in f["holes"] if h["kind"] == "window"),
                    "usual": {s: usual_size(plan, r, s) for s in ("wardrobe", "cabinet") if s in slots_of(r, tags)}, "spots": spots(plan, r, poly, faces, stuff, chosen.get(key(r), {}), walls)})
    return out


SYMBOL = {"wardrobe": "Wardrobe", "wc": "WC", "basin": "Wash basin", "shower": "Shower", **dict.fromkeys(("cabinet", "sink", "hob", "chimney"), "Kitchen counter")}
ROTATES = ("wardrobe", "cabinet", "sink", "hob", "chimney", "wc", "basin", "mirror", "shower", "geyser", "exhaust", "ac")


def way(face: int) -> tuple[int, int]:
    """The direction a front points: 0 is the top of the plan, then anticlockwise."""
    return {0: (0, 1), 90: (-1, 0), 180: (0, -1), 270: (1, 0)}[face]


RUN = ("cabinet", "sink", "hob", "chimney")  # these share one stretch of kitchen wall


def spots(plan: Plan, r: Room, poly: Polygon, faces: list[dict], stuff: list, chosen: dict, walls: dict) -> dict:
    """Where each chosen fixture stands: on the plan's own symbol if there is one, otherwise the first free stretch of wall."""
    moved = {SYMBOL.get(s) for s, c in chosen.items() if c.get("face") is not None and not any(f.props.name == SYMBOL.get(s) and change.front(plan, f) == c["face"] for f in stuff)}
    stuff = [f for f in stuff if f.props.name not in moved]  # rotated away from its place on the plan
    busy = [ops.furniture_shape(f) for f in stuff]
    for d in plan.doors():
        s = ops.door_swing(walls[d.geometry.wall_stable_id], d)
        busy.append(Polygon([s.hinge, *s.arc]))
    out, high = {}, []

    def on_symbol(name):
        f = next((f for f in stuff if f.props.name == name), None)
        if f is None:
            return None
        a, b, x, y = f.geometry.rect
        nx, ny = n = way(change.front(plan, f))
        p = Point((a + x) / 2 - nx * (x - a) / 2, (b + y) / 2 - ny * (y - b) / 2)  # middle of its back
        near = min((e for e in faces if e["n"][0] * nx + e["n"][1] * ny > .95), key=lambda e: LineString([e["a"], e["b"]]).distance(p), default=None)
        if near and (line := LineString([near["a"], near["b"]])).distance(p) < 200:
            p, n = line.interpolate(line.project(p)), near["n"]
        return {"at": [round(p.x), round(p.y)], "n": list(n), "wide": x - a if ny else y - b}

    def free(w, deep, z0, z1, face=None):
        """A stretch of wall with no opening between these heights. Low things also need clear floor; high ones only a clear wall."""
        for e in sorted(faces, key=lambda e: -math.dist(e["a"], e["b"])):
            (ax, ay), (bx, by), (nx, ny) = e["a"], e["b"], e["n"]
            if face is not None and nx * way(face)[0] + ny * way(face)[1] < .75:
                continue
            L = math.dist(e["a"], e["b"])
            ux, uy = ny, -nx
            for u in range(math.ceil(w / 2) + 20, int(L - w / 2) - 19, 100):
                if z1 > e["height"] or any(h["u0"] < u + w / 2 and h["u1"] > u - w / 2 and h["z0"] < z1 and h["z1"] > z0 for h in e["holes"]):
                    continue
                x, y = ax + ux * u, ay + uy * u
                place = Polygon([(x + ux * i * w / 2 + nx * j, y + uy * i * w / 2 + ny * j) for i, j in ((-1, 5), (1, 5), (1, deep), (-1, deep))])
                if poly.buffer(1).contains(place) and not any(place.intersects(b) for b in (busy if z0 < 1000 else high)):
                    (busy if z0 < 1000 else high).append(place)
                    if z1 > 1900 and z0 < 1000:
                        high.append(place)
                    return {"at": [round(x), round(y)], "n": e["n"], "wide": w}
        return None

    high += [ops.furniture_shape(f) for f in stuff if f.props.height > 1900]
    if run := [s for s in RUN if s in chosen]:
        long = (chosen["cabinet"].get("size") or usual_size(plan, r, "cabinet"))[0] if "cabinet" in chosen else 1500
        base = on_symbol("Kitchen counter") or free(long, 600, 0, 1000, next((chosen[s]["face"] for s in run if chosen[s].get("face") is not None), None))
        for s in run:
            k = {"sink": -.25 if {"hob", "chimney"} & set(chosen) else 0, "hob": .25, "chimney": .25, "cabinet": 0}[s]
            wide = max(base["wide"], long if "cabinet" in chosen else 0) if base else 0
            out[s] = {"at": [round(base["at"][0] + base["n"][1] * k * wide), round(base["at"][1] - base["n"][0] * k * wide)], "n": base["n"], "wide": long if s == "cabinet" else base["wide"]} if base else None
        out["counter"] = {**base, "wide": wide} if base else None
    size = (chosen.get("wardrobe") or {}).get("size") or (usual_size(plan, r, "wardrobe") if "wardrobe" in chosen else (0, 0))
    for slot, w, deep, z0, z1, symbol in (("wardrobe", size[0], 600, 0, size[1], "Wardrobe"), ("wc", 400, 700, 0, 1000, "WC"), ("basin", 550, 450, 0, 1000, "Wash basin"), ("shower", 800, 800, 0, 2100, "Shower"),
                                          ("geyser", 420, 420, 1950, 2550, ""), ("ac", 950, 250, 2200, 2550, ""), ("exhaust", 260, 100, 2250, 2550, "")):
        if slot in chosen:
            out[slot] = on_symbol(symbol) or free(w, deep, z0, z1, chosen[slot].get("face"))
            if slot == "wardrobe" and out[slot]:
                out[slot]["wide"] = w
    if "mirror" in chosen:
        at = out.get("basin") or on_symbol("Wash basin")
        out["mirror"] = at or free(500, 60, 1050, 1900, chosen["mirror"].get("face"))
    return out


# ---------------------------------------------------------------- what the screen gets
def view(con, pid: int) -> dict:
    state, cur = boq.load(con, pid), design._load(con, pid)
    if cur is None:
        return {"version": None}
    version, plan = cur
    chosen, (_, _, tags) = state["interior"], design.measure(plan)
    lines = [x for x in boq.preview(state)["boq"]]
    shown = []
    for x in lines:
        fixture = x["activity_id"] in {d.get("activity") for d in SLOTS.values()} | {"ACT-279"}
        if x.get("product"):
            was = state["rates"].get(x["activity_id"], {}).get("rate") or sheets.analysis(state, x["activity_id"])["rate"]
            shown.append({"name": x["name"], "unit": x["unit"], "quantity": x["quantity"], "rate": x["rate"], "was": None if fixture else was, "amount": x["amount"], "source": x["rate_source"], "url": x["product"]["url"]})
        elif fixture:
            shown.append({"name": x["name"], "unit": x["unit"], "quantity": x["quantity"], "rate": x["rate"], "was": None, "amount": x["amount"], "source": "Placeholder rate" if x["is_sample"] else x["rate_source"], "url": ""})
    return {"version": version, "in_boq": state["design_version"], "rooms": scene(plan, tags, chosen), "chosen": {r: c for r, c in chosen.items() if r in {key(x) for x in plan.rooms()}},
            "slots": {k: {"label": d["label"], "per": d["per"], "search": d["search"], "fixture": "code" in d, "size": "size" in d, "rotates": k in ROTATES, "area": bool(d.get("area"))} for k, d in SLOTS.items()}, "products": list(library(con).values()), "note": STARTER["note"],
            "lines": shown, "total": round(sum(x["amount"] for x in shown), 2), "boq_total": round(sum(x["amount"] for x in lines), 2)}


@router.get("")
def get_interior(pid: int, user: User):
    with db.read() as con:
        return view(con, pid)


class Pick(BaseModel):
    version: int
    room: str = Field(pattern=r"^[0-9a-f]{10}$")
    slot: Slot
    product: Optional[str] = Field(default=None, max_length=40)  # none with `standard`: the ordinary item at the book price
    standard: bool = False
    color: Optional[str] = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    shade: str = Field(default="", max_length=60)
    count: int = Field(default=1, ge=1, le=40)
    size: Optional[tuple[int, int]] = None  # length and height in mm, for wardrobes and cabinets
    everywhere: bool = False


@router.post("/choose")
def choose(pid: int, data: Pick, user: User):
    """Set or clear one choice. The BOQ changes in the same step when it already has this plan version."""
    require(user, "design.edit")
    with db.read() as con:
        cur, lib = design._load(con, pid), library(con)
    if cur is None or cur[0] != data.version:
        raise HTTPException(409, "The plan changed. Reload and try again.")
    plan = cur[1]
    tags = design.measure(plan)[2]
    rooms = {key(r): r for r in plan.rooms()}
    if data.room not in rooms or data.slot not in slots_of(rooms[data.room], tags):
        raise HTTPException(400, "That room has no place for this")
    if data.size and ("size" not in SLOTS[data.slot] or not (300 <= data.size[0] <= 8000 and 300 <= data.size[1] <= 3200)):
        raise HTTPException(400, "Give a length of 0.3 to 8 m and a height of 0.3 to 3.2 m")
    p = lib.get(data.product) if data.product else None
    if data.product and (p is None or p["slot"] != data.slot):
        raise HTTPException(400, "That product is not in the list for this item")
    targets = [k for k, r in rooms.items() if data.slot in slots_of(r, tags)] if data.everywhere else [data.room]
    if data.slot == "floor" and data.everywhere:  # dry-room tiles do not go into bathrooms and balconies by accident
        wet = lambda k: rooms[k].props.room_kind in (*WET, "balcony")
        targets = [k for k in targets if wet(k) == wet(data.room)]

    def fn(s: dict) -> dict:
        for k in targets:
            mine = s["interior"].setdefault(k, {})
            if p is None and not data.standard and not (data.slot == "paint" and data.color):
                mine.pop(data.slot, None)
            else:
                mine[data.slot] = {"product": snapshot(p, rooms[k].props.name, data.color, data.shade.strip()) if p else None, "color": data.color, "shade": data.shade.strip(), "count": 1 if SLOTS[data.slot].get("area") else data.count, **({"size": list(data.size)} if data.size else {}), **({"face": face} if (face := (mine.get(data.slot) or {}).get("face")) is not None else {})}
            if not mine:
                s["interior"].pop(k)
        if s["design_version"] == data.version:
            design.fill_boq(s, plan, data.version)
        return {"rooms": ", ".join(rooms[k].props.name for k in targets), "item": SLOTS[data.slot]["label"], "product": f"{p['brand']} {p['name']}" if p else "standard" if data.standard else "colour only" if data.color else "none"}
    boq.change(pid, user, "interior.chosen", fn, "rate.accept")
    return get_interior(pid, user)


class Spin(BaseModel):
    version: int
    room: str = Field(pattern=r"^[0-9a-f]{10}$")
    slot: Slot


@router.post("/rotate")
def rotate(pid: int, data: Spin, user: User):
    """Turn a chosen fixture a quarter to the left. Its back needs a wall, so it moves to the next wall that has space. Quantities and prices stay."""
    require(user, "design.edit")
    with db.read() as con:
        cur = design._load(con, pid)
    if cur is None or cur[0] != data.version:
        raise HTTPException(409, "The plan changed. Reload and try again.")
    plan, tags = cur[1], design.measure(cur[1])[2]

    def fn(s: dict) -> dict:
        mine = s["interior"].get(data.room, {})
        slot = "basin" if data.slot == "mirror" and "basin" in mine else data.slot  # the mirror hangs above the basin
        if slot not in mine or slot not in ROTATES:
            raise HTTPException(400, "Choose this item first, then rotate it")
        together = [x for x in RUN if x in mine] if slot in RUN else [slot]
        look = lambda c: next((r["spots"] for r in scene(plan, tags, {data.room: c}) if r["id"] == data.room), {})
        now = look(mine).get(slot)
        at = min((0, 90, 180, 270), key=lambda f: -(now["n"][0] * way(f)[0] + now["n"][1] * way(f)[1])) if now else 0
        for step in (90, 180, 270):
            face = (at + step) % 360
            new = {k: {**v, "face": face} if k in together else v for k, v in mine.items()}
            if look(new).get(slot):
                s["interior"][data.room] = new
                return {"rooms": next(r.props.name for r in plan.rooms() if key(r) == data.room), "item": SLOTS[slot]["label"], "product": "rotated"}
        raise HTTPException(400, f"No other wall in this room has space for the {SLOTS[slot]['label'].lower()}")
    boq.change(pid, user, "interior.chosen", fn, "rate.accept")
    return get_interior(pid, user)


# ---------------------------------------------------------------- product links
class _Page(HTMLParser):
    """Collects product data blocks and preview tags. Nothing on the page is run."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks, self.meta, self.title, self._in = [], {}, "", None

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag == "script" and "ld+json" in a.get("type", ""):
            self._in = "ld"
            self.blocks.append("")
        elif tag == "title" and not self.title:
            self._in = "title"
        elif tag == "meta" and (k := a.get("property") or a.get("name")):
            self.meta.setdefault(k.lower(), a.get("content", ""))

    def handle_endtag(self, tag):
        if tag in ("script", "title"):
            self._in = None

    def handle_data(self, data):
        if self._in == "ld":
            self.blocks[-1] += data
        elif self._in == "title":
            self.title += data


def _products(x):
    if isinstance(x, list):
        for y in x:
            yield from _products(y)
    elif isinstance(x, dict):
        kind = x.get("@type")
        if kind in ("Product", "ProductGroup") or isinstance(kind, list) and "Product" in kind:
            yield x
        for k in ("@graph", "hasVariant", "mainEntity"):
            yield from _products(x.get(k))


def _text(x, most=140) -> str:
    if isinstance(x, dict):
        x = x.get("name") or x.get("url") or ""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>", " ", str(x or "")))).strip()[:most]


def _number(x) -> float | None:
    m = re.search(r"\d[\d,]*(?:\.\d+)?", str(x or ""))
    v = float(m[0].replace(",", "")) if m else 0
    return v if 0 < v <= 1e7 else None


def read_page(body: bytes, slot: str, url: str) -> dict:
    page = _Page()
    page.feed(body.decode("utf-8", "replace"))
    found = []
    for b in page.blocks:
        try:
            found += _products(json.loads(b, strict=False))
        except (ValueError, RecursionError):
            continue
    d = found[0] if found else {}
    offers = [o for x in found for o in (x["offers"] if isinstance(x.get("offers"), list) else [x.get("offers")]) if isinstance(o, dict)]
    price, money, per = None, "INR", ""
    for o in offers:
        if v := _number(o.get("price")) or _number(o.get("lowPrice")):
            price, money, per = v, o.get("priceCurrency") or "INR", _text(o.get("itemOffered"))
            break
    if price is None:
        price, money = _number(page.meta.get("product:price:amount") or page.meta.get("og:price:amount")), page.meta.get("product:price:currency") or page.meta.get("og:price:currency") or "INR"
    if money != "INR":
        price = None
    images = d.get("image") or [page.meta.get("og:image", "")]
    images = [i for i in ((_text(x.get("url") if isinstance(x, dict) else x, 700)) for x in (images if isinstance(images, list) else [images])) if i.startswith("https://")][:8]
    name, title = _text(d.get("name") or page.meta.get("og:title") or page.title), _text(page.title, 300)
    if not name:
        raise web.WebError("No product was found on that page. Type the details yourself.")
    size = re.search(r"\b(\d{2,4})\s?[xX×*]\s?(\d{2,4})\b(?!\s?(?:inch|\"))", f"{name} {title}")
    host = re.sub(r"^www[.]", "", web.urlsplit(url).hostname or "").split(".")[0]
    brand = _text(d.get("brand"), 60) or _text(page.meta.get("og:site_name"), 60)
    if (first := name.split()[0]).lower() == host:
        brand = first  # some shops put a department in the brand field
    units = SLOTS[slot]["per"]
    guess = "sqft" if re.search(r"sq\.? ?f", per, re.I) else "sqm" if re.search(r"sq\.? ?m", per, re.I) else units[0]
    return {"slot": slot, "name": name, "brand": brand, "price": price, "per": guess if guess in units else units[0], "per_known": bool(per),
            "size": [int(size[1]), int(size[2])] if size and slot in ("floor", "walltile", "basin", "sink") else None, "images": images, "url": url[:800], "source": f"{re.sub(r'^www[.]', '', web.urlsplit(url).hostname or '')} website"}


class Link(BaseModel):
    url: str = Field(min_length=8, max_length=800)
    slot: Slot


@router.post("/link")
def link(pid: int, data: Link, user: User):
    """Read a product page the person chose. Nothing is saved until they check it."""
    require(user, "design.edit")
    try:
        body, kind, final = web.get(data.url)
        if "html" not in kind.lower():
            raise web.WebError("That link is not a product page")
        return read_page(body, data.slot, final)
    except web.WebError as e:
        raise HTTPException(400, str(e)) from None


@router.post("/products")
def add_product(pid: int, data: Product, user: User):
    require(user, "design.edit")
    body = data.model_dump()
    body.update(id="u" + hashlib.sha256(json.dumps([data.slot, data.url or [data.brand, data.name, data.size]]).encode()).hexdigest()[:16], seen=db.now()[:10], own=True, brand=data.brand.strip(), name=data.name.strip())
    if data.slot == "wc" and data.mount != "wall":
        body["note"] = "Check that the cistern and seat are included in this price."
    with db.tx() as con:
        con.execute("insert into products(id, body, created_by, created_at) values(?,?,?,?) on conflict(id) do update set body=excluded.body, created_at=excluded.created_at", (body["id"], json.dumps(body), user["id"], db.now()))
        design.audit.record(con, user, "interior.product_saved", pid, product=f"{body['brand']} {body['name']}", price=str(data.price), per=data.per)
    return {"id": body["id"], **get_interior(pid, user)}


@router.delete("/products/{product_id}")
def drop_product(pid: int, product_id: str, user: User):
    """Removes it from the list only. Lines that already use it keep their details."""
    require(user, "design.edit")
    with db.tx() as con:
        if not con.execute("delete from products where id=?", (product_id,)).rowcount:
            raise HTTPException(404, "Only products that were added here can be removed")
        design.audit.record(con, user, "interior.product_removed", pid, product=product_id)
    return get_interior(pid, user)


def picture(url: str) -> bytes:
    """A small, re-encoded copy kept on this computer, so the 3D view works offline and never loads files from other sites."""
    folder = db.data_dir() / "product-images"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (hashlib.sha256(url.encode()).hexdigest()[:32] + ".jpg")
    if not path.is_file():
        raw, _, _ = web.get(url, most=12_000_000)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                im = Image.open(io.BytesIO(raw), formats=("JPEG", "PNG", "WEBP"))
                im.load()
        except Exception:
            raise web.WebError("That picture could not be read") from None
        im = im.convert("RGBA")
        flat = Image.new("RGB", im.size, "white")
        flat.paste(im, mask=im.getchannel("A"))
        flat.thumbnail((1024, 1024))
        temp = path.with_suffix(".part")
        flat.save(temp, "JPEG", quality=86)
        temp.replace(path)
    return path.read_bytes()


@router.get("/image/{product_id}")
def image(pid: int, product_id: str, user: User):
    with db.read() as con:
        p = library(con).get(product_id)
    if not p or not p.get("images"):
        raise HTTPException(404, "No picture")
    try:
        return Response(picture(p["images"][0]), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})
    except web.WebError as e:
        raise HTTPException(404, str(e)) from None


class Preview(BaseModel):
    url: str = Field(min_length=8, max_length=800)


@router.post("/preview")
def preview_picture(pid: int, data: Preview, user: User):
    """One of the pictures found on a product page, before the product is saved."""
    require(user, "design.edit")
    try:
        return Response(picture(data.url), media_type="image/jpeg")
    except web.WebError as e:
        raise HTTPException(400, str(e)) from None
