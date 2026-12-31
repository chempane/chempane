// Rechen-Panel (W26): Satzbausteine, Fragen und das Lesen des Ergebnisses, an echten Antworten des Servers.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { bands, equation, label, quote } from "./calculation.js";
import { calculationFollowUps } from "./followUps.js";
import { extractToolData } from "./toolData.js";

const R = JSON.parse(readFileSync(new URL("../__tests__/calculations.json", import.meta.url)));
const buffer = R.buffer.structuredContent, ir = R.bands.structuredContent;

test("Beschriftung und Gleichung: das Zeichen steht genau einmal", () => {
  assert.equal(label({ symbol: "c" }), "c");
  assert.equal(equation({ symbol: "c", display: "0.1 mol/L" }), "0.1 mol/L");
  assert.equal(equation({ title: "Exact", symbol: "pH", display: "6.46" }), "pH = 6.46");
  assert.equal(equation({ title: "PASS", display: "4.2" }), "4.2");
  assert.equal(label({}), "Result");
});

test("Ein Schritt ohne Ergebnis nennt nur seine Formel, nie undefined", () => {
  const bare = ["mixture", "ttest"].flatMap((k) => R[k].structuredContent.steps.filter((s) => !s.display).map((s) => [R[k].structuredContent, s]));
  assert.equal(bare.length, 2);
  for (const [data, s] of bare) {
    assert.equal(equation(s), "");
    assert.ok(quote(s).endsWith(")"), quote(s));
    for (const a of calculationFollowUps(data, s)) assert.doesNotMatch(a.text, /undefined|: \./);
  }
});

test("Der Satz zum Schritt nennt Formel, eingesetzte Zahlen und Ergebnis", () => {
  const step = buffer.steps.find((s) => s.title === "Henderson-Hasselbalch");
  const [ask, change] = calculationFollowUps(buffer, step);
  for (const part of [buffer.name, step.formula, step.substituted, step.display]) assert.ok(ask.text.includes(part), part);
  assert.equal(change.label, "What if a value doubles?");
  // Ohne eingesetzte Zahlen gibt es nichts zu verdoppeln
  assert.deepEqual(calculationFollowUps(buffer, { id: "s9", title: "Outlier", display: "none" }).map((a) => a.id), ["step"]);
});

test("Ohne Auswahl fragt der Knopf nach dem Ergebnis, ohne Namen gibt es keinen", () => {
  assert.match(calculationFollowUps(buffer)[0].text, /Buffer pH.*assumptions/);
  assert.deepEqual(calculationFollowUps({}), []);
});

test("Eine Bande trägt Bereich, Schwingung und Gruppe in den Satz", () => {
  const rows = bands(ir.tables), hit = rows.find((b) => b.short.startsWith("1750"));
  assert.equal(rows.length, ir.tables[0].rows.length);
  assert.equal(hit.id, `row${ir.tables[0].rows.findIndex((r) => r[0].startsWith("1750"))}`);
  assert.match(calculationFollowUps(ir, hit)[0].text, /1750–1735.*C=O.*Which vibration/);
  assert.equal(quote(hit), hit.status);
  assert.deepEqual(bands([{ columns: ["a"], rows: [["1"]] }]), []);
});

test("Alle drei Wege führen zu denselben Daten", () => {
  const { text, ...rest } = buffer;
  assert.deepEqual(extractToolData(R.buffer), buffer);
  assert.deepEqual(extractToolData({ content: R.buffer.content }), rest);
  // Ein Host fügt die Textblöcke zusammen
  const joined = R.buffer.content.map((b) => b.text).join("\n");
  assert.deepEqual(extractToolData({ content: [{ type: "text", text: joined }] }), rest);
  assert.ok(text.startsWith("# Buffer pH"));
});

test("Der Text allein ergibt kein Panel und keinen Absturz", () => {
  assert.equal(extractToolData({ content: [R.buffer.content[0]] }), null);
});

test("Fremdtext, der wie der Datenanfang aussieht, führt nicht in die Irre", () => {
  const joined = `# Weigh-in: {"type":"calculation"\n\n${R.hostile.content[1].text}`;
  assert.equal(extractToolData({ content: [{ type: "text", text: joined }] }).name, R.hostile.structuredContent.name);
});
