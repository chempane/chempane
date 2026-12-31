// Benannte Punkte im Diagramm (W23): Das SVG trägt sie in <desc id="chempane-points">
// (chempane/plot_points.py beschreibt das Format). Hier steht, was sich ohne Layout prüfen lässt:
// lesen, treffen, Differenz und Spanne. Fehlt der Block oder ist er kaputt, gibt es keine Punkte.

import { NS, SVG_FONT } from "./svgNames.js";

export const POINTS_ID = "chempane-points";
export const POINTS_LAYER = "chempane-points-layer";
const MAX_POINTS = 200;

const finite = (v) => typeof v === "number" && Number.isFinite(v);
const pair = (v) => Array.isArray(v) && v.length === 2 && v.every(finite);
const axisOf = (a) => ({ name: String(a?.name ?? ""), unit: String(a?.unit ?? "") });

/** Liest den Block aus dem SVG-Text; null, wenn er fehlt, neuer ist als diese Fassung oder nicht stimmt. */
export function parsePoints(svg) {
  const raw = new RegExp(`<desc id="${POINTS_ID}">([^<]*)</desc>`).exec(svg || "")?.[1];
  if (!raw) return null;
  try {
    // Der Server maskiert genau diese drei Zeichen; &amp; zuletzt, sonst würde aus „&amp;lt;“ ein „<“
    const data = JSON.parse(raw.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&"));
    const { points } = data;
    if (data.v !== 1 || !Array.isArray(points) || !points.length || points.length > MAX_POINTS) return null;
    const ok = points.every((p) => [p?.id, p?.label, p?.text].every((t) => typeof t === "string" && t)
      && pair(p.at) && (p.also === undefined || pair(p.also)));
    if (!ok || new Set(points.map((p) => p.id)).size !== points.length) return null;
    return { plot: String(data.plot ?? ""), x: axisOf(data.x), y: axisOf(data.y), schematic: data.schematic === true,
      // Strukturvergleich (comparison_points.py): die Namen beider Strukturen, und das Bild ist größer angelegt
      between: Array.isArray(data.between) && data.between.length === 2 ? data.between.map(String) : null, scale: data.scale > 0 ? data.scale : 1,
      delta: Array.isArray(data.delta) ? data.delta.filter((d) => d && typeof d.symbol === "string") : [], points };
  } catch {
    return null;
  }
}

/** Ein Unterschied liegt in beiden Zeichnungen. */
const spots = (p) => (p.also ? [p.at, p.also] : [p.at]);

/** Der nächste Punkt im Umkreis `reach` (SVG-Einheiten). `bars`: Der ganze Balken unter dem Punkt zählt mit (MS). */
export function pointAt(block, { x, y }, reach, bars = false) {
  let best = null, least = reach;
  for (const p of block?.points || []) {
    for (const [px, py] of spots(p)) {
      const d = Math.hypot(x - px, bars && y > py ? 0 : y - py);
      if (d <= least) { least = d; best = p; }
    }
  }
  return best;
}

const minus = (text) => text.replace(/-/g, "−");
const withUnit = (text, unit) => (unit ? `${text} ${unit}` : text);

/** Nachkommastellen einer angezeigten Zahl: 12.5 → 1, 1e-7 → 7. */
export function decimals(n) {
  const [, frac = "", exp = "0"] = /^-?\d+(?:\.(\d+))?(?:e([+-]?\d+))?$/.exec(String(n)) || [];
  return Math.min(12, Math.max(0, frac.length - Number(exp)));
}

/** Gültige Stellen wie Pythons `:.4g`, mit dem die Zahl im Bild steht: genau halbe Werte zur geraden Ziffer. */
export function general(value, sig) {
  if (value === 0) return "0";
  const [digits, exp] = Math.abs(value).toExponential(60).replace(".", "").split("e");
  let kept = BigInt(digits.slice(0, sig));
  const rest = digits.slice(sig), half = `5${"0".repeat(rest.length - 1)}`;
  if (rest > half || (rest === half && kept % 2n === 1n)) kept += 1n;
  const rounded = Number(`${kept}e${Number(exp) - sig + 1}`);
  const e = Math.floor(Math.log10(rounded) + 1e-12);
  const text = e < -4 || e >= sig
    ? rounded.toExponential(sig - 1).replace(/\.?0+e/, "e").replace(/e([+-])(\d)$/, "e$10$2")
    : String(Number(rounded.toFixed(Math.max(0, sig - 1 - e))));
  return minus(value < 0 ? `-${text}` : text);
}

/** Punkte in der Reihenfolge des Diagramms: nach x, ohne x-Wert (Energieprofil) nach dem Verlauf. Der katalysierte
 *  Weg steht im Block hinter dem ersten; die Produkte teilen sich beide und kommen deshalb zuletzt. */
export function inOrder(block, chosen) {
  const at = (p) => block.points.indexOf(p) + (p.kind === "products" ? block.points.length : 0);
  return [...chosen].sort((a, b) => (finite(a.x) && finite(b.x) ? a.x - b.x : 0) || at(a) - at(b));
}

/** Was aus genau zwei Punkten folgt: ["ΔV 25 mL", "ΔpH 1.63"]. Leer, wo es keine Werte gibt. */
export function differences(block, chosen) {
  if (chosen.length !== 2) return [];
  const [a, b] = inOrder(block, chosen);
  return block.delta.flatMap((d) => {
    if (typeof d.text === "string") return [`${d.symbol} = ${d.text}`];
    const from = a[d.of], to = b[d.of];
    if (!finite(from) || !finite(to)) return [];
    // Aus den angezeigten Zahlen und mit deren Stellen: Wer nachrechnet, kommt auf dasselbe
    const text = d.sig ? general(to - from, d.sig)
      : minus((to - from).toFixed(Math.max(d.digits ?? 0, decimals(from), decimals(to)))).replace(/^−(0(\.0+)?)$/, "$1");
    return [`${d.symbol} ${withUnit(text, block[d.of]?.unit)}`];
  });
}

/** Kleinster und größter Wert der Achse, auf der dieses Diagramm Punkte vergleicht. */
export function span(block, chosen) {
  const axis = block.delta.find((d) => d.of)?.of;
  const values = axis ? chosen.map((p) => p[axis]).filter(finite) : [];
  if (values.length < 2) return "";
  const [lo, hi] = [Math.min(...values), Math.max(...values)].map((v) => minus(String(v)));
  const { name, unit } = block[axis];
  return `${unit || !name ? "" : `${name} `}${withUnit(`${lo} to ${hi}`, unit)}`;
}

const tidy = (text) => text.replace(/\s+/g, " ").trim();
/** „EP 1 (25 mL · pH 8.72)“; ohne eigenen Namen nur die Position, in einer Vorlage ohne Zahlen nur der Name. */
export const pointText = (block, p) => (block.schematic || p.label === p.text ? tidy(p.label) : `${tidy(p.label)} (${tidy(p.text)})`);

/** Die Statuszeile zur Auswahl. */
export function pointsStatus(block, chosen) {
  if (!chosen.length) return "";
  if (chosen.length === 1) {
    const [p] = chosen;
    return p.label === p.text ? p.text : `${p.label} · ${p.text}`;
  }
  if (chosen.length > 2) return [`${chosen.length} ${block.between ? "differences" : "points"} selected`, span(block, chosen)].filter(Boolean).join(" · ");
  // Ein Vorzeichen braucht eine Richtung: „Reactants → TS1 · ΔE 85 kJ/mol“
  const names = inOrder(block, chosen).map((p) => p.label).join(block.schematic || block.delta.some((d) => d.of === "y") ? " → " : block.between ? "; " : ", ");
  return [names, ...differences(block, chosen), block.schematic && "schematic, no energy values"].filter(Boolean).join(" · ");
}

// --- Zeichnen ---------------------------------------------------------------------------------------

const boxOf = (x, y, anchor, text) => {
  const w = text.length * 6.6; // DejaVu Sans 11 px, großzügig geschätzt
  const x0 = anchor === "end" ? x - w : anchor === "middle" ? x - w / 2 : x;
  return { x0, x1: x0 + w, y0: y - 10, y1: y + 3 };
};
const overlap = (a, b) => a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;

/** Kästen der Schrift, die schon im Bild steht, in SVG-Einheiten (ohne Layout, etwa im Test: keine). */
function writtenBoxes(svgEl) {
  const inverse = svgEl.getScreenCTM?.()?.inverse?.();
  if (!inverse) return [];
  return [...svgEl.querySelectorAll("text")].map((t) => {
    const r = t.getBoundingClientRect();
    return { x0: r.left * inverse.a + inverse.e, x1: r.right * inverse.a + inverse.e,
      y0: r.top * inverse.d + inverse.f, y1: r.bottom * inverse.d + inverse.f };
  });
}

/** Punkte der gezeichneten Kurven, höchstens 4 Einheiten auseinander. Kurven sind lange Linienzüge ohne Bögen. */
function curvePoints(svgEl) {
  return [...svgEl.querySelectorAll("path")].map((p) => p.getAttribute("d") || "").filter((d) => !/[CQ]/.test(d) && d.split("L").length > 30)
    .flatMap((d) => {
      const v = d.match(/-?\d+(?:\.\d+)?/g).map(Number), out = [];
      for (let i = 2; i + 1 < v.length; i += 2) {
        const dx = v[i] - v[i - 2], dy = v[i + 1] - v[i - 1], n = Math.ceil(Math.hypot(dx, dy) / 4) || 1;
        for (let k = 0; k < n; k++) out.push([v[i - 2] + (dx * k) / n, v[i - 1] + (dy * k) / n]);
      }
      return out;
    });
}

/** Strukturen bestehen aus kurzen Strichen und Buchstaben als Pfad: alles abtasten, was gezeichnet ist (ohne Layout: nichts). */
function drawnPoints(svgEl, k) {
  return [...svgEl.querySelectorAll("path")].flatMap((p) => Array.from({ length: Math.ceil((p.getTotalLength?.() || 0) / 6) },
    (_, i) => { const { x, y } = p.getPointAtLength(6 * i); return [x / k, y / k]; }));
}

/**
 * Ringe mit Namen an den gewählten Punkten, `preview` gestrichelt, bei zweien eine Maßlinie, wo das Diagramm
 * genau eine Größe vergleicht. Nur in der Anzeige: Datei und Export bleiben, wie sie sind. Farben in d-selection.css.
 */
export function drawPoints(svgEl, block, { chosen = [], preview = null, note = "" }) {
  if (!svgEl) return;
  svgEl.querySelector(`[id="${POINTS_LAYER}"]`)?.remove();
  if (!block || (!chosen.length && !preview)) return;
  const doc = svgEl.ownerDocument, layer = doc.createElementNS(NS, "g");
  layer.setAttribute("id", POINTS_LAYER);
  layer.setAttribute("pointer-events", "none");
  const add = (tag, attrs, text) => {
    const el = doc.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
    if (text) el.textContent = text;
    return layer.appendChild(el);
  };
  // Ringe und Schrift sind für 720 Einheiten Breite bemessen; größere Bilder vergrößern die ganze Ebene
  // Im Vergleich ist der Ring weiter, sonst liest er sich um ein O wie ein fettes O
  const k = block.scale, own = (at) => at.map((v) => v / k), r = block.between ? 10 : 7;
  if (k !== 1) layer.setAttribute("transform", `scale(${k})`);
  const taken = writtenBoxes(svgEl).map((b) => ({ x0: b.x0 / k, x1: b.x1 / k, y0: b.y0 / k, y1: b.y1 / k })), curve = block.between ? drawnPoints(svgEl, k) : curvePoints(svgEl);
  const [, , width = Infinity, height = Infinity] = (svgEl.getAttribute("viewBox") || "").split(/[\s,]+/).map((v) => v / k);
  const write = (places, text, extra = {}, must = true) => {
    const fits = ([x, y, anchor]) => {
      const b = boxOf(x, y, anchor, text);
      return b.x0 >= 0 && b.x1 <= width && b.y0 >= 0 && b.y1 <= height && !taken.some((t) => overlap(b, t));
    };
    const free = places.filter(fits);
    const clear = ([x, y, anchor]) => {
      const b = boxOf(x, y, anchor, text);
      return !curve.some(([cx, cy]) => cx > b.x0 && cx < b.x1 && cy > b.y0 && cy < b.y1);
    };
    const place = free.find(clear) || (block.between && !must ? null : free[0] || places[0]);
    if (!place) return; // Struktur bleibt frei: Der Name steht im Knopf und in der Zeile
    const [x, y, anchor] = place;
    taken.push(boxOf(x, y, anchor, text));
    add("text", { x: x.toFixed(2), y: y.toFixed(2), "text-anchor": anchor, "font-size": 11, "font-weight": 600,
      "font-family": SVG_FONT, ...extra }, text);
  };
  for (const p of preview && !chosen.includes(preview) ? [...chosen, preview] : chosen) {
    for (const [cx, cy] of spots(p).map(own)) add("circle", { cx, cy, r, fill: "none", "stroke-width": 2,
      ...(chosen.includes(p) ? { "data-point": p.id } : { "stroke-dasharray": "3 3" }) });
  }
  const only = block.delta.length === 1 && block.delta[0].of;
  const delta = only ? differences(block, chosen)[0] : "";
  // Namen zeigen voneinander weg, ein einzelner zur Mitte: So gehört jeder sichtbar zu seinem Ring
  const mean = chosen.reduce((sum, p) => sum + p.at[0], 0) / k / (chosen.length || 1);
  const around = ([x, y]) => {
    const d = r + 4, side = (Math.abs(x - mean) < 1 ? x > width / 2 : x < mean) ? [[-d, "end"], [d, "start"]] : [[d, "start"], [-d, "end"]];
    return [...side.flatMap(([dx, a]) => [[x + dx, y - 9, a], [x + dx, y + 18, a]]),
      [x, y - 22, "middle"], [x, y + 30, "middle"], ...side.map(([dx, a]) => [x + 2 * dx, y - 34, a])];
  };
  chosen.forEach((p, i) => {
    const noted = note && !delta && i === chosen.length - 1;
    write(spots(p).map(own).flatMap(around), noted ? (chosen.length === 1 ? note : `${p.label} · ${note}`) : p.label, { "data-point-label": p.id }, noted);
  });
  if (delta) {
    const [[ax, ay], [bx, by]] = chosen.map((p) => p.at);
    // Senkrecht für Energien, waagerecht für Positionen; Hilfslinien von den Ringen zur Maßlinie
    const mx = (ax + bx) / 2, my = (ay + by) / 2, tall = only === "y";
    const line = (x1, y1, x2, y2, dash) => add("line", { x1, y1, x2, y2, "stroke-width": 1.2, ...(dash ? { "stroke-dasharray": "3 3" } : {}) });
    for (const [x, y] of [[ax, ay], [bx, by]]) {
      if (tall) line(x + 7 * Math.sign(mx - x), y, mx, y, true);
      else if (Math.abs(my - y) > 7) line(x, y + 7 * Math.sign(my - y), x, my, true);
    }
    if (tall) line(mx, ay, mx, by); else line(ax, my, bx, my);
    const text = [note, delta].filter(Boolean).join(" · ");
    // Enge Peaks (M und M+2): Mittig läge die Schrift auf beiden Strichen, also daneben
    const box = boxOf(0, 0, "start", text), gap = r + 4;
    const beside = Math.abs(ax - bx) < box.x1 ? [15, 33, 51].flatMap((dy) => [[Math.max(ax, bx) + gap, my + dy, "start"], [Math.min(ax, bx) - gap, my + dy, "end"]]) : [];
    write(tall ? [[mx + 6, my + 4, "start"], [mx - 6, my + 4, "end"], [mx + 6, my + 22, "start"], [mx + 6, my - 16, "start"]]
      : [...beside, [mx, my - 6, "middle"], [mx, my + 15, "middle"], [mx, my - 24, "middle"], [mx, my + 32, "middle"]], text, { "data-point-delta": "" });
  }
  svgEl.appendChild(layer);
}
