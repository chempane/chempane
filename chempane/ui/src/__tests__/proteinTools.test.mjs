// Panel-Werkzeuge der Proteinansicht (W21): Angebot an den Host, Ablauf, Gegenbeispiele, „Previous view“.
// Der Zeichner ist hier eine Attrappe mit echter Kameralogik; Bild und Pixel prüft src/host/protein-tools.e2e.mjs.
import assert from "node:assert/strict";
import { test } from "node:test";
import React, { act } from "react";

import ProteinView, { viewerDeps } from "../ProteinView";
import { AppContext } from "../AppContext";
import { ModelContextProvider } from "../ModelContext";
import { IDENTITY } from "../protein/camera.js";
import { VIEW_TOOLS, timing } from "../protein/viewTools.js";
import { installPlotTools } from "../utils/plotReadout.js";
import { buttonByText, click, render, textOf } from "./harness.mjs";

const b64 = (Typed, values) => Buffer.from(new Typed(values).buffer).toString("base64");
const seg = (n, x0, ss, r) => ({ ss, ...(r ? { r } : {}),
  ca: b64(Int16Array, Array.from({ length: n }, (_, i) => [x0 + 15 * i, Math.round(23 * Math.cos(i * 1.75)), Math.round(23 * Math.sin(i * 1.75))]).flat()) });
const DATA = {
  type: "protein", name: "demo", remote: true, files: {},
  protein: { title: "Demo protein", subtitle: "PDB 9XYZ", source: "pdb", identifier: "9XYZ", colorBy: "ss", chains: [
    { id: "A", label: "chain A", color: "#0072B2", first: "4", last: "40", segments: [seg(10, -200, "CCEEEEEECC", [[4, 10]]), seg(6, 0, "HHHHHC", [[35, 6]])] },
    { id: "B", label: "chain B", color: "#E69F00", first: "1", last: "30", segments: [seg(8, 100, "CCCCCCCC")] },
  ] },
};
const tick = (ms = 0) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });

function fakeRibbon(log, extra = {}) {
  return async (host, scene, options) => {
    let view = { turn: IDENTITY, zoom: 1, pan: [0, 0] };
    log.options = options;
    log.colors = scene.colors;
    return {
      dispose() {}, intro() {}, setBackground() {}, resetView() { view = { turn: IDENTITY, zoom: 1, pan: [0, 0] }; },
      async setColors(c) { log.colors = c; }, async setStyle() {},
      getView: () => view, setView: async (v) => { view = v; }, framing: (p) => ({ ...view, zoom: 3, pan: [p.length, 0] }),
      idle: async () => true, picture: () => ({ url: "data:image/jpeg;base64,UElD", width: 1024, height: 600 }),
      ...extra,
    };
  };
}

async function open({ data = DATA, extra, caps = { updateModelContext: { text: {}, image: {} } }, refuse, answer, ribbon } = {}) {
  const log = { sent: [], changed: 0 };
  const app = {
    getHostCapabilities: () => caps,
    sendToolListChanged: async () => { log.changed++; },
    updateModelContext: async (p) => { log.sent.push(p); if (refuse?.(p)) throw new Error("unsupported"); await answer?.(p); return {}; },
  };
  installPlotTools(app);
  const original = { ...viewerDeps };
  viewerDeps.createRibbon = ribbon || fakeRibbon(log, extra);
  const tree = (d) => React.createElement(AppContext.Provider, { value: app },
    React.createElement(ModelContextProvider, { app, delay: 0 }, React.createElement(ProteinView, { data: d })));
  const view = render(tree(data));
  await tick();
  await tick(5);
  let last;
  return {
    app, log, ...view,
    names: async () => (await app.onlisttools({})).tools.map((t) => t.name),
    call: async (name, args) => { await act(async () => { last = await app.oncalltool({ name, arguments: args }); }); await tick(5); return last; },
    close() { view.unmount(); Object.assign(viewerDeps, original); },
  };
}
const said = (r) => r.content.filter((c) => c.type === "text").map((c) => c.text).join("\n");

test("Werkzeuge halten die Grenzen von Claude ein", () => {
  assert.deepEqual(VIEW_TOOLS.map((t) => t.name), ["capture_view", "highlight_residues", "zoom_to_residues", "rotate_view", "set_color_mode"]);
  for (const t of VIEW_TOOLS) {
    assert.match(t.name, /^[\w.-]{1,128}$/);
    assert.ok(t.title && t.description.split("\n")[0].length <= 200 && t.description.split("\n")[0].endsWith("."), t.name);
    assert.equal(t.inputSchema.type, "object");
    assert.equal(typeof t.annotations.readOnlyHint, "boolean");
    assert.equal(typeof t.annotations.destructiveHint, "boolean");
  }
});

