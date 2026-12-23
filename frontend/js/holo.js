// The building on Mission Control: floors light up as stages finish.
import * as THREE from "/vendor/three/three.module.js";

export function hologram(box, stages) {
  let renderer;
  try { renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true }); }
  catch { box.textContent = "3D view is not available in this browser."; return; }
  const scene = new THREE.Scene(), cam = new THREE.PerspectiveCamera(38, 1, 0.1, 100), g = new THREE.Group();
  cam.position.set(9, 6.5, 11); cam.lookAt(0, 2.4, 0);
  const colour = { done: 0x4dffa6, active: 0x35e0ff, ready: 0x35e0ff, later: 0x35567d }, pulse = [];
  const grid = new THREE.GridHelper(16, 16, 0xff4fd8, 0x1d3a5c); scene.add(grid, g);
  stages.forEach((s, i) => {
    const geo = new THREE.BoxGeometry(5 - (i % 3 === 2 ? 0.7 : 0), 0.56, 3.6), y = 0.35 + i * 0.68;
    const line = new THREE.LineSegments(new THREE.EdgesGeometry(geo), new THREE.LineBasicMaterial({ color: colour[s.status], transparent: true, opacity: s.status === "later" ? 0.55 : 1 }));
    const fill = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: colour[s.status], transparent: true, depthWrite: false, opacity: { done: 0.4, active: 0.2, ready: 0.08, later: 0.02 }[s.status] }));
    line.position.y = fill.position.y = y; g.add(line, fill);
    if (s.status === "active") pulse.push(fill.material);
  });
  box.append(renderer.domElement);
  renderer.domElement.setAttribute("aria-hidden", "true");
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const draw = (t) => { g.rotation.y = still ? 0.4 : t / 6000; pulse.forEach((m) => (m.opacity = still ? 0.2 : 0.2 + 0.12 * Math.sin(t / 500))); renderer.render(scene, cam); };
  const size = new ResizeObserver(() => { const w = box.clientWidth, ht = box.clientHeight; if (!w) return; renderer.setSize(w, ht, false); cam.aspect = w / ht; cam.updateProjectionMatrix(); draw(performance.now()); });
  size.observe(box);
  if (!still) renderer.setAnimationLoop((t) => { if (!box.isConnected) { renderer.setAnimationLoop(null); size.disconnect(); renderer.dispose(); return; } draw(t); });
}
