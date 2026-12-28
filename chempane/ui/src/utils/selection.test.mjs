// Auswahl-Baustein (W22), reine Teile: Abschnitte eines Proteins, Statuszeile, Sätze an Claude, Kontext.
import assert from "node:assert/strict";
import { test } from "node:test";

import { elements, sections } from "../protein/residues.js";
import { marksOf, namedParts, selectionStatus, userHighlight } from "../protein/selection.js";
import { placeLabels } from "../protein/viewTools.js";
import { atomFollowUps, moleculeFollowUps, proteinFollowUps, spectrumFollowUps, stereoFollowUps, tlcFollowUps } from "./followUps.js";
import { atomLine, bondsOf, describeAtom, readSmiles } from "./atomInfo.js";
import { moleculeContext, proteinContext } from "./modelContext.js";
import { listSpots, tlcStatus } from "./tlcSpots.js";

const seg = (id, seq0, first, ss, num) => ({ chain: { id }, seq0, ss,
  ca: Array.from({ length: ss.length }, (_, i) => [3 * (first + i), 0, 0]), num: num || Array.from({ length: ss.length }, (_, i) => first + i) });
// Kette A: Strang 6–11, Lücke, Helix 35–39, Strang 45–47; Kette B: ein Strang
const SEGS = [seg("A", 1, 4, "CCEEEEEECC"), seg("A", 20, 35, "HHHHHCCCCCEEEC"), seg("B", 1, 1, "CEEEEC")];
const DATA = { name: "human catalase", protein: { source: "pdb", identifier: "9T0K", chains: [{ id: "A" }, { id: "B" }] } };
const [b1, h1, b2] = sections(SEGS, "A");

test("Abschnitte: gezählt von N nach C, Schlüssel aus der Lage, `elements` unverändert", () => {
  assert.deepEqual([b1, h1, b2].map((p) => [p.id, p.from, p.to, p.points.length]), [["A:E1", 6, 11, 6], ["A:H1", 35, 39, 5], ["A:E2", 45, 47, 3]]);
  assert.deepEqual(b2.keys, ["A:30", "A:31", "A:32"]);
  assert.equal(b1.middle.number, 8);
  assert.deepEqual(elements(SEGS, "A"), { H: [[35, 39]], E: [[6, 11], [45, 47]] });
  assert.deepEqual(sections(SEGS, "Z"), []);
  assert.deepEqual(sections([{ ...SEGS[0], num: null }], "A"), [], "ohne Nummern keine Knöpfe statt falscher");
});

test("Einschubcodes: gleiche Nummer außerhalb des Strangs gehört nicht dazu", () => {
  // 82, 82A, 82B, 83: der Strang endet bei 82, die Einschübe sind Schleife
  const s = [seg("H", 1, 0, "EEEECCC", [79, 80, 81, 82, 82, 82, 83])];
  const [p] = sections(s, "H");
  assert.deepEqual([p.from, p.to, p.keys], [79, 82, ["H:1", "H:2", "H:3", "H:4"]]);
});

test("Statuszeile: Länge bei einem, Abstand der Mitten bei zwei, Summe bei mehreren", () => {
  assert.equal(selectionStatus([]), "");
  assert.equal(selectionStatus([b1]), "β-strand 1 · 6–11 · 6 residues · 15.0 Å end to end");
  assert.equal(selectionStatus([b1], 2), "β-strand 1 · chain A 6–11 · 6 residues · 15.0 Å end to end");
  assert.equal(selectionStatus([h1, b1]), "β1, α1 · 11 residues · 87.0 Å between their middle Cα atoms (8, 37)");
  assert.equal(selectionStatus([b1, h1, b2]), "β1, α1, β2 · 14 residues");
  assert.match(selectionStatus(Array(5).fill(b1)), /^5 selected · 30 residues$/);
});

