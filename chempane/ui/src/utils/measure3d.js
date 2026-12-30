// Auswahl im 3D-Molekül (W24): zwei Atome ergeben den Abstand, drei den Winkel am mittleren, vier den
// Torsionswinkel, immer in der Reihenfolge des Antippens. Gerechnet wird mit den Koordinaten des Payloads, nie mit
// der gedrehten Ansicht. Es sind Werte eines berechneten Konformers; jeder Text sagt das.
// Gezählt wird ab 1 in der Reihenfolge der Atomliste, wie im Molekül-Panel (atomInfo.js).
import { elementName } from "./atomInfo.js";
import { toggled } from "./selection.js";

export const COMPUTED = "in this computed conformer";
const KINDS = { 2: "distance", 3: "angle", 4: "torsion angle" };

const minus = (a, b) => [a.x - b.x, a.y - b.y, a.z - b.z];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const degrees = (rad) => (rad * 180) / Math.PI;

export const pickAtom = (ids, id) => (ids.length === 4 && !ids.includes(id) ? [id] : toggled(ids, id));

export const atomLabel = (data, i) => `${data.atoms[i].symbol}${i + 1}`;
const near = (data, i) => (data.bonds || []).flatMap((b) => (b.a === i ? [b.b] : b.b === i ? [b.a] : [])).filter((n) => data.atoms[n]);

/** „CH3“ für ein Schweratom mit seinen Wasserstoffen, sonst leer. */
function withH(data, i) {
  const { symbol } = data.atoms[i];
  const h = symbol === "H" ? 0 : near(data, i).filter((n) => data.atoms[n].symbol === "H").length;
  return h ? `${symbol}H${h > 1 ? h : ""}` : "";
}

/** Für den Satz: „C1 (CH3)“, „H4 (on C1)“. Erkennbar auch ohne die Nummern des Panels. */
export function atomText(data, i) {
  const on = data.atoms[i].symbol === "H" ? near(data, i).map((n) => atomLabel(data, n)).join(", ") : "";
  const more = on ? `on ${on}` : withH(data, i);
  return `${atomLabel(data, i)}${more ? ` (${more})` : ""}`;
}

export function atomStatus(data, i) {
  const h = withH(data, i), others = near(data, i).map((n) => atomLabel(data, n)).join(", ");
  return `${atomLabel(data, i)} · ${elementName(data.atoms[i].symbol)}${h ? ` (${h})` : ""}${others ? `, bonded to ${others}` : ""}`;
}

/** Torsionswinkel nach IUPAC: von vorn gesehen im Uhrzeigersinn positiv. null, wenn drei Atome auf einer Linie liegen. */
function torsion([a, b, c, d]) {
  const u = minus(b, a), v = minus(c, b), w = minus(d, c);
  const m = cross(u, v), n = cross(v, w), len = Math.sqrt(dot(v, v));
  // Sinus unter 0,035 (2°): Die Ebene ist dann nicht mehr bestimmt
  if (Math.sqrt(dot(m, m)) < 0.035 * Math.sqrt(dot(u, u)) * len || Math.sqrt(dot(n, n)) < 0.035 * Math.sqrt(dot(w, w)) * len) return null;
  return degrees(Math.atan2(len * dot(u, n), dot(m, n)));
}

/** Hängen alle gewählten Atome zusammen? Getrennte Teilchen (Salz, Lösungsmittel) legt der Server ohne Lage zueinander ab. */
function connected(bonds, ids) {
  const seen = new Set([ids[0]]);
  for (let size = 0; size < seen.size;) {
    size = seen.size;
    for (const { a, b } of bonds) if (seen.has(a) || seen.has(b)) seen.add(a).add(b);
  }
  return ids.every((i) => seen.has(i));
}

/** Zwei bis vier Atome → { kind, value: "1.53 Å", names, bonded, status }; sonst null. */
export function measure(atoms, ids, data = { atoms }) {
  const p = ids.map((i) => atoms?.[i]);
  if (!KINDS[p.length] || p.some((a) => ![a?.x, a?.y, a?.z].every(Number.isFinite))) return null;
  let value = "", why = "three of the atoms lie on one line";
  if (data.bonds && !connected(data.bonds, ids)) why = "the atoms belong to separate particles without a fixed position to each other";
  else if (p.length === 2) value = `${Math.hypot(...minus(p[0], p[1])).toFixed(2)} Å`;
  else {
    const u = minus(p[0], p[1]), v = minus(p[2], p[1]);
    const deg = p.length === 4 ? torsion(p) : degrees(Math.atan2(Math.hypot(...cross(u, v)), dot(u, v)));
    if (deg !== null) value = `${deg.toFixed(1).replace(/^-(0\.0|180\.0)$/, "$1").replace("-", "−")}°`;
  }
  const names = ids.map((i) => atomLabel(data, i)).join("–"), kind = KINDS[p.length];
  const bonded = ids.slice(1).every((id, k) => near(data, id).includes(ids[k]));
  return { kind, value, names, bonded, why, status: value
    ? `${names} · ${kind} ${value} ${COMPUTED}${!data.bonds ? "" : p.length === 2 ? ` · ${bonded ? "bonded" : "not bonded"}` : bonded ? "" : " · not along bonds"}`
    : `${names} · ${kind} not defined, ${why}` };
}
