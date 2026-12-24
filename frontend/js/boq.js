import { clientBoq } from "./clientboq.js";
import { act, api, dialog, field, h, money, num, rough, select, table, toast } from "./ui.js";
import { openSheet } from "./sheet.js";
import { floorsPanel } from "./floors.js";
import { TRADE } from "./tower3d.js";
import { SIMPLE, simpleForm } from "./simple.js";

// Page pictures and what was read on them are kept while the app is open, so an edit never loads the sheet again.
const pics = new Map(), reads = new Map();
function picture(url) {
  if (!pics.has(url)) {
    const p = fetch(url).then(async (r) => {
      if (!r.ok) throw new Error();
      const img = new Image(); img.src = URL.createObjectURL(await r.blob()); await img.decode(); URL.revokeObjectURL(img.src);
      return { img, real: img.width / Number(r.headers.get("x-page-width")) };
    });
    p.catch(() => pics.delete(url)); pics.set(url, p);
    if (pics.size > 6) pics.delete(pics.keys().next().value);
  }
  return pics.get(url);
}

const UNITS = [["cum", "cum (volume)"], ["sqm", "sqm (area)"], ["m", "m (length)"], ["kg", "kg"], ["nos", "nos (count)"]];
// Each tool measures one unit only. `draw` is the shape; `fits` narrows sqm work to what that shape can describe.
const TOOLS = {
  length: { draw: "line", unit: "m", label: "Length", tag: "m", help: "Click along the length, then Finish" },
  area: { draw: "area", unit: "sqm", label: "Area", tag: "m²", help: "Click each corner, then Finish" },
  count: { draw: "count", unit: "nos", label: "Count", tag: "nos", help: "Click each one, then Finish" },
  face: { draw: "line", unit: "sqm", fits: (a) => a.formula.includes("H"), label: "Wall face", tag: "m²", help: "Click along the wall, then Finish. You enter its height next" },
  run: { draw: "line", unit: "cum", label: "Wall or beam", tag: "m³", help: "Click along the wall or beam, then Finish" },
  block: { draw: "area", unit: "cum", label: "Slab or footing", tag: "m³", help: "Click each corner of its outline, then Finish" },
  bars: { draw: "line", unit: "kg", label: "Steel bar", tag: "kg", help: "Click along one bar, then Finish" },
};
const hit = (a, q) => { const all = `${a.name} ${a.spec} ${a.also} ${a.domain}`.toLowerCase(); return q.toLowerCase().split(/\s+/).every((w) => all.includes(w)); };
const byDomain = (list, value) => [...new Set(list.map((a) => a.domain))].map((d) => h("optgroup", { label: d }, list.filter((a) => a.domain === d).map((a) => h("option", { value: a.activity_id, selected: a.activity_id === value }, a.name))));
const keep = { tab: "drawing", page: 0, zoom: 1.2, show: true, more: false };
export const openAt = (page) => Object.assign(keep, { tab: "drawing", page });
export const openTab = (tab) => (keep.tab = tab);

const why = (r) => r.status === "error" ? "A size is missing or the sum cannot be done. Edit the item." : r.note.includes("too close") ? "More than one kind of work fits. Choose the right one."
  : r.note.includes("does not state") ? "The text leaves out a detail, such as the grade or mix. Check the choice." : "No confident match. Choose the work yourself.";

