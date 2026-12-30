// Auswahl-Baustein in den vier Panels (W22): Klick wählt aus, Markierung im Bild, Statuszeile, gesendeter Satz,
// Kontext vor Nachricht, eigene Beschriftung, Escape hebt auf. Echte Pixel und WebGL prüft src/host/protein-tools.e2e.mjs.
import assert from "node:assert/strict";
import { afterEach, beforeEach, test } from "node:test";
import React, { act } from "react";

import MoleculeView from "../MoleculeView";
import PlotView from "../PlotView";
import ProteinView, { viewerDeps } from "../ProteinView";
import SpectrumView from "../SpectrumView";
import TlcView from "../TlcView";
import { AppContext } from "../AppContext";
import { ModelContextProvider } from "../ModelContext";
import { IDENTITY } from "../protein/camera.js";
import { installPlotTools } from "../utils/plotReadout.js";
import { MOLECULE, lookupSuccess } from "./fixtures.mjs";
import { buttonByText, click, render, textOf } from "./harness.mjs";

const tick = (ms = 0) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const CAPS = { message: { text: {} }, updateModelContext: { text: {}, image: {} } };

let rect;
beforeEach(() => {
  rect = Element.prototype.getBoundingClientRect;
  Element.prototype.getBoundingClientRect = () => ({ left: 0, top: 0, width: 400, height: 200, right: 400, bottom: 200, x: 0, y: 0 });
});
// Auch nach einem gescheiterten Test abräumen: Ein stehengebliebenes Panel hört sonst weiter auf Escape
const open = new Set();
afterEach(() => {
  try { for (const unmount of [...open]) unmount(); } finally { Element.prototype.getBoundingClientRect = rect; }
});

function mount(View, data, caps = CAPS) {
  const log = [];
  let told = ""; // der Host behält nur den letzten Kontext
  const app = {
    getHostCapabilities: () => caps,
    sendToolListChanged: async () => {},
    callServerTool: async () => ({ isError: true }),
    updateModelContext: async (p) => (log.push(["context", p.content[0].text]), (told = p.content[0].text), {}),
    sendMessage: async (p) => (log.push(["message", p.content[0].text]), {}),
  };
  installPlotTools(app);
  const tree = (d) => React.createElement(AppContext.Provider, { value: app },
    React.createElement(ModelContextProvider, { app, delay: 0 }, React.createElement(View, { data: d })));
  const view = render(tree(data));
  const c = view.container;
  const unmount = () => { if (open.delete(unmount)) view.unmount(); };
  open.add(unmount);
  return {
    ...view, unmount, app, log,
    async show(next) { view.rerender(tree(next)); await tick(); await tick(5); },
    chip: (text) => [...c.querySelectorAll("button.select-chip")].find((b) => textOf(b).startsWith(text)),
    status: () => textOf(c.querySelector(".selection-status .selection-text")),
    question: () => c.querySelector("[data-testid='continue-row'] button"),
    escape: () => act(async () => { document.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true })); }),
    async label(text) {
      const input = c.querySelector("input.selection-note");
      await act(async () => {
        Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set.call(input, text);
        input.dispatchEvent(new window.Event("input", { bubbles: true }));
      });
    },
    async ask() {
      await tick(5);
      log.length = 0;
      await click(this.question());
      assert.deepEqual(log.map(([k]) => k).slice(-1), ["message"]);
      return log.at(-1)[1];
    },
    context: async () => { await tick(5); return told; },
  };
}

// --- Protein -----------------------------------------------------------------------------------

const b64 = (Typed, values) => Buffer.from(new Typed(values).buffer).toString("base64");
const seg = (n, x0, ss, r) => ({ ss, r,
  ca: b64(Int16Array, Array.from({ length: n }, (_, i) => [x0 + 15 * i, Math.round(23 * Math.cos(i * 1.75)), Math.round(23 * Math.sin(i * 1.75))]).flat()) });
const PROTEIN = {
  type: "protein", name: "demo protein", remote: true, files: {},
  protein: { title: "Demo protein", subtitle: "PDB 9XYZ", source: "pdb", identifier: "9XYZ", colorBy: "ss", chains: [
    { id: "A", label: "chain A", color: "#0072B2", segments: [seg(20, -200, "CCEEEEEECCCEEEEECCCC", [[4, 20]]), seg(8, 200, "HHHHHHCC", [[35, 8]])] },
    { id: "B", label: "chain B", color: "#E69F00", segments: [seg(8, 100, "CEEEEECC", [[1, 8]])] },
  ] },
};
const HOT = "#c2188f";

async function protein(data = PROTEIN, { broken = false, caps } = {}) {
  const original = { ...viewerDeps };
  const scene = {};
  let view = { turn: IDENTITY, zoom: 1, pan: [0, 0] };
  viewerDeps.createRibbon = async (host, s, options) => {
    if (broken) throw new Error("no WebGL2 context");
    Object.assign(scene, { colors: s.colors, options });
    options.onDraw((p) => [400 + p[0], 250 - p[1]], 800, 500);
    return { dispose() {}, intro() {}, setBackground() {}, resetView() {}, async setStyle() {},
      async setColors(c) { scene.colors = c; options.onDraw((p) => [400 + p[0], 250 - p[1]], 800, 500); },
      getView: () => view, setView: async (v) => { view = v; }, framing: () => view, idle: async () => true,
      picture: () => ({ url: "data:image/jpeg;base64,UElD", width: 10, height: 6 }) };
  };
  const warn = console.warn;
  if (broken) console.warn = () => {};
  const p = mount(ProteinView, data, caps);
  await tick();
  await tick(5);
  const c = p.container;
  return {
    ...p, scene,
    hot: () => [...scene.colors].filter(([, v]) => v === HOT).map(([k]) => k),
    labels: () => [...c.querySelectorAll("[data-highlight-label] text")].filter((t) => t.getAttribute("visibility") === "visible").map((t) => t.textContent),
    call: async (name, args) => { let r; await act(async () => { r = await p.app.oncalltool({ name, arguments: args }); }); await tick(5); return r.content[0].text; },
    close() { p.unmount(); Object.assign(viewerDeps, original); console.warn = warn; },
  };
}

