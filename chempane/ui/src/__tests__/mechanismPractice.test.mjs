// Lernmodus im Mechanismus-Panel (11.12.2026): Reiter „Practice“. Der Schritt steht ohne seine
// Bogenpfeile und ohne Bezeichnung da, bis „Show arrows“ ihn aufdeckt; „Next step“ verdeckt den
// nächsten. Nichts im DOM (Text, title, aria-label) nennt die Bezeichnung eines verdeckten Schritts.
// Sichtbarkeit der Pfeile selbst misst test:host — jsdom wendet kein CSS an; hier zählen der
// Schalter an der Zeichnung und die Regel in b-graphics.css.
import assert from "node:assert/strict";
import { test } from "node:test";
import { readFileSync } from "node:fs";

import React from "react";

import { AppContext } from "../AppContext";
import { ModelContextProvider } from "../ModelContext";
import MechanismView from "../MechanismView";
import { buttonByText, click, render, textOf } from "./harness.mjs";

const ARROW = '<path class="arrow" d="M 1 1 Q 2 2 3 3" fill="none" stroke="#e74c3c" stroke-width="2.8" /><polygon points="3,3 1,2 2,1" fill="#e74c3c" />';
const svg = (arrows) => `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 10 10'><g class='mechanism-overlay'>${ARROW.repeat(arrows)}</g></svg>`;
const STEPS = [
  { svg: svg(0), label: "Reactants", is_transition_state: false },
  { svg: svg(1), label: "Leaving group departs", is_transition_state: false },
  { svg: svg(2), label: "Product (Markovnikov orientation)", is_transition_state: false },
];
const DATA = { type: "mechanism", name: "Test mechanism", reaction_type: "sn1", steps: STEPS, current_step: 0 };
const ALL = { message: { text: {} }, updateModelContext: { text: {} } };

function mount({ data = DATA, caps = ALL } = {}) {
  const log = [];
  const app = {
    getHostCapabilities: () => caps,
    callServerTool: async () => ({ isError: true }),
    updateModelContext: async (p) => (log.push(["context", p.content[0].text]), {}),
    sendMessage: async (p) => (log.push(["message", p.content[0].text]), {}),
  };
  const view = render(React.createElement(AppContext.Provider, { value: app },
    React.createElement(ModelContextProvider, { app, delay: 10_000 }, React.createElement(MechanismView, { data }))));
  return { ...view, log };
}

/** Text plus alle Attributwerte außerhalb der Zeichnung — Tooltips und aria-label zählen mit. */
function everything(container) {
  const els = [...container.querySelectorAll("*")].filter((el) => !el.closest("svg"));
  return `${container.textContent} ${els.flatMap((el) => [...el.attributes].map((a) => a.value)).join(" ")}`;
}
const drawing = (c) => c.querySelector(".mech-step-svg");
const covered = (c) => drawing(c)?.getAttribute("data-arrows") === "covered";
const tabs = (c) => [...c.querySelectorAll("[role='tab']")].map((t) => t.textContent.trim());

test("aus: Reiter Overview und Step by step wie bisher, dazu Practice; nichts verdeckt", async () => {
  const { container, unmount } = mount();
  assert.deepEqual(tabs(container), ["Overview", "Step by step", "Practice"]);
  assert.match(textOf(container), /Product \(Markovnikov orientation\)/, "Übersicht zeigt die Bezeichnungen");
  await click(buttonByText(container, "Step by step"));
  assert.equal(covered(container), false);
  assert.equal(drawing(container).hasAttribute("data-arrows"), false, "Schrittmodus trägt den Lernschalter");
  assert.match(textOf(container), /Step 1 \/ 3/);
  assert.ok(buttonByText(container, "Export PNG") || container.querySelector("[aria-label='Export as PNG']"), "Export fehlt");
  unmount();
});

