// Drehungen der Bänderansicht, 3×3 zeilenweise, rechtshändig: x rechts, y oben, z zum Betrachter.
// Positive Drehung um y schiebt die Vorderseite nach rechts, um x nach unten, um z gegen den Uhrzeiger.
export const IDENTITY = [1, 0, 0, 0, 1, 0, 0, 0, 1];

export const times = (a, b) => a.map((_, i) => {
  const r = Math.floor(i / 3) * 3, c = i % 3;
  return a[r] * b[c] + a[r + 1] * b[c + 3] + a[r + 2] * b[c + 6];
});
export const apply = (m, p) => [0, 3, 6].map((r) => m[r] * p[0] + m[r + 1] * p[1] + m[r + 2] * p[2]);
const transpose = (m) => [m[0], m[3], m[6], m[1], m[4], m[7], m[2], m[5], m[8]];

/** Drehung um eine Einheitsachse (Rodrigues). */
export function about([x, y, z], angle) {
  const c = Math.cos(angle), s = Math.sin(angle), k = 1 - c;
  return [
    c + x * x * k, x * y * k - z * s, x * z * k + y * s,
    y * x * k + z * s, c + y * y * k, y * z * k - x * s,
    z * x * k - y * s, z * y * k + x * s, c + z * z * k,
  ];
}
export const AXES = { x: [1, 0, 0], y: [0, 1, 0], z: [0, 0, 1] };

/** Zwischenlage auf dem kürzesten Weg von `a` nach `b`, t in [0, 1]. */
export function between(a, b, t) {
  if (t >= 1) return b;
  const d = times(b, transpose(a));
  const angle = Math.acos(Math.max(-1, Math.min(1, (d[0] + d[4] + d[8] - 1) / 2)));
  if (angle < 1e-6) return a;
  let axis = [d[7] - d[5], d[2] - d[6], d[3] - d[1]];
  let size = Math.hypot(...axis);
  if (size < 1e-4) {
    // Halbe Drehung: der schiefe Anteil verschwindet, die Achse steht in d + 1
    const cols = [0, 1, 2].map((c) => [d[c] + (c === 0), d[c + 3] + (c === 1), d[c + 6] + (c === 2)]);
    axis = cols.reduce((best, v) => (Math.hypot(...v) > Math.hypot(...best) ? v : best));
    size = Math.hypot(...axis);
  }
  return times(about(axis.map((v) => v / size), angle * t), a);
}

/** Blickwinkel gegen die Ausgangslage in ganzen Grad: erst yaw (y), dann pitch (x), dann roll (z). */
export function angles(m) {
  const deg = (v) => Math.round((v * 180) / Math.PI) || 0;
  const pitch = Math.asin(Math.max(-1, Math.min(1, m[7])));
  if (Math.abs(m[7]) > 0.9999) return { yaw: 0, pitch: deg(pitch), roll: deg(Math.atan2(m[3], m[0])) };
  return { yaw: deg(Math.atan2(-m[6], m[8])), pitch: deg(pitch), roll: deg(Math.atan2(-m[1], m[4])) };
}
