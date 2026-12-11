// Hybridisierung im Molekül-Panel: eine zweite Chip-Zeile. Hover ist Vorschau, Klick hält
// fest; die Markierung liegt über der Zeichnung und teilt sich den einen Pin mit den
// funktionellen Gruppen (nie zwei Festlegungen zugleich).
import assert from "node:assert/strict";
import { test } from "node:test";

import React, { act } from "react";

import { AppContext } from "../AppContext";
import { ModelContextProvider } from "../ModelContext";
import MoleculeView from "../MoleculeView";
import { moleculeContext } from "../utils/modelContext.js";
import { resolveHighlight } from "../utils/highlight.js";
import { MOLECULE } from "./fixtures.mjs";
import { click, render, textOf } from "./harness.mjs";

const HYB = [
  { name: "sp³", kind: "label", atomIndices: [0], count: 1, color: "#4C78A8", note: "Tetrahedral centres." },
  { name: "sp²", kind: "label", atomIndices: [1, 2], count: 2, color: "#F58518", note: "Trigonal planar centres." },
  { name: "lone pair in conjugation", kind: "caveat", atomIndices: [2], count: 1, color: "#B279A2", note: "Counted as sp² because the lone pair is delocalised." },
];
const DATA = { ...MOLECULE, hybridization: HYB };
const CAPS = { message: { text: {} }, updateModelContext: { text: {} } };

function mount(data) {
  const app = { getHostCapabilities: () => CAPS, callServerTool: async () => ({ isError: true }),
    updateModelContext: async () => ({}), sendMessage: async () => ({}) };
  return render(React.createElement(AppContext.Provider, { value: app },
    React.createElement(ModelContextProvider, { app, delay: 10_000 }, React.createElement(MoleculeView, { data }))));
}
const toggle = (c) => c.querySelector("button.hybridization-toggle");
const chips = (c) => [...c.querySelectorAll("button.hybridization-chip")];
const chip = (c, label) => chips(c).find((b) => b.textContent.startsWith(label));
const fire = (el, type) => act(async () => {
  el.dispatchEvent(new window.MouseEvent(type, { bubbles: true, cancelable: true }));
});

test("ohne Hybridisierung im Payload gibt es weder Knopf noch Zeile", () => {
  const { container, unmount } = mount(MOLECULE);
  assert.equal(Boolean(toggle(container)), false);
  assert.equal(Boolean(container.querySelector("[aria-label='Hybridization']")), false);
  unmount();
});

test("zugeklappt bis zum Klick auf „Hybridization“; Zuklappen löst die Festlegung", async () => {
  const { container, unmount } = mount(DATA);
  assert.equal(toggle(container).getAttribute("aria-expanded"), "false");
  assert.equal(chips(container).length, 0);
  await click(toggle(container));
  assert.equal(toggle(container).getAttribute("aria-expanded"), "true");
  await click(chip(container, "sp²"));
  await click(toggle(container));
  assert.equal(chips(container).length, 0);
  await click(toggle(container));
  assert.equal(chip(container, "sp²").getAttribute("aria-pressed"), "false");
  unmount();
});

test("ohne funktionelle Gruppen steht der Knopf allein, ohne Gruppen-Hinweis", async () => {
  const { container, unmount } = mount({ ...DATA, functionalGroups: [] });
  assert.ok(toggle(container));
  assert.equal(Boolean(container.querySelector(".group-note")), false);
  unmount();
});

test("Chips mit Zahl; Klick hält fest und zeigt die Erklärung, zweiter Klick löst", async () => {
  const { container, unmount } = mount(DATA);
  await click(toggle(container));
  assert.deepEqual(chips(container).map(textOf), ["sp³1", "sp²2", "lone pair in conjugation1"]);
  const sp2 = chip(container, "sp²");
  assert.equal(sp2.getAttribute("aria-pressed"), "false");
  await click(sp2);
  assert.equal(sp2.getAttribute("aria-pressed"), "true");
  assert.match(textOf(container.querySelector(".hybridization-note")), /Trigonal planar centres\./);
  await click(sp2);
  assert.equal(sp2.getAttribute("aria-pressed"), "false");
  assert.equal(Boolean(container.querySelector(".hybridization-note")), false);
  unmount();
});

test("Hover ist Vorschau und löscht die Festlegung nicht", async () => {
  const { container, unmount } = mount(DATA);
await click(toggle(container));
  await click(chip(container, "sp²"));
  const sp3 = chip(container, "sp³");
  await fire(sp3, "mouseover");
  assert.match(textOf(container.querySelector(".hybridization-note")), /Tetrahedral centres\./);
  await fire(sp3, "mouseout");
  assert.match(textOf(container.querySelector(".hybridization-note")), /Trigonal planar centres\./);
  assert.equal(chip(container, "sp²").getAttribute("aria-pressed"), "true");
  unmount();
});

test("ein Pin: eine funktionelle Gruppe festhalten löst die Hybridisierung und umgekehrt", async () => {
  const { container, unmount } = mount(DATA);
await click(toggle(container));
  const group = container.querySelector("button.functional-group");
  await click(chip(container, "sp²"));
  await click(group);
  assert.equal(chip(container, "sp²").getAttribute("aria-pressed"), "false");
  assert.equal(group.getAttribute("aria-pressed"), "true");
  await click(chip(container, "sp³"));
  assert.equal(group.getAttribute("aria-pressed"), "false");
  assert.equal(chip(container, "sp³").getAttribute("aria-pressed"), "true");
  unmount();
});

test("resolveHighlight: Stereo vor Gruppe vor Überlagerung vor Einzelatom", () => {
  const overlay = { atomIndices: [1, 2], color: "#F58518" };
  assert.deepEqual(resolveHighlight({ overlay }), overlay);
  assert.deepEqual(resolveHighlight({ overlay, pinnedAtom: 0 }), overlay);
  const groups = [{ name: "Ester", atomIndices: [5], color: "#111" }];
  assert.deepEqual(resolveHighlight({ groups, hoveredGroup: "Ester", overlay }), { atomIndices: [5], color: "#111" });
  assert.equal(resolveHighlight({ atomIndices: [9], overlay }).atomIndices[0], 9);
});

test("Modellkontext nennt die Zuordnung und die festgehaltene Gruppe mit ihren Atomen", () => {
  const data = { ...DATA, atoms: [{ idx: 0, el: "C" }, { idx: 1, el: "C" }, { idx: 2, el: "N" }] };
  const text = moleculeContext(data, { view: "structure" });
  assert.match(text, /Hybridization \(heavy atoms\): sp³ 1 · sp² 2 · lone pair in conjugation 1/);
  const pinned = moleculeContext(data, { view: "structure", hybridization: "sp²" });
  assert.match(pinned, /Pinned hybridization group: sp² \(C2, N3\)/);
  assert.doesNotMatch(moleculeContext(data, { view: "study" }), /Hybridization/);
});
