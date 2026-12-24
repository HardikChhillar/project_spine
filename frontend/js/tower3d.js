// Mission Control's building. Every page of the drawing is a floor; solid parts are in the BOQ, faint lines are only read so far.
import * as THREE from "/vendor/three/three.module.js";
import { OrbitControls } from "/vendor/three/OrbitControls.js";

export const TRADE = { Frame: "#3987e5", Walls: "#d95926", "Doors and windows": "#199e70", Finishes: "#c98500", Plumbing: "#d55181", Electrical: "#9085e9", Other: "#8ea3bd" };
export const stateColour = (p) => (p >= 100 ? "#4dffa6" : p > 0 ? "#35e0ff" : "#ff9a5c");
const UP = new THREE.Vector3(0, 1, 0);

const flat = (poly, tall) => new THREE.ExtrudeGeometry(new THREE.Shape(poly.map(([x, y]) => new THREE.Vector2(x, -y))), { depth: Math.max(tall, 0.02), bevelEnabled: false }).rotateX(-Math.PI / 2);
const box = new THREE.BoxGeometry(1, 1, 1).translate(0, 0.5, 0);
function bars(parts, thick, tall, material) { // all pieces of one item share one draw call
  const runs = parts.flatMap((p) => p.slice(1).map((b, i) => [p[i], b])), mesh = new THREE.InstancedMesh(box, material, runs.length), m = new THREE.Matrix4(), q = new THREE.Quaternion();
  runs.forEach(([[ax, ay], [bx, by]], i) => mesh.setMatrixAt(i, m.compose(new THREE.Vector3((ax + bx) / 2, 0, (ay + by) / 2), q.setFromAxisAngle(UP, -Math.atan2(by - ay, bx - ax)), new THREE.Vector3(Math.max(Math.hypot(bx - ax, by - ay), 0.02), tall, thick))));
  return mesh;
}
function posts(parts, size, tall, material) {
  const mesh = new THREE.InstancedMesh(box, material, parts.length), m = new THREE.Matrix4();
  parts.forEach(([[x, y]], i) => mesh.setMatrixAt(i, m.compose(new THREE.Vector3(x, 0, y), new THREE.Quaternion(), new THREE.Vector3(size, tall, size))));
  return mesh;
}

