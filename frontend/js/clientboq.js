// The client's own BOQ: load their Excel, agree which work each line is, fill rates, and download their file with rates in it.
import { act, api, dialog, field, h, money, num, table, toast } from "./ui.js";

const pages = { show: "all", q: "" };

export function clientBoq({ pid, catalog, can, names, works, openSheet, changed }) {
  const base = `/projects/${pid}/client-boq`, edit = can("boq.edit"), price = can("rate.accept"), root = h("div", { class: "grid" });
  let c = null;
  const send = async (path, method, body, said) => { c = await api(base + path, method, body); draw(); if (said) toast(said); changed(); };

  function upload(label, cls) {
    const input = h("input", { type: "file", accept: ".xlsx,.xlsm,.xls,.csv", hidden: true, onchange: act(async () => {
      if (!input.files[0] || (c.loaded && !confirm("Replace the client's BOQ? The links and rates set on the current one will be lost."))) return;
      const f = new FormData(); f.append("file", input.files[0]); await send("", "POST", f, "BOQ loaded"); }) });
    return [input, h("button", { class: cls, disabled: !edit, onclick: () => input.click() }, label)];
  }

  // One line can be several works, such as concrete + formwork + steel.
  function worksDialog(r) {
    let parts = (r.parts.length ? r.parts : r.candidates.slice(0, 1).map((a) => ({ activity_id: a }))).map((p) => ({ ...p }));
    const list = h("div", { class: "grid" }), say = h("p", { class: "note", hidden: true });
    const row = (p, i) => {
      const unit = h("span", { class: "dim" }), mark = () => { unit.textContent = `${catalog.find((a) => a.activity_id === p.activity_id)?.unit || ""} in one ${r.unit || "unit"}`; };
      const close = r.candidates.length ? h("optgroup", { label: "Closest" }, r.candidates.map((a) => h("option", { value: a, selected: a === p.activity_id }, names[a]))) : null;
      const sel = h("select", { "aria-label": "Work", onchange: () => { p.activity_id = sel.value; p.per_unit = null; amount.value = ""; mark(); } }, h("option", { value: "" }, "Choose the work…"), close, works(catalog, r.candidates.includes(p.activity_id) ? "" : p.activity_id));
      const amount = h("input", { type: "number", step: "any", min: 0, value: p.per_unit ?? "", placeholder: "auto", "aria-label": "Amount in one unit", oninput: () => { p.per_unit = Number(amount.value) || null; } });
      mark();
      return h("div", { class: "row" }, sel, amount, unit, h("button", { type: "button", class: "small bad", onclick: () => { parts.splice(i, 1); drawParts(); } }, "Remove"));
    };
    const drawParts = () => list.replaceChildren(...parts.map(row));
    drawParts();
    const d = dialog(`Line ${r.sno || r.row}: which work is this?`, h("p", {}, r.description), r.note && h("p", { class: "note" }, r.note), list,
      h("div", { class: "row" }, h("button", { type: "button", onclick: () => { parts.push({ activity_id: "" }); drawParts(); } }, "Add another work"),
        r.candidates.length > 1 && h("button", { type: "button", onclick: act(async () => {
          say.hidden = false; say.textContent = "Asking the AI on this Mac. This can take up to a minute…";
          try { const a = await api(`${base}/rows/${r.id}/ask`, "POST"); say.textContent = `AI opinion: ${a.activity_id ? names[a.activity_id] : "none of the closest works fit"}. ${a.reason} It can be wrong, so you decide.`; } catch (e) { say.hidden = true; throw e; } }) }, "Ask local AI")), say,
      h("p", { class: "dim" }, `Leave the amount empty when the units match. For a line that includes more, add each work with how much of it goes into one ${r.unit || "unit"}, e.g. 100 kg of steel in 1 cum of RCC.`),
      h("button", { class: "main", onclick: act(async () => { await send(`/rows/${r.id}/works`, "PUT", { parts: parts.filter((p) => p.activity_id).map((p) => ({ activity_id: p.activity_id, per_unit: p.per_unit || null })) }, "Saved"); d.close(); }) }, "Save"));
  }

  const rateDialog = (r) => act(async () => {
    const { suggestions } = await api(`${base}/rows/${r.id}/rates`);
    const use = (rate, source) => act(async () => { await send(`/rows/${r.id}/rate`, "PUT", { rate, source }, "Rate saved"); d.close(); });
    const d = dialog(`Rate for line ${r.sno || r.row}, per ${r.unit || "unit"}`, h("p", {}, r.description),
      r.can_fill ? h("div", { class: "note good" }, h("strong", {}, `Worked out: ${money(r.can_fill)}`), h("p", { class: "dim" }, r.can_fill_why), h("button", { class: "main", disabled: r.match !== "person", onclick: use(r.can_fill, `Worked out: ${r.can_fill_why}`.slice(0, 190)) }, "Use this"), r.match !== "person" && h("span", { class: "dim" }, " Confirm the work first.")) : h("p", { class: "dim" }, `Not worked out: ${r.can_fill_why}.`),
      r.client_rate ? h("p", { class: "dim" }, `The file already had ${money(r.client_rate)}.`) : null,
      suggestions.length > 0 && table(["From your own rate list (no date or place)", `#Per ${r.unit}`, "#Words matched", ""], suggestions.map((s) => [[s.description, h("div", { class: "dim" }, `${s.listed}; ${s.conversion}`)], money(s.rate), s.match + "%", h("button", { class: "small", onclick: use(s.rate, `Own list row ${s.row}`) }, "Use")])),
      h("form", { class: "form", onsubmit: act(async (e) => { const v = new FormData(e.target); await use(Number(v.get("rate")), v.get("source"))(); }) }, field("Or type the rate (₹)", { name: "rate", type: "number", step: "any", min: 0.01, required: true, value: r.rate ?? "" }, "wide"), field("Where it comes from", { name: "source", required: true, maxLength: 160, placeholder: "e.g. supplier quote, 12 Jan" }, "wide"), h("button", {}, "Save rate")),
      r.rate != null && h("button", { class: "bad", onclick: use(null, "") }, "Remove this rate"));
  });

  const state = (r) => r.rate != null ? "filled" : r.match === "person" ? (r.gap ? "check" : "ready") : r.match === "auto" ? "sure" : "check";
  function draw() {
    if (!c.loaded) return root.replaceChildren(h("section", { class: "panel" }, h("h2", {}, "Does the client have their own BOQ?"), h("p", { class: "dim" }, "Upload their Excel or CSV file. Spine finds the item lines, suggests which work each one is, fills rates, and gives you back the same file with rates in it."),
      h("ol", {}, ["Upload the client's BOQ", "Confirm or choose the work for each line", "Fill the rates, and type in any that are left", "Compare their quantities with your drawing", "Download their file, priced"].map((x) => h("li", {}, x))), h("div", { class: "row" }, upload("Upload client BOQ", "main"))));
    const count = (k) => c.rows.filter((r) => state(r) === k).length, sure = c.rows.filter((r) => r.match === "auto"), ready = c.rows.filter((r) => r.match === "person" && !r.gap && r.can_fill && (r.rate == null || r.stale)).length;
    const list = h("div", {}), gaps = c.rows.filter((r) => r.rate == null).length;
    const say = { filled: ["ok", "rate filled"], ready: ["ok", "work confirmed"], sure: ["", "please confirm"], check: ["warn", "choose work"] };
    const lines = () => {
      const q = pages.q.toLowerCase(), some = c.rows.filter((r) => (pages.show === "all" || state(r) === pages.show) && `${r.sno} ${r.section} ${r.description}`.toLowerCase().includes(q));
      list.replaceChildren(table(["Line", "Client's description", "Work in Spine", "#Quantity", "#On drawing", "#Rate", "#Amount", ""], some.map((r) => {
        const k = state(r), far = r.measured != null && r.quantity && r.shared === 1 && Math.abs(r.measured - r.quantity) / r.quantity > 0.05;
        return [r.sno || r.row, [r.section && h("div", { class: "dim" }, r.section), h("div", { class: "clip", title: r.description }, r.description)],
          [r.parts.map((p) => h("button", { class: "link", onclick: openSheet(p.activity_id) }, names[p.activity_id])), h("div", {}, h("span", { class: "tag " + say[k][0] }, say[k][1])), r.note && k !== "filled" && h("div", { class: "dim" }, r.note), !r.parts.length && r.candidates.length > 0 && h("button", { class: "small", disabled: !edit, onclick: act(() => send(`/rows/${r.id}/works`, "PUT", { parts: [{ activity_id: r.candidates[0] }] }, "Work chosen")) }, `Use ${names[r.candidates[0]]}`)],
          r.quantity == null ? "–" : `${num(r.quantity)} ${r.unit}`, r.measured == null ? "–" : [h("span", { class: far ? "warn" : "ok" }, num(r.measured)), r.shared > 1 && h("div", { class: "dim" }, `for all ${r.shared} lines`)],
          r.rate == null ? "–" : [h("span", { title: r.source }, money(r.rate)), r.stale && h("div", { class: "warn" }, "prices changed")], r.amount == null ? "–" : money(r.amount),
          h("div", { class: "row" }, h("button", { class: "small", disabled: !edit, onclick: () => worksDialog(r) }, "Work"), h("button", { class: "small", disabled: !price, onclick: rateDialog(r) }, "Rate"))];
      }), "No lines here."));
    };
    lines();
    root.replaceChildren(h("section", { class: "panel" }, h("div", { class: "row" }, h("h2", {}, "Client's BOQ"), h("span", { class: "dim" }, `${c.name}, ${c.rows.length} lines`), h("span", { class: "sp" }), upload("Replace"),
        c.sheets.length > 1 && h("select", { "aria-label": "Sheet", disabled: !edit, onchange: act(async (e) => { if (confirm("Read another sheet? Links and rates on this one will be lost.")) await send("/sheet", "POST", { sheet: e.target.value }); else draw(); }) }, c.sheets.map((s) => h("option", { value: s, selected: s === c.sheet }, s)))),
      h("div", { class: "stats" }, [["Lines with a rate", `${c.filled} of ${c.rows.length}`], ["Total so far", money(c.total)], ["In the client's file", c.client_total ? money(c.client_total) : "no rates"], ["Choose the work", count("check")]].map(([l, v]) => h("div", {}, h("span", { class: "dim" }, l), h("strong", {}, v)))),
      h("div", { class: "row" },
        sure.length > 0 && h("button", { class: "main", disabled: !edit, onclick: () => { const d = dialog(`Do these ${sure.length} look right?`, h("p", { class: "dim" }, "Untick any that are wrong. Only confirmed lines get a rate."), table(["", "Client's line", "Work in Spine"], sure.map((r) => { r.box = h("input", { type: "checkbox", checked: true, "aria-label": "Agree" }); return [r.box, r.description.slice(0, 220), [h("strong", {}, names[r.parts[0].activity_id]), h("div", { class: "dim" }, catalog.find((a) => a.activity_id === r.parts[0].activity_id)?.spec)]]; })),
          h("button", { class: "main", onclick: act(async () => { const ids = sure.filter((r) => r.box.checked).map((r) => r.id); if (!ids.length) throw new Error("Tick at least one"); await send("/confirm", "POST", { ids }, "Confirmed"); d.close(); }) }, "Confirm the ticked lines")); } }, `Check ${sure.length} likely matches`),
        h("button", { class: ready ? "main" : "", disabled: !price || !ready, onclick: act(() => send("/fill", "POST", undefined, "Rates filled")) }, `Fill ${ready} rates`),
        h("a", { href: `/api${base}/export.xlsx` }, h("button", { tabIndex: -1 }, "Download their file, priced")), h("a", { href: `/api${base}/export.xlsx?sources=true` }, h("button", { tabIndex: -1 }, "Working copy with rate sources"))),
      gaps > 0 && h("p", { class: "note" }, `${gaps} lines have no rate yet and will be blank in the download. In many tenders a blank rate counts as zero, so fill every line before you submit.`)),
      h("section", { class: "panel" }, h("div", { class: "row" }, h("input", { type: "search", placeholder: "Search lines", "aria-label": "Search lines", value: pages.q, oninput: (e) => { pages.q = e.target.value; lines(); } }),
        h("select", { "aria-label": "Show", onchange: (e) => { pages.show = e.target.value; lines(); } }, [["all", "All lines"], ["check", "Choose the work"], ["sure", "Please confirm"], ["ready", "Confirmed, no rate"], ["filled", "Rate filled"]].map(([v, t]) => h("option", { value: v, selected: v === pages.show }, `${t} (${v === "all" ? c.rows.length : count(v)})`)))), list));
  }
  root.append(h("p", { class: "dim" }, "Loading…"));
  act(async () => { c = await api(base); draw(); })();
  return root;
}
