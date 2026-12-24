// Stairs from the outlines the server worked out. `V` turns plan millimetres into a 3D point.
import * as THREE from "/vendor/three/three.module.js";

export function addStairs(group, s, V, { steps = "#a9a39a", body = "#c9c5bd", rail = "#c9ced3", glass = false } = {}) {
  const top = new THREE.MeshStandardMaterial({ color: steps, roughness: 0.45 }), side = new THREE.MeshStandardMaterial({ color: body, roughness: 0.9 }), metal = new THREE.MeshStandardMaterial({ color: glass ? "#c9ced3" : rail, metalness: 0.7, roughness: 0.3 });
  const slab = (poly, z0, z1, mat) => { // an outline pushed up from z0 to z1
    const pos = [], n = poly.length, turn = poly.reduce((t, [x, y], i) => { const q = poly[(i + 1) % n]; return t + x * q[1] - q[0] * y; }, 0) < 0, p = turn ? [...poly].reverse() : poly, tri = (a, b, c) => [a, b, c].forEach((v) => pos.push(v.x, v.y, v.z));
    for (let i = 1; i < n - 1; i++) { tri(V(...p[0], z1), V(...p[i], z1), V(...p[i + 1], z1)); tri(V(...p[0], z0), V(...p[i + 1], z0), V(...p[i], z0)); }
    for (let i = 0; i < n; i++) { const a = p[i], b = p[(i + 1) % n]; tri(V(...a, z0), V(...b, z0), V(...b, z1)); tri(V(...a, z0), V(...b, z1), V(...a, z1)); }
    const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); g.computeVertexNormals(); group.add(new THREE.Mesh(g, mat));
  };
  for (const st of s.steps) { slab(st.poly, st.z - 25, st.z, top); slab(st.poly, Math.max(0, st.z - (s.round ? 60 : s.riser + 150)), st.z - 25, side); }
  const rod = (a, b, r, mat = metal) => { const d = b.clone().sub(a), m = new THREE.Mesh(new THREE.CylinderGeometry(r, r, d.length(), 10), mat); m.position.copy(a).addScaledVector(d, 0.5); m.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), d.normalize()); group.add(m); };
  if (s.round) { const n = s.steps.length, x = s.steps.reduce((t, q) => t + q.poly[0][0], 0) / n, y = s.steps.reduce((t, q) => t + q.poly[0][1], 0) / n; rod(V(x, y, 0), V(x, y, s.steps[n - 1].z + 900), 0.05); }
  const pane = new THREE.MeshStandardMaterial({ color: rail, transparent: true, opacity: 0.35, side: THREE.DoubleSide, roughness: 0.1 });
  s.rail.forEach((a, i) => {
    const b = s.rail[i + 1]; if (!b) { rod(V(...a), V(a[0], a[1], a[2] + 900), 0.02); return; }
    rod(V(a[0], a[1], a[2] + 900), V(b[0], b[1], b[2] + 900), 0.025);
    const run = Math.hypot(b[0] - a[0], b[1] - a[1]), k = Math.max(1, Math.round(run / (s.round ? 400 : glass ? 900 : 250)));
    for (let j = 0; j < k; j++) { const t = j / k, q = a.map((v, c) => v + (b[c] - v) * t); rod(V(...q), V(q[0], q[1], q[2] + 900), j ? 0.01 : 0.02); }
    if (glass) { const g = new THREE.BufferGeometry(), [p, q, u, w] = [V(a[0], a[1], a[2] + 80), V(b[0], b[1], b[2] + 80), V(b[0], b[1], b[2] + 860), V(a[0], a[1], a[2] + 860)]; g.setAttribute("position", new THREE.Float32BufferAttribute([p, q, u, p, u, w].flatMap((v) => [v.x, v.y, v.z]), 3)); g.computeVertexNormals(); group.add(new THREE.Mesh(g, pane)); }
  });
}