test("angeboten nur bei laufender 3D-Ansicht; das Diagramm-Werkzeug bleibt erreichbar", async () => {
  const p = await open();
  try {
    assert.deepEqual(await p.names(), VIEW_TOOLS.map((t) => t.name));
    assert.ok(p.log.changed >= 1, "Host erfährt von der neuen Liste");
    const plot = await p.call("mark_plot_value", { x: 1 });
    assert.match(said(plot), /Select an x value/, "fremde Aufrufe gehen an den vorigen Handler");
  } finally { p.close(); }
  assert.deepEqual(await p.names(), [], "nach dem Aushängen zurückgezogen");
  assert.match(said(await p.app.oncalltool({ name: "rotate_view", arguments: { axis: "y", degrees: 5 } })), /Nothing changed/);
});

test("lokal, ohne WebGL2 und bei einem einzelnen Rest gibt es keine Werkzeuge, aber immer ein Bild", async () => {
  const warn = console.warn;
  console.warn = () => {};
  const lone = { ...DATA, protein: { ...DATA.protein, chains: [{ ...DATA.protein.chains[0], segments: [{ c: "0 0 0", ss: "C", r: [[4, 1]] }] }] } };
  const load = viewerDeps.loadEngine;
  viewerDeps.loadEngine = async () => { throw new Error("not bundled"); };
  try {
    for (const setup of [{ data: { ...DATA, remote: false } },
      { ribbon: async () => { throw new Error("no WebGL2 context"); } },
      { data: lone, ribbon: async () => { throw new Error("no ribbon for isolated residues"); } }]) {
      const p = await open(setup);
      try {
        assert.deepEqual(await p.names(), []);
        assert.ok(p.container.querySelector("svg[data-backbone]"));
        assert.match(said(await p.call("highlight_residues", { chain: "A", ranges: [{ from: 4, to: 4 }] })), /Nothing changed/);
      } finally { p.close(); }
    }
  } finally { viewerDeps.loadEngine = load; console.warn = warn; }
});

test("Hervorheben: Nummern hinter der Lücke, Rest zurückgenommen, Beschriftung, Legende, Kontext, Aufheben", async () => {
  const p = await open();
  try {
    const plain = p.log.colors.get("A:3");
    const r = await p.call("highlight_residues", { chain: "A", ranges: [{ from: 6, to: 7 }, { from: 35, to: 36 }], label: "  my\nsite " });
    assert.match(said(r), /Highlighted 4 residues\. View: cartoon.*"my site" \(chain A 6–7, 35–36\)/s);
    const hot = [...p.log.colors].filter(([, c]) => c === "#c2188f").map(([k]) => k);
    assert.deepEqual(hot, ["A:3", "A:4", "A:20", "A:21"], "35 ist der erste Rest des zweiten Segments");
    assert.notEqual(p.log.colors.get("A:5"), plain);
    assert.equal(p.container.querySelector("[data-highlight-label] text").textContent, "my site");
    assert.equal(p.container.querySelector("[data-highlight]").textContent, "my site: A 6–7, 35–36");
    assert.match(p.log.sent.at(-1).content[0].text, /Highlighted: "my site", chain A 6–7, 35–36/);
    assert.match(said(await p.call("highlight_residues", { chain: "A", ranges: [] })), /Highlight removed/);
    assert.equal(p.log.colors.get("A:3"), plain);
    assert.equal(p.container.querySelector("[data-highlight]"), null);
  } finally { p.close(); }
});

