// Flecken der DC-Platte (W22): Liste für die Knöpfe, Ableitung für die Statuszeile, Ort im Bild.
// Die Flecken tragen im SVG keine Kennung (matplotlib nummeriert nur patch_5, patch_6, …). Ihr Ort gilt deshalb
// nur, wenn Anzahl, Bahn und Rf-Wert jedes Flecks zu den Achsen des Bildes passen; sonst null, und die Auswahl
// bleibt in der Knopfzeile. Sicher würde es mit einer Kennung je Fleck (tlc.py: set_gid).
import { NS, SVG_FONT } from "./svgNames.js";

export const TLC_LAYER = "chempane-selection-layer";

/** Rf ist ein Verhältnis und steht im Protokoll immer zweistellig. */
export const fmtRf = (rf) => (typeof rf === "number" ? rf.toFixed(2) : String(rf ?? ""));
export const same = (a, b) => String(a ?? "").trim().toLowerCase() === String(b ?? "").trim().toLowerCase();

export function listSpots(lanes) {
  return (lanes || []).flatMap((lane, l) => (lane.spots || []).map((s, i) => ({
    id: `${l}:${i}`, lane: lane.name, laneIndex: l, rf: s.rf, label: String(s.label || "").trim(), color: String(s.color || "") })));
}

export function tlcStatus(spots) {
  if (!spots.length) return "";
  if (spots.length === 1) {
    const [s] = spots;
    return [s.lane, `Rf ${fmtRf(s.rf)}`, s.label && !same(s.label, s.lane) && s.label].filter(Boolean).join(" · ");
  }
  const values = spots.map((s) => Number(s.rf));
  if (spots.length > 2) return `${spots.length} spots selected · Rf ${fmtRf(Math.min(...values))}–${fmtRf(Math.max(...values))}`;
  const [a, b] = [...spots].sort((p, q) => p.laneIndex - q.laneIndex);
  return `ΔRf ${fmtRf(Math.abs(values[0] - values[1]))} · `
    + (a.laneIndex === b.laneIndex ? `same lane (${a.lane})` : `different lanes (${a.lane}, ${b.lane})`);
}

const num = (el, name) => (el ? Number(el.getAttribute(name)) : NaN);

function boxOf(path) {
  const v = (path.getAttribute("d") || "").match(/-?\d+(?:\.\d+)?(?:e-?\d+)?/g)?.map(Number) || [];
  const xs = v.filter((_, i) => i % 2 === 0), ys = v.filter((_, i) => i % 2 === 1);
  if (!xs.length || xs.length !== ys.length) return null;
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  return { cx: (x0 + x1) / 2, cy: (y0 + y1) / 2, rx: (x1 - x0) / 2, ry: (y1 - y0) / 2 };
}

/** Ort jedes Flecks in SVG-Koordinaten, in der Reihenfolge von listSpots; null = Zuordnung nicht sicher. */
export function locateSpots(svgEl, lanes) {
  const spots = listSpots(lanes);
  if (!svgEl || !spots.length) return null;
  const laneX = lanes.map((_, i) => num(svgEl.querySelector(`[id="xtick_${i + 1}"] text`), "x"));
  const ticks = [...svgEl.querySelectorAll('g[id^="ytick_"]')]
    .map((g) => ({ rf: Number(g.querySelector("text")?.textContent), y: num(g.querySelector("use"), "y") }));
  const zero = ticks.find((t) => t.rf === 0), one = ticks.find((t) => t.rf === 1);
  if (!zero || !one || ![zero.y, one.y, ...laneX].every(Number.isFinite)) return null;
  // Nur Platte und Flecken sind beschnitten; die Platte kommt zuerst
  const boxes = [...svgEl.querySelectorAll('g[id^="patch_"] > path[clip-path]')].slice(1).map(boxOf);
  const fits = boxes.length === spots.length && boxes.every((b, i) => b
    && Math.abs(b.cx - laneX[spots[i].laneIndex]) < 1
    && Math.abs(b.cy - (zero.y + Number(spots[i].rf) * (one.y - zero.y))) < 1);
  return fits ? boxes : null;
}

