"""Write a plan as an IFC4 building model, and read one back to check it.

Every element keeps its identity: the IFC GlobalId is the element's stable_id in IFC's compressed
form, so a re-import can be matched to the plan one to one.
"""

from __future__ import annotations

import math
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

import ifcopenshell
import ifcopenshell.api
import ifcopenshell.geom
import ifcopenshell.guid
import numpy as np

from spine_geometry import ops
from spine_geometry.schema import Door, Plan, Window, WindowProps, wall_length

API = ifcopenshell.api.run


def ifc_guid(stable_id: uuid.UUID) -> str:
    return str(ifcopenshell.guid.compress(stable_id.hex))


def stable_id_from_guid(guid: str) -> uuid.UUID:
    return uuid.UUID(ifcopenshell.guid.expand(guid))


def _placement(x: float, y: float, z: float, angle_rad: float) -> np.ndarray:
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    return np.array([[c, -s, 0, x], [s, c, 0, y], [0, 0, 1, z], [0, 0, 0, 1]], dtype=float)


def _box_representation(
    model: ifcopenshell.file, context: object, length: float, width: float, height: float
) -> object:
    """A centred rectangular block, extruded upwards from its local origin."""
    profile = API("profile.add_parameterized_profile", model, ifc_class="IfcRectangleProfileDef")
    profile.XDim = length
    profile.YDim = width
    return API("geometry.add_profile_representation", model, context=context, profile=profile,
               depth=height)


def build_ifc(plan: Plan, project_name: str = "Project Spine plan") -> ifcopenshell.file:
    model = API("project.create_file", version="IFC4")
    project = API("root.create_entity", model, ifc_class="IfcProject", name=project_name)
    API("unit.assign_unit", model, length={"is_metric": True, "raw": "MILLIMETERS"},
        area={"is_metric": True, "raw": "SQUARE_METRE"})
    ctx = API("context.add_context", model, context_type="Model")
    body = API("context.add_context", model, context_type="Model", context_identifier="Body",
               target_view="MODEL_VIEW", parent=ctx)
    site = API("root.create_entity", model, ifc_class="IfcSite", name="Site")
    building = API("root.create_entity", model, ifc_class="IfcBuilding", name="Building")
    API("aggregate.assign_object", model, products=[site], relating_object=project)
    API("aggregate.assign_object", model, products=[building], relating_object=site)
    storeys = {}
    for level in plan.levels:
        storey = API("root.create_entity", model, ifc_class="IfcBuildingStorey", name=level.name)
        storey.Elevation = float(level.elevation_mm)
        API("aggregate.assign_object", model, products=[storey], relating_object=building)
        storeys[level.id] = storey

    def place(entity: object, level: str, matrix: np.ndarray) -> None:
        if entity.is_a("IfcSpace"):  # type: ignore[attr-defined]
            # Spaces belong to a storey by aggregation, not by containment.
            API("aggregate.assign_object", model, products=[entity], relating_object=storeys[level])
        else:
            API("spatial.assign_container", model, products=[entity],
                relating_structure=storeys[level])
        API("geometry.edit_object_placement", model, product=entity, matrix=matrix)

    def new(ifc_class: str, stable_id: uuid.UUID, name: str) -> object:
        entity = API("root.create_entity", model, ifc_class=ifc_class, name=name)
        entity.GlobalId = ifc_guid(stable_id)
        return entity

    walls = {}
    for w in plan.walls():
        length = wall_length(w)
        mid = ops.point_on_wall(w, length / 2)
        angle = math.atan2(w.geometry.p2[1] - w.geometry.p1[1], w.geometry.p2[0] - w.geometry.p1[0])
        entity = new("IfcWall", w.stable_id, f"Wall {str(w.stable_id)[:8]}")
        rep = _box_representation(model, body,
                                  length + w.geometry.thickness, w.geometry.thickness, w.props.height)
        API("geometry.assign_representation", model, product=entity, representation=rep)
        place(entity, w.level, _placement(mid[0], mid[1], 0, angle))
        walls[w.stable_id] = (w, entity, angle)

    for slab in plan.slabs():
        x0, y0, x1, y1 = slab.geometry.rect
        entity = new("IfcSlab", slab.stable_id, "Floor slab")
        rep = _box_representation(model, body, x1 - x0, y1 - y0, slab.props.thickness)
        API("geometry.assign_representation", model, product=entity, representation=rep)
        place(entity, slab.level, _placement((x0 + x1) / 2, (y0 + y1) / 2, -slab.props.thickness, 0))

    for room in plan.rooms():
        minx, miny, maxx, maxy = ops.room_shape(room).bounds
        entity = new("IfcSpace", room.stable_id, room.props.name)
        rep = _box_representation(model, body, maxx - minx, maxy - miny, 10)
        API("geometry.assign_representation", model, product=entity, representation=rep)
        place(entity, room.level, _placement((minx + maxx) / 2, (miny + maxy) / 2, 0, 0))

    openings: list[Door | Window] = [*plan.doors(), *plan.windows()]
    for opening_el in openings:
        host, host_entity, angle = walls[opening_el.geometry.wall_stable_id]
        centre = ops.point_on_wall(host, opening_el.geometry.offset)
        is_door = opening_el.kind == "door"
        height = float(opening_el.props.height)
        sill = float(opening_el.props.sill) if isinstance(opening_el.props, WindowProps) else 0.0
        width = float(opening_el.geometry.width)
        thickness = float(host.geometry.thickness)
        # the hole in the wall
        hole = API("root.create_entity", model, ifc_class="IfcOpeningElement", name="Opening")
        hole_rep = _box_representation(model, body, width, thickness + 20, height)
        API("geometry.assign_representation", model, product=hole, representation=hole_rep)
        API("geometry.edit_object_placement", model, product=hole,
            matrix=_placement(centre[0], centre[1], sill, angle))
        API("feature.add_feature", model, feature=hole, element=host_entity)
        # the door or window that fills it
        label = opening_el.props.label or str(opening_el.stable_id)[:8]
        entity = new("IfcDoor" if is_door else "IfcWindow", opening_el.stable_id,
                     f"{'Door' if is_door else 'Window'} {label}")
        entity.OverallWidth = width  # type: ignore[attr-defined]
        entity.OverallHeight = height  # type: ignore[attr-defined]
        rep = _box_representation(model, body, width, thickness / 3, height)
        API("geometry.assign_representation", model, product=entity, representation=rep)
        place(entity, opening_el.level, _placement(centre[0], centre[1], sill, angle))
        API("feature.add_filling", model, opening=hole, element=entity)

    for f in plan.furniture():
        x0, y0, x1, y1 = f.geometry.rect
        entity = new("IfcFurniture", f.stable_id, f.props.name)
        rep = _box_representation(model, body, x1 - x0, y1 - y0, f.props.height)
        API("geometry.assign_representation", model, product=entity, representation=rep)
        place(entity, f.level, _placement((x0 + x1) / 2, (y0 + y1) / 2, 0, 0))
    return model


