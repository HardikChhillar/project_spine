// Interior: choose real products for each room, see them in 3D, and watch the BOQ description and rate change.
import { act, api, dialog, field, fill, h, money, num, select, table, toast } from "./ui.js";
import { room3d } from "./room3d.js";

const COLOURS = [["#f4f1ea", "Soft white"], ["#efe3cb", "Cream"], ["#d9c7ab", "Sand"], ["#c9b7a6", "Mushroom"], ["#cfd5d6", "Cool grey"], ["#8f9aa3", "Slate"], ["#b7c9b2", "Sage"], ["#6f8f7e", "Forest"], ["#b9d3e0", "Sky"], ["#5f7f9c", "Denim"], ["#e3b7a8", "Peach"], ["#c4694c", "Terracotta"], ["#e8cf86", "Butter"], ["#c9b3d3", "Lilac"]];
const PER = { sqft: "per sq ft", sqm: "per sq m", nos: "each", rft: "per running ft", pack: "per pack" };
const memo = { pid: null, room: null, slot: null, inside: false };

export function interiorView({ pid, can, openBoq, openDesign }, first) {
  const base = `/projects/${pid}/interior`, edit = can("design.edit") && can("rate.accept");
  if (!first.version) return h("section", { class: "panel" }, h("h2", {}, "Save a plan first"), h("p", { class: "dim" }, "Interior uses the rooms of your saved plan. Design a flat and press Save, then come back here."), h("div", {}, h("button", { class: "main", onclick: openDesign }, "Open Design")));
  let s = first; if (memo.pid !== pid) Object.assign(memo, { pid, room: null, slot: null, inside: false });
  if (memo.room && !s.rooms.some((r) => r.id === memo.room)) memo.room = null;
  const root = h("div", { class: "grid" }), stage = h("div", { class: "room3d" }), side = h("section", { class: "panel" }), head = h("div", { class: "row" }), foot = h("section", { class: "panel" }), picture = (id) => `/api${base}/image/${id}`;
  const see = room3d(stage, picture, (id) => { if (memo.room !== id) pick(id); });
  const room = () => s.rooms.find((r) => r.id === memo.room), mine = (slot) => s.chosen[memo.room]?.[slot];
  const draw = (keep) => see?.show(memo.room ? [room()] : s.rooms, s.chosen, memo.inside && !!memo.room, keep);
  function pick(id) { memo.room = id; const r = room(); if (r && !r.slots.includes(memo.slot)) memo.slot = r.slots[0]; if (!id) memo.inside = false; paint(false); }
  const paint = (keep = true) => { top(); panel(); lines(); draw(keep); };
  async function choose(slot, more) {
    const had = mine(slot), body = { version: s.version, room: memo.room, slot, product: had?.product?.id || null, standard: !!had && !had.product, color: had?.color || null, shade: had?.shade || "", count: had?.count || (slot === "light" ? Math.max(1, Math.round(room().area / 5)) : slot === "curtain" ? Math.max(1, room().windows) : 1), size: had?.size || null, everywhere: false, ...more };
    if (body.product) body.standard = false;
    s = await api(`${base}/choose`, "POST", body); paint();
    if (s.in_boq === s.version && !("color" in more && !body.product)) toast("BOQ updated");
  }

  function top() {
    fill(head, h("button", { class: memo.room ? "" : "on", onclick: () => pick(null) }, "Whole flat"), s.rooms.map((r) => h("button", { class: r.id === memo.room ? "on" : "", onclick: () => pick(r.id) }, r.name)), h("span", { class: "sp" }),
      memo.room && h("button", { class: memo.inside ? "on" : "", onclick: () => { memo.inside = !memo.inside; paint(false); } }, "Stand inside"), h("button", { onclick: () => draw(false) }, "Reset view"));
  }

  function panel() {
    if (!memo.room) return fill(side, h("h2", {}, "Choose a room"), h("p", { class: "dim" }, "Click a room above or in the 3D view. Then pick floors, paint, doors, windows, wardrobes, kitchen, bathroom fittings, fans, lights and more."),
      table(["Room", "Chosen"], s.rooms.map((r) => [h("button", { class: "small", onclick: () => pick(r.id) }, r.name), `${Object.values(s.chosen[r.id] || {}).filter((c) => c.product || !c.color).length} of ${r.slots.length}`])));
    const r = room(), slot = memo.slot, d = s.slots[slot], cur = mine(slot), list = s.products.filter((p) => p.slot === slot);
    const label = (p) => `${money(p.price)} ${p.per === "pack" ? `for ${p.pack_l} L` : PER[p.per]}`;
    const card = (p) => { const on = cur?.product?.id === p.id; return h("div", { class: "product" + (on ? " on" : "") },
      h("button", { class: "pick", disabled: !edit, "aria-pressed": String(on), onclick: act(() => choose(slot, { product: p.id })) }, p.images?.length ? h("img", { src: picture(p.id), alt: "", loading: "lazy", onerror: (e) => { e.target.replaceWith(h("span", { class: "swatch", style: `background:${p.color || "#33435c"}` })); } }) : h("span", { class: "swatch", style: `background:${slot === "paint" ? cur?.color || "#efece4" : p.color || "#33435c"}` }),
        h("strong", {}, p.brand), h("span", {}, p.name), h("span", { class: "dim" }, [p.size && p.per !== "nos" ? p.size.join(" x ") + " mm" : "", p.finish].filter(Boolean).join(", ")), h("span", { class: "price" }, label(p))),
      h("div", { class: "row dim" }, p.url ? h("a", { href: p.url, target: "_blank", rel: "noreferrer noopener" }, "Source") : h("span", {}, p.source), h("span", {}, p.seen), p.own && edit && h("button", { class: "small", onclick: act(async () => { if (!confirm("Remove this product from your list? Lines already using it stay.")) return; s = await api(`${base}/products/${p.id}`, "DELETE"); paint(); }) }, "Remove")), p.note && h("p", { class: "dim" }, p.note)); };
    fill(side, h("h2", {}, r.name), h("p", { class: "dim" }, `${num(r.area)} sq m inside`), h("div", { class: "row" }, r.slots.map((x) => h("button", { class: "small" + (x === slot ? " on" : ""), onclick: () => { memo.slot = x; panel(); } }, (mine(x) ? "✓ " : "") + s.slots[x].label))),
      !edit && h("p", { class: "note" }, "Your role can look but not choose products."),
      cur && h("div", { class: "note good" }, h("strong", {}, cur.product?.title || (cur.color && !d.fixture ? "Colour only. Pick a paint below to price it." : `Standard ${d.label.toLowerCase()}`)), h("div", { class: "row" },
        h("button", { class: "small", disabled: !edit, onclick: act(async () => { await choose(slot, { everywhere: true }); toast("Used in every matching room"); }) }, "Use in all matching rooms"), d.rotates && h("button", { class: "small", disabled: !edit, onclick: act(async () => { s = await api(`${base}/rotate`, "POST", { version: s.version, room: memo.room, slot }); paint(); toast(`${d.label} rotated`); }) }, "⟲ Rotate"), h("button", { class: "small bad", disabled: !edit, onclick: act(() => choose(slot, { product: null, standard: false, color: null, shade: "" })) }, "Clear"))),
      cur && s.rooms.find((x) => x.id === memo.room).spots[slot] === null && h("p", { class: "warn" }, "There is no free wall space for this in the room. It is priced but not drawn. Move something in Design to fit it."),
      cur && d.rotates && h("p", { class: "dim" }, ["cabinet", "sink", "hob", "chimney"].includes(slot) ? "Rotate turns the whole kitchen counter to the next wall with space." : "Rotate turns it to the next wall with space. This changes the 3D view here, not the plan drawing."),
      cur && slot === "tap" && !mine("basin") && h("p", { class: "warn" }, "Choose a wash basin too, so the tap can be shown."),
      cur && d.size && (() => { const [l, t] = cur.size || r.usual[slot]; return h("form", { class: "row", onsubmit: act(async (e) => { const v = new FormData(e.target); await choose(slot, { size: [Math.round(v.get("l") * 1000), Math.round(v.get("t") * 1000)] }); }) }, field("Length (m)", { name: "l", type: "number", step: 0.05, min: 0.3, max: 8, value: l / 1000, required: true }), field(slot === "cabinet" ? "Front height, lower and upper together (m)" : "Height (m)", { name: "t", type: "number", step: 0.05, min: 0.3, max: 3.2, value: t / 1000, required: true }), h("button", { disabled: !edit }, "Set size"), h("span", { class: "dim" }, `${num((l * t) / 1e6)} sq m, ${num((l * t) / 92903)} sq ft`)); })(),
      ["door", "window"].includes(slot) && h("p", { class: "dim" }, `Priced on the size of each ${slot} in your plan. ${slot === "door" ? "A door between two rooms is listed under the bedroom, bathroom or kitchen it opens into, not the hall." : ""}`),
      cur && d.fixture && !d.area && h("form", { class: "row", onsubmit: act(async (e) => choose(slot, { count: Number(new FormData(e.target).get("n")) })) }, h("label", {}, "How many", h("input", { name: "n", type: "number", min: 1, max: 40, value: cur.count, required: true })), h("button", { disabled: !edit }, "Set")),
      slot === "paint" && h("div", { class: "grid" }, h("h3", {}, "Wall colour"), h("div", { class: "row" }, COLOURS.map(([v, t]) => h("button", { class: "dot-colour" + (cur?.color === v ? " on" : ""), title: t, "aria-label": t, style: `background:${v}`, disabled: !edit, onclick: act(() => choose("paint", { color: v })) })), h("label", { class: "small" }, "Any colour", h("input", { type: "color", value: cur?.color || "#efe3cb", disabled: !edit, onchange: act((e) => choose("paint", { color: e.target.value })) }))),
        cur?.product && h("form", { class: "row", onsubmit: act(async (e) => choose("paint", { shade: new FormData(e.target).get("shade") })) }, field("Shade code from the brand's card", { name: "shade", value: cur.shade || "", maxLength: 60 }), h("button", { disabled: !edit }, "Add to description")), h("p", { class: "dim" }, "Screen colours are a guide. Check the brand's shade card.")),
      h("h3", {}, "Products"), d.fixture && !["fan", "light", "tap", "ac"].includes(slot) && h("button", { class: "small" + (cur && !cur.product ? " on" : ""), disabled: !edit, onclick: act(() => choose(slot, { product: null, standard: true })) }, "Standard item, no brand"),
      list.length ? h("div", { class: "products" }, list.map(card)) : h("p", { class: "dim" }, "No products yet. Add one from a web link."),
      h("div", { class: "row" }, h("button", { class: "main", disabled: !edit, onclick: () => fromLink(slot) }, "Add from a web link"), h("button", { disabled: !edit, onclick: () => form(slot, { slot, images: [] }) }, "Type it in"), h("a", { href: "https://www.google.com/search?q=" + encodeURIComponent(d.search), target: "_blank", rel: "noreferrer noopener" }, h("button", { tabIndex: -1 }, "Search online"))));
  }

  function fromLink(slot) {
    const d = dialog("Add from a web link", h("p", { class: "dim" }, "Open the product on the brand's or shop's website, copy the address and paste it here. Spine reads the name, price and picture for you to check."),
      h("form", { class: "grid", onsubmit: act(async (e) => { const got = await api(`${base}/link`, "POST", { slot, url: new FormData(e.target).get("url").trim() }); d.close(); form(slot, got); }) }, field("Product page link", { name: "url", type: "url", required: true, maxLength: 800, placeholder: "https://", autofocus: true }), h("button", { class: "main" }, "Read the page")));
  }

  function form(slot, got) {
    const d = s.slots[slot], tile = slot === "floor" || slot === "walltile", state = { image: got.images?.[0] || null }, shots = h("div", { class: "row" });
    const see = () => fill(shots, got.images.map((u, i) => { const b = h("button", { type: "button", class: "shot" + (state.image === u ? " on" : ""), "aria-label": `Picture ${i + 1}`, onclick: () => { state.image = u; [...shots.children].forEach((x) => x.classList.remove("on")); b.classList.add("on"); } }, "…"); fetch(`/api${base}/preview`, { method: "POST", headers: { "x-app": "1", "content-type": "application/json" }, body: JSON.stringify({ url: u }) }).then(async (r) => { if (!r.ok) { if (state.image === u) state.image = null; return b.remove(); } const url = URL.createObjectURL(await r.blob()); b.replaceChildren(h("img", { src: url, alt: "", onload: () => URL.revokeObjectURL(url) })); }).catch(() => b.remove()); return b; }));
    const dlg = dialog(`${d.label}: check the details`, h("form", { class: "grid", onsubmit: act(async (e) => {
      const v = Object.fromEntries(new FormData(e.target)), n = (x) => (x ? Number(x) : null);
      const r = await api(`${base}/products`, "POST", { slot, brand: v.brand, name: v.name, price: n(v.price), per: v.per || d.per[0], gst_in: v.gst === "on", pack_l: n(v.pack), coverage: n(v.coverage), size: v.w && v.l ? [n(v.w), n(v.l)] : null, finish: v.finish || "", color: v.color || null, mount: v.mount || null, images: state.image ? [state.image] : [], url: got.url || "", source: v.source || "" });
      s = r; dlg.close(); await choose(slot, { product: r.id });
    }) }, got.url && !got.price && h("p", { class: "note" }, "The page did not give a price. Type the one you see there."), got.price && tile && !got.per_known && h("p", { class: "note" }, "The page did not say if the price is per sq ft, sq m or box. Check it."),
      h("div", { class: "form" }, field("Brand", { name: "brand", required: true, maxLength: 60, value: got.brand || "" }, "wide"), field("Product name", { name: "name", required: true, maxLength: 140, value: got.name || "" }, "wide"), field("Price (₹)", { name: "price", type: "number", step: "any", min: 0.01, required: true, value: got.price ?? "" }),
        d.per.length > 1 ? select("Price is", { name: "per", value: got.per }, d.per.map((x) => [x, PER[x]])) : h("label", {}, "Price is", h("input", { disabled: true, value: PER[d.per[0]] })),
        slot === "paint" && [field("Litres in the pack", { name: "pack", type: "number", step: "any", min: 0.1, required: true, value: 20 }), field("Sq ft per litre, two coats", { name: "coverage", type: "number", min: 20, max: 400, required: true, value: 130 })],
        slot !== "paint" && [field(tile ? "Width (mm)" : "Width, if known (mm)", { name: "w", type: "number", min: 20, max: 3000, required: tile, value: got.size?.[0] ?? "" }), field(tile ? "Length (mm)" : "Depth, if known (mm)", { name: "l", type: "number", min: 20, max: 3000, required: tile, value: got.size?.[1] ?? "" }), h("label", {}, "Colour in 3D", h("input", { name: "color", type: "color", value: { fan: "#efefef", sink: "#b9c0c6", tap: "#c9ced3", door: "#8a5f3c", wardrobe: "#b89672", cabinet: "#8fa39a", hob: "#16181c", chimney: "#1d2025", steps: "#5a3a30", rail: "#c9ced3" }[slot] || "#f2f2f0" }))],
        slot === "wc" && select("Fixing", { name: "mount", value: "floor" }, [["floor", "Floor mounted"], ["wall", "Wall hung"]]), field("Finish or model", { name: "finish", maxLength: 80 }), field("Where the price is from", { name: "source", maxLength: 160, required: !got.url, value: got.source || "", placeholder: "e.g. ABC Tiles, Pune, quote of 20 Dec" }, "wide"), h("label", { class: "tick" }, h("input", { type: "checkbox", name: "gst", checked: true }), "Price includes GST")),
      got.images?.length > 0 && h("div", {}, h("h3", {}, tile ? "Which picture shows one tile, straight on?" : "Picture"), tile && h("p", { class: "dim" }, "It covers the surface in 3D, so do not pick a photo of a room."), shots), h("button", { class: "main" }, "Save and use it")));
    if (got.images?.length) see();
  }

  function lines() {
    const live = s.in_boq === s.version;
    fill(foot, h("div", { class: "row" }, h("h2", {}, "In your BOQ"), h("span", { class: "sp" }), live && h("button", { onclick: openBoq }, "Open Takeoff & BOQ")),
      !live && h("div", { class: "note" }, s.in_boq ? `The BOQ still has plan version ${s.in_boq}. ` : "This plan is not in the BOQ yet. ", "Your choices are saved and join the BOQ with it. ", h("button", { class: "main", disabled: !edit, onclick: act(async () => { const send = (ok) => api(`/projects/${pid}/design/to-boq`, "POST", { version: s.version, accept_issues: ok }); try { await send(false); } catch (e) { if (!/rule check/.test(e.message) || !confirm(e.message + "\n\nPut it in the BOQ anyway?")) throw e; await send(true); } s = await api(base); paint(); toast("Plan and interior are in the BOQ"); }) }, s.in_boq ? "Update the BOQ" : "Put plan and interior in the BOQ")),
      live && [h("div", { class: "row" }, h("div", {}, h("span", { class: "dim" }, "Interior items"), h("div", { class: "big" }, money(s.total))), h("div", {}, h("span", { class: "dim" }, "Whole BOQ"), h("div", { class: "big" }, money(s.boq_total)))),
        table(["Description", "Unit", "#Quantity", "#Rate before", "#Rate now", "#Amount", "Where the price is from"], s.lines.map((x) => [x.name, x.unit, num(x.quantity), x.was == null ? "new item" : money(x.was), money(x.rate), money(x.amount), x.url ? h("a", { href: x.url, target: "_blank", rel: "noreferrer noopener" }, x.source) : x.source]), "Nothing chosen yet. Pick a room above.")],
      h("p", { class: "dim" }, "Each rate is the product's price with wastage, plus fixing materials, labour, overheads and profit. Prices are the brand's published ones on the date shown, not a quote."));
  }
  root.append(head, h("div", { class: "interior" }, h("section", { class: "panel" }, stage, h("p", { class: "dim" }, "Drag to turn, scroll to zoom. Tiles use the product's own picture at true size. Fittings are simple shapes in the product's colour, not exact models.")), side), foot);
  requestAnimationFrame(() => paint(false)); top(); panel(); lines();
  return root;
}