export function boqView(ctx, state) {
  const { pid, catalog, can } = ctx, base = `/projects/${pid}/boq`, edit = can("boq.edit");
  const root = h("div", { class: "grid" });
  const names = Object.fromEntries(catalog.map((a) => [a.activity_id, a.name]));
  const send = async (path, method, body, said) => { state = await api(base + path, method, body); if (said) toast(said); draw(); };
  const undoLast = act(async () => { const what = state.undo; await send("/undo", "POST", { rev: state.rev }, `Undone: ${what}`); });
  const undoTitle = () => (state.undo ? `Take back: ${state.undo}` : "Nothing to undo");
  const upload = (path, accept, label) => {
    const input = h("input", { type: "file", accept, hidden: true, onchange: act(async () => {
      if (!input.files[0]) return;
      const f = new FormData(); f.append("file", input.files[0]);
      if (path === "/drawing" && state.drawing && !confirm("Replace the drawing? Items marked on the old one will be removed.")) return;
      keep.page = 0; await send(path, "POST", f, "Uploaded"); }) });
    return [input, h("button", { disabled: !edit, onclick: () => input.click() }, label)];
  };
  const find = (id) => catalog.find((a) => a.activity_id === id);
  // Work the client asked for comes first in every list.
  const asked = () => new Set((state.client_boq?.rows || []).flatMap((r) => r.parts.map((p) => p.activity_id)));
  const works = (list, value) => { const w = asked(), top = list.filter((a) => w.has(a.activity_id)); return [top.length > 0 && h("optgroup", { label: "In the client's BOQ" }, top.map((a) => h("option", { value: a.activity_id }, a.name))), ...byDomain(list, value)].filter(Boolean); };
  const sheetOf = (id) => act(() => openSheet(pid, id, can));

  function itemDialog(m = {}) {
    const f = (l, n, v) => field(l, { name: n, type: "number", step: "any", min: 0, value: v ?? "" });
    const pickWork = h("select", { name: "activity_id" }), fixedNote = h("p", { class: "dim full" });
    const unitBox = select("Measured in", { name: "measure_as", value: m.measure_as || "cum" }, UNITS, "wide"), unit = unitBox.querySelector("select");
    const fill = (value) => { pickWork.replaceChildren(h("option", { value: "" }, "Let the engine match it"), ...works(catalog.filter((a) => a.unit === unit.value), value)); fix(); };
    const fix = () => { const a = find(pickWork.value), b = pickWork.closest("form")?.querySelector("[name=breadth]"); if (!b) return; if (b.readOnly) b.value = ""; b.readOnly = !!a?.fixed_breadth; if (a?.fixed_breadth) b.value = a.fixed_breadth; fixedNote.textContent = a ? `${a.spec}.` + (a.fixed_breadth ? ` The ${a.fixed_breadth} m breadth is fixed by this activity.` : "") : ""; };
    unit.onchange = () => fill(""); pickWork.onchange = fix;
    const d = dialog(m.item_id ? `Edit ${m.item_id}` : "Add a measurement", h("form", { onsubmit: act(async (e) => {
      const v = Object.fromEntries(new FormData(e.target)), n = (k) => (v[k] === "" ? null : Number(v[k]));
      await send(m.item_id ? `/items/${encodeURIComponent(m.item_id)}` : "/items", m.item_id ? "PUT" : "POST", { item_id: m.item_id || "", description: v.description,
        measure_as: v.measure_as, element_type: m.element_type || null, nos: n("nos") ?? 1, length: n("length"), breadth: n("breadth"), height: n("height"), dia_mm: n("dia_mm"),
        sides: n("sides"), deduct: !!v.deduct, activity_id: v.activity_id || null }, "Saved"); d.close(); }) },
      h("div", { class: "form" }, field("Description", { name: "description", required: true, value: m.description || "", placeholder: "e.g. 12mm cement plaster 1:6" }, "full"),
        unitBox, h("label", { class: "wide" }, "Activity (same unit only)", pickWork), fixedNote,
        f("Number", "nos", m.nos ?? 1), f("Length (m)", "length", m.length), f("Breadth (m)", "breadth", m.breadth), f("Height (m)", "height", m.height),
        f("Bar dia (mm)", "dia_mm", m.dia_mm), field("Sides", { name: "sides", type: "number", min: 1, max: 10, value: m.sides ?? "" })),
      h("label", { class: "check" }, h("input", { type: "checkbox", name: "deduct", checked: !!m.deduct }), "Deduct this (a door, window or opening)"),
      h("button", { class: "main" }, "Save")));
    fill(state.overrides[m.item_id] || "");
  }

  // ---------------------------------------------------------------- drawing
  function drawing(again) {
    if (!state.drawing) return h("section", { class: "panel" }, h("h2", {}, "Start with a drawing"), h("p", { class: "dim" }, "Upload a PDF plan, or try the sample. You can also skip this and type measurements in."),
      h("div", { class: "row" }, upload("/drawing", ".pdf", "Upload PDF"), h("button", { class: "main", disabled: !edit, onclick: act(() => send("/drawing/sample", "POST")) }, "Use the sample drawing")));
    keep.page = Math.min(keep.page, state.drawing.pages - 1);
    const page = keep.page, z = keep.zoom, scale = state.scales[page], canvas = h("canvas", { "aria-label": "Drawing" }), g = canvas.getContext("2d");
    const hint = h("span", { class: "dim" }), done = h("button", { class: "main", hidden: true, onclick: () => finish() }, "Finish shape");
    let tool = null, pts = [], img = null, real = z, seen = null, corners = [], near = null;  // `real` is pixels for one point; the server may lower the zoom on huge sheets
    canvas.style.minHeight = "50vh";
    picture(`/api${base}/page/${page}?zoom=${z}&file=${state.drawing.file}`).then((p) => { ({ img, real } = p); canvas.style.minHeight = ""; canvas.width = img.width; canvas.height = img.height; paint(); look(); }).catch(() => toast("The page could not be shown", true));
    // Corners read from the drawing make clicks exact: a click close to one lands on it.
    const readKey = `${state.drawing.file}/${page}/${state.scales[page]}`;
    const readNow = reads.get(readKey) || api(`/projects/${pid}/sheets/${page}`).then((r) => { if (r.read) reads.set(readKey, Promise.resolve(r)); return r; });
    const exact = h("span", { class: "row" });
    readNow.then((r) => {
      if (!r.read) return; seen = r;
      const k = r.scale?.mm_per_point / 1000, off = scale ? 100 * (scale / k - 1) : null;
      if (k && (off == null || Math.abs(off) >= 0.3)) exact.append(h("span", { class: "dim" }, off == null ? "" : `This scale is ${num(Math.abs(off))}% ${off > 0 ? "too long" : "too short"}.`), h("button", { class: "small main", disabled: !edit, title: "Worked out from the grid distances and column sizes on this sheet", onclick: act(async () => { if (marks && scale && !confirm("Shapes you drew on this page will be measured again, so their quantities will change. Go on?")) return; await send("/scale", "POST", { page, ratio_scale: k }, "Exact scale set"); }) }, "Use the exact scale")); corners = [...(r.columns || []).flatMap((c) => [...c.poly, [c.poly.reduce((a, q) => a + q[0], 0) / c.poly.length, c.poly.reduce((a, q) => a + q[1], 0) / c.poly.length]]), ...(r.walls || []).flatMap((w) => w.points), ...(r.openings || []).flatMap((o) => o.points), ...(r.rooms || []).flatMap((o) => o.poly)]; paint(); look(); }).catch(() => {});
    // Open on the plan itself, and stay where the person was after each edit.
    const sheetBox = h("div", { class: "sheet", onscroll: () => { if (img && canvas.isConnected) keep.at = { page, x: (sheetBox.scrollLeft + sheetBox.clientWidth / 2) / real, y: (sheetBox.scrollTop + sheetBox.clientHeight / 2) / real }; } }, canvas);
    let looked = false;
    function look() {
      const ring = seen?.plate?.poly; if (!img || looked) return;
      const at = keep.at?.page === page ? keep.at : ring && { x: ring.reduce((a, q) => a + q[0], 0) / ring.length, y: ring.reduce((a, q) => a + q[1], 0) / ring.length };
      if (at) { looked = true; const { x, y } = at; sheetBox.scrollTo(x * real - sheetBox.clientWidth / 2, y * real - sheetBox.clientHeight / 2); }
    }
    const snap = (q) => { let best = null, far = 9 / real; for (const c of corners) { const d = Math.hypot(c[0] - q[0], c[1] - q[1]); if (d < far) [best, far] = [c, d]; } return best; };
    const path = (points, close) => { g.beginPath(); points.forEach(([x, y], i) => g[i ? "lineTo" : "moveTo"](x * real, y * real)); if (close) g.closePath(); };
    function shape(kind, points, colour, label) {
      g.strokeStyle = g.fillStyle = colour; g.lineWidth = 2;
      if (kind === "count" || points.length === 1) points.forEach(([x, y]) => { g.beginPath(); g.arc(x * real, y * real, 6, 0, 7); g.fill(); });
      else { path(points, kind === "area"); if (kind === "area") { g.globalAlpha = 0.15; g.fill(); g.globalAlpha = 1; } g.stroke(); }
      if (label) tagAt(label, points[0]);
    }
    function group(a, colour) {  // one item drawn in many places, such as every 230 mm wall of a floor
      g.strokeStyle = g.fillStyle = colour; g.lineWidth = a.kind === "lines" ? Math.max(2, 1.6 * real) : 1.5;
      g.beginPath();
      for (const p of a.parts) { if (a.kind === "points") { g.moveTo(p[0][0] * real + 6, p[0][1] * real); g.arc(p[0][0] * real, p[0][1] * real, 6, 0, 7); } else { p.forEach(([x, y], i) => g[i ? "lineTo" : "moveTo"](x * real, y * real)); if (a.kind === "areas") g.closePath(); } }
      if (a.kind !== "lines") { g.globalAlpha = a.kind === "points" ? 0.8 : a.group === "Frame" && a.parts.length > 1 ? 0.7 : 0.1; g.fill(); }
      g.globalAlpha = 0.75; if (a.kind !== "points") g.stroke(); g.globalAlpha = 1;
    }
    function tagAt(label, at) { { g.font = "600 12px system-ui"; const [x, y] = at, w = g.measureText(label).width; g.fillStyle = "#050914d9"; g.fillRect(x * real, y * real - 17, w + 8, 16); g.fillStyle = "#e4f1ff"; g.fillText(label, x * real + 4, y * real - 5); }
    }
    function paint() {
      if (!img) return;
      g.drawImage(img, 0, 0);
      if (seen && keep.show && !state.sheets.added[page]) {  // what the reader found, not in the BOQ yet
        const put = (kind, parts, colour, name) => group({ kind, parts, group: name }, colour);
        put("areas", (seen.rooms || []).map((r) => r.poly), TRADE.Finishes); put("lines", (seen.walls || []).map((w) => w.points), TRADE.Walls); put("lines", (seen.openings || []).map((o) => o.points), TRADE["Doors and windows"]); put("areas", (seen.columns || []).filter((c) => !c.minor).map((c) => c.poly), TRADE.Frame, "Frame"); put("lines", (seen.beams || []).map((b) => b.points), TRADE.Frame);
      }
      const s = state.scale_refs[page]; if (s) shape("line", s.points, "#b84dff", s.label);
      const review = new Set(state.preview.review.map((r) => r.item_id));
      (state.annotations[page] || []).forEach((a) => (a.parts ? group(a, TRADE[a.group] || "#0088b3") : shape(a.kind, a.points, review.has(a.id) ? "#e08a00" : "#0088b3", a.label)));
      if (near && tool) { g.strokeStyle = "#e0209f"; g.lineWidth = 2; g.strokeRect(near[0] * real - 6, near[1] * real - 6, 12, 12); }
      undoBtn.disabled = !edit || !(pts.length || state.undo); undoBtn.title = pts.length ? "Take back the last point" : undoTitle();
      const T = TOOLS[tool] || SIMPLE[tool]; if (pts.length) shape(!T || (pts.length < 3 && T.draw === "area") ? "line" : T.draw, pts, "#e0209f");
    }
    const marks = (state.annotations[page] || []).length;
    const toolButton = ([t, o]) => { const wait = !scale && o.draw && t !== "count"; return (tools[t] = h("button", { disabled: !edit || wait, title: wait ? "Set the scale first" : o.help || "", onclick: () => pick(t) }, o.label, o.tag && h("small", { class: "unit" }, o.tag))); };
    if (again && edit && scale) setTimeout(() => canvas.isConnected && !tool && pick(again));  // keep the same tool in hand for the next one
    // While a shape is being drawn, Undo takes back the last point. Otherwise it takes back the last saved step.
    const undoBtn = h("button", { onclick: (e) => back(e) }, "Undo"), back = (e) => { if (pts.length) { pts.pop(); paint(); } else return undoLast(e); };
    const onKey = (e) => {
      if (!canvas.isConnected) return document.removeEventListener("keydown", onKey);
      if (document.querySelector("dialog[open]") || /INPUT|SELECT|TEXTAREA/.test(e.target.tagName)) return;
      if ((e.metaKey || e.ctrlKey) && !e.shiftKey && e.key.toLowerCase() === "z") { e.preventDefault(); if (!undoBtn.disabled && !e.repeat) undoBtn.click(); }
      if (e.key === "Escape" && tool) pick(tool);
    };
    if (edit) setTimeout(() => document.addEventListener("keydown", onKey));
    const tools = {};
    const pick = (t) => { tool = tool === t ? null : t; pts = []; for (const k in tools) tools[k].classList.toggle("on", k === tool); near = null; hint.textContent = tool ? (TOOLS[tool] || SIMPLE[tool])?.help || "Click two points whose real distance you know. The longer the distance, the better" : ""; done.hidden = !tool || tool === "scale" || tool === "opening"; paint(); };
    const spot = (e) => { const r = canvas.getBoundingClientRect(); return [(e.clientX - r.left) / real, (e.clientY - r.top) / real]; };
    canvas.onmousemove = (e) => { if (!tool || !corners.length) return; const n = tool === "opening" ? null : snap(spot(e)); if (n !== near) { near = n; paint(); } };
    canvas.onclick = (e) => { if (!tool) return; const at = spot(e); pts.push((tool !== "opening" && snap(at)) || at); paint(); if (tool === "opening") finish(); else if (tool === "scale" && pts.length === 2) askScale(); };
    function askScale() {
      const points = pts; pick(tool);
      const d = dialog("Set the scale", h("form", { onsubmit: act(async (e) => { await send("/scale", "POST", { page, points, metres: Number(new FormData(e.target).get("m")) }, "Scale set"); d.close(); }) },
        field("Real distance between the two points (metres)", { name: "m", type: "number", step: "any", min: 0.001, required: true, autofocus: true }),
        scale && (state.annotations[page] || []).length > 0 && h("p", { class: "note" }, "Shapes already drawn on this page will be measured again at the new scale, so their quantities and cost will change. Counts and sizes you typed stay the same."),
        h("button", { class: "main" }, "Set scale")));
    }
    function finish() {
      if (SIMPLE[tool]) {
        const S = SIMPLE[tool], points = pts;
        if (points.length < S.least) return toast(`Click at least ${S.least} point(s) first`, true);
        return simpleForm({ kind: tool, points, page, scale, catalog, openings: seen?.openings, cancel: () => { if (tool === "opening") { pts = []; paint(); } }, save: async (body) => { state = await api(`/projects/${pid}/sheets/simple`, "POST", body); toast("Added"); const t = tool; draw(t); } });
      }
      const T = TOOLS[tool], need = { line: 2, area: 3, count: 1 }[T.draw];
      if (pts.length < need) return toast(`Click at least ${need} point(s) first`, true);
      const points = pts, run = points.slice(1).reduce((n, q, i) => n + Math.hypot(q[0] - points[i][0], q[1] - points[i][1]), 0) * (scale || 0);
      const face = Math.abs(points.reduce((n, q, i) => { const o = points[(i + 1) % points.length]; return n + q[0] * o[1] - o[0] * q[1]; }, 0)) / 2 * (scale || 0) ** 2;
      const got = { line: `${num(run)} m long`, area: `${num(face)} m²`, count: `${points.length} marked` }[T.draw];
      const list = catalog.filter((a) => a.unit === T.unit && (T.draw === "count" || a.formula.includes("L")) && (!T.fits || T.fits(a))), info = h("div", { class: "grid" }), sizes = h("div", { class: "form" });
      const sel = h("select", { name: "activity_id", required: true, onchange: tell }, h("option", { value: "" }, "Choose the work…"), works(list));
      const seek = h("input", { type: "search", placeholder: "e.g. shuttering, kota, plaster", "aria-label": "Search the work list", oninput: () => { const was = sel.value, some = list.filter((a) => hit(a, seek.value)); sel.replaceChildren(h("option", { value: "" }, some.length ? `Choose the work… (${some.length} found)` : "Nothing found, try another word"), ...works(some, was)); if (some.length === 1) sel.value = some[0].activity_id; tell(); } });
      function tell() {
        const a = find(sel.value); if (!a) return info.replaceChildren(), sizes.replaceChildren();
        const f = (l, n, p = {}) => field(l, { name: n, type: "number", step: "any", min: 0, ...p }), out = [];
        // Ask only for what the shape and the activity do not already give.
        if (T.draw === "line" && a.formula.includes("B")) out.push(a.fixed_breadth ? f("Thickness (m), fixed by activity", "breadth", { value: a.fixed_breadth, readOnly: true }) : f("Breadth / thickness (m)", "breadth", { required: true, min: 0.001 }));
        if (a.formula.includes("H") && T.unit !== "sqm" || T === TOOLS.face) out.push(f(T === TOOLS.block ? "Thickness / depth (m)" : "Height (m)", "height", { required: true, min: 0.001 }));
        if (a.formula.includes("D")) out.push(f("Bar diameter (mm)", "dia_mm", { required: true, min: 1 }));
        out.push(f("How many the same", "replicas", { value: 1, min: 1, step: 1 }));
        if (a.unit === "sqm") out.push(f("Sides", "sides", { value: a.sides || 1, min: 1, max: 10, step: 1 }));
        sizes.replaceChildren(...out);
        info.replaceChildren(h("p", {}, a.spec), h("div", { class: "row" }, a.facts.map((x) => h("span", { class: "tag" }, x)), h("button", { type: "button", class: "small", onclick: sheetOf(a.activity_id) }, "Activity sheet")));
      }
      const d = dialog(`${T.label}: ${got}`, h("form", { onsubmit: act(async (e) => {
        const v = Object.fromEntries(new FormData(e.target)), n = (k) => (v[k] ? Number(v[k]) : null);
        await send("/mark", "POST", { page_num: page, kind: T.draw, points, activity_id: v.activity_id, item_name: v.item_name, breadth: n("breadth"), height: n("height") || 0, dia_mm: n("dia_mm"),
          replicas: n("replicas") || 1, sides: n("sides") || 1, deduct: !!v.deduct }, "Added"); d.close(); }) },
        h("label", {}, "Find it", seek), h("label", {}, `Work measured in ${T.tag}`, sel), info, sizes, field("Name (optional)", { name: "item_name", maxLength: 120 }),
        h("label", { class: "check" }, h("input", { type: "checkbox", name: "deduct" }), "Deduct this opening"), h("button", { class: "main" }, "Add to BOQ")));
    }
    const scan = act(async () => {
      const r = await api(`${base}/scan/${page}`, "POST"), boxes = r.suggestions.map(() => h("input", { type: "checkbox", checked: true, "aria-label": "Include" }));
      const best = r.scale_candidates[0];
      const d = dialog(`Found ${r.suggestions.length} items on this page`, h("p", { class: "note" }, "Check each size against the drawing. Items the engine is unsure about will go to review, not into the price."),
        !scale && best && h("button", { onclick: act(async (e) => { await send("/scale", "POST", { page, ratio_scale: best.scale }, "Scale set"); e.target?.remove?.(); }) }, `Use the scale written on the drawing (${best.label})`),
        table(["", "Text on drawing", "#Nos", "#L", "#B", "#H", "Match"], r.suggestions.map((s, i) => [boxes[i], s.description, num(s.nos), num(s.length), num(s.breadth), num(s.height),
          s.match_status === "auto" ? names[s.suggested_activity_id] : h("span", { class: "warn" }, "Needs review")]), "No readable measurements were found. Scanned images have no text to read; mark them by hand."),
        r.suggestions.length > 0 && h("button", { class: "main", onclick: act(async () => { const items = r.suggestions.filter((_, i) => boxes[i].checked); if (!items.length) throw new Error("Tick at least one item"); await send("/scan-accept", "POST", { page, items }, `${items.length} items added`); d.close(); }) }, "Add ticked items"));
    });
    const go = (n) => () => { keep.page = page + n; draw(); }, zoom = (k) => () => { keep.zoom = Math.min(4, Math.max(0.3, z * k)); draw(); };
    return h("section", { class: "panel" }, h("div", { class: "row" }, h("h2", {}, state.drawing.name), h("span", { class: "tag " + (scale ? "ok" : "warn") }, scale ? `1 cm on paper = ${num(scale * 28.3465)} m` : "Scale not set"), exact, h("span", { class: "sp" }), upload("/drawing", ".pdf", "Replace PDF")),
      h("div", { class: "row" }, h("button", { class: "main", onclick: () => { keep.tab = "floors"; draw(); } }, "Read all floors"),
        [["scale", { label: "Set scale" }], ...Object.entries(SIMPLE), ["count", { ...TOOLS.count, label: "Count points" }]].map(toolButton), done, hint,
        h("span", { class: "sp" }), h("button", { disabled: page === 0, onclick: go(-1), "aria-label": "Previous page" }, "‹"), `Page ${page + 1} of ${state.drawing.pages}`, h("button", { disabled: page + 1 >= state.drawing.pages, onclick: go(1), "aria-label": "Next page" }, "›"),
        h("button", { onclick: zoom(1 / 1.25), "aria-label": "Zoom out" }, "−"), h("button", { onclick: zoom(1.25), "aria-label": "Zoom in" }, "+"), h("button", { onclick: () => { if (img) { keep.zoom = Math.max(0.3, ((sheetBox.clientWidth - 4) * real) / img.width); draw(); } } }, "Fit")),
      h("details", { class: "fold", open: keep.more, ontoggle: (e) => (keep.more = e.target.open) }, h("summary", {}, "More tools"), h("div", { class: "row" }, h("button", { disabled: !edit, onclick: scan }, "Scan page text for sizes"), Object.entries(TOOLS).filter(([t]) => t !== "count").map(toolButton))),
      h("div", { class: "row" }, undoBtn, h("label", { class: "check" }, h("input", { type: "checkbox", checked: keep.show, onchange: (e) => { keep.show = e.target.checked; paint(); } }), "Show what was read"), h("button", { class: "bad", disabled: !edit || !marks, title: marks ? "" : "No marks on this page", onclick: act(async () => { if (confirm(`Remove all ${marks} mark(s) on page ${page + 1}, with their measurements? You can undo this.`)) await send(`/marks/${page}`, "DELETE", undefined, `${marks} mark(s) removed`); }) }, "Remove all on this page")),
      sheetBox);
  }

  // ---------------------------------------------------------------- sheet
  function sheet() {
    const p = state.preview, picked = new Set(), bulk = h("div", { class: "row note", hidden: true });
    function pick() {  // tick several sizes from the drawing, then give them all one work
      const rows = state.measurements.filter((m) => picked.has(m.item_id)), units = new Set(rows.map((m) => m.measure_as));
      bulk.hidden = !rows.length;
      if (units.size > 1) return bulk.replaceChildren(h("span", { class: "warn" }, "These sizes have different units. Tick sizes with the same unit."));
      const sel = h("select", { "aria-label": "Work for the ticked sizes" }, h("option", { value: "" }, "Choose the work…"), works(catalog.filter((a) => units.has(a.unit))));
      bulk.replaceChildren(h("strong", {}, `${rows.length} ticked`), sel, h("button", { class: "main", disabled: !edit, onclick: act(async () => { if (!sel.value) throw new Error("Choose the work first"); await send("/assign", "POST", { item_ids: [...picked], activity_id: sel.value }, "Work assigned"); }) }, "Assign to all"));
    }
    return h("div", { class: "grid" },
      p.review.length > 0 && h("section", { class: "panel" }, h("h2", { class: "warn" }, `${p.review.length} item(s) need your decision`), p.review.map((r) => {
        const m = state.measurements.find((x) => x.item_id === r.item_id), fits = catalog.filter((a) => a.unit === m.measure_as), order = r.candidates.map((c) => c[0]);
        fits.sort((a, b) => (order.indexOf(a.activity_id) + 1 || 99) - (order.indexOf(b.activity_id) + 1 || 99));
        const s = h("select", { "aria-label": "Activity" }, fits.map((a) => h("option", { value: a.activity_id }, `${a.name}: ${a.spec}`.slice(0, 110))));
        return h("div", { class: "note" }, h("strong", {}, `${r.item_id}: ${r.description}`), h("p", { class: "dim" }, why(r)), h("details", {}, h("summary", { class: "dim" }, "Engine notes"), h("span", { class: "dim" }, r.note)),
          h("div", { class: "row" }, r.status !== "error" && [s, h("button", { class: "main", disabled: !edit, onclick: act(() => send(`/items/${encodeURIComponent(r.item_id)}/link`, "POST", { activity_id: s.value }, "Decision saved")) }, "Use this")],
            h("button", { disabled: !edit, onclick: () => itemDialog(m) }, "Edit item")));
      })),
      h("section", { class: "panel" }, h("div", { class: "row" }, h("h2", {}, "Measurement sheet"), h("span", { class: "sp" }), h("button", { class: "main", disabled: !edit, onclick: () => itemDialog() }, "Add item"), h("button", { disabled: !edit || !state.undo, title: undoTitle(), onclick: undoLast }, "Undo"), upload("/import-csv", ".csv", "Import CSV"),
        !state.measurements.length && h("button", { disabled: !edit, onclick: act(() => send("/sample-items", "POST", undefined, "Sample loaded")) }, "Load sample items")),
        bulk,
        table(["", "Item", "Description", "#Nos", "#L", "#B", "#H", "#Quantity", "Work", ""], state.measurements.map((m) => { const r = p.items[m.item_id]; return [h("input", { type: "checkbox", "aria-label": `Select ${m.item_id}`, checked: picked.has(m.item_id), onchange: (e) => { e.target.checked ? picked.add(m.item_id) : picked.delete(m.item_id); pick(); } }), m.item_id, [m.description, m.deduct && h("span", { class: "tag warn" }, "deduct")], num(m.nos), num(m.length), num(m.breadth), num(m.height),
          r.quantity == null ? h("span", { class: "warn" }, "review") : `${num(r.quantity)} ${r.unit}`, r.quantity == null ? "Not decided" : h("button", { class: "link", onclick: sheetOf(r.activity_id) }, names[r.activity_id]), h("div", { class: "row" }, h("button", { class: "small", disabled: !edit, onclick: () => itemDialog(m) }, "Edit"),
            h("button", { class: "small bad", disabled: !edit, onclick: act(async () => { if (confirm(`Delete ${m.item_id}?`)) await send(`/items/${encodeURIComponent(m.item_id)}`, "DELETE", undefined, "Deleted"); }) }, "Delete"))]; }), "No measurements yet. Scan a drawing, add one by hand, or load the sample.")));
  }

  // ---------------------------------------------------------------- BOQ and rates
  const rateDialog = act2((line) => async () => {
    const { suggestions, official, place } = await api(`${base}/rates/${line.activity_id}`);
    const use = (body) => act(async () => { await send(`/rates/${line.activity_id}`, "POST", body, "Rate accepted"); d.close(); });
    const d = dialog(`Rate for ${line.name}, per ${line.unit}`, h("h3", {}, "Official rates for this place"), h("p", { class: "dim" }, place.book ? `${place.book.name}, in force from ${place.book.effective}, GST ${place.book.gst}. ${place.uplift.percent}% added for ${place.uplift.parts.map((x) => x.why).join(" and ") || "nothing"}.` : place.rules_note),
      place.book && table(["Item", `#Book rate`, `#For this place`, ""], official.map((o) => [[`${o.item}: ${o.description}`, h("div", { class: o.linked ? "ok" : "warn" }, o.note)], money(o.base), money(o.rate), h("button", { class: "small", onclick: use({ item: o.item }) }, "Accept")]), "No item in the book fits this work and unit."),
      h("h3", {}, "Your own list"), h("p", { class: "dim" }, "452 rates with no dates or places. Check before accepting."),
      table(["Item in your list", "Listed", `#Per ${line.unit}`, "#Words matched", ""], suggestions.map((s) => [[s.description, h("div", { class: "dim" }, s.conversion)], s.listed, money(s.rate), s.match + "%", h("button", { class: "small", onclick: use({ row: s.row }) }, "Accept")]), "Nothing in your list fits this work and unit. Enter a rate below."),
      h("form", { onsubmit: act(async (e) => { const v = new FormData(e.target); await use({ rate: Number(v.get("rate")), source: v.get("source") })(); }) }, h("h3", {}, "Or enter your own"),
        h("div", { class: "form" }, field(`Rate per ${line.unit} (₹)`, { name: "rate", type: "number", step: "any", min: 0.01, required: true }, "wide"), field("Where it comes from", { name: "source", required: true, maxLength: 160, placeholder: "e.g. DSR 2023 item 6.1" }, "wide")), h("button", { class: "main" }, "Use this rate")),
      state.rates[line.activity_id] && h("button", { class: "bad", onclick: act(async () => { await send(`/rates/${line.activity_id}`, "DELETE", undefined, "Back to the placeholder"); d.close(); }) }, "Remove the accepted rate"));
  });
  function act2(make) { return (x) => act(make(x)); }
  function bill() {
    const p = state.preview, samples = p.boq.filter((x) => x.is_sample).length;
    return h("div", { class: "grid" }, h("section", { class: "panel" }, h("div", { class: "row" }, h("h2", {}, "Bill of quantities"), h("span", { class: "sp" }), h("a", { href: `/api${base}/export.xlsx` }, h("button", { tabIndex: -1 }, "Excel")), state.drawing && h("a", { href: `/api${base}/report.pdf` }, h("button", { tabIndex: -1 }, "PDF report"))),
      h("div", { class: "big", title: money(p.total) }, samples ? rough(p.total) : money(p.total)), samples > 0 && h("p", { class: "note" }, `Draft. ${samples} of ${p.boq.length} lines use placeholder rates, so this total is not a real estimate yet. Set each rate below. The lines add up to ${money(p.total)}.`), p.warnings.length > 0 && h("div", { class: "note" }, h("strong", {}, "Possibly missing work"), p.warnings.map((w) => h("div", {}, w.replace(/ACT-\d+ \(([^)]+)\)/g, "$1")))),
      p.boq.some((x) => x.is_sample) && h("div", {}, h("button", { disabled: !can("rate.accept"), onclick: act(async () => { if (confirm("Use the state PWD book's rate (July 2022 prices, without GST), with the addition for this place, on every line that has a checked match? Rates you already accepted stay.")) await send("/rates-official", "POST", undefined, "Official rates accepted"); }) }, "Use official rates where they match")),
      table(["Work", "Unit", "#Quantity", "#Rate", "#Amount", "Rate source", ""], p.boq.map((x) => [x.name, x.unit, num(x.quantity), money(x.rate), money(x.amount), x.is_sample ? h("span", { class: "tag warn" }, "placeholder") : x.rate_source, h("div", { class: "row" }, h("button", { class: "small", onclick: sheetOf(x.activity_id) }, "Sheet"), x.product ? h("span", { class: "dim" }, "Change it in Interior") : h("button", { class: "small", disabled: !can("rate.accept"), onclick: rateDialog(x) }, "Set rate"))]))),
      h("section", { class: "panel" }, h("h2", {}, "Bill of materials"), h("p", { class: "dim" }, "Material amounts per unit are sample figures. Check them before ordering."), table(["Material", "Unit", "#Quantity"], p.bom.map((b) => [b.material.replaceAll("_", " "), b.unit, num(b.quantity)]))));
  }

  // ---------------------------------------------------------------- sign-off
  function signoff() {
    const samples = state.preview.boq.some((x) => x.is_sample), tick = h("input", { type: "checkbox" });
    return h("div", { class: "grid" }, h("section", { class: "panel" }, h("h2", {}, "Rule checks"), h("p", { class: "dim" }, "Sample rules for practice, not a design check. A licensed engineer must check the structure."),
      state.checks.length ? state.checks.map((c) => h("div", { class: "note" + (c.waiver ? " good" : "") }, h("strong", {}, `${c.item_id}: `), c.detail, h("details", {}, h("summary", {}, "Working"), c.trace.map((t) => h("div", { class: "dim" }, t))),
        c.waiver ? h("p", { class: "ok" }, `Accepted by ${c.waiver.by}: ${c.waiver.reason}`) : h("form", { class: "row", onsubmit: act(async (e) => send("/waive", "POST", { check_id: c.id, reason: new FormData(e.target).get("r") }, "Reason recorded")) },
          h("input", { name: "r", required: true, minLength: 5, placeholder: "Reason for accepting this", "aria-label": "Reason" }), h("button", { disabled: !can("rule.waive") }, "Accept with reason")))) : h("p", { class: "dim" }, "Nothing flagged.")),
      h("section", { class: "panel" }, h("h2", {}, "Sign-off"), state.signed && h("p", { class: "note" + (state.signed.changed ? "" : " good") }, `Version ${state.signed.version} was signed by ${state.signed.signed_by}.` + (state.signed.changed ? " The BOQ has changed since, so it needs signing again." : "")),
        state.pending_signoff ? h("p", {}, "Waiting for a second person. They decide on Mission Control.") : state.blockers.length ? h("ul", {}, state.blockers.map((b) => h("li", { class: "warn" }, b))) :
          h("div", { class: "grid" }, h("p", {}, "Ready. A second person (an engineer or owner) must approve it."), samples && h("label", { class: "check" }, tick, "I understand that some rates are still placeholders"), h("div", {}, h("button", { class: "main", disabled: !edit, onclick: act(() => send("/signoff", "POST", { accept_sample_rates: tick.checked }, "Sent for approval")) }, "Ask for sign-off")))));
  }

  // ---------------------------------------------------------------- activities
  function activities() {
    const used = Object.fromEntries(state.preview.boq.map((x) => [x.activity_id, x])), list = h("div", {});
    const text = h("input", { type: "search", placeholder: "Search activities", "aria-label": "Search activities", oninput: () => show() }), unit = h("select", { "aria-label": "Unit", onchange: () => show() }, h("option", { value: "" }, "All units"), UNITS.map(([v, t]) => h("option", { value: v }, t)));
    const show = () => { list.replaceChildren(table(["Activity", "Unit", "Fixed in the description", "#In this project", "#Amount", ""], catalog.filter((a) => (!unit.value || a.unit === unit.value) && hit(a, text.value)).sort((a, b) => !!used[b.activity_id] - !!used[a.activity_id])
      .map((a) => { const x = used[a.activity_id]; return [[h("strong", {}, a.name), h("div", { class: "dim" }, a.spec)], a.unit, a.facts.join(", ") || "–", x ? num(x.quantity) : "–", x ? money(x.amount) : "–", h("button", { class: "small", onclick: sheetOf(a.activity_id) }, "Open sheet")]; }), "No activity matches.")); };
    show();
    return h("section", { class: "panel" }, h("h2", {}, "Activity sheets"), h("p", { class: "dim" }, "Cost, duration and materials for each kind of work. Work used in this project comes first."), h("div", { class: "row" }, text, unit), list);
  }

  const tabs = { floors: ["Floors", () => floorsPanel({ pid, catalog, can, openPage: (p) => { keep.page = p; keep.tab = "drawing"; draw(); }, changed: (s) => { state = s; count(); } })], drawing: ["Drawing", drawing], sheet: ["Measurements", sheet], client: ["Client's BOQ", () => clientBoq({ pid, catalog, can, names, works, openSheet: sheetOf, changed: act(async () => { state = await api(base); }) })], bill: ["BOQ & rates", bill], activities: ["Activity sheets", activities], signoff: ["Checks & sign-off", signoff] };
  const total = h("strong", {}), count = () => (total.textContent = state.preview.boq.some((x) => x.is_sample) ? `${rough(state.preview.total)}, draft` : money(state.preview.total));
  function draw(again) {
    if (!state.drawing && keep.tab === "floors") keep.tab = "drawing";
    count();
    root.replaceChildren(h("div", { class: "row", role: "tablist" }, Object.entries(tabs).filter(([k]) => k !== "floors" || state.drawing).map(([k, [t]]) => h("button", { role: "tab", "aria-selected": String(keep.tab === k), class: keep.tab === k ? "on" : "", onclick: () => { keep.tab = k; draw(); } },
      t + (k === "sheet" && state.preview.review.length ? ` (${state.preview.review.length} to review)` : ""))), h("span", { class: "sp" }), total), tabs[keep.tab][1](again));
  }
  draw();
  return root;
}
