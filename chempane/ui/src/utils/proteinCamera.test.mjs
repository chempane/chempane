// Kamera und Restnummern der Proteinansicht (W21), ohne DOM
import assert from "node:assert/strict";
import { test } from "node:test";
import { AXES, IDENTITY, about, angles, apply, between, times } from "../protein/camera.js";
import { layout } from "../protein/proteinData.js";
import { chainIds, elements, select, shownSpans, spanText } from "../protein/residues.js";
import { buildMesh } from "../protein/ribbonGeometry.js";
import { labelColor, placeLabel } from "../protein/viewTools.js";
import { proteinContext } from "./modelContext.js";

const near = (got, want, what) => got.forEach((v, i) => assert.ok(Math.abs(v - want[i]) < 1e-6, `${what}[${i}]: ${v} statt ${want[i]}`));
const rad = (d) => (d * Math.PI) / 180;

test("Drehsinn wie in der Werkzeugbeschreibung: y nach rechts, x nach unten, z gegen den Uhrzeiger", () => {
  near(apply(about(AXES.y, rad(90)), [0, 0, 1]), [1, 0, 0], "y");
  near(apply(about(AXES.x, rad(90)), [0, 0, 1]), [0, -1, 0], "x");
  near(apply(about(AXES.z, rad(90)), [1, 0, 0]), [0, 1, 0], "z");
});

test("Zwischenlagen: Hälfte des Wegs, auch bei genau 180° um jede Achse, Ende exakt", () => {
  for (const axis of Object.values(AXES)) {
    for (const d of [40, 180]) {
      const end = times(about(axis, rad(d)), about(AXES.x, rad(25)));
      const start = about(AXES.x, rad(25));
      const half = between(start, end, 0.5);
      assert.equal(between(start, end, 1), end);
      near(between(start, end, 1 - 1e-9), end, "kurz vor dem Ende");
      const travelled = times(half, [start[0], start[3], start[6], start[1], start[4], start[7], start[2], start[5], start[8]]);
      const angle = Math.acos((travelled[0] + travelled[4] + travelled[8] - 1) / 2);
      assert.ok(Math.abs(angle - rad(d / 2)) < 1e-6, `${axis} ${d}: ${angle}`);
    }
  }
  assert.equal(between(IDENTITY, IDENTITY, 0.5), IDENTITY);
  // Ohne Rundungsreste ist der schiefe Anteil genau null: die Achse kommt aus d + 1
  const half = between(IDENTITY, [-1, 0, 0, 0, 1, 0, 0, 0, -1], 0.5);
  near(half.map(Math.abs), [0, 0, 1, 0, 1, 0, 1, 0, 0], "exakte halbe Drehung um y");
});

test("Blickwinkel lassen sich in dieselbe Drehung zurückrechnen", () => {
  for (const [yaw, pitch, roll] of [[0, 0, 0], [30, -20, 10], [180, 0, 0], [-120, 65, 170]]) {
    const m = times(about(AXES.z, rad(roll)), times(about(AXES.x, rad(pitch)), about(AXES.y, rad(yaw))));
    const got = angles(m);
    near(times(about(AXES.z, rad(got.roll)), times(about(AXES.x, rad(got.pitch)), about(AXES.y, rad(got.yaw)))), m, `${yaw}/${pitch}/${roll}`);
  }
  assert.deepEqual(angles(about(AXES.x, rad(90))), { yaw: 0, pitch: 90, roll: 0 });
});

const b64 = (Typed, values) => Buffer.from(new Typed(values).buffer).toString("base64");
const seg = (n, ss, r) => ({ ca: b64(Int16Array, Array.from({ length: n }, (_, i) => [38 * i, 0, 0]).flat()), ss, ...(r ? { r } : {}) });
const chain = (id, first, last, ...segments) => ({ id, label: `chain ${id}`, color: "#0072B2", first, last, segments });

test("Restnummern: Lücken, Einschub und negative Nummern treffen den richtigen Rest", () => {
  const segs = layout({ chains: [chain("A", "-2", "105", seg(5, "CCCCC", [[-2, 3], [10, 1], [10, 1]]), seg(6, "EEEECC", [[100, 6]]))] });
  assert.deepEqual(shownSpans(segs, "A"), [[-2, 0], [10, 10], [100, 105]]);
  assert.equal(spanText(shownSpans(segs, "A")), "-2 to 0, 10, 100–105");
  const got = select(segs, "A", [[10, 101]]);
  assert.deepEqual([...got.keys], ["A:4", "A:5", "A:15", "A:16"], "10 und 10A, dann hinter der Lücke 100 und 101");
  assert.deepEqual(got.shown, [[10, 10], [100, 101]]);
  assert.equal(got.missing, 89);
  assert.equal(select(segs, "A", [[100, 103], [102, 105], [100, 100]]).missing, 0, "überlappende Bereiche zählen einmal");
  assert.deepEqual(elements(segs, "A"), { H: [], E: [[100, 103]] });
});

