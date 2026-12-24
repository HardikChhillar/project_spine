// Design: place and plot, brief to layouts, rough sketch to plan, then checks, cost and the hand-off to BOQ.
import { act, api, field, fill, h, money, num, select, table, toast, when } from "./ui.js";
import { parts } from "./items.js";
import { plan3d } from "./plan3d.js";
import { sketchEditor } from "./sketch.js";
import { editLayer, inspector, toolbar } from "./edit.js";

const NS = "http://www.w3.org/2000/svg";
export const svg = (tag, props = {}, ...kids) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(props)) if (v != null && v !== false) k.startsWith("on") ? e.addEventListener(k.slice(2), v) : e.setAttribute(k, v); e.append(...kids.flat().filter((x) => x != null)); return e; };
const m2 = (mm2) => (mm2 / 1e6).toFixed(1), ft = (mm) => `${Math.floor(mm / 304.8)}'${Math.round((mm / 25.4) % 12)}"`;
addEventListener("beforeunload", (e) => { if (keep.draft?.steps.length) e.preventDefault(); });
const keep = { chat: [], tool: "pick", pick: null, unit: "ft", tab: null, three: false, brief: null, text: "" };

export function drawing(plan, bad = [], drag = null) {
  const d = plan.derived, [x0, y0, x1, y1] = d.bbox, pad = 900, W = x1 - x0 + 2 * pad, H = y1 - y0 + 2 * pad, Y = (y) => y1 - y + pad, X = (x) => x - x0 + pad, pts = (l) => l.map(([x, y]) => `${X(x)},${Y(y)}`).join(" ");
  const stairs = (s) => { const [a, b] = s.way.slice(-2), t = Math.atan2(-(b[1] - a[1]), b[0] - a[0]), tip = [X(b[0]), Y(b[1])], wing = (o) => `${tip[0] - 170 * Math.cos(t + o)},${tip[1] - 170 * Math.sin(t + o)}`; return [...s.steps.map((q) => svg("polygon", { points: pts(q.poly), class: "step" })), svg("polyline", { points: pts(s.way), class: "way" }), svg("polyline", { points: `${wing(0.45)} ${tip.join()} ${wing(-0.45)}`, class: "way" }), svg("text", { x: X(s.way[0][0]), y: Y(s.way[0][1]) - 60, "font-size": 200, class: "upto" }, "UP")]; };
  const size = Math.max(190, Math.min(300, (x1 - x0) / 36));
  const dim = (a, b, text, side) => side === "south"
    ? [svg("line", { x1: X(a), x2: X(b), y1: Y(y0) + 380, y2: Y(y0) + 380, class: "dim-l" }), svg("text", { x: X((a + b) / 2), y: Y(y0) + 680, "font-size": size, class: "dim-t" }, text)]
    : [svg("line", { x1: X(x0) - 380, x2: X(x0) - 380, y1: Y(a), y2: Y(b), class: "dim-l" }), svg("text", { x: X(x0) - 500, y: Y((a + b) / 2), "font-size": size, class: "dim-t", transform: `rotate(-90 ${X(x0) - 500} ${Y((a + b) / 2)})` }, text)];
  return svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "plan", role: "img", "aria-label": `Floor plan: ${d.rooms.map((r) => r.name).join(", ")}` },
    plan.furniture.flatMap((f) => (f.stairs ? stairs(f.stairs) : [...parts(f).map((q) => svg("rect", { x: X(q.rect[0]), y: Y(q.rect[3]), width: q.rect[2] - q.rect[0], height: q.rect[3] - q.rect[1], class: "furn" })), ...(f.name === "Lift" ? [[0, 1, 2, 3], [0, 3, 2, 1]].map(([a, b, c, e]) => svg("line", { x1: X(f.rect[a]), y1: Y(f.rect[b]), x2: X(f.rect[c]), y2: Y(f.rect[e]), class: "furn" })) : [])])),
    d.walls.flatMap((w) => w.plan_segments.map((s) => svg("polygon", { points: pts(s), class: bad.includes(w.stable_id) ? "wall bad" : w.wall_type === "exterior" ? "wall" : "wall in" }))),
    d.windows.flatMap((w) => w.lines.map(([p, q]) => svg("line", { x1: X(p[0]), y1: Y(p[1]), x2: X(q[0]), y2: Y(q[1]), class: "win" }))),
    d.doors.flatMap((o) => [svg("polyline", { points: pts(o.arc), class: "door" }), svg("line", { x1: X(o.hinge[0]), y1: Y(o.hinge[1]), x2: X(o.open_end[0]), y2: Y(o.open_end[1]), class: "door" })]),
    d.rooms.flatMap((r) => { const s = Math.min(size, Math.max(170, r.clear_width_mm / 7.5)); return [svg("text", { x: X(r.centre[0]), y: Y(r.centre[1]) - s * 0.4, "font-size": s, class: bad.includes(r.stable_id) ? "room bad" : "room" }, r.name), svg("text", { x: X(r.centre[0]), y: Y(r.centre[1]) + s * 0.8, "font-size": s * 0.82, class: "size" }, drag ? sides(plan.handles.rooms[r.stable_id]) : `${m2(r.clear_area_mm2)} sq m`)]; }),
    dim(x0, x1, `${((x1 - x0) / 1000).toFixed(2)} m  (${ft(x1 - x0)})`, "south"), dim(y0, y1, `${((y1 - y0) / 1000).toFixed(2)} m  (${ft(y1 - y0)})`, "west"), drag && editLayer(plan, { X, Y, size, backX: (v) => v - pad + x0, backY: (v) => y1 + pad - v }, drag));
}
const sides = (s) => `${(s[0] / 1000).toFixed(2)} x ${(s[1] / 1000).toFixed(2)} m`;

