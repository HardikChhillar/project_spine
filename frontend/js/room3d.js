// Rooms in 3D with the chosen finishes and fixtures. Positions and sizes come from the server; this file only draws them.
import * as THREE from "/vendor/three/three.module.js";
import { OrbitControls } from "/vendor/three/OrbitControls.js";
import { addStairs } from "./stairs3d.js";
import { parts } from "./items.js";

const M = 0.001, DADO = 2100;
const PLAIN = { floor: "#b9b2a6", walltile: "#dfe5e8", paint: "#efece4", wc: "#ffffff", basin: "#ffffff", tap: "#c9ced3", sink: "#b9c0c6", fan: "#efefef", light: "#fff4dc", door: "#8a6040", window: "#e8ebee", curtain: "#ddd6c8", wardrobe: "#a98a68", cabinet: "#8c9aa5", hob: "#16181c", chimney: "#2a2e35", mirror: "#c9d3da", shower: "#c9ced3", geyser: "#f2f3f5", exhaust: "#efe9d8", ac: "#fbfbfb", steps: "#a9a39a", rail: "#c9ced3" };

export function room3d(box, picture, onpick) {
  let r;
  try { r = new THREE.WebGLRenderer({ antialias: true }); } catch { box.textContent = "3D view is not available in this browser."; return null; }
  const scene = new THREE.Scene(), cam = new THREE.PerspectiveCamera(50, 1, 0.03, 200), c = new OrbitControls(cam, r.domElement), cache = new Map();
  r.toneMapping = THREE.ACESFilmicToneMapping; r.toneMappingExposure = 1.05;
  scene.background = new THREE.Color(0x0a1222);
  let group = null, floors = [];
  const paint = () => r.render(scene, cam);
  c.addEventListener("change", paint);
  const V = (x, y, z) => new THREE.Vector3(x * M, z * M, -y * M);
  // The product's picture with a thin joint around it, so each tile can be seen.
  const picked = (p) => {
    if (!cache.has(p.id)) {
      const k = document.createElement("canvas"), g = k.getContext("2d"), long = Math.max(...p.size), t = new THREE.CanvasTexture(k), img = new Image();
      k.width = Math.round((512 * p.size[0]) / long); k.height = Math.round((512 * p.size[1]) / long); g.fillStyle = p.color || "#cccccc"; g.fillRect(0, 0, k.width, k.height);
      t.colorSpace = THREE.SRGBColorSpace; t.wrapS = t.wrapT = THREE.RepeatWrapping; t.anisotropy = 8;
      img.onload = () => { const turn = img.width > img.height !== k.width > k.height && img.width !== img.height && k.width !== k.height; g.save(); if (turn) { g.translate(k.width, 0); g.rotate(Math.PI / 2); g.drawImage(img, 0, 0, k.height, k.width); } else g.drawImage(img, 0, 0, k.width, k.height); g.restore(); g.strokeStyle = "#00000050"; g.lineWidth = Math.max(2, 1024 * 2 / long); g.strokeRect(0, 0, k.width, k.height); t.needsUpdate = true; paint(); };
      img.src = picture(p.id); cache.set(p.id, t);
    }
    return cache.get(p.id);
  };

  // Flat shapes carry real sizes in their texture positions, so a 600 mm tile is drawn 600 mm wide.
  function surface(choice, slot) {
    const p = choice?.product, color = choice?.color || p?.color || PLAIN[slot];
    if (p?.image && p.size && slot !== "paint") { return new THREE.MeshStandardMaterial({ map: picked(p), roughness: /polish|glaz/.test(p.title) ? 0.4 : 0.8 }); }
    return new THREE.MeshStandardMaterial({ color, roughness: slot === "paint" ? 0.9 : 0.5 });
  }
  function wall(face, z0, z1, mat, size) {
    const L = Math.hypot(face.b[0] - face.a[0], face.b[1] - face.a[1]) * M, a = z0 * M, b = z1 * M, [tw, th] = mat.map && size ? size : [1000, 1000];
    if (b - a < 0.01) return;
    // The wall is drawn as strips around its openings.
    const cuts = face.holes.map((o) => [o.u0 * M, o.u1 * M, Math.max(o.z0 * M, a), Math.min(o.z1 * M, b)]).filter((o) => o[3] - o[2] > 0.01).sort((p, q) => p[0] - q[0]);
    const strips = []; let x = 0;
    for (const [u0, u1, h0, h1] of cuts) { if (u0 > x) strips.push([x, u0, a, b]); if (h0 > a) strips.push([u0, u1, a, h0]); if (h1 < b) strips.push([u0, u1, h1, b]); x = Math.max(x, u1); }
    if (x < L) strips.push([x, L, a, b]);
    const pos = [], uv = [], nor = [], ux = (face.b[0] - face.a[0]) / 1000 / L, uy = (face.b[1] - face.a[1]) / 1000 / L;
    for (const [u0, u1, h0, h1] of strips) for (const [u, h] of [[u0, h0], [u1, h1], [u1, h0], [u0, h0], [u0, h1], [u1, h1]]) { pos.push(face.a[0] * M + ux * u, h, -(face.a[1] * M + uy * u)); uv.push(u / (tw * M), h / (th * M)); nor.push(face.n[0], 0, -face.n[1]); }
    const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute("uv", new THREE.Float32BufferAttribute(uv, 2)); g.setAttribute("normal", new THREE.Float32BufferAttribute(nor, 3));
    group.add(new THREE.Mesh(g, mat));
  }
  const solid = (geo, color, more = {}) => new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color, roughness: 0.35, ...more }));
  const put = (parent, mesh, x, y, z) => { mesh.position.set(x, y, z); parent.add(mesh); return mesh; };
  // A fixture is built with its back at z = 0 facing +z, then turned to stand against its wall.
  function stand(spot, build) { const g = new THREE.Group(); build(g); g.position.copy(V(spot.at[0], spot.at[1], 0)); g.rotation.y = Math.atan2(spot.n[0], -spot.n[1]); group.add(g); }
  const colour = (ch, slot) => ch?.product?.color || PLAIN[slot];

  function fixtures(room, chosen) {
    const s = room.spots, wc = chosen.wc, ba = chosen.basin, si = chosen.sink;
    if (s.wc) stand(s.wc, (g) => {
      const k = colour(wc, "wc"), hung = wc.product?.mount === "wall", bowl = put(g, solid(new THREE.CylinderGeometry(0.18, hung ? 0.12 : 0.13, hung ? 0.26 : 0.38, 32), k), 0, hung ? 0.27 : 0.19, 0.36); bowl.scale.z = 1.35;
      const seat = put(g, solid(new THREE.CylinderGeometry(0.19, 0.19, 0.035, 32), k), 0, 0.415, 0.36); seat.scale.z = 1.35;
      if (hung) put(g, solid(new THREE.BoxGeometry(0.24, 0.16, 0.012), 0xd8dde2, { metalness: 0.7 }), 0, 1.0, 0.012); else put(g, solid(new THREE.BoxGeometry(0.38, 0.34, 0.16), k), 0, 0.6, 0.09);
    });
    if (s.basin) stand(s.basin, (g) => {
      const k = colour(ba, "basin"), z = ba.product?.size || [500, 420], w = z[0] * M, d = z[1] * M, top = /table top/i.test(ba.product?.title || "");
      if (top) put(g, solid(new THREE.BoxGeometry(0.62, 0.04, 0.46), 0x3a3f48), 0, 0.78, 0.23);
      put(g, solid(new THREE.BoxGeometry(w, 0.13, d), k), 0, 0.865, d / 2 + 0.01); const bowl = put(g, solid(new THREE.CylinderGeometry(0.5, 0.4, 0.02, 32), 0xc8d2da), 0, 0.93, d / 2 + 0.02); bowl.scale.set(w * 0.8, 1, d * 0.75);
      if (chosen.tap) { const t = colour(chosen.tap, "tap"), m = { metalness: 0.75, roughness: 0.25 }; put(g, solid(new THREE.CylinderGeometry(0.018, 0.022, 0.16, 16), t, m), 0, 1.0, 0.05); put(g, solid(new THREE.BoxGeometry(0.024, 0.02, 0.13), t, m), 0, 1.07, 0.11); put(g, solid(new THREE.BoxGeometry(0.014, 0.06, 0.014), t, m), 0, 1.11, 0.05); }
    });
    const steel = { metalness: 0.7, roughness: 0.3 };
    if (s.counter) stand(s.counter, (g) => { // the base run: plain until cabinets are chosen
      const w = s.counter.wide * M, k = chosen.cabinet ? colour(chosen.cabinet, "cabinet") : 0x55616f, n = Math.max(1, Math.round(w / 0.55)), front = (y, h, z) => { for (let i = 0; i < n; i++) { put(g, solid(new THREE.BoxGeometry(w / n - 0.012, h - 0.012, 0.018), k), -w / 2 + (i + 0.5) * w / n, y, z); if (chosen.cabinet) put(g, solid(new THREE.BoxGeometry(0.14, 0.012, 0.02), 0xc9ced3, steel), -w / 2 + (i + 0.5) * w / n, y + (y < 1 ? h / 2 - 0.05 : 0.05 - h / 2), z + 0.018); } };
      put(g, solid(new THREE.BoxGeometry(w, 0.82, 0.54), 0x4a525c), 0, 0.41, 0.28); front(0.46, 0.7, 0.56); put(g, solid(new THREE.BoxGeometry(w + 0.02, 0.03, 0.6), 0x20242b), 0, 0.835, 0.3);
      const high = chosen.cabinet ? Math.min(0.9, (chosen.cabinet.size?.[1] || 1500) * M - 0.8) : 0;
      if (high > 0.2) { const hood = chosen.chimney ? (/900/.test(chosen.chimney.product?.title || "") ? 0.94 : 0.64) : 0, mid = -w / 4, parts = hood ? [[-w / 2, mid - hood / 2], [mid + hood / 2, w / 2]] : [[-w / 2, w / 2]]; // leave room for the chimney
        for (const [a, b] of parts) { if (b - a < 0.15) continue; const k2 = Math.max(1, Math.round((b - a) / 0.55)), y = 1.45 + high / 2; put(g, solid(new THREE.BoxGeometry(b - a, high, 0.3), 0x4a525c), (a + b) / 2, y, 0.16); for (let i = 0; i < k2; i++) { const x = a + (i + 0.5) * (b - a) / k2; put(g, solid(new THREE.BoxGeometry((b - a) / k2 - 0.012, high - 0.012, 0.018), k), x, y, 0.32); put(g, solid(new THREE.BoxGeometry(0.14, 0.012, 0.02), 0xc9ced3, steel), x, 1.5, 0.338); } } }
    });
    if (s.hob) stand(s.hob, (g) => { const w = /780|900/.test(chosen.hob.product?.title || "") ? 0.78 : 0.6, four = /4 burner/i.test(chosen.hob.product?.title || ""); put(g, solid(new THREE.BoxGeometry(w, 0.015, 0.45), colour(chosen.hob, "hob"), { roughness: 0.12 }), 0, 0.858, 0.31); for (const [x, z, r] of four ? [[-0.24, 0, 0.055], [0.24, 0, 0.055], [0, -0.1, 0.045], [0, 0.1, 0.045]] : [[-0.18, 0, 0.055], [0.18, 0, 0.055], [0, -0.09, 0.04]]) put(g, solid(new THREE.CylinderGeometry(r, r, 0.03, 20), 0x6f7780, steel), x, 0.88, 0.31 + z); });
    if (s.chimney) stand(s.chimney, (g) => { const k = colour(chosen.chimney, "chimney"), w = /900/.test(chosen.chimney.product?.title || "") ? 0.9 : 0.6; const hood = put(g, solid(new THREE.BoxGeometry(w, 0.05, 0.48), k, { roughness: 0.15 }), 0, 1.72, 0.27); hood.rotation.x = 0.5; put(g, solid(new THREE.BoxGeometry(w, 0.12, 0.36), k), 0, 1.6, 0.2); put(g, solid(new THREE.BoxGeometry(0.28, 0.85, 0.26), k), 0, 2.1, 0.16); });
    if (s.wardrobe) stand(s.wardrobe, (g) => { const w = s.wardrobe.wide * M, t = (chosen.wardrobe.size?.[1] || 2100) * M, k = colour(chosen.wardrobe, "wardrobe"), n = Math.max(2, Math.round(w / 0.5)); put(g, solid(new THREE.BoxGeometry(w, t, 0.57), 0x6d5a48), 0, t / 2, 0.29); for (let i = 0; i < n; i++) { const x = -w / 2 + (i + 0.5) * w / n; put(g, solid(new THREE.BoxGeometry(w / n - 0.012, t - 0.09, 0.02), k), x, t / 2 + 0.03, 0.585); put(g, solid(new THREE.BoxGeometry(0.015, 0.3, 0.02), 0xd8dde2, steel), x + (i % 2 ? -1 : 1) * (w / n / 2 - 0.06), 1.05, 0.605); } });
    if (s.mirror) stand(s.mirror, (g) => { const z = chosen.mirror.product?.size || [600, 450], round = /round/i.test(chosen.mirror.product?.title || ""), face = { metalness: 0.15, roughness: 0.05 }; if (round) put(g, solid(new THREE.CylinderGeometry(z[0] * M / 2, z[0] * M / 2, 0.015, 40), 0xa9c9dc, face), 0, 1.5, 0.014).rotation.x = Math.PI / 2; else put(g, solid(new THREE.BoxGeometry(z[0] * M, z[1] * M, 0.015), 0xa9c9dc, face), 0, 1.5, 0.012); if (/light/i.test(chosen.mirror.product?.title || "")) put(g, solid(new THREE.BoxGeometry(z[0] * M + 0.04, z[1] * M + 0.04, 0.006), 0xffffff, { emissive: 0xfff2d8, emissiveIntensity: 1.4 }), 0, 1.5, 0.004); });
    if (s.shower) stand(s.shower, (g) => { put(g, solid(new THREE.BoxGeometry(0.86, 0.05, 0.86), 0xa9bfcc), 0, 0.025, 0.44); const k = colour(chosen.shower, "shower"), w = (chosen.shower.product?.size?.[0] || 150) * M; put(g, solid(new THREE.CylinderGeometry(0.011, 0.011, 0.42, 10), k, steel), 0, 2.08, 0.21).rotation.x = Math.PI / 2; put(g, solid(new THREE.CylinderGeometry(0.011, 0.011, 0.08, 10), k, steel), 0, 2.04, 0.42); put(g, solid(new THREE.BoxGeometry(w, 0.015, w), k, steel), 0, 2.0, 0.42); put(g, solid(new THREE.BoxGeometry(0.16, 0.1, 0.03), k, steel), 0, 1.1, 0.02); });
    if (s.geyser) stand(s.geyser, (g) => { const k = colour(chosen.geyser, "geyser"), small = /instant/i.test(chosen.geyser.product?.title || ""); if (small) put(g, solid(new THREE.BoxGeometry(0.26, 0.36, 0.2), k), 0, 2.2, 0.11); else put(g, solid(new THREE.CylinderGeometry(0.19, 0.19, 0.46, 32), k), 0, 2.22, 0.21); for (const x of [-0.06, 0.06]) put(g, solid(new THREE.CylinderGeometry(0.01, 0.01, 0.3, 8), 0xc9ced3, steel), x, 1.86, 0.06); });
    if (s.exhaust) stand(s.exhaust, (g) => { const k = colour(chosen.exhaust, "exhaust"); put(g, solid(new THREE.BoxGeometry(0.26, 0.26, 0.05), k), 0, 2.4, 0.026); put(g, solid(new THREE.CylinderGeometry(0.1, 0.1, 0.02, 28), 0x3a424c), 0, 2.4, 0.055).rotation.x = Math.PI / 2; for (let i = 0; i < 3; i++) put(g, solid(new THREE.BoxGeometry(0.19, 0.04, 0.01), k), 0, 2.4, 0.068).rotation.z = i * 2.094; });
    if (s.ac) stand(s.ac, (g) => { const k = colour(chosen.ac, "ac"); put(g, solid(new THREE.BoxGeometry(0.9, 0.29, 0.21), k), 0, 2.38, 0.11); put(g, solid(new THREE.BoxGeometry(0.8, 0.03, 0.02), 0x5a636d), 0, 2.27, 0.212); });
    if (s.sink) stand(s.sink, (g) => {
      const z = si.product?.size || [600, 450], w = z[0] * M, d = Math.min(z[1] * M, 0.5), m = { metalness: 0.7, roughness: 0.3 };
      put(g, solid(new THREE.BoxGeometry(w, 0.012, d), colour(si, "sink"), m), 0, 0.856, 0.3); put(g, solid(new THREE.BoxGeometry(w * 0.86, 0.01, d * 0.8), 0x6f7a83, m), 0, 0.862, 0.3);
      put(g, solid(new THREE.CylinderGeometry(0.014, 0.014, 0.3, 12), 0xc9ced3, m), 0, 1.0, 0.07); put(g, solid(new THREE.BoxGeometry(0.022, 0.018, 0.2), 0xc9ced3, m), 0, 1.15, 0.16);
    });
    const xs = room.poly.map((p) => p[0]), ys = room.poly.map((p) => p[1]), x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys), top = (room.kind === "balcony" ? 2900 : room.height) - (chosen.ceiling ? 200 : 0), wide = x1 - x0 >= y1 - y0;
    const fans = chosen.fan?.count || 0, lights = chosen.light?.count || 0;
    for (let i = 0; i < fans; i++) { const g = new THREE.Group(), k = colour(chosen.fan, "fan"), t = (i + 0.5) / fans; put(g, solid(new THREE.CylinderGeometry(0.012, 0.012, 0.3, 8), k), 0, 0.15, 0); put(g, solid(new THREE.CylinderGeometry(0.09, 0.1, 0.1, 24), k), 0, 0, 0); for (let b = 0; b < 3; b++) { const arm = new THREE.Group(); put(arm, solid(new THREE.BoxGeometry(0.5, 0.008, 0.12), k), 0.34, 0, 0).rotation.x = 0.12; arm.rotation.y = b * 2.094 + 0.4; g.add(arm); } g.position.copy(V(wide ? x0 + (x1 - x0) * t : (x0 + x1) / 2, wide ? (y0 + y1) / 2 : y0 + (y1 - y0) * t, top - 300)); group.add(g); }
    const cols = Math.min(lights, Math.max(1, Math.round(Math.sqrt(lights * (wide ? (x1 - x0) / (y1 - y0) : (y1 - y0) / (x1 - x0)))))), rows = lights ? Math.ceil(lights / cols) : 0;
    for (let i = 0; i < lights; i++) { const row = Math.floor(i / cols), n = row === rows - 1 ? lights - row * cols : cols, t = ((i % cols) + 0.5) / n, q = (row + (rows === 1 && fans ? 0.25 : 0.5)) / rows, X = wide ? x0 + (x1 - x0) * t : x0 + (x1 - x0) * q, Yy = wide ? y0 + (y1 - y0) * q : y0 + (y1 - y0) * t; const l = solid(new THREE.BoxGeometry(0.18, 0.012, 0.18), 0xffffff, { emissive: 0xfff0d0, emissiveIntensity: 1.6 }); l.position.copy(V(X, Yy, top - 10)); group.add(l); if (i < 6) { const p = new THREE.PointLight(0xfff0d8, 1.3, 7, 1.6); p.position.copy(V(X, Yy, top - 250)); group.add(p); } }
  }
  // Window frame and curtains, drawn just inside the wall.
  function trim(f, o, ux, uy, ch, i) {
    const g = new THREE.Group(), w = (o.u1 - o.u0) * M, t = (o.z1 - o.z0) * M, u = (o.u0 + o.u1) / 2, k = colour(ch.window, "window"), bar = (a, b, x, y) => put(g, solid(new THREE.BoxGeometry(a, b, 0.05), k), x, y, 0);
    bar(w, 0.05, 0, t / 2 - 0.025); bar(w, 0.05, 0, 0.025 - t / 2); for (const x of [-w / 2 + 0.025, 0, w / 2 - 0.025]) bar(0.05, t, x, 0);
    if (ch.curtain && i < ch.curtain.count) { const c = colour(ch.curtain, "curtain"), sheer = /sheer|net/i.test(ch.curtain.product?.title || ""), long = Math.min(2.45, (o.z1 + 120) * M - 0.03), y = o.z1 * M + 0.1 - (o.z0 + o.z1) / 2 * M, side = Math.max(0.28, w * 0.26); put(g, solid(new THREE.CylinderGeometry(0.012, 0.012, w + 0.5, 10), 0xc9ced3, { metalness: 0.7 }), 0, y + 0.02, 0.11).rotation.z = Math.PI / 2; for (const s of [-1, 1]) for (let j = 0; j < 6; j++) put(g, solid(new THREE.CylinderGeometry(side / 11, side / 11, long, 10), c, { roughness: 0.95, transparent: sheer, opacity: sheer ? 0.6 : 1 }), s * (w / 2 + 0.12 - (j + 0.5) * side / 6), y - long / 2, 0.11 + (j % 2) * 0.02); }
    g.position.copy(V(f.a[0] + ux * u, f.a[1] + uy * u, (o.z0 + o.z1) / 2)); g.rotation.y = Math.atan2(f.n[0], -f.n[1]); group.add(g);
  }
  const SOFT = { "Double bed": 0x6d86a8, "Single bed": 0x6d86a8, Bed: 0x6d86a8, Sofa: 0x7b6f9c, Wardrobe: 0x8a6f55, "Dining table": 0x8a6f55, Desk: 0x8a6f55, "TV unit": 0x4b5260, Fridge: 0xc5ccd3, "King bed": 0x6d86a8, "Bunk bed": 0x6d86a8, "L-shaped sofa": 0x7b6f9c, Armchair: 0x7b6f9c, "Coffee table": 0x8a6f55, "Dining table, 6 seats": 0x8a6f55, "Dressing table": 0x8a6f55, "Bedside table": 0x8a6f55, Bookshelf: 0x8a6f55, "Crockery unit": 0x8a6f55, "Shoe rack": 0x8a6f55, "Pooja unit": 0xb98a4a, Bathtub: 0xf2f4f6, "Washing machine": 0xdfe4e8, Shower: 0xa9bfcc };
  const drop = () => { if (!group) return; scene.remove(group); group.traverse((o) => { o.geometry?.dispose(); if (o.material) { o.material.dispose(); } }); };

  function show(rooms, chosen, inside, keepView) {
    drop(); group = new THREE.Group(); floors = []; scene.add(group); group.add(new THREE.HemisphereLight(0xffffff, 0xc4c8d0, 2.0)); const sun = new THREE.DirectionalLight(0xffffff, 0.9); sun.position.set(4, 8, 5); group.add(sun);
    let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
    for (const room of rooms) {
      const ch = chosen[room.id] || {}, shape = new THREE.Shape(room.poly.map(([x, y]) => new THREE.Vector2(x * M, y * M))), geo = new THREE.ShapeGeometry(shape), floorMat = surface(ch.floor, "floor"), floor = new THREE.Mesh(geo, floorMat);
      if (floorMat.map) { const uv = geo.attributes.uv, [tw, th] = ch.floor.product.size; for (let i = 0; i < uv.count; i++) uv.setXY(i, uv.getX(i) / (tw * M), uv.getY(i) / (th * M)); }
      floor.rotation.x = -Math.PI / 2; floor.userData.room = room.id; group.add(floor); floors.push(floor);
      const tiled = room.slots.includes("walltile"), wallMat = room.kind === "balcony" ? new THREE.MeshStandardMaterial({ color: 0xd8d4ca }) : surface(ch.paint, "paint"), tileMat = tiled && surface(ch.walltile, "walltile");
      let hung = 0;
      for (const f of room.faces) { if (tiled) wall(f, 0, Math.min(DADO, f.height), tileMat, ch.walltile?.product?.size); wall(f, tiled ? DADO : 0, f.height, wallMat); 
        for (const o of f.holes) { const L = Math.hypot(f.b[0] - f.a[0], f.b[1] - f.a[1]), ux = (f.b[0] - f.a[0]) / L, uy = (f.b[1] - f.a[1]) / L, u = (o.u0 + o.u1) / 2, pane = solid(new THREE.PlaneGeometry((o.u1 - o.u0) * M, (o.z1 - o.z0) * M), o.kind === "door" ? colour(ch.door, "door") : 0x9fd8ff, o.kind === "door" ? {} : { emissive: 0x9fd0ee, emissiveIntensity: 0.55 }); pane.position.copy(V(f.a[0] + ux * u - f.n[0] * 40, f.a[1] + uy * u - f.n[1] * 40, (o.z0 + o.z1) / 2)); pane.rotation.y = Math.atan2(f.n[0], -f.n[1]); group.add(pane); if (o.kind === "window") trim(f, o, ux, uy, ch, hung++); } }
      if (inside && room.kind !== "balcony") { const top = new THREE.Mesh(geo.clone(), new THREE.MeshStandardMaterial({ color: 0xf4f4f0, side: THREE.BackSide })); top.rotation.x = -Math.PI / 2; top.position.y = (room.height - (ch.ceiling ? 200 : 0)) * M; group.add(top); }
      if (ch.ceiling) for (const f of room.faces) { // a dropped edge with a warm light line, so it also shows from above
        const L = Math.hypot(f.b[0] - f.a[0], f.b[1] - f.a[1]), at = (off, z) => V((f.a[0] + f.b[0]) / 2 + f.n[0] * off, (f.a[1] + f.b[1]) / 2 + f.n[1] * off, z), turn = Math.atan2(f.n[0], -f.n[1]);
        const edge = solid(new THREE.BoxGeometry(L * M, 0.1, 0.45), 0xf7f6f2); edge.position.copy(at(228, f.height - 200)); edge.rotation.y = turn; const glow = solid(new THREE.BoxGeometry(Math.max(0.1, L * M - 0.9), 0.015, 0.02), 0xffffff, { emissive: 0xffcf8a, emissiveIntensity: 1.8 }); glow.position.copy(at(462, f.height - 160)); glow.rotation.y = turn; group.add(edge, glow); }
      for (const f of room.furniture) { if ((ch.wardrobe && f.name === "Wardrobe" && room.spots.wardrobe) || (room.spots.counter && f.name === "Kitchen counter") || (room.spots.shower && f.name === "Shower")) continue; if (f.stairs) { addStairs(group, f.stairs, V, { steps: colour(ch.steps, "steps"), rail: colour(ch.rail, "rail"), glass: /glass/i.test(ch.rail?.product?.title || "") }); continue; } for (const q of parts(f)) { const k = new THREE.Color(SOFT[f.name] || (/^Bed\b/.test(f.name) && SOFT.Bed) || 0x7d8894), b = solid(new THREE.BoxGeometry((q.rect[2] - q.rect[0]) * M, (q.z1 - q.z0) * M, (q.rect[3] - q.rect[1]) * M), q.tone === 1 ? k.multiplyScalar(0.75) : q.tone === 2 ? k.lerp(new THREE.Color(0xffffff), 0.65) : k, { roughness: 0.85 }); b.position.copy(V((q.rect[0] + q.rect[2]) / 2, (q.rect[1] + q.rect[3]) / 2, (q.z0 + q.z1) / 2)); group.add(b); } }
      fixtures(room, ch);
      for (const [x, y] of room.poly) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
    }
    if (!keepView && rooms.length) {
      const big = Math.max(x1 - x0, y1 - y0, 2600), mid = V((x0 + x1) / 2, (y0 + y1) / 2, 900);
      cam.fov = inside ? 72 : 45; c.minDistance = 0.05; c.maxPolarAngle = inside ? Math.PI : Math.PI / 2;
      if (inside) { const poly = rooms[0].poly, m = [(x0 + x1) / 2, (y0 + y1) / 2], fix = Object.values(rooms[0].spots).filter(Boolean).map((q) => q.at), look = fix.length ? [fix.reduce((n, q) => n + q[0], 0) / fix.length, fix.reduce((n, q) => n + q[1], 0) / fix.length] : m, far = poly.reduce((p, q) => (Math.hypot(q[0] - look[0], q[1] - look[1]) > Math.hypot(p[0] - look[0], p[1] - look[1]) + 1 ? q : p)), at = [far[0] + (m[0] - far[0]) * 0.14, far[1] + (m[1] - far[1]) * 0.14]; cam.position.copy(V(at[0], at[1], 1600)); c.target.copy(V((m[0] + look[0]) / 2, (m[1] + look[1]) / 2, 1100)); c.maxDistance = big * M * 0.8; }
      else { cam.position.copy(V((x0 + x1) / 2 + big * 0.45, (y0 + y1) / 2 - big * 1.05, big * 1.05 + 900)); c.target.copy(mid); c.maxDistance = big * M * 5; }
      cam.updateProjectionMatrix(); c.update();
    }
    paint();
  }
  let down = null; const ray = new THREE.Raycaster();
  r.domElement.addEventListener("pointerdown", (e) => { down = [e.clientX, e.clientY]; });
  r.domElement.addEventListener("pointerup", (e) => { if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 5) return; const q = r.domElement.getBoundingClientRect(); ray.setFromCamera(new THREE.Vector2(((e.clientX - q.left) / q.width) * 2 - 1, 1 - ((e.clientY - q.top) / q.height) * 2), cam); const hit = ray.intersectObjects(floors)[0]; if (hit) onpick(hit.object.userData.room); });
  const fit = () => { const w = box.clientWidth, h = box.clientHeight; if (w && h) { r.setPixelRatio(Math.min(devicePixelRatio, 2)); r.setSize(w, h); cam.aspect = w / h; cam.updateProjectionMatrix(); paint(); } };
  box.replaceChildren(r.domElement); r.domElement.setAttribute("role", "img"); r.domElement.setAttribute("aria-label", "3D view of the room with the chosen products");
  let seen = false; const ro = new ResizeObserver(() => { if (!box.isConnected) { if (seen) { ro.disconnect(); drop(); cache.forEach((t) => t.dispose()); c.dispose(); r.dispose(); r.forceContextLoss(); } } else { seen = true; fit(); } }); ro.observe(box);
  return { show };
}