test("Gegenbeispiele ändern nichts und sagen, was geht", async () => {
  const p = await open();
  try {
    const cases = [
      ["highlight_residues", { chain: "Z", ranges: [{ from: 1, to: 2 }] }, /no chain "Z".*Chains: A, B/],
      ["highlight_residues", { ranges: [{ from: 1, to: 2 }] }, /no chain null/],
      ["highlight_residues", { chain: "A", ranges: [{ from: 9, to: 5 }] }, /runs backwards/],
      ["highlight_residues", { chain: "A", ranges: [{ from: 14, to: 34 }] }, /None of these residues are drawn\. Chain A shows 4–13, 35–40/],
      ["highlight_residues", { chain: "A", ranges: [{ from: 4.5, to: 5 }] }, /whole numbers/],
      ["highlight_residues", { chain: "A", ranges: "4-5" }, /Give 0 to 24 ranges/],
      ["highlight_residues", { chain: "A", ranges: [{ from: 4, to: 5 }], label: "x".repeat(41) }, /41 characters/],
      ["highlight_residues", { chain: "B", ranges: [{ from: 1, to: 2 }] }, /no residue numbers for chain B/],
      ["zoom_to_residues", { chain: "A", ranges: [] }, /Give 1 to 24/],
      ["rotate_view", { axis: "constructor", degrees: 10 }, /axis must be x, y or z/],
      ["rotate_view", { axis: "y", degrees: "90" }, /degrees as a number/],
      ["set_color_mode", { mode: "confidence" }, /can be coloured by: secondary, chain, rainbow/],
      ["set_color_mode", { mode: "toString" }, /can be coloured by/],
      ["set_color_mode", undefined, /can be coloured by/],
    ];
    for (const [name, args, expected] of cases) {
      const r = await p.call(name, args);
      assert.ok(!r.isError, "behebbar: kein isError, sonst sieht Claude den Text womöglich nicht");
      assert.match(said(r), /^Nothing changed\./);
      assert.match(said(r), expected);
    }
    assert.equal(buttonByText(p.container, "Previous view"), undefined, "abgelehnte Aufrufe legen nichts auf den Stapel");
    assert.match(said(await p.call("highlight_residues", { chain: "A", ranges: [{ from: 38, to: 99 }] })),
      /Highlighted 3 residues\. 59 of the requested numbers are not in the structure/, "über das Kettenende hinaus");
  } finally { p.close(); }
});

test("„Previous view“ nimmt Claudes Änderungen einzeln zurück; Reset räumt die Hervorhebung ab", async () => {
  const p = await open();
  try {
    await p.call("set_color_mode", { mode: "chain" });
    await p.call("zoom_to_residues", { chain: "A", ranges: [{ from: 4, to: 8 }] });
    const r = await p.call("rotate_view", { axis: "y", degrees: 270 });
    assert.match(said(r), /yaw -90°.*zoom 3\.0×/);
    await click(buttonByText(p.container, "Previous view"));
    assert.match(said(await p.call("capture_view")), /coloured by chain, starting angle, zoom 3\.0×/);
    await click(buttonByText(p.container, "Previous view"));
    assert.match(said(await p.call("capture_view")), /coloured by chain, starting angle, zoom 1\.0×/);
    await click(buttonByText(p.container, "Previous view"));
    assert.match(said(await p.call("capture_view")), /coloured by secondary structure/);
    assert.equal(buttonByText(p.container, "Previous view"), undefined);
    await p.call("highlight_residues", { chain: "A", ranges: [{ from: 4, to: 8 }], label: "x" });
    await click(buttonByText(p.container, "Reset"));
    assert.equal(p.container.querySelector("[data-highlight]"), null);
  } finally { p.close(); }
});

test("hält der Nutzer das Modell, wartet die Änderung und wird sonst abgelehnt", async () => {
  let free;
  const p = await open({ extra: { idle: () => new Promise((r) => { free = r; }) } });
  try {
    let done = null;
    await act(async () => { p.app.oncalltool({ name: "rotate_view", arguments: { axis: "y", degrees: 90 } }).then((r) => { done = r; }); });
    await tick(20);
    assert.equal(done, null, "wartet");
    await act(async () => free(true));
    await tick(5);
    assert.match(said(done), /Rotated/);
    await act(async () => { p.app.oncalltool({ name: "rotate_view", arguments: { axis: "y", degrees: 90 } }).then((r) => { done = r; }); });
    await act(async () => free(false));
    await tick(5);
    assert.match(said(done), /Nothing changed\. The user is holding/);
    assert.ok(timing.hold < 45000, "unter der Antwortgrenze von Claude");
  } finally { p.close(); }
});

test("Bild auf Abruf: über den Panel-Zustand, nie von selbst, und weg, sobald der Nutzer dreht", async () => {
  const p = await open();
  const pictures = () => p.log.sent.filter((s) => s.content.some((c) => c.type === "image")).length;
  try {
    await p.call("rotate_view", { axis: "y", degrees: 30 });
    assert.equal(pictures(), 0);
    const r = await p.call("capture_view");
    assert.deepEqual(r.content.map((c) => c.type), ["text"], "Claude läse ein Bild im Ergebnis nur als Text");
    assert.match(said(r), /reported state.*yaw 30°.*PDB 9XYZ, chains A, B.*Panel build: unknown/s);
    const [text, image] = p.log.sent.at(-1).content;
    assert.match(text.text, /Attached picture: View: cartoon.*yaw 30°/);
    assert.deepEqual(image, { type: "image", data: "UElD", mimeType: "image/jpeg" });
    await act(async () => { p.log.options.onUser(); p.log.options.onUser(); });
    await tick(5);
    assert.equal(p.log.sent.at(-1).content.length, 1, "veraltetes Bild zurückgenommen");
    assert.doesNotMatch(p.log.sent.at(-1).content[0].text, /Attached picture/);
    assert.equal(pictures(), 1);
  } finally { p.close(); }
});

