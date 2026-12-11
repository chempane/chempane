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

const ASPIRIN_GROUPS = [
  { name: "Ester", atomIndices: [0, 1, 2], count: 1, color: "#d35400" },
  { name: "Carbonsäure", atomIndices: [3, 4, 5], count: 1, color: "#e74c3c" },
  { name: "Aromat", atomIndices: [6, 7, 8, 9, 10, 11], count: 1, color: "#2980b9" },
];

// Welche Mechanismen lieferbar sind, rechnet der Server (followUpMechanisms im Payload,
// mechanism_substrate.follow_up_mechanisms); ob er für echte Stoffe recht hat, prüft
// tests/test_mechanism_follow_ups.py. Hier nur: Liste → Knopf und Satz.
test("Mechanismus: nur aus der Serverliste, sonst kein Knopf", () => {
  assert.equal(mechanismFor(undefined), null);
  assert.equal(mechanismFor([]), null);
  assert.equal(mechanismFor(["unbekannt"]), null);
  assert.deepEqual(mechanismFor(["fischer_ester:acid"]), { type: "fischer_ester", role: "acid" });
  assert.deepEqual(mechanismFor(["fischer_ester:alcohol"]), { type: "fischer_ester", role: "alcohol" });
  assert.deepEqual(mechanismFor(["ester_hydrolysis_base"]), { type: "ester_hydrolysis_base", role: "ester" });
  assert.deepEqual(mechanismFor(["addition_hx"]), { type: "addition_hx", role: "alkene" });
  assert.equal(eliminationFor(undefined), null);
  assert.equal(eliminationFor(["sn2"]), null);
  assert.equal(eliminationFor(["sn2", "e2"])?.type, "e2");
});

test("Mechanismus: Reihenfolge — Säure vor Alkohol vor SN2 vor SN1 vor Ester vor Alken", () => {
  assert.equal(mechanismFor(["addition_hx", "fischer_ester:alcohol", "fischer_ester:acid"])?.role, "acid");
  assert.equal(mechanismFor(["sn1", "fischer_ester:alcohol"])?.role, "alcohol");
  assert.equal(mechanismFor(["sn1", "sn2", "e2"])?.type, "sn2");
  assert.equal(mechanismFor(["addition_hx", "ester_hydrolysis_base", "sn1"])?.type, "sn1");
  assert.equal(mechanismFor(["addition_hx", "ester_hydrolysis_base"])?.type, "ester_hydrolysis_base");
});

test("Mechanismus: Gruppen allein bringen keinen Knopf (Dichlormethan, Bernsteinsäure)", () => {
  // Vorher geschätzt aus Gruppen und Atomabständen: SN2 für CH2Cl2, Fischer für eine
  // Disäure — beides lehnt der Server ab. Ohne Serverliste bleibt der Knopf weg.
  const halide = [{ name: "Halogenid", atomIndices: [0, 1, 2], count: 2 }];
  const dcm = moleculeFollowUps({ name: "Dichloromethane", smiles: "ClCCl", groups: halide, mechanisms: [] });
  assert.ok(!dcm.some((a) => a.id === "mechanism" || a.id === "elimination"));
  const acid = [{ name: "Carbonsäure", atomIndices: [0, 1, 2, 5, 6, 7], count: 2 }];
  const succinic = moleculeFollowUps({ name: "Succinic acid", smiles: "OC(=O)CCC(=O)O", groups: acid });
  assert.ok(!succinic.some((a) => a.id === "mechanism"));
});

test("Molekül ohne Auswahl: Struktur erklären, Mechanismus, IR, Vergleich, Quiz", () => {
  const actions = moleculeFollowUps({ name: "Aspirin", smiles: "CC(=O)Oc1ccccc1C(=O)O", groups: ASPIRIN_GROUPS,
    mechanisms: ["fischer_ester:acid"] });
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
    name: "Aspirin", smiles: "x", groups: ASPIRIN_GROUPS, pinned: { kind: "group", name: "Ester" },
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
  const actions = moleculeFollowUps({ name: "", smiles, groups: [] });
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

test("Mechanismus: Sätze für HX-Addition, Verseifung, SN1 und E2 nennen ihren Partner", () => {
  const texts = (mechanisms, name) => moleculeFollowUps({ name, smiles: "x", groups: [], mechanisms })
    .filter((a) => a.id === "mechanism" || a.id === "elimination");
  const [hx] = texts(["addition_hx"], "Propene");
  assert.equal(hx.label, "HBr addition mechanism");
  assert.equal(hx.text, "Show me the mechanism of the addition of HBr to Propene, step by step.");
  const [sap] = texts(["ester_hydrolysis_base"], "ethyl acetate");
  assert.equal(sap.label, "Saponification mechanism");
  assert.match(sap.text, /hydrolysis \(saponification\) of ethyl acetate with hydroxide/);
  const [sn1, e2] = texts(["sn1", "e2"], "tert-butyl chloride");
  assert.equal(sn1.label, "SN1 mechanism");
  assert.match(sn1.text, /SN1 mechanism of tert-butyl chloride in water/);
  assert.equal(e2.label, "E2 mechanism");
  assert.match(e2.text, /E2 elimination of tert-butyl chloride with ethoxide/);
  const [sn2] = texts(["sn2"], "2-bromopropane");
  assert.equal(sn2.label, "SN2 mechanism");
  assert.match(sn2.text, /SN2 mechanism of 2-bromopropane with hydroxide/);
  const [alc] = texts(["fischer_ester:alcohol"], "ethanol");
  assert.match(alc.text, /Fischer esterification mechanism for acetic acid with ethanol/);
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