test("Protein: Strang anklicken markiert, beschriftet, misst und fragt", async () => {
  const p = await protein();
  try {
    assert.equal(p.status(), "Pick a strand to mark it in the structure");
    assert.deepEqual([...p.container.querySelectorAll("[data-select]")].map(textOf), ["β16–11", "β215–19"]);
    await click(p.chip("β1"));
    assert.equal(p.chip("β1").getAttribute("aria-pressed"), "true");
    assert.deepEqual(p.hot(), ["A:3", "A:4", "A:5", "A:6", "A:7", "A:8"]);
    assert.deepEqual(p.labels(), ["β1 6–11"]);
    assert.match(p.status(), /^β-strand 1 · chain A 6–11 · 6 residues · \d+\.\d Å end to end$/);
    assert.equal(textOf(p.question()), "Explain this strand");
    assert.match(await p.ask(), /residues 6–11 \(β-strand 1\) of demo protein, PDB 9XYZ chain A/);
    await click(p.chip("β2"));
    assert.match(p.status(), /^β1, β2 · chain A · 11 residues · \d+\.\d Å between their middle Cα atoms \(8, 17\)$/);
    assert.match(await p.context(), /Selected by the user: chain A residues 6–11 \(β-strand 1\) and 15–19 \(β-strand 2\)/);
    assert.equal(p.labels().length, 2);
    await click(buttonByText(p.container, "Pin labels"));
    assert.deepEqual(p.labels(), ["β2 15–19"], "gelöst: nur die letzte");
    await p.escape();
    assert.deepEqual([p.hot(), p.labels(), p.status()], [[], [], "Pick a strand to mark it in the structure"]);
    assert.doesNotMatch(await p.context(), /Selected by the user/);
  } finally { p.close(); }
});

test("Protein: Kontext geht vor der Nachricht raus und trägt dieselbe Auswahl", async () => {
  const p = await protein();
  try {
    p.log.length = 0;
    await act(async () => {
      p.chip("β1").dispatchEvent(new window.MouseEvent("click", { bubbles: true }));
    });
    await click(p.question());
    const last = p.log.slice(-2);
    assert.deepEqual(last.map(([k]) => k), ["context", "message"]);
    for (const [, text] of last) assert.match(text, /6–11 \(β-strand 1\)/);
  } finally { p.close(); }
});

test("Protein: alle, Helices, andere Kette, eigene Beschriftung", async () => {
  const p = await protein();
  try {
    await click(p.chip("All strands"));
    assert.equal(p.hot().length, 11);
    assert.equal(p.chip("All strands").getAttribute("aria-pressed"), "true");
    await click(buttonByText(p.container, "Helices"));
    await click(p.chip("α1"));
    assert.match(p.status(), /^β1, β2, α1 · chain A · 17 residues$/);
    await click(buttonByText(p.container, "B"));
    assert.ok(p.chip("β1"), "Kette B hat nur Stränge: die Knöpfe wechseln mit");
    await click(p.chip("β1"));
    assert.match(p.status(), /^β1 \(A\), β2 \(A\), α1 \(A\), β1 \(B\) · 22 residues$/, "erst über Ketten hinweg steht die Kette am Namen");
    assert.match(await p.ask(), /of chain A and residues 2–6 \(β-strand 1\) of chain B in demo protein/);
    await p.label("my \"site\"");
    assert.deepEqual(p.labels(), ["my site"]);
    assert.equal(buttonByText(p.container, "Pin labels"), undefined);
    assert.match(await p.ask(), /I labelled them "my site"\./);
    assert.match(await p.context(), /labelled "my site"/);
    await click(p.chip("Whole protein"));
    assert.deepEqual(p.hot(), []);
    assert.equal(p.chip("Whole protein").getAttribute("aria-pressed"), "true");
  } finally { p.close(); }
});

test("Protein: Auswahl und Claudes Hervorhebung lösen sich ab, „Previous view“ führt sauber zurück", async () => {
  const p = await protein();
  try {
    await click(p.chip("β1"));
    assert.match(await p.call("highlight_residues", { chain: "A", ranges: [{ from: 35, to: 38 }], label: "site" }), /highlighted "site" \(chain A 35–38\)/);
    assert.equal(p.chip("β1").getAttribute("aria-pressed"), "false", "der Knopf behauptet nichts, was nicht im Bild ist");
    assert.equal(p.status(), "Marked by Claude: site · 4 residues");
    assert.match(await p.ask(), /marked part "site" of demo protein, PDB 9XYZ chain A, residues 35–38/);
    await click(p.chip("β2"));
    assert.match(await p.context(), /Selected by the user: chain A residues 15–19/);
    assert.match(await p.call("capture_view", {}), /selected by the user: chain A residues 15–19/);
    await click(buttonByText(p.container, "Previous view"));
    assert.equal(p.status(), "Marked by Claude: site · 4 residues", "Claudes Hervorhebung ist nicht verloren");
    await click(buttonByText(p.container, "Previous view"));
    assert.match(p.status(), /^β-strand 1/, "davor stand die Auswahl des Nutzers");
    assert.match(await p.context(), /Selected by the user: chain A residues 6–11/);
    assert.equal(buttonByText(p.container, "Previous view"), undefined);
    // Dreht Claude nur, überlebt die spätere Auswahl des Nutzers den Weg zurück
    await p.call("rotate_view", { axis: "y", degrees: 40 });
    await click(p.chip("β2"));
    await click(buttonByText(p.container, "Previous view"));
    assert.match(p.status(), /^β1, β2 · chain A/);
  } finally { p.close(); }
});

test("Protein ohne WebGL2: Knöpfe da, Markierung und Beschriftung in der Spur", async () => {
  const p = await protein(PROTEIN, { broken: true });
  try {
    assert.ok(p.container.querySelector("svg[data-backbone]"));
    await click(p.chip("β1"));
    assert.ok([...p.container.querySelectorAll("svg[data-backbone] path")].some((e) => e.getAttribute("stroke") === HOT));
    assert.equal(textOf(p.container.querySelector("svg[data-backbone] [data-mark]")), "β1 6–11");
    assert.match(await p.context(), /Shown as trace.*Selected by the user/s);
    await p.escape();
    assert.equal(p.container.querySelector("[data-mark]"), null);
  } finally { p.close(); }
});

