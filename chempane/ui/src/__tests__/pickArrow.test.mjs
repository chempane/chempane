// W24: einen Elektronenpfeil wählen. Im Übungsmodus steht vor dem Aufdecken nichts davon im DOM.
import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import React, { act } from "react";

import { AppContext } from "../AppContext";
import { ModelContextProvider } from "../ModelContext";
import MechanismView from "../MechanismView";
import { buttonByText, click, render, textOf } from "./harness.mjs";

const NAMED = [
  { id: "arrow1", electrons: 2, from: "lone pair on O⁻", to: "C", detail: "from a lone pair on O⁻ (HO⁻) to C (CH₃, bonded to Br)" },
  { id: "arrow2", electrons: 2, from: "C–Br bond", to: "Br", detail: "from the C–Br bond (CH₃–Br) to Br (bonded to CH₃)" },
];
const GEO = [{ src: [0, 0], ctrl: [50, 40], tip: [100, 0], src_map: 3, tgt_map: 1 }, { src: [120, 0], ctrl: [140, 30], tip: [160, 0], src_map: 1, tgt_map: 2 }];
const PATH = '<path class="arrow" d="M 0 0 Q 1 1 2 2" /><polygon points="0,0 1,1 2,2" />';
const svg = (named) => `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 200 100'>${named.length ? `<desc id="chempane-arrows">${JSON.stringify({ v: 1, arrows: named })}</desc>` : ""}`
  + `<g class='mechanism-overlay' data-geometry='${JSON.stringify({ arrows: GEO.slice(0, named.length) })}'>${PATH.repeat(named.length)}</g></svg>`;
const DATA = { type: "mechanism", name: "Test", reaction_type: "sn1", current_step: 1, steps: [
  { svg: svg(NAMED), label: "Attack" }, { svg: svg(NAMED.slice(1)), label: "Departure" }, { svg: svg([]), label: "Products" }] };

let open = null;
afterEach(() => { open?.unmount(); open = null; });
function mount(data = DATA) {
  const log = [];
  const app = { getHostCapabilities: () => ({ message: { text: {} }, updateModelContext: { text: {} } }),
    updateModelContext: async (p) => (log.push(["context", p.content[0].text]), {}), sendMessage: async (p) => (log.push(["message", p.content[0].text]), {}) };
  open = render(React.createElement(AppContext.Provider, { value: app },
    React.createElement(ModelContextProvider, { app, delay: 0 }, React.createElement(MechanismView, { data }))));
  return { c: open.container, log };
}
const chip = (c, n) => [...c.querySelectorAll(".select-chip")].find((b) => b.textContent.startsWith(`Arrow ${n}`));
const status = (c) => textOf(c.querySelector(".selection-text"));
const marked = (c) => c.querySelector(".mech-pick path[data-picked]")?.getAttribute("data-picked");
// jsdom kennt keine Maße: ein SVG 200 × 100 am Ursprung, eine Einheit je Pixel
const sized = (el) => {
  Object.defineProperty(el, "viewBox", { value: { baseVal: { x: 0, y: 0, width: 200, height: 100 } }, configurable: true });
  el.getBoundingClientRect = () => ({ left: 0, top: 0, width: 200, height: 100 });
};
const LEAK = /lone pair|C–Br|→ C|HO⁻|Arrow \d|src_map|chempane-arrows|data-geometry/;

test("Schrittmodus: Knopf wählt, das Bild markiert, der Satz und der Kontext nennen Start und Ziel", async () => {
  const { c, log } = mount();
  assert.equal(chip(c, 1).textContent, "Arrow 1lone pair on O⁻ → C");
  await click(chip(c, 1));
  assert.equal(status(c), "Arrow 1 · lone pair on O⁻ → C");
  assert.equal(marked(c), "arrow1");
  await click(buttonByText(c, "Explain this arrow"));
  assert.ok(log.filter(([k]) => k === "message").at(-1)[1].includes(NAMED[0].detail));
  assert.ok(log.filter(([k]) => k === "context").at(-1)[1].includes(NAMED[0].detail));
  await click(chip(c, 2));
  assert.equal(marked(c), "arrow2", "genau einer gilt");
  await click(chip(c, 2));
  assert.equal(marked(c), undefined);
});

test("Klick ins Bild trifft den Bogen; Escape löst", async () => {
  const { c } = mount();
  const el = c.querySelector(".mech-step-svg svg");
  sized(el);
  await act(async () => { el.dispatchEvent(new window.MouseEvent("click", { bubbles: true, clientX: 50, clientY: 20 })); });
  assert.equal(marked(c), "arrow1");
  await act(async () => { document.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true })); });
  assert.equal(marked(c), undefined);
});

test("Schrittwechsel löst die Auswahl; ein Schritt ohne Pfeile sagt es", async () => {
  const { c, log } = mount();
  await click(chip(c, 1));
  await click(buttonByText(c, "Next"));
  assert.equal(marked(c), undefined);
  assert.match(textOf(chip(c, 1)), /C–Br bond → Br/);
  await click(buttonByText(c, "Back"));
  assert.equal(marked(c), undefined, "kommt nicht von selbst wieder");
  await click(buttonByText(c, "Next"));
  await click(buttonByText(c, "Next"));
  assert.match(status(c), /No electron arrows/);
  await click(buttonByText(c, "Explain this step"));
  assert.doesNotMatch(log.filter(([k]) => k === "context").at(-1)[1], /lone pair|Selected/);
});

test("Übungsmodus: verdeckt nichts im DOM, auch nicht nach einer Auswahl im Schrittmodus; aufgedeckt wählbar", async () => {
  const { c, log } = mount();
  await click(chip(c, 1));
  await click(buttonByText(c, "Practice"));
  assert.doesNotMatch(c.innerHTML, LEAK);
  await act(async () => { await new Promise((r) => setTimeout(r, 20)); });
  assert.doesNotMatch(log.filter(([k]) => k === "context").at(-1)[1], /lone pair/);
  // Ein Klick auf die Stelle des verdeckten Pfeils verrät auch nichts
  const el = c.querySelector(".mech-step-svg svg");
  sized(el);
  await act(async () => { el.dispatchEvent(new window.MouseEvent("click", { bubbles: true, clientX: 50, clientY: 20 })); });
  assert.doesNotMatch(c.innerHTML, LEAK);
  await click(buttonByText(c, "Show arrows"));
  await click(chip(c, 1));
  assert.equal(marked(c), "arrow1");
  await click(buttonByText(c, "Next step"));
  assert.doesNotMatch(c.innerHTML, LEAK, "der nächste Schritt ist wieder verdeckt");
  await click(buttonByText(c, "Show arrows"));
  await click(buttonByText(c, "Next step"));
  await click(buttonByText(c, "Show step"));
  await click(buttonByText(c, "Start over"));
  assert.doesNotMatch(c.innerHTML, LEAK, "Start over verdeckt alles");
});

test("Alter Chat ohne Block: keine Auswahlzeile, sonst wie bisher", async () => {
  const old = { ...DATA, steps: DATA.steps.map((s) => ({ ...s, svg: s.svg.replace(/<desc.*<\/desc>/, "") })) };
  const { c } = mount(old);
  assert.equal(c.querySelector(".select-panel"), null);
  assert.ok(buttonByText(c, "Explain this step"));
});

test("Übersicht: die Kacheln tragen die Beschreibung nicht doppelt im DOM", async () => {
  const { c } = mount({ ...DATA, current_step: 0 });
  assert.equal(c.querySelector("desc"), null);
  assert.equal(c.querySelector(".select-panel"), null);
});
