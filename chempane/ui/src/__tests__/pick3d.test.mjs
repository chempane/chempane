// W24: Atome im 3D-Modell antippen, Werte ablesen, Claude genau danach fragen. Ziehen dreht und wählt nie.
import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import { readFileSync } from "node:fs";
import React, { act } from "react";

import { AppContext } from "../AppContext";
import { ModelContextProvider } from "../ModelContext";
import Ball3DCanvas from "../components/Ball3DCanvas";
import Molecule3DView from "../Molecule3DView";
import { buttonByText, click, render, textOf } from "./harness.mjs";

const CASES = JSON.parse(readFileSync(new URL("../utils/__fixtures__/konformere.json", import.meta.url), "utf8"));
const WATER = { type: "molecule3d", name: "water", subtitle: "PubChem 3D · Computed conformer", files: {},
  atoms: CASES[0].atoms, bonds: [{ a: 0, b: 1, order: 1 }, { a: 0, b: 2, order: 1 }] };
const CYCLOHEXANE = { type: "molecule3d", name: "cyclohexane", files: {}, atoms: CASES[2].atoms,
  bonds: [0, 1, 2, 3, 4, 5].map((i) => ({ a: i, b: (i + 1) % 6, order: 1 })) };

let open = null;
afterEach(() => { open?.unmount(); open = null; });
function mount(data, caps = { message: { text: {} }, updateModelContext: { text: {} } }) {
  const log = [];
  const app = { getHostCapabilities: () => caps,
    updateModelContext: async (p) => (log.push(["context", p.content[0].text]), {}),
    sendMessage: async (p) => (log.push(["message", p.content[0].text]), {}) };
  open = render(React.createElement(AppContext.Provider, { value: app },
    React.createElement(ModelContextProvider, { app, delay: 0 }, React.createElement(Molecule3DView, { data }))));
  return { ...open, log };
}
const fire = (el, type, x, y, more = {}) => act(async () => {
  el.dispatchEvent(new window.MouseEvent(type, { bubbles: true, cancelable: true, clientX: x, clientY: y, ...more }));
});
const ball = (c, i) => c.querySelector(`circle[data-atom="${i}"]`);
const tap = async (c, i, by = 0) => {
  await fire(ball(c, i), "pointerdown", 100, 100);
  if (by) await fire(c.querySelector("svg"), "pointermove", 100 + by, 100);
  await fire(c.querySelector("svg"), "pointerup", 100 + by, 100);
};
const status = (c) => textOf(c.querySelector(".selection-text"));
const picked = (c) => [...c.querySelectorAll('.select-chip[aria-pressed="true"]')].map((b) => b.textContent);
const layer = (c) => c.querySelector("[data-overlay]");

test("Antippen: ein Atom, dann Abstand, Winkel; Knöpfe und Bild zeigen dieselbe Auswahl", async () => {
  const { container: c } = mount(WATER);
  assert.equal(layer(c), null);
  await tap(c, 1);
  assert.equal(status(c), "H2 · hydrogen, bonded to O1");
  await tap(c, 0);
  assert.equal(status(c), "H2–O1 · distance 0.97 Å in this computed conformer · bonded");
  await tap(c, 2);
  assert.equal(status(c), "H2–O1–H3 · angle 104.0° in this computed conformer");
  assert.deepEqual(picked(c), ["O1", "H2", "H3"]);
  assert.equal(layer(c).querySelectorAll("circle").length, 3);
  assert.match(layer(c).textContent, /104\.0°/);
  await tap(c, 2);
  assert.match(status(c), /^H2–O1 · distance/);
});

test("Vier Atome ergeben den Torsionswinkel, ein fünftes beginnt neu", async () => {
  const { container: c } = mount(CYCLOHEXANE);
  for (const i of [0, 1, 2, 3]) await tap(c, i);
  assert.equal(status(c), "C1–C2–C3–C4 · torsion angle 54.3° in this computed conformer");
  await tap(c, 4);
  assert.match(status(c), /^C5 · carbon/);
});

test("Ziehen wählt nie: auch vom Atom aus nicht, auch nicht zurück am Startpunkt, auch nicht nach pointercancel", async () => {
  const { container: c } = mount(WATER);
  const svg = c.querySelector("svg");
  const at = () => ball(c, 1).getAttribute("cx");
  const before = at();
  await tap(c, 1, 30);
  assert.notEqual(at(), before, "Ziehen dreht weiter");
  assert.deepEqual(picked(c), []);
  await fire(ball(c, 1), "pointerdown", 100, 100);
  await fire(svg, "pointermove", 140, 100);
  await fire(svg, "pointermove", 100, 100);
  await fire(svg, "pointerup", 100, 100);
  assert.deepEqual(picked(c), [], "Hin und zurück ist Ziehen");
  await fire(ball(c, 1), "pointerdown", 100, 100);
  await fire(svg, "pointercancel", 100, 100);
  await fire(svg, "pointerup", 100, 100);
  assert.deepEqual(picked(c), []);
  await fire(ball(c, 1), "pointerdown", 100, 100, { button: 2 });
  await fire(svg, "pointerup", 100, 100, { button: 2 });
  assert.deepEqual(picked(c), [], "rechte Taste");
});

