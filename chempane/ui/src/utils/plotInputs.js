// Werte an einer Kurve ändern (W27): alles, was sich ohne DOM prüfen lässt. Bereiche, Einheiten und Namen kommen vom
// Server (chempane/plot_inputs.py). Hier wird nichts gerechnet, was Chemie wäre: nur Zahl ↔ Reglerstellung,
// Argumente für den nächsten Aufruf, die Warteschlange der Aufrufe und die Sätze dazu.

import { parsePoints } from "./plotPoints.js";
import { viewPoint } from "./plotReadout.js";

export const fieldId = (f) => (f.index === undefined ? f.name : `${f.name}[${f.index}]`);
export const readField = (args, f) => (f.index === undefined ? args[f.name] : args[f.name]?.[f.index]);
export const withUnit = (value, f) => (f.unit ? `${value} ${f.unit}` : String(value));

/** Die änderbaren Felder einer Payload; leer bei alten Chats und allem, was nicht stimmt. */
export function fieldsOf(data) {
  const { tool, arguments: args, fields } = data?.inputs || {};
  if (typeof tool !== "string" || !args || !Array.isArray(fields)) return [];
  return fields.filter((f) => typeof f?.name === "string" && Number.isFinite(readField(args, f)) && f.min < f.max && (f.log ? f.min > 0 : f.step > 0));
}

/**
 * Getippte Zahl: Komma oder Punkt, „1e-9“, echtes Minus. null, wenn es keine einzelne Zahl ist, auch bei „1,000“:
 * Das kann tausend heißen oder eins.
 */
export function parseNumber(text) {
  const t = String(text).trim().replace("−", "-").replace(/^([+-]?[1-9]\d?\d?),(?=\d{3}(?!\d))/, "$1_").replace(",", ".");
  return /^[+-]?(\d+\.?\d*|\.\d+)(e[+-]?\d+)?$/i.test(t) && isFinite(t) ? Number(t) : null;
}

// Logarithmischer Regler: je Zehnerpotenz 90 Stufen mit zwei gültigen Ziffern (1,0 · 1,1 … 9,9), also glatte Werte
const split = (v) => { const [m, e] = v.toExponential().split("e"); return [Number(m), Number(e)]; };
const PER_DECADE = 90;

/** Attribute des Reglers für einen Bereich, der `value` einschließt. */
export function slider(f, value) {
  if (!f.log) {
    const min = Math.min(f.min, value), max = Math.max(f.max, value);
    return { min, max, step: f.step, value };
  }
  const low = split(f.min)[1], high = split(f.max)[1];
  const at = (v) => { const [m, e] = split(v); return (e - low) * PER_DECADE + Math.round((m - 1) * 10); };
  const pos = value > 0 ? at(value) : 0;
  return { min: Math.min(0, pos), max: Math.max((high - low) * PER_DECADE, pos), step: 1, value: pos };
}

/** Reglerstellung → Wert, ohne Rundungsreste (0.3, nicht 0.30000000000000004). */
export function fromSlider(f, pos) {
  if (!f.log) return Number(Number(pos).toFixed(6));
  const e = Math.floor(pos / PER_DECADE);
  return Number(`${(10 + pos - e * PER_DECADE) / 10}e${e + split(f.min)[1]}`);
}

/** Argumente mit den neuen Werten {fieldId: Zahl}; was ein Feld ersetzt, fällt nur bei einer echten Änderung weg. */
export function withValues(args, fields, values) {
  const next = structuredClone(args);
  for (const f of fields) {
    const v = values[fieldId(f)];
    if (v === undefined || v === readField(args, f)) continue;
    if (f.index === undefined) next[f.name] = v; else next[f.name][f.index] = v;
    for (const name of f.replaces || []) delete next[name];
  }
  return next;
}

/** Was sich gegenüber Claudes Aufruf geändert hat: [{ f, from, to }]. */
export const changedFields = (fields, before, after) => fields.map((f) => ({ f, from: readField(before, f), to: readField(after, f) })).filter((c) => c.from !== c.to);

/**
 * Höchstens ein Aufruf unterwegs, und nur der letzte Wunsch zählt. `call(args)` liefert die neue Kurve oder wirft;
 * `show(data)` und `fail(error)` kommen nur für den Stand, der noch gewünscht ist. Gerechnetes bleibt liegen.
 */
export function redrawQueue({ call, show, fail }) {
  const done = new Map(), refused = new Map();
  let wanted = null, running = null, next = null;
  const run = async (key, args) => {
    running = key;
    refused.delete(key);
    let data = null, error = null;
    try { data = await call(args); done.set(key, data); } catch (e) { error = e; refused.set(key, e); }
    running = null;
    if (wanted === key) { if (error) fail(error); else show(data); }
    if (next) { const [k, a] = next; next = null; run(k, a); }
  };
  return {
    keep: (args, data) => done.set(JSON.stringify(args), data),
    /** `resumed`: kein neuer Wunsch des Nutzers, also eine frühere Ablehnung nennen statt noch einmal zu fragen. */
    ask(args, resumed = false) {
      const key = JSON.stringify(args);
      wanted = key;
      next = null;
      if (done.has(key)) show(done.get(key)); else if (resumed && refused.has(key)) fail(refused.get(key)); else if (running === null) run(key, args); else if (running !== key) next = [key, args];
    },
    /** Nichts mehr gewünscht: Eine späte Antwort wird aufgehoben, aber nicht gezeigt. */
    drop() { wanted = null; next = null; },
  };
}

