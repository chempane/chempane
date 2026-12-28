// Wertanzeige unter dem Zeiger (19.12.2026). Das Diagramm ist ein statisches SVG; seine
// Kurven trägt es als Zahlen mit, in <desc id="chempane-readout"> (chempane/plot_readout.py
// beschreibt das Format). Hier steht die Rechnung dazu, ohne DOM-Layout, damit sie sich
// prüfen lässt: Zeigerposition → x-Wert → y-Wert je Kurve → Position des Punkts.

export const READOUT_ID = "chempane-readout";
export const LAYER_ID = "chempane-readout-layer";
const SVG_NS = "http://www.w3.org/2000/svg";

/** Liest die Kurvendaten aus dem SVG-Element; null, wenn es keine trägt oder sie kaputt sind. */
export function parseReadout(svgEl) {
  const text = svgEl?.querySelector?.(`#${READOUT_ID}`)?.textContent;
  if (!text) return null;
  try {
    const data = JSON.parse(text);
    const ok = Array.isArray(data?.box) && data.box.length === 4 && data.x?.lim && data.y?.lim
      && Array.isArray(data.series) && data.series.length > 0;
    return ok ? data : null;
  } catch {
    return null;
  }
}

const scale = (axis) => (axis.log ? Math.log10 : (v) => v);

/** Anteil 0…1 entlang der Achse für einen Datenwert (log-Achse berücksichtigt). */
function fraction(axis, value) {
  const t = scale(axis), [a, b] = axis.lim;
  return (t(value) - t(a)) / (t(b) - t(a));
}

/** x in SVG-Einheiten → x-Datenwert; null außerhalb der Achsenfläche. */
export function dataX(readout, viewX) {
  const [x0, , x1] = readout.box;
  if (!(viewX >= x0 && viewX <= x1)) return null;
  // Beim Rückrechnen kann aus 40 h ein Wert knapp davor werden. Nur exakt auf
  // der gezeichneten Senkrechten den ursprünglichen Zeitpunkt übernehmen.
  for (const { x: xs } of readout.series) {
    for (let i = 1; i < xs.length; i += 1) {
      if (xs[i] === xs[i - 1] && viewX === x0 + fraction(readout.x, xs[i]) * (x1 - x0)) return xs[i];
    }
  }
  const f = (viewX - x0) / (x1 - x0), [a, b] = readout.x.lim;
  return readout.x.log ? 10 ** (Math.log10(a) + f * (Math.log10(b) - Math.log10(a))) : a + f * (b - a);
}

/** Datenpunkt → Position in SVG-Einheiten (y wächst im SVG nach unten). */
export function viewPoint(readout, x, y) {
  const [x0, y0, x1, y1] = readout.box;
  return { x: x0 + fraction(readout.x, x) * (x1 - x0), y: y1 - fraction(readout.y, y) * (y1 - y0) };
}

/** y-Wert einer Kurve bei x, linear zwischen den Stützpunkten (auf log-Achsen im Logarithmus);
 *  null außerhalb der Kurve. Die Stützpunkte dürfen steigen oder fallen. */
export function valueAt(series, x, readout) {
  const tx = readout ? scale(readout.x) : (v) => v, ty = readout ? scale(readout.y) : (v) => v;
  const back = readout?.y.log ? (v) => 10 ** v : (v) => v;
  const { x: xs, y: ys } = series;
  for (let i = 0; i + 1 < xs.length; i += 1) {
    const lo = Math.min(xs[i], xs[i + 1]), hi = Math.max(xs[i], xs[i + 1]);
    if (x < lo || x > hi) continue;
    // Am Sprung gilt der letzte Wert an diesem x (nach der Gabe).
    if (x === xs[i + 1]) {
      let last = i + 1;
      while (xs[last + 1] === x) last += 1;
      return ys[last];
    }
    const f = (tx(x) - tx(xs[i])) / (tx(xs[i + 1]) - tx(xs[i]));
    return back(ty(ys[i]) + f * (ty(ys[i + 1]) - ty(ys[i])));
  }
  return null;
}

/** Drei gültige Stellen, ohne Exponent im lesbaren Bereich: 12.4, 0.00321, 1250. */
export function formatValue(value) {
  if (!Number.isFinite(value)) return "";
  if (value === 0) return "0";
  const abs = Math.abs(value);
  if (abs >= 1e6 || abs < 1e-4) return value.toExponential(2).replace("e+", "e");
  const digits = Math.max(0, 2 - Math.floor(Math.log10(abs)));
  return String(Number(value.toFixed(Math.min(digits, 8))));
}

/** "Titrant volume [mL]" → { name: "Titrant volume", unit: "mL" }; ohne Klammer bleibt alles Name. */
export function splitLabel(label) {
  const text = String(label ?? "").replace(/\s*\(log scale\)\s*$/, "");
  const match = /^(.*?)\s*\[([^\]]+)\]\s*$/.exec(text);
  return match ? { name: match[1].trim(), unit: match[2].trim() } : { name: text.trim(), unit: "" };
}