test("Aufnahme während einer Bewegung zeigt deren Ziel, und hinter dem Schema sagt sie das", async () => {
  const order = [];
  const goal = { turn: IDENTITY, zoom: 2, pan: [0, 0] };
  const p = await open({ extra: { getView: () => goal, setView: async (v, ms) => { order.push(["setView", v === goal, ms || 0]); },
    picture: () => { order.push(["picture"]); return { url: "data:image/jpeg;base64,UElD", width: 1024, height: 600 }; } } });
  try {
    await p.call("capture_view");
    assert.deepEqual(order, [["setView", true, 0], ["picture"]], "erst am Ziel ankommen, dann aufnehmen");
  } finally { p.close(); }
  const antibody = { ...DATA, protein: { ...DATA.protein, scheme: { start: "scheme", highlight: "", caption: "General IgG1" } } };
  const q = await open({ data: antibody });
  try {
    assert.match(said(await q.call("capture_view")), /The user has the domain scheme open instead of this 3D view/);
    await q.call("rotate_view", { axis: "y", degrees: 10 });
    assert.equal(q.container.querySelector("svg[data-igg-scheme]"), null, "eine Änderung holt die Struktur nach vorn");
    assert.doesNotMatch(said(await q.call("capture_view")), /domain scheme/);
    await click(buttonByText(q.container, "Previous view"));
    assert.ok(q.container.querySelector("svg[data-igg-scheme]"), "und „Previous view“ bringt das Schema zurück");
  } finally { q.close(); }
});

test("nimmt der Host kein Bild im Kontext an, steht es im Ergebnis und der Text kommt trotzdem an", async () => {
  const noImage = { caps: { updateModelContext: { text: {} } } };
  const refuses = { refuse: (q) => q.content.length > 1 };
  for (const setup of [noImage, refuses, { caps: {} }]) {
    const p = await open(setup);
    try {
      const r = await p.call("capture_view");
      assert.deepEqual(r.content.map((c) => c.type), ["text", "image"]);
      assert.doesNotMatch(said(r), /reported state/);
      if (setup === refuses) assert.equal(p.log.sent.at(-1).content.length, 1, "danach wieder der reine Text");
    } finally { p.close(); }
  }
});

test("ein neues Protein im selben Panel erbt weder Hervorhebung noch Stapel", async () => {
  const p = await open();
  try {
    await p.call("highlight_residues", { chain: "A", ranges: [{ from: 4, to: 8 }], label: "x" });
    const next = { ...DATA, name: "other", protein: { ...DATA.protein, chains: [DATA.protein.chains[0]] } };
    p.rerender(React.createElement(AppContext.Provider, { value: p.app },
      React.createElement(ModelContextProvider, { app: p.app, delay: 0 }, React.createElement(ProteinView, { data: next }))));
    await tick(); await tick(5);
    assert.equal(p.container.querySelector("[data-highlight]"), null);
    assert.equal(buttonByText(p.container, "Previous view"), undefined);
    assert.deepEqual(await p.names(), VIEW_TOOLS.map((t) => t.name));
    assert.ok(textOf(p.container).includes("Demo protein"));
  } finally { p.close(); }
});

const ANTIBODY = { ...DATA, protein: { ...DATA.protein, scheme: { start: "structure", highlight: "fab", caption: "General IgG1" } } };
const lastText = (p) => p.log.sent.at(-1).content[0].text;

test("ein einzelner Rest ohne Band lässt sich weder hervorheben noch heranzoomen", async () => {
  const [a, b] = DATA.protein.chains;
  const p = await open({ data: { ...DATA, protein: { ...DATA.protein, chains: [{ ...a, segments: [...a.segments, seg(1, 90, "C", [[60, 1]])] }, b] } } });
  try {
    for (const name of ["highlight_residues", "zoom_to_residues"]) {
      assert.match(said(await p.call(name, { chain: "A", ranges: [{ from: 60, to: 60 }] })),
        /^Nothing changed\. None of these residues are drawn\. Chain A shows 4–13, 35–40\./);
    }
    const r = said(await p.call("highlight_residues", { chain: "A", ranges: [{ from: 39, to: 60 }] }));
    assert.match(r, /Highlighted 2 residues\. 19 of the requested numbers are not in the structure/);
    assert.match(r, /1 requested residue stands alone between gaps and is not drawn/);
  } finally { p.close(); }
});

