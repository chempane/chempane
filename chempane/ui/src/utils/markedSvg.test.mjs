// Export PNG mit bestellter Markierung (generate_molecule highlight=…): die Vorschau
// zeigt sie als Glow über der Zeichnung, die exportierte Datei muss sie auch tragen.
import assert from "node:assert/strict";
import { test } from "node:test";

import { markedSvg } from "./markedSvg.js";

const SVG = "<?xml version='1.0'?>\n<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 40 20'>\n"
  + "<!-- END OF HEADER -->\n<path class='bond-0' d='M 10,10 L 20,10'/>\n</svg>\n";
// C0–C1–O2 im Bindungsabstand 10, Cl3 weit weg (ohne markierten Partner)
const ATOMS = [
  { idx: 0, el: "C", x: 10, y: 10 },
  { idx: 1, el: "C", x: 20, y: 10 },
  { idx: 2, el: "O", x: 30, y: 10 },
  { idx: 3, el: "Cl", x: 10, y: 40 },
];

test("ohne Markierung bleibt das SVG Zeichen für Zeichen gleich", () => {
  assert.equal(markedSvg(SVG, ATOMS, null), SVG);
  assert.equal(markedSvg(SVG, ATOMS, { atomIndices: [], color: "#d35400" }), SVG);
  assert.equal(markedSvg(SVG, [], { atomIndices: [0, 1], color: "#d35400" }), SVG);
  assert.equal(markedSvg("", ATOMS, { atomIndices: [0, 1], color: "#d35400" }), "");
});

test("Markierung: Bindungen als Linien, Einzelatom als Fleck, in der Panelfarbe", () => {
  const out = markedSvg(SVG, ATOMS, { atomIndices: [0, 1, 3], color: "#d35400" });
  const glow = out.match(/<g class='chempane-mark'[^>]*>[\s\S]*?<\/g>/)?.[0];
  assert.ok(glow, "Markierung fehlt");
  assert.match(glow, /stroke='#d35400'/);
  assert.equal((glow.match(/<line /g) || []).length, 1, "genau die Bindung C0–C1");
  assert.match(glow, /x1='10' y1='10' x2='20' y2='10'/);
  assert.equal((glow.match(/<circle /g) || []).length, 1, "Cl3 ohne markierten Partner");
  assert.match(glow, /cx='10' cy='40'/);
  // wie der Glow: 55 % Deckkraft (in der Datei: highlight.file_color mischt genauso mit Weiß)
  assert.match(glow, /opacity='0.55'/);
});

test("Markierung liegt unter der Zeichnung: vor dem ersten Strich, nach dem Kopf", () => {
  const out = markedSvg(SVG, ATOMS, { atomIndices: [0, 1], color: "#d35400" });
  assert.ok(out.indexOf("chempane-mark") > out.indexOf("END OF HEADER"));
  assert.ok(out.indexOf("chempane-mark") < out.indexOf("<path class='bond-0'"));
  assert.ok(out.endsWith("</svg>\n"));
});

test("SVG ohne Kopfkommentar: direkt nach dem öffnenden svg-Tag", () => {
  const plain = "<svg viewBox='0 0 40 20'><rect width='40' height='20' fill='#fff'/><path d='M0 0'/></svg>";
  const out = markedSvg(plain, ATOMS, { atomIndices: [0, 1], color: "#123456" });
  // ein Hintergrund-Rechteck bleibt unten, die Markierung folgt ihm
  assert.ok(out.indexOf("<rect") < out.indexOf("chempane-mark"));
  assert.ok(out.indexOf("chempane-mark") < out.indexOf("<path"));
});