const withUnit = (value, unit) => (unit === "%" || !unit ? `${value}${unit && " %"}` : `${value} ${unit}`);

// Bei Titrationen müssen Lot, Punkt und Zahlen dasselbe Volumen verwenden.
// Am rechten Rand nur auf einen Wert innerhalb des Kurvenzugs rasten.
function sampleX(readout, x) {
  if (readout.y.label !== "pH" || splitLabel(readout.x.label).unit !== "mL") return x;
  const last = readout.series[0].x.at(-1);
  const [a, b] = readout.x.lim;
  const span = Math.abs(b - a);
  if (span < 1) {
    if (span === 0) return last;
    // Wie small_volume_grid: erst ganze Schritte zählen, dann in mL umrechnen.
    let scale = 1000;
    while (100 / scale > span) scale *= 10;
    const step = [5, 2, 1].find(n => 100 * n / scale <= span);
    const index = Math.round(Math.min(x, last) * scale / step);
    const snapped = index * step / scale;
    return snapped > last ? (index - 1) * step / scale : snapped;
  }
  const rounded = Number(x.toFixed(2));
  return rounded > last ? Math.floor(last * 100) / 100 : rounded;
}

/** Die Zeile über der Achse: "12.5 mL · pH 4.76" oder "9 h · single dose: 3.2 mg/L · …". */
export function readoutText(readout, rawX) {
  return readingAt(readout, sampleX(readout, rawX)).text;
}

// Die Zahl im Kopf ist auch eine gültige Eingabe für dieselbe Gabe.
// Beispiel: Der Server liefert 3 × 4.8 als 14.399999999999999, der Chat 14.4.
const doseLabel = t => Number(t.toPrecision(6));

function readingAt(readout, sampledX, fromView = false) {
  // Aus SVG-Koordinaten höchstens sieben Stellen anzeigen. Ist selbst
  // diese Zahl eine Gabezeit, gehören auch Lot und Werte zu dieser Gabe.
  const limit = fromView && readout.doses ? Number(sampledX.toPrecision(7)) : sampledX;
  const dose = readout.doses?.find(([t]) => t === sampledX || doseLabel(t) === limit);
  const x = dose ? dose[0] : sampledX;
  const values = dose ? dose.slice(1) : readout.series.map(s => valueAt(s, x, readout));
  const label = dose ? String(doseLabel(x)) : axisText(readout, x, limit);
  return { x, values, text: textAt(readout, x, values, label) };
}

// Erst bei einer Kollision mit einer Gabezeit genauer beschriften.
// Nur ausdrücklich angeforderte Zahlen behalten dabei alle Stellen.
function axisText(readout, x, limit) {
  const short = formatValue(x);
  const reserved = n => readout.doses?.some(([t]) => doseLabel(t) === n);
  if (!reserved(Number(short))) return short;
  const precise = doseLabel(x);
  return String(reserved(precise) ? limit : precise);
}

function textAt(readout, x, values, label) {
  const xAxis = splitLabel(readout.x.label), yAxis = splitLabel(readout.y.label);
  const xText = xAxis.name === "pH" ? x.toFixed(2)
    : xAxis.unit === "mL" && yAxis.name === "pH" ? String(x) : label;
  const head = xAxis.unit ? withUnit(xText, xAxis.unit) : `${xAxis.name} ${xText}`.trim();
  const parts = [];
  for (const [i, series] of readout.series.entries()) {
    const y = values[i];
    if (y === null) continue;
    const value = withUnit(yAxis.name === "pH" ? y.toFixed(2) : formatValue(y), yAxis.unit);
    parts.push(series.name ? `${series.name}: ${value}` : `${yAxis.name} ${value}`.trim());
  }
  return parts.length ? [head, ...parts].join(" · ") : "";
}

// Die Höhe kann die SVG-Breite begrenzen. Daher den tatsächlichen Maßstab verwenden.
function nearestDose(readout, viewX, cssScale) {
  let nearest = null, distance = 3;
  for (const row of readout.doses ?? []) {
    const dx = Math.abs(viewPoint(readout, row[0], 0).x - viewX) * cssScale;
    if (dx < distance) {
      nearest = row;
      distance = dx;
    }
  }
  return nearest;
}

