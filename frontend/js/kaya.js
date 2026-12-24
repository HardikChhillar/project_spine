// Kaya's eyes in the browser: live camera with a see-through earlier photo, and counting on a photo.
import { act, api, dialog, fill, h, num, toast } from "./ui.js";

export const src = (pid, id, small) => `/api/projects/${pid}/site/photos/${id}.jpg${small ? "?small=1" : ""}`;
let stream = null;
export function stopCamera() { stream?.getTracks().forEach((t) => t.stop()); stream = null; }

// kinds: which kind of photo to take. ghost(): an earlier photo id to line up with, or null.
export function camera({ pid, kind, day, task, ghost, onphoto }) {
  const video = h("video", { autoplay: true, muted: true, playsInline: true }), over = h("img", { class: "ghost", alt: "", hidden: true }), msg = h("p", { class: "camoff" }, "Camera is off"), hud = h("div", { class: "hud" }, video, over, h("i", { class: "scan" }), h("i", { class: "c1" }), h("i", { class: "c2" }), msg), tools = h("div", { class: "row" });
  const pick = h("input", { type: "file", accept: "image/*,.heic", multiple: true, class: "hide", "aria-label": "Choose photos", onchange: act(async (e) => { const files = [...e.target.files]; e.target.value = ""; for (const f of files) await send(f, "upload"); }) });
  let see = 0.4;
  async function send(file, source) {
    const d = new FormData(); d.append("file", file, file.name || "camera.jpg"); d.append("kind", kind()); d.append("day", day()); d.append("source", source); d.append("task", task?.() || "");
    hud.classList.add("busy");
    try { await onphoto(await api(`/projects/${pid}/site/photos`, "POST", d)); } finally { hud.classList.remove("busy"); }
  }
  async function on(id) {
    stopCamera();
    if (!navigator.mediaDevices?.getUserMedia) throw new Error("This browser does not give access to a camera. Use Add photos.");
    try { stream = await navigator.mediaDevices.getUserMedia({ video: id ? { deviceId: { exact: id }, width: { ideal: 1920 } } : { facingMode: "environment", width: { ideal: 1920 } } }); }
    catch (e) { throw new Error(e.name === "NotAllowedError" ? "The camera is blocked. Allow it for this page in the browser, then try again." : "No camera was found. Use Add photos or the phone."); }
    video.srcObject = stream; msg.hidden = true; await controls();
  }
  async function shoot() {
    if (!video.videoWidth) throw new Error("The camera is still starting");
    const c = h("canvas", { width: video.videoWidth, height: video.videoHeight }); c.getContext("2d").drawImage(video, 0, 0);
    await send(await new Promise((r) => c.toBlob(r, "image/jpeg", 0.92)), "camera");
  }
  async function controls() {
    const live = Boolean(stream), g = ghost?.(), cams = live ? (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "videoinput") : [], now = stream?.getVideoTracks()[0]?.getSettings().deviceId;
    over.hidden = !(live && g); if (live && g) { over.src = src(pid, g); over.style.opacity = see; }
    fill(tools, live ? [h("button", { class: "main", onclick: act(shoot) }, "Take photo"), h("button", { onclick: () => { stopCamera(); video.srcObject = null; msg.hidden = false; controls(); } }, "Stop camera")] : h("button", { class: "main", onclick: act(() => on()) }, "Start camera"), h("button", { onclick: () => pick.click() }, "Add photos"), pick,
      cams.length > 1 && h("select", { "aria-label": "Which camera", onchange: act((e) => on(e.target.value)) }, cams.map((c, i) => h("option", { value: c.deviceId, selected: c.deviceId === now }, c.label || `Camera ${i + 1}`))),
      live && g && h("label", { class: "slide" }, "Earlier photo", h("input", { type: "range", min: 0, max: 0.8, step: 0.05, value: see, oninput: (e) => { see = Number(e.target.value); over.style.opacity = see; } })));
  }
  controls();
  return { el: h("div", { class: "grid" }, hud, tools), refresh: controls };
}

