// Reads every page of the drawing as a floor. A person confirms sizes the plan does not show, then adds the floors to the BOQ.
import { act, api, field, fill, h, money, num, select, table, toast } from "./ui.js";

const GROUPS = [["frame", "Columns, beams and slabs"], ["walls", "Walls"], ["openings", "Doors and windows"], ["finishes", "Plaster, paint, floors, ceilings"], ["plumbing", "Plumbing"], ["electrical", "Electrical"]];
const KIND = { door: "Door", window: "Window", "shaft door": "Shaft door" }, FIX = [["wc", "WC"], ["basin", "Wash basin"], ["urinal", "Urinal"], ["sink", "Sink"], ["skip", "Not a fixture"]];
const HOW = { read: ["ok", "from the drawing"], "worked out": ["ok", "worked out"], assumed: ["warn", "size assumed"], allowance: ["warn", "allowance"] };
const keep = { pid: null, file: null, settings: null, pages: new Set(), known: new Set() };

export function floorsPanel({ pid, catalog, can, openPage, changed }) {
  const base = `/projects/${pid}/sheets`, edit = can("boq.edit"), root = h("div", { class: "grid" });
  let v, timer, turn = 0;
  const load = async (start) => { v = start ? await api(base + "/read", "POST", { again: start === "again" }) : await api(base); if (root.isConnected || start) draw(); };
  const works = (test) => catalog.filter((a) => a.unit === "sqm" && test(a)).map((a) => [a.activity_id, a.name]);
  const doors = works((a) => a.element_type === "opening" && a.formula === "N*L*H" && !/paint|varnish|polish/i.test(a.name)), floorsList = works((a) => a.element_type === "floor" && !/waterproof|paint|topping/i.test(a.name)), ceilings = works((a) => a.element_type === "ceiling" && !/insulation/i.test(a.name));

  function draw() {
    clearTimeout(timer);
    if (keep.pid !== pid || keep.file !== v.drawing?.file) Object.assign(keep, { pid, file: v.drawing?.file, settings: null, pages: new Set(), known: new Set() });
    const S = (keep.settings ||= v.settings), ready = v.floors.filter((f) => f.ready), busy = v.floors.filter((f) => f.status === "reading").length;
    for (const f of ready) if (!keep.known.has(f.page)) { keep.known.add(f.page); keep.pages.add(f.page); }  // tick a floor once, when it is first read
    if (busy) timer = setTimeout(() => root.isConnected && load().catch(() => {}), 2000);
    if (busy || !ready.length) return fill(root, list(S, ready, busy));
    fill(root, list(S, ready, busy), sizes(S), total());
    refresh();
  }

  function list(S, ready, busy) {
    const all = v.floors, waiting = all.some((f) => f.status === "waiting"), failed = all.some((f) => f.status === "failed");
    const note = (f) => [f.off != null && Math.abs(f.off) >= .3 && h("div", { class: "warn" }, `Your scale is ${Math.abs(f.off)}% ${f.off > 0 ? "too long" : "too short"}. `, h("button", { class: "small", disabled: !edit, onclick: fixScale(f) }, "Use the exact scale")),
      f.says?.length > 0 && h("div", { class: "warn" }, `The sheet also says "${f.says.join(", ")}". Check which floor it is.`), f.printed_off != null && Math.abs(f.printed_off) >= 2 && !f.own_scale && h("div", { class: "warn" }, `The sheet says 1:${f.printed}, but its own sizes differ from that by ${Math.abs(f.printed_off)}%. It may have been printed on another paper size. Check one known length.`),
      f.count?.undrawn_beams > 0 && h("div", { class: "warn" }, `${f.count.undrawn_beams} of ${f.count.beams} beams are not drawn on this plan. They are assumed between columns.`), f.count?.minor > 0 && h("div", { class: "dim" }, `${f.count.minor} small squares were not counted as columns. Check them.`),
      f.count?.unsure_rooms > 0 && h("div", { class: "dim" }, `${f.count.unsure_rooms} rooms use the written size, their place is approximate.`), f.hand > 0 && h("div", { class: "warn" }, `${f.hand} marks drawn by hand are on this page. They would count twice.`), f.error && h("div", { class: "badt" }, f.error)];
    const proof = (f) => !f.scale ? "" : f.scale.from_grid ? `${f.scale.from_grid[0]} grid distances agree within ${f.scale.from_grid[1]}%` : f.scale.from_columns ? `from ${f.scale.from_columns[0]} columns` : f.scale.mm_per_point ? "the scale you set" : "not found";
    return h("section", { class: "panel" }, h("div", { class: "row" }, h("h2", {}, "Read the whole drawing"), h("span", { class: "sp" }), busy > 0 && h("span", { class: "dim", role: "status" }, `Reading ${busy} of ${all.length} pages…`), (waiting || failed) && h("button", { class: "main", disabled: !edit || busy > 0, onclick: act(() => load("again")) }, waiting ? `Read ${all.length} page(s)` : "Try again")),
      h("p", { class: "dim" }, "Each page is one floor. Reading happens on this Mac. Nothing is added until you press Add to BOQ."),
      all.some((f) => f.status === "read" && f.by_pen) && h("p", { class: "note" }, "A page has no CAD layers. Its walls, doors and windows were sorted by the thickness of the lines, so check them with See it before you add the floor."),
      all.some((f) => f.status === "read" && !f.layered && !f.by_pen && f.scale.mm_per_point) && h("p", { class: "note" }, "A page has no CAD layers and its lines do not show which are walls. Use the simple tools on the Drawing tab for it."),
      all.some((f) => f.status === "read" && !f.scale.mm_per_point) && h("p", { class: "note" }, "A page has no grid or column sizes to prove its scale. Set its scale on the Drawing tab, then press Read again here."),
      table(["Add", "Floor", "Scale check", "#Columns", "#Walls (m)", "#Doors", "#Windows", "#Rooms", "#Fixtures", "#Floor area", ""], all.map((f) => { const c = f.count || {}; return [
        h("input", { type: "checkbox", "aria-label": `Add ${f.name}`, disabled: !f.ready, checked: f.ready && keep.pages.has(f.page), onchange: (e) => { e.target.checked ? keep.pages.add(f.page) : keep.pages.delete(f.page); refresh(); } }),
        [h("strong", {}, f.name), h("span", { class: "dim" }, ` page ${f.page + 1}`), f.added && h("span", { class: "tag ok" }, "in the BOQ"), note(f)], f.status === "read" ? proof(f) : f.status === "reading" ? "Reading…" : f.status === "waiting" ? "Not read yet" : "Failed",
        num(c.columns), num(c.walls), c.doors == null ? "–" : num(c.doors + c.shafts), num(c.windows), num(c.rooms), num(c.fixtures), f.area ? `${num(f.area)} m²` : "–",
        h("div", { class: "row" }, h("button", { class: "small", onclick: () => openPage(f.page) }, "See it"), f.added && h("button", { class: "small bad", disabled: !edit, onclick: act(async () => { if (!confirm(`Take ${f.name} out of the BOQ? You can undo this.`)) return; changed(await api(`${base}/${f.page}`, "DELETE")); toast("Floor removed"); await load(); }) }, "Remove"))]; }), "Upload a drawing first."));
  }
  const fixScale = (f) => act(async () => { if (f.hand && !confirm("Shapes you drew on this page will be measured again at the exact scale, so their quantities will change. Go on?")) return; changed(await api(`/projects/${pid}/boq/scale`, "POST", { page: f.page, ratio_scale: f.scale.mm_per_point / 1000 })); toast("Scale corrected"); await load(); });

  function sizes(S) {
    const n = (label, get, set, p = {}) => field(label, { type: "number", step: "any", min: 0, value: get, onchange: (e) => { const x = Number(e.target.value); if (e.target.value === "" || !Number.isFinite(x)) return void (e.target.value = get); set(x); refresh(); }, ...p });
    const cell = (label, value, set, wide) => h("input", { type: "number", min: 0, step: "any", value, "aria-label": label, style: `width:${wide || 84}px`, onchange: (e) => { set(Number(e.target.value)); refresh(); } });
    const pick = (label, value, list, set, none) => h("select", { "aria-label": label, onchange: (e) => { set(e.target.value); refresh(); } }, none && h("option", { value: "" }, none), list.map(([k, t]) => h("option", { value: k, selected: k === value }, t)));
    const many = (o) => Object.values(o.floors).reduce((a, b) => a + b, 0), size = (q) => S.openings[q.key] || { width: q.width, height: q.height, sill: q.sill, activity: q.activity }, set = (q, k) => (x) => (S.openings[q.key] = { ...size(q), [k]: x });
    const open = (title, dim, body, on) => h("details", { class: "fold", open: on }, h("summary", {}, h("strong", {}, title), h("span", { class: "dim" }, ` ${dim}`)), body);
    return h("section", { class: "panel" }, h("h2", {}, "Sizes the plan does not show"), h("p", { class: "dim" }, "These start as common values. Change them to match your section and structural drawings."),
      h("div", { class: "row" }, GROUPS.map(([k, t]) => h("label", { class: "check" }, h("input", { type: "checkbox", checked: S.include[k], onchange: (e) => { S.include[k] = e.target.checked; refresh(); } }), t))),
      h("div", { class: "form" }, n("Floor to floor (m)", S.storey, (x) => (S.storey = x)), n("Wall height, under beams (m)", S.wall_height, (x) => (S.wall_height = x)), n("Slab thickness (mm)", S.slab, (x) => (S.slab = Math.round(x))), n("Beam width (mm)", S.beam_width, (x) => (S.beam_width = Math.round(x))),
        select("Beams the plan does not draw", { onchange: (e) => { S.undrawn_beams = e.target.value === "yes"; refresh(); }, value: S.undrawn_beams === false ? "no" : "yes" }, [["yes", "Count them, assumed"], ["no", "Leave them out"]]), n("Beam depth (mm), 0 = span ÷ 12", S.beam_depth, (x) => (S.beam_depth = Math.round(x)), {}), ...["column", "beam", "slab"].map((k) => n(`Steel in ${k}s (kg per m³)`, S.steel[k], (x) => (S.steel[k] = x)))),
      open("Doors, windows and openings", `${v.ask.openings.length} sizes, ${v.ask.openings.reduce((a, q) => a + many(q), 0)} openings. Check height and sill.`, table(["Mark", "Kind", "#How many", "Width (mm)", "Height (mm)", "Sill from floor (mm)", "Work"], v.ask.openings.map((q) => { const s = size(q), name = `${q.tag || KIND[q.kind]} ${q.width}`; return [q.tag || h("span", { class: "dim" }, "no mark"), KIND[q.kind], num(many(q)),
        cell(`Width of ${name}`, s.width, set(q, "width")), cell(`Height of ${name}`, s.height, set(q, "height")), cell(`Sill of ${name}`, s.sill, set(q, "sill")), pick(`Work for ${name}`, s.activity, doors, set(q, "activity"), "Do not add")]; })), true),
      v.ask.symbols.length > 0 && open("Toilet and sink symbols", "Say what each picture is.", h("div", { class: "symbols" }, v.ask.symbols.map((q) => h("div", {}, h("img", { src: "data:image/png;base64," + q.png, alt: `Symbol ${q.size.join(" x ")} mm`, loading: "lazy" }), h("span", { class: "dim" }, `${num(many(q))} drawn, ${q.size.join(" × ")} mm`),
        pick("What it is", S.symbols[q.key] ?? q.guess ?? "", FIX, (x) => { if (x) S.symbols[q.key] = x; else delete S.symbols[q.key]; }, "Not counted")))), true),
      open("Floors, ceilings and electrical by room type", "The plan shows no wiring, so points are an allowance: one for each so many m². 0 means none.", table(["Rooms", "#Area", "Floor", "Ceiling", "Light, m²", "Fan, m²", "5 A socket, m²", "15 A point, m²"], Object.entries(S.rooms).filter(([t]) => v.ask.rooms[t]).map(([t, r]) => { const q = v.ask.rooms[t]; return [[q.label, h("div", { class: "dim" }, `${q.count} spaces`)], num(q.area) + " m²", pick(`Floor in ${q.label}`, r.floor, floorsList, (x) => (r.floor = x), "None"), pick(`Ceiling in ${q.label}`, r.ceiling, ceilings, (x) => (r.ceiling = x), "None"),
        ...["light", "fan", "socket", "power"].map((k) => cell(`${k} in ${q.label}`, r[k], (x) => (r[k] = x), 70))]; }))),
      open("Pipes and taps for each fixture", "Allowance, because pipes are not drawn.", table(["Fixture", ...PIPE.map((p) => p[1])], Object.entries(S.pipes).map(([f, p]) => [FIX.find((x) => x[0] === f)[1], ...PIPE.map(([a, t]) => cell(`${t} for ${f}`, p[a] ?? 0, (x) => { if (x) p[a] = x; else delete p[a]; }, 70))]))));
  }

  const box = h("div", { class: "grid" }), total = () => h("section", { class: "panel" }, h("h2", {}, "What will be added"), box);
  function refresh() { clearTimeout(refresh.t); refresh.t = setTimeout(() => show().catch((e) => fill(box, h("p", { class: "badt" }, e.message))), 250); }
  async function show() {
    const pages = [...keep.pages].filter((p) => v.floors.find((f) => f.page === p)?.ready), mine = ++turn;
    if (!pages.length) return fill(box, h("p", { class: "dim" }, "Tick at least one floor."));
    box.setAttribute("aria-busy", "true");
    const r = await api(base + "/preview", "POST", { pages, settings: keep.settings }).finally(() => box.removeAttribute("aria-busy"));
    if (mine !== turn) return;
    const groups = [...new Set(r.rows.map((x) => x.group))], names = Object.fromEntries(v.floors.map((f) => [f.page, f.name])), again = v.floors.some((f) => f.added && pages.includes(f.page));
    fill(box, h("div", { class: "row" }, h("div", { class: "big" }, money(r.rows.reduce((a, x) => a + x.amount, 0))), h("span", { class: "dim" }, `${pages.length} floor(s), ${r.items} items. BOQ total would go from ${money(r.before)} to ${money(r.total)}.`)),
      r.rows.some((x) => x.placeholder) && h("p", { class: "note" }, "Most rates are still placeholders, so this is not a real estimate. Foundations, stairs, lifts, HVAC, lab gas lines and furniture are not included."),
      v.other_items > 0 && h("p", { class: "note" }, `This project already has ${v.other_items} other items, such as a Design plan or marks drawn by hand. They stay, so check that they belong to the same building.`),
      groups.map((g) => { const rows = r.rows.filter((x) => x.group === g); return h("details", { class: "fold" }, h("summary", {}, h("strong", {}, g), h("span", { class: "dim" }, ` ${rows.length} kinds of work`), h("span", { class: "sp" }), h("span", {}, money(rows.reduce((a, x) => a + x.amount, 0)))),
        table(["Work", "How it was found", ...pages.map((p) => "#" + names[p]), "#Total", "#Amount"], rows.map((x) => [x.name, x.how.map((k) => h("span", { class: "tag " + (HOW[k] || HOW.assumed)[0] }, (HOW[k] || HOW.assumed)[1])), ...pages.map((p) => num(x.floors[p] ?? 0)), `${num(x.quantity)} ${x.unit}`, money(x.amount)]))); }),
      h("div", {}, h("button", { class: "main", disabled: !edit, onclick: act(async () => { if (again && !confirm("Some of these floors are already in the BOQ. Their items will be replaced with these numbers. Go on?")) return; changed(await api(base + "/add", "POST", { pages, settings: keep.settings })); toast(`${pages.length} floor(s) added. Undo takes them back.`); await load(); }) }, again ? "Update the BOQ" : `Add ${pages.length} floor(s) to the BOQ`)));
  }

  fill(root, h("section", { class: "panel" }, h("p", { class: "dim" }, "Loading…")));
  // Pages are read as soon as this opens; a person can still leave and come back.
  api(base).then(async (x) => { v = x; if (!root.isConnected) return; if (edit && v.floors.some((f) => f.status === "waiting" && !f.error)) await load("start"); else draw(); }).catch((e) => fill(root, h("p", { class: "badt" }, e.message)));
  return root;
}
const PIPE = [["ACT-019", "Water pipe 20 mm (m)"], ["ACT-073", "Water pipe 25 mm (m)"], ["ACT-075", "Waste pipe 75 mm (m)"], ["ACT-074", "Soil pipe 110 mm (m)"], ["ACT-275", "Taps"]];