test("Protein: ohne `message` kein Frageknopf, Auswahl geht; hinter dem Schema schweigt sie", async () => {
  const p = await protein({ ...PROTEIN, protein: { ...PROTEIN.protein, scheme: { start: "structure", highlight: "fab", caption: "General IgG1" } } }, { caps: { updateModelContext: { text: {} } } });
  try {
    assert.equal(p.question(), null);
    await click(p.chip("β1"));
    assert.equal(p.hot().length, 6);
    await click(buttonByText(p.container, "Scheme"));
    assert.doesNotMatch(await p.context(), /Selected by the user/);
    assert.ok(p.container.querySelector(".select-panel[data-behind][aria-hidden='true']"));
    await click(buttonByText(p.container, "Structure"));
    assert.match(await p.context(), /Selected by the user/);
  } finally { p.close(); }
});

test("Protein: ein anderer Datensatz erbt keine Auswahl; ohne Nummern keine Knöpfe", async () => {
  const bare = { ...PROTEIN, protein: { ...PROTEIN.protein, chains: PROTEIN.protein.chains.map((c) => ({ ...c, segments: c.segments.map(({ r: _, ...s }) => s) })) } };
  const p = await protein();
  try {
    await click(p.chip("β1"));
    await p.label("site");
    await p.show({ ...PROTEIN, name: "other", protein: { ...PROTEIN.protein, chains: [PROTEIN.protein.chains[0]] } });
    assert.equal(p.status(), "Pick a strand to mark it in the structure");
    assert.deepEqual([p.hot(), p.labels()], [[], []]);
    assert.doesNotMatch(await p.context(), /Selected by|site/);
    await p.show(bare);
    assert.equal(p.container.querySelector(".select-panel"), null);
  } finally { p.close(); }
});

test("Baustein: viele Elemente erst auf Wunsch, Gewähltes bleibt sichtbar", async () => {
  const ss = `C${"EEEECC".repeat(16)}`;
  const p = await protein({ ...PROTEIN, protein: { ...PROTEIN.protein, chains: [{ id: "A", segments: [seg(ss.length, -400, ss, [[1, ss.length]])] }] } });
  try {
    const count = () => p.container.querySelectorAll("[data-select]").length;
    assert.equal(count(), 10);
    await click(buttonByText(p.container, "Show all 16"));
    assert.equal(count(), 16);
    await click(p.chip("β16"));
    await click(buttonByText(p.container, "Show fewer"));
    assert.equal(count(), 11);
    assert.equal(p.chip("β16").getAttribute("aria-pressed"), "true");
  } finally { p.close(); }
});

// --- Spektrum ------------------------------------------------------------------------------------

const readout = { box: [0, 0, 400, 200], x: { label: "Wavenumber [cm⁻¹]", lim: [4000, 0] }, y: { label: "Transmission [%]", lim: [0, 100] },
  series: [{ name: "", color: "#000", x: [4000, 0], y: [100, 0] }] };
const SPECTRUM = { type: "spectrum", spectrum_type: "ir", name: "Aspirin", files: {},
  svg: `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 400 200' width='400' height='200'><desc id="chempane-readout">${JSON.stringify(readout)}</desc></svg>` };

test("Spektrum: Klick hält Wert mit Einheit fest, Satz und Kontext tragen ihn, Clear und Escape lösen", async () => {
  const p = mount(SpectrumView, SPECTRUM);
  const stage = p.container.querySelector(".plot-svg");
  const at = (x) => act(async () => { stage.dispatchEvent(new window.MouseEvent("click", { bubbles: true, clientX: x, clientY: 50 })); });
  assert.match(p.status(), /Click the curve/);
  await at(100);
  assert.equal(p.status(), "3000 cm⁻¹ · Transmission 75 %");
  assert.equal(textOf(p.question()), "Explain this point");
  await p.label("O–H");
  assert.equal(textOf(p.container.querySelector(".plot-note-label")), "O–H");
  assert.match(await p.ask(), /IR spectrum of Aspirin: 3000 cm⁻¹ · Transmission 75 %\. I labelled it "O–H"\./);
  assert.match(await p.context(), /Selected reading: 3000 cm⁻¹ · Transmission 75 %, labelled "O–H" by the user/);
  await click(buttonByText(p.container, "Clear"));
  assert.equal(p.container.querySelector(".plot-readout"), null, "auch im Bild gelöst");
  assert.match(p.status(), /Click the curve/);
  await at(200);
  assert.equal(p.container.querySelector("input.selection-note").value, "", "die Beschriftung galt dem alten Punkt");
  await p.escape();
  assert.equal(p.container.querySelector(".plot-readout"), null);
  assert.equal(textOf(p.question()), "Explain this spectrum");
  p.unmount();
});

test("Spektrum: jeder Weg, der den Punkt löst, löscht auch die eigene Beschriftung", async () => {
  const ways = {
    "erneuter Klick": (stage, at) => at(100),
    "Escape auf der Kurve": (stage) => act(async () => { stage.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true })); }),
    "Escape im Panel": (stage, at, p) => p.escape(),
    Clear: (stage, at, p) => click(buttonByText(p.container, "Clear")),
  };
  for (const [way, release] of Object.entries(ways)) {
    const p = mount(SpectrumView, SPECTRUM);
    const stage = p.container.querySelector(".plot-svg");
    const at = (x) => act(async () => { stage.dispatchEvent(new window.MouseEvent("click", { bubbles: true, clientX: x, clientY: 50 })); });
    await at(100);
    await p.label("O–H");
    await release(stage, at, p);
    assert.match(p.status(), /Click the curve/, `${way}: gelöst`);
    await at(200);
    assert.match(p.status(), /^2000 cm⁻¹/);
    assert.equal(p.container.querySelector("input.selection-note").value, "", `${way}: Feld`);
    assert.equal(Boolean(p.container.querySelector(".plot-note-label")), false, `${way}: Bild`);
    assert.doesNotMatch(await p.ask(), /O–H/, `${way}: Satz`);
    assert.doesNotMatch(await p.context(), /O–H/, `${way}: Kontext`);
    p.unmount();
  }
});

test("Spektrum: ein Klick woandershin nimmt die Beschriftung nicht mit, Pfeiltasten schon", async () => {
  const p = mount(SpectrumView, SPECTRUM);
  const stage = p.container.querySelector(".plot-svg");
  const at = (x) => act(async () => { stage.dispatchEvent(new window.MouseEvent("click", { bubbles: true, clientX: x, clientY: 50 })); });
  await at(100);
  await p.label("O–H");
  await act(async () => { stage.dispatchEvent(new window.KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true, cancelable: true })); });
  assert.match(p.status(), /^2960 cm⁻¹/);
  assert.equal(textOf(p.container.querySelector(".plot-note-label")), "O–H", "zurechtgerückt ist es noch derselbe Punkt");
  await at(200);
  assert.match(p.status(), /^2000 cm⁻¹/);
  assert.equal(p.container.querySelector("input.selection-note").value, "");
  assert.equal(p.container.querySelector(".plot-note-label"), null);
  assert.doesNotMatch(await p.ask(), /O–H/);
});

