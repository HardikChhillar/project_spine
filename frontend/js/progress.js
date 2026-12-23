// Mission Control's 3D drawing with the list of work, done and remaining.
import { act, api, fill, h, money, num } from "./ui.js";
import { drawing3d } from "./model3d.js";
import { openSheet } from "./sheet.js";

const keep = { page: null, pid: null, filter: "all" };
export async function progressPanel(pid, can, openBoq) {
  if (keep.pid !== pid) Object.assign(keep, { pid, page: null, filter: "all" });
  const root = h("section", { class: "panel" });
  async function load() {
    const m = await api(`/projects/${pid}/plan/model` + (keep.page == null ? "" : `?page=${keep.page}`)).catch((e) => { if (keep.page) return api(`/projects/${pid}/plan/model`); throw e; });
    keep.page = m.page;
    let p = m.progress, view = null, chosen = null;
    const box = h("div", { class: "model" }), list = h("div", {}), top = h("div", { class: "grid" }), card = h("div", { class: "picked" }), names = Object.fromEntries(p.items.map((i) => [i.item_id, i]));
    const off = new Set(m.unplaced), edit = can("progress.edit");
    const save = (id) => act(async (e) => { const v = Number(e.target.value); try { p = await api(`/projects/${pid}/plan/progress/${encodeURIComponent(id)}`, "PUT", { percent: v }); view?.set(id, v); } finally { p.items.forEach((i) => (names[i.item_id] = i)); head(); rows(); show(); } });
    const slider = (i) => h("div", { class: "slide" }, h("input", { type: "range", min: 0, max: 100, step: 5, value: i.percent, disabled: !edit, "aria-label": `Percent done: ${i.description}`, oninput: (e) => { e.target.nextSibling.textContent = e.target.value + "%"; view?.set(i.item_id, Number(e.target.value)); }, onchange: save(i.item_id) }), h("span", {}, i.percent + "%"));
    const sheetButton = (i) => i.activity_id && h("button", { class: "small", onclick: act(() => openSheet(pid, i.activity_id, can)) }, "Activity sheet");
    function head() {
      const todo = p.items.length - p.finished - p.started;
      fill(top, h("div", { class: "row" }, h("h2", {}, "The building: done and remaining"), h("span", { class: "sp" }), h("strong", { class: "ok" }, `${p.percent}% done by value`)),
        h("div", { class: "bar tall", role: "progressbar", "aria-valuenow": p.percent, "aria-valuemin": 0, "aria-valuemax": 100, "aria-label": "Work done" }, h("i", { style: `width:${p.percent}%` })),
        h("div", { class: "row legend" }, h("span", { class: "k done" }, `Done: ${p.finished}`), h("span", { class: "k doing" }, `In progress: ${p.started}`), h("span", { class: "k todo" }, `Remaining: ${todo}`), h("span", { class: "sp" }), h("span", { class: "dim" }, `${money(p.done)} of ${money(p.value)}`)));
    }
    function show() {
      const i = names[chosen]; card.hidden = !i; if (!i) return;
      fill(card, h("strong", {}, i.activity), h("div", { class: "dim" }, i.description), h("div", {}, i.quantity == null ? "Quantity needs review" : `${num(i.quantity)} ${i.unit} · ${money(i.value)}`), slider(i), h("div", { class: "row" }, sheetButton(i)));
    }
    const pick = (id) => { chosen = id; view?.pick(id); show(); };
    function rows() {
      const f = { all: () => true, todo: (i) => i.percent < 100, done: (i) => i.percent === 100 }, items = p.items.filter(f[keep.filter]);
      fill(list, h("div", { class: "row" }, [["all", "All work"], ["todo", "Remaining"], ["done", "Done"]].map(([k, t]) => h("button", { class: "small" + (keep.filter === k ? " on" : ""), "aria-pressed": String(keep.filter === k), onclick: () => { keep.filter = k; rows(); } }, t))),
        items.length ? h("div", { class: "work" }, items.map((i) => h("div", { class: "job" }, h("div", {}, h("strong", {}, i.activity), h("div", { class: "dim" }, i.description)), slider(i), h("div", { class: "row" }, sheetButton(i),
          off.has(i.item_id) ? h("span", { class: "dim" }, "not in 3D") : view && m.elements.some((e) => e.item_id === i.item_id) && h("button", { class: "small", onclick: () => { pick(i.item_id); box.scrollIntoView({ block: "center" }); } }, "Show in 3D"))))) : h("p", { class: "dim" }, "Nothing here."));
    }
    const ask = (text) => h("div", { class: "note" }, text, h("div", {}, h("button", { class: "main", onclick: openBoq }, "Open Takeoff & BOQ")));
    head();
    if (m.scale && m.elements.length) view = drawing3d(box, m, `/api/projects/${pid}/boq/page/${m.page}?zoom=2`, pick);
    rows(); show();
    fill(root, top, !m.pages ? ask("Add a drawing to see this project in 3D.") : !m.scale ? ask("Set the scale of this page on the drawing to see it in 3D.") : !m.elements.length ? ask("Nothing on this page has a position yet. Scan it, or mark walls, slabs and floors on it.") :
      h("div", { class: "stagebox" }, box, card, h("div", { class: "row tools" }, h("button", { class: "small", onclick: () => view?.home() }, "Reset view"), h("span", { class: "dim" }, "Drag to turn, scroll to zoom, click an item"))),
      m.pages > 1 && h("div", { class: "row" }, h("button", { class: "small", disabled: !keep.page, onclick: act(async () => { keep.page--; await load(); }) }, "Previous page"), `Page ${m.page + 1} of ${m.pages}`, h("button", { class: "small", disabled: keep.page + 1 >= m.pages, onclick: act(async () => { keep.page++; await load(); }) }, "Next page")),
      m.elements.length > 0 && h("p", { class: "dim" }, "Lengths and thicknesses come from your measurements. A plan does not give levels, so heights above the ground are assumed.", off.size > 0 && ` ${off.size} item(s) have no outline on the drawing, so they are only in the list. Mark them on the drawing to see them in 3D.`), list);
  }
  await load();
  return root;
}
