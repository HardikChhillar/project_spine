// Safety & Carbon: the structural and the sustainability rating, and the questions behind them. All sums are done by the server.
import { act, api, field, fill, h, num, select, table, toast } from "./ui.js";

const WORDS = { "L/T/U or Setbacks": "L, T or U shape, or cut back", "Soft-storey/Mass-irreg": "Yes", ">450": "More than 450 mm", "300-450": "300 to 450 mm", "<300": "Less than 300 mm", "<=3": "Up to 3", "4-5": "4 or 5", ">=6": "6 or more", "Flat-Mild": "Flat or gentle",
  Rigid: "Rigid (concrete slab)", "Semi-rigid": "Partly rigid", Flexible: "Flexible (wood, sheet or mud)", Lintel: "At door-top level only", "Lintel+Roof": "Door-top and roof level", Complete: "At every level" };
const say = (key, v) => (key === "Vertical_Irregularity" && v === "None" ? "No" : WORDS[v] || v), tone = (g) => (!g ? "dim" : "AB".includes(g[0]) && !/[DE]/.test(g) ? "ok" : /[DE]/.test(g) && !g.includes("–") ? "danger" : "warn");
const signed = (n) => (n > 0 ? "+" : n < 0 ? "−" : "") + Math.abs(n);
const badge = (g, name) => h("div", { class: `grade ${tone(g)}`, role: "img", "aria-label": `${name}: ${g || "not rated yet"}` }, g || "?");
const ladder = (g) => h("div", { class: "ladder", "aria-hidden": "true" }, [..."ABCDE"].map((x) => { const [a, b = a] = (g || "").split("–"); return h("i", { class: a && x >= a && x <= b ? tone(x) : "" }, x); }));
const damage = (s) => s.state ? { "No damage": "No damage expected in the screening", Slight: "Slight earthquake damage expected", Moderate: "Moderate earthquake damage expected", Severe: "Severe earthquake damage expected", Collapse: "Risk of collapse in an earthquake" }[s.state] : `From ${s.best.toLowerCase()} to ${s.worst.toLowerCase()} in an earthquake, until all is answered`;

function pair(r, more) {
  const s = r.structure, g = r.green;
  return h("div", { class: "rates" }, h("div", { class: "rate" }, badge(s.grade, "Structural rating"), h("div", {}, h("strong", {}, "Structural rating"), h("div", { class: tone(s.grade) }, damage(s)), h("div", {}, "A first screening. A structural engineer must check it."), h("div", { class: "dim" }, `${s.known} of ${s.of} points known · ${s.type_name}${s.assumed_type ? " (assumed)" : ""}`), more && ladder(s.grade))),
    h("div", { class: "rate" }, badge(g.grade, "Sustainability rating"), h("div", {}, h("strong", {}, "Sustainability rating"), h("div", { class: tone(g.grade) }, g.score == null ? "Needs a plan or a BOQ" : `${g.score} of 100${g.partial ? ", part of it not known" : ""}`), h("div", { class: "dim" }, g.energy_gj ? `${num(g.energy_gj)} GJ and ${num(g.carbon_t)} t CO₂e in materials` + (g.saving > 0 ? `, ${g.saving}% below usual` : "") : "Earthquake and material checks in one place"), more && ladder(g.grade))));
}
const flat = (r) => ({ structure: r.structure, green: { ...r.green, energy_gj: r.green.materials?.energy_gj, carbon_t: r.green.materials?.carbon_t, saving: r.green.materials?.saving } });

