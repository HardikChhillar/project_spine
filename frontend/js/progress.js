// Mission Control: the building in 3D, how each trade runs from drawing to BOQ, and the work done.
import { act, api, fill, h, money, num } from "./ui.js";
import { openSheet } from "./sheet.js";
import { TRADE, tower3d } from "./tower3d.js";

const keep = { pid: null, filter: "all", trade: null, floor: null, mode: "trade" };
const READ = { Frame: "columns and beams", Walls: "m of walls", "Doors and windows": "openings", Finishes: "rooms", Plumbing: "fixtures", Electrical: "" };
const lakh = (n) => (n >= 1e7 ? `₹ ${num(+(n / 1e7).toFixed(2))} crore` : n >= 1e5 ? `₹ ${num(+(n / 1e5).toFixed(2))} lakh` : money(n));

export async function progressPanel(pid, can, open) {
  if (keep.pid !== pid) Object.assign(keep, { pid, filter: "all", trade: null, floor: null });
  const m = await api(`/projects/${pid}/tower`), root = h("div", { class: "grid" }), edit = can("progress.edit");
  let p = m.progress, view = null, chosen = null, page = null;
  const names = Object.fromEntries(p.items.map((i) => [i.item_id, i])), pageOf = {};
  for (const f of m.floors) for (const e of f.elements) pageOf[e.item_id] = f.page;
  if (!m.floors.some((f) => f.page === keep.floor)) keep.floor = null;

  const host = h("div", { class: "tower" }), card = h("div", { class: "picked", hidden: true }), head = h("div", { class: "grid" }), list = h("div", { class: "grid" }), lanes = h("div", { class: "lanes" }), chips = h("div", { class: "row" }), side = h("div", { class: "storeys", role: "group", "aria-label": "Floors" });
  const save = (id) => act(async (e) => { const v = Number(e.target.value); try { p = await api(`/projects/${pid}/plan/progress/${encodeURIComponent(id)}`, "PUT", { percent: v }); view?.set(id, v); } finally { p.items.forEach((i) => (names[i.item_id] = i)); top(); show(); } });
  const slider = (i) => h("div", { class: "slide" }, h("input", { type: "range", min: 0, max: 100, step: 5, value: i.percent, disabled: !edit, "aria-label": `Percent done: ${i.description}`, oninput: (e) => { e.target.nextSibling.textContent = e.target.value + "%"; view?.set(i.item_id, Number(e.target.value)); }, onchange: save(i.item_id) }), h("span", {}, Math.round(i.percent) + "%"));
  const sheetButton = (i) => i.activity_id && h("button", { class: "small", onclick: act(() => openSheet(pid, i.activity_id, can)) }, "Activity sheet");

  function top() {
    const todo = p.items.length - p.finished - p.started;
    fill(head, h("div", { class: "row" }, h("h2", {}, "The building"), h("span", { class: "sp" }), h("strong", { class: "ok" }, `${p.percent}% done by value`)), h("div", { class: "bar tall", role: "progressbar", "aria-valuenow": p.percent, "aria-valuemin": 0, "aria-valuemax": 100, "aria-label": "Work done" }, h("i", { style: `width:${p.percent}%` })),
      h("div", { class: "row legend" }, h("span", { class: "k done" }, `Done: ${p.finished}`), h("span", { class: "k doing" }, `In progress: ${p.started}`), h("span", { class: "k todo" }, `Remaining: ${todo}`)));
  }
  function show() {
    const i = names[chosen]; card.hidden = !i; if (!i) return;
    fill(card, h("strong", {}, i.activity), h("div", { class: "dim" }, i.description), h("div", {}, i.quantity == null ? "Quantity needs review" : `${num(i.quantity)} ${i.unit} · ${money(i.value)}`), slider(i), h("div", { class: "row" }, h("button", { class: "small main", onclick: open.page(page ?? pageOf[i.item_id]) }, "Open on the drawing"), sheetButton(i), h("button", { class: "small", onclick: () => pick(null) }, "Close")));
  }
  function pick(id, at) { chosen = id; page = at ?? null; view?.pick(id); show(); }
  function setTrade(t) { keep.trade = keep.trade === t ? null : t; view?.trade(keep.trade); pick(null); controls(); flow(); rows(); }

  function controls() {
    fill(chips, m.flow.map((f) => h("button", { class: "small chip" + (keep.trade === f.trade ? " on" : ""), "aria-pressed": String(keep.trade === f.trade), style: `--c:${TRADE[f.trade]}`, onclick: () => setTrade(f.trade) }, f.trade)), h("span", { class: "sp" }),
      [["trade", "Colour by trade"], ["done", "Colour by progress"]].map(([k, t]) => h("button", { class: "small" + (keep.mode === k ? " on" : ""), "aria-pressed": String(keep.mode === k), onclick: () => { keep.mode = k; view?.mode(k); controls(); } }, t)));
    fill(side, [...m.floors].reverse().map((f) => h("button", { class: "small" + (keep.floor === f.page ? " on" : ""), "aria-pressed": String(keep.floor === f.page), onclick: () => { keep.floor = keep.floor === f.page ? null : f.page; view?.floor(keep.floor); pick(null); controls(); } }, f.name, h("small", { class: f.added || f.elements.length ? "ok" : "dim" }, f.added ? "in BOQ" : f.elements.length ? "partly" : "read only"))),
      m.floors.length > 1 && h("button", { class: "small" + (keep.floor == null ? " on" : ""), "aria-pressed": String(keep.floor == null), onclick: () => { keep.floor = null; view?.floor(null); controls(); } }, "Whole building"));
  }

  // One lane for each trade. The thicker the stream, the more of the cost it carries.
  function flow() {
    const most = Math.max(...m.flow.map((f) => f.amount), 1), sum = m.flow.reduce((a, f) => a + f.amount, 0);
    fill(lanes, h("div", { class: "lane heads" }, ["Trade", "On the drawing", "", "Measured", "", "In the BOQ", "Built"].map((t) => h("span", {}, t))), m.flow.map((f) => {
      const wide = f.amount ? 3 + 15 * Math.sqrt(f.amount / most) : 1.5, stream = (live) => h("i", { class: "stream" + (live ? "" : " dry"), style: `--w:${live ? wide.toFixed(1) : 1.5}px`, "aria-hidden": "true" });
      return h("div", { class: "lane" + (keep.trade && keep.trade !== f.trade ? " off" : ""), style: `--c:${TRADE[f.trade]}` }, h("button", { class: "link", "aria-pressed": String(keep.trade === f.trade), title: "Show only this trade in the building", onclick: () => setTrade(f.trade) }, h("b", { class: "gem", "aria-hidden": "true" }), f.trade),
        h("button", { class: "node", onclick: open.tab("floors") }, f.read ? [h("strong", {}, num(f.read)), h("small", {}, READ[f.trade] || "found")] : h("small", {}, "not drawn")), stream(f.read && f.items),
        h("button", { class: "node", onclick: open.tab("sheet") }, h("strong", {}, num(f.items)), h("small", { class: f.review ? "warn" : "" }, f.review ? `items, ${f.review} to review` : "items")), stream(f.items && f.amount),
        h("button", { class: "node", onclick: open.tab("bill"), title: money(f.amount) }, h("strong", {}, lakh(f.amount)), h("small", {}, sum ? `${Math.round((100 * f.amount) / sum)}% of cost` : "", f.placeholder > 0 && h("span", { class: "warn" }, ` · ${f.placeholder} placeholder rates`))),
        h("div", { class: "node still" }, h("strong", {}, f.percent + "%"), h("div", { class: "bar" }, h("i", { style: `width:${f.percent}%` }))));
    }));
  }

  function rows() {
    const test = { all: () => true, todo: (i) => i.percent < 100, done: (i) => i.percent === 100 }[keep.filter], all = p.items.filter((i) => test(i) && (!keep.trade || (m.trades[i.item_id] || "Other") === keep.trade));
    const groups = new Map(); all.forEach((i) => groups.set(i.activity, [...(groups.get(i.activity) || []), i]));
    const job = (i) => h("div", { class: "job" }, h("div", {}, i.description), slider(i), h("div", { class: "row" }, sheetButton(i), view?.has(i.item_id) ? h("button", { class: "small", onclick: () => { pick(i.item_id); host.scrollIntoView({ block: "center" }); } }, "Show in 3D") : h("span", { class: "dim" }, "not in 3D")));
    fill(list, h("div", { class: "row" }, h("h2", {}, "Work done"), keep.trade && h("span", { class: "tag" }, keep.trade), h("span", { class: "sp" }), [["all", "All work"], ["todo", "Remaining"], ["done", "Done"]].map(([k, t]) => h("button", { class: "small" + (keep.filter === k ? " on" : ""), "aria-pressed": String(keep.filter === k), onclick: () => { keep.filter = k; rows(); } }, t))),
      groups.size ? h("div", { class: "work" }, [...groups].map(([name, items]) => { const worth = items.reduce((a, i) => a + i.value, 0), done = worth ? items.reduce((a, i) => a + (i.value * i.percent) / 100, 0) / worth : 0, body = h("div", {});
        return h("details", { class: "kind", ontoggle: (e) => { if (e.target.open && !body.firstChild) body.append(...items.map(job)); } }, h("summary", {}, h("strong", {}, name), h("span", { class: "dim" }, `${items.length} item${items.length > 1 ? "s" : ""} · ${lakh(worth)}`), h("span", { class: "sp" }), h("span", {}, `${Math.round(done * 100)}%`)), body); })) : h("p", { class: "dim" }, "Nothing here."));
  }

  const ghost = m.floors.some((f) => f.ghost), hasRead = m.flow.some((f) => f.read);
  if (m.floors.length) requestAnimationFrame(() => { view = tower3d(host, m, pick); if (!view) return; view.mode(keep.mode); view.trade(keep.trade); if (keep.floor != null) view.floor(keep.floor); rows(); });
  top(); controls(); flow(); rows();
  fill(root, h("section", { class: "panel" }, head, m.floors.length ? [chips, h("div", { class: "stagebox" }, host, side, card, h("div", { class: "row tools" }, h("label", { class: "slide" }, "Spread floors", h("input", { type: "range", min: 0, max: 1, step: 0.02, value: 0, "aria-label": "Spread floors apart", oninput: (e) => view?.spread(Number(e.target.value)) })), h("button", { class: "small", onclick: () => view?.home() }, "Reset view"), h("button", { class: "small", onclick: () => view?.turn(true) }, "Turn"), h("span", { class: "dim" }, "Drag to turn, scroll to zoom, click a part"))),
      ghost && h("p", { class: "dim" }, "Faint lines are floors read from the drawing but not in the BOQ yet."), h("p", { class: "dim" }, "Lengths come from the drawing. Heights and beam depths are the sizes entered in Floors.")]
      : h("div", { class: "note" }, "Read the floors, or mark walls and columns on the drawing, to see the building here.", h("div", {}, h("button", { class: "main", onclick: open.tab("floors") }, "Read the drawing")))),
    m.flow.length > 0 && h("section", { class: "panel" }, h("div", { class: "row" }, h("h2", {}, "From drawing to BOQ"), h("span", { class: "sp" }), h("button", { class: hasRead ? "small" : "small main", onclick: open.tab("floors") }, "Open Floors")), lanes),
    p.items.length > 0 && h("section", { class: "panel" }, list));
  return root;
}
