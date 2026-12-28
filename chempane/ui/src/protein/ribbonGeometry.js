// Bandgeometrie für das gehostete Panel: Port von chempane/protein_cartoon.py (build_tube).
// Ein Segment ist ein Catmull-Rom-Spline; jede Stützstelle trägt einen Superellipsen-
// Querschnitt (Breite, Dicke, Exponent). Maße in Å, Begründungen stehen in der Python-Datei.
// Änderungen an der Form immer in beiden Dateien (tests: ribbonGeometry.test.mjs).

const LOOP = [0.6, 0.6, 2];
const DIMS = { H: [2.4, 0.5, 5], E: [2, 0.5, 8], C: LOOP };
const ARROW_WIDTH = 3.2;

const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const mul = (a, s) => [a[0] * s, a[1] * s, a[2] * s];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const len = (a) => Math.sqrt(dot(a, a));
const unit = (a) => mul(a, 1 / Math.max(len(a), 1e-9));
const ortho = (v, t) => unit(sub(v, mul(t, dot(v, t))));

function runs(ss) {
  const out = [];
  for (let i = 0, j; i < ss.length; i = j) {
    j = i;
    while (j < ss.length && ss[j] === ss[i]) j++;
    out.push([ss[i], i, j - 1]);
  }
  return out;
}

/** Zu kurze Helix- und Strangstücke werden Schleife. */
export function effectiveSs(ss) {
  return runs(ss).map(([code, a, b]) => {
    const n = b - a + 1;
    return ((code === "H" && n >= 4) || (code === "E" && n >= 3) ? code : "C").repeat(n);
  }).join("");
}

function controlPoints(ca, eff) {
  const pts = ca.map((p) => [...p]);
  for (const [code, a, b] of runs(eff)) {
    if (code !== "E") continue;
    for (let pass = 0; pass < 2; pass++) {
      const old = pts.map((p) => [...p]);
      for (let i = a + 1; i < b; i++) pts[i] = add(add(mul(old[i - 1], 0.25), mul(old[i], 0.5)), mul(old[i + 1], 0.25));
    }
  }
  return pts;
}

const tangentsOf = (pts) => pts.map((_, i) => unit(sub(pts[Math.min(i + 1, pts.length - 1)], pts[Math.max(i - 1, 0)])));

function perpendicular(t) {
  return unit(cross(t, Math.abs(t[2]) < 0.9 ? [0, 0, 1] : [1, 0, 0]));
}

// Breitenrichtung je Rest: Cα→O senkrecht zur Tangente, Vorzeichen ohne Umklappen
function sideVectors(ca, o, pts, eff) {
  const n = ca.length;
  const tan = tangentsOf(pts);
  let sides = ca.map((p, i) => {
    if (!o[i]) return null;
    const raw = sub(o[i], p);
    const v = sub(raw, mul(tan[i], dot(raw, tan[i])));
    return len(v) > 0.3 ? unit(v) : null;
  });
  const known = sides.flatMap((s, i) => (s ? [i] : []));
  if (!known.length) {
    sides = pts.map((p, i) => {
      if (i > 0 && i < n - 1) {
        const k = sub(add(pts[i - 1], pts[i + 1]), mul(p, 2));
        const v = sub(k, mul(tan[i], dot(k, tan[i])));
        if (len(v) > 1e-3) return unit(v);
      }
      return perpendicular(tan[i]);
    });
  } else {
    for (let k = 1; k < known.length; k++) {
      if (dot(sides[known[k]], sides[known[k - 1]]) < 0) sides[known[k]] = mul(sides[known[k]], -1);
    }
    const given = sides.slice();
    let before = null;
    let next = 0;
    sides = given.map((s, i) => {
      if (s) { before = s; return s; }
      while (next < known.length && known[next] < i) next++;
      const after = next < known.length ? given[known[next]] : null;
      const v = before && after ? add(before, after) : before || after;
      return len(v) < 1e-6 ? before : v;
    });
  }
  sides = sides.map((s, i) => ortho(s, tan[i]));
  for (const [code, a, b] of runs(eff)) {
    if (code !== "E") continue;
    const old = sides.slice();
    for (let i = a + 1; i < b; i++) sides[i] = add(add(old[i - 1], mul(old[i], 2)), old[i + 1]);
    sides[a] = add(mul(old[a], 2), old[a + 1]);
    sides[b] = add(old[b - 1], mul(old[b], 2));
    for (let i = a; i <= b; i++) sides[i] = ortho(sides[i], tan[i]);
  }
  for (let i = 1; i < n; i++) if (dot(sides[i], sides[i - 1]) < 0) sides[i] = mul(sides[i], -1);
  return sides;
}

