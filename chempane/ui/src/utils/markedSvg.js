// Export PNG mit Markierung: die Vorschau zeigt eine bestellte Markierung
// (generate_molecule highlight=…) als Glow ÜBER der Zeichnung (AtomHighlights,
// eigenes SVG in Bildschirm-Pixeln). Der Exportknopf bekam nur die Zeichnung und
// verlor sie (11.12.2026). Diese reine Funktion schreibt dieselbe Markierung in
// das SVG selbst: dieselben Atome, dieselben Bindungen (groupBonds), dieselbe
// Farbe mit 55 % Deckkraft — wie der Glow (styles.css .group-glow) und wie die
// Dateien des Servers (highlight.file_color mischt genauso mit Weiß). Sie liegt
// unter den Strichen, damit Bindungen und Atomsymbole lesbar bleiben.
import { groupBonds } from "./groupInfo.js";

const OPACITY = 0.55;
// Maße relativ zur Bindungslänge: der Glow misst 12 px Strich, 9 px Fleck, 5 px
// Unschärfe bei rund 28 px Bindung im Panel.
const STROKE = 0.43;
const SPOT = 0.32;
const BLUR = 0.18;

const num = (v) => String(Number(v.toFixed(2)));

function shortestBond(atoms) {
  let best = Infinity;
  for (let i = 0; i < atoms.length; i++) {
    for (let j = i + 1; j < atoms.length; j++) {
      const d = Math.hypot(atoms[i].x - atoms[j].x, atoms[i].y - atoms[j].y);
      if (d > 0 && d < best) best = d;
    }
  }
  return Number.isFinite(best) ? best : 0;
}

/** Stelle hinter dem Kopf: RDKits Kopfkommentar, sonst das öffnende svg-Tag samt Hintergrund-Rechteck. */
function insertAt(svg) {
  const header = svg.indexOf("<!-- END OF HEADER -->");
  if (header >= 0) return header + "<!-- END OF HEADER -->".length;
  const open = svg.search(/<svg[\s>]/);
  if (open < 0) return -1;
  let at = svg.indexOf(">", open) + 1;
  const rect = svg.slice(at).match(/^\s*<rect\b[^>]*?(\/>|>\s*<\/rect>)/);
  if (rect) at += rect[0].length;
  return at;
}

/**
 * SVG-String mit eingezeichneter Markierung. Ohne Markierung, Atome oder SVG
 * kommt `svg` unverändert zurück (gleiche Zeichenkette).
 * highlight: { atomIndices, color } wie MoleculeHighlight des Payloads.
 */
export function markedSvg(svg, atoms, highlight) {
  if (!svg || !atoms?.length || !highlight?.atomIndices?.length) return svg;
  const color = /^#[0-9a-fA-F]{3,8}$/.test(highlight.color || "") ? highlight.color : null;
  const at = insertAt(svg);
  const bond = shortestBond(atoms);
  if (!color || at < 0 || !(bond > 0)) return svg;

  const bonds = groupBonds(atoms, highlight.atomIndices);
  const bonded = new Set(bonds.flat().map((a) => a.idx));
  const lone = atoms.filter((a) => highlight.atomIndices.includes(a.idx) && !bonded.has(a.idx));
  if (!bonds.length && !lone.length) return svg;

  const lines = bonds.map(([a, b]) => `<line x1='${num(a.x)}' y1='${num(a.y)}' x2='${num(b.x)}' y2='${num(b.y)}'/>`);
  const spots = lone.map((a) => `<circle cx='${num(a.x)}' cy='${num(a.y)}' r='${num(SPOT * bond)}'/>`);
  const mark = `\n<defs><filter id='chempane-mark-blur' x='-100%' y='-100%' width='300%' height='300%'>`
    + `<feGaussianBlur stdDeviation='${num(BLUR * bond)}'/></filter></defs>`
    + `\n<g class='chempane-mark' opacity='${OPACITY}' stroke='${color}' fill='${color}'`
    + ` stroke-width='${num(STROKE * bond)}' stroke-linecap='round' filter='url(#chempane-mark-blur)'>`
    + lines.join("") + spots.join("") + "</g>";
  return svg.slice(0, at) + mark + svg.slice(at);
}