test("Protein: der Satz schreibt die Auswahl aus", () => {
  const one = proteinFollowUps(DATA, userHighlight(SEGS, [b1]));
  assert.deepEqual(one.map((a) => a.id), ["selection", "explain"]);
  assert.match(one[0].text, /^Explain residues 6–11 \(β-strand 1\) of human catalase, PDB 9T0K chain A: /);
  const two = proteinFollowUps(DATA, userHighlight(SEGS, [b1, h1]))[0].text;
  assert.match(two, /residues 6–11 \(β-strand 1\) and 35–39 \(α-helix 1\) of human catalase, PDB 9T0K chain A/);
  assert.match(two, /middle residues \(8 and 37\) are 87\.0 Å apart/);
  const [bB] = sections(SEGS, "B");
  assert.match(proteinFollowUps(DATA, userHighlight(SEGS, [b1, bB]))[0].text,
    /residues 6–11 \(β-strand 1\) of chain A and residues 2–5 \(β-strand 1\) of chain B in human catalase, PDB 9T0K/);
  const model = { name: "x", protein: { source: "alphafold", identifier: "P04040", chains: [{ id: "A" }] } };
  assert.match(proteinFollowUps(model, userHighlight(SEGS, [b1]))[0].text, /AlphaFold model P04040 chain A/);
  assert.deepEqual(proteinFollowUps(DATA).map((a) => a.id), ["explain"]);
  const claude = { chain: "A", label: "β-barrel", shown: [[6, 11]], keys: new Set(["A:3"]) };
  assert.match(proteinFollowUps(DATA, claude)[0].text, /^Explain the marked part "β-barrel" of human catalase, PDB 9T0K chain A, residues 6–11\./);
});

test("Protein: die mittleren Reste stehen in der Reihenfolge der Abschnitte, nicht der Klicks", () => {
  const [bB] = sections(SEGS, "B");
  const texts = (parts) => {
    const highlight = userHighlight(SEGS, parts);
    return [selectionStatus(parts, 2), proteinContext(DATA, { segs: SEGS, colour: "chain", style: "cartoon", highlight }), proteinFollowUps(DATA, highlight)[0].text];
  };
  const same = texts([b2, b1]);
  assert.match(same[0], /^β1, β2 · chain A · .*middle Cα atoms \(8, 46\)$/);
  assert.match(same[1], /6–11 \(β-strand 1\) and 45–47 \(β-strand 2\); middle Cα atoms \(8 and 46\)/);
  assert.match(same[2], /6–11 \(β-strand 1\) and 45–47 \(β-strand 2\).*middle residues \(8 and 46\)/);
  assert.deepEqual(texts([b1, b2]), same, "die Klickreihenfolge ändert keinen Text");
  const chains = texts([bB, b1]);
  assert.match(chains[0], /^β1 \(A\), β1 \(B\) · .*middle Cα atoms \(A:8, B:3\)$/);
  assert.match(chains[1], /chain A residues 6–11 .*; chain B residues 2–5 .*; middle Cα atoms \(A:8 and B:3\)/);
  assert.match(chains[2], /of chain A and residues 2–5 .* of chain B .*middle residues \(A:8 and B:3\)/);
  assert.deepEqual(texts([b1, bB]), chains);
  // Im Bild zählt weiter der letzte Klick
  assert.deepEqual(marksOf(userHighlight(SEGS, [b2, b1]), false).map((m) => m.text), ["β1 6–11"]);
});

test("Protein: auch hundert Abschnitte bleiben unter 8.000 Zeichen", () => {
  const many = Array.from({ length: 160 }, (_, i) => ({ ...b1, id: `A:E${i}`, number: i + 1, from: 1000 + i * 10, to: 1008 + i * 10 }));
  const { text } = proteinFollowUps(DATA, userHighlight(SEGS, many))[0];
  assert.ok(text.length < 8000, text.length);
  assert.match(text, /and 80 more sections/);
  assert.equal(namedParts(many).length, 1);
});

