"""Write a plan as a DXF drawing (millimetres). DXF is an open 2D format that CAD tools read."""

from __future__ import annotations

import io
import uuid

import ezdxf
from ezdxf import units
from ezdxf.document import Drawing

from spine_geometry import ops, stairs
from spine_geometry.change import front
from spine_geometry.derived import compute_derived
from spine_geometry.schema import Plan

LAYERS = {
    "WALLS-EXTERIOR": 7, "WALLS-PARTITION": 8, "DOORS": 3, "WINDOWS": 4, "ROOMS": 2,
    "FURNITURE": 5, "DIMENSIONS": 1, "TEXT": 7, "SLAB": 9,
}


def build_dxf(plan: Plan, title: str = "Project Spine plan") -> Drawing:
    doc = ezdxf.new("R2018", setup=True)
    doc.units = units.MM
    for name, colour in LAYERS.items():
        doc.layers.add(name, color=colour)
    msp = doc.modelspace()
    derived = compute_derived(plan)
    walls_by_id = {w.stable_id: w for w in plan.walls()}
    deduction = plan.settings.clear_deduction_mm.value

    for slab in plan.slabs():
        x0, y0, x1, y1 = slab.geometry.rect
        msp.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True,
                           dxfattribs={"layer": "SLAB", "linetype": "DASHED"})

    # Walls are drawn in pieces, so no wall material crosses a doorway or window.
    for w in derived["walls"]:
        layer = "WALLS-EXTERIOR" if w["wall_type"] == "exterior" else "WALLS-PARTITION"
        for quad in w["plan_segments"]:
            msp.add_lwpolyline([tuple(p) for p in quad], close=True, dxfattribs={"layer": layer})

    for d in derived["doors"]:
        host = walls_by_id[uuid.UUID(d["wall_stable_id"])]
        door = next(x for x in plan.doors() if str(x.stable_id) == d["stable_id"])
        sw = ops.door_swing(host, door)
        msp.add_line(sw.hinge, sw.open_end, dxfattribs={"layer": "DOORS"})  # the open leaf
        msp.add_lwpolyline(sw.arc, dxfattribs={"layer": "DOORS"})  # the swing arc

    for win in derived["windows"]:
        for p, q in win["lines"]:
            msp.add_line(tuple(p), tuple(q), dxfattribs={"layer": "WINDOWS"})
        msp.add_line(tuple(win["a"]), tuple(win["b"]), dxfattribs={"layer": "WINDOWS"})

    for f in plan.furniture():
        x0, y0, x1, y1 = f.geometry.rect
        if stairs.is_stairs(f.props.name):
            for s in stairs.of(f, max(w.props.height for w in plan.walls()))["steps"]:
                msp.add_lwpolyline([tuple(q) for q in s["poly"]], close=True, dxfattribs={"layer": "FURNITURE"})
            continue
        msp.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True,
                           dxfattribs={"layer": "FURNITURE"})
        # A small arrow points to the front. Lines beside the edge would read as a wall when the file is imported again.
        nx, ny = {0: (0, 1), 90: (-1, 0), 180: (0, -1), 270: (1, 0)}[front(plan, f)]
        cx, cy, k = (x0 + x1) / 2, (y0 + y1) / 2, min(x1 - x0, y1 - y0) / 6
        msp.add_lwpolyline([(cx - ny * k - nx * k, cy + nx * k - ny * k), (cx + nx * k, cy + ny * k), (cx + ny * k - nx * k, cy - nx * k - ny * k)], dxfattribs={"layer": "FURNITURE"})

    for room in plan.rooms():
        area_m2 = ops.room_clear_area_mm2(room, deduction) / 1_000_000
        centre = ops.room_shape(room).centroid
        msp.add_text(room.props.name, height=180,
                     dxfattribs={"layer": "TEXT"}).set_placement((centre.x, centre.y + 150),
                                                               align=ezdxf.enums.TextEntityAlignment.MIDDLE_CENTER)
        msp.add_text(f"{area_m2:.2f} m2 clear", height=140,
                     dxfattribs={"layer": "TEXT"}).set_placement((centre.x, centre.y - 150),
                                                               align=ezdxf.enums.TextEntityAlignment.MIDDLE_CENTER)

    bbox = derived["bbox"]
    if bbox[2] > bbox[0]:
        dim = msp.add_linear_dim(base=(bbox[0], bbox[1] - 700), p1=(bbox[0], bbox[1]),
                                 p2=(bbox[2], bbox[1]), dimstyle="EZDXF",
                                 override={"dimtxt": 180}, dxfattribs={"layer": "DIMENSIONS"})
        dim.render()
        dim2 = msp.add_linear_dim(base=(bbox[0] - 700, bbox[1]), p1=(bbox[0], bbox[1]),
                                  p2=(bbox[0], bbox[3]), angle=90, dimstyle="EZDXF",
                                  override={"dimtxt": 180}, dxfattribs={"layer": "DIMENSIONS"})
        dim2.render()
    msp.add_text(title, height=220, dxfattribs={"layer": "TEXT"}).set_placement(
        (bbox[0], bbox[3] + 600))
    return doc


def dxf_bytes(plan: Plan, title: str = "Project Spine plan") -> bytes:
    doc = build_dxf(plan, title)
    stream = io.StringIO()
    doc.write(stream)
    return stream.getvalue().encode("utf-8")


def audit_dxf(data: bytes) -> list[str]:
    """Re-read DXF bytes and return the problems ezdxf's auditor finds (empty list = clean)."""
    doc = ezdxf.read(io.StringIO(data.decode("utf-8")))
    auditor = doc.audit()
    return [str(e.message) for e in auditor.errors] + [str(e.message) for e in auditor.fixes]