// Runde Röhrenstücke: Paralleltransport, der Restwinkel zum nächsten Band verteilt sich gleichmäßig
function untwist(sides, tan, dims) {
  const round = dims.map((d) => d[2] === 2 && d[0] === d[1]);
  for (let m = 0; m < sides.length; m++) {
    if (!round[m]) continue;
    const a = m;
    while (m < sides.length && round[m]) m++;
    const fresh = [a > 0 ? ortho(sides[a - 1], tan[a]) : sides[a]];
    for (let i = a + 1; i < m; i++) fresh.push(ortho(fresh[fresh.length - 1], tan[i]));
    if (m < sides.length) {
      const got = ortho(fresh[fresh.length - 1], tan[m]);
      const phi = Math.atan2(dot(cross(got, sides[m]), tan[m]), dot(got, sides[m]));
      fresh.forEach((v, i) => {
        const angle = (phi * (i + 1)) / (fresh.length + 1);
        fresh[i] = add(mul(v, Math.cos(angle)), mul(cross(tan[a + i], v), Math.sin(angle)));
      });
    }
    fresh.forEach((v, i) => { sides[a + i] = v; });
  }
}

/** Erst ab zwei Resten entsteht ein Band; ein einzelnes Cα bleibt unsichtbar. */
export const drawable = (seg) => seg.ca.length > 1;

/** Querschnittsfolge eines Segments mit mindestens zwei Resten. */
export function buildTube(ca, o, ss, steps = 6) {
  const n = ca.length;
  const eff = effectiveSs(ss.padEnd(n, "C").slice(0, n));
  const pts = controlPoints(ca, eff);
  const res = sideVectors(ca, o, pts, eff);
  const ext = [sub(mul(pts[0], 2), pts[1]), ...pts, sub(mul(pts[n - 1], 2), pts[n - 2])];
  const strandEnd = (i) => eff[i] === "E" && eff[i + 1] !== "E";
  const centers = [], tangents = [], sides = [], dims = [], residue = [];
  const push = (i, t, dim, color) => {
    const [p0, p1, p2, p3] = ext.slice(i, i + 4);
    const c = [0, 0, 0], d = [0, 0, 0];
    for (let k = 0; k < 3; k++) {
      const q1 = p2[k] - p0[k], q2 = 2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k], q3 = 3 * p1[k] - p0[k] - 3 * p2[k] + p3[k];
      c[k] = 0.5 * (2 * p1[k] + q1 * t + q2 * t * t + q3 * t * t * t);
      d[k] = 0.5 * (q1 + 2 * q2 * t + 3 * q3 * t * t);
    }
    const tangent = unit(d);
    let side = ortho(add(mul(res[i], 1 - t), mul(res[Math.min(i + 1, n - 1)], t)), tangent);
    if (sides.length && dot(side, sides[sides.length - 1]) < 0) side = mul(side, -1);
    centers.push(c); tangents.push(tangent); sides.push(side); dims.push(dim); residue.push(color);
  };
  for (let i = 0; i < n - 1; i++) {
    const arrow = eff[i] === "E" && strandEnd(i + 1);
    const from = strandEnd(i) ? LOOP : DIMS[eff[i]];
    const to = DIMS[eff[i + 1]];
    for (let k = 0; k < steps + (i === n - 2 ? 1 : 0); k++) {
      const t = k / steps;
      if (arrow) {
        if (k === 0) push(i, 0, DIMS.E, i); // Schulter: Schaft und Pfeil am selben Ort
        push(i, t, [ARROW_WIDTH, DIMS.E[1], DIMS.E[2]].map((v, j) => v * (1 - t) + LOOP[j] * t), t < 1 ? i : i + 1);
      } else {
        const s = t * t * (3 - 2 * t);
        const turn = from === LOOP && to !== LOOP ? 0.15 : to === LOOP && from !== LOOP ? 0.85 : 0.5;
        push(i, t, from.map((v, j) => v * (1 - s) + to[j] * s), (strandEnd(i) && t > 0) || s >= turn ? i + 1 : i);
      }
    }
  }
  untwist(sides, tangents, dims);
  return { centers, tangents, sides, dims, residue };
}

