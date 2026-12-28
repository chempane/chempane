import assert from "node:assert/strict";
import { test } from "node:test";

import { decimals, differences, general, inOrder, parsePoints, pointAt, pointsStatus, span } from "./plotPoints.js";
import { plotFollowUps, spectrumFollowUps } from "./followUps.js";

const xml = (t) => t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const svg = (data) => `<svg viewBox="0 0 720 468"><desc id="chempane-points">${xml(typeof data === "string" ? data : JSON.stringify(data))}</desc></svg>`;
const P = (id, kind, label, text, at, rest = {}) => ({ id, kind, label, text, at, ...rest });
const titration = { v: 1, plot: "titration", x: { name: "Titrant volume", unit: "mL" }, y: { name: "pH", unit: "" },
  delta: [{ of: "x", symbol: "ΔV" }, { of: "y", symbol: "ΔpH", digits: 2 }],
  points: [P("buffer1", "buffer", "Buffer point 1", "12.5 mL · pH = pKa1 = 3.13", [123, 334], { x: 12.5, y: 3.13 }),
    P("ep1", "equivalence", "EP 1", "25 mL · pH 3.95", [196, 311], { x: 25, y: 3.95 }),
    P("ep2", "equivalence", "EP 2", "50 mL · pH 5.58", [342, 265], { x: 50, y: 5.58 }),
    P("ep3", "equivalence", "EP 3", "75 mL · pH 9.40", [489, 159], { x: 75, y: 9.4 })] };
const energy = (extra = {}) => ({ v: 1, plot: "energy", x: { name: "Reaction coordinate", unit: "" }, y: { name: "Potential energy E", unit: "kJ/mol" },
  delta: [{ of: "y", symbol: "ΔE", sig: 4 }], points: [
    P("p1", "reactants", "Reactants", "0 kJ/mol", [100, 300], { y: 0 }), P("p2", "ts", "TS1", "85 kJ/mol", [200, 100], { y: 85 }),
    P("p3", "products", "Products", "−40 kJ/mol", [300, 380], { y: -40 })], ...extra });
const block = (data) => parsePoints(svg(data));
const pick = (b, ...ids) => ids.map((id) => b.points.find((p) => p.id === id));

test("parsePoints: Fremdtext bleibt Text", () => {
  const nasty = '</desc><script>alert(1)</script> & " $x$ ]]> &lt; Übung';
  const b = block({ ...titration, points: [P("a", "peak", nasty, "1", [1, 2])] });
  assert.equal(b.points[0].label, nasty);
});

test("parsePoints: fehlend, kaputt oder neuer heißt keine Punkte, nie ein Fehler", () => {
  const with_ = (points) => ({ ...titration, points });
  const p = titration.points[0];
  for (const bad of ["{kaputt", "null", "[]", "3", { ...titration, v: 2 }, { v: 1 }, with_([]), with_("x"), with_([null]), with_([{ ...p, id: "" }]),
    with_([{ ...p, label: 3 }]), with_([{ ...p, text: undefined }]), with_([{ ...p, at: [1] }]), with_([{ ...p, at: [1, "2"] }]),
    with_([{ ...p, at: [null, 2] }]), with_([p, p]), with_(Array.from({ length: 201 }, (_, i) => ({ ...p, id: `p${i}` })))]) {
    assert.equal(block(bad), null, JSON.stringify(bad).slice(0, 80));
  }
  for (const none of ["", null, undefined, "<svg></svg>", '<svg><desc id="chempane-readout">{}</desc></svg>']) assert.equal(parsePoints(none), null);
  const bare = block({ v: 1, points: [P("a", undefined, "A", "1", [1, 2])] });
  assert.deepEqual([bare.x, bare.delta, bare.schematic], [{ name: "", unit: "" }, [], false], "nur v, id, label, text und at sind zugesagt");
  assert.equal(pointsStatus(bare, bare.points), "A · 1");
});