def ifc_bytes(plan: Plan, project_name: str = "Project Spine plan") -> bytes:
    model = build_ifc(plan, project_name)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "plan.ifc"
        model.write(str(path))
        return path.read_bytes()


@dataclass(frozen=True)
class IfcCheck:
    ok: bool
    problems: list[str]
    guids_found: int


_PLAN_CLASSES = ("IfcWall", "IfcSlab", "IfcSpace", "IfcDoor", "IfcWindow", "IfcFurniture")


def check_ifc(data: bytes, plan: Plan) -> IfcCheck:
    """Re-open IFC bytes and check: it parses, every plan element is present with its own id, nothing
    extra exists, and every solid can be turned into geometry."""
    problems: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "reimport.ifc"
        path.write_bytes(data)
        try:
            model = ifcopenshell.open(str(path))
        except Exception as exc:  # noqa: BLE001 - any parse failure is a problem to report
            return IfcCheck(False, [f"could not open: {exc}"], 0)
        found: dict[uuid.UUID, str] = {}
        for cls in _PLAN_CLASSES:
            for entity in model.by_type(cls):
                found[stable_id_from_guid(entity.GlobalId)] = cls
        expected = {e.stable_id for e in plan.elements}
        for missing in expected - found.keys():
            problems.append(f"element {missing} is missing from the IFC file")
        for extra in found.keys() - expected:
            problems.append(f"the IFC file has an element {extra} that the plan does not")
        settings = ifcopenshell.geom.settings()
        for cls in _PLAN_CLASSES:
            for entity in model.by_type(cls):
                try:
                    shape = ifcopenshell.geom.create_shape(settings, entity)
                    if not shape.geometry.verts:
                        problems.append(f"{cls} {entity.GlobalId} has empty geometry")
                except Exception as exc:  # noqa: BLE001
                    problems.append(f"{cls} {entity.GlobalId} geometry failed: {exc}")
        voids = len(model.by_type("IfcRelVoidsElement"))
        fills = len(model.by_type("IfcRelFillsElement"))
        expected_openings = len(plan.doors()) + len(plan.windows())
        if voids != expected_openings or fills != expected_openings:
            problems.append(f"expected {expected_openings} openings with fillings, got {voids}/{fills}")
        return IfcCheck(not problems, problems, len(found))