test("Spektrum und DC: ein neuer Datensatz im selben Panel beginnt ohne Auswahl", async () => {
  const s = mount(SpectrumView, SPECTRUM);
  await act(async () => { s.container.querySelector(".plot-svg").dispatchEvent(new window.MouseEvent("click", { bubbles: true, clientX: 100, clientY: 50 })); });
  await s.show({ ...SPECTRUM, name: "Benzoic acid" });
  assert.match(s.status(), /Click the curve/);
  assert.doesNotMatch(await s.context(), /Selected reading/);
  s.unmount();
  const t = mount(TlcView, TLC);
  await click(t.chip("0.65"));
  await t.show({ ...TLC, name: "Andere Platte" });
  assert.deepEqual(rings(t.container), []);
  assert.match(t.status(), /^Pick a spot/);
  t.unmount();
});

test("Spektrum MS: keine Ablesung, keine Statuszeile, alter Knopf", () => {
  const p = mount(SpectrumView, { ...SPECTRUM, spectrum_type: "ms", svg: "<svg viewBox='0 0 4 2'></svg>" });
  assert.equal(p.container.querySelector(".selection-status"), null);
  assert.equal(textOf(p.question()), "Explain this spectrum");
  p.unmount();
});

// --- Benannte Punkte in Diagrammen (W23) ------------------------------------------------------------

const xml = (data) => JSON.stringify(data).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const plotSvg = (points, curve) => `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 400 200' width='400' height='200'>`
  + `${curve ? `<desc id="chempane-readout">${xml(curve)}</desc>` : ""}${points ? `<desc id="chempane-points">${xml(points)}</desc>` : ""}<text>EP 1</text></svg>`;
const TITRATION_CURVE = { box: [0, 0, 400, 200], x: { label: "Titrant volume [mL]", lim: [0, 100] }, y: { label: "pH", lim: [0, 14] },
  series: [{ name: "", color: "#1a1a1a", x: [0, 100], y: [0, 14] }] };
const TITRATION_POINTS = { v: 1, plot: "titration", x: { name: "Titrant volume", unit: "mL" }, y: { name: "pH", unit: "" },
  delta: [{ of: "x", symbol: "ΔV" }, { of: "y", symbol: "ΔpH", digits: 2 }], points: [
    { id: "ep1", kind: "equivalence", label: "EP 1", text: "25 mL · pH 3.50", at: [100, 150], x: 25, y: 3.5 },
    { id: "ep2", kind: "equivalence", label: "EP 2", text: "50 mL · pH 7.00", at: [200, 100], x: 50, y: 7 },
    { id: "ep3", kind: "equivalence", label: "EP 3", text: "75 mL · pH 10.50", at: [300, 50], x: 75, y: 10.5 }] };
const TITRATION = { type: "plot", name: "Citric acid", subtitle: "Titration curve", files: {}, svg: plotSvg(TITRATION_POINTS, TITRATION_CURVE) };
const ENERGY = { type: "plot", name: "Two steps", files: {}, svg: plotSvg({ v: 1, plot: "energy", x: { name: "Reaction coordinate", unit: "" },
  y: { name: "Potential energy E", unit: "kJ/mol" }, delta: [{ of: "y", symbol: "ΔE", sig: 4 }], points: [
    { id: "p1", kind: "reactants", label: "Reactants", text: "0 kJ/mol", at: [50, 150], y: 0 },
    { id: "p2", kind: "ts", label: "TS1", text: "85 kJ/mol", at: [150, 40], y: 85 }] }) };
const MS = { ...SPECTRUM, spectrum_type: "ms", svg: plotSvg({ v: 1, plot: "spectrum_ms", x: { name: "m/z", unit: "" }, y: { name: "Relative intensity", unit: "%" },
  delta: [{ of: "x", symbol: "Δm/z" }], points: [{ id: "peak1", kind: "peak", label: "m/z 43", text: "m/z 43", at: [100, 20], x: 43 },
    { id: "peak2", kind: "peak", label: "M+", text: "m/z 88", at: [300, 150], x: 88 }] }) };

const marked = (c) => [...c.querySelectorAll("#chempane-points-layer [data-point]")].map((e) => e.getAttribute("data-point"));
const written = (c) => [...c.querySelectorAll("#chempane-points-layer text")].map(textOf);
const plot = (View, data, caps) => {
  const p = mount(View, data, caps);
  const stage = p.container.querySelector(".plot-svg");
  return { ...p, stage,
    tap: (x, y) => act(async () => { stage.dispatchEvent(new window.MouseEvent("click", { bubbles: true, clientX: x, clientY: y })); }),
    key: (k) => act(async () => { stage.dispatchEvent(new window.KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true })); }) };
};

test("Diagramm: Knopf wählt, Markierung am Ort des Punkts, zwei Punkte ergeben die Differenz, Satz und Kontext tragen alles", async () => {
  const p = plot(PlotView, TITRATION);
  assert.equal(p.status(), "Pick a point, or two to compare them");
  await click(p.chip("EP 1"));
  assert.equal(p.chip("EP 1").getAttribute("aria-pressed"), "true");
  const ring = p.container.querySelector("[data-point]");
  assert.deepEqual([ring.getAttribute("cx"), ring.getAttribute("cy")], ["100", "150"]);
  assert.deepEqual(written(p.container), ["EP 1"]);
  assert.equal(p.status(), "EP 1 · 25 mL · pH 3.50");
  assert.match(await p.ask(), /^Explain EP 1 \(25 mL · pH 3\.50\) in the titration curve "Citric acid"\. Why is the pH at this equivalence point not 7\?$/);
  await click(p.chip("EP 3"));
  assert.equal(p.status(), "EP 1 → EP 3 · ΔV 50 mL · ΔpH 7.00");
  assert.match(await p.ask(), /EP 1 \(25 mL · pH 3\.50\) and EP 3 \(75 mL · pH 10\.50\).*ΔV 50 mL, ΔpH 7\.00 from EP 1 to EP 3/);
  assert.match(await p.context(), /Selected by the user: EP 1 \(25 mL · pH 3\.50\); EP 3 \(75 mL · pH 10\.50\) \(ΔV 50 mL\) \(ΔpH 7\.00\)/);
  await click(p.chip("EP 2"));
  assert.equal(p.status(), "3 points selected · 25 to 75 mL");
  await p.escape();
  assert.deepEqual([marked(p.container), p.container.querySelector("#chempane-points-layer")], [[], null]);
  assert.equal(textOf(p.question()), "Explain this plot");
  assert.doesNotMatch(await p.context(), /Selected/);
});