// Draw a box round one item, Kaya marks the ones that look like it, the person corrects by clicking.
export function counter(pid, photo, name, unit, use) {
  const img = h("img", { src: src(pid, photo.id), alt: "Photo to count on", draggable: false }), layer = document.createElementNS("http://www.w3.org/2000/svg", "svg"), out = h("strong", { class: "statbig" }, "0"), said = h("p", { class: "dim", role: "status" }, "Drag a box round one whole item."), deep = h("input", { type: "number", min: 1, max: 200, value: 1, oninput: () => show() }), limit = h("input", { type: "range", min: 0.35, max: 0.9, step: 0.01, value: 0.6, oninput: () => show() });
  let found = [], mine = [], off = new Set(), box = null, area = null, from = null, r = 12, step = "item";
  layer.setAttribute("viewBox", `0 0 ${photo.width} ${photo.height}`); layer.setAttribute("class", "marks");
  const el = (tag, a) => { const e = document.createElementNS("http://www.w3.org/2000/svg", tag); Object.entries(a).forEach(([k, v]) => e.setAttribute(k, v)); return e; };
  const at = (e) => { const b = layer.getBoundingClientRect(); return [((e.clientX - b.left) / b.width) * photo.width, ((e.clientY - b.top) / b.height) * photo.height]; };
  const live = () => [...found.filter((p, i) => p.score >= Number(limit.value) && !off.has(i) && within(p)), ...mine], total = () => live().length * Math.max(1, Number(deep.value) || 1);
  const within = (p) => !area || (p.x >= Math.min(area[0], area[2]) && p.x <= Math.max(area[0], area[2]) && p.y >= Math.min(area[1], area[3]) && p.y <= Math.max(area[1], area[3]));
  const rect = (b, c) => el("rect", { x: Math.min(b[0], b[2]), y: Math.min(b[1], b[3]), width: Math.abs(b[2] - b[0]), height: Math.abs(b[3] - b[1]), class: c });
  const areaButton = h("button", { class: "small", onclick: () => { if (area) { area = null; step = "item"; } else { step = "area"; said.textContent = "Drag a box round the whole stack. Only what is inside is counted."; } label(); show(); } }), label = () => { areaButton.textContent = area ? "Count everywhere" : "Count only inside an area"; areaButton.className = "small" + (step === "area" ? " on" : ""); };
  function show() {
    layer.replaceChildren(...live().map((p) => el("circle", { cx: p.x, cy: p.y, r, class: "mark" })), ...(area ? [rect(area, "box area")] : []), ...(box ? [rect(box, "box")] : []));
    out.textContent = num(total());
  }
  layer.addEventListener("pointerdown", (e) => { e.preventDefault(); from = at(e); layer.setPointerCapture(e.pointerId); });
  layer.addEventListener("pointermove", (e) => { if (from) { const p = at(e); if (Math.hypot(p[0] - from[0], p[1] - from[1]) > photo.width / 100) { if (step === "area") area = [...from, ...p]; else box = [...from, ...p]; show(); } } });
  layer.addEventListener("pointerup", async (e) => {
    const p = at(e), start = from; from = null; if (!start) return;
    if (Math.hypot(p[0] - start[0], p[1] - start[1]) <= photo.width / 100) { // a click adds or removes one
      const near = (q) => Math.hypot(q.x - p[0], q.y - p[1]) < r * 1.3, a = mine.findIndex(near), b = found.findIndex((q, i) => q.score >= Number(limit.value) && !off.has(i) && within(q) && near(q));
      if (a >= 0) mine.splice(a, 1); else if (b >= 0) off.add(b); else mine.push({ x: p[0], y: p[1] });
      return show();
    }
    if (step === "area") { area = [...start, ...p]; step = "item"; said.textContent = box ? "Check every mark." : "Now drag a box round one whole item."; label(); return show(); }
    box = [...start, ...p]; r = Math.max(5, Math.min(Math.abs(box[2] - box[0]), Math.abs(box[3] - box[1])) / 4); said.textContent = "Looking for the same shape…"; show();
    try { found = (await api(`/projects/${pid}/site/photos/${photo.id}/count`, "POST", { box })).points; off = new Set(); mine = []; said.textContent = "Check every mark. Click a mark to remove it, or click a missed item to add it."; } catch (err) { found = []; said.textContent = err.message; }
    show();
  });
  const d = dialog(`Count ${name}`, h("div", { class: "row" }, out, h("span", {}, unit), h("span", { class: "sp" }), areaButton, h("label", { class: "slide" }, "Strict", limit), h("label", { class: "row" }, "Rows deep", deep)), said, h("div", { class: "marking" }, img, layer),
    h("p", { class: "dim" }, "Works for bags, blocks, pipe ends and other things that are clear and of one kind. For small bricks or wrapped stacks use Measure. A photo shows only the front: look behind the stack and enter how many rows deep it is."), h("div", { class: "row" }, h("button", { class: "main", onclick: () => { if (!total()) return toast("Nothing is marked yet", true); use(total()); d.close(); } }, "Use this count")));
  d.classList.add("wide"); label();
}
