// Rechen-Panel (W26): Ergebnis, Warnungen, Schritte und Banden als Knöpfe, Satz mit Zahlen, Kontext vor Nachricht.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { afterEach, test } from "node:test";
import React, { act } from "react";

import CalculationView from "../CalculationView";
import { AppContext } from "../AppContext";
import { ModelContextProvider } from "../ModelContext";
import { buttonByText, click, render, textOf } from "./harness.mjs";

const R = JSON.parse(readFileSync(new URL("./calculations.json", import.meta.url)));
const data = (key) => R[key].structuredContent;
const CAPS = { message: { text: {} }, updateModelContext: { text: {} } };
const open = new Set();
afterEach(() => { for (const unmount of [...open]) unmount(); open.clear(); });

function mount(payload, caps = CAPS) {
  const log = [];
  const app = {
    getHostCapabilities: () => caps,
    updateModelContext: async (p) => (log.push(["context", p.content[0].text]), {}),
    sendMessage: async (p) => (log.push(["message", p.content[0].text]), {}),
  };
  const tree = (d) => React.createElement(AppContext.Provider, { value: app },
    React.createElement(ModelContextProvider, { app, delay: 5000 }, React.createElement(CalculationView, { data: d })));
  const view = render(tree(payload));
  open.add(view.unmount);
  const $ = (s) => view.container.querySelector(s);
  return { $, $$: (s) => [...view.container.querySelectorAll(s)], log, container: view.container, show: (d) => view.rerender(tree(d)),
    step: (text) => [...view.container.querySelectorAll(".calc-step")].find((b) => textOf(b).includes(text)) };
}
const escape = () => act(async () => { document.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true })); });

test("Jeder Schritt mit Formel, Zahlen und Ergebnis steht im Panel", () => {
  const d = data("buffer"), v = mount(d), text = textOf(v.container);
  for (const s of d.steps) for (const part of [s.formula, s.substituted, s.display]) if (part) assert.ok(text.includes(part), part);
  assert.equal(v.$("h2, .panel-title").textContent, d.name);
});

test("Ein reiner Formelschritt zeigt und meldet kein undefined", async () => {
  for (const key of ["mixture", "ttest"]) {
    const d = data(key), v = mount(d), s = d.steps.find((x) => !x.display);
    await click(v.step(s.formula));
    assert.doesNotMatch(textOf(v.container), /undefined|: Clear/);
    assert.ok(textOf(v.$(".calc-step[aria-pressed=true]")).includes(s.title || s.symbol));
    v.$$("button").filter((b) => /Explain this step/.test(textOf(b))).forEach((b) => b.click());
    await act(async () => { await new Promise((r) => setTimeout(r, 20)); });
    assert.ok(v.log.length > 0);
    for (const [, text] of v.log) assert.doesNotMatch(text, /undefined/);
  }
});

test("Warnungen stehen vor dem Rechenweg und vollständig", () => {
  const d = data("buffer"), v = mount(d);
  const warn = v.$(".calc-warnings");
  assert.ok(d.notes.some((n) => n.warn));
  for (const n of d.notes) assert.ok(textOf(v.container).includes(n.text.replace(/\s+/g, " ")), n.text);
  assert.ok(warn.compareDocumentPosition(v.$(".calc-step")) & Node.DOCUMENT_POSITION_FOLLOWING);
});

test("Schritt wählen: Kontext vor Nachricht, beide mit Formel und Zahlen; noch ein Klick und Escape lösen", async () => {
  const d = data("buffer"), s = d.steps.find((x) => x.title === "Henderson-Hasselbalch"), v = mount(d);
  await click(v.step(s.title));
  assert.equal(v.step(s.title).getAttribute("aria-pressed"), "true");
  assert.match(textOf(v.$(".selection-text")), /Henderson-Hasselbalch: pH = /);
  v.log.length = 0;
  await click(buttonByText(v.container, "Explain this step"));
  assert.deepEqual(v.log.map(([k]) => k).slice(-2), ["context", "message"]);
  for (const [, t] of v.log.slice(-2)) assert.ok(t.includes(s.substituted) && t.includes(s.display), t);
  await escape();
  assert.equal(v.$$('[aria-pressed="true"]').length, 0);
  await click(v.step(s.title)); await click(v.step(s.title));
  assert.equal(v.$$('[aria-pressed="true"]').length, 0);
});

test("Schritte und Banden sind echte Knöpfe mit Namen", () => {
  for (const key of ["buffer", "content", "bands"]) {
    const v = mount(data(key));
    for (const el of v.$$("[data-select]")) assert.ok(el.tagName === "BUTTON" && textOf(el), key);
  }
});

test("Acht Messungen: fünf stehen da, jede mit Warnung auch, der Rest auf Wunsch", async () => {
  const d = data("content"), v = mount(d);
  const one = d.steps.filter((s) => /^Measurement/.test(s.title));
  assert.equal(one.length, 8);
  const seen = () => v.$$(".calc-step").filter((b) => /^Measurement/.test(textOf(b))).length;
  assert.ok(seen() >= 5 && seen() < 8);
  await click(buttonByText(v.container, "Show all 8"));
  assert.equal(seen(), 8);
  assert.match(textOf(v.$(".calc-warnings")), /flagged/);
});

test("Bande: Klick auf die Zeile wählt, Knopf trägt den Zustand, Satz nennt die Bande", async () => {
  const v = mount(data("bands"));
  const row = v.$$("tbody tr").find((r) => textOf(r).startsWith("1750"));
  await click(row.querySelectorAll("td")[1]);
  assert.equal(row.querySelector("button").getAttribute("aria-pressed"), "true");
  await click(buttonByText(v.container, "Explain this band"));
  assert.match(v.log.at(-1)[1], /1750–1735/);
  // Der Knopf in der Zeile löst nicht zweimal aus
  await click(row.querySelector("button"));
  assert.equal(row.querySelector("button").getAttribute("aria-pressed"), "false");
});

test("Ein fremder Name bleibt Text", () => {
  const v = mount(data("hostile"));
  assert.equal(v.$("img"), null);
  assert.ok(textOf(v.container).includes("<img src=x onerror=alert(1)>"));
});

test("Ein neues Ergebnis beginnt ohne Auswahl", async () => {
  const v = mount(data("buffer"));
  await click(v.$(".calc-step"));
  v.show(data("content"));
  assert.equal(v.$$('[aria-pressed="true"]').length, 0);
});

test("Ohne Nachrichtenkanal kein Frageknopf, ohne Schritte keine Auswahlzeile", () => {
  assert.equal(mount(data("buffer"), {}).$("[data-testid='continue-row']"), null);
  const v = mount({ type: "calculation", name: "Empty", text: "# Empty" });
  assert.equal(v.$(".selection-status"), null);
  assert.ok(textOf(v.container).includes("Empty"));
});
