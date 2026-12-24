// Schedule: a bar for each stage on each floor, the finish date, and planned against done.
import { act, api, dialog, field, fill, h, num, table, toast } from "./ui.js";

const keep = { pid: null, floor: "all", zoom: 0, table: false };
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const NS = "http://www.w3.org/2000/svg";
const svg = (tag, props, ...kids) => { const el = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(props || {})) if (v != null) el.setAttribute(k, v); el.append(...kids.flat().filter((x) => x != null)); return el; };
export const nice = (iso) => (iso ? new Date(iso + "T00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "–");
const month = (m) => new Date(m + "-01T00:00").toLocaleDateString("en-IN", { month: "short", year: "2-digit" });

export function scheduleView({ pid, can, openSite, openBoq }, first) {
  if (keep.pid !== pid) Object.assign(keep, { pid, floor: "all", zoom: 0 });
  let v = first; const root = h("div", { class: "grid" }), edit = can("schedule.edit"), base = `/projects/${pid}/schedule`;
  const put = async (extra) => { v = await api(base, "PUT", { ...v.settings, gangs: {}, ...extra }); draw(); };

  function draw() {
    if (!v.tasks.length) return fill(root, h("section", { class: "panel" }, h("h2", {}, "Nothing to schedule yet"), h("p", { class: "dim" }, "The schedule is made from the BOQ. Measure some work first."), h("div", {}, h("button", { class: "main", onclick: openBoq }, "Open Takeoff & BOQ"))));
    fill(root, top(), chart(), h("div", { class: "grid plan2" }, curve(), needs()), gangs());
  }

  function top() {
    const f = v.forecast, late = v.tasks.filter((t) => t.state === "late").length, s = v.settings;
    const start = h("input", { type: "date", value: s.start || "", disabled: !edit }), end = h("input", { type: "date", disabled: !edit || !s.start, min: s.start || "" });
    return h("section", { class: "panel" }, h("div", { class: "row" }, h("label", {}, "Work starts", start), edit && h("button", { class: s.start ? "" : "main", onclick: act(async () => { if (!start.value) throw new Error("Choose a start date"); await put({ start: start.value }); toast("Start date saved"); }) }, s.start ? "Change start" : "Set start date"),
      s.start && edit && [h("label", {}, "I want it finished by", end), h("button", { class: "main", title: "Adds gangs where they shorten the job most", onclick: act(async () => { if (!end.value) throw new Error("Choose the date you want to finish"); v = await api(base + "/fit", "POST", { finish: end.value }); draw(); toast(v.met ? `Done. With these gangs it finishes on ${nice(v.ends)}.` : `Even with many gangs the earliest finish is ${nice(v.ends)}. Waiting times and floor order set that limit.`, !v.met); }) }, "Work out the gangs")],
      h("span", { class: "sp" }), s.start && edit && h("button", { class: "small", title: "Keep today's plan so later changes show against it", onclick: act(async () => { v = await api(base + "/baseline", "POST", { clear: Boolean(v.baseline) }); draw(); toast(v.baseline ? "Plan kept for comparison" : "Kept plan removed"); }) }, v.baseline ? "Forget kept plan" : "Keep this plan")),
      h("div", { class: "stats" }, stat("Planned finish", nice(v.ends), `${num(v.days)} working days`), stat("Likely finish", f ? nice(f.ends) : "–", f ? (f.late > 0 ? `${num(f.late)} working days late` : f.late < 0 ? `${num(-f.late)} working days early` : "on time") : "set a start date", f?.late > 0 ? "warn" : "ok"),
        stat("Done", v.percent + "%", v.planned == null ? "by value" : `planned by today: ${v.planned}%`), s.start ? stat("Running late", num(late), late ? "tasks behind plan" : "nothing behind plan", late ? "warn" : "ok") : stat("Running late", "Not known yet", "set a start date", "dim")),
      v.baseline && h("p", { class: "dim" }, `Kept plan finishes on ${nice(v.baseline.ends)}. Thin grey bars show it.`), !s.start && h("p", { class: "note" }, "Bars show working days only until you set a start date."));
  }
  const stat = (k, big, small, cls = "") => h("div", {}, h("span", { class: "dim" }, k), h("strong", { class: "statbig " + cls }, big), h("span", { class: "dim" }, small));

  function chart() {
    const floors = [...new Map(v.tasks.map((t) => [t.floor, t.floor_name]))], shown = v.tasks.filter((t) => keep.floor === "all" || t.floor === keep.floor), total = Math.max(v.days, 1);
    const from = keep.floor === "all" ? 0 : Math.min(...shown.map((t) => t.start)), to = keep.floor === "all" ? total : Math.max(...shown.map((t) => t.finish), from + 5), span = to - from, x = (d) => (100 * (d - from)) / span;
    const marks = v.settings.start ? (v.months || []).filter((m) => m.at >= from && m.at < to).map((m) => [m.at, month(m.month)]) : Array.from({ length: 6 }, (_, i) => { const d = Math.round(from + (span * i) / 6); return [d, "Day " + (d + 1)]; });
    const every = Math.ceil(marks.length / (12 * (1 + keep.zoom))), axis = () => h("div", { class: "axis", "aria-hidden": "true" }, marks.filter((_, i) => i % every === 0).map(([d, t]) => h("span", { style: `left:${x(d)}%` }, t)));
    const line = (t) => { const b = v.baseline && t.slip != null ? t.finish - t.slip : null;
      return h("button", { class: "gantt" + (t.critical ? " crit" : ""), "aria-label": `${t.name}, ${t.floor_name}, ${t.percent}% done`, onclick: () => open(t) }, h("span", { class: "gname" }, t.name, t.state === "late" && h("b", { class: "warn" }, " ▲ late")), h("span", { class: "gtrack" }, b != null && t.slip !== 0 && h("i", { class: "was", style: `left:${x(b - (t.finish - t.start))}%;width:${(100 * (t.finish - t.start)) / span}%` }),
        h("i", { class: "gbar", style: `left:${x(t.start)}%;width:${Math.max(0.4, (100 * (t.finish - t.start)) / span)}%`, title: `${t.name}, ${t.floor_name}\n${t.starts ? `${nice(t.starts)} to ${nice(t.ends)}` : `day ${t.start + 1} to ${t.finish}`}\n${t.days} day${t.days === 1 ? "" : "s"}, ${t.gangs} gang${t.gangs === 1 ? "" : "s"}, ${t.percent}% done\n${t.critical ? "No spare time: a delay here delays the finish" : `${t.spare} days spare`}` }, h("u", { style: `width:${t.percent}%` })))); };
    const groups = floors.filter(([f]) => keep.floor === "all" || f === keep.floor), now = v.today != null && v.today >= from && v.today < to;
    return h("section", { class: "panel" }, h("div", { class: "row" }, h("h2", {}, "Plan"), h("span", { class: "sp" }), h("label", { class: "row" }, "Floor", h("select", { onchange: (e) => { keep.floor = e.target.value; draw(); } }, h("option", { value: "all" }, "Whole job"), floors.map(([f, n]) => h("option", { value: f, selected: keep.floor === f }, n)))),
      h("button", { class: "small", disabled: !keep.zoom, "aria-label": "Zoom out", onclick: () => { keep.zoom = Math.max(0, keep.zoom - 1); draw(); } }, "−"), h("button", { class: "small", disabled: keep.zoom > 3, "aria-label": "Zoom in", onclick: () => { keep.zoom++; draw(); } }, "+"), h("button", { class: "small" + (keep.table ? " on" : ""), "aria-pressed": String(keep.table), onclick: () => { keep.table = !keep.table; draw(); } }, "Table")),
      keep.table ? table(["Where", "Work", "Starts", "Ends", "#Days", "#Gangs", "#Spare days", "#Done"], shown.map((t) => [t.floor_name, h("button", { class: "link", onclick: () => open(t) }, t.name), t.starts ? nice(t.starts) : `day ${t.start + 1}`, t.ends ? nice(t.ends) : `day ${t.finish}`, t.days, t.gangs, t.spare, t.percent + "%"]))
        : h("div", { class: "scroll", tabIndex: 0 }, h("div", { class: "ganttbox", style: `width:${100 * (1 + keep.zoom * 0.8)}%` }, axis(), groups.map(([f, n]) => h("div", { class: "gfloor" }, h("div", { class: "gtitle" }, n), shown.filter((t) => t.floor === f).map(line))), now && h("div", { class: "gnow" }, h("i", { style: `left:${x(v.today + 0.5)}%` }, h("span", {}, "today"))))),
      h("div", { class: "row legend" }, h("span", { class: "k gdone" }, "Done"), h("span", { class: "k gleft" }, "To do"), h("span", { class: "k gcrit" }, "No spare time"), h("span", { class: "sp" }), h("span", { class: "dim" }, "Press a bar to change it.")),
      h("p", { class: "dim" }, "Likely finish assumes the work still left goes at the planned speed, starting today. Daily output comes from the activity sheets. The order of work and the waiting times, such as 12 days before walls on a new slab, are common practice, not checked for this job. Let your engineer confirm them."));
  }

  function open(t) {
    const days = h("input", { type: "number", min: 1, max: 3000, value: t.own.days ?? "", placeholder: String(t.days), disabled: !edit }), g = h("input", { type: "number", min: 1, max: 40, value: t.own.gangs ?? "", placeholder: String(t.gangs), disabled: !edit }), nb = h("input", { type: "date", value: t.own.not_before ?? "", disabled: !edit });
    const names = Object.fromEntries(v.tasks.map((x) => [x.key, `${x.name}, ${x.floor_name}`])), save = (body) => act(async () => { v = await api(`${base}/task/${t.key}`, "PUT", body); d.close(); draw(); toast("Saved"); });
    const d = dialog(`${t.name}, ${t.floor_name}`, h("p", {}, t.starts ? `${nice(t.starts)} to ${nice(t.ends)}` : `Day ${t.start + 1} to day ${t.finish}`, `, ${t.days} working day${t.days === 1 ? "" : "s"}. ${t.percent}% done. `, t.critical ? "A delay here delays the finish." : `It can slip ${num(t.spare)} days without delaying the finish.`),
      h("div", { class: "form" }, h("label", {}, "Gangs", g), h("label", {}, "Days (instead of worked out)", days), h("label", {}, "Not before", nb)),
      h("h3", {}, "How the days are worked out"), table(["Work", "#Quantity", "Unit", "#Done", "#Days for one gang"], t.work.map((w) => [w.name, num(w.quantity), w.unit, `${Math.round(w.percent)}%`, num(t.basis.find((b) => b.name === w.name)?.days)])),
      h("h3", {}, "Waits for"), t.need.length ? h("ul", {}, t.need.map((n) => h("li", {}, names[n.key], n.wait > 0 && `, then ${n.wait} working days`))) : h("p", { class: "dim" }, "Nothing. It can start first."),
      edit && h("div", { class: "row" }, h("button", { class: "main", onclick: save({ days: Number(days.value) || null, gangs: Number(g.value) || null, not_before: nb.value || null }) }, "Save"), Object.keys(t.own).length > 0 && h("button", { onclick: save({}) }, "Back to worked-out values")));
    d.classList.add("wide");
  }

  function curve() {
    const box = h("section", { class: "panel" }, h("h2", {}, "Planned and done, % of value"));
    if (!v.curve.length) { box.append(h("p", { class: "dim" }, "Set a start date to see the curve.")); return box; }
    const W = 560, H = 220, L = 34, B = 24, T = 10, R = 12, t0 = +new Date(v.curve[0].day), t1 = Math.max(+new Date(v.curve.at(-1).day), t0 + 864e5), x = (d) => L + ((W - L - R) * Math.min(1, Math.max(0, (+new Date(d) - t0) / (t1 - t0)))), y = (p) => T + (H - T - B) * (1 - p / 100);
    const done = v.actual.filter((a) => a.day >= v.curve[0].day), path = (pts, k) => pts.map((p, i) => `${i ? "L" : "M"}${x(p.day).toFixed(1)} ${y(p[k]).toFixed(1)}`).join(""), tip = h("div", { class: "tip", hidden: true }), hair = svg("line", { y1: T, y2: H - B, stroke: "#93abc8", "stroke-width": 1, visibility: "hidden" });
    const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "curve", role: "img", "aria-label": `Planned today ${v.planned}%, done ${v.percent}%` }, [0, 25, 50, 75, 100].map((p) => [svg("line", { x1: L, x2: W - R, y1: y(p), y2: y(p), stroke: "#1d3a5c", "stroke-width": 1 }), svg("text", { x: L - 6, y: y(p) + 4, "text-anchor": "end" }, String(p))]).flat(),
      svg("text", { x: L, y: H - 6 }, nice(v.curve[0].day)), svg("text", { x: W - R, y: H - 6, "text-anchor": "end" }, nice(v.curve.at(-1).day)), svg("path", { d: path(v.curve, "planned"), fill: "none", stroke: "#3987e5", "stroke-width": 2 }), done.length > 1 && svg("path", { d: path(done, "percent"), fill: "none", stroke: "#199e70", "stroke-width": 2 }), done.map((a) => svg("circle", { cx: x(a.day), cy: y(a.percent), r: 4, fill: "#199e70", stroke: "#0b1428", "stroke-width": 2 })), hair);
    const wrap = h("div", { class: "curvebox", onpointerleave: () => { tip.hidden = true; hair.setAttribute("visibility", "hidden"); }, onpointermove: (e) => { const r = s.getBoundingClientRect(), px = ((e.clientX - r.left) / r.width) * W, near = (list) => list.reduce((a, b) => (Math.abs(x(b.day) - px) < Math.abs(x(a.day) - px) ? b : a)), p = near(v.curve), a = done.filter((q) => q.day <= p.day).at(-1);
      hair.setAttribute("x1", x(p.day)); hair.setAttribute("x2", x(p.day)); hair.setAttribute("visibility", "visible"); tip.hidden = false; tip.style.left = `${Math.min(70, (100 * x(p.day)) / W)}%`; fill(tip, h("strong", {}, nice(p.day)), h("div", {}, `Planned ${p.planned}%`), a && h("div", {}, `Done ${a.percent}% (${nice(a.day)})`)); } });
    wrap.append(s, tip); box.append(wrap, h("div", { class: "row legend" }, h("span", { class: "k gdone" }, "Planned"), h("span", { class: "k gactual" }, "Done, from daily reports")), done.length ? "" : h("p", { class: "dim" }, "The second line starts with the first daily report."));
    return box;
  }

  function needs() {
    const short = v.materials.filter((m) => m.short > 0), label = (m) => m.replaceAll("_", " ");
    return h("section", { class: "panel" }, h("div", { class: "row" }, h("h2", {}, "Material for the next 14 working days"), h("span", { class: "sp" }), h("button", { class: "small" + (short.length ? " main" : ""), onclick: openSite("orders") }, "Order material")), v.today == null ? h("p", { class: "dim" }, "Set a start date to see it.")
      : table(["Material", "#Needed", "#In store", "#On order", "#Short", "Needed from"], v.materials.slice(0, 14).map((m) => [`${label(m.material)}, ${m.unit}`, num(m.need), num(m.on_hand), num(m.coming), h("span", { class: m.short > 0 ? "warn" : "ok" }, m.short > 0 ? num(m.short) : "enough"), h("span", { style: "white-space:nowrap" }, nice(m.by))]), "No work is planned in the next 14 working days."), v.materials.length > 14 && h("p", { class: "dim" }, `${v.materials.length - 14} more materials. The most urgent are shown.`));
  }

  function gangs() {
    const s = v.settings, boxes = v.stages.map((g) => h("label", {}, g.name, h("input", { type: "number", min: 1, max: 40, value: g.gangs, disabled: !edit, name: g.key }))), off = DAYS.map((d, i) => h("label", { class: "check" }, h("input", { type: "checkbox", checked: s.off.includes(i), disabled: !edit, value: i }), d));
    const hol = h("textarea", { rows: 2, disabled: !edit, placeholder: "2027-01-26, 2027-03-22", value: s.holidays.join(", ") });
    return h("details", { class: "panel fold" }, h("summary", {}, "Gangs, days off and holidays"), h("p", { class: "dim" }, "A gang is one crew from the activity sheet. More gangs means fewer days."), h("div", { class: "form" }, boxes), h("h3", {}, "Days off every week"), h("div", { class: "row" }, off), h("label", {}, "Holidays (year-month-day, with commas between)", hol),
      edit && h("div", {}, h("button", { class: "main", onclick: act(async () => { await put({ gangs: Object.fromEntries(boxes.map((b) => [b.lastChild.name, Number(b.lastChild.value)])), off: off.map((o) => o.firstChild).filter((c) => c.checked).map((c) => Number(c.value)), holidays: hol.value.split(/[\s,]+/).filter(Boolean) }); toast("Saved"); }) }, "Save")));
  }
  draw();
  return root;
}