export function designView({ pid, can, openBoq }, first, places) {
  const base = `/projects/${pid}/design`, edit = can("design.edit"), root = h("div", { class: "grid" });
  let s = first;
  keep.tab ??= s.plan || s.place.set ? "plan" : "place";
  if (keep.pid !== pid) Object.assign(keep, { pid, tab: s.plan || s.place.set ? "plan" : "place", brief: null, text: "", draft: null, chat: [], facts: null, typed: "", tool: "pick", pick: null, busy: false });
  const send = async (path, method, body, said) => { const r = await api(base + path, method, body); if (r.versions) { s = r; draw(); } if (said) toast(said); return r; };
  const go = (t) => () => { keep.tab = t; draw(); };

  // ---------------------------------------------------------------- place and plot
  function placeTab() {
    const p = s.place.place || { state: "MH", extras: [], floor: 0 }, box = h("div", { class: "grid" });
    let st = places.find((x) => x.code === p.state);
    const form = h("form", { class: "form", onsubmit: act(async (e) => {
      const v = new FormData(e.target), n = (k) => (v.get(k) ? Number(v.get(k)) : null);
      s.place = await api(`/projects/${pid}/place`, "PUT", { state: st.code, authority: v.get("authority") || "", city: v.get("city"), congested: v.get("congested") === "on", floor: n("floor") || 0, extras: v.getAll("extras"), plot_w: n("plot_w"), plot_d: n("plot_d"), road: n("road") });
      s = await api(base); toast("Place saved"); draw(); }) });
    const rest = () => fill(form, select("State", { onchange: (e) => { st = places.find((x) => x.code === e.target.value); rest(); }, value: st.code }, places.map((x) => [x.code, x.name + (x.loaded ? "" : " (rules not loaded yet)")]), "wide"),
      st.loaded && select("Planning authority", { name: "authority", value: p.authority, required: true }, [["", "Choose who gives permission…"], ...st.authorities.map((a) => [a.name, a.name + (a.rules ? "" : " (own rules, not loaded)")])], "wide"),
      field("City, town or area", { name: "city", value: p.city || "", maxLength: 80, placeholder: "e.g. Baner, Pune" }, "wide"), field("Floor the flat is on (0 = ground)", { name: "floor", type: "number", min: 0, max: 60, value: p.floor || 0 }),
      h("h3", { class: "wide" }, "Plot (optional, for margins and FSI)"), field("Plot width along the road (m)", { name: "plot_w", type: "number", step: "any", min: 2, value: p.plot_w ?? "" }), field("Plot depth (m)", { name: "plot_d", type: "number", step: "any", min: 2, value: p.plot_d ?? "" }), field("Road width (m)", { name: "road", type: "number", step: "any", min: 1, value: p.road ?? "" }),
      h("label", { class: "tick wide" }, h("input", { type: "checkbox", name: "congested", checked: p.congested }), " The plot is in a congested (core) or gaothan area"),
      st.extras.length > 0 && h("details", { class: "wide" }, h("summary", {}, "Special areas that raise the official rates"), st.extras.map((x) => h("label", { class: "tick" }, h("input", { type: "checkbox", name: "extras", value: x.id, checked: p.extras.includes(x.id) }), ` ${x.name} (+${x.percent}%)`))),
      h("button", { class: "main", disabled: !edit }, "Save place"));
    rest();
    const w = s.place, q = w.plot;
    fill(box, h("section", { class: "panel" }, h("h2", {}, "Where is it?"), h("p", { class: "dim" }, "The place decides which building rules and official rates are used."), form),
      w.set && h("section", { class: "panel" }, h("h2", {}, "What applies here"), h("p", { class: "note" + (w.ruleset ? " good" : "") }, w.rules_note), w.mismatch && h("p", { class: "note" }, w.mismatch),
        w.uplift && h("p", {}, `Official rates: ${w.book.name}. Added for this place: ${w.uplift.percent}%`, w.uplift.parts.length ? ` (${w.uplift.parts.map((x) => `${x.why} ${x.percent}%`).join(", ")}).` : "."), w.uplift?.notes.map((x) => h("p", { class: "dim" }, x)),
        w.book && h("p", { class: "dim" }, `In force from ${w.book.effective}, GST ${w.book.gst}. `, h("a", { href: w.book.url, target: "_blank", rel: "noreferrer" }, "Open the official book")),
        q && h("div", {}, table(["Plot", "#Value", "Rule"], [["Front margin", `${q.margins.front} m`, q.margins.clause], ["Each side", `${q.margins.side} m`, q.margins.clause], ["Rear", `${q.margins.rear} m`, `Buildings ${q.margins.applies_to}`], ["Space left to build on", q.buildable ? `${q.buildable.w} x ${q.buildable.d} m` : "None", ""], ["Basic FSI", q.fsi.basic, q.fsi.clause], ["Basic FSI area", `${num(q.fsi.basic_area)} sq m`, "Plot area x basic FSI"], ["Most possible with premium and TDR", q.fsi.maximum, "Needs payment and approval"]]), h("ul", { class: "dim" }, q.notes.map((x) => h("li", {}, x)))),
        h("button", { class: "main", onclick: go("plan") }, "Next: design the flat")));
    return box;
  }

  // ---------------------------------------------------------------- brief and layouts
  function briefTab() {
    const b = { ...keep.brief, ...keep.brief?.guess }, out = h("div", { class: "grid" }), msg = h("div", {}), inM = b.width_mm > 0 && b.width_mm % 50 === 0 && b.depth_mm % 50 === 0, M = (v) => (v ? +(v / (inM ? 1000 : 304.8)).toFixed(3) : "");
    const hint = h("p", { class: "dim wide", role: "status" }, "Each side can be 20 to 65 ft (6 to 20 m).");
    const sizes = () => { const v = new FormData(form), feet = v.get("unit") === "ft", a = Number(v.get("w")), c = Number(v.get("d")), k = feet ? 304.8 : 1000, fits = (n, by) => n * by >= 6000 && n * by <= 20000; if (!a || !c) { hint.className = "dim wide"; hint.textContent = "Each side can be 20 to 65 ft (6 to 20 m)."; return; }
      const good = fits(a, k) && fits(c, k), other = fits(a, feet ? 1000 : 304.8) && fits(c, feet ? 1000 : 304.8);
      hint.className = (good ? "dim" : "warn") + " wide"; hint.textContent = `${feet ? "That is" : "In feet that is"} ${feet ? `${(a * k / 1000).toFixed(2)} x ${(c * k / 1000).toFixed(2)} m` : `${ft(a * k)} x ${ft(c * k)}`}.` + (good ? "" : other ? ` Did you mean ${feet ? "metres" : "feet"}? Change the unit.` : " Each side must be 20 to 65 ft (6 to 20 m). Enter one flat, not the whole plot."); };
    const text = h("textarea", { rows: 3, maxLength: 1000, value: keep.text, "aria-label": "Describe the flat", placeholder: "e.g. 2 BHK, 30 x 40 ft, separate kitchen, 2 bathrooms", oninput: () => { keep.text = text.value; } });
    const read = (ai) => act(async () => { if (text.value.trim().length < 3) throw new Error("Write a few words about the flat first"); if (ai) fill(msg, h("p", { class: "note" }, "Reading with the AI on this Mac. This can take up to a minute…")); try { keep.brief = await api(`${base}/brief`, "POST", { text: text.value, ai }); keep.show = !keep.brief.questions.length; } finally { fill(msg); } draw(); });
    const form = h("form", { class: "form", oninput: () => sizes(), onsubmit: act(async (e) => {
      const v = new FormData(e.target), k = v.get("unit") === "ft" ? 304.8 : 1000;
      const body = { bhk: Number(v.get("bhk")), width_mm: Math.round(Number(v.get("w")) * k), depth_mm: Math.round(Number(v.get("d")) * k), kitchen: v.get("kitchen"), baths: Number(v.get("baths")), text: text.value };
      const r = await api(`${base}/options`, "POST", body); keep.brief = { ...keep.brief, ...body, guess: {}, questions: [] };
      fill(out, r.why_not && h("p", { class: "note" }, `Your exact request does not fit: ${r.why_not}`), r.options.length ? h("div", { class: "opts" }, r.options.map((o) => h("section", { class: "panel" }, h("h3", {}, o.label), drawing(o), o.learned && h("p", { class: "note" }, "Drawn from the habits of 12,837 real South Asian homes (ResPlan). An architect must check it."), h("p", {}, `${o.clear_area_sqm} sq m inside. `, o.cost.total > 0 && `Priced part ${money(o.cost.total)}.`), h("p", { class: o.check.issues.length ? "warn" : "ok" }, o.check.issues.length ? `${o.check.issues.length} check(s) to fix` : o.check.legal ? "Passes the loaded room rules" : "Passes the drawing checks. Local rules not loaded."), o.notes.map((x) => h("p", { class: "warn" }, x)),
        h("button", { class: "main", disabled: !edit, onclick: act(async () => { keep.tab = "plan"; await send("/choose", "POST", { ...body, key: o.key }, "Plan saved"); }) }, "Use this layout")))) : h("p", { class: "dim" }, "No layout fits. Try a larger size or fewer rooms."));
    }) }, select("Bedrooms", { name: "bhk", value: b.bhk || 2 }, [1, 2, 3, 4].map((n) => [n, `${n} BHK`])), select("Bathrooms", { name: "baths", value: b.baths || 1 }, [1, 2, 3].map((n) => [n, n])), select("Kitchen", { name: "kitchen", value: b.kitchen || "separate" }, [["separate", "Separate"], ["open", "Open"]]),
      field("Width, outside", { name: "w", type: "number", step: "any", min: 1, required: true, value: M(b.width_mm) }), field("Depth, outside", { name: "d", type: "number", step: "any", min: 1, required: true, value: M(b.depth_mm) }), select("Unit", { name: "unit", value: inM ? "m" : "ft" }, [["ft", "feet"], ["m", "metres"]]), h("button", { class: "main" }, "Show layouts"), hint);
    sizes();
    if (keep.show) { keep.show = false; setTimeout(() => form.requestSubmit()); }
    return h("div", { class: "grid" }, h("section", { class: "panel" }, h("h2", {}, "Describe the flat"), text, h("div", { class: "row" }, h("button", { class: "main", onclick: read(false) }, "Read my words"), h("button", { onclick: read(true) }, "Read with local AI (Hindi or free wording)")), msg,
      b.questions?.length > 0 && h("div", { class: "note" }, h("strong", {}, "Still needed"), h("ul", {}, b.questions.map((x) => h("li", {}, x)))), b.by_ai?.length > 0 && h("p", { class: "warn" }, `Filled by AI, please check: ${b.by_ai.join(", ")}.`), b.not_drawn?.length > 0 && h("p", { class: "note" }, `You also asked for: ${b.not_drawn.join(", ")}. Spine cannot draw these yet, so they are not in the layouts.`),
      b.assumed?.length > 0 && h("p", { class: "note" }, `You did not say, so I assumed ${b.assumed.join("; ")}. Change it below if that is wrong.`),
      h("h3", {}, "Check the facts"), form), out);
  }

  // ---------------------------------------------------------------- the plan: chat, drawing, checks and cost
  const draft = () => { if (keep.draft?.version !== (s.version || 0)) keep.draft = { version: s.version || 0, steps: [], plan: null }; return keep.draft; };
  const run = act(async (step) => { const d = draft(), steps = [...d.steps, step], r = await api(`${base}/change`, "POST", { version: d.version, steps }); Object.assign(d, { steps, plan: r.plan }); draw(); if (r.said) toast(r.said); });
  const undo = act(async () => { const d = draft(), steps = d.steps.slice(0, -1), r = steps.length ? await api(`${base}/change`, "POST", { version: d.version, steps }) : { plan: null }; Object.assign(d, { steps, plan: r.plan }); keep.pick = null; draw(); });
  const save = act(async () => { const d = draft(), r = await api(`${base}/change`, "POST", { version: d.version, steps: d.steps, save: true }); keep.draft = null; s = r; draw(); toast(r.said); });

  function chatBox(started) {
    const log = h("div", { class: "chatlog", role: "log", "aria-label": "Chat" }), input = h("textarea", { rows: 2, maxLength: 1000, "aria-label": "Message", value: keep.typed || "", oninput: () => { keep.typed = input.value; }, placeholder: started ? "e.g. Add stairs in the living room" : "e.g. 2 BHK, 30 x 40 ft, 2 bathrooms, balcony", onkeydown: (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); go1(); } } });
    const button = h("button", { class: "main", disabled: !edit || keep.busy, onclick: () => go1() }, "Send");
    const show = () => { fill(log, keep.chat.map((m) => h("div", { class: "msg " + (m.me ? "me" : "") }, m.text, m.ai && h("div", { class: "dim" }, "Unusual wording, read by the AI. Undo if it misread you."))), keep.busy && h("div", { class: "msg dim" }, "Working on it…")); requestAnimationFrame(() => { log.scrollTop = log.scrollHeight; }); };
    const go1 = act(async (words) => {
      const text = (typeof words === "string" ? words : input.value).trim(); if (text.length < 2 || keep.busy || !edit) return;
      const d = draft(), here = pid; keep.chat.push({ me: true, text }); keep.typed = ""; keep.busy = true; input.value = ""; button.disabled = true; show();
      try {
        const r = await api(`${base}/chat`, "POST", { version: d.version, steps: d.steps, text, brief: keep.facts || {} });
        if (keep.pid !== here) return;
        keep.facts = r.brief; keep.chat.push({ text: r.said, ai: r.ai && r.steps.length > 0 });
        if (r.steps.length) { Object.assign(d, { steps: [...d.steps, ...r.steps], plan: r.plan }); keep.pick = null; }
      } catch (err) { keep.chat.push({ text: err.message }); } finally { keep.busy = false; if (keep.tab === "plan" && root.isConnected) { draw(); root.querySelector(".chat textarea")?.focus({ preventScroll: true }); } }
    });
    const tips = started ? ["Make the hall bigger", "Add a balcony", "Add stairs", "Attach a bathroom to bedroom 1", "Open kitchen", "How much will it cost?"] : ["1 BHK, 25 x 25 ft", "2 BHK, 30 x 40 ft with balcony", "3 BHK, 40 x 32 ft, 2 bathrooms"];
    show();
    return h("section", { class: "panel chat" }, h("h2", {}, started ? "Chat with the designer" : "Tell me about the flat"), !keep.chat.length && h("p", { class: "dim" }, started ? "Say what to change, in English, Hindi or Hinglish. Nothing is saved until you press Save." : "Write what you need. I draw a first plan, then you change it by chat or by hand."), log, h("div", { class: "row tips" }, tips.map((x) => h("button", { class: "small", disabled: !edit || keep.busy, onclick: () => go1(x) }, x))), h("div", { class: "row send" }, input, button));
  }

  function planTab() {
    const dr = draft(), p = dr.plan || s.plan, dirty = dr.steps.length > 0;
    if (!p) return h("div", { class: "grid" }, chatBox(false), h("p", { class: "dim" }, "Prefer another way? ", h("button", { class: "small", onclick: go("brief") }, "Fill in a form"), " ", h("button", { class: "small", onclick: go("sketch") }, "Upload a rough sketch")));
    const bad = p.check.issues.flatMap((i) => i.elements), view = h("div", { class: "planbox" }), errors = p.check.issues.filter((i) => i.severity === "error").length;
    const show = () => { if (keep.three) { fill(view); requestAnimationFrame(() => plan3d(view, p)); } else fill(view, drawing(p, bad, edit && { keep, run, redraw: draw })); };
    show();
    return h("div", { class: "grid" }, h("div", { class: "grid hero" }, h("section", { class: "panel" }, h("div", { class: "row" }, h("h2", {}, s.version ? `Version ${s.version}${dirty ? ", with unsaved changes" : ""}` : "First plan, not saved"), h("span", { class: "sp" }), h("button", { class: "small", onclick: () => { keep.three = !keep.three; draw(); } }, keep.three ? "Show 2D" : "Show 3D"), !dirty && ["dxf", "ifc"].map((k) => h("a", { class: "btn small", href: `/api${base}/${s.version}/plan.${k}`, download: "" }, k.toUpperCase()))),
        edit && h("div", { class: "row" }, h("button", { class: "main", disabled: !dirty, onclick: save }, s.version ? "Save as new version" : "Save this plan"), h("button", { disabled: !dirty, onclick: undo }, "Undo"), dirty && h("button", { onclick: () => { if (!confirm("Throw away all unsaved changes?")) return; keep.draft = null; keep.pick = null; draw(); } }, "Discard"), dirty && h("span", { class: "dim" }, `${dr.steps.length} unsaved change${dr.steps.length > 1 ? "s" : ""}`)),
        edit && !keep.three && toolbar(keep, draw), view, edit && !keep.three && inspector(p, keep, run, draw)),
      h("div", { class: "grid side" }, chatBox(true),
        h("section", { class: "panel" }, h("h2", {}, "Checks"), s.place.mismatch && h("p", { class: "note" }, s.place.mismatch), h("p", { class: "dim" }, p.check.note), p.check.issues.map((i) => h("div", { class: "note" }, h("strong", {}, i.message), h("div", { class: "dim" }, `${i.rule}${i.clause ? `, ${i.clause}` : ""}`))), h("details", {}, h("summary", {}, `${p.check.passed.length} checks pass`), p.check.passed.map((i) => h("p", { class: "ok" }, `✓ ${i.rule}`, h("span", { class: "dim" }, i.clause ? ` ${i.clause}` : "")))), p.notes.map((x) => h("p", { class: "warn" }, x)),
          h("h3", {}, "Rooms"), table(["Room", "#Inside size", "#Area"], p.derived.rooms.map((r) => [r.name, sides(p.handles.rooms[r.stable_id]), `${m2(r.clear_area_mm2)} sq m`]))))),
      h("section", { class: "panel" }, h("div", { class: "row" }, h("h2", {}, "Quantities and cost from this plan"), h("span", { class: "sp" }), h("strong", {}, money(p.cost.total))), p.cost.no_rate.length > 0 && h("p", { class: "note" }, `Not in the total, no rate yet: ${p.cost.no_rate.join(", ")}.`),
        table(["Work", "#Quantity", "#Rate", "#Amount", "Rate from"], p.cost.lines.map((l) => [l.name, `${num(l.quantity)} ${l.unit}`, l.rate ? money(l.rate) : "–", l.amount ? money(l.amount) : "–", h("span", { class: "dim" }, l.source || "Accept a rate in BOQ & rates")])), h("p", { class: "dim" }, `Not included: ${p.cost.not_included.join("; ")}.`),
        h("div", { class: "row" }, h("button", { class: "main", disabled: !edit || dirty, onclick: act(async () => { if (errors && !confirm(`${errors} rule check(s) failed. Send this plan to the BOQ anyway?`)) return; await send("/to-boq", "POST", { version: s.version, accept_issues: errors > 0 }, "Quantities sent to the BOQ"); }) }, s.in_boq === s.version && s.version ? "Send again" : s.in_boq ? "Update the BOQ with this version" : "Send to BOQ"), dirty && h("span", { class: "dim" }, "Save your changes first."), s.in_boq && h("button", { onclick: openBoq }, "Open Takeoff & BOQ"), s.in_boq && h("span", { class: "dim" }, `The BOQ has version ${s.in_boq}.`))),
      s.versions.length > 0 && h("section", { class: "panel" }, h("h2", {}, "Versions"), table(["#", "What", "By", "When", ""], s.versions.map((v) => [v.version, v.label, v.author, when(v.created_at), v.version !== s.version && h("button", { class: "small", disabled: !edit || dirty, onclick: act(() => send(`/restore/${v.version}`, "POST", undefined, "Brought back as a new version")) }, "Bring back")]))));
  }

  function draw() {
    const tabs = [["place", "1. Place & plot"], ["plan", "2. Design with AI"], ["brief", "or Form"], ["sketch", "or Sketch"]];
    fill(root, h("div", { class: "tabs" }, tabs.map(([k, t]) => h("button", { class: keep.tab === k ? "on" : "", "aria-pressed": String(keep.tab === k), onclick: go(k) }, t))),
      { place: placeTab, brief: briefTab, plan: planTab, sketch: () => sketchEditor({ s, base, edit, send, done: (t = "plan") => { keep.tab = t; } }) }[keep.tab]());
  }
  draw();
  return root;
}