// Alle Eingabewege verwenden denselben Punkt für Lot, Markierung und Werte.
// Der Chat liefert den Datenwert direkt, ohne Umweg über SVG und Zeigerraster.
export function readoutPoint(readout, { viewX, cssScale, requestedX }) {
  const rawX = requestedX ?? (viewX == null ? null : dataX(readout, viewX));
  if (rawX === null) return null;
  const dose = cssScale && nearestDose(readout, viewX, cssScale);
  // Viele Tastenschritte summieren Rundungsfehler über die ganze Achse.
  // Ein Milliardstel der Spanne bleibt weit unter dem kleinsten Schritt (1 %).
  const tolerance = Math.abs(readout.x.lim[1] - readout.x.lim[0]) * 1e-9;
  const keyTime = requestedX == null && !cssScale ? readout.doses?.find(([t]) =>
    Math.abs(t - rawX) <= tolerance)?.[0] : undefined;
  const sampledX = requestedX ?? dose?.[0] ?? keyTime ?? sampleX(readout, rawX);
  const point = readingAt(readout, sampledX, requestedX == null);
  if (!point.text) return null;
  const guide = viewPoint(readout, point.x, readout.y.lim[0]).x;
  return { ...point, guide };
}

/** Zeichnet Lot, Punkte und Wertezeile für die SVG-Koordinate viewX — oder räumt ab, wenn der
 *  Zeiger außerhalb der Achsenfläche steht. Gibt die Wertezeile zurück ("" = nichts gezeigt). */
export function drawReadout(svgEl, readout, viewX, cssScale) {
  return drawPoint(svgEl, readout, readoutPoint(readout, { viewX, cssScale }));
}

// `note` = eigene Beschriftung des Nutzers am festgehaltenen Punkt (W22)
export function drawPoint(svgEl, readout, point, note = "") {
  const doc = svgEl.ownerDocument;
  let layer = svgEl.querySelector(`#${LAYER_ID}`);
  if (!layer) {
    layer = doc.createElementNS(SVG_NS, "g");
    layer.setAttribute("id", LAYER_ID);
    layer.setAttribute("pointer-events", "none");
    svgEl.appendChild(layer);
  }
  while (layer.firstChild) layer.removeChild(layer.firstChild);
  if (!point) return "";
  const { x, guide, values, text } = point;
  const add = (tag, attrs, content) => {
    const el = doc.createElementNS(SVG_NS, tag);
    for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, String(value));
    if (content) el.textContent = content;
    layer.appendChild(el);
  };
  const [x0, y0, x1, y1] = readout.box;
  let spot = null;
  add("line", { x1: guide, x2: guide, y1: y0, y2: y1, stroke: "#555555", "stroke-width": 0.8, "stroke-dasharray": "3 3" });
  for (const [i, series] of readout.series.entries()) {
    const y = values[i];
    if (y === null) continue;
    const p = viewPoint(readout, x, y);
    if (p.y < y0 - 0.5 || p.y > y1 + 0.5) continue;
    add("circle", { cx: p.x.toFixed(2), cy: p.y.toFixed(2), r: 4, fill: series.color, stroke: "#ffffff", "stroke-width": 1.5 });
    spot ??= p;
  }
  if (note && spot) {
    // Zur Mitte hin, damit der Text in der Achsenfläche bleibt
    const left = spot.x > (x0 + x1) / 2;
    add("text", { x: (spot.x + (left ? -8 : 8)).toFixed(2), y: Math.max(y0 + 12, spot.y - 8).toFixed(2), "text-anchor": left ? "end" : "start",
      "font-size": 11, "font-weight": 600, "font-family": "'DejaVu Sans', Arial, Helvetica, sans-serif", class: "plot-note-label" }, note);
  }
  // Rechts über der Achse: Titel und Legendenzeile stehen links, dort ist Platz.
  add("text", { x: x1, y: y0 - 7, "text-anchor": "end", "font-size": 11, "font-family": "'DejaVu Sans', Arial, Helvetica, sans-serif", class: "plot-readout" }, text);
  return text;
}

// Pro App nur die aktuell montierte Kurve anbieten. Eingaben aus dem
// Chat dürfen ausschließlich die Markierung im offenen Diagramm ändern.
const plots = new WeakMap();

export function installPlotTools(app) {
  app.onlisttools = async () => ({ tools: plots.has(app) ? [{
    name: "mark_plot_value",
    description: "Mark an x-axis value on the displayed plot and return the interpolated reading. Use the displayed axis units.",
    inputSchema: { type: "object", properties: { x: { type: "number" } }, required: ["x"], additionalProperties: false },
  }] : [] });
  app.oncalltool = async ({ name, arguments: args }) => {
    const valid = name === "mark_plot_value" && Number.isFinite(args?.x) && Object.keys(args).length === 1;
    const value = valid && plots.get(app)?.(args.x);
    return { isError: !value, content: [{ type: "text", text: value || "Select an x value on the current plot." }] };
  };
}

export function offerPlot(app, mark) {
  if (!app || typeof app.sendToolListChanged !== "function") return;
  const notify = () => Promise.resolve(app.sendToolListChanged()).catch(() => {});
  plots.set(app, mark);
  notify();
  return () => {
    if (plots.get(app) !== mark) return;
    plots.delete(app);
    notify();
  };
}
