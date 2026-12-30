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
  const block = { schematic: false, delta: [{ of: "y", symbol: "ΔE", sig: 4 }], y: { unit: "kJ/mol" }, x: { unit: "" }, points: [] };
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