test("Kontext: Auswahl des Nutzers und Claudes Hervorhebung heißen verschieden", () => {
  const state = { segs: SEGS, colour: "chain", style: "cartoon" };
  const mine = proteinContext(DATA, { ...state, highlight: userHighlight(SEGS, [b1, h1]) });
  assert.match(mine, /Selected by the user: chain A residues 6–11 \(β-strand 1\) and 35–39 \(α-helix 1\); middle Cα atoms \(8 and 37\) 87\.0 Å apart\./);
  assert.doesNotMatch(mine, /Highlighted/);
  assert.doesNotMatch(proteinContext(DATA, { ...state, scheme: true, highlight: userHighlight(SEGS, [b1]) }), /Selected by/);
});

test("Beschriftung: alle oder nur die letzte, mit Nummern bis zwei; Überlappendes rückt oder entfällt", () => {
  const h = userHighlight(SEGS, [b1, h1, b2]);
  assert.deepEqual(marksOf(h).map((m) => m.text), ["β1", "α1", "β2"]);
  assert.deepEqual(marksOf(h, false).map((m) => m.text), ["β2 45–47"]);
  assert.deepEqual(marksOf({ label: "site", points: [[0, 0, 0]] }).map((m) => m.text), ["site"]);
  assert.deepEqual(marksOf(null), []);
  const same = Array.from({ length: 12 }, () => ({ text: "β1", points: [[0, 0, 0]] }));
  const spots = placeLabels(same, () => [200, 200], 400, 400).filter(Boolean);
  assert.ok(spots.length >= 3 && spots.length < 12, `${spots.length} Plätze`);
  spots.forEach((s, i) => spots.slice(i + 1).forEach((o) => assert.ok(Math.abs(s.y - o.y) >= 18, "keine Überlappung")));
});

test("Spektrum: Punkt mit Wert, Einheit und Art des Spektrums", () => {
  const data = { spectrum_type: "ir", name: "Aspirin" };
  const [a, b] = spectrumFollowUps(data, "1740 cm⁻¹ · Transmission 12 %");
  assert.equal(a.label, "Explain this point");
  assert.match(a.text, /IR spectrum of Aspirin: 1740 cm⁻¹ · Transmission 12 %\./);
  assert.equal(b.id, "explain");
  assert.equal(spectrumFollowUps(data).length, 1);
});

const PLATE = { name: "Esterification", solvent: "EtOAc", lanes: [
  { name: "Edukt", spots: [{ rf: 0.3, label: "Edukt" }] },
  { name: "Reaktion", spots: [{ rf: 0.3, label: "Edukt" }, { rf: 0.65, label: "Produkt" }] }] };

test("DC: ΔRf, gleiche Bahn oder nicht, Satz mit Bahn, Rf und Beschriftung", () => {
  const [a, b, c] = listSpots(PLATE.lanes);
  assert.deepEqual([a.id, b.id, c.id], ["0:0", "1:0", "1:1"]);
  assert.equal(tlcStatus([c]), "Reaktion · Rf 0.65 · Produkt");
  assert.equal(tlcStatus([c, b]), "ΔRf 0.35 · same lane (Reaktion)");
  assert.equal(tlcStatus([a, c]), "ΔRf 0.35 · different lanes (Edukt, Reaktion)");
  assert.equal(tlcStatus([a, b, c]), "3 spots selected · Rf 0.30–0.65");
  const one = tlcFollowUps(PLATE, [c])[0];
  assert.match(one.text, /spot at Rf 0\.65 \("Produkt"\) in the lane "Reaktion".*mobile phase EtOAc/);
  const two = tlcFollowUps(PLATE, [a, c])[0].text;
  assert.match(two, /Rf 0\.30 \("Edukt"\) in the lane "Edukt" and .*Rf 0\.65 \("Produkt"\) in the lane "Reaktion"/);
  assert.match(two, /ΔRf is 0\.35/);
  assert.deepEqual(tlcFollowUps(PLATE).map((x) => x.id), ["explain"]);
});