test("Differenz aus den angezeigten Zahlen, mit deren Stellen", () => {
  const b = block(titration);
  assert.deepEqual(differences(b, pick(b, "ep2", "ep1")), ["ΔV 25 mL", "ΔpH 1.63"], "die Klickreihenfolge zählt nicht");
  assert.deepEqual(differences(b, pick(b, "buffer1", "ep1")), ["ΔV 12.5 mL", "ΔpH 0.82"]);
  assert.deepEqual(differences(b, pick(b, "ep1")), []);
  assert.deepEqual(differences(b, pick(b, "ep1", "ep2", "ep3")), []);
  const nmr = block({ ...titration, plot: "spectrum_nmr_1h", x: { name: "δ", unit: "ppm" }, delta: [{ of: "x", symbol: "Δ" }],
    points: [P("a", "peak", "A", "7.26 ppm", [1, 2], { x: 7.26 }), P("b", "peak", "B", "7.24 ppm", [3, 2], { x: 7.24 }), P("c", "peak", "C", "−0.05 ppm", [3, 2], { x: -0.05 })] });
  assert.deepEqual(differences(nmr, nmr.points.slice(0, 2)), ["Δ 0.02 ppm"], "7.26 − 7.24 ohne Rundungsrest");
  assert.equal(span(nmr, nmr.points), "−0.05 to 7.26 ppm");
});

test("Energie: Vorzeichen folgt dem Verlauf, vier Stellen wie im Bild", () => {
  const b = block(energy());
  assert.deepEqual(differences(b, pick(b, "p2", "p1")), ["ΔE 85 kJ/mol"]);
  assert.equal(pointsStatus(b, pick(b, "p3", "p1")), "Reactants → Products · ΔE −40 kJ/mol");
  assert.equal(pointsStatus(b, b.points), "3 points selected · −40 to 85 kJ/mol");
  const same = block(energy({ points: energy().points.map((p) => ({ ...p, y: 5 })) }));
  assert.deepEqual(differences(same, same.points.slice(0, 2)), ["ΔE 0 kJ/mol"]);
});

test("Vorlage ohne Zahlen: keine Differenz, der Satz sagt schematisch", () => {
  const b = block(energy({ schematic: true, delta: undefined, y: { name: "Potential energy E", unit: "" },
    points: energy().points.map(({ y: _, ...p }) => ({ ...p, text: "schematic" })) }));
  assert.deepEqual(differences(b, pick(b, "p1", "p2")), []);
  assert.equal(pointsStatus(b, pick(b, "p1", "p2")), "Reactants → TS1 · schematic, no energy values");
  assert.equal(pointsStatus(b, b.points), "3 points selected");
  const [ask] = plotFollowUps({ name: "SN1" }, { block: b, chosen: pick(b, "p1", "p2"), note: "" });
  assert.match(ask.text, /^Compare Reactants and TS1 in the schematic energy profile "SN1"\. The diagram carries no energy values\. What does this barrier mean/);
});

test("Dosisverhältnis kommt fertig vom Server", () => {
  const b = block({ ...titration, plot: "dose_response", delta: [{ symbol: "Dose ratio r", text: "11.3" }],
    points: [P("ec50", "ec50", "EC50", "12.345 nM", [1, 2], { x: 12.345, y: 50 }), P("ec50-shifted", "ec50", "EC50 with antagonist", "140 nM", [3, 2], { x: 140, y: 50 })] });
  assert.equal(pointsStatus(b, [...b.points].reverse()), "EC50, EC50 with antagonist · Dose ratio r = 11.3");
});

// Erwartet: Ausgabe von Python 3.13, f"{v:.4g}"
test("general rundet wie Pythons .4g, auch bei genau halben Werten", () => {
  const python = { 85: "85", 34.44: "34.44", 1234.5: "1234", 1235.5: "1236", 0.30000000000000004: "0.3", 99.995: "100", 9999.5: "1e+04", 12345: "1.234e+04",
    123456: "1.235e+05", 0.00012345: "0.0001234", 0.000012345: "1.234e-05", 2.5e-7: "2.5e-07", 1000: "1000", 1e10: "1e+10", 0.5: "0.5" };
  for (const [v, text] of Object.entries(python)) {
    assert.equal(general(Number(v), 4), text.replace("-", "−"), v);
    assert.equal(general(-Number(v), 4), `−${text.replace("-", "−")}`);
  }
  assert.equal(general(0, 4), "0");
  assert.equal(general(-0, 4), "0");
});

test("decimals zählt die angezeigten Stellen", () => {
  assert.deepEqual([25, 12.5, 3.13, 1e-7, 1.5e-7, 1e21, 0].map(decimals), [0, 1, 2, 7, 8, 0, 0]);
});

