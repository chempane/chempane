// Auswahl im Bild: Namen und Hilfslinien liegen nicht auf dem, was schon gezeichnet ist (Live-Probe 29.12.2026).
import assert from "node:assert/strict";
import { test } from "node:test";
import { JSDOM } from "jsdom";

import { drawPoints } from "../utils/plotPoints.js";
import { drawRings } from "../utils/tlcSpots.js";

const svgOf = (body, box = "0 0 720 468") =>
  new JSDOM(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="${box}">${body}</svg>`, { contentType: "image/svg+xml" }).window.document.documentElement;
const num = (el, name) => Number(el.getAttribute(name));

test("Name an einer steigenden Kurve liegt nicht auf ihr", () => {
  const curve = Array.from({ length: 101 }, (_, i) => [100 + 3 * i, 300 - 2 * i]);
  const svg = svgOf(`<g><path d="M ${curve.map((p) => p.map((v) => v.toFixed(2)).join(" ")).join(" L ")}" style="fill: none; stroke: #1a1a1a"/></g>`);
  const block = { schematic: false, scale: 1, delta: [{ of: "y", symbol: "ΔE", sig: 4 }], y: { unit: "kJ/mol" }, x: { unit: "" }, points: [] };
  const chosen = [{ id: "p1", label: "Reactants", text: "0 kJ/mol", at: [100, 300], y: 0 }, { id: "p2", label: "TS1", text: "85 kJ/mol", at: [250, 200], y: 85 }];
  drawPoints(svg, block, { chosen });
  const label = svg.querySelector('[data-point-label="p2"]');
  const x0 = num(label, "x") - ({ end: 1, middle: 0.5 }[label.getAttribute("text-anchor")] || 0) * 20, y = num(label, "y");
  const hit = curve.filter(([cx, cy]) => cx > x0 && cx < x0 + 20 && cy > y - 10 && cy < y + 3);
  assert.deepEqual(hit, [], `TS1 bei ${x0}, ${y}`);
});

test("DC: Die Hilfslinie beginnt hinter dem Rf-Wert neben dem Fleck", () => {
  const svg = svgOf('<text style="font-size: 8px; text-anchor: start" x="179.5" y="257.66">0.45</text>', "0 0 380 480");
  drawRings(svg, [{ cx: 144, cy: 255, rx: 32, ry: 8 }, { cx: 285, cy: 115, rx: 32, ry: 8 }], { picked: [0, 1], color: "#a2308e", delta: "ΔRf 0.47" });
  const [left, right] = [...svg.querySelectorAll('line[stroke-dasharray]')];
  assert.ok(num(left, "x1") >= 179.5 + 18, `beginnt bei ${num(left, "x1")}`);
  assert.ok(num(left, "x1") < num(left, "x2"), "läuft nach rechts zur Maßlinie");
  assert.equal(num(right, "x1"), 285 - 32 - 3, "der rechte Fleck hat links keinen Wert");
});

test("DC: ΔRf in derselben Bahn läuft an der Maßlinie entlang und bleibt auf der Platte", () => {
  // Maße der Platte mit einer Bahn: Rand bei 75,4, Achse bei 53
  const svg = svgOf("", "0 0 259.2 468");
  drawRings(svg, [{ cx: 150, cy: 104, rx: 33, ry: 7 }, { cx: 150, cy: 318, rx: 33, ry: 7 }], { picked: [0, 1], color: "#a2308e", delta: "ΔRf 0.76" });
  const text = svg.querySelector("text"), x = num(text, "x"), y = num(text, "y");
  assert.equal(text.getAttribute("transform"), `rotate(-90 ${x} ${y})`);
  assert.equal(text.getAttribute("text-anchor"), "middle");
  assert.equal(y, 211, "mittig zwischen den Flecken");
  assert.ok(x - 11 > 75.4 && x < 105, `Schrift von ${x - 11} bis ${x}`);
});

test("Massenspektrum: Δm/z zweier enger Peaks steht daneben, nicht auf den Strichen", () => {
  const svg = svgOf("");
  const block = { schematic: false, scale: 1, delta: [{ of: "x", symbol: "Δm/z" }], x: { unit: "" }, y: { unit: "%" }, points: [] };
  const chosen = [{ id: "peak4", label: "M", text: "m/z 156", at: [641.39, 187.89], x: 156 }, { id: "peak5", label: "M+2", text: "m/z 158", at: [648.89, 198.33], x: 158 }];
  drawPoints(svg, block, { chosen });
  const text = svg.querySelector("[data-point-delta]"), x = num(text, "x"), w = 6.6 * text.textContent.length;
  assert.equal(text.textContent, "Δm/z 2");
  const x0 = x - ({ end: 1, middle: 0.5 }[text.getAttribute("text-anchor")] || 0) * w;
  assert.ok(x0 > 648.89 + 7 || x0 + w < 641.39 - 7, `Schrift von ${x0} bis ${x0 + w}`);
});

test("Weit auseinanderliegende Punkte behalten die Differenz mittig an der Maßlinie", () => {
  const svg = svgOf("");
  const block = { schematic: false, scale: 1, delta: [{ of: "x", symbol: "Δm/z" }], x: { unit: "" }, y: { unit: "%" }, points: [] };
  drawPoints(svg, block, { chosen: [{ id: "a", label: "A", text: "m/z 77", at: [345, 73], x: 77 }, { id: "b", label: "B", text: "m/z 156", at: [641, 188], x: 156 }] });
  const text = svg.querySelector("[data-point-delta]");
  assert.equal(text.getAttribute("text-anchor"), "middle");
  assert.equal(num(text, "x"), 493);
});

test("Enge Peaks am rechten Rand: Δm/z weicht nach links aus", () => {
  const svg = svgOf("");
  const block = { schematic: false, scale: 1, delta: [{ of: "x", symbol: "Δm/z" }], x: { unit: "" }, y: { unit: "%" }, points: [] };
  drawPoints(svg, block, { chosen: [{ id: "a", label: "M", text: "m/z 156", at: [698, 188], x: 156 }, { id: "b", label: "M+2", text: "m/z 158", at: [705, 198], x: 158 }] });
  const text = svg.querySelector("[data-point-delta]");
  assert.equal(text.getAttribute("text-anchor"), "end");
  assert.ok(num(text, "x") < 698 - 7);
});

test("DC: Eine lange eigene Beschriftung bleibt im Bild, auch bei Flecken an der Front", () => {
  const svg = svgOf("", "0 0 259.2 468"), note = "unknown yellow compound from fraction 12";
  for (const [y1, y2] of [[90, 104], [340, 352]]) {
    drawRings(svg, [{ cx: 150, cy: y1, rx: 33, ry: 7 }, { cx: 150, cy: y2, rx: 33, ry: 7 }], { picked: [0, 1], color: "#a2308e", delta: "ΔRf 0.05", note });
    const text = svg.querySelector("text"), half = text.textContent.length * 6.6 / 2, y = num(text, "y");
    assert.ok(y - half >= 0 && y + half <= 468, `von ${y - half} bis ${y + half}`);
    assert.equal(text.getAttribute("transform"), `rotate(-90 ${num(text, "x")} ${y})`);
  }
});
