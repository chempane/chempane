// Auswahl des Nutzers in der Proteinansicht (W22): Stränge und Helices aus residues.sections().
// Sie nutzt denselben Platz wie Claudes Hervorhebung (ProteinView `marked`), damit nie zwei Stände
// nebeneinander gelten: { by: "user", parts, keys, points }. Claudes Hervorhebung hat kein `parts`.
import { spanText } from "./residues.js";
import { cleanNote } from "../utils/selection.js";

const GREEK = { H: "α", E: "β" };
const WORD = { H: "helix", E: "strand" };

// Wie viele Ketten kommen in der Auswahl vor?
const spread = (parts) => new Set(parts.map((p) => p.chain)).size;

/** „β3“; liegt die Auswahl auf mehreren Ketten, „β3 (A)“. */
export const shortName = (part, chains = 1) => `${GREEK[part.kind]}${part.number}${chains > 1 ? ` (${part.chain})` : ""}`;
export const partSpan = (part) => spanText([[part.from, part.to]]);
export const longName = (part) => `${GREEK[part.kind]}-${WORD[part.kind]} ${part.number}`;

const apart = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
const angstrom = (d) => `${d.toFixed(1)} Å`;

/** Länge von Ende zu Ende (Cα des ersten bis Cα des letzten Rests). */
export const partLength = (part) => apart(part.points[0], part.points[part.points.length - 1]);

const inOrder = (parts) => [...parts].sort((a, b) => (a.chain < b.chain ? -1 : a.chain > b.chain ? 1 : a.from - b.from));

/**
 * Abstand der mittleren Cα zweier Abschnitte, mit den Nummern, an denen gemessen ist: in der Reihenfolge, in der
 * Statuszeile und Sätze die Abschnitte nennen (nicht der Klicks), auf zwei Ketten mit Kette („A:8“).
 */
export function between(parts) {
  if (parts.length !== 2) return null;
  const [a, b] = inOrder(parts);
  const own = spread(parts);
  return { text: angstrom(apart(a.middle.point, b.middle.point)),
    at: [a, b].map((p) => (own > 1 ? `${p.chain}:${p.middle.number}` : `${p.middle.number}`)) };
}

/** Abschnitte → Eintrag für `marked`. Reihenfolge = Reihenfolge der Klicks. */
export function userHighlight(segs, parts, note = "") {
  if (!parts.length) return null;
  return { segs, by: "user", parts, note, keys: new Set(parts.flatMap((p) => p.keys)), points: parts.flatMap((p) => p.points) };
}

const residues = (parts) => parts.reduce((n, p) => n + p.points.length, 0);

/** Statuszeile unter den Knöpfen. */
export function selectionStatus(parts, chains = 1) {
  if (!parts.length) return "";
  const where = chains > 1 ? "chain " : "";
  if (parts.length === 1) {
    const [p] = parts;
    return `${longName(p)} · ${where}${chains > 1 ? `${p.chain} ` : ""}${partSpan(p)} · ${p.points.length} residues · ${angstrom(partLength(p))} end to end`;
  }
  const gap = between(parts);
  const own = spread(parts);
  const names = parts.length <= 4 ? inOrder(parts).map((p) => shortName(p, own)).join(", ") : `${parts.length} selected`;
  return `${names}${chains > 1 && own === 1 ? ` · chain ${parts[0].chain}` : ""} · ${residues(parts)} residues`
    + (gap ? ` · ${gap.text} between their middle Cα atoms (${gap.at.join(", ")})` : "");
}

/** Statuszeile für Claudes Hervorhebung. */
export const claudeStatus = (h) => `Marked by Claude: ${h.label ? `${h.label} · ` : ""}${h.keys.size} residues`;

export const joined = (list) => (list.length < 2 ? list.join("") : `${list.slice(0, -1).join(", ")} and ${list.at(-1)}`);

// Der größte Eintrag im Bestand (IgG, vier Ketten) hat gut 100 Abschnitte; der Satz bleibt weit unter 8.000 Zeichen.
const NAMED_MAX = 80;

/** „residues 130–138 (β-strand 3) and 141–148 (β-strand 4)“ je Kette. */
export function namedParts(parts, max = NAMED_MAX) {
  const byChain = new Map();
  for (const p of inOrder(parts).slice(0, max)) byChain.set(p.chain, [...(byChain.get(p.chain) || []), p]);
  const more = parts.length > max ? ` and ${parts.length - max} more sections` : "";
  return [...byChain].map(([chain, list]) => ({
    chain, text: `residues ${joined(list.map((p) => `${partSpan(p)} (${longName(p)})`))}`,
  })).map((c, i, all) => (i === all.length - 1 ? { ...c, text: c.text + more } : c));
}

/** Auswahl als Klammertext für Claude: „chain A residues …; middle Cα atoms 12.4 Å apart (134, 221)“. */
export function selectionLine(parts, note = "") {
  const gap = between(parts);
  // Der Kontext hat 3.800 Zeichen für alles; der volle Satz steht in der Frage
  return namedParts(parts, 24).map((c) => `chain ${c.chain} ${c.text}`).join("; ")
    + (gap ? `; middle Cα atoms (${gap.at.join(" and ")}) ${gap.text} apart` : "") + (cleanNote(note) ? `; labelled "${cleanNote(note)}"` : "");
}

/** Beschriftungen im Bild: [{ text, points }]. `all` = jeder Abschnitt, sonst nur der zuletzt gewählte. */
export function marksOf(highlight, all = true) {
  if (!highlight) return [];
  if (!highlight.parts) return highlight.label ? [{ text: highlight.label, points: highlight.points }] : [];
  // Eine eigene Beschriftung gilt der ganzen Auswahl und steht wie Claudes einmal da
  if (cleanNote(highlight.note)) {
    return [{ text: cleanNote(highlight.note), points: highlight.parts.length === 1 ? [highlight.parts[0].middle.point] : highlight.points }];
  }
  const list = all ? highlight.parts : highlight.parts.slice(-1);
  return list.map((p) => ({ text: shortName(p, spread(highlight.parts)) + (list.length <= 2 ? ` ${partSpan(p)}` : ""), points: [p.middle.point] }));
}
