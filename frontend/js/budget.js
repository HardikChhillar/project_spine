// Budget: a first estimate from the floor area, and how the money moves from budget to paid. All sums are done by the server.
import { act, api, draft, field, fill, h, money, num, rough, select, table, toast } from "./ui.js";

const STEPS = [["budget", "Early budget", "budget"], ["boq", "BOQ", "boq"], ["ordered", "Ordered, with GST", "procure"], ["billed", "Bills approved", "bills"], ["paid", "Paid", "bills"]];
export function moneyPanel(m, go, title = "Where the money is") {
  const most = Math.max(...STEPS.map(([k]) => m[k] || 0), 1);
  return h("section", { class: "panel" }, h("h2", {}, title), h("div", { class: "flow" }, STEPS.map(([k, name, view]) => h("button", { class: "flowrow", onclick: go(view), title: `Open ${name}` }, h("span", {}, name), h("span", { class: "bar tall one" }, h("i", { style: `width:${(100 * (m[k] || 0)) / most}%` })), h("strong", {}, m[k] == null ? "not made" : k === "budget" || (k === "boq" && m.draft?.rates) ? rough(m[k]) : money(m[k]))))),
    draft(m.draft), m.budget && m.boq > 0 && Math.abs(m.boq / m.budget - 1) > 0.2 && h("p", { class: "note" }, `The BOQ is ${Math.round(100 * Math.abs(m.boq / m.budget - 1))}% ${m.boq > m.budget ? "above" : "below"} the early budget. ${m.boq > m.budget ? "Check the rates and quantities." : "Work may be missing from the BOQ, or the budget may use the wrong kind of building."}`), m.boq > 0 && m.ordered > m.boq && h("p", { class: "note" }, "Orders are above the BOQ total."), h("p", { class: "dim" }, "The BOQ is without GST unless you add it in its rates. Orders and bills include GST. Labour is in the BOQ but not in orders, so the bars are a guide, not an account."));
}

export function budgetView({ pid, can, go }, first) {
  const root = h("div", { class: "grid" }), edit = can("budget.edit"), c = first.choices;
  let v = first, est = v.estimate, x = { use: "home", structure: "rcc", storeys: 1, basement: 0, stilt: 0, foundation: "normal", fire: "none", lifts: 0, fees: true, index: 100, contingency: 5, ...v.suggest, ...v.inputs }, wait = 0;
  const out = h("section", { class: "panel" });
  const clean = () => { const b = { ...x }; for (const k of ["area", "storeys", "height", "basement", "stilt", "lifts", "index", "contingency"]) { if (b[k] === "" || b[k] == null) delete b[k]; else b[k] = Number(b[k]); } return b; };
  const work = async () => { if (!Number(x.area)) { est = null; return show(); } try { est = await api(`/projects/${pid}/budget/try`, "POST", clean()); show(); } catch (e) { est = null; show(e.message); } };
  const set = (k) => (e) => { x[k] = e.target.type === "checkbox" ? e.target.checked : e.target.value; clearTimeout(wait); wait = setTimeout(work, 250); };
  const n = (label, k, props = {}) => field(label, { type: "number", min: 0, step: "any", disabled: !edit, value: x[k] ?? "", oninput: set(k), ...props }), pick = (label, k, o) => select(label, { disabled: !edit, value: x[k], onchange: set(k) }, Object.entries(o));
  function show(problem) {
    fill(out, h("h2", {}, "First estimate"), problem ? h("p", { class: "note" }, problem) : !est ? h("p", { class: "dim" }, "Enter the floor area to see it.") : [h("div", { class: "big" }, rough(est.total)), h("p", {}, `Likely between ${rough(est.low).slice(6)} and ${rough(est.high).slice(6)}. That is ${money(est.per_sqm)} for 1 sq m, or ${money(est.per_sqft)} for 1 sq ft.`),
      table(["Part", "How", "#Amount"], est.lines.map((l) => [l.name, h("span", { class: "dim" }, l.how, l.item && ` (item ${l.item})`), money(l.amount)])), edit && h("div", {}, h("button", { class: "main", onclick: act(async () => { v = await api(`/projects/${pid}/budget`, "PUT", clean()); est = v.estimate; draw(); toast("Budget saved"); }) }, v.inputs ? "Save changes" : "Save as the budget"))],
    h("p", { class: "dim" }, `${v.source.name}, from ${v.source.effective}. ${v.source.status}. ${v.source.note}`));
  }
  function draw() {
    fill(root, moneyPanel(v.money, go), h("div", { class: "grid two" }, h("section", { class: "panel" }, h("h2", {}, "The building"), v.suggest.area && !v.inputs && h("p", { class: "note good" }, `Floor area ${num(v.suggest.area)} sq m comes from your project. For more floors, enter the area of all floors together.`),
      h("div", { class: "form roomy" }, pick("Use", "use", c.use), pick("Structure", "structure", c.structure), n("Built-up area, all floors above ground (sq m)", "area"), n("Storeys", "storeys", { min: 1, max: 60, step: 1 }), n("Floor height (m)", "height", { placeholder: String(c.height[x.use]) }), n("Basement (sq m)", "basement"), n("Open parking floor, stilt (sq m)", "stilt"), pick("Foundation", "foundation", { normal: "Normal, up to 1.2 m deep", raft: "Raft", pile: "Piles, up to 15 m" }), pick("Fire fighting", "fire", c.fire), n("Lifts", "lifts", { step: 1 }), n("Local price level (Delhi, April 2025 = 100)", "index"), n("For unexpected costs (%)", "contingency", { max: 30 })),
      h("label", { class: "check" }, h("input", { type: "checkbox", checked: x.fees, disabled: !edit, onchange: set("fees") }), "Include consultants and quality checks"), h("p", { class: "dim" }, "Ask the local CPWD or PWD office for the price level of your city.")), out));
    show();
  }
  draw(); if (!est) work();
  return root;
}
