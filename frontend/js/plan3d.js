// A designed plan in 3D. Sizes come from the server; this file only draws them.
import * as THREE from "/vendor/three/three.module.js";
import { OrbitControls } from "/vendor/three/OrbitControls.js";
import { addStairs } from "./stairs3d.js";
import { parts } from "./items.js";

export function plan3d(box, plan) {
  let r;
  try { r = new THREE.WebGLRenderer({ antialias: true, alpha: true }); } catch { box.textContent = "3D view is not available in this browser."; return; }
  const m = 0.001, [x0, y0, x1, y1] = plan.derived.bbox, cx = (x0 + x1) / 2, cy = (y0 + y1) / 2, big = Math.max(x1 - x0, y1 - y0) * m;
  const scene = new THREE.Scene(), cam = new THREE.PerspectiveCamera(42, 1, 0.05, 500);
  scene.add(new THREE.HemisphereLight(0xffffff, 0x334466, 2.4)); const sun = new THREE.DirectionalLight(0xffffff, 1.5); sun.position.set(3, 6, 4); scene.add(sun);
  const block = (l, h, t, x, y, z, turn, color, opacity) => {
    const g = new THREE.BoxGeometry(Math.max(l, 1) * m, Math.max(h, 1) * m, Math.max(t, 1) * m), b = new THREE.Mesh(g, new THREE.MeshLambertMaterial({ color, transparent: opacity < 1, opacity }));
    b.position.set((x - cx) * m, z * m, -(y - cy) * m); b.rotation.y = turn; scene.add(b);
    const e = new THREE.LineSegments(new THREE.EdgesGeometry(g), new THREE.LineBasicMaterial({ color: 0x35e0ff, transparent: true, opacity: 0.45 })); e.position.copy(b.position); e.rotation.copy(b.rotation); scene.add(e);
  };
  block(x1 - x0, 60, y1 - y0, cx, cy, -40, 0, 0x0e2344, 1);
  for (const w of plan.derived.walls) for (const b of w.boxes) block(b.length, b.z1 - b.z0, b.thickness, b.cx, b.cy, (b.z0 + b.z1) / 2, b.angle_deg * Math.PI / 180, w.wall_type === "exterior" ? 0x3f6ea8 : 0x9a4fb0, 0.8);
  for (const f of plan.furniture) if (f.stairs) addStairs(scene, f.stairs, (x, y, z) => new THREE.Vector3((x - cx) * m, z * m, -(y - cy) * m), { steps: "#ffc46b", body: "#6b7fa3", rail: "#35e0ff" }); else for (const q of parts(f)) block(q.rect[2] - q.rect[0], q.z1 - q.z0, q.rect[3] - q.rect[1], (q.rect[0] + q.rect[2]) / 2, (q.rect[1] + q.rect[3]) / 2, (q.z0 + q.z1) / 2, 0, 0x4dffa6, 0.5);
  cam.position.set(big * 0.55, big * 1.05, big * 0.95);
  const c = new OrbitControls(cam, r.domElement); c.maxPolarAngle = Math.PI / 2; box.replaceChildren(r.domElement);
  const paint = () => r.render(scene, cam), fit = () => { const w = box.clientWidth, h = box.clientHeight; if (w && h) { r.setPixelRatio(Math.min(devicePixelRatio, 2)); r.setSize(w, h); cam.aspect = w / h; cam.updateProjectionMatrix(); paint(); } };
  c.addEventListener("change", paint);
  const ro = new ResizeObserver(() => { if (!box.isConnected) { ro.disconnect(); r.dispose(); r.forceContextLoss(); } else fit(); }); ro.observe(box); fit();
}