/** Ringe um die gewählten Flecken; `preview` gestrichelt. Die Datei und der Export bleiben ohne Ringe. */
export function drawRings(svgEl, places, { picked = [], preview = -1, color, delta = "", note = "" }) {
  if (!svgEl) return;
  svgEl.querySelector(`[id="${TLC_LAYER}"]`)?.remove();
  if (!places) return;
  const doc = svgEl.ownerDocument, layer = doc.createElementNS(NS, "g");
  layer.setAttribute("id", TLC_LAYER);
  layer.setAttribute("pointer-events", "none");
  places.forEach((p, i) => {
    const on = picked.includes(i);
    if (!on && preview !== i) return;
    const ring = doc.createElementNS(NS, "ellipse");
    const attrs = { cx: p.cx, cy: p.cy, rx: p.rx + 2.5, ry: p.ry + 3.5, fill: "none", stroke: color, "stroke-width": on ? 2.5 : 1.5,
      ...(on ? { "data-spot": i } : { "stroke-dasharray": "4 3" }) };
    for (const [k, v] of Object.entries(attrs)) ring.setAttribute(k, String(v));
    layer.appendChild(ring);
  });
  if (delta && picked.length === 2) measure(svgEl, layer, picked.map((i) => places[i]), [note, delta].filter(Boolean).join(" · "), color);
  else if (note && picked.length) {
    const p = places[picked[0]];
    write(layer, { x: p.cx, y: p.cy + p.ry + 17, "text-anchor": "middle" }, note, color);
  }
  if (layer.childNodes.length) svgEl.appendChild(layer);
}

// Zwei Flecken: senkrechte Maßlinie mit „ΔRf 0.35“, zwischen den Bahnen oder hochkant links neben derselben Bahn
function measure(svgEl, layer, [a, b], text, color) {
  // Rechts neben jedem Fleck steht sein Rf-Wert (8 px, je Zeichen gut 5): Die Hilfslinie beginnt dahinter
  const values = [...svgEl.querySelectorAll("text")].filter((t) => /^[01]\.\d\d$/.test(t.textContent.trim()));
  const after = (p, edge) => {
    const t = values.find((v) => Math.abs(num(v, "y") - p.cy) < 6 && num(v, "x") >= p.cx + p.rx && num(v, "x") < edge + 6);
    return t ? num(t, "x") + 22 : edge;
  };
  const doc = layer.ownerDocument;
  const add = (tag, attrs) => {
    const el = doc.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
    return layer.appendChild(el);
  };
  const lane = Math.abs(a.cx - b.cx) < 1;
  const x = lane ? a.cx - a.rx - 12 : (a.cx + b.cx) / 2;
  const line = { stroke: color, "stroke-width": 1.2 };
  for (const p of [a, b]) {
    const from = lane || p.cx > x ? p.cx - p.rx - 3 : after(p, p.cx + p.rx + 3);
    if ((x - from) * (x - p.cx) > 0) add("line", { x1: from, y1: p.cy, x2: x, y2: p.cy, ...line, "stroke-dasharray": "3 3" });
  }
  add("line", { x1: x, y1: a.cy, x2: x, y2: b.cy, ...line });
  const mid = (a.cy + b.cy) / 2, height = Number((svgEl.getAttribute("viewBox") || "").split(/[\s,]+/)[3]) || Infinity;
  // Hochkant zählt die Textlänge nach oben und unten (6,6 je Zeichen, großzügig): Eine lange eigene Beschriftung rückt ins Bild
  const half = Math.min(text.length * 3.3, height / 2), y = lane ? Math.min(Math.max(mid, half), height - half) : mid;
  // Links neben einer Bahn ist nur ein schmaler Streifen frei: waagerecht liefe die Schrift über Plattenrand und Achse
  write(layer, lane ? { x: x - 5, y, "text-anchor": "middle", transform: `rotate(-90 ${x - 5} ${y})` }
    : { x: x - 5, y: y + 4, "text-anchor": "end" }, text, color);
}

// Schrift auf der hellen Platte, in beiden Themen gleich
function write(layer, attrs, text, color) {
  const el = layer.ownerDocument.createElementNS(NS, "text");
  const all = { ...attrs, "font-size": 11, "font-weight": 600, "font-family": SVG_FONT,
    style: `fill: ${color}; stroke: #fbfaf6; stroke-width: 3; paint-order: stroke` };
  for (const [k, v] of Object.entries(all)) el.setAttribute(k, String(v));
  el.textContent = text;
  layer.appendChild(el);
}

/** Welcher Fleck liegt an diesem Punkt? Etwas Rand, denn die Flecken sind flach. */
export function spotAt(places, { x, y }) {
  if (!places) return -1;
  let best = -1, least = 1;
  places.forEach((p, i) => {
    const d = Math.hypot((x - p.cx) / (p.rx + 5), (y - p.cy) / (p.ry + 7));
    if (d <= least) { least = d; best = i; }
  });
  return best;
}
