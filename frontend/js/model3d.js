// The drawing in 3D: the sheet lies on the ground and measured work stands on it, coloured by how much is done.
import * as THREE from "/vendor/three/three.module.js";
import { OrbitControls } from "/vendor/three/OrbitControls.js";

const DONE = 0x4dffa6, DOING = 0x35e0ff, TODO = 0xff9a5c;
export const colourOf = (p) => (p >= 100 ? DONE : p > 0 ? DOING : TODO);

function geometry(e) {
  if (e.kind === "area") {
    const g = new THREE.ExtrudeGeometry(new THREE.Shape(e.points.map(([x, y]) => new THREE.Vector2(x, -y))), { depth: e.height, bevelEnabled: false });
    return [g.rotateX(-Math.PI / 2)];
  }
  if (e.kind === "count") return e.points.map(([x, y]) => new THREE.BoxGeometry(0.3, e.height, 0.3).translate(x, e.height / 2, y));
  return e.points.slice(1).map(([x, y], i) => {
    const [px, py] = e.points[i];
    return new THREE.BoxGeometry(Math.max(Math.hypot(x - px, y - py), 0.01), e.height, e.thickness).translate(0, e.height / 2, 0).rotateY(-Math.atan2(y - py, x - px)).translate((x + px) / 2, 0, (y + py) / 2);
  });
}

export function drawing3d(box, model, sheetUrl, onpick) {
  let renderer;
  try { renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true }); }
  catch { box.textContent = "3D view is not available in this browser."; return null; }
  const scene = new THREE.Scene(), cam = new THREE.PerspectiveCamera(42, 1, 0.05, 5000), parts = new Map(), solids = [];
  const w = model.width * model.scale, d = model.height * model.scale;
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(w, d), new THREE.MeshBasicMaterial({ color: 0x0b1a33, transparent: true, opacity: 0.85, side: THREE.DoubleSide, depthWrite: false }));
  ground.rotation.x = -Math.PI / 2; ground.position.set(w / 2, -0.02, d / 2); ground.renderOrder = -1; scene.add(ground);
  const img = new Image();
  img.onload = () => { // white paper with black lines becomes glowing lines on dark
    const c = document.createElement("canvas"), g = c.getContext("2d"); c.width = img.width; c.height = img.height;
    g.drawImage(img, 0, 0); g.globalCompositeOperation = "difference"; g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height);
    g.globalCompositeOperation = "multiply"; g.fillStyle = "#6fb6e8"; g.fillRect(0, 0, c.width, c.height);
    g.globalCompositeOperation = "lighten"; g.fillStyle = "#081226"; g.fillRect(0, 0, c.width, c.height);
    const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; ground.material.map = t; ground.material.color.set(0xffffff); ground.material.needsUpdate = true; dirty = true;
  };
  img.src = sheetUrl;
  scene.add(new THREE.HemisphereLight(0xffffff, 0x334466, 2.2)); const sun = new THREE.DirectionalLight(0xffffff, 1.6); sun.position.set(1, 2, 1.4); scene.add(sun);

  const bounds = new THREE.Box3();
  for (const e of model.elements) {
    const group = new THREE.Group(); group.position.y = e.base; const list = [];
    for (const g of geometry(e)) {
      const edge = new THREE.LineSegments(new THREE.EdgesGeometry(g), new THREE.LineBasicMaterial({ transparent: true }));
      const shell = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ transparent: true, opacity: 0.1, depthWrite: false }));
      const solid = new THREE.Mesh(g, new THREE.MeshLambertMaterial({ transparent: true, opacity: 0.82 }));
      shell.userData.id = e.item_id; solids.push(shell); group.add(edge, shell, solid); list.push({ edge, shell, solid });
    }
    scene.add(group); bounds.expandByObject(group); parts.set(e.item_id, list);
  }
  let dirty = true, picked = null;
  function paint(id, percent) {
    for (const { edge, shell, solid } of parts.get(id) || []) {
      const c = colourOf(percent); edge.material.color.set(id === picked ? 0xffffff : c); shell.material.color.set(c); shell.material.opacity = id === picked ? 0.35 : 0.1; solid.material.color.set(c);
      solid.visible = percent > 0; solid.scale.y = Math.max(percent, 1) / 100; // work fills up from the bottom
    }
    dirty = true;
  }
  const level = new Map(model.elements.map((e) => [e.item_id, e.percent]));
  level.forEach((p, id) => paint(id, p));

  if (bounds.isEmpty()) bounds.set(new THREE.Vector3(0, 0, 0), new THREE.Vector3(w, 3, d));
  const mid = bounds.getCenter(new THREE.Vector3()), reach = Math.max(bounds.getSize(new THREE.Vector3()).length(), 4), orbit = new OrbitControls(cam, renderer.domElement);
  const home = () => { orbit.target.copy(mid); cam.position.set(mid.x + reach * 0.45, mid.y + reach * 0.75, mid.z + reach * 0.95); orbit.update(); dirty = true; };
  home(); orbit.maxDistance = Math.max(w, d) * 3; orbit.addEventListener("change", () => (dirty = true));
  const cv = renderer.domElement; cv.setAttribute("aria-label", "3D view of the drawing. Every item is also in the list below."); cv.setAttribute("role", "img");
  let down;
  cv.addEventListener("pointerdown", (e) => (down = [e.clientX, e.clientY]));
  cv.addEventListener("pointerup", (e) => {
    if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 5) return;
    const r = cv.getBoundingClientRect(), ray = new THREE.Raycaster();
    ray.setFromCamera(new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, 1 - ((e.clientY - r.top) / r.height) * 2), cam);
    const hit = ray.intersectObjects(solids)[0]; if (hit) onpick(hit.object.userData.id);
  });
  box.append(cv); renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  const size = new ResizeObserver(() => { const a = box.clientWidth, b = box.clientHeight; if (!a || !b) return; renderer.setSize(a, b, false); cam.aspect = a / b; cam.updateProjectionMatrix(); dirty = true; });
  size.observe(box);
  let seen = false;
  renderer.setAnimationLoop(() => {
    if (box.isConnected) seen = true; else if (seen) { renderer.setAnimationLoop(null); size.disconnect(); orbit.dispose(); renderer.dispose(); return; }
    if (dirty) { dirty = false; renderer.render(scene, cam); }
  });
  return { home, set(id, p) { level.set(id, p); paint(id, p); }, pick(id) { const old = picked; picked = id; if (old) paint(old, level.get(old) ?? 0); paint(id, level.get(id) ?? 0); } };
}
