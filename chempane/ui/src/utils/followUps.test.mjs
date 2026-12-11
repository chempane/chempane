// Knöpfe „Continue in chat“ (U3): welche Sätze das Panel für Claude schreibt.
// Reine Funktionen — kein DOM, kein React.
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  mechanismFor,
  eliminationFor,
  mechanismFromReactionName,
  moleculeFollowUps,
  studyFollowUps,
  reactionFollowUps,
  mechanismFollowUps,
  spectrumFollowUps,
  tlcFollowUps,
  plotFollowUps,
  proteinFollowUps,
} from "./followUps.js";

// Atome im Bindungsabstand 10: C0–C1–X2 bzw. C0–C1–O2
const chain = (third, hOfMiddle) => [
  { idx: 0, el: "C", x: 0, y: 0, hCount: 3 },
  { idx: 1, el: "C", x: 10, y: 0, hCount: hOfMiddle },
  { idx: 2, el: third, x: 20, y: 0, hCount: third === "O" ? 1 : 0 },
];

// tert-Butylchlorid: C1 trägt drei Methylgruppen und das Chlor
const TERT_BUTYL_CL = [
  { idx: 0, el: "C", x: 0, y: 0, hCount: 3 },
  { idx: 1, el: "C", x: 10, y: 0, hCount: 0 },
  { idx: 2, el: "Cl", x: 20, y: 0, hCount: 0 },
  { idx: 3, el: "C", x: 10, y: 10, hCount: 3 },
  { idx: 4, el: "C", x: 10, y: -10, hCount: 3 },
];

const ASPIRIN_GROUPS = [
  { name: "Ester", atomIndices: [0, 1, 2], count: 1, color: "#d35400" },
  { name: "Carbonsäure", atomIndices: [3, 4, 5], count: 1, color: "#e74c3c" },
  { name: "Aromat", atomIndices: [6, 7, 8, 9, 10, 11], count: 1, color: "#2980b9" },
];

test("Mechanismus: Carbonsäure → Fischer-Veresterung", () => {
  assert.equal(mechanismFor(ASPIRIN_GROUPS, [])?.type, "fischer_ester");
});

test("Mechanismus: primärer/sekundärer Alkohol → Fischer, tertiärer nicht", () => {
  const groups = [{ name: "Hydroxyl", atomIndices: [1, 2], count: 1 }];
  assert.equal(mechanismFor(groups, chain("O", 2))?.type, "fischer_ester");
  assert.equal(mechanismFor(groups, chain("O", 0)), null);
});

test("Mechanismus: Polyol (Zucker) bekommt keinen Fischer-Vorschlag", () => {
  // beta-D-Glucose: fünf Hydroxylgruppen in einer Gruppe — welche verestert würde,
  // ist offen, und für Zucker ist die Fischer-Veresterung nicht die Lehrbuchreaktion.
  const groups = [{ name: "Hydroxyl", atomIndices: [1, 2, 3, 4], count: 5 }];
  assert.equal(mechanismFor(groups, chain("O", 2)), null);
});

test("Mechanismus: Phenol ist kein Alkohol für die Fischer-Veresterung", () => {
  assert.equal(mechanismFor([{ name: "Phenol", atomIndices: [1, 2], count: 1 }], chain("O", 0)), null);
});

test("Mechanismus: Alkylhalogenid → SN2 (C mit H) bzw. SN1 (tertiär)", () => {
  const halide = [{ name: "Halogenid", atomIndices: [1, 2], count: 1 }];
  assert.equal(mechanismFor(halide, chain("Br", 2))?.type, "sn2");
  assert.equal(mechanismFor(halide, TERT_BUTYL_CL)?.type, "sn1");
});

test("Mechanismus: Halogen an sp2-Kohlenstoff (Vinyl-, Säurechlorid) — kein Knopf", () => {
  // Codex-Review 12.11.: der Server verlangt sp3 (mechanism_substrate.build_steps);
  // vier Bindungspartner (schwere Nachbarn + H) sind das Kriterium.
  const halide = [{ name: "Halogenid", atomIndices: [1, 2], count: 1 }];
  const vinyl = [ // C=C–Cl: C1 hat zwei schwere Nachbarn und ein H
    { idx: 0, el: "C", x: 0, y: 0, hCount: 2 },
    { idx: 1, el: "C", x: 10, y: 0, hCount: 1 },
    { idx: 2, el: "Cl", x: 20, y: 0, hCount: 0 },
  ];
  assert.equal(mechanismFor(halide, vinyl), null);
  const acyl = [ // CC(=O)Cl: C1 hat drei schwere Nachbarn, kein H
    { idx: 0, el: "C", x: 0, y: 0, hCount: 3 },
    { idx: 1, el: "C", x: 10, y: 0, hCount: 0 },
    { idx: 2, el: "Cl", x: 20, y: 0, hCount: 0 },
    { idx: 3, el: "O", x: 10, y: 10, hCount: 0 },
  ];
  assert.equal(mechanismFor(halide, acyl), null);
});

