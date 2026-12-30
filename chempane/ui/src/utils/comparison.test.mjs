// W25: Unterschiede im Strukturvergleich. Ein Punkt hat zwei Orte, gezeichnet wird im doppelten Maßstab.
import assert from "node:assert/strict";
import { test } from "node:test";
import { plotFollowUps } from "./followUps.js";
import { differences, parsePoints, pointAt, pointsStatus } from "./plotPoints.js";

const ONE = { id: "diff1", kind: "difference", label: "OH → OCOCH₃", text: "on an aromatic carbon", at: [892.8, 216.7], also: [375.1, 243.6] };
const TWO = { id: "diff2", kind: "difference", label: "difference 2", text: "marked: 2 atoms left, nothing right", at: [100, 50] };
const svg = (more = {}, points = [ONE, TWO]) => `<svg><desc id="chempane-points">${JSON.stringify({ v: 1, plot: "comparison", between: ["salicylic acid", "aspirin"], scale: 2, points, ...more })}</desc></svg>`;

test("liest Namen, Maßstab und zweiten Ort; Unbrauchbares ergibt keine Punkte", () => {
  const block = parsePoints(svg());
  assert.deepEqual([block.between, block.scale, block.points[0].also], [["salicylic acid", "aspirin"], 2, [375.1, 243.6]]);
  assert.equal(parsePoints(svg({}, [{ ...ONE, also: [1, null] }])), null);
  assert.equal(parsePoints(svg({}, [{ ...ONE, also: "x" }])), null);
  const plain = parsePoints(svg({ between: undefined, scale: undefined }));
  assert.deepEqual([plain.between, plain.scale], [null, 1], "Diagramme aus W23 bleiben, wie sie sind");
  assert.equal(parsePoints(svg({ scale: -1 })).scale, 1);
  assert.equal(parsePoints(svg({ between: ["nur einer"] })).between, null);
});

test("ein Klick in eine der beiden Zeichnungen trifft denselben Unterschied", () => {
  const block = parsePoints(svg());
  assert.equal(pointAt(block, { x: 890, y: 220 }, 20).id, "diff1");
  assert.equal(pointAt(block, { x: 380, y: 240 }, 20).id, "diff1");
  assert.equal(pointAt(block, { x: 101, y: 51 }, 20).id, "diff2");
  assert.equal(pointAt(block, { x: 600, y: 400 }, 20), null);
});

test("zwei Unterschiede: beide Namen, keine Differenz", () => {
  const block = parsePoints(svg());
  assert.deepEqual(differences(block, block.points), []);
  assert.equal(pointsStatus(block, block.points), "OH → OCOCH₃; difference 2");
  assert.equal(pointsStatus(block, [block.points[0]]), "OH → OCOCH₃ · on an aromatic carbon");
  assert.match(pointsStatus(block, [...block.points, ONE]), /^3 differences selected/);
});

test("der Satz nennt beide Moleküle, die Seite und den Unterschied; die allgemeine Frage bleibt", () => {
  const block = parsePoints(svg()), data = { name: "My title", subtitle: "Structure comparison — …" };
  const [first, second] = plotFollowUps(data, { block, chosen: [block.points[0]], note: "" });
  assert.equal(first.label, "Explain this difference");
  assert.match(first.text, /between salicylic acid \(left\) and aspirin \(right\): OH → OCOCH₃ \(on an aromatic carbon\)\./);
  assert.equal(second.label, "Explain the differences");
  const [both] = plotFollowUps(data, { block, chosen: block.points, note: "check" });
  assert.equal(both.label, "Explain these differences");
  assert.match(both.text, /OH → OCOCH₃ .* and difference 2 \(marked: 2 atoms left, nothing right\)\. I labelled them "check"\./);
  assert.doesNotMatch(both.text, /Δ|undefined|null/);
});
