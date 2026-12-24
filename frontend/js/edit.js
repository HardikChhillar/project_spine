// Editing on the drawing. Every change is a small operation sent to the server, which works out the result or says why not.
import { svg } from "./design.js";
import { field, h, select } from "./ui.js";

const STEP = 50, m = (mm) => `${(mm / 1000).toFixed(2)} m`, feet = (mm) => { const i = Math.round(mm / 25.4); return `${Math.floor(i / 12)}'${i % 12}"`; }, both = (mm) => `${m(mm)} (${feet(mm)})`, snap = (v) => Math.round(v / STEP) * STEP;
const KINDS = [["living", "Living"], ["living_kitchen", "Living and kitchen"], ["bedroom", "Bedroom"], ["kitchen", "Kitchen"], ["bathroom", "Bathroom"], ["wc", "WC only"], ["passage", "Passage"], ["study", "Study"], ["store", "Store or pooja"], ["utility", "Utility"]];
const GROUPS = { Bedroom: ["Double bed", "King bed", "Single bed", "Bunk bed", "Bedside table", "Wardrobe", "Dressing table", "Desk"], Living: ["Sofa", "L-shaped sofa", "Armchair", "Coffee table", "TV unit", "Dining table", "Dining table, 6 seats", "Bookshelf", "Crockery unit", "Shoe rack", "Pooja unit"], Kitchen: ["Kitchen counter", "Kitchen island", "Fridge", "Washing machine"], Bathroom: ["WC", "Wash basin", "Shower", "Bathtub"] };
const STAIRS = ["Dog-legged stairs", "Straight stairs", "L-shaped stairs", "Spiral stairs", "Lift"];
export const FURNITURE = Object.values(GROUPS).flat();
const HELP = { pick: "Drag walls, corners, doors, windows or furniture. Click anything to change it below. Use the round arrow on a selected item to rotate it.", wall: "Press where the wall starts and drag to where it ends. Reach both sides of a room to divide it.", door: "Click the wall where the door should go.", window: "Click an outside wall where the window should go.", corner: "Drag a dot anywhere, even at an angle. This makes slanted walls." };
let focus = null; // what the keyboard was moving, so focus returns after a redraw

export function toolbar(keep, draw) {
  const set = (t) => () => { keep.tool = t; keep.pick = null; draw(); }, on = (t) => ({ class: "small" + (keep.tool === t ? " on" : ""), "aria-pressed": String(keep.tool === t), onclick: set(t) });
  return h("div", { class: "tools" }, h("div", { class: "row" }, h("button", on("pick"), "Move & select"), h("button", on("wall"), "Add wall"), h("button", on("door"), "Add door"), h("button", on("window"), "Add window"),
    h("select", { "aria-label": "Add furniture", class: FURNITURE.includes(keep.tool) ? "on" : "", onchange: (e) => set(e.target.value || "pick")() }, h("option", { value: "" }, "Add furniture…"), Object.entries(GROUPS).map(([g, list]) => h("optgroup", { label: g }, list.map((f) => h("option", { value: f, selected: keep.tool === f }, f))))),
    h("select", { "aria-label": "Add stairs or a lift", class: STAIRS.includes(keep.tool) ? "on" : "", onchange: (e) => set(e.target.value || "pick")() }, h("option", { value: "" }, "Add stairs or lift…"), STAIRS.map((f) => h("option", { value: f, selected: keep.tool === f }, f))), h("button", on("corner"), "Slant a corner")), h("p", { class: "dim" }, HELP[keep.tool] || (STAIRS.includes(keep.tool) && keep.tool !== "Lift" ? `Click in a room to place: ${keep.tool.toLowerCase()}. The steps are worked out from your wall height.` : 0) || `Click in a room to place: ${keep.tool.toLowerCase()}.`));
}

