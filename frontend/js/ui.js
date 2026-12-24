// h() builds elements and always inserts text as text, so nothing typed or read from a drawing can run as code.
export function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class" || k.includes("-") || k === "for") el.setAttribute(k === "class" ? "class" : k, v);
    else el[k] = v;
  }
  el.append(...kids.flat(3).filter((x) => x != null && x !== false));
  return el;
}

// Like replaceChildren, but skips empty parts and accepts lists.
export const fill = (el, ...kids) => el.replaceChildren(...kids.flat(3).filter((x) => x != null && x !== false));

export async function api(path, method = "GET", body) {
  const form = body instanceof FormData;
  const res = await fetch("/api" + path, { method, headers: { "x-app": "1", ...(body && !form ? { "content-type": "application/json" } : {}) },
    body: form ? body : body && JSON.stringify(body) }).catch(() => { throw new Error("Cannot reach the server. Is it still running?"); });
  if (!res.ok) {
    const err = new Error((await res.json().catch(() => ({}))).detail || `Request failed (${res.status})`);
    err.status = res.status;
    throw err;
  }
  return res.json();
}

let timer;
export function toast(text, bad) {
  const open = [...document.querySelectorAll("dialog[open] > .body")].pop();
  if (bad && open) { // a problem is said inside the open form, where the person is looking
    let box = open.querySelector(":scope > .said");
    if (!box) open.append((box = h("div", { class: "said", role: "alert" })));
    box.textContent = text; box.scrollIntoView({ block: "nearest" });
    return;
  }
  const el = document.getElementById("toast");
  el.replaceChildren(h("div", { class: bad ? "badt" : "" }, text));
  if (el.showPopover) { if (el.matches(":popover-open")) el.hidePopover(); el.showPopover(); } // above any open form
  clearTimeout(timer);
  timer = setTimeout(() => { el.replaceChildren(); if (el.hidePopover && el.matches(":popover-open")) el.hidePopover(); }, bad ? 8000 : 3500);
}
// Runs a click: blocks double clicks and shows any error in plain words.
export const act = (fn) => async (e) => {
  e?.preventDefault?.();
  const b = e?.submitter || e?.currentTarget;
  if (b?.tagName === "BUTTON") b.disabled = true;
  document.querySelectorAll("dialog .said").forEach((x) => x.remove());
  try { await fn(e); } catch (err) { toast(err.message, true); if (err.status === 401) location.reload(); }
  finally { if (b?.tagName === "BUTTON") b.disabled = false; }
};

export function dialog(title, ...body) {
  const d = h("dialog", { onclose: () => d.remove() }, h("div", { class: "body" },
    h("div", { class: "row" }, h("h2", {}, title), h("span", { class: "sp" }), h("button", { class: "small", type: "button", onclick: () => d.close() }, "Close")), ...body));
  document.body.append(d);
  d.showModal();
  return d;
}
// Asks for a few words in a proper box. Gives the text, or null when the person closes it.
export const ask = (question, { button = "Save", needed = true, note } = {}) => new Promise((done) => {
  let answer = null;
  const text = h("textarea", { rows: 3, maxLength: 500, required: needed, autofocus: true, "aria-label": question });
  const d = dialog(question, note && h("p", { class: "dim" }, note), h("form", { onsubmit: (e) => { e.preventDefault(); if (needed && !text.value.trim()) return toast("Write a few words", true); answer = text.value.trim(); d.close(); } }, text, h("div", {}, h("button", { class: "main" }, button))));
  d.addEventListener("close", () => done(answer));
});
export const field = (label, props = {}, cls = "") => h("label", { class: cls }, label, h("input", props));
export const select = (label, props, options, cls = "") => h("label", { class: cls }, label, h("select", props, options.map(([v, t]) => h("option", { value: v, selected: v === props.value }, t))));
export const money = (n) => "₹ " + Number(n).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
// A cost with draft rates is shown in round words, so that it does not look final.
export const rough = (n) => { const x = Number(n), say = (v, unit) => `About ₹ ${v.toLocaleString("en-IN", { maximumFractionDigits: v < 10 ? 2 : 1 })} ${unit}`; return x >= 1e7 ? say(x / 1e7, "crore") : x >= 1e5 ? say(x / 1e5, "lakh") : `About ₹ ${(Math.round(x / 100) * 100).toLocaleString("en-IN")}`; };
export const draft = (d) => d && (d.rates > 0 || d.review > 0) ? h("p", { class: "note" }, h("strong", {}, "Draft. "), [d.rates > 0 && `${d.rates} of ${d.lines} rates are not set yet.`, d.review > 0 && `${d.review} items need review.`, d.gst ? "" : "Without GST."].filter(Boolean).join(" ")) : null;
export const num = (n) => (n == null ? "–" : Number(n).toLocaleString("en-IN", { maximumFractionDigits: 3 }));
export const when = (t) => new Date(t).toLocaleString();
export function table(heads, rows, empty = "Nothing here yet") {
  if (!rows.length) return h("p", { class: "dim" }, empty);
  return h("div", { class: "scroll", tabIndex: 0 }, h("table", {}, h("thead", {}, h("tr", {}, heads.map((x) => h("th", { class: x.startsWith("#") ? "n" : "" }, x.replace("#", ""))))),
    h("tbody", {}, rows.map((r) => h("tr", {}, r.map((c, i) => h("td", { class: heads[i].startsWith("#") ? "n" : "" }, c)))))));
}
