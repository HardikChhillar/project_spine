// The sketch with what Spine found drawn over it. A person sets one length, fixes walls and names rooms, then makes the plan.
import { act, api, dialog, field, fill, h, select, toast } from "./ui.js";
import { svg } from "./design.js";

const KINDS = [["living", "Living"], ["living_kitchen", "Living and kitchen"], ["bedroom", "Bedroom"], ["kitchen", "Kitchen"], ["bathroom", "Bathroom"], ["wc", "WC"], ["passage", "Passage"], ["study", "Study"], ["balcony", "Balcony"], ["utility", "Utility"], ["store", "Store"]];
let memo = null;

export function sketchEditor({ s, base, edit, send, done }) {
  const root = h("div", { class: "grid" }), input = h("input", { type: "file", accept: ".png,.jpg,.jpeg,.pdf,.dxf", hidden: true, onchange: act(async () => {
    if (!input.files[0]) return; const f = new FormData(); f.append("file", input.files[0]); toast("Reading the sketch…"); memo = null; await send("/sketch", "POST", f, "Sketch read. Check what was found."); }) });
  const up = (label, cls) => h("button", { class: cls, disabled: !edit, onclick: () => input.click() }, label);
  if (!s.sketch) { fill(root, h("section", { class: "panel" }, h("h2", {}, "Start from a rough sketch"), h("ol", {}, ["Draw walls straight, dark and joined at the corners. Leave gaps for doors.", "Write the room names, and one real length you know.", "Take the photo from straight above, in even light.", "Upload it, set that length, fix what is wrong, then make the plan."].map((x) => h("li", {}, x))), h("p", { class: "dim" }, "PNG, JPEG, PDF or DXF. Slanted and curved walls are not supported yet. iPhone HEIC photos need saving as JPEG first."), h("div", { class: "row" }, input, up("Upload a sketch", "main")))); return root; }

  const r = s.sketch.reading, big = Math.max(...r.walls.map((w) => w.thickness), 1), id = s.sketch.name + r.walls.length + r.width;
  if (memo?.id !== id) memo = { id, scale: r.scale?.mm_per_unit || null, how: r.scale?.basis || "", walls: r.walls.map((w) => ({ p1: w.p1, p2: w.p2, t: w.thickness })), openings: r.openings.map((o) => ({ kind: o.kind, at: o.at, w: o.width, sure: !/check|nothing else/.test(o.basis) })), rooms: r.rooms.map((x) => ({ at: x.at, name: x.name, kind: x.room_kind || "store" })), problems: [], height: 3000 };
  const m = memo; let tool = "pick", from = null;
  const Y = (y) => r.height - y, u = Math.max(r.width, r.height), say = h("p", { class: "note" }), board = h("div", { class: "planbox" });
  const TOOLS = { pick: "Click a wall, opening or name to change or delete it.", scale: "Click the two ends of a length you know.", wall: "Click the two ends of the missing wall.", door: "Click on a wall where the door is.", window: "Click on a wall where the window is.", room: "Click inside a room to name it." };
  const real = (v) => (m.scale ? `${Math.round(v * m.scale)} mm` : "length not set");

  function change(list, i, title, ...more) {
    const d = dialog(title, ...more, h("button", { class: "bad", onclick: () => { list.splice(i, 1); d.close(); draw(); } }, "Delete")); return d;
  }
  const nameRoom = (at, i = null) => { const x = i == null ? { name: "", kind: "bedroom" } : m.rooms[i]; const d = dialog("Room", h("form", { class: "form", onsubmit: (e) => { e.preventDefault(); const v = new FormData(e.target), one = { at, name: v.get("name"), kind: v.get("kind") }; if (i == null) m.rooms.push(one); else m.rooms[i] = one; d.close(); draw(); } }, select("Kind", { name: "kind", value: x.kind }, KINDS), field("Name", { name: "name", required: true, maxLength: 60, value: x.name }), h("button", { class: "main" }, "Save")), i != null && h("button", { class: "bad", onclick: () => { m.rooms.splice(i, 1); d.close(); draw(); } }, "Delete")); };
  const opening = (i) => { const o = m.openings[i], d = change(m.openings, i, o.kind === "door" ? "Door" : "Window", h("form", { class: "form", onsubmit: (e) => { e.preventDefault(); const v = new FormData(e.target); o.kind = v.get("kind"); if (m.scale) o.w = Number(v.get("mm")) / m.scale; o.sure = true; o.main = v.get("main") === "on"; if (o.main) m.openings.forEach((q) => { if (q !== o) q.main = false; }); d.close(); draw(); } }, select("Kind", { name: "kind", value: o.kind }, [["door", "Door"], ["window", "Window"]]), m.scale && field("Width (mm)", { name: "mm", type: "number", min: 300, max: 6000, required: true, value: Math.round(o.w * m.scale) }), h("label", { class: "tick" }, h("input", { type: "checkbox", name: "main", checked: o.main }), " This is the main door"), h("button", { class: "main" }, "Save"))); };

  function click(e) {
    const el = board.querySelector("svg"), q = new DOMPoint(e.clientX, e.clientY).matrixTransform(el.getScreenCTM().inverse()), at = [q.x, r.height - q.y];
    if (tool === "pick") return;
    if (tool === "room") return nameRoom(at);
    if (tool === "door" || tool === "window") { m.openings.push({ kind: tool, at, w: tool === "door" ? 900 / (m.scale || 230 / big) : 1200 / (m.scale || 230 / big), sure: true }); return draw(); }
    if (!from) { from = at; return draw(); }
    const a = from; from = null;
    if (tool === "wall") { const flat = Math.abs(at[0] - a[0]) > Math.abs(at[1] - a[1]); m.walls.push({ p1: a, p2: flat ? [at[0], a[1]] : [a[0], at[1]], t: big / 2 }); return draw(); }
    const px = Math.hypot(at[0] - a[0], at[1] - a[1]); if (px < u / 100) { toast("Click two points further apart", true); return draw(); }
    const d = dialog("How long is that really?", h("form", { class: "form", onsubmit: (ev) => { ev.preventDefault(); const v = new FormData(ev.target), n = Number(v.get("n")); m.scale = n * (v.get("unit") === "ft" ? 304.8 : 1000) / px; m.how = `you set ${n} ${v.get("unit")}`; tool = "pick"; d.close(); draw(); } }, field("Length", { name: "n", type: "number", step: "any", min: 0.1, required: true, autofocus: true }), select("Unit", { name: "unit", value: "ft" }, [["ft", "feet"], ["m", "metres"]]), h("button", { class: "main" }, "Set scale"))); draw();
  }

  function draw() {
    const line = (w, props) => svg("line", { x1: w.p1[0], y1: Y(w.p1[1]), x2: w.p2[0], y2: Y(w.p2[1]), ...props }), f = u / 60;
    const pic = r.image_png_base64 ? svg("image", { href: `data:image/png;base64,${r.image_png_base64}`, x: 0, y: 0, width: r.width, height: r.height, opacity: 0.55 }) : svg("g", { stroke: "#7d93b5", "stroke-width": u / 1500 }, r.backdrop.map(([a, b, c, d]) => svg("line", { x1: a, y1: Y(b), x2: c, y2: Y(d) })));
    fill(board, svg("svg", { viewBox: `0 0 ${r.width} ${r.height}`, class: "plan sketch " + (tool === "pick" ? "" : "aim"), onclick: click }, svg("rect", { x: 0, y: 0, width: r.width, height: r.height, fill: "#fff" }), pic,
      m.walls.map((w, i) => line(w, { class: "sw", "stroke-width": Math.max(w.t * 0.5, u / 300), onclick: (e) => { if (tool !== "pick") return; e.stopPropagation(); const d = change(m.walls, i, `Wall, ${real(Math.hypot(w.p1[0] - w.p2[0], w.p1[1] - w.p2[1]))}`, select("Thickness", { value: thick(w), onchange: (ev) => { w.mm = Number(ev.target.value); d.close(); draw(); } }, [[230, "230 mm, full brick"], [115, "115 mm, half brick"]])); } })),
      m.openings.map((o, i) => svg("circle", { cx: o.at[0], cy: Y(o.at[1]), r: f * 0.55, class: `so ${o.kind}${o.sure ? "" : " ask"}${o.main ? " main" : ""}`, onclick: (e) => { if (tool !== "pick") return; e.stopPropagation(); opening(i); } })),
      m.rooms.map((x, i) => svg("text", { x: x.at[0], y: Y(x.at[1]) + f, "font-size": f, class: "sr", onclick: (e) => { if (tool !== "pick") return; e.stopPropagation(); nameRoom(x.at, i); } }, x.name)),
      from && svg("circle", { cx: from[0], cy: Y(from[1]), r: f * 0.4, fill: "#ff3fc8" }), m.problems.filter((x) => x.at).map((x, i) => svg("text", { x: x.at[0], y: Y(x.at[1]), "font-size": f * 1.6, class: "sp" }, String(m.problems.indexOf(x) + 1)))));
    say.textContent = TOOLS[tool];
    bar.replaceChildren(...[["pick", "Select"], ["scale", m.scale ? "Set length again" : "1. Set a known length"], ["wall", "Add wall"], ["door", "Add door"], ["window", "Add window"], ["room", "Name a room"]].map(([k, t]) => h("button", { class: (tool === k ? "on" : "") + (k === "scale" && !m.scale ? " main" : ""), "aria-pressed": String(tool === k), onclick: () => { tool = k; from = null; draw(); } }, t)));
    const asks = m.openings.filter((o) => !o.sure).length;
    fill(side, h("h2", {}, "What Spine found"), h("p", {}, `${m.walls.length} walls, ${m.openings.filter((o) => o.kind === "door").length} doors, ${m.openings.filter((o) => o.kind === "window").length} windows, ${m.rooms.length} named rooms.`), h("p", { class: m.scale ? "ok" : "warn" }, m.scale ? `Scale: ${m.how}. The drawing is about ${(r.width * m.scale / 1000).toFixed(1)} m across the page.` : "No scale yet. Set one length you know."), asks > 0 && h("p", { class: "warn" }, `${asks} opening(s) with a dashed ring are guesses. Click each one to check it.`), r.notes.map((x) => h("p", { class: "dim" }, x)),
      m.problems.length > 0 && h("div", { class: "note" }, h("strong", {}, "Fix these first"), h("ol", {}, m.problems.map((x) => h("li", {}, x.message)))), field("Room height (mm)", { type: "number", min: 2000, max: 6000, value: m.height, onchange: (e) => { m.height = Number(e.target.value); } }),
      h("button", { class: "main", disabled: !edit || !m.scale, onclick: act(async () => { const ok = m.openings.filter((o) => o.w * m.scale >= 300); done(); const got = await api(`${base}/sketch/build`, "POST", { mm_per_unit: m.scale, height_mm: m.height, walls: m.walls.map((w) => ({ p1: w.p1, p2: w.p2, mm: thick(w) })), openings: ok.map((o) => ({ kind: o.kind, at: o.at, mm: Math.min(6000, Math.round(o.w * m.scale)), main: !!o.main })), rooms: m.rooms.map((x) => ({ at: x.at, name: x.name, room_kind: x.kind })) }); if (got.problems) { m.problems = got.problems; done("sketch"); draw(); toast(`${got.problems.length} thing(s) to fix`, true); } else { m.problems = []; await send("", "GET", undefined, "Plan made from the sketch"); } }) }, "Make the plan"), up("Upload another", ""));
  }
  const thick = (w) => w.mm || (w.t >= big * 0.72 ? 230 : 115), bar = h("div", { class: "tabs" }), side = h("section", { class: "panel" });
  fill(root, input, h("div", { class: "grid hero" }, h("section", { class: "panel" }, h("h2", {}, s.sketch.name), bar, say, board), side)); draw();
  return root;
}