test("pointAt: nächster Punkt im Umkreis, beim Massenspektrum der ganze Balken", () => {
  const b = block(titration);
  assert.equal(pointAt(b, { x: 200, y: 315 }, 14).id, "ep1");
  assert.equal(pointAt(b, { x: 200, y: 340 }, 14), null);
  assert.equal(pointAt(b, { x: 200, y: 400 }, 14, true).id, "ep1");
  assert.equal(pointAt(b, { x: 200, y: 200 }, 14, true), null, "über dem Balken ist nichts");
  assert.equal(pointAt(null, { x: 1, y: 1 }, 14), null);
});

test("inOrder: gleiche x bleiben in der Reihenfolge des Diagramms", () => {
  const b = block({ ...titration, points: titration.points.map((p) => ({ ...p, x: 1 })) });
  assert.deepEqual(inOrder(b, [...b.points].reverse()).map((p) => p.id), ["buffer1", "ep1", "ep2", "ep3"]);
});

test("Satz je Diagrammtyp: Punkte, Werte, Differenz und die passende Frage", () => {
  const t = block(titration);
  const ask = (b, ids, data = { name: "Citric acid" }, note = "") => plotFollowUps(data, { block: b, chosen: pick(b, ...ids), note })[0];
  assert.equal(ask(t, ["ep3"]).text, 'Explain EP 3 (75 mL · pH 9.40) in the titration curve "Citric acid". Why is the pH at this equivalence point not 7?');
  assert.equal(ask(t, ["ep2", "ep1"], undefined, "gap").text, 'Compare EP 1 (25 mL · pH 3.95) and EP 2 (50 mL · pH 5.58) in the titration curve "Citric acid". '
    + 'ΔV 25 mL, ΔpH 1.63 from EP 1 to EP 2. I labelled them "gap". Why does the pH differ between these equivalence points?');
  assert.equal(ask(t, ["ep1", "ep2"]).label, "Compare these two points");
  assert.match(ask(t, ["buffer1"]).text, /Why does the solution buffer here/);
  const e = block(energy());
  assert.match(ask(e, ["p2", "p1"]).text, /ΔE 85 kJ\/mol from Reactants to TS1\. What does this barrier mean for the rate/);
  assert.match(ask(e, ["p1", "p3"]).text, /overall change/);
  const ir = block({ ...titration, plot: "spectrum_ir", x: { name: "Wavenumber", unit: "cm⁻¹" }, delta: [{ of: "x", symbol: "Δ" }],
    points: [P("a", "peak", "C=O", "1740 cm⁻¹", [1, 2], { x: 1740 }), P("b", "peak", "1240 cm⁻¹", "1240 cm⁻¹", [3, 2], { x: 1240 })] });
  const [two] = spectrumFollowUps({ name: "Ester", spectrum_type: "ir" }, "", "", { block: ir, chosen: ir.points });
  assert.equal(two.text, 'Compare 1240 cm⁻¹ and C=O (1740 cm⁻¹) in the schematic IR spectrum "Ester". Δ 500 cm⁻¹. '
    + "What distinguishes these two signals, and which structural features cause them?");
  assert.equal(two.label, "Compare these two signals");
  assert.equal(plotFollowUps({ name: "" }, { block: t, chosen: pick(t, "ep1"), note: "" }).length, 1, "auch ohne Namen des Diagramms");
});

test("Energie: Produkte stehen am Ende, auch hinter dem katalysierten Weg", () => {
  const base = energy(), cat = [P("cat2", "ts", "Cat. TS1", "55 kJ/mol", [150, 170], { y: 55, group: "catalyzed" })];
  const b = block({ ...base, points: [...base.points, ...cat] });
  assert.equal(pointsStatus(b, pick(b, "p3", "cat2")), "Cat. TS1 → Products · ΔE −95 kJ/mol");
  assert.equal(pointsStatus(b, pick(b, "cat2", "p1")), "Reactants → Cat. TS1 · ΔE 55 kJ/mol");
  assert.equal(pointsStatus(b, pick(b, "cat2", "p2")), "TS1 → Cat. TS1 · ΔE −30 kJ/mol", "zwei Wege: erst ohne, dann mit Katalysator");
});