test("Mechanismus: Fluorid und Arylhalogenid kann der Server nicht — kein Knopf", () => {
  const halide = [{ name: "Halogenid", atomIndices: [1, 2], count: 1 }];
  assert.equal(mechanismFor(halide, chain("F", 2)), null);
  const aryl = [...halide, { name: "Aromat", atomIndices: [0, 1], count: 1 }];
  assert.equal(mechanismFor(aryl, chain("Cl", 0)), null);
});

test("Mechanismus: ohne passende Gruppe kein Knopf", () => {
  assert.equal(mechanismFor([{ name: "Keton", atomIndices: [0, 1, 2], count: 1 }], chain("O", 0)), null);
  assert.equal(mechanismFor([], []), null);
});

test("Molekül ohne Auswahl: Struktur erklären, Mechanismus, IR, Vergleich, Quiz", () => {
  const actions = moleculeFollowUps({ name: "Aspirin", smiles: "CC(=O)Oc1ccccc1C(=O)O", groups: ASPIRIN_GROUPS, atoms: [] });
  assert.deepEqual(actions.map((a) => a.label), [
    "Explain the structure",
    "Fischer esterification mechanism",
    "Predict the IR bands",
    "Compare with a related compound",
    "Quiz me on Aspirin",
  ]);
  for (const a of actions) {
    assert.match(a.text, /Aspirin/, `Satz nennt den Stoff nicht: ${a.text}`);
    assert.match(a.text, /^[A-Z].*[.?]$/, `kein vollständiger Satz: ${a.text}`);
  }
  assert.match(actions[2].text, /IR/);
});

test("Molekül mit festgehaltener Gruppe: zwei Knöpfe zur Gruppe vorn, mit Gruppenfarbe", () => {
  const actions = moleculeFollowUps({
    name: "Aspirin", smiles: "x", groups: ASPIRIN_GROUPS, atoms: [], pinned: { kind: "group", name: "Ester" },
  });
  assert.equal(actions[0].label, "Explain this ester");
  assert.equal(actions[1].label, "Reactions of this group");
  assert.equal(actions[0].color, "#d35400");
  assert.match(actions[0].text, /ester group in Aspirin/);
  assert.match(actions[1].text, /reactions of the ester group in Aspirin/);
  assert.ok(!actions.some((a) => a.label === "Explain the structure"));
  assert.ok(actions.length <= 5);
});

test("Ohne Namen nennt der Satz das SMILES; langer Name nicht im Knopf", () => {
  const smiles = "CN1CCC23C4C1CC5=C2C(=C(C=C5)O)OC3C(C=C4)O";
  const actions = moleculeFollowUps({ name: "", smiles, groups: [], atoms: [] });
  assert.ok(actions.every((a) => a.text.includes(smiles)));
  assert.equal(actions.at(-1).label, "Quiz me on this compound");
});

