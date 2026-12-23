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
  document.getElementById("toast").replaceChildren(h("div", { class: bad ? "badt" : "" }, text));
  clearTimeout(timer);
  timer = setTimeout(() => document.getElementById("toast").replaceChildren(), bad ? 8000 : 3500);
}
// Runs a click: blocks double clicks and shows any error in plain words.
export const act = (fn) => async (e) => {
  e?.preventDefault?.();
  const b = e?.submitter || e?.currentTarget;
  if (b?.tagName === "BUTTON") b.disabled = true;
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
export const field = (label, props = {}, cls = "") => h("label", { class: cls }, label, h("input", props));
export const select = (label, props, options, cls = "") => h("label", { class: cls }, label, h("select", props, options.map(([v, t]) => h("option", { value: v, selected: v === props.value }, t))));
export const money = (n) => "₹ " + Number(n).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
export const num = (n) => (n == null ? "–" : Number(n).toLocaleString("en-IN", { maximumFractionDigits: 3 }));
export const when = (t) => new Date(t).toLocaleString();
export function table(heads, rows, empty = "Nothing here yet") {
  if (!rows.length) return h("p", { class: "dim" }, empty);
  return h("div", { class: "scroll", tabIndex: 0 }, h("table", {}, h("thead", {}, h("tr", {}, heads.map((x) => h("th", { class: x.startsWith("#") ? "n" : "" }, x.replace("#", ""))))),
    h("tbody", {}, rows.map((r) => h("tr", {}, r.map((c, i) => h("td", { class: heads[i].startsWith("#") ? "n" : "" }, c)))))));
}
