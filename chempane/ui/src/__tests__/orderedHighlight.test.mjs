// Bestellte Markierung (generate_molecule highlight=…): das Panel startet mit ihr als
// festgehaltener Auswahl, nennt sie in einer Zeile und lässt sie lösen. Hover und Klicks
// auf andere Chips verhalten sich wie bisher — die Markierung ist derselbe eine Pin.
import assert from "node:assert/strict";
import { afterEach, beforeEach, test } from "node:test";

import React, { act } from "react";

import { AppContext } from "../AppContext";
import { ModelContextProvider } from "../ModelContext";
import MoleculeView from "../MoleculeView";
import { exportDeps } from "../components/ExportPngButton";
import { moleculeContext } from "../utils/modelContext.js";
import { MOLECULE } from "./fixtures.mjs";
import { buttonByText, click, render, textOf } from "./harness.mjs";

let original;
beforeEach(() => {
  original = Element.prototype.getBoundingClientRect;
  Element.prototype.getBoundingClientRect = () => ({ left: 0, top: 0, width: 400, height: 200, right: 400, bottom: 200, x: 0, y: 0 });
});
afterEach(() => {
  Element.prototype.getBoundingClientRect = original;
});

const CAPS = { message: { text: {} }, updateModelContext: { text: {} } };
const ESTER = { kind: "group", label: "Ester", group: "Ester", atomIndices: [0, 1, 2], count: 1, color: "#d35400" };
const STEREO = { kind: "keyword", label: "Stereocenters", group: "", atomIndices: [1], count: 1, color: "#23796d" };

function mount(data) {
  const app = { getHostCapabilities: () => CAPS, callServerTool: async () => ({ isError: true }),
    updateModelContext: async () => ({}), sendMessage: async () => ({}) };
  return render(React.createElement(AppContext.Provider, { value: app },
    React.createElement(ModelContextProvider, { app, delay: 10_000 }, React.createElement(MoleculeView, { data }))));
}
const chip = (c) => c.querySelector("button.functional-group");
const note = (c) => c.querySelector(".highlight-note");
const glowColor = (c) => c.querySelector(".group-glow")?.style.getPropertyValue("--group-color") || "";
const fire = (el, type) => act(async () => {
  el.dispatchEvent(new window.MouseEvent(type, { bubbles: true, cancelable: true }));
});

test("ohne highlight keine Zeile und keine Markierung", () => {
  const { container, unmount } = mount(MOLECULE);
  assert.equal(Boolean(note(container)), false);
  assert.equal(Boolean(container.querySelector(".group-glow")), false);
  assert.equal(chip(container).getAttribute("aria-pressed"), "false");
  unmount();
});

test("bestellte Gruppe: Chip von Anfang an festgehalten, Glow und Zeile ohne Klick", () => {
  const { container, unmount } = mount({ ...MOLECULE, highlight: ESTER });
  assert.equal(chip(container).getAttribute("aria-pressed"), "true");
  assert.ok(container.querySelector(".group-glow"), "Glow fehlt");
  assert.equal(glowColor(container), "#d35400");
  assert.match(textOf(note(container)), /Marked as requested/);
  assert.match(textOf(note(container)), /Ester/);
  unmount();
});

test("bestellte Gruppe lässt sich lösen: Clear nimmt Pin, Glow und Zeile", async () => {
  const { container, unmount } = mount({ ...MOLECULE, highlight: ESTER });
  await click(buttonByText(note(container), "Clear"));
  assert.equal(chip(container).getAttribute("aria-pressed"), "false");
  assert.equal(Boolean(note(container)), false);
  assert.equal(Boolean(container.querySelector(".group-glow")), false);
  unmount();
});

test("Schlüsselwort: eigene Farbe, Hover auf einen Chip ist Vorschau, danach wieder die Markierung", async () => {
  const { container, unmount } = mount({ ...MOLECULE, highlight: STEREO });
  assert.equal(glowColor(container), "#23796d");
  assert.equal(chip(container).getAttribute("aria-pressed"), "false");
  assert.match(textOf(note(container)), /Stereocenters/);
  await fire(chip(container), "mouseover");
  assert.equal(glowColor(container), "#d35400", "Hover zeigt die Gruppe");
  await fire(chip(container), "mouseout");
  assert.equal(glowColor(container), "#23796d", "nach dem Hover wieder die bestellte Markierung");
  assert.ok(note(container));
  unmount();
});

test("Klick auf einen anderen Chip ersetzt die bestellte Markierung", async () => {
  const { container, unmount } = mount({ ...MOLECULE, highlight: STEREO });
  await click(chip(container));
  assert.equal(chip(container).getAttribute("aria-pressed"), "true");
  assert.equal(Boolean(note(container)), false);
  assert.equal(glowColor(container), "#d35400");
  unmount();
});

test("ohne funktionelle Gruppen steht die Zeile trotzdem da", () => {
  const { container, unmount } = mount({ ...MOLECULE, functionalGroups: [], highlight: STEREO });
  assert.ok(note(container));
  assert.ok(container.querySelector(".group-glow"));
  unmount();
});

test("Modellkontext nennt die bestellte Markierung mit Atomen, gelöst nicht mehr", () => {
  const data = { ...MOLECULE, highlight: STEREO };
  const text = moleculeContext(data, { view: "structure", pinned: { kind: "ordered" } });
  assert.match(text, /Marked on request: Stereocenters \(1\), atom indices 1/);
  assert.doesNotMatch(moleculeContext(data, { view: "structure", pinned: null }), /Marked on request/);
  assert.doesNotMatch(moleculeContext(data, { view: "study", pinned: { kind: "ordered" } }), /Marked on request/);
});

// Export PNG (Knopf → svgToPngBlob, Kopie oder save_png): die Datei muss tragen, was die
// Vorschau zeigt. Vorher ging die bestellte Markierung beim Export verloren (11.12.2026).
async function exported(container) {
  const sources = [];
  const orig = { ...exportDeps };
  exportDeps.svgToPngBlob = async (svg) => { sources.push(svg); return new Blob(["png"], { type: "image/png" }); };
  exportDeps.copyPngToClipboard = async () => {};
  try {
    await click(container.querySelector(".export-png"));
    await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
  } finally {
    Object.assign(exportDeps, orig);
  }
  assert.equal(sources.length, 1, "Export lief nicht");
  return sources[0];
}

test("Export PNG trägt die bestellte Gruppe in ihrer Farbe", async () => {
  const { container, unmount } = mount({ ...MOLECULE, highlight: ESTER });
  const svg = await exported(container);
  assert.match(svg, /class='chempane-mark'/);
  assert.match(svg, /stroke='#d35400'/);
  unmount();
});

test("Export PNG trägt ein bestelltes Schlüsselwort (Überlagerung, kein Chip)", async () => {
  const { container, unmount } = mount({ ...MOLECULE, highlight: STEREO });
  const svg = await exported(container);
  assert.match(svg, /class='chempane-mark'/);
  assert.match(svg, /fill='#23796d'/);
  unmount();
});

test("Export PNG nach Clear und ohne highlight: die Zeichnung wie geliefert", async () => {
  const cleared = mount({ ...MOLECULE, highlight: ESTER });
  await click(buttonByText(note(cleared.container), "Clear"));
  assert.equal(await exported(cleared.container), MOLECULE.svg);
  cleared.unmount();
  const plain = mount(MOLECULE);
  assert.equal(await exported(plain.container), MOLECULE.svg);
  plain.unmount();
});