export function tower3d(host, data, onpick) {
  let renderer;
  try { renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true }); }
  catch { host.textContent = "3D view is not available in this browser."; return null; }
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches, scene = new THREE.Scene(), cam = new THREE.PerspectiveCamera(36, 1, 0.1, 4000), items = new Map(), floors = [], solids = [];
  scene.add(new THREE.HemisphereLight(0xdcefff, 0x16223c, 2.1)); const sun = new THREE.DirectionalLight(0xffffff, 2.2); sun.position.set(-0.6, 1.6, 1); scene.add(sun);
  let dirty = true, spread = 0, only = null, trade = null, mode = "trade", picked = null, grown = still ? 1 : 0;
  const percent = new Map(data.progress.items.map((i) => [i.item_id, i.percent])), bounds = new THREE.Box3();
  data.floors.forEach((f, n) => {
    const g = new THREE.Group(); g.userData = { level: f.level, n, page: f.page }; scene.add(g); floors.push(g);
    for (const e of f.elements) {
      const mat = new THREE.MeshLambertMaterial({ transparent: true }), big = e.kind === "areas" && (e.trade === "Finishes" || e.parts.length === 1); let list;
      if (e.kind === "lines") list = [bars(e.parts, Math.max(e.thick, 0.08), Math.max(e.tall, 0.04), mat)];
      else if (e.kind === "points") list = [posts(e.parts, e.thick, Math.max(e.tall, 0.1), mat)];
      else list = e.parts.filter((p) => p.length > 2).map((p) => new THREE.Mesh(flat(p, e.tall), mat));
      for (const mesh of list) { mesh.position.y = e.base; mesh.userData = { id: e.item_id, floor: n }; g.add(mesh); solids.push(mesh); }
      const old = items.get(e.item_id); items.set(e.item_id, { mat, list: [...(old?.list || []), ...list], trade: e.trade, faint: big, floor: n });
    }
    if (f.ghost) {
      const at = [], put = (a, b, y) => at.push(a[0], y, a[1], b[0], y, b[1]), tall = data.storey * 0.85;
      for (const w of [...f.ghost.walls, ...f.ghost.openings]) { put(w[0], w[1], 0); put(w[0], w[1], tall); at.push(w[0][0], 0, w[0][1], w[0][0], tall, w[0][1]); }
      for (const c of f.ghost.columns) c.forEach((p, i) => { put(p, c[(i + 1) % c.length], 0); at.push(p[0], 0, p[1], p[0], data.storey, p[1]); });
      for (const b of f.ghost.beams) put(b[0], b[1], data.storey);
      const geo = new THREE.BufferGeometry(); geo.setAttribute("position", new THREE.Float32BufferAttribute(at, 3));
      g.add(new THREE.LineSegments(geo, new THREE.LineBasicMaterial({ color: 0x4f86b8, transparent: true, opacity: 0.42 })));
    }
    if (f.plate) { const line = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(f.plate.map(([x, y]) => new THREE.Vector3(x, 0, y))), new THREE.LineBasicMaterial({ color: 0x35e0ff, transparent: true, opacity: 0.55 })); g.add(line); g.userData.edge = line; }
    bounds.expandByObject(g);
  });
  if (bounds.isEmpty()) bounds.set(new THREE.Vector3(0, 0, 0), new THREE.Vector3(10, 3, 10));
  const top = (data.floors.length - 1) * data.storey, mid = bounds.getCenter(new THREE.Vector3()), wide = bounds.getSize(new THREE.Vector3()), reach = Math.max(wide.x, wide.z, top + data.storey);
  const grid = new THREE.GridHelper(reach * 2.4, 48, 0xff4fd8, 0x1d3a5c); grid.position.set(mid.x, -0.1, mid.z); grid.material.transparent = true; grid.material.opacity = 0.45; scene.add(grid);
  const sweep = new THREE.Mesh(new THREE.PlaneGeometry(wide.x * 1.1, wide.z * 1.1).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ color: 0x35e0ff, transparent: true, opacity: 0.07, side: THREE.DoubleSide, depthWrite: false })); sweep.position.set(mid.x, 0, mid.z); scene.add(sweep);

  function paint() {
    for (const [id, it] of items) {
      const p = percent.get(id) ?? 0, off = (trade && it.trade !== trade) || (picked && picked !== id);
      it.mat.color.set(picked === id ? "#ffffff" : mode === "trade" ? TRADE[it.trade] || TRADE.Other : stateColour(p));
      it.mat.opacity = off ? 0.07 : it.faint ? (trade || picked === id ? 0.6 : 0.16) : 0.92; it.mat.depthWrite = !off && !it.faint;
      it.mat.needsUpdate = true;
    }
    dirty = true;
  }
  function place() {
    const gap = data.storey * (1 + spread * 1.6);
    floors.forEach((g) => { const { n, page } = g.userData, t = Math.min(1, Math.max(0, grown * floors.length - n)); g.visible = (only == null || only === page) && t > 0; g.position.y = (only == null ? n * gap : 0) + (1 - t) * data.storey * 3; g.scale.y = 0.05 + 0.95 * t; });
    dirty = true;
  }
  const orbit = new OrbitControls(cam, renderer.domElement); orbit.enableDamping = !still; orbit.autoRotate = !still; orbit.autoRotateSpeed = 0.55; orbit.maxDistance = reach * 6;
  const home = () => { const h = only == null ? top * (1 + spread * 1.6) + data.storey : data.storey, r = Math.max(wide.x, wide.z, h * 1.2); orbit.target.set(mid.x, h * 0.42, mid.z); cam.position.set(mid.x + r * 0.95, h * 0.5 + r * 0.8, mid.z + r * 1.15); orbit.update(); dirty = true; };
  paint(); place(); home(); orbit.addEventListener("change", () => (dirty = true)); orbit.addEventListener("start", () => (orbit.autoRotate = false));
  const cv = renderer.domElement; cv.setAttribute("role", "img"); cv.setAttribute("aria-label", "3D building made of the floors in the drawing. The same work is listed below."); let down;
  cv.addEventListener("pointerdown", (e) => (down = [e.clientX, e.clientY]));
  cv.addEventListener("pointerup", (e) => {
    if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 5) return;
    const r = cv.getBoundingClientRect(), ray = new THREE.Raycaster(); ray.setFromCamera(new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, 1 - ((e.clientY - r.top) / r.height) * 2), cam);
    const hits = ray.intersectObjects(solids.filter((s) => s.parent.visible && (!trade || items.get(s.userData.id).trade === trade))), hit = hits.find((x) => !items.get(x.object.userData.id).faint) || hits[0];
    onpick(hit ? hit.object.userData.id : null, hit ? data.floors[hit.object.userData.floor].page : null);
  });
  host.append(cv); renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
  const size = new ResizeObserver(() => { const a = host.clientWidth, b = host.clientHeight; if (!a || !b) return; renderer.setSize(a, b, false); cam.aspect = a / b; cam.updateProjectionMatrix(); dirty = true; }); size.observe(host);
  let seen = false, inView = true; const watch = new IntersectionObserver(([e]) => { inView = e.isIntersecting; dirty = true; }); watch.observe(host);
  sweep.visible = !still; let last = 0;
  renderer.setAnimationLoop((t) => {
    if (host.isConnected) seen = true; else if (seen) { renderer.setAnimationLoop(null); size.disconnect(); watch.disconnect(); orbit.dispose(); scene.traverse((o) => { if (o !== box) o.geometry?.dispose(); o.material?.dispose?.(); }); renderer.dispose(); return; }
    if (!inView || document.hidden || t - last < 30) return; // off screen it costs nothing
    const step = last ? Math.min(t - last, 100) : 0; last = t;
    if (grown < 1) { grown = Math.min(1, grown + step / 1800); place(); }
    if (!still) { sweep.position.y = ((t / 5000) % 1) * (only == null ? top * (1 + spread * 1.6) + data.storey : data.storey); if (orbit.autoRotate) dirty = true; orbit.update(); }
    if (dirty) { dirty = false; renderer.render(scene, cam); }
  });
  return { home, turn(on) { orbit.autoRotate = on && !still; }, spread(x) { spread = x; place(); const turned = orbit.autoRotate; home(); orbit.autoRotate = turned; }, floor(p) { only = p; place(); home(); }, trade(x) { trade = x; paint(); }, mode(x) { mode = x; paint(); }, set(id, p) { percent.set(id, p); paint(); }, pick(id) { picked = id && items.has(id) ? id : null; paint(); }, has: (id) => items.has(id) };
}
