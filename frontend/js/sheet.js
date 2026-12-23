// Activity sheet: what one kind of work costs, how long it takes and what it uses.
import { act, api, dialog, field, fill, h, money, num, table, toast } from "./ui.js";

export async function openSheet(pid, aid, can, changed) {
  const base = `/projects/${pid}/plan/activity/${aid}`, body = h("div", { class: "grid" });
  let s = await api(base);
  const d = dialog(`${s.activity.name} · activity sheet`, body);
  d.classList.add("wide");
  const put = async (path, data) => { s = await api(base + path, "PUT", data); draw(); toast("Saved"); changed?.(); };
  function editPrice(m) {
    const p = dialog(`Price of ${m.material.replaceAll("_", " ")}`, h("form", { onsubmit: act(async (e) => { const v = new FormData(e.target); await put(`/price/${m.material}`, { price: Number(v.get("price")), source: v.get("source") }); p.close(); }) },
      field(`Price per ${m.unit} (₹)`, { name: "price", type: "number", step: "any", min: 0.001, required: true, value: m.price ?? "" }), field("Where it comes from", { name: "source", required: true, maxLength: 160, placeholder: "e.g. supplier quote, 12 Jan" }), h("button", { class: "main" }, "Save price")));
  }
  function draw() {
    const a = s.activity, u = a.unit, biggest = Math.max(...s.cost.map((c) => Math.abs(c.per_unit)), 1), rest = s.cost.at(-1).per_unit, days = (n) => `${n} day${n === 1 ? "" : "s"}`;
    fill(body, 
      h("p", {}, a.spec), h("div", { class: "row" }, h("span", { class: "tag ok" }, `measured per ${u}`), a.facts.map((f) => h("span", { class: "tag" }, f))),
      h("div", { class: "stats" }, [["Quantity", `${num(s.quantity)} ${u}`], ["Cost", money(s.amount)], ["Time", `${num(s.duration.days)} days`], ["Time left", `${num(s.duration.days_left)} days`]].map(([l, v]) => h("div", {}, h("span", { class: "dim" }, l), h("strong", {}, v)))),
      !s.quantity && h("p", { class: "note" }, "Nothing measured for this work yet, so only the per-unit figures are filled in."),
      h("h3", {}, "Cost breakdown"),
      table(["Part", "", `#Per ${u}`, "#This project"], [...s.cost.map((c) => [c.part, h("div", { class: "bar" }, h("i", { style: `width:${Math.max(0, (c.per_unit / biggest) * 100)}%` })), money(c.per_unit), money(c.total)]), [h("strong", {}, "Rate"), s.is_sample ? h("span", { class: "tag warn" }, s.rate_source === "Placeholder" ? "placeholder rate" : "worked-out rate, not a quote") : h("span", { class: "dim" }, s.rate_source), money(s.rate), money(s.amount)]]),
      rest < 0 && h("p", { class: "note" }, "Materials and labour alone cost more than this rate. The rate, a price or the daily output needs correcting."),
      h("h3", {}, `Rate analysis for 1 ${u}`),
      table(["Code", "Description", "Unit", "#Quantity", "#Rate", "#Amount"], ["Materials", "Labour", "Machines"].flatMap((b) => { const x = s.analysis.lines.filter((l) => l.block === b); return x.length ? [["", h("strong", {}, b), "", "", "", ""], ...x.map((l) => [l.code || "–", l.name, l.unit, Number(l.quantity.toPrecision(4)), l.rate == null ? h("span", { class: "warn" }, "not set") : money(l.rate), l.amount == null ? "–" : money(l.amount)])] : []; }).concat([
        ["", h("strong", {}, "Total"), "", "", "", money(s.analysis.base)], ["", `Add ${num(s.analysis.markup.water)}% water charges`, "", "", "", money(s.analysis.water)], ["", `Add ${num(s.analysis.markup.overhead)}% contractor's overheads and profit`, "", "", "", money(s.analysis.overhead)],
        ...(s.analysis.markup.gst ? [["", `Add ${num(s.analysis.markup.gst)}% GST`, "", "", "", money(s.analysis.gst)]] : []), ["", h("strong", {}, `Cost of 1 ${u}`), "", "", "", h("strong", {}, money(s.analysis.rate))]])),
      s.analysis.unpriced.length > 0 ? h("p", { class: "note" }, `Not complete. Set a price for: ${s.analysis.unpriced.join(", ")}.`) : h("p", {}, `The rate in use is ${money(s.rate)}, which is ${money(Math.abs(s.rate - s.analysis.rate))} ${s.rate >= s.analysis.rate ? "above" : "below"} this analysis. `, h("button", { class: "small", disabled: !can("rate.accept") || Math.abs(s.rate - s.analysis.rate) < 0.005 && !s.is_sample, onclick: act(async () => { s = await api(base + "/use-rate", "POST"); draw(); toast("Rate accepted"); changed?.(); }) }, "Use the analysed rate")),
      h("form", { class: "row", onsubmit: act(async (e) => { const v = new FormData(e.target); await put("/markup", { water: Number(v.get("water")), overhead: Number(v.get("overhead")), gst: Number(v.get("gst")) }); }) },
        [["Water %", "water"], ["Overheads and profit %", "overhead"], ["GST %", "gst"]].map(([l, n]) => field(l, { name: n, type: "number", step: "any", min: 0, required: true, value: s.analysis.markup[n] })), h("button", { disabled: !can("rate.accept") }, "Apply to whole project")),
      h("p", { class: "dim" }, "Same order as CPWD's Analysis of Rates. CPWD's own sheets use 1% water and 15% overheads and profit."),
      h("h3", {}, "Duration breakdown"),
      h("form", { class: "row", onsubmit: act(async (e) => { const v = new FormData(e.target); await put("/pace", { output: Number(v.get("output")), crews: Number(v.get("crews")) }); }) },
        field(`One crew does (${u} per day)`, { name: "output", type: "number", step: "any", min: 0.001, required: true, value: s.pace.output }), field("Crews working", { name: "crews", type: "number", min: 1, max: 200, required: true, value: s.pace.crews }), h("button", { disabled: !can("boq.edit") }, "Recalculate"),
        h("span", { class: "dim" }, `${num(s.quantity)} ÷ ${num(s.pace.output)} ÷ ${s.pace.crews} = ${num(s.duration.days)} working days`)),
      table(["One crew", "#People", "#Wage a day", "#Worker-days here"], s.pace.crew.map((c) => [c.role, c.count, money(c.wage), num(c.count * s.duration.crew_days)])),
      s.machines.length > 0 && table(["Machine", "#In use", "#Hire a day", "Price from"], s.machines.map((m) => [m.machine, num(m.per_day), money(m.price), m.source])),
      s.duration.wait > 0 && h("p", { class: "note" }, `Also allow up to ${days(s.duration.wait)} for curing, props or drying after the work. This is not in the working days above. See the site rules below.`),
      h("h3", {}, "Rules we follow"),
      h("h4", {}, "Measuring"),
      h("ul", { class: "rules" }, s.rules.measure.map((r) => h("li", {}, h("span", {}, r.text), h("span", { class: "dim" }, r.ref), r.auto && h("span", { class: "tag ok" }, "applied for you")))),
      s.rules.practice.length > 0 && [h("h4", {}, "On site"), h("ul", { class: "rules" }, s.rules.practice.map((r) => h("li", {}, h("span", {}, r.text), h("span", { class: "dim" }, r.ref), r.wait > 0 && h("span", { class: "tag warn" }, `allow ${days(r.wait)}`))))],
      h("p", { class: "dim" }, s.rules.note),
      h("h3", {}, "Material breakdown"),
      table(["Material", `#Per ${u}`, "#This project", "#Price", "#Cost", "Price from", ""], s.materials.map((m) => [m.material.replaceAll("_", " "), `${num(m.per_unit)} ${m.unit}`, `${num(m.quantity)} ${m.unit}`, m.price == null ? h("span", { class: "warn" }, "not set") : money(m.price), m.cost == null ? "–" : money(m.cost), m.source || "–",
        h("button", { class: "small", disabled: !can("rate.accept"), onclick: () => editPrice(m) }, "Set price")]), "This work uses no listed materials."),
      s.items.length > 0 && [h("h3", {}, "Where it is measured"), table(["Item", "Description", "#Quantity", "#Done"], s.items.map((i) => [i.item_id, i.description, num(i.quantity), i.percent + "%"]))],
      h("p", { class: "dim" }, "Wages and most prices are from your CPWD list. Crew sizes, daily output and material amounts are starting assumptions. Check them before planning with them."));
  }
  draw();
}