test("an: Schritt verdeckt, neutrale Beschriftung, keine Bezeichnung im DOM, keine Übersicht, kein Export", async () => {
  const { container, unmount } = mount();
  await click(buttonByText(container, "Practice"));
  assert.equal(container.querySelector(".mechanism-panel").getAttribute("data-mode"), "practice");
  assert.equal(container.querySelector(".mech-stage").getAttribute("data-mode"), "step", "Bühnenhöhe des Schrittmodus");
  assert.equal(container.querySelector(".mech-overview"), null, "Übersicht im Lernmodus sichtbar");
  assert.equal(covered(container), true, "Pfeile nicht verdeckt");
  assert.match(textOf(container), /Step 1 of 3/);
  for (const secret of [/Reactants/, /Leaving group/, /Markovnikov/]) {
    assert.doesNotMatch(everything(container), secret, `verrät ${secret}`);
  }
  assert.match(textOf(container), /What does this/, "Frage fehlt");
  assert.ok(buttonByText(container, "Show step"), "Schritt ohne Pfeile: „Show step“");
  assert.equal(container.querySelector("[aria-label='Export as PNG']"), null, "Export im verdeckten Zustand");
  unmount();
});

test("Show arrows deckt auf, Next step verdeckt den nächsten, Back zeigt Aufgedecktes", async () => {
  const { container, unmount } = mount();
  await click(buttonByText(container, "Practice"));
  await click(buttonByText(container, "Show step"));
  assert.equal(covered(container), false);
  assert.match(textOf(container), /Reactants/);
  assert.ok(container.querySelector("[aria-label='Export as PNG']"), "Export nach dem Aufdecken");
  await click(buttonByText(container, "Next step"));
  assert.match(textOf(container), /Step 2 of 3/);
  assert.equal(covered(container), true, "nächster Schritt nicht verdeckt");
  assert.match(textOf(container), /What happens next\?/);
  assert.doesNotMatch(everything(container), /Leaving group/);
  await click(buttonByText(container, "Show arrows"));
  assert.equal(covered(container), false);
  assert.match(textOf(container), /Leaving group departs/);
  await click(buttonByText(container, "Back"));
  assert.match(textOf(container), /Step 1 of 3/);
  assert.equal(covered(container), false, "Aufgedecktes wieder verdeckt");
  assert.match(textOf(container), /Reactants/);
  // Punkt zu einem noch verdeckten Schritt: neutral
  await click(container.querySelector("[aria-label='Step 3']"));
  assert.equal(covered(container), true);
  assert.doesNotMatch(everything(container), /Markovnikov/);
  unmount();
});

test("Ende: ruhiger Abschluss, Start over verdeckt alles wieder", async () => {
  const { container, unmount } = mount();
  await click(buttonByText(container, "Practice"));
  await click(buttonByText(container, "Show step"));
  await click(buttonByText(container, "Next step"));
  await click(buttonByText(container, "Show arrows"));
  await click(buttonByText(container, "Next step"));
  await click(buttonByText(container, "Show arrows"));
  assert.match(textOf(container), /Product \(Markovnikov orientation\)/);
  assert.match(textOf(container), /All 3 steps revealed/);
  assert.equal(buttonByText(container, "Next step"), undefined);
  await click(buttonByText(container, "Start over"));
  assert.match(textOf(container), /Step 1 of 3/);
  assert.equal(covered(container), true);
  for (const secret of [/Reactants/, /Leaving group/, /Markovnikov/]) assert.doesNotMatch(everything(container), secret);
  unmount();
});

test("zurück auf Step by step: wie vorher, Bezeichnungen wieder da", async () => {
  const { container, unmount } = mount();
  await click(buttonByText(container, "Practice"));
  await click(buttonByText(container, "Step by step"));
  assert.equal(drawing(container).hasAttribute("data-arrows"), false);
  assert.match(textOf(container), /Step 1 \/ 3/);
  assert.match(textOf(container), /Reactants/);
  unmount();
});