test("Lernmodus: Sätze nennen das SMILES statt des verdeckten Namens", () => {
  const actions = studyFollowUps({ name: "Aspirin", smiles: "CC(=O)Oc1ccccc1C(=O)O", nameRevealed: false });
  assert.deepEqual(actions.map((a) => a.label), ["Give me a hint", "Quiz me on this compound", "Next: a similar compound"]);
  for (const a of actions) {
    assert.doesNotMatch(a.text, /Aspirin/i, `Satz verrät den Namen: ${a.text}`);
    assert.match(a.text, /CC\(=O\)Oc1ccccc1C\(=O\)O/);
    assert.match(a.text, /don't|do not/i, "Bitte, nichts vorwegzunehmen, fehlt");
  }
  const open = studyFollowUps({ name: "Aspirin", smiles: "x", nameRevealed: true });
  assert.match(open[0].text, /Aspirin/);
});

test("Reaktion: Mechanismus nur, wenn er aus dem Namen ableitbar ist", () => {
  const fischer = {
    name: "Fischer esterification",
    reactants: [{ name: "acetic acid" }, { name: "ethanol" }],
    products: [{ name: "ethyl acetate" }, { name: "water" }],
    conditions: "H2SO4",
  };
  const a = reactionFollowUps(fischer);
  assert.deepEqual(a.map((x) => x.label), ["Show the mechanism", "Explain this reaction"]);
  assert.match(a[0].text, /Fischer esterification mechanism for acetic acid and ethanol/);
  assert.match(a[1].text, /acetic acid \+ ethanol → ethyl acetate \+ water/);
  const plain = reactionFollowUps({ name: "", reactants: [{ name: "" }], products: [{ name: "" }], request: { reactants: ["CCO"], products: ["CC=O"] } });
  assert.deepEqual(plain.map((x) => x.label), ["Explain this reaction"]);
  assert.match(plain[0].text, /CCO → CC=O/);
});

test("Mechanismus: aktueller Schritt bzw. Übersicht, dazu Quiz", () => {
  const data = { name: "SN2: 2-bromobutane + cyanide", steps: [{ label: "Start" }, { label: "Transition state" }, { label: "Product" }] };
  const step = mechanismFollowUps(data, { mode: "step", step: 1 });
  assert.equal(step[0].label, "Explain this step");
  assert.match(step[0].text, /step 2 of 3/);
  assert.match(step[0].text, /Transition state/);
  assert.equal(step[1].label, "Quiz me on this mechanism");
  const overview = mechanismFollowUps(data, { mode: "overview", step: 0 });
  assert.equal(overview[0].label, "Explain this mechanism");
});

// Energieprofil (11.12.2026): nur für die Familien, für die generate_energy_profile
// eine Vorlage hat (sn1_e1, sn2_e2) — Fischer-Veresterung hat keine.
test("Mechanismus: Knopf „Energy profile“ nur für SN1 und SN2", () => {
  const steps = [{ label: "Start" }, { label: "Carbocation" }, { label: "Product" }];
  const sn1 = mechanismFollowUps({ name: "SN1: tert-butyl bromide + water", reaction_type: "sn1", steps }, { mode: "overview", step: 0 });
  const e1 = sn1.find((a) => a.id === "energy");
  assert.equal(e1?.label, "Energy profile");
  assert.match(e1.text, /energy profile/);
  assert.match(e1.text, /SN1: tert-butyl bromide \+ water/);
  assert.match(e1.text, /two steps via a carbocation/);
  const sn2 = mechanismFollowUps({ name: "SN2: 2-bromobutane + cyanide", reaction_type: "sn2", steps }, { mode: "step", step: 1 });
  const e2 = sn2.find((a) => a.id === "energy");
  assert.match(e2?.text ?? "", /one concerted step/);
  const fischer = mechanismFollowUps({ name: "Fischer esterification", reaction_type: "fischer_ester", steps }, { mode: "overview", step: 0 });
  assert.equal(fischer.find((a) => a.id === "energy"), undefined);
  assert.equal(mechanismFollowUps({ name: "x", steps }, { mode: "overview", step: 0 }).find((a) => a.id === "energy"), undefined);
});

test("Spektrum, DC, Diagramm, Protein: je ein schlichter Knopf", () => {
  assert.match(spectrumFollowUps({ spectrum_type: "IR", name: "Aspirin" })[0].text, /IR spectrum of Aspirin/);
  assert.match(tlcFollowUps({ name: "Reaction control", lanes: [{ name: "SM" }, { name: "P" }] })[0].text, /TLC/);
  assert.match(plotFollowUps({ name: "Titration of acetic acid" })[0].text, /Titration of acetic acid/);
  assert.match(proteinFollowUps({ name: "Trastuzumab" })[0].text, /Trastuzumab/);
  // U5-Befund 12.11.2026: der Strukturvergleich ist kein „plot“
  const cmp = plotFollowUps({ name: "Ibuprofen vs. naproxen", subtitle: "Structure comparison — differences highlighted, shared scaffold neutral" })[0];
  assert.equal(cmp.label, "Explain the differences");
  assert.match(cmp.text, /Ibuprofen vs\. naproxen/);
  assert.doesNotMatch(cmp.text, /plot/);
  assert.deepEqual(proteinFollowUps({ name: "" }), []);
});

// Etappe 2 (16.11.2026): eine Weiter-Zeile für die Batch-Übersicht.
import { batchFollowUps } from "./followUps.js";

test("batchFollowUps: Vergleich nur für 2–4 Stoffe (compare_molecules), Quiz und Gruppen immer", () => {
  const mols = (n) => Array.from({ length: n }, (_, i) => ({ name: `stoff${i + 1}` }));
  const three = batchFollowUps(mols(3));
  assert.deepEqual(three.map((a) => a.id), ["compare", "groups", "quiz"]);
  assert.match(three[0].text, /stoff1, stoff2 and stoff3/);
  const six = batchFollowUps(mols(6));
  assert.deepEqual(six.map((a) => a.id), ["groups", "quiz"]);
  assert.deepEqual(batchFollowUps(mols(1)).map((a) => a.id), ["groups", "quiz"]);
  assert.deepEqual(batchFollowUps([]), []);
  // Ohne Namen trägt der SMILES den Stoff.
  assert.match(batchFollowUps([{ properties: { smiles: "CCO" } }, { name: "x" }])[0].text, /CCO and x/);
});

// --- Vier neue Familien (11.12.2026): E2, E1, HX-Addition, basische Esterhydrolyse ---------

// Propen C0H3–C1H=C2H2 im Bindungsabstand 10, Hybridisierung wie im Payload
const PROPENE = [
  { idx: 0, el: "C", x: 0, y: 0, hCount: 3 },
  { idx: 1, el: "C", x: 10, y: 0, hCount: 1 },
  { idx: 2, el: "C", x: 15, y: 8.66, hCount: 2 },
];
const PROPENE_HYB = [
  { name: "sp³", atomIndices: [0], count: 1 },
  { name: "sp²", atomIndices: [1, 2], count: 2 },
];

test("Mechanismus: Alken (Kohlenwasserstoff, eine C=C) → HX-Addition", () => {
  assert.equal(mechanismFor([], PROPENE, PROPENE_HYB)?.type, "addition_hx");
  // Ethen: ein primäres Kation — der Server lehnt ab, also kein Knopf
  const ethene = PROPENE.slice(1).map((a) => ({ ...a, hCount: 2 }));
  assert.equal(mechanismFor([], ethene, [{ name: "sp²", atomIndices: [1, 2], count: 2 }]), null);
  // Heteroatom im Molekül (Enolether, Allylverbindungen): kein Knopf
  const ether = [...PROPENE, { idx: 3, el: "O", x: -5, y: 8.66, hCount: 0 }];
  assert.equal(mechanismFor([], ether, PROPENE_HYB), null);
  // Zwei C=C (Butadien): konjugiert, kein Knopf
  const diene = [...PROPENE, { idx: 3, el: "C", x: -5, y: 8.66, hCount: 2 }];
  assert.equal(mechanismFor([], diene, [{ name: "sp²", atomIndices: [0, 1, 2, 3], count: 4 }]), null);
  // Ohne Hybridisierung (Datenblatt) nicht prüfbar: kein Knopf
  assert.equal(mechanismFor([], PROPENE, undefined), null);
});

test("Mechanismus: Alkylester → basische Esterhydrolyse", () => {
  // Ethylacetat: C0–C1(=O2)–O3–C4–C5
  const atoms = [
    { idx: 0, el: "C", x: 0, y: 0, hCount: 3 },
    { idx: 1, el: "C", x: 10, y: 0, hCount: 0 },
    { idx: 2, el: "O", x: 15, y: 8.66, hCount: 0 },
    { idx: 3, el: "O", x: 15, y: -8.66, hCount: 0 },
    { idx: 4, el: "C", x: 25, y: -8.66, hCount: 2 },
    { idx: 5, el: "C", x: 30, y: 0, hCount: 3 },
  ];
  const ester = [{ name: "Ester", atomIndices: [0, 1, 2, 3, 4], count: 1 }];
  assert.equal(mechanismFor(ester, atoms)?.type, "ester_hydrolysis_base");
  // Zwei Estergruppen: offen, welche — kein Knopf
  assert.equal(mechanismFor([{ ...ester[0], count: 2 }], atoms), null);
  // Arylester (Alkoxy-C aromatisch): der Server zeichnet nur Alkylester
  const aryl = [...ester, { name: "Aromat", atomIndices: [4, 5], count: 1 }];
  assert.equal(mechanismFor(aryl, atoms), null);
  // Vinylacetat: das Alkoxy-C ist sp² (drei Partner) — der Server verlangt ein sp³-C
  const vinyl = atoms.map((a) => (a.idx === 4 ? { ...a, hCount: 1 } : a.idx === 5 ? { ...a, hCount: 2 } : a));
  assert.equal(mechanismFor(ester, vinyl), null);
});

test("Mechanismus: Halogenid mit β-H bekommt zusätzlich E2", () => {
  const halide = [{ name: "Halogenid", atomIndices: [1, 2], count: 1 }];
  assert.equal(eliminationFor(halide, chain("Br", 2))?.type, "e2");
  assert.equal(eliminationFor(halide, TERT_BUTYL_CL)?.type, "e2");
  // Brommethan: kein β-C
  const methyl = [{ idx: 1, el: "C", x: 10, y: 0, hCount: 3 }, { idx: 2, el: "Br", x: 20, y: 0, hCount: 0 }];
  assert.equal(eliminationFor(halide, methyl), null);
  // β-C ohne H (Neopentyl-Typ: das Nachbar-C ist quartär)
  const neo = chain("Br", 2).map((a) => (a.idx === 0 ? { ...a, hCount: 0 } : a));
  assert.equal(eliminationFor(halide, neo), null);
  assert.equal(eliminationFor(halide, chain("F", 2)), null);
  const actions = moleculeFollowUps({ name: "2-bromopropane", smiles: "CC(C)Br", groups: halide, atoms: chain("Br", 2) });
  const e2 = actions.find((a) => a.id === "elimination");
  assert.equal(e2?.label, "E2 mechanism");
  assert.match(e2.text, /E2 elimination of 2-bromopropane with ethoxide/);
  assert.equal(actions.find((a) => a.id === "mechanism")?.label, "SN2 mechanism");
});

test("Mechanismus aus dem Reaktionsnamen: die neuen Familien", () => {
  assert.equal(mechanismFromReactionName("E2 elimination")?.type, "e2");
  assert.equal(mechanismFromReactionName("Dehydrohalogenation (E1)")?.type, "e1");
  assert.equal(mechanismFromReactionName("Markovnikov addition of HBr")?.type, "addition_hx");
  assert.equal(mechanismFromReactionName("Hydrohalogenation")?.type, "addition_hx");
  assert.equal(mechanismFromReactionName("Saponification of ethyl acetate")?.type, "ester_hydrolysis_base");
  assert.equal(mechanismFromReactionName("Basic ester hydrolysis")?.type, "ester_hydrolysis_base");
  assert.equal(mechanismFromReactionName("(E)-2-butene isomerisation"), null);
  assert.equal(mechanismFromReactionName("Diels–Alder reaction"), null);
});

test("Mechanismus: E2 heißt wie SN2 konzertiert; Energieprofil für E1 und E2, nicht für HX-Addition und Verseifung", () => {
  const steps = [{ label: "Reactants" }, { label: "Products" }];
  const e2 = mechanismFollowUps({ name: "E2", reaction_type: "e2", steps }, { mode: "step", step: 0 });
  assert.equal(e2[0].label, "Explain this view");
  assert.match(e2.find((a) => a.id === "energy")?.text ?? "", /E2: one concerted step/);
  const e1 = mechanismFollowUps({ name: "E1", reaction_type: "e1", steps }, { mode: "overview", step: 0 });
  assert.match(e1.find((a) => a.id === "energy")?.text ?? "", /E1: two steps via a carbocation/);
  for (const rt of ["addition_hx", "ester_hydrolysis_base"]) {
    const a = mechanismFollowUps({ name: rt, reaction_type: rt, steps }, { mode: "overview", step: 0 });
    assert.equal(a.find((x) => x.id === "energy"), undefined, rt);
  }
});

// Lernmodus im Mechanismus-Panel (11.12.2026): verdeckt nur der Hinweis-Knopf, dessen Satz die Lösung
// nicht nennt (die Nachricht steht sichtbar im Chat); aufgedeckt wieder „Explain this step“.
test("Mechanismus im Lernmodus: Hinweis ohne Lösung, aufgedeckt Erklärung", () => {
  const data = { name: "SN1: tert-butyl chloride + water", reaction_type: "sn1",
    steps: [{ label: "Reactants" }, { label: "Leaving group departs" }, { label: "Products" }] };
  const covered = mechanismFollowUps(data, { mode: "practice", step: 1, revealed: [0] });
  assert.deepEqual(covered.map((a) => a.label), ["Give me a hint for this step"]);
  assert.match(covered[0].text, /step 2 of 3/);
  assert.match(covered[0].text, /SN1: tert-butyl chloride \+ water/);
  assert.match(covered[0].text, /hint/);
  assert.match(covered[0].text, /[Dd]on't/);
  assert.doesNotMatch(covered[0].text, /Leaving group departs/);
  const open = mechanismFollowUps(data, { mode: "practice", step: 1, revealed: [0, 1] });
  assert.equal(open[0].label, "Explain this step");
  assert.match(open[0].text, /Leaving group departs/);
  const sn2 = mechanismFollowUps({ ...data, reaction_type: "sn2" }, { mode: "practice", step: 0, revealed: [] });
  assert.equal(sn2[0].label, "Give me a hint for this view");
});