test("Diagramm: Klick nahe am Punkt wählt ihn, sonst gilt der Klick der Kurve", async () => {
  const p = plot(PlotView, TITRATION);
  await p.tap(106, 144);
  assert.deepEqual(marked(p.container), ["ep1"]);
  assert.equal(p.container.querySelector(".plot-readout"), null, "keine Ablesung daneben");
  await p.tap(106, 144);
  assert.deepEqual(marked(p.container), [], "erneuter Klick löst");
  await p.tap(140, 20);
  assert.match(p.status(), /^35 mL · pH 4\.90$/);
});

test("Diagramm: Ablesung und Punkt verdrängen einander, auch über mark_plot_value", async () => {
  const p = plot(PlotView, TITRATION);
  const claude = (x) => act(async () => { await p.app.oncalltool({ name: "mark_plot_value", arguments: { x } }); });
  await p.tap(140, 20);
  await p.label("mine");
  await click(p.chip("EP 2"));
  assert.equal(p.container.querySelector(".plot-readout"), null, "die Ablesung ist auch im Bild gelöst");
  assert.equal(p.status(), "EP 2 · 50 mL · pH 7.00");
  assert.equal(p.container.querySelector("input.selection-note").value, "", "die Beschriftung galt der Ablesung");
  assert.doesNotMatch(await p.context(), /Selected reading/);
  await p.label("neutral");
  assert.deepEqual(written(p.container), ["neutral"]);
  await claude(80);
  assert.deepEqual(marked(p.container), []);
  assert.equal(p.chip("EP 2").getAttribute("aria-pressed"), "false");
  assert.match(p.status(), /^80 mL · pH 11\.20$/);
  assert.match(await p.context(), /Selected reading: 80 mL · pH 11\.20$/);
  assert.match(await p.ask(), /^Explain this reading on the current plot: 80 mL · pH 11\.20$/);
  await p.tap(200, 100);
  assert.deepEqual([marked(p.container), Boolean(p.container.querySelector(".plot-readout"))], [["ep2"], false]);
});

test("Diagramm: Escape löst beides, gleich wo der Fokus steht", async () => {
  const p = plot(PlotView, TITRATION);
  await click(p.chip("EP 1"));
  await p.key("Escape");
  assert.deepEqual(marked(p.container), [], "Escape auf der Kurve");
  await p.tap(140, 20);
  await p.key("Escape");
  assert.equal(p.container.querySelector(".plot-readout"), null);
  await p.tap(140, 20);
  await p.escape();
  assert.equal(p.container.querySelector(".plot-readout"), null);
  await click(p.chip("EP 1"));
  await click(buttonByText(p.container, "Clear"));
  assert.deepEqual(marked(p.container), []);
});

test("Diagramm ohne Kurvendaten: Knöpfe und Klick gehen, Maßlinie mit Differenz, eigene Beschriftung", async () => {
  const p = plot(PlotView, ENERGY);
  assert.equal(p.stage.hasAttribute("data-readout"), false);
  await click(p.chip("TS1"));
  await p.tap(50, 150);
  assert.deepEqual(marked(p.container), ["p2", "p1"]);
  assert.equal(p.status(), "Reactants → TS1 · ΔE 85 kJ/mol");
  await p.label("Eₐ");
  assert.ok(written(p.container).includes("Eₐ · ΔE 85 kJ/mol"));
  assert.match(await p.ask(), /ΔE 85 kJ\/mol from Reactants to TS1\. I labelled them "Eₐ"\. What does this barrier mean for the rate/);
});

test("MS: Knopf je Peak, der ganze Balken ist anklickbar, unbeschriftete tragen ihre Position", async () => {
  const p = plot(SpectrumView, MS);
  assert.deepEqual([...p.container.querySelectorAll("[data-select]")].map(textOf), ["m/z 43", "M+m/z 88"]);
  await p.tap(102, 190);
  assert.equal(p.status(), "m/z 43");
  await click(p.chip("M+"));
  assert.equal(p.status(), "m/z 43, M+ · Δm/z 45");
  assert.match(await p.ask(), /schematic MS spectrum "Aspirin"\. Δm\/z 45\. Which fragments could these be/);
});

test("Diagramm: Hover auf dem Knopf ist nur Vorschau", async () => {
  const p = plot(PlotView, TITRATION);
  await click(p.chip("EP 1"));
  const over = (type) => act(async () => { p.chip("EP 2").dispatchEvent(new window.MouseEvent(type, { bubbles: true })); });
  await over("mouseover");
  assert.equal(p.container.querySelectorAll("#chempane-points-layer circle").length, 2);
  assert.deepEqual(marked(p.container), ["ep1"]);
  await over("mouseout");
  assert.equal(p.container.querySelectorAll("#chempane-points-layer circle").length, 1);
});

test("Diagramm: Fremdtext bleibt Text in Knopf, Markierung, Zeile und Satz", async () => {
  const nasty = '</desc><script>alert(1)</script> & " $x$ ]]> Übung';
  const data = { ...TITRATION, svg: plotSvg({ ...TITRATION_POINTS, points: [{ ...TITRATION_POINTS.points[0], label: nasty }] }, TITRATION_CURVE) };
  const p = plot(PlotView, data);
  assert.equal(p.container.querySelector("script"), null);
  await click(p.chip(nasty));
  assert.deepEqual(written(p.container), [nasty]);
  assert.ok(p.status().startsWith(nasty));
  assert.ok((await p.ask()).includes(nasty));
  assert.equal(p.container.querySelector("script"), null);
});

