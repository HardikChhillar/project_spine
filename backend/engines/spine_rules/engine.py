"""Run a ruleset against a plan. Pure and deterministic: same plan and rules, same issues."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from itertools import combinations

from shapely.geometry import Point
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from spine_geometry import ops
from spine_geometry.schema import Door, Plan, Room, Wall, Window

from spine_rules.model import Issue, Rule, RuleResult, Ruleset

M2 = 1_000_000.0


def _a(phrase: str) -> str:
    return ('an ' if phrase[0] in 'aeiou' else 'a ') + phrase


def _fmt_m2(mm2: float) -> str:
    return f"{mm2 / M2:.2f} m²"


def _issue(rule: Rule, message: str, ids: list[uuid.UUID], at: tuple[float, float] | None) -> Issue:
    return Issue(rule_id=rule.id, rule_kind=rule.kind, rule_status=rule.status, source=rule.source,
                 clause=rule.clause, severity=rule.severity, message=message, element_ids=ids,
                 location=at)


def _centre(room: Room) -> tuple[float, float]:
    c = ops.room_shape(room).centroid
    return (round(c.x, 1), round(c.y, 1))


def _label(el: Door | Window) -> str:
    return el.props.label or str(el.stable_id)[:8]


def _deduction(plan: Plan) -> int:
    return plan.settings.clear_deduction_mm.value


def _kinds(rule: Rule) -> set[str] | None:
    kinds = rule.params.get("room_kinds")
    return set(kinds) if kinds else None


def _host_walls(plan: Plan) -> dict[uuid.UUID, Wall]:
    return {w.stable_id: w for w in plan.walls()}


# -- the rule kinds ---------------------------------------------------------------------------

def _min_room_area(plan: Plan, rule: Rule) -> list[Issue]:
    minimum = float(rule.params["min_area_m2"]) * M2
    kinds = _kinds(rule)
    out = []
    for room in plan.rooms():
        if kinds and room.props.room_kind not in kinds:
            continue
        area = ops.room_clear_area_mm2(room, _deduction(plan))
        if area < minimum:
            out.append(_issue(rule, f"{room.props.name} has {_fmt_m2(area)} of clear floor; the "
                              f"configured minimum is {_fmt_m2(minimum)}.", [room.stable_id],
                              _centre(room)))
    return out


def _min_room_width(plan: Plan, rule: Rule) -> list[Issue]:
    minimum = float(rule.params["min_width_mm"])
    kinds = _kinds(rule)
    out = []
    for room in plan.rooms():
        if kinds and room.props.room_kind not in kinds:
            continue
        a, b = ops.room_clear_dims(room, _deduction(plan))
        narrow = min(a, b)
        if narrow < minimum:
            out.append(_issue(rule, f"{room.props.name} is {round(narrow)} mm wide at its narrowest; "
                              f"the configured minimum is {round(minimum)} mm.", [room.stable_id],
                              _centre(room)))
    return out


def _door_rooms(plan: Plan) -> dict[uuid.UUID, ops.Connection]:
    return {c.door_id: c for c in ops.door_connections(plan)}


def _min_door_width(plan: Plan, rule: Rule) -> list[Issue]:
    p = rule.params
    default = float(p["default_internal_mm"])
    by_category: dict[str, float] = {k: float(v) for k, v in p.get("by_room_category_mm", {}).items()}
    main_exit = float(p["main_exit_mm"])
    rooms = {r.stable_id: r for r in plan.rooms()}
    conns = _door_rooms(plan)
    walls = _host_walls(plan)
    out = []
    for door in plan.doors():
        if door.props.door_kind == "main_entrance":
            need, why = main_exit, "main entrance"
        else:
            need, why = default, "internal door"
            conn = conns[door.stable_id]
            for rid in (conn.room_a, conn.room_b):
                room = rooms.get(rid) if rid else None
                if room is None:
                    continue
                category = (
                    "bathroom" if room.props.room_kind == "bathroom"
                    else "habitable" if room.props.habitable else None
                )
                wanted = by_category.get(category or "")
                if wanted is not None and (wanted > need or why == "internal door"):
                    need = wanted
                    why = "bathroom door" if category == "bathroom" else f"door to a {category} room"
        if door.geometry.width < need:
            host = walls[door.geometry.wall_stable_id]
            out.append(_issue(rule, f"Door {_label(door)} is {door.geometry.width} mm wide; the "
                              f"configured minimum for a {why} is {round(need)} mm.", [door.stable_id],
                              ops.point_on_wall(host, door.geometry.offset)))
    return out


def _door_height(plan: Plan, rule: Rule) -> list[Issue]:
    minimum = float(rule.params["min_mm"])
    walls = _host_walls(plan)
    return [
        _issue(rule, f"Door {_label(d)} is {d.props.height} mm high; the configured minimum is "
               f"{round(minimum)} mm.", [d.stable_id],
               ops.point_on_wall(walls[d.geometry.wall_stable_id], d.geometry.offset))
        for d in plan.doors() if d.props.height < minimum
    ]


def _opening_ratio(plan: Plan, rule: Rule) -> list[Issue]:
    minimum = float(rule.params["min_ratio"])
    kinds = _kinds(rule)
    out = []
    for room in plan.rooms():
        if kinds and room.props.room_kind not in kinds:
            continue
        if not kinds and not room.props.habitable:
            continue
        shape = ops.room_shape(room).buffer(1)
        glazed = 0.0
        for w in plan.windows():
            host = _host_walls(plan)[w.geometry.wall_stable_id]
            x, y = ops.point_on_wall(host, w.geometry.offset)
            if shape.buffer(host.geometry.thickness).contains(Point(x, y)) and room_for_window(
                    plan, room, host, w):
                glazed += w.geometry.width * w.props.height
        floor = ops.room_clear_area_mm2(room, _deduction(plan))
        ratio = glazed / floor if floor else 0.0
        if ratio < minimum:
            out.append(_issue(rule, f"{room.props.name} has window area of {ratio:.1%} of its clear "
                              f"floor; the configured minimum is {minimum:.1%}.", [room.stable_id],
                              _centre(room)))
    return out


def room_for_window(plan: Plan, room: Room, host: Wall, w: Window) -> bool:
    """True when the window opens into this room (a point 250 mm either side of the wall lies in it)."""
    reach = host.geometry.thickness / 2 + 250
    for sign in (1, -1):
        x, y = ops.point_on_wall(host, w.geometry.offset, sign * reach)
        at = ops.room_at(plan, x, y)
        if at is not None and at.stable_id == room.stable_id:
            return True
    return False


def _walkway(plan: Plan, rule: Rule) -> list[Issue]:
    need = float(rule.params["min_mm"])
    conns = _door_rooms(plan)
    walls = _host_walls(plan)
    doors = {d.stable_id: d for d in plan.doors()}
    out = []
    for room in plan.rooms():
        if room.geometry.rect is None:
            continue
        left, bot, right, top = ops.edge_inset(plan, room)
        x0, y0, x1, y1 = room.geometry.rect
        from shapely.geometry import box
        inner = box(x0 + left, y0 + bot, x1 - right, y1 - top)
        # Padding past the walls means a wall never narrows the walkway; only furniture does.
        stuff = [ops.furniture_shape(f) for f in plan.furniture() if ops.furniture_shape(f).intersects(inner)]
        padded = inner.buffer(need)
        free = padded.difference(unary_union(stuff)) if stuff else padded
        core = free.buffer(-need / 2)
        door_points: list[tuple[uuid.UUID, Point]] = []
        for did, c in conns.items():
            if room.stable_id in (c.room_a, c.room_b):
                d = doors[did]
                host = walls[d.geometry.wall_stable_id]
                reach = host.geometry.thickness / 2 + need / 2 + 1
                for sign in (1, -1):
                    x, y = ops.point_on_wall(host, d.geometry.offset, sign * reach)
                    if inner.buffer(1).contains(Point(x, y)):
                        door_points.append((did, Point(x, y)))
        parts = list(core.geoms) if hasattr(core, "geoms") else ([core] if not core.is_empty else [])
        def comp(pt: Point, parts: list[BaseGeometry] = parts) -> int | None:
            for i, part in enumerate(parts):
                if part.buffer(need / 2 + 1).contains(pt):
                    return i
            return None
        comps = [(did, comp(pt)) for did, pt in door_points]
        for did, comp_index in comps:
            if comp_index is None:
                out.append(_issue(rule, f"The way in from door {_label(doors[did])} into "
                                  f"{room.props.name} is narrower than {round(need)} mm.",
                                  [room.stable_id, did], _centre(room)))
        known = {c for _, c in comps if c is not None}
        if len(known) > 1:
            names = ", ".join(_label(doors[did]) for did, _c in comps)
            out.append(_issue(rule, f"Furniture splits {room.props.name} so doors {names} are not "
                              f"joined by a walkway {round(need)} mm wide.", [room.stable_id],
                              _centre(room)))
    return out


def _reachable(plan: Plan, rule: Rule) -> list[Issue]:
    ok = ops.reachable_rooms(plan)
    return [_issue(rule, f"{r.props.name} cannot be reached from the entrance through doors.",
                   [r.stable_id], _centre(r)) for r in plan.rooms() if r.stable_id not in ok]


def _overlap(plan: Plan, rule: Rule) -> list[Issue]:
    tol = float(rule.params.get("tolerance_mm2", 1.0))
    out = []
    items = [(f.stable_id, f.props.name, ops.furniture_shape(f)) for f in plan.furniture()]
    walls = [(w.stable_id, "a wall", ops.wall_polygon(w)) for w in plan.walls()]
    walls_by_id = _host_walls(plan)
    swings = []
    for d in plan.doors():
        sw = ops.door_swing(walls_by_id[d.geometry.wall_stable_id], d)
        swings.append((d.stable_id, f"the swing of door {_label(d)}", sw.polygon))
    pairs = [*combinations(items, 2), *((a, b) for a in items for b in walls),
             *((a, b) for a in items for b in swings), *combinations(swings, 2)]
    for (ida, na, sa), (idb, nb, sb) in pairs:
        if sa.intersection(sb).area > tol:
            at = sa.intersection(sb).centroid
            out.append(_issue(rule, f"{na[0].upper() + na[1:]} overlaps {nb}.", [ida, idb],
                              (round(at.x, 1), round(at.y, 1))))
    return out


def _window_present(plan: Plan, rule: Rule) -> list[Issue]:
    walls = _host_walls(plan)
    out = []
    for room in plan.rooms():
        if not room.props.habitable:
            continue
        has = any(room_for_window(plan, room, walls[w.geometry.wall_stable_id], w)
                  for w in plan.windows())
        if not has:
            out.append(_issue(rule, f"{room.props.name} is a habitable room with no window.",
                              [room.stable_id], _centre(room)))
    return out


def _bathroom_size(plan: Plan, rule: Rule) -> list[Issue]:
    min_area = float(rule.params["min_area_m2"]) * M2
    min_width = float(rule.params["min_width_mm"])
    out = []
    for room in plan.rooms():
        if room.props.room_kind != "bathroom":
            continue
        area = ops.room_clear_area_mm2(room, _deduction(plan))
        a, b = ops.room_clear_dims(room, _deduction(plan))
        problems = []
        if area < min_area:
            problems.append(f"{_fmt_m2(area)} of clear floor against a configured minimum of "
                            f"{_fmt_m2(min_area)}")
        if min(a, b) < min_width:
            problems.append(f"{round(min(a, b))} mm wide against a configured minimum of "
                            f"{round(min_width)} mm")
        if problems:
            out.append(_issue(rule, f"{room.props.name} is " + " and ".join(problems) + ".",
                              [room.stable_id], _centre(room)))
    return out


def _room_height(plan: Plan, rule: Rule) -> list[Issue]:
    height = plan.settings.wall_height_mm.value
    out = []
    for room in plan.rooms():
        key = ("bathroom_mm" if room.props.room_kind == "bathroom"
               else "habitable_mm" if room.props.habitable or room.props.room_kind == "kitchen" else None)
        need = rule.params.get(key) if key else None
        if need is not None and height < float(need):
            out.append(_issue(rule, f"{room.props.name} is {height} mm high; the configured minimum is "
                              f"{round(float(need))} mm.", [room.stable_id], _centre(room)))
    return out


def _bathroom_ventilation(plan: Plan, rule: Rule) -> list[Issue]:
    min_area, min_side = float(rule.params["min_area_m2"]) * M2, float(rule.params["min_side_mm"])
    walls = _host_walls(plan)
    out = []
    for room in plan.rooms():
        if room.props.room_kind != "bathroom":
            continue
        if not any(room_for_window(plan, room, walls[w.geometry.wall_stable_id], w)
                   and min(w.geometry.width, w.props.height) >= min_side
                   and w.geometry.width * w.props.height >= min_area for w in plan.windows()):
            out.append(_issue(rule, f"{room.props.name} has no window or ventilator of at least "
                              f"{_fmt_m2(min_area)} with sides of {round(min_side)} mm or more.",
                              [room.stable_id], _centre(room)))
    return out


_KINDS: dict[str, Callable[[Plan, Rule], list[Issue]]] = {
    "min_room_area": _min_room_area,
    "min_room_width": _min_room_width,
    "min_door_width_by_room_kind": _min_door_width,
    "door_height": _door_height,
    "opening_to_floor_ratio": _opening_ratio,
    "clear_walkway_width": _walkway,
    "room_reachable_from_entrance": _reachable,
    "furniture_overlap": _overlap,
    "window_present_in_habitable_room": _window_present,
    "bathroom_min_size": _bathroom_size,
    "room_height": _room_height,
    "bathroom_ventilation": _bathroom_ventilation,
}


def run_rules(plan: Plan, ruleset: Ruleset) -> tuple[list[Issue], list[RuleResult]]:
    """Every rule with status Superseded is skipped; the rest run. Order is the ruleset's order."""
    issues: list[Issue] = []
    results: list[RuleResult] = []
    for rule in ruleset.rules:
        if rule.status == "Superseded":
            continue
        found = _KINDS[rule.kind](plan, rule)
        issues.extend(found)
        results.append(RuleResult(rule_id=rule.id, rule_status=rule.status, source=rule.source,
                                  clause=rule.clause, passed=not found, issue_count=len(found)))
    return issues, results