// „t½ = 6 h · CL = 4.62 L/h“: jedes Stück „Name = Wert“ mit kurzem Namen ist ein Kernwert (Spezifikation §5.8). Ein Satz
// bleibt ganz, ein Satz nach dem Wert macht aus der ganzen Notiz einen Hinweis. Dezimalpunkte bleiben erlaubt.
const FACT = /^([^=→()]{1,24}?)\s+=\s+(.+)$/;
export function noteFacts(note) {
  const pieces = String(note ?? "").split(" · ").map((p) => FACT.exec(p.trim()));
  return pieces.every((m) => m && !/[.!?]\s+\S/.test(m[2])) ? pieces.map(([, label, value]) => ({ label, value })) : null;
}

/**
 * Zahlenvergleich alt → neu aus dem, was beide Kurven selbst nennen, jeder Name einmal: benannte Punkte, dann Kernwerte.
 * Das Wichtigste zuerst, denn schmal steht nur das erste da: Punkte und Konzentrationen, dann Abgeleitetes, dann
 * Pufferpunkte, zuletzt Werte, die der Nutzer selbst gesetzt hat (`changes`).
 */
export function comparison(before, after, changes = []) {
  const set = changes.flatMap(({ f }) => [f.symbol, f.label]);
  const rank = (x) => (set.includes(x.label) ? 3 : x.kind === "buffer" ? 2 : x.kind || /^C[^L]/.test(x.label) ? 0 : 1);
  const all = (d) => [...(parsePoints(d.svg)?.points || []).map((p) => ({ kind: p.kind, label: p.label, value: p.text })), ...(d.notes || []).flatMap((n) => noteFacts(n) || [])]
    .filter((x, i, list) => list.findIndex((y) => y.label === x.label) === i);
  const a = all(before), b = all(after), value = (list, x) => list.find((y) => y.label === x.label)?.value ?? "none";
  return [...a, ...b.filter((y) => value(a, y) === "none")].sort((x, y) => rank(x) - rank(y))
    .map((x) => ({ label: x.label, from: value(a, x), to: value(b, x) })).filter((c) => c.from !== c.to);
}

const change = ({ f, from, to }) => `${f.label} from ${from} to ${withUnit(to, f)}`;

/** Für den Kontext: Claude sieht Panel-Aufrufe nicht, also stehen Eingaben, Änderungen und neue Werte hier. */
export function inputsContext(data, fields, changes) {
  if (!changes.length) return "";
  const args = data.inputs.arguments;
  return [`\n${changes.map(({ f, from, to }) => `The user changed ${fieldId(f)} from ${from} to ${withUnit(to, f)} in the panel.`).join(" ")}`,
    `Inputs of the curve shown now: ${fields.map((f) => `${fieldId(f)} ${withUnit(readField(args, f), f)}`).join(", ")}.`,
    `Recomputed values: ${(data.notes || []).join(" ")}`].join("\n");
}

/** Der Knopf zur Änderung, und derselbe Nachsatz an allen übrigen Fragen: Der Kontexttext ist kein Versprechen. */
export function changeFollowUps(actions, data, changes, compared) {
  if (!changes.length) return actions;
  const what = changes.map(change).join(" and ");
  const effect = compared.slice(0, 6).map((c) => `${c.label}: ${c.from} → ${c.to}`).join("; ");
  return [{ id: "change", label: "Explain the change",
    text: `In the plot "${data.name}" I changed ${what} in the panel.${effect ? ` This moved ${effect}.` : ""} Explain why the curve changes this way.` },
    ...actions.map((a) => ({ ...a, text: `${a.text} (In the panel I changed ${what}.)` }))];
}

export const GHOST_ID = "chempane-ghost";
/** Reicht die alte Kurve weiter als die neue Achse, nach oben oder zur Seite? */
export const isCut = ([readout, before]) => Boolean(readout && before?.series.some(({ x, y }) => x[0] < readout.x.lim[0] || x.at(-1) > readout.x.lim[1] || Math.max(...y) > readout.y.lim[1]));

/**
 * Claudes Kurve blass unter der neuen, aus ihren Zahlen und auf den Achsen der neuen. Was außerhalb liegt, schneidet
 * das innere SVG ab. Nur in der Anzeige: Export und Datei zeigen allein die gezeichnete Kurve.
 */
export function drawGhost(svgEl, [readout, before] = []) {
  svgEl?.querySelector(`#${GHOST_ID}`)?.remove();
  // Unter die neue Kurve: gleich nach der Zeichenfläche
  const first = svgEl?.querySelector('[id^="line2d"]');
  if (!first || !readout || !before) return;
  const [x0, y0, x1, y1] = readout.box, w = x1 - x0, h = y1 - y0;
  const lines = before.series.map(({ x, y }) => `<polyline points="${x.map((v, i) => viewPoint(readout, v, y[i])).filter((p) => isFinite(p.x + p.y)).map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ")}"/>`);
  // Nur gerechnete Zahlen, kein fremder Text
  first.insertAdjacentHTML("beforebegin", `<svg id="${GHOST_ID}" x="${x0}" y="${y0}" width="${w}" height="${h}" viewBox="${x0} ${y0} ${w} ${h}" pointer-events="none">${lines.join("")}</svg>`);
}
