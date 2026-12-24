// The basic takeoff tools. Each asks only for what the click cannot give, and adds everything that belongs together.
import { act, dialog, field, h, num, select } from "./ui.js";

export const SIMPLE = {
  wall: { label: "Wall", draw: "line", least: 2, help: "Click along the middle of the wall, then Finish" },
  floor: { label: "Floor", draw: "area", least: 3, help: "Click each corner of the room, then Finish" },
  opening: { label: "Door or window", draw: "count", least: 1, help: "Click on a wall where the opening is" },
  frame: { label: "Columns & beams", draw: "line", least: 2, help: "Click each column along one beam line, then Finish" },
};
const last = { wall: {}, floor: {}, opening: {}, frame: {} }; // the next wall usually has the same height
const m = (label, name, value, p = {}) => field(label, { name, type: "number", step: "any", min: 0.01, required: true, value: value ?? "", ...p });
const tick = (label, name, on) => h("label", { class: "check" }, h("input", { type: "checkbox", name, checked: on }), label);

export function simpleForm({ kind, points, page, scale, catalog, openings, save, cancel }) {
  const was = last[kind], length = points.slice(1).reduce((n, q, i) => n + Math.hypot(q[0] - points[i][0], q[1] - points[i][1]), 0) * scale;
  const area = Math.abs(points.reduce((n, q, i) => { const o = points[(i + 1) % points.length]; return n + q[0] * o[1] - o[0] * q[1]; }, 0)) / 2 * scale ** 2;
  const list = (test) => catalog.filter(test).map((a) => [a.activity_id, a.name]);
  let title, body, read;
  if (kind === "wall") {
    const kinds = list((a) => a.element_type === "wall" && a.domain === "Masonry" && !/pointing|cavity|lining|chase/i.test(a.name) && ["cum", "sqm"].includes(a.unit) && a.formula.includes("H") && (a.fixed_breadth || a.unit === "sqm"));
    title = `Wall: ${num(length)} m long`;
    body = [h("div", { class: "form" }, select("Kind of wall", { name: "activity_id", value: was.activity_id || "ACT-009" }, kinds, "wide"), m("Height (m)", "height", was.height ?? 3)), tick("Plaster on both sides", "plaster", was.plaster ?? true), tick("Paint on both sides", "paint", was.paint ?? true)];
    read = (v) => ({ activity_id: v.activity_id, height: +v.height, plaster: !!v.plaster, paint: !!v.paint });
  } else if (kind === "floor") {
    title = `Floor: ${num(area)} m²`;
    body = [h("div", { class: "form" }, select("Kind of floor", { name: "activity_id", value: was.activity_id || "ACT-012" }, list((a) => a.element_type === "floor" && a.unit === "sqm"), "wide")), tick("Skirting around the edge", "skirting", was.skirting ?? true)];
    read = (v) => ({ activity_id: v.activity_id, skirting: !!v.skirting });
  } else if (kind === "opening") {
    // An opening read from the drawing at this place already knows its width.
    const [x, y] = points[0], near = (openings || []).map((o) => [o, Math.hypot((o.points[0][0] + o.points[1][0]) / 2 - x, (o.points[0][1] + o.points[1][1]) / 2 - y) * scale]).sort((a, b) => a[1] - b[1])[0], hit = near && near[1] < 1.2 ? near[0] : null, window = hit ? hit.kind === "window" : was.sill > 0;
    title = "Door or window in this wall";
    body = [hit && h("p", { class: "dim" }, `The drawing shows a ${hit.kind}${hit.tag ? ` marked ${hit.tag}` : ""} here, ${num(hit.width)} mm wide.`),
      h("div", { class: "form" }, select("What it is", { name: "activity_id", value: hit ? (window ? "ACT-017" : "ACT-016") : was.activity_id || "ACT-016" }, list((a) => a.element_type === "opening" && a.formula === "N*L*H" && !/paint|varnish|polish/i.test(a.name)), "wide"),
        m("Width (m)", "width", hit ? hit.width / 1000 : was.width ?? 1), m("Height (m)", "height", hit ? (window ? 1.5 : 2.1) : was.height ?? 2.1), m("Sill height from floor (m)", "sill", hit ? (window ? 0.9 : 0) : was.sill ?? 0, { min: 0 })), h("p", { class: "dim" }, "A door has sill 0. The opening is taken off the wall, its plaster and its paint.")];
    read = (v) => ({ activity_id: v.activity_id, width: +v.width, height: +v.height, sill: +v.sill });
  } else {
    title = `${points.length} columns with beams between them`;
    body = [h("div", { class: "form" }, m("Column width (m)", "a", was.a ?? 0.3), m("Column depth (m)", "b", was.b ?? 0.45), m("Beam width (m)", "w", was.w ?? 0.23), m("Beam depth (m)", "d", was.d ?? 0.45), m("Floor to floor (m)", "height", was.height ?? 3)), tick("Formwork for both", "formwork", was.formwork ?? true), h("p", { class: "note" }, "Take the sizes from the structural drawing. Beams are measured between column faces. If two beam lines share a column, delete the extra one from Measurements.")];
    read = (v) => ({ column: [+v.a, +v.b], beam: [+v.w, +v.d], height: +v.height, formwork: !!v.formwork });
  }
  const d = dialog(title, h("form", { onsubmit: act(async (e) => { const v = Object.fromEntries(new FormData(e.target)), body = read(v); await save({ page, kind, points, ...body }); last[kind] = kind === "frame" ? { ...v, formwork: !!v.formwork } : body; d.close(); }) }, body, h("button", { class: "main" }, "Add to BOQ")));
  if (kind === "opening") { // a sill means a window, until a person picks something else
    const f = d.querySelector("form"), pick = f.elements.activity_id; let own = false;
    pick.addEventListener("change", () => (own = true));
    f.elements.sill.addEventListener("input", (e) => { if (!own) pick.value = Number(e.target.value) > 0 ? "ACT-017" : "ACT-016"; });
  }
  d.addEventListener("close", cancel);
}