const ATOMS = [
  { idx: 0, el: "C", hCount: 3, charge: 0 }, { idx: 1, el: "C", hCount: 1, charge: 0 },
  { idx: 2, el: "N", hCount: 3, charge: 1 }, { idx: 3, el: "C", hCount: 0, charge: 0 }];
const SVG = "<path class='bond-0 atom-0 atom-1'/><path class='bond-1 atom-1 atom-2'/><path class='bond-1 atom-1 atom-2'/><path class='bond-2 atom-1 atom-3'/><path class='atom-2'/>";

test("Atom: Nachbarn aus den Bindungen der Zeichnung, nicht aus Abständen", () => {
  assert.deepEqual(bondsOf({ svg: SVG }), [[0, 1], [1, 2], [1, 3]]);
  assert.equal(atomLine({ atoms: ATOMS, svg: SVG }, 1), "Carbon atom 2 (CH), bonded to C1, N3, C4");
  assert.equal(describeAtom({ atoms: ATOMS, svg: SVG }, 1), "carbon atom 2 (CH), bonded to C1 (CH3), N3 (NH3+) and C4 (C)");
  assert.equal(atomLine({ atoms: ATOMS, svg: "" }, 1), "Carbon atom 2 (CH)", "ohne Bindungen in der Zeichnung keine Vermutung");
  assert.equal(atomLine({ atoms: ATOMS, svg: SVG }, 9), "");
});

test("Gehostet fehlen die Bindungen im SVG: das SMILES springt ein, wenn es zur Atomliste passt", () => {
  const at = (el, x, y, i) => ({ idx: i, el, x, y, hCount: 0, charge: 0 });
  const chain = [["C", 0, 0], ["C", 10, 0], ["N", 20, 0], ["C", 10, 10]].map(([el, x, y], i) => at(el, x, y, i));
  const ends = (d) => bondsOf(d).map((b) => b.join("-")).join(" ");
  assert.equal(ends({ atoms: chain, smiles: "CC(N)C" }), "0-1 1-2 1-3");
  assert.equal(ends({ atoms: chain, smiles: "C[C@H](N)C" }), "0-1 1-2 1-3");
  assert.equal(ends({ atoms: [...chain, at("H", 0, 5, 4)], smiles: "CC(N)C" }), "0-1 1-2 1-3", "Zeichnung mit allen H");
  assert.equal(ends({ atoms: chain, smiles: "CCNC" }), "", "Reihenfolge passt, Bindungslängen nicht");
  assert.equal(ends({ atoms: chain, smiles: "NCCC" }), "", "andere Reihenfolge der Elemente");
  assert.equal(ends({ atoms: chain.slice(0, 2), smiles: "CC(N)C" }), "", "weniger Atome als im SMILES (abgekürzte Zeichnung)");
  assert.equal(ends({ atoms: chain }), "");
});

test("SMILES lesen: Ringe, Verzweigung, Klammern, Aromaten, Salze; Unbekanntes ergibt null", () => {
  const n = (s) => { const r = readSmiles(s); return r && [r.els.join(""), r.bonds.length]; };
  assert.deepEqual(n("CC(=O)Oc1ccccc1C(=O)O"), ["CCOOCCCCCCCOO", 13]);
  assert.deepEqual(n("C1CC2CCC1C2"), ["CCCCCCC", 8]);
  assert.deepEqual(n("c1cc[nH]c1"), ["CCCNC", 5]);
  assert.deepEqual(n("[13CH3][Se]C"), ["CSeC", 2]);
  assert.deepEqual(n("[Na+].[Cl-]"), ["NaCl", 0]);
  assert.deepEqual(n("C%10CC%10Br"), ["CCCBr", 4]);
  assert.deepEqual(n("F/C=C\\Cl"), ["FCCCl", 3]);
  for (const bad of ["", "C1CC", "C(C", "C?C", null]) assert.equal(readSmiles(bad), null, String(bad));
});