test("Alter Chat ohne Block oder mit kaputtem Block: nur die Ablesung, kein Fehler", async () => {
  const broken = TITRATION.svg.replace('"v":1', '"v":"x"'), cut = TITRATION.svg.replace(/("points":\[\{)/, "$1,,");
  for (const svg of [plotSvg(null, TITRATION_CURVE), broken, cut]) {
    const p = plot(PlotView, { ...TITRATION, svg });
    assert.equal(p.container.querySelector("[data-select]"), null);
    await p.tap(100, 150);
    assert.match(p.status(), /^25 mL · pH 3\.50$/);
    p.unmount();
  }
  const bare = plot(PlotView, { ...ENERGY, svg: plotSvg(null, null) });
  assert.equal(bare.container.querySelector(".select-panel"), null, "ohne Kurve und ohne Punkte wie vor W23");
  await bare.tap(100, 150);
});

test("Diagramm ohne `message`: kein Frageknopf, Auswahl geht; neuer Datensatz beginnt leer", async () => {
  const p = plot(PlotView, TITRATION, { updateModelContext: { text: {} } });
  await click(p.chip("EP 1"));
  assert.equal(p.question(), null);
  assert.deepEqual(marked(p.container), ["ep1"]);
  await p.label("x");
  await p.show({ ...TITRATION, name: "Other acid" });
  assert.deepEqual(marked(p.container), []);
  assert.equal(p.status(), "Pick a point, or two to compare them");
  assert.doesNotMatch(await p.context(), /Selected/);
});

// --- DC --------------------------------------------------------------------------------------------

const ell = (id, x, y) => `<g id="patch_${id}"><path d="M ${x} ${y + 7} C ${x + 30} ${y + 7} ${x + 30} ${y - 7} ${x} ${y - 7} C ${x - 30} ${y - 7} ${x - 30} ${y + 7} ${x} ${y + 7} z" clip-path="url(#c)"/></g>`;
const LANES = [{ name: "Edukt", spots: [{ rf: 0.3, label: "Edukt" }] }, { name: "Reaktion", spots: [{ rf: 0.3, label: "Edukt" }, { rf: 0.65, label: "Produkt" }] }];
// Achse: Rf 0 bei y = 180, Rf 1 bei y = 20
const plate = (spots, lanes = LANES) => `<svg viewBox='0 0 400 200' width='400' height='200'>
  <g id="patch_1"><path d="M 0 0"/></g><g id="patch_3"><path d="M 0 0 L 400 0 L 400 200 z" clip-path="url(#c)"/></g>
  ${lanes.map((l, i) => `<g id="xtick_${i + 1}"><g><text x="${100 + 150 * i}" y="195">${l.name}</text></g></g>`).join("")}
  <g id="ytick_1"><g><use x="10" y="180"/></g><g><text>0.0</text></g></g><g id="ytick_2"><g><use x="10" y="20"/></g><g><text>1.0</text></g></g>
  ${spots.map(([x, rf], i) => ell(i + 5, x, 180 - 160 * rf)).join("")}</svg>`;
const TLC = { type: "tlc", name: "Veresterung", solvent: "EtOAc", files: {}, lanes: LANES, svg: plate([[100, 0.3], [250, 0.3], [250, 0.65]]) };
const rings = (c) => [...c.querySelectorAll("#chempane-selection-layer [data-spot]")].map((e) => e.getAttribute("data-spot"));

test("DC: der Satz nennt die Farbe des Flecks, ohne Farbe bleibt er wie bisher", async () => {
  const lanes = [{ name: "Leaf", spots: [{ rf: 0.3, label: "xanthophyll", color: "yellow" }, { rf: 0.65, color: "" }] }];
  const p = mount(TlcView, { ...TLC, lanes, svg: plate([[100, 0.3], [100, 0.65]], lanes) });
  try {
    await click(p.chip("0.30 xanthophyll"));
    assert.match(await p.ask(), /the yellow spot at Rf 0\.30 \("xanthophyll"\)/);
    await click(p.chip("0.65"));
    assert.match(await p.ask(), /the spot at Rf 0\.65/);
  } finally {
    p.unmount();
  }
});

test("DC: Knopf oder Fleck wählen, Ring und ΔRf in der Platte, Satz mit Bahn, Rf und Name", async () => {
  const p = mount(TlcView, TLC);
  await click(p.chip("0.65"));
  assert.deepEqual(rings(p.container), ["2"]);
  assert.equal(p.status(), "Reaktion · Rf 0.65 · Produkt");
  assert.match(await p.ask(), /spot at Rf 0\.65 \("Produkt"\) in the lane "Reaktion" on the TLC plate "Veresterung" \(mobile phase EtOAc\)/);
  const stage = p.container.querySelector(".plot-svg");
  const tap = (x, y) => act(async () => { stage.dispatchEvent(new window.MouseEvent("click", { bubbles: true, clientX: x, clientY: y })); });
  await tap(100, 132);
  assert.deepEqual(rings(p.container), ["0", "2"]);
  assert.equal(p.status(), "ΔRf 0.35 · different lanes (Edukt, Reaktion)");
  assert.equal(textOf(p.container.querySelector("#chempane-selection-layer text")), "ΔRf 0.35");
  assert.match(await p.ask(), /Their ΔRf is 0\.35/);
  assert.match(await p.context(), /Selected by the user: Rf 0\.65 "Produkt" in lane "Reaktion"; Rf 0\.30 "Edukt" in lane "Edukt" \(ΔRf 0\.35/);
  await tap(330, 20);
  assert.equal(rings(p.container).length, 2, "daneben geklickt ändert nichts");
  await p.label("neu");
  assert.equal(textOf(p.container.querySelector("#chempane-selection-layer text")), "neu · ΔRf 0.35");
  await p.escape();
  assert.deepEqual(rings(p.container), []);
  assert.equal(textOf(p.question()), "Explain this TLC plate");
  p.unmount();
});

test("DC: Hover ist nur Vorschau und löscht nichts", async () => {
  const p = mount(TlcView, TLC);
  await click(p.chip("0.65"));
  await act(async () => { p.chip("0.30").dispatchEvent(new window.MouseEvent("mouseover", { bubbles: true })); });
  assert.equal(p.container.querySelectorAll("#chempane-selection-layer ellipse").length, 2);
  await act(async () => { p.chip("0.30").dispatchEvent(new window.MouseEvent("mouseout", { bubbles: true })); });
  assert.deepEqual(rings(p.container), ["2"]);
  p.unmount();
});

test("DC: passt das Bild nicht zu den Daten, bleibt die Auswahl in der Knopfzeile", async () => {
  for (const svg of [plate([[100, 0.3], [250, 0.3]]), plate([[100, 0.3], [250, 0.3], [250, 0.5]]), plate([[100, 0.3], [180, 0.3], [250, 0.65]]), "<svg viewBox='0 0 4 2'></svg>"]) {
    const p = mount(TlcView, { ...TLC, svg });
    await click(p.chip("0.65"));
    assert.deepEqual(rings(p.container), []);
    assert.equal(p.status(), "Reaktion · Rf 0.65 · Produkt");
    p.unmount();
  }
});

test("DC: eine Bahn mit einem Fleck, leere Bahn", async () => {
  const lanes = [{ name: "Edukt", spots: [{ rf: 0.3 }] }, { name: "leer", spots: [] }];
  const p = mount(TlcView, { ...TLC, lanes, svg: plate([[100, 0.3]], lanes) });
  assert.match(p.status(), /Pick the spot/);
  await click(p.chip("0.30"));
  assert.deepEqual(rings(p.container), ["0"]);
  assert.equal(p.status(), "Edukt · Rf 0.30");
  assert.match(textOf(p.container.querySelector(".tlc-rf")), /leer—/);
  p.unmount();
});

// --- Molekül ---------------------------------------------------------------------------------------

const BONDS = "<svg viewBox='0 0 40 20'><path class='bond-0 atom-0 atom-1' d='M0 0'/><path class='bond-1 atom-1 atom-2' d='M0 0'/></svg>";
const MOL = { ...MOLECULE, svg: BONDS, functionalGroups: [{ name: "Ester", atomIndices: [0, 1], count: 1, color: "#d35400" }],
  stereoWarnings: [{ kind: "atom", atoms: [1], label: "x" }] };
const poke = (p, x, y) => act(async () => { p.container.querySelector(".structure-canvas").dispatchEvent(new window.MouseEvent("click", { bubbles: true, clientX: x, clientY: y })); });

test("Molekül: einzelnes Atom mit Nummer im Bild, Nachbarn, Satz, eigener Beschriftung", async () => {
  const p = mount(MoleculeView, MOL);
  await poke(p, 300, 100);
  assert.equal(p.status(), "Oxygen atom 3 (O), bonded to C2");
  assert.equal(textOf(p.container.querySelector(".atom-labels")), "O3");
  assert.equal(textOf(p.question()), "Explain this oxygen atom");
  await p.label("carbonyl");
  assert.equal(textOf(p.container.querySelector(".atom-labels")), "carbonyl");
  assert.match(await p.ask(), /one atom in Aspirin \(SMILES .*\): oxygen atom 3 \(O\), bonded to C2 \(C\)\. I labelled it "carbonyl"\./);
  assert.match(await p.context(), /oxygen atom 3 \(O\), bonded to C2 \(C\), labelled "carbonyl" by the user, not part of a detected functional group/);
  await p.escape();
  assert.equal(p.container.querySelector(".atom-labels"), null);
  assert.equal(textOf(p.question()), "Explain the structure");
  p.unmount();
});

test("Molekül: Klick auf ein Atom wählt die Gruppe, der zweite das Atom, der dritte löst", async () => {
  const p = mount(MoleculeView, MOL);
  await poke(p, 200, 100);
  assert.equal(textOf(p.question()), "Explain this ester");
  await poke(p, 200, 100);
  assert.equal(p.status(), "Carbon atom 2 (C), bonded to C1, O3");
  assert.match(await p.context(), /part of the Ester group/);
  await poke(p, 200, 100);
  assert.equal(textOf(p.question()), "Explain the structure");
  p.unmount();
});

test("Molekül: Stereozentrum und Gruppe teilen sich einen Pin", async () => {
  const p = mount(MoleculeView, MOL);
  const button = p.container.querySelector("[data-testid='stereo-note'] button");
  await click(button);
  assert.equal(textOf(p.container.querySelector(".atom-labels")), "C2");
  assert.equal(textOf(p.question()), "Explain this stereocentre");
  assert.match(await p.ask(), /left open at the stereocentre at carbon atom 2 \(C\), bonded to C1 \(CH3\) and O3 \(O\)\. Explain how the substituents decide R or S/);
  assert.match(await p.context(), /Pinned selection: the stereocentre at carbon atom 2/);
  await click(p.container.querySelector("button.functional-group"));
  assert.equal(button.getAttribute("aria-pressed"), "false");
  assert.equal(p.container.querySelector(".atom-labels"), null);
  p.unmount();
});

test("Study: Atom markieren verrät weder Namen noch Gruppe, auch nicht in der Frage", async () => {
  const p = mount(MoleculeView, MOL);
  await click(buttonByText(p.container, "Study"));
  await poke(p, 200, 100);
  assert.equal(p.status(), "Carbon atom 2 (C), bonded to C1, O3");
  const all = [...p.container.querySelectorAll("*")].flatMap((e) => [...e.attributes].map((a) => a.value)).join(" ") + p.container.textContent;
  for (const secret of [/aspirin/i, /ester/i]) assert.doesNotMatch(all, secret);
  const asked = await p.ask();
  assert.doesNotMatch(asked, /aspirin|ester/i);
  assert.match(asked, /hint about one atom in the compound in the panel.*carbon atom 2.*Don't tell me its name/);
  await p.escape();
  assert.equal(p.container.querySelector(".atom-labels"), null);
  p.unmount();
});

// Ein Atom-Pin gilt nur, solange die gezeigte Zeichnung das Atom enthält (Fremdprüfung W22, 28.12.2026).
const H4 = { idx: 3, el: "H", x: 10, y: 2, hCount: 0, charge: 0 };
const CONFORMER = { type: "molecule3d", name: "Aspirin", atoms: [{ symbol: "C", x: 0, y: 0, z: 0 }, { symbol: "O", x: 1.2, y: 0, z: 0 }], bonds: [{ a: 0, b: 1, order: 2 }], files: {} };
function views() {
  const p = mount(MoleculeView, { ...MOL, views: ["all_h"], viewRequest: { name_or_smiles: "CCO" } });
  p.app.callServerTool = async (req) => lookupSuccess(req.name === "generate_3d" ? CONFORMER
    : { type: "molecule", svg: "<svg/>", initialView: "all_h", viewSvg: BONDS, viewAtoms: [...MOL.atoms, H4] });
  return { ...p, go: (name) => click(buttonByText(p.container, name)), label3: () => textOf(p.container.querySelector(".atom-labels")) };
}

test("Molekül: im Lernmodus markiertes Atom verfällt, wenn dahinter das 3D-Modell steht", async () => {
  const p = views();
  await p.go("3D");
  assert.ok(p.container.querySelector("[data-view-3d]"));
  await p.go("Study");
  await poke(p, 300, 100);
  assert.match(p.status(), /^Oxygen atom 3/);
  await p.go("Structure");
  assert.ok(p.container.querySelector("[data-view-3d]"), "3D steht wieder da");
  assert.doesNotMatch(await p.context(), /oxygen atom 3/, "Kontext nennt kein Atom, das nicht markiert ist");
  assert.equal(textOf(p.question()), "Explain the structure");
  p.unmount();
});

test("Molekül: ein H aus „All H“ verfällt im Lernmodus, ein Schweratom bleibt", async () => {
  const p = views();
  await p.go("All H");
  await poke(p, 100, 20);
  assert.match(p.status(), /^Hydrogen atom 4/);
  await p.go("Study");
  assert.doesNotMatch(await p.context(), /hydrogen atom/, "die Skelettformel zeigt dieses H nicht");
  assert.equal(Boolean(p.container.querySelector(".selection-status")), false);
  await p.go("Structure");
  await poke(p, 300, 100);
  await p.label("mine");
  for (const [name, view] of [["Study", "study"], ["Structure", "structure"], ["2D", "structure"], ["Study", "study"], ["Structure", "structure"]]) {
    await p.go(name);
    assert.equal(p.container.querySelector("[data-view-mode]").getAttribute("data-view-mode"), view);
    assert.match(p.status(), /^Oxygen atom 3/, `${name}: das O steht in jeder dieser Zeichnungen`);
    assert.equal(p.label3(), "mine", `${name}: auch im Bild`);
    assert.match(await p.context(), /oxygen atom 3/);
  }
  p.unmount();
});

// Abnahme W22 (28.12.2026): Ohne die Host-Fähigkeit `message` gibt es keinen Frageknopf; Hinweis und Tooltip dürfen
// dann keine Frage versprechen. Deshalb nennen beide nur, was immer stimmt.
test("Auswahl-Texte versprechen keine Frage: Hinweis der DC-Platte und Tooltip des Beschriftungsfelds", async () => {
  const { readFile } = await import("node:fs/promises");
  const tlc = await readFile(new URL("../TlcView.jsx", import.meta.url), "utf8");
  const sel = await readFile(new URL("../components/Selection.jsx", import.meta.url), "utf8");
  assert.doesNotMatch(tlc, /to ask about it/);
  assert.doesNotMatch(sel, /included in your question/);
});

// --- Strukturvergleich (W25) ------------------------------------------------------------------------

const COMPARE_POINTS = { v: 1, plot: "comparison", between: ["salicylic acid", "aspirin"], scale: 2, points: [
  { id: "diff1", kind: "difference", label: "OH → OCOCH₃", text: "on an aromatic carbon", at: [300, 100], also: [100, 60] },
  { id: "diff2", kind: "difference", label: "difference 2", text: "marked: nothing left, 2 atoms right", at: [240, 160] }] };
const comparison = (points = COMPARE_POINTS) => ({ type: "plot", name: "salicylic acid vs. aspirin", subtitle: "Structure comparison — differences highlighted", files: {}, svg: plotSvg(points) });

test("Vergleich: Knopf markiert beide Zeichnungen, Zeile, Satz und Kontext nennen den Unterschied und beide Moleküle", async () => {
  const p = plot(PlotView, comparison());
  assert.equal(p.status(), "Pick a difference to ask about it");
  assert.equal(p.container.querySelector('[role="group"][aria-label="Differences"]') !== null, true);
  await click(p.chip("OH → OCOCH₃"));
  const layer = p.container.querySelector("#chempane-points-layer");
  const at = [...layer.querySelectorAll("circle")].map((c) => [Number(c.getAttribute("cx")), Number(c.getAttribute("cy"))]);
  assert.deepEqual([layer.getAttribute("transform"), at], ["scale(2)", [[150, 50], [50, 30]]], "Ringe im doppelten Maßstab, eine Stelle je Zeichnung");
  assert.equal(p.status(), "OH → OCOCH₃ · on an aromatic carbon");
  assert.match(await p.ask(), /^Explain this difference between salicylic acid \(left\) and aspirin \(right\): OH → OCOCH₃ \(on an aromatic carbon\)\. How does this change the properties/);
  assert.match(await p.context(), /Selected by the user: OH → OCOCH₃ \(on an aromatic carbon\)$/);
  await click(p.chip("difference 2"));
  assert.equal(p.status(), "OH → OCOCH₃; difference 2", "keine Differenz zwischen Unterschieden");
  assert.match(await p.ask(), /^Explain these differences between .* and difference 2 \(marked: nothing left, 2 atoms right\)/);
  await p.escape();
  assert.deepEqual([marked(p.container), p.status()], [[], "Pick a difference to ask about it"]);
  assert.equal(textOf(p.question()), "Explain the differences");
});

test("Vergleich: Klick in jede der beiden Zeichnungen wählt denselben Unterschied, erneut löst", async () => {
  const p = plot(PlotView, comparison());
  await p.tap(104, 58);
  assert.deepEqual([...new Set(marked(p.container))], ["diff1"]);
  await p.tap(298, 104);
  assert.deepEqual(marked(p.container), []);
  await p.tap(20, 180);
  assert.deepEqual(marked(p.container), []);
});

test("Vergleich: Fremdtext in Molekülnamen bleibt Text", async () => {
  const evil = '<img src=x onerror="alert(1)">';
  const p = plot(PlotView, comparison({ ...COMPARE_POINTS, between: [evil, "aspirin"], points: [{ ...COMPARE_POINTS.points[0], label: evil }] }));
  await click(p.container.querySelector("button.select-chip"));
  assert.equal(p.container.querySelector("img"), null);
  assert.equal(textOf(p.container.querySelector("button.select-chip")), evil);
  assert.deepEqual(written(p.container), [], "ein Name ohne freien Platz bleibt aus dem Bild");
  assert.ok((await p.ask()).includes(`between ${evil} (left)`));
});

test("Vergleich ohne Datenblock (alter Chat, gleiche oder unverwandte Moleküle): keine Knöpfe, die allgemeine Frage bleibt", async () => {
  const p = plot(PlotView, comparison(null));
  assert.equal(p.container.querySelector("button.select-chip"), null);
  assert.equal(p.container.querySelector(".selection-status"), null);
  assert.equal(textOf(p.question()), "Explain the differences");
  await p.tap(300, 100);
  assert.equal(p.container.querySelector("#chempane-points-layer"), null);
});