test("Ein zittriger Klick wählt und lässt die Ansicht stehen; nach dem Drehen gelten dieselben Werte", async () => {
  const { container: c } = mount(WATER);
  const at = () => ball(c, 2).getAttribute("cx");
  const before = at();
  await tap(c, 0, 2);
  assert.equal(at(), before);
  assert.deepEqual(picked(c), ["O1"]);
  await tap(c, 1);
  const text = status(c);
  const svg = c.querySelector("svg");
  await fire(svg, "pointerdown", 10, 10);
  await fire(svg, "pointermove", 150, 90);
  await fire(svg, "pointerup", 150, 90);
  assert.notEqual(at(), before);
  assert.equal(status(c), text);
  await click(buttonByText(c, "Reset view"));
  assert.equal(at(), before);
  assert.equal(status(c), text, "Reset view betrifft nur die Drehung");
});

test("Tastaturweg: jedes Atom hat einen Knopf, Escape und Clear heben auf", async () => {
  const { container: c } = mount(WATER);
  await click(buttonByText(c, "O1"));
  await click(buttonByText(c, "H2"));
  assert.match(status(c), /^O1–H2 · distance 0\.97/);
  await act(async () => { document.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true })); });
  assert.deepEqual(picked(c), []);
  assert.match(status(c), /^Pick atoms in order/);
  await click(buttonByText(c, "O1"));
  await click(buttonByText(c, "Clear"));
  assert.deepEqual(picked(c), []);
});

test("Satz und Kontext nennen Stoff, Atome, Wert und dass gerechnet wurde; „gemessen“ steht nirgends", async () => {
  const { container: c, log } = mount(WATER);
  assert.ok(buttonByText(c, "Explain the shape"));
  for (const [ids, label, word] of [[[1], "Explain this atom"], [[1, 0], "Explain this distance", "0.97 Å"], [[1, 0, 2], "Explain this angle", "104.0°"]]) {
    for (const i of ids) await tap(c, i);
    await click(buttonByText(c, label));
    const [, text] = log.filter(([k]) => k === "message").at(-1);
    assert.match(text, /water/);
    assert.match(text, /H2 \(on O1\)/);
    if (word) {
      assert.ok(text.includes(word), text);
      assert.match(text, /in this computed conformer/);
      const context = log.filter(([k]) => k === "context").at(-1)[1];
      assert.ok(context.includes(word) && /in this computed conformer/.test(context), context);
    }
    assert.doesNotMatch(text + c.textContent, /measured/i);
    await click(buttonByText(c, "Clear"));
  }
});

test("Drei Atome auf einer Linie: Zeile und Satz sagen, dass es keinen Torsionswinkel gibt", async () => {
  const ethyne = { type: "molecule3d", name: "ethyne", files: {}, atoms: ["C", "C", "H", "H"].map((symbol, i) => ({ symbol, x: [0, 1.2, -1.06, 2.26][i], y: 0, z: 0 })),
    bonds: [{ a: 0, b: 1, order: 3 }, { a: 0, b: 2, order: 1 }, { a: 1, b: 3, order: 1 }] };
  const { container: c, log } = mount(ethyne);
  for (const n of ["H3", "C1", "C2", "H4"]) await click(buttonByText(c, n));
  assert.match(status(c), /^H3–C1–C2–H4 · torsion angle not defined/);
  await click(buttonByText(c, "Explain this torsion angle"));
  assert.match(log.filter(([k]) => k === "message").at(-1)[1], /not defined in this computed conformer/);
});

test("Ohne Host-Nachricht keine Frageknöpfe, die Auswahl geht trotzdem", async () => {
  const { container: c } = mount(WATER, {});
  assert.equal(c.querySelector(".continue-row"), null);
  await tap(c, 0);
  assert.deepEqual(picked(c), ["O1"]);
});

test("Der Viewer im Molekül-Panel bleibt ohne Auswahl, wie er war", async () => {
  open = render(React.createElement(Ball3DCanvas, { atoms: WATER.atoms, bonds: WATER.bonds }));
  assert.equal(open.container.querySelector("[data-atom]"), null);
});