test("ein einzelner Cα zwischen zwei Lücken wird nicht gezeichnet und deshalb weder gewählt noch gemeldet", () => {
  const segs = layout({ chains: [chain("A", "1", "20", seg(5, "CEEEC", [[1, 5]]), seg(1, "H", [[20, 1]])), chain("B", "7", "7", seg(1, "C", [[7, 1]]))] });
  const drawn = new Set(buildMesh(segs).owner.filter((_, i) => i % 2 === 0));
  assert.deepEqual([...drawn], [0], "der Zeichner überspringt beide Einzelreste");
  assert.deepEqual(select(segs, "A", [[20, 20]]).points, []);
  const got = select(segs, "A", [[4, 20]]);
  assert.deepEqual([...got.keys], ["A:4", "A:5"]);
  assert.equal(got.isolated, 1, "vorhanden, aber ohne Band");
  assert.equal(got.missing, 14, "6 bis 19 fehlen in der Struktur");
  assert.deepEqual(shownSpans(segs, "A"), [[1, 5]]);
  assert.deepEqual(chainIds(segs), ["A"], "von Kette B ist nichts zu sehen");
  const text = proteinContext({ name: "x" }, { segs });
  assert.match(text, /Chain A: residues 1–5; strands 2–4\./);
  assert.doesNotMatch(text, /Chain B/);
});

test("alte Antwort ohne Nummern: nur ein lückenloses Segment wird gezählt, sonst bleibt es unbekannt", () => {
  assert.deepEqual(shownSpans(layout({ chains: [chain("A", "4", "8", seg(5, "CCCCC"))] }), "A"), [[4, 8]]);
  assert.equal(shownSpans(layout({ chains: [chain("A", "4", "20", seg(5, "CCCCC"))] }), "A"), null);
  assert.equal(shownSpans(layout({ chains: [chain("A", "1", "10", seg(5, "CCCCC"), seg(5, "CCCCC"))] }), "A"), null);
  assert.deepEqual(layout({ chains: [chain("A", "1", "5", seg(5, "CCCCC"), seg(1, "C"))] }).map((s) => s.num), [null, null],
    "zwei Segmente bleiben unbekannt, auch wenn eines zufällig die Spanne füllt (Einschub)");
  assert.equal(shownSpans(layout({ chains: [chain("A", "1", "5", seg(5, "CCCCC", [[1, 4]]))] }), "A"), null, "Nummern passen nicht zur Restzahl");
});

test("Kontext nennt Stränge und Helices mit Nummern, die Hervorhebung und bleibt unter der Grenze", () => {
  const segs = layout({ chains: [chain("A", "50", "61", seg(12, "CEEEECHHHHHC", [[50, 12]]))] });
  const text = proteinContext({ name: "x", subtitle: "PDB 1ABC" }, { segs, colour: "secondary structure", style: "cartoon",
    highlight: { chain: "A", label: "sheet", shown: [[51, 54]] } });
  assert.match(text, /Chain A: residues 50–61; strands 51–54; helices 56–60\./);
  assert.match(text, /Highlighted: "sheet", chain A 51–54\./);
  const many = layout({ chains: Array.from({ length: 12 }, (_, c) => chain(String.fromCharCode(65 + c), "1", "900", seg(900, "CEEEECHHHH".repeat(90), [[1, 900]]))) });
  const long = proteinContext({ name: "big" }, { segs: many });
  assert.ok(long.length <= 3800 && long.includes("Chain L:"), `${long.length}`);
});

test("Beschriftung ist hell wie dunkel lesbar (Kontrast mindestens 4,5 : 1)", () => {
  const light = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)).reduce((s, v, i) => s + v * [0.2126, 0.7152, 0.0722][i], 0);
  for (const paper of ["#ffffff", "#fafaf8", "#222725", "#000000"]) {
    const [a, b] = [light(paper), light(labelColor(paper))].sort((x, y) => y - x);
    assert.ok((a + 0.05) / (b + 0.05) >= 4.5, `${paper}: ${((a + 0.05) / (b + 0.05)).toFixed(2)}`);
  }
});

test("Beschriftung bleibt in der Fläche und verschwindet, wenn der Abschnitt draußen liegt", () => {
  const flat = (p) => p;
  assert.deepEqual(placeLabel([[300, 200], [340, 260]], flat, 800, 500, 5).y, 188);
  assert.equal(placeLabel([[300, 5], [340, 100]], flat, 800, 500, 5).y, 124, "oben kein Platz: darunter");
  assert.ok(placeLabel([[2, 200]], flat, 800, 500, 20).x > 80, "links nicht abgeschnitten");
  assert.equal(placeLabel([[900, 200]], flat, 800, 500, 5), null);
  assert.equal(placeLabel([], flat, 800, 500, 5), null);
});