export function safetyView({ pid, can, openDesign, openBoq }, first) {
  const root = h("div", { class: "grid" }), edit = can("safety.edit");
  let r = first;
  const save = (change) => act(async (e) => { const next = { ...r.inputs, ...change(e.target.value) }; for (const k of Object.keys(next)) if (next[k] === "" || next[k] == null) delete next[k]; try { r = await api(`/projects/${pid}/ratings`, "PUT", next); } finally { draw(); } toast("Saved"); });
  const pick = (label, key, options, value) => select(label, { disabled: !edit, value, onchange: save((v) => ({ [key]: v })) }, options);
  const number = (label, key, hint, props = {}) => field(label, { type: "number", min: 0, step: "any", disabled: !edit, value: r.inputs[key] ?? "", placeholder: hint, onchange: save((v) => ({ [key]: v === "" ? null : Number(v) })), ...props });

  function question(i) {
    const own = i.from === "you" && i.key !== "Stories", options = [["", i.read && i.key !== "Stories" ? `From the drawing: ${say(i.key, i.read)}` : "Not answered"], ...i.options.map((o) => [o, say(i.key, o)])];
    const input = i.key === "Stories" ? h("input", { type: "number", min: 1, max: 100, step: 1, "aria-label": i.label, disabled: !edit, value: r.inputs.storeys ?? "", placeholder: i.answer ? say(i.key, i.answer) : "Not answered", onchange: save((v) => ({ storeys: v === "" ? null : Number(v) })) })
      : h("select", { "aria-label": i.label, disabled: !edit, onchange: save((v) => { const a = { ...(r.inputs.answers || {}) }; if (v) a[i.key] = v; else delete a[i.key]; return { answers: a }; }) }, options.map(([v, t]) => h("option", { value: v, selected: v === (own ? i.answer : "") }, t)));
    return [h("div", {}, i.label, i.why && i.why !== "Your answer" && h("div", { class: "dim" }, i.why)), input, i.points == null ? h("span", { class: "dim" }, `${signed(i.worst)} to ${signed(i.best)}`) : h("span", { class: i.points < 0 ? "warn" : i.points > 0 ? "ok" : "dim" }, signed(i.points))];
  }

  function draw() {
    const s = r.structure, g = r.green, m = g.materials, c = r.choices, x = r.inputs, list = (o) => Object.entries(o);
    fill(root, h("section", { class: "panel" }, pair(flat(r), true), r.stale && h("p", { class: "note" }, "The plan is newer than the BOQ. Send it to the BOQ again to update this."),
        h("p", { class: "dim" }, `${{ boq: "Materials come from the BOQ.", plan: "Materials come from the latest plan.", none: "Draw a plan or add work to the BOQ to rate the materials." }[g.source]} ${s.note}`), g.source === "none" && h("div", { class: "row" }, h("button", { class: "main", onclick: openDesign }, "Open Design"), h("button", { onclick: openBoq }, "Open Takeoff & BOQ"))),
      h("section", { class: "panel" }, h("h2", {}, "Structural rating: earthquake screening"),
        h("div", { class: "form" }, pick("Type of building", "type", [["", "Not answered (concrete frame assumed)"], ...list(c.type)], x.type || ""), pick("Earthquake zone (IS 1893:2016)", "zone", [["", "Not known"], ...["II", "III", "IV", "V"].map((z) => [z, `Zone ${z}`])], x.zone || "")),
        h("p", { class: "dim" }, "The zone sets how strict the opening limits are (IS 4326:1993, Table 4). It is not in the score. Ask your structural engineer for the zone and the soil report."),
        s.missing.length > 0 && h("p", { class: "note" }, `${s.missing.length} point${s.missing.length > 1 ? "s are" : " is"} not answered, so the rating is a range.`),
        h("div", { class: "open" }, table(["Point", "Answer", "#Score"], s.items.map(question))),
        h("p", {}, s.score == null ? `Score between ${s.low} and ${s.high}. ` : `Score ${s.score}. ${s.better_than}% of similar buildings in the study would score lower. `, h("span", { class: "dim" }, `This type starts at ${s.base}.${s.top_grade === "A" ? "" : ` The best this method can give it is ${s.top_grade}.`}`)),
        s.fixes.length > 0 && h("div", { class: "note" }, h("strong", {}, "What lowers it most"), h("ul", {}, s.fixes.map((f) => h("li", {}, `${f.label} (−${f.gain})`))))),
      h("div", { class: "grid two" }, h("section", { class: "panel" }, h("h2", {}, "Sustainability rating"), h("div", { class: "parts" }, g.parts.map((p) => h("div", {}, h("div", { class: "row" }, h("span", {}, p.label), h("span", { class: "sp" }), h("strong", {}, `${p.points} / ${p.most}`)), h("div", { class: "bar" }, h("i", { style: `width:${100 * p.points / p.most}%` })), h("div", { class: "dim" }, p.detail)))),
          h("p", { class: "dim" }, `${g.partial ? `Only ${g.of} of 100 points can be known now, so the score is worked out from those. ` : ""}${g.note} A from 80, B from 65, C from 50, D from 35.`)),
        h("section", { class: "panel" }, h("h2", {}, "Greener choices"), h("div", { class: "form roomy" }, pick("Walls of the plan", "walls", list(c.walls), x.walls || "brick"), pick("Cement", "cement", list(c.cement), x.cement || "opc"), pick("Reinforcement steel", "steel", list(c.steel), x.steel || "average")),
          h("p", { class: "dim" }, r.in_boq ? "The wall choice changes the plan's quantities and cost. Send the plan to the BOQ again to use it there. Cement and steel count at once." : "The wall choice changes the plan's quantities and cost. Your engineer must agree to any change of material."),
          g.ideas.length > 0 && [h("h3", {}, "What each change would save"), g.ideas.map((i) => h("div", { class: "row" }, h("span", {}, i.label), h("span", { class: "sp" }), h("strong", { class: "ok" }, `−${i.saves}%`)))])),
      m && h("section", { class: "panel" }, h("h2", {}, "Energy and carbon in the materials"), h("div", { class: "stats" }, [["Energy", `${num(m.energy_gj)} GJ`, `usual way: ${num(m.usual_gj)} GJ`], ["Carbon", `${num(m.carbon_t)} t`, "CO₂ equivalent"], m.per_sqm && ["For 1 sq m", `${m.per_sqm.gj} GJ`, `${num(m.per_sqm.kg)} kg CO₂e`], m.area && ["Floor area", `${num(m.area)} sq m`, g.area_from]].filter(Boolean).map(([a, b, d]) => h("div", {}, h("span", { class: "dim" }, a), h("strong", { class: "statbig" }, b), h("span", { class: "dim" }, d)))),
        m.groups.length > 0 && table(["Material", "Share", "#Energy, GJ", "#Carbon, t"], m.groups.map((k) => [k.name, h("div", { class: "row share" }, h("div", { class: "bar" }, h("i", { style: `width:${k.share}%` })), `${k.share}%`), num(k.gj), num(k.carbon_t)])),
        m.allowed.length > 0 && h("p", { class: "note" }, `The structure is not measured yet, so ${m.allowed.join(" and ")} for each sq m of floor is assumed. Enter your engineer's figures below, or add the concrete and steel to the BOQ.`), m.structure_missing && !m.area && h("p", { class: "note" }, "Concrete or steel is missing from the BOQ. Enter the floor area so an allowance can be added."),
        h("div", { class: "form" }, number("Built-up area, all floors (sq m)", "area", m.area ? num(m.area) : "e.g. 120"), m.structure_missing && number("Concrete for 1 sq m of floor (m³)", "concrete", String(c.concrete), { max: 3 }), m.structure_missing && number("Steel for 1 sq m of floor (kg)", "rebar", String(c.rebar), { max: 400 })),
        m.not_counted.length > 0 && h("details", {}, h("summary", {}, `${m.not_counted.length} materials not counted`), h("p", { class: "dim" }, `No checked Indian value: ${m.not_counted.map((n) => n.replaceAll("_", " ")).join(", ")}.`)),
        h("details", {}, h("summary", {}, "Where the values come from, and how they differ from the first workbook"), h("p", {}, h("a", { href: r.values.url, target: "_blank", rel: "noopener" }, r.values.source)), h("p", { class: "dim" }, r.values.note),
          h("p", { class: "dim" }, "For comparison, published totals for whole Indian buildings: 2.92 GJ for 1 sq m (brick walls) and 4.21 (concrete frame), Reddy and Jagadish 2003; 7.35 for a 4-storey concrete frame in Allahabad, Ramesh and others 2013. They count in different ways, so do not compare them exactly."),
          table(["Workbook item", "Unit", "#Workbook, MJ", "#Used here, MJ", "Why"], r.values.compare.map((k) => [k[0], k[1], num(k[2]), k[3] == null ? "not counted" : num(k[3]), h("span", { class: "dim" }, k[4])])))));
  }
  draw();
  return root;
}