test("Atom und Stereozentrum: eigener Satz; im Lernmodus ohne Namen", () => {
  const where = { drawn: { atoms: ATOMS, svg: SVG } };
  const [a] = moleculeFollowUps({ name: "Alanine", smiles: "CC([NH3+])C", groups: [], pinned: { kind: "atom", idx: 1, el: "C" }, ...where });
  assert.equal(a.label, "Explain this carbon atom");
  assert.match(a.text, /in Alanine \(SMILES CC\(\[NH3\+\]\)C\): carbon atom 2 \(CH\), bonded to C1 \(CH3\), N3 \(NH3\+\) and C4 \(C\)\./);
  const open = [{ kind: "atom", atoms: [1] }, { kind: "double_bond", atoms: [0, 1] }, { kind: "atom", atoms: [] }];
  const [s] = stereoFollowUps({ name: "Alanine", smiles: "S", warnings: open.slice(0, 1), ...where });
  assert.match(s.text, /stereocentre.*carbon atom 2 \(CH\), bonded to/);
  assert.match(stereoFollowUps({ name: "Alanine", smiles: "S", warnings: open, ...where })[0].text, /double bond between C1 and C2/);
  const [hidden] = atomFollowUps({ name: "Alanine", smiles: "CC", pinned: { idx: 1 }, study: true, nameRevealed: false, ...where });
  assert.doesNotMatch(`${hidden.label} ${hidden.text}`, /Alanine/);
  assert.match(hidden.text, /Don't tell me its name/);
});

test("Kontext Molekül: Atom einer Gruppe heißt nicht „gruppenlos“, Study nennt die Gruppe nicht", () => {
  const data = { name: "Alanine", svg: SVG, atoms: ATOMS, functionalGroups: [{ name: "Prim. Amin", atomIndices: [2], count: 1 }] };
  const pinned = { kind: "atom", idx: 2, el: "N" };
  assert.match(moleculeContext(data, { view: "structure", pinned }), /nitrogen atom 3 \(NH3\+\), bonded to C2 \(CH\).*part of the Primary amine group/s);
  assert.match(moleculeContext(data, { view: "structure", pinned: { kind: "atom", idx: 0, el: "C" } }), /not part of a detected functional group/);
  const study = moleculeContext(data, { view: "study", pinned, revealed: [] });
  assert.match(study, /nitrogen atom 3/);
  assert.doesNotMatch(study.split("\n").find((l) => /nitrogen atom 3/.test(l)), /amine/i);
});

// Abnahme W22 (28.12.2026): Das Beschriftungsfeld verspricht „included in your question“, im Lernmodus fehlte die
// eigene Beschriftung aber in Satz und Kontext.
test("Lernmodus: die eigene Beschriftung eines Atoms steht im Satz und im Kontext", () => {
  const where = { drawn: { atoms: ATOMS, svg: SVG } };
  const [hint] = atomFollowUps({ name: "Alanine", smiles: "CC", pinned: { idx: 1, note: "my mark" }, study: true, nameRevealed: false, ...where });
  assert.match(hint.text, /my mark/);
  assert.doesNotMatch(`${hint.label} ${hint.text}`, /Alanine/);
  const data = { name: "Alanine", svg: SVG, atoms: ATOMS, functionalGroups: [{ name: "Prim. Amin", atomIndices: [2], count: 1 }] };
  const study = moleculeContext(data, { view: "study", pinned: { kind: "atom", idx: 2, el: "N", note: "my mark" }, revealed: [] });
  const line = study.split("\n").find((l) => /nitrogen atom 3/.test(l));
  assert.match(line, /labelled "my mark" by the user/);
  assert.doesNotMatch(line, /amine/i);
});