test("hinter dem Schema meldet der Kontext das Schema, nicht die verdeckte 3D-Ansicht samt Bild", async () => {
  const p = await open({ data: ANTIBODY });
  try {
    await p.call("highlight_residues", { chain: "A", ranges: [{ from: 6, to: 7 }], label: "site" });
    await p.call("capture_view");
    assert.equal(p.log.sent.at(-1).content.length, 2);
    await click(buttonByText(p.container, "Scheme"));
    await tick(5);
    assert.equal(p.log.sent.at(-1).content.length, 1, "das Bild der 3D-Ansicht ist zurückgenommen");
    assert.match(lastText(p), /domain scheme/);
    assert.doesNotMatch(lastText(p), /Shown as|Highlighted|Attached picture/);
    assert.match(lastText(p), /Chain A: residues 4–13, 35–40/, "die Nummern bleiben: Die Werkzeuge holen die Struktur nach vorn");
    await click(buttonByText(p.container, "Structure"));
    await tick(5);
    assert.match(lastText(p), /Shown as cartoon.*Highlighted: "site"/s);
    assert.doesNotMatch(lastText(p), /domain scheme/);
  } finally { p.close(); }
});

test("ohne laufende 3D-Ansicht meldet der Kontext die sichtbare Spur, auch nach einem Ausfall mittendrin", async () => {
  const warn = console.warn;
  console.warn = () => {};
  try {
    const p = await open({ ribbon: async () => { throw new Error("no WebGL2 context"); } });
    try { assert.match(lastText(p), /Shown as trace, coloured by/); } finally { p.close(); }
    const q = await open();
    try {
      assert.match(lastText(q), /Shown as cartoon/);
      await q.call("capture_view");
      await act(async () => q.log.options.onLost());
      await tick(5);
      assert.match(lastText(q), /Shown as trace/);
      assert.equal(q.log.sent.at(-1).content.length, 1, "das Bild der ausgefallenen Ansicht ist weg");
    } finally { q.close(); }
  } finally { console.warn = warn; }
});

test("nach dem Umweg über das Schema steht die Beschriftung sofort wieder da, ohne neues Bild des Zeichners", async () => {
  const p = await open({ data: ANTIBODY });
  const label = () => p.container.querySelector("[data-highlight-label] text");
  try {
    await p.call("highlight_residues", { chain: "A", ranges: [{ from: 6, to: 7 }], label: "site" });
    p.log.options.onDraw(() => [100, 100], 800, 500);
    assert.equal(label().getAttribute("visibility"), "visible");
    const spot = label().getAttribute("x");
    await click(buttonByText(p.container, "Scheme"));
    assert.ok(!label() || label().closest("svg").style.display === "none", "über dem Schema unsichtbar");
    await click(buttonByText(p.container, "Structure"));
    assert.equal(label().getAttribute("visibility"), "visible");
    assert.equal(label().getAttribute("x"), spot);
    assert.notEqual(label().closest("svg").style.display, "none");
  } finally { p.close(); }
});

test("dreht der Nutzer, während der Host das Bild annimmt, behauptet die Aufnahme nicht, es liege im Kontext", async () => {
  let release, view = { turn: IDENTITY, zoom: 1, pan: [0, 0] };
  const p = await open({ extra: { getView: () => view, setView: async (v) => { view = v; } },
    answer: (q) => (q.content.length > 1 ? new Promise((r) => { release = r; }) : null) });
  try {
    let done = null;
    await act(async () => { p.app.oncalltool({ name: "capture_view", arguments: {} }).then((r) => { done = r; }); });
    await tick(5);
    assert.equal(done, null, "wartet auf den Host");
    await act(async () => { view = { ...view, zoom: 2 }; p.log.options.onUser(); });
    await act(async () => release());
    await tick(5);
    assert.doesNotMatch(said(done), /reported state/);
    assert.deepEqual(done.content.map((c) => c.type), ["text", "image"], "das Bild kommt dann mit dem Ergebnis");
    assert.match(said(done), /zoom 1\.0×/, "Text zum Bild, nicht zur Lage danach");
    assert.match(said(done), /view has changed since/);
    assert.equal(p.log.sent.at(-1).content.length, 1);
  } finally { p.close(); }
});