/**
 * Dreiecksnetz aller Segmente: positions/normals (Float32), index (Uint32) und
 * `owner` = je Ecke [Segment, Rest], damit Farben ohne neues Netz wechseln.
 */
export function buildMesh(segs, { trace = false, steps = 6, around = 16 } = {}) {
  const pos = [], nor = [], idx = [], owner = [];
  const vertex = (p, n, s, r) => { pos.push(p[0], p[1], p[2]); nor.push(n[0], n[1], n[2]); owner.push(s, r); };
  segs.forEach((seg, s) => {
    if (!drawable(seg)) return;
    const tube = buildTube(seg.ca, seg.o, trace ? "" : seg.ss, steps);
    const rings = tube.centers.map((c, m) => {
      const side = tube.sides[m], bin = cross(tube.tangents[m], side);
      const [w, h, e] = tube.dims[m];
      return Array.from({ length: around }, (_, k) => {
        const a = (2 * Math.PI * (k + 0.5)) / around, cos = Math.cos(a), sin = Math.sin(a);
        const x = Math.sign(cos) * Math.abs(cos) ** (2 / e), y = Math.sign(sin) * Math.abs(sin) ** (2 / e);
        return {
          p: add(c, add(mul(side, (x * w) / 2), mul(bin, (y * h) / 2))),
          n: unit(add(mul(side, (Math.sign(x) * Math.abs(x) ** (e - 1)) / w), mul(bin, (Math.sign(y) * Math.abs(y) ** (e - 1)) / h))),
        };
      });
    });
    const disc = (m, dir) => {
      const base = pos.length / 3, normal = mul(tube.tangents[m], dir);
      vertex(tube.centers[m], normal, s, tube.residue[m]);
      for (const { p } of rings[m]) vertex(p, normal, s, tube.residue[m]);
      for (let k = 0; k < around; k++) {
        const a = base + 1 + k, b = base + 1 + ((k + 1) % around);
        if (dir > 0) idx.push(base, a, b); else idx.push(base, b, a);
      }
    };
    disc(0, -1);
    let previous = -1;
    rings.forEach((ring, m) => {
      const shoulder = m > 0 && len(sub(tube.centers[m], tube.centers[m - 1])) < 1e-6;
      if (shoulder) disc(m, -1);
      const base = pos.length / 3;
      for (const { p, n } of ring) vertex(p, n, s, tube.residue[m]);
      if (previous >= 0 && !shoulder) {
        for (let k = 0; k < around; k++) {
          const k2 = (k + 1) % around;
          idx.push(previous + k, previous + k2, base + k2, previous + k, base + k2, base + k);
        }
      }
      previous = base;
    });
    disc(rings.length - 1, 1);
  });
  return { positions: new Float32Array(pos), normals: new Float32Array(nor), index: new Uint32Array(idx), owner };
}