test("Hinweis-Knopf und Text für Claude im Lernmodus; aufgedeckt wieder Erklären", async () => {
  const { container, log, unmount } = mount();
  await click(buttonByText(container, "Practice"));
  await click(buttonByText(container, "Show step"));
  await click(buttonByText(container, "Next step"));
  const row = () => container.querySelector("[data-testid='continue-row']");
  const labels = [...row().querySelectorAll("button")].map((b) => b.textContent.trim());
  assert.deepEqual(labels, ["Give me a hint for this step"]);
  await click(buttonByText(row(), "Give me a hint for this step"));
  const msg = log.filter(([k]) => k === "message").at(-1)[1];
  assert.match(msg, /step 2 of 3/);
  assert.doesNotMatch(msg, /Leaving group/);
  const ctx = log.filter(([k]) => k === "context").at(-1)[1];
  assert.match(ctx, /Practice mode/);
  assert.match(ctx, /Do not reveal/);
  assert.doesNotMatch(ctx, /Markovnikov/);
  await click(buttonByText(container, "Show arrows"));
  assert.ok(buttonByText(row(), "Explain this step"));
  // Aus dem Lernmodus: wieder der gewohnte Text
  await click(buttonByText(container, "Step by step"));
  await click(buttonByText(row(), "Explain this step"));
  const after = log.filter(([k]) => k === "context").at(-1)[1];
  assert.doesNotMatch(after, /Practice/);
  assert.match(after, /Showing: step/);
  unmount();
});

test("Hinweis-Knopf nur mit Host-Fähigkeit „message“", async () => {
  const { container, unmount } = mount({ caps: { updateModelContext: { text: {} } } });
  await click(buttonByText(container, "Practice"));
  assert.equal(container.querySelector("[data-testid='continue-row']"), null);
  unmount();
});

test("konzertierte Familie: View statt Step", async () => {
  const { container, unmount } = mount({ data: { ...DATA, reaction_type: "sn2" } });
  await click(buttonByText(container, "Practice"));
  assert.match(textOf(container), /View 1 of 3/);
  assert.ok(buttonByText(container, "Show view"));
  unmount();
});

test("CSS blendet genau die Pfeile aus: path.arrow und die Spitze direkt dahinter, nicht die Teilbindungen", () => {
  const css = readFileSync(new URL("../styles/b-graphics.css", import.meta.url), "utf8");
  const rule = /([^{}]+)\{\s*display:\s*none;?\s*\}/g;
  const selectors = [...css.matchAll(rule)].map((m) => m[1]).filter((s) => s.includes('data-arrows="covered"')).join(",");
  assert.match(selectors, /\.mech-step-svg\[data-arrows="covered"\] \.mechanism-overlay > path\.arrow\s*(,|$)/);
  assert.match(selectors, /path\.arrow \+ polygon/);
  assert.match(selectors, /path\.arrow \+ line:not\(\[stroke-dasharray\]\)/);
});

// Befund am Host-Bild (11.12.2026): die Hinweise des Mechanismus (payload notes) verrieten unter der Frage
// die Lösung („Markovnikov orientation: H adds to …“). Im Lernmodus erst nach dem letzten Schritt.
test("Hinweise (notes) sind verdeckt, bis der letzte Schritt aufgedeckt ist", async () => {
  const note = "Markovnikov orientation: H adds to the C=C carbon with more hydrogens.";
  const { container, unmount } = mount({ data: { ...DATA, notes: [note] } });
  assert.match(textOf(container), /Markovnikov orientation: H adds/, "Übersicht zeigt den Hinweis wie bisher");
  await click(buttonByText(container, "Practice"));
  const leak = () => /H adds to the C=C carbon/.test(everything(container));
  assert.equal(leak(), false, "Hinweis vor dem Aufdecken sichtbar");
  await click(buttonByText(container, "Show step"));
  await click(buttonByText(container, "Next step"));
  await click(buttonByText(container, "Show arrows"));
  await click(buttonByText(container, "Next step"));
  assert.equal(leak(), false, "Hinweis vor dem letzten Schritt sichtbar");
  await click(buttonByText(container, "Show arrows"));
  assert.equal(leak(), true, "Hinweis fehlt nach dem letzten Schritt");
  await click(buttonByText(container, "Start over"));
  assert.equal(leak(), false, "Start over verdeckt den Hinweis nicht wieder");
  unmount();
});
