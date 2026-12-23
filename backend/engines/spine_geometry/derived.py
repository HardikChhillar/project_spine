"""Everything a viewer needs, computed once on the server from the plan (a single source of truth).

The web app only draws these numbers; it never re-derives areas or wall cut-outs on its own, so 2D,
3D and later the BOQ can never disagree. Values here are for display; money never appears.
"""

from __future__ import annotations

import math
from typing import Any

from spine_geometry import ops
from spine_geometry.schema import Plan, wall_length


def _r(v: float) -> float:
    return round(v, 1)


def compute_derived(plan: Plan) -> dict[str, Any]:
    deduction = plan.settings.clear_deduction_mm.value
    walls_by_id = {w.stable_id: w for w in plan.walls()}

    rooms: list[dict[str, Any]] = []
    for room in plan.rooms():
        shape = ops.room_shape(room)
        width, depth = ops.room_clear_dims(room, deduction)
        centre = shape.centroid
        rooms.append({
            "stable_id": str(room.stable_id),
            "name": room.props.name,
            "room_kind": room.props.room_kind,
            "habitable": room.props.habitable,
            "clear_area_mm2": int(round(ops.room_clear_area_mm2(room, deduction))),
            "clear_width_mm": int(round(min(width, depth))),
            "clear_length_mm": int(round(max(width, depth))),
            "centre": [_r(centre.x), _r(centre.y)],
        })

    walls: list[dict[str, Any]] = []
    for w in plan.walls():
        length = wall_length(w)
        ux, uy = ops.wall_unit(w)
        half = w.geometry.thickness / 2
        angle = math.degrees(math.atan2(uy, ux))
        segments: list[list[list[float]]] = []
        boxes: list[dict[str, Any]] = []
        for piece in ops.wall_pieces(plan, w):
            # extend the outer ends by half a thickness so corners close without gaps
            t0 = piece.t0 - (half if piece.t0 <= 0 else 0)
            t1 = piece.t1 + (half if piece.t1 >= length else 0)
            mid = ops.point_on_wall(w, (t0 + t1) / 2)
            boxes.append({
                "cx": _r(mid[0]), "cy": _r(mid[1]), "z0": _r(piece.z0), "z1": _r(piece.z1),
                "length": _r(t1 - t0), "thickness": w.geometry.thickness, "angle_deg": _r(angle),
            })
            if piece.z0 == 0 and piece.z1 == w.props.height:
                corners = [ops.point_on_wall(w, t0, -half), ops.point_on_wall(w, t1, -half),
                           ops.point_on_wall(w, t1, half), ops.point_on_wall(w, t0, half)]
                segments.append([[_r(x), _r(y)] for x, y in corners])
        walls.append({
            "stable_id": str(w.stable_id),
            "wall_type": w.props.wall_type,
            "structural": w.props.structural,
            "p1": list(w.geometry.p1), "p2": list(w.geometry.p2),
            "thickness": w.geometry.thickness, "height": w.props.height,
            "length_mm": int(round(length)),
            "plan_segments": segments,
            "boxes": boxes,
        })

    doors: list[dict[str, Any]] = []
    for d in plan.doors():
        host = walls_by_id[d.geometry.wall_stable_id]
        sw = ops.door_swing(host, d)
        doors.append({
            "stable_id": str(d.stable_id), "wall_stable_id": str(host.stable_id),
            "label": d.props.label, "door_kind": d.props.door_kind, "width": d.geometry.width,
            "hinge": [_r(sw.hinge[0]), _r(sw.hinge[1])],
            "closed_end": [_r(sw.closed_end[0]), _r(sw.closed_end[1])],
            "open_end": [_r(sw.open_end[0]), _r(sw.open_end[1])],
            "arc": [[_r(x), _r(y)] for x, y in sw.arc],
        })

    windows: list[dict[str, Any]] = []
    for win in plan.windows():
        host = walls_by_id[win.geometry.wall_stable_id]
        t0, t1 = ops.opening_interval(win)
        half = host.geometry.thickness / 2
        a0, a1 = ops.point_on_wall(host, t0), ops.point_on_wall(host, t1)
        lines = [[ops.point_on_wall(host, t0, s * half / 2), ops.point_on_wall(host, t1, s * half / 2)]
                 for s in (-1, 1)]
        windows.append({
            "stable_id": str(win.stable_id), "wall_stable_id": str(host.stable_id),
            "label": win.props.label, "width": win.geometry.width,
            "a": [_r(a0[0]), _r(a0[1])], "b": [_r(a1[0]), _r(a1[1])],
            "lines": [[[_r(p[0]), _r(p[1])], [_r(q[0]), _r(q[1])]] for p, q in lines],
        })

    xs: list[float] = []
    ys: list[float] = []
    for w in plan.walls():
        shape = ops.wall_polygon(w)
        minx, miny, maxx, maxy = shape.bounds
        xs += [minx, maxx]
        ys += [miny, maxy]
    bbox = [min(xs), min(ys), max(xs), max(ys)] if xs else [0, 0, 0, 0]

    dimensions: list[dict[str, Any]] = []
    if xs:
        dimensions.append({"kind": "overall", "a": [bbox[0], bbox[1]], "b": [bbox[2], bbox[1]],
                           "side": "south", "text_mm": int(round(bbox[2] - bbox[0]))})
        dimensions.append({"kind": "overall", "a": [bbox[0], bbox[1]], "b": [bbox[0], bbox[3]],
                           "side": "west", "text_mm": int(round(bbox[3] - bbox[1]))})
    for room in plan.rooms():
        if room.props.room_kind == "bedroom" and room.geometry.rect is not None:
            x0, y0, x1, y1 = room.geometry.rect
            dimensions.append({"kind": "room", "a": [x0, y1], "b": [x1, y1], "side": "inside",
                               "text_mm": x1 - x0, "room": str(room.stable_id)})

    exterior_len = sum(w["length_mm"] for w in walls if w["wall_type"] == "exterior")
    partition_len = sum(w["length_mm"] for w in walls if w["wall_type"] == "partition")
    return {
        "bbox": [_r(v) for v in bbox],
        "rooms": rooms,
        "walls": walls,
        "doors": doors,
        "windows": windows,
        "dimensions": dimensions,
        "totals": {
            "room_count": len(rooms),
            "clear_area_mm2": sum(r["clear_area_mm2"] for r in rooms),
            "exterior_wall_length_mm": exterior_len,
            "partition_wall_length_mm": partition_len,
        },
    }