export function editLayer(plan, { X, Y, size, backX, backY }, { keep, run, redraw }) {
  const H = plan.handles, ghost = svg("g", { class: "ghost" }), root = svg("g", {}), tool = keep.tool, picked = (id) => keep.pick?.id === id, of = (id) => H.lines.find((l) => l.wall === id);
  const across = (l, at, mid) => (l.axis === 0 ? [X(at), Y(mid)] : [X(mid), Y(at)]), pick = (p) => { keep.pick = p; redraw(); };
  const line = (a, b, cls, more = {}) => svg("line", { x1: X(a[0]), y1: Y(a[1]), x2: X(b[0]), y2: Y(b[1]), class: cls, ...more });
  const label = (x, y, text, turn, stop) => svg("text", { x, y, "font-size": size * 1.05, class: "live" + (stop ? " stop" : ""), transform: turn ? `rotate(-90 ${x} ${y})` : null }, text);
  const clamp = (l, mm) => { const v = snap(mm); return v < l.low ? Math.ceil(l.low / STEP) * STEP || 0 : v > l.high ? Math.floor(l.high / STEP) * STEP || 0 : v; };

  // follow one pointer. `move(dx, dy, x, y)` gets plan millimetres; `drop(moved)` runs at the end; Escape cancels.
  function follow(e, move, drop) {
    if (e.button > 0) return;
    e.preventDefault(); e.stopPropagation();
    const box = root.ownerSVGElement, inv = box.getScreenCTM().inverse(), at = (ev) => { const q = new DOMPoint(ev.clientX, ev.clientY).matrixTransform(inv); return [backX(q.x), backY(q.y)]; }, from = at(e), id = e.pointerId;
    let moved = false;
    const go = (ev) => { if (ev.pointerId !== id) return; if (!moved && Math.hypot(ev.clientX - e.clientX, ev.clientY - e.clientY) < 4) return; moved = true; box.classList.add("dragging"); const q = at(ev); move(q[0] - from[0], q[1] - from[1], q[0], q[1]); };
    const end = (ev) => { if (ev.type === "keydown" ? ev.key !== "Escape" : ev.pointerId !== id) return; for (const [n, f] of on) removeEventListener(n, f); box.classList.remove("dragging"); ghost.replaceChildren(); if (ev.type === "pointerup") { focus = null; drop(moved, from); } };
    const on = [["pointermove", go], ["pointerup", end], ["pointercancel", end], ["keydown", end]]; for (const [n, f] of on) addEventListener(n, f);
  }
  const keys = (el, id, step) => { el.addEventListener("keydown", (e) => { const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowDown: [0, -1], ArrowUp: [0, 1] }[e.key]; const op = d && step(...d); if (op) { e.preventDefault(); focus = id; run([op]); } else if (e.key === "Enter" || e.key === " ") { e.preventDefault(); el.dispatchEvent(new CustomEvent("choose")); } }); if (focus === id) requestAnimationFrame(() => el.focus({ preventScroll: true })); return el; };

  // straight walls: live lengths of every room beside them
  function show(moves) {
    ghost.replaceChildren(...moves.flatMap(([l, by], n) => {
      const other = moves[1 - n], at = l.at + by, [x1, y1] = across(l, at, l.a), [x2, y2] = across(l, at, l.b), stop = by !== 0 && (by - STEP < l.low || by + STEP > l.high), parts = [svg("line", { x1, y1, x2, y2, class: "moving" + (stop ? " stop" : "") })];
      for (const r of l.rooms) {
        const mid = r.mid + (other && other[0].rooms.some((q) => q.name === r.name) ? other[1] / 2 : 0), [a, b] = across(l, r.far, mid), [c, d] = across(l, at, mid), v = r.size + by * r.side, off = l.axis === 0 ? size * 1.5 : 0;
        parts.push(svg("line", { x1: a, y1: b + off, x2: c, y2: d + off, class: "measure" }), l.axis === 0 ? label((a + c) / 2, b + off - 70, both(v), false, stop) : label(a - 70, (b + d) / 2, both(v), true, stop));
      }
      if (l.outer) { const v = l.outer + by * l.rooms[0].side; parts.push(l.axis === 0 ? label((x1 + x2) / 2, Math.min(y1, y2) - size * 1.2, `Outside ${m(v)}`) : label((x1 + x2) / 2, y1 + (l.rooms[0].side === 1 ? -size * 1.2 : size * 2.2), `Outside ${m(v)}`)); }
      return parts;
    }));
  }
  function wallDrag(e, lines) {
    let moves = lines.map((l) => [l, 0]);
    follow(e, (dx, dy) => { moves = lines.map((l) => [l, clamp(l, l.axis === 0 ? dx : dy)]); show(moves); }, (moved, at) => {
      const ops = moves.filter(([, by]) => by).map(([l, by]) => ({ do: "move", wall: l.wall, by }));
      if (moved && ops.length) run(ops); else if (!moved && lines.length === 1) pick({ type: "wall", id: nearWall(...at).id, at: at.map(Math.round) });
    });
  }
  const along = (w, x, y) => { const L = w.length, u = [(w.p2[0] - w.p1[0]) / L, (w.p2[1] - w.p1[1]) / L], t = Math.min(L, Math.max(0, (x - w.p1[0]) * u[0] + (y - w.p1[1]) * u[1])); return [t, Math.hypot(w.p1[0] + u[0] * t - x, w.p1[1] + u[1] * t - y), u]; };
  const nearWall = (x, y) => H.walls.map((w) => [along(w, x, y)[1], w]).sort((a, b) => a[0] - b[0])[0][1];

  const rooms = H.shapes.map((r) => svg("polygon", { points: r.points.map(([x, y]) => `${X(x)},${Y(y)}`).join(" "), class: "pickroom" + (picked(r.id) ? " on" : ""), onclick: () => pick({ type: "room", id: r.id }) }));
  if (tool !== "pick") { root.append(...(tool === "corner" ? corners() : [cover()]), ghost); return root; }

  const things = H.furniture.map((f) => {
    const [a, b, c, d] = f.rect, el = svg("rect", { x: X(a), y: Y(d), width: c - a, height: d - b, class: "thing" + (picked(f.id) ? " on" : ""), tabindex: 0, role: "button", "aria-label": f.name, onchoose: () => pick({ type: "furniture", id: f.id }), onpointerdown: (e) => { let v = [0, 0]; follow(e, (dx, dy) => { v = [snap(dx), snap(dy)]; ghost.replaceChildren(svg("rect", { x: X(a + v[0]), y: Y(d + v[1]), width: c - a, height: d - b, class: "box" }), label(X((a + c) / 2 + v[0]), Y(d + v[1]) - 90, f.name)); }, (moved) => (moved && (v[0] || v[1]) ? run([{ do: "furniture_move", id: f.id, dx: v[0], dy: v[1] }]) : pick({ type: "furniture", id: f.id }))); } });
    el.addEventListener("keydown", (e) => { if (e.key.toLowerCase() === "r" && !e.metaKey && !e.ctrlKey && !e.altKey) { e.preventDefault(); focus = f.id; run([{ do: "furniture_move", id: f.id, turn: true }]); } });
    return keys(el, f.id, (dx, dy) => ({ do: "furniture_move", id: f.id, dx: dx * STEP, dy: dy * STEP }));
  });
  // The round arrow on the selected item.
  const spinner = (f) => { const wide = f.rect[2] - f.rect[0], small = Math.min(wide, f.rect[3] - f.rect[1]) < 800, x = X((f.rect[0] + f.rect[2]) / 2) + (small ? wide / 2 + 260 : 0), y = Y((f.rect[1] + f.rect[3]) / 2), go = (e) => { e.preventDefault(); e.stopPropagation(); run([{ do: "furniture_move", id: f.id, turn: true }]); }; return svg("g", { class: "spin", tabindex: 0, role: "button", "aria-label": `Rotate ${f.name}`, onpointerdown: (e) => e.stopPropagation(), onclick: go, onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") go(e); } }, svg("circle", { cx: x, cy: y, r: 190 }), svg("text", { x, y: y + 85, "font-size": 270, "text-anchor": "middle" }, "⟲")); };
  const bars = H.lines.map((l) => {
    const [x1, y1] = across(l, l.at, l.a), [x2, y2] = across(l, l.at, l.b), names = [...new Set(l.rooms.map((r) => r.name))].join(", ");
    const bar = svg("line", { x1, y1, x2, y2, class: `grab ${l.axis === 0 ? "ew" : "ns"}`, tabindex: 0, role: "button", "aria-label": `${l.axis === 0 ? "Upright" : "Level"} wall beside ${names}`, onpointerdown: (e) => wallDrag(e, [l]), onfocus: () => { if (bar.matches(":focus-visible")) show([[l, 0]]); }, onblur: () => ghost.replaceChildren(), onchoose: () => { const mid = l.axis === 0 ? [l.at, l.rooms[0].mid] : [l.rooms[0].mid, l.at]; pick({ type: "wall", id: nearWall(...mid).id, at: mid }); } });
    return keys(bar, l.wall, (dx, dy) => { const by = clamp(l, (l.axis === 0 ? dx : dy) * STEP); return by ? { do: "move", wall: l.wall, by } : null; });
  });
  const loose = H.loose.map((w) => { // slanted or free-standing
    const n = w.normal, bar = line(w.p1, w.p2, "grab any", { tabindex: 0, role: "button", "aria-label": "Slanted or free wall", onchoose: () => pick({ type: "wall", id: w.wall, at: [(w.p1[0] + w.p2[0]) / 2, (w.p1[1] + w.p2[1]) / 2].map(Math.round) }), onpointerdown: (e) => { let by = 0; follow(e, (dx, dy) => { by = snap(dx * n[0] + dy * n[1]); const q = (p) => [p[0] + n[0] * by, p[1] + n[1] * by]; ghost.replaceChildren(line(q(w.p1), q(w.p2), "moving"), label(X((w.p1[0] + w.p2[0]) / 2 + n[0] * by), Y((w.p1[1] + w.p2[1]) / 2 + n[1] * by) - 120, `Moved ${m(Math.abs(by))}`)); }, (moved, at) => (moved && by ? run([{ do: "move", wall: w.wall, by }]) : pick({ type: "wall", id: w.wall, at: at.map(Math.round) }))); } });
    return keys(bar, w.wall, (dx, dy) => { const by = Math.sign(dx * n[0] + dy * n[1]) * STEP; return by ? { do: "move", wall: w.wall, by } : null; });
  });
  const holes = H.openings.map((o) => {
    const at = (t) => [o.p1[0] + o.unit[0] * t, o.p1[1] + o.unit[1] * t], half = o.width / 2, good = (t) => { const s = o.free.filter(([a, b]) => b - a >= o.width).map(([a, b]) => Math.min(b - half, Math.max(a + half, t))); return s.length ? s.sort((a, b) => Math.abs(a - t) - Math.abs(b - t))[0] : o.offset; };
    const el = line(at(o.offset - half), at(o.offset + half), "hole" + (picked(o.id) ? " on" : ""), { tabindex: 0, role: "button", "aria-label": `${o.name}, ${m(o.width)} wide`, onchoose: () => pick({ type: "opening", id: o.id }), onpointerdown: (e) => { let t = o.offset; follow(e, (dx, dy) => { t = good(o.offset + snap(dx * o.unit[0] + dy * o.unit[1])); const lane = o.free.find(([a, b]) => t >= a && t <= b), c = at(t), up = Math.abs(o.unit[1]) > 0.5; ghost.replaceChildren(line(at(t - half), at(t + half), "moving"), label(X(c[0]) + (up ? size * 1.6 : 0), Y(c[1]) - (up ? 0 : size * 1.2), lane ? `${m(t - half - lane[0])} | ${m(lane[1] - t - half)}` : m(o.width), up)); }, (moved) => (moved && Math.round(t) !== o.offset ? run([{ do: "slide", id: o.id, by: Math.round(t - o.offset) }]) : pick({ type: "opening", id: o.id }))); } });
    return keys(el, o.id, (dx, dy) => { const d = Math.sign(dx * o.unit[0] + dy * o.unit[1]) * STEP, t = d && Math.round(good(o.offset + d)); return d && t !== o.offset ? { do: "slide", id: o.id, by: t - o.offset } : null; });
  });
  const dots = H.dots.map((d) => svg("circle", { cx: X(d.x), cy: Y(d.y), r: 120, class: "corner", onpointerdown: (e) => wallDrag(e, [of(d.v), of(d.h)]) }));
  const w = keep.pick?.type === "wall" && H.walls.find((x) => picked(x.id));
  root.append(...rooms, ...(w ? [line(w.p1, w.p2, "chosen")] : []), ...things, ...bars, ...loose, ...holes, ...dots, ...H.furniture.filter((f) => picked(f.id)).map(spinner), ghost);
  return root;

  // ---------------------------------------------------------------- tools that add
  function corners() {
    const seen = new Set();
    return H.walls.flatMap((w) => [w.p1, w.p2]).filter((p) => { const k = p.join(); return !seen.has(k) && seen.add(k); }).map((p) => svg("circle", { cx: X(p[0]), cy: Y(p[1]), r: 150, class: "corner free", onpointerdown: (e) => { let v = [0, 0]; const ends = H.walls.filter((w) => String(w.p1) === String(p) || String(w.p2) === String(p)).map((w) => (String(w.p1) === String(p) ? w.p2 : w.p1)); follow(e, (dx, dy) => { v = [snap(dx), snap(dy)]; const q = [p[0] + v[0], p[1] + v[1]]; ghost.replaceChildren(...ends.flatMap((o) => [line(o, q, "moving"), label(X((o[0] + q[0]) / 2), Y((o[1] + q[1]) / 2) - 90, m(Math.hypot(o[0] - q[0], o[1] - q[1])))])); }, () => { if (v[0] || v[1]) run([{ do: "corner", x: p[0], y: p[1], dx: v[0], dy: v[1] }]); }); } }));
  }
  function cover() {
    const b = plan.derived.bbox, el = svg("rect", { x: X(b[0]) - 800, y: Y(b[3]) - 800, width: b[2] - b[0] + 1600, height: b[3] - b[1] + 1600, class: "cover " + (tool === "wall" ? "draw" : "put") });
    el.addEventListener("pointerdown", (e) => {
      let to = null;
      follow(e, (dx, dy, x, y) => { if (tool !== "wall") return; const a = [x - dx, y - dy]; to = Math.abs(dx) < Math.abs(dy) * 0.12 ? [a[0], y] : Math.abs(dy) < Math.abs(dx) * 0.12 ? [x, a[1]] : [x, y]; ghost.replaceChildren(line(a, to, "moving"), label(X((a[0] + to[0]) / 2), Y((a[1] + to[1]) / 2) - 120, both(Math.hypot(to[0] - a[0], to[1] - a[1])))); }, async (moved, at) => {
        if (tool === "wall") { if (to) { const had = new Set(H.shapes.map((r) => r.id)); await run([{ do: "wall_add", x1: Math.round(at[0]), y1: Math.round(at[1]), x2: Math.round(to[0]), y2: Math.round(to[1]) }]); const now = keep.draft?.plan?.handles.shapes.find((r) => !had.has(r.id)); if (now && had.size < keep.draft.plan.handles.shapes.length) { keep.tool = "pick"; pick({ type: "room", id: now.id }); } } return; }
        if (tool === "door" || tool === "window") { const w = nearWall(...at), [t, d] = along(w, ...at); if (d < 700) run([{ do: "opening_add", what: tool, wall: w.id, offset: Math.round(t), width: tool === "door" ? 800 : 1200 }]); return; }
        run([{ do: "furniture_add", what: tool, x: Math.round(at[0]), y: Math.round(at[1]) }]);
      });
    });
    return el;
  }
}

// ---------------------------------------------------------------- exact values for whatever is selected
export function inspector(plan, keep, run, draw) {
  const H = plan.handles, p = keep.pick, k = keep.unit === "ft" ? 304.8 : 1000, show = (mm) => +(mm / k).toFixed(keep.unit === "ft" ? 2 : 3), mmOf = (v) => Math.round(Number(v) * k), u = keep.unit === "ft" ? "ft" : "m";
  const unit = select("Unit", { name: "unit", value: keep.unit, onchange: (e) => { keep.unit = e.target.value; draw(); } }, [["ft", "feet"], ["m", "metres"]]);
  const num = (label, name, mm) => field(`${label} (${u})`, { name, type: "number", step: "any", min: 0.1, value: show(mm), required: true });
  const form = (title, parts, ops, ...buttons) => h("form", { class: "inspect", onsubmit: (e) => { e.preventDefault(); const v = new FormData(e.target), list = ops(v); if (list.length) run(list); } }, h("div", { class: "row" }, h("h3", {}, title), h("span", { class: "sp" }), h("button", { class: "small", type: "button", onclick: () => { keep.pick = null; draw(); } }, "Close")), h("div", { class: "form" }, ...parts), h("div", { class: "row" }, h("button", { class: "main small" }, "Apply"), ...buttons));
  const b = (text, op, cls = "") => h("button", { class: "small " + cls, type: "button", onclick: () => { if (op.do === "remove" || op.do === "wall_remove") keep.pick = null; run([op]); } }, text);
  const changed = (v, name, was) => v.get(name) != null && Math.abs(Number(v.get(name)) - show(was)) > 1e-6;

  if (p?.type === "room") {
    const r = H.shapes.find((x) => x.id === p.id); if (!r) return null; const [w, d] = H.rooms[r.id], out = r.kind === "balcony";
    return form(r.name, [field("Name", { name: "name", value: r.name, maxLength: 40, required: true }), !out && select("Used as", { name: "kind", value: r.kind }, KINDS), r.box ? num("Inside width, left to right", "w", w) : h("p", { class: "dim" }, "Not a plain rectangle. Drag its walls to resize."), r.box && num("Inside depth, top to bottom", "d", d), unit], (v) => {
      const list = [], name = v.get("name").trim(), kind = v.get("kind");
      if (name !== r.name || (kind && kind !== r.kind)) list.push({ do: "room_set", room: r.id, ...(name !== r.name ? { name } : {}), ...(kind && kind !== r.kind ? { kind } : {}) });
      if (r.box && (changed(v, "w", w) || changed(v, "d", d))) list.push({ do: "room_size", room: r.id, ...(changed(v, "w", w) ? { x: mmOf(v.get("w")) } : {}), ...(changed(v, "d", d) ? { y: mmOf(v.get("d")) } : {}) });
      return list;
    }, out ? b("Remove balcony", { do: "remove", id: r.id }, "bad") : b("Add a balcony", { do: "balcony", room: r.id }));
  }
  if (p?.type === "opening") {
    const o = H.openings.find((x) => x.id === p.id); if (!o) return null; const door = o.kind === "door";
    return form(o.name[0].toUpperCase() + o.name.slice(1), [num("Width", "w", o.width), num("Height", "h", o.height), !door && num("Height above floor", "s", o.sill), unit], (v) => { const op = { do: "opening_set", id: o.id, ...(changed(v, "w", o.width) ? { width: mmOf(v.get("w")) } : {}), ...(changed(v, "h", o.height) ? { height: mmOf(v.get("h")) } : {}), ...(!door && changed(v, "s", o.sill) ? { sill: mmOf(v.get("s")) } : {}) }; return Object.keys(op).length > 2 ? [op] : []; },
      door && b("Swap hinge side", { do: "opening_set", id: o.id, hinge: true }), door && b("Open the other way", { do: "opening_set", id: o.id, swing: true }), b(`Remove ${o.kind}`, { do: "remove", id: o.id }, "bad"));
  }
  if (p?.type === "wall") {
    const w = H.walls.find((x) => x.id === p.id); if (!w) return null;
    return h("div", { class: "inspect" }, h("div", { class: "row" }, h("h3", {}, w.low ? "Balcony parapet" : w.outside ? "Outside wall" : "Inside wall"), h("span", { class: "dim" }, `${both(w.length)} long, ${w.thickness} mm thick`), h("span", { class: "sp" }), h("button", { class: "small", onclick: () => { keep.pick = null; draw(); } }, "Close")),
      h("div", { class: "row" }, !w.low && b(w.thickness < 200 ? "Make it 230 mm" : "Make it 115 mm", { do: "wall_thick", wall: w.id, mm: w.thickness < 200 ? 230 : 115 }), !w.outside && b(w.low ? "Remove balcony" : "Remove wall here", { do: "wall_remove", x: p.at[0], y: p.at[1] }, "bad")), !w.outside && !w.low && h("p", { class: "dim" }, "Removing it joins the two rooms. A structural engineer must agree before a real wall is taken out."));
  }
  if (p?.type === "furniture") {
    const f = H.furniture.find((x) => x.id === p.id); if (!f) return null;
    const [w, d] = [f.rect[2] - f.rect[0], f.rect[3] - f.rect[1]], s = f.stairs;
    return form(f.name, [num("Width, left to right", "w", w), num("Depth, top to bottom", "d", d), unit, s && h("p", { class: (s.warn.length ? "warn" : "dim") + " wide" }, `${s.risers} risers of ${s.riser} mm, treads ${s.tread} mm, ${s.width} mm wide.` + (s.warn.length ? ` Check: ${s.warn.join("; ")}.` : ""))], (v) => (changed(v, "w", w) || changed(v, "d", d) ? [{ do: "furniture_size", id: f.id, w: changed(v, "w", w) ? mmOf(v.get("w")) : w, d: changed(v, "d", d) ? mmOf(v.get("d")) : d }] : []),
      b("⟲ Rotate", { do: "furniture_move", id: f.id, turn: true }), (s || f.name === "L-shaped sofa") && b(s ? "Start on the other side" : "Mirror", { do: "furniture_flip", id: f.id }), b("Remove", { do: "remove", id: f.id }, "bad"));
  }
  return h("details", { class: "inspect" }, h("summary", {}, "Whole plan: mirror, turn, wall height"), h("div", { class: "row" }, b("Mirror left to right", { do: "turn", how: "left_right" }), b("Mirror top to bottom", { do: "turn", how: "top_bottom" }), b("Quarter turn", { do: "turn", how: "quarter" })), h("form", { class: "row", onsubmit: (e) => { e.preventDefault(); run([{ do: "height", mm: mmOf(new FormData(e.target).get("t")) }]); } }, num("Wall height", "t", H.height), unit, h("button", { class: "small" }, "Set height")));
}
