// The parts of a piece of furniture as boxes, so its front shows in 2D and 3D. `front` is where it faces: 0 is the top of the plan, turning anticlockwise.
export function parts(f) {
  const side = f.front === 90 || f.front === 270, [x0, y0, x1, y1] = f.rect, w = side ? y1 - y0 : x1 - x0, d = side ? x1 - x0 : y1 - y0, H = f.height || 800;
  const [c, s] = { 0: [1, 0], 90: [0, 1], 180: [-1, 0], 270: [0, -1] }[f.front || 0];
  const at = (x, y) => { x = (f.flip ? w - x : x) - w / 2; y -= d / 2; return [(x0 + x1) / 2 + x * c - y * s, (y0 + y1) / 2 + x * s + y * c]; };
  const box = (a, b, e, g, z0, z1, tone = 0) => { const p = at(a, b), q = at(e, g); return { rect: [Math.min(p[0], q[0]), Math.min(p[1], q[1]), Math.max(p[0], q[0]), Math.max(p[1], q[1])], z0, z1, tone }; };
  const n = /^Bed\b/.test(f.name) ? "Double bed" : f.name, whole = (z = H) => box(0, 0, w, d, 0, z);
  if (n === "L-shaped sofa") { const k = Math.min(850, d * 0.5, w * 0.5); return [box(0, 0, w, k, 0, 420), box(0, k, k, d, 0, 420), box(0, 0, w, 200, 420, H, 1), box(0, 200, 200, d, 420, H, 1)]; }
  if (/sofa|armchair/i.test(n)) return [whole(420), box(0, 0, w, Math.min(200, d / 3), 420, H, 1), box(0, 0, 130, d, 420, 600, 1), box(w - 130, 0, w, d, 420, 600, 1)];
  if (/bed$/i.test(n)) { const two = w > 1300, gap = 90, k = two ? (w - 3 * gap) / 2 : w - 2 * gap, up = n === "Bunk bed"; return [whole(H > 700 && !up ? 500 : up ? 450 : H), ...(up ? [box(0, 0, w, d, 1250, 1450)] : []), box(0, 0, w, 60, 0, up ? H : H + 450, 1), box(gap, 110, gap + k, 480, H > 700 ? (up ? 1450 : 500) : H, (H > 700 ? (up ? 1450 : 500) : H) + 90, 2), ...(two ? [box(w - gap - k, 110, w - gap, 480, H, H + 90, 2)] : [])]; }
  if (n === "WC") return [box(0, 0, w, Math.min(200, d * 0.3), 0, Math.max(H, 750), 1), box(w * 0.08, d * 0.3, w * 0.92, d, 0, 420)];
  if (n === "Wash basin") return [whole(), box(w * 0.15, d * 0.3, w * 0.85, d * 0.88, H, H + 6, 2), box(w * 0.45, d * 0.08, w * 0.55, d * 0.24, H, H + 160, 1)];
  if (n === "Bathtub") return [whole(), box(70, 70, w - 70, d - 70, H, H + 6, 2), box(w - 150, d / 2 - 30, w - 90, d / 2 + 30, H, H + 160, 1)];
  if (n === "Shower") return [whole(), box(w / 2 - 60, 0, w / 2 + 60, 80, H, H + 30, 1)];
  if (n === "Dressing table") return [whole(750), box(w * 0.1, 0, w * 0.9, 40, 750, H, 2)];
  if (n === "Desk") return [whole(), box(w * 0.3, 40, w * 0.7, 90, H, H + 350, 1)];
  if (n === "TV unit") return [whole(), box(w * 0.1, 60, w * 0.9, 100, H, H + 650, 1)];
  if (/Dining|Coffee|Lift|island/.test(n)) return [whole()];
  return [whole(), box(w * 0.08, d - 25, w * 0.92, d + 15, H * 0.12, H * 0.9, 1)]; // cupboards and machines: a door on the front
}
