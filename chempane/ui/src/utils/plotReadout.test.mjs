// Wertanzeige unter dem Zeiger: die Rechnung ohne Browser-Layout.
import assert from "node:assert/strict";
import { test } from "node:test";

import { dataX, formatValue, readoutText, splitLabel, valueAt, viewPoint } from "./plotReadout.js";

const LINEAR = {
  box: [50, 30, 710, 420],
  x: { lim: [0, 37.5], log: false, label: "Titrant volume [mL]" },
  y: { lim: [0, 14], log: false, label: "pH" },
  series: [{ name: "", color: "#1a1a1a", x: [0, 12.5, 25, 37.5], y: [2.88, 4.76, 8.73, 12.3] }],
};

test("Zeiger → x-Wert: Ränder der Achsenfläche, außerhalb null", () => {
  assert.equal(dataX(LINEAR, 50), 0);
  assert.equal(dataX(LINEAR, 710), 37.5);
  assert.equal(dataX(LINEAR, 380), 18.75);
  assert.equal(dataX(LINEAR, 49.9), null);
  assert.equal(dataX(LINEAR, 711), null);
});

test("y-Wert zwischen zwei Stützpunkten, null außerhalb der Kurve", () => {
  const [kurve] = LINEAR.series;
  assert.equal(valueAt(kurve, 12.5, LINEAR), 4.76);
  assert.ok(Math.abs(valueAt(kurve, 6.25, LINEAR) - 3.82) < 1e-9);
  assert.equal(valueAt(kurve, 40, LINEAR), null);
});

test("Datenpunkt → SVG: y wächst nach unten", () => {
  assert.deepEqual(viewPoint(LINEAR, 0, 0), { x: 50, y: 420 });
  assert.deepEqual(viewPoint(LINEAR, 37.5, 14), { x: 710, y: 30 });
});

test("IR: die Achse fällt nach rechts, die Stützpunkte auch", () => {
  const ir = {
    box: [50, 30, 710, 420],
    x: { lim: [4000, 400], log: false, label: "Wavenumber [cm⁻¹]" },
    y: { lim: [-2, 112], log: false, label: "Transmission [%]" },
    series: [{ name: "", color: "#1a1a1a", x: [4000, 1800, 1750, 1700, 400], y: [100, 98, 10, 98, 100] }],
  };
  assert.equal(dataX(ir, 50), 4000);
  assert.equal(dataX(ir, 710), 400);
  assert.equal(valueAt(ir.series[0], 1750, ir), 10);
  assert.equal(readoutText(ir, 1750), "1750 cm⁻¹ · Transmission 10 %");
});

test("Log-Achse: die Mitte der Fläche ist das geometrische Mittel", () => {
  const dosis = {
    box: [0, 0, 100, 100],
    x: { lim: [0.01, 100], log: true, label: "Agonist concentration [nM] (log scale)" },
    y: { lim: [0, 103], log: false, label: "Response [% of Emax]" },
    series: [{ name: "agonist", color: "#0072b2", x: [0.01, 1, 100], y: [0.1, 50, 99.9] }],
  };
  assert.ok(Math.abs(dataX(dosis, 50) - 1) < 1e-9);
  // Zwischen 1 und 100 liegt 10 auf der Log-Achse in der Mitte: (50 + 99.9) / 2.
  assert.ok(Math.abs(valueAt(dosis.series[0], 10, dosis) - 74.95) < 1e-9);
  assert.equal(readoutText(dosis, 1), "1 nM · agonist: 50 % of Emax");
});

test("Zahlen: drei gültige Stellen, kein Exponent im lesbaren Bereich", () => {
  assert.equal(formatValue(12.4567), "12.5");
  assert.equal(formatValue(0.003214), "0.00321");
  assert.equal(formatValue(1250.4), "1250");
  assert.equal(formatValue(7), "7");
  assert.equal(formatValue(0), "0");
  assert.equal(formatValue(2.5e-7), "2.50e-7");
});

test("Achsentitel → Name und Einheit", () => {
  assert.deepEqual(splitLabel("Titrant volume [mL]"), { name: "Titrant volume", unit: "mL" });
  assert.deepEqual(splitLabel("pH"), { name: "pH", unit: "" });
  assert.deepEqual(splitLabel("Agonist concentration [nM] (log scale)"), { name: "Agonist concentration", unit: "nM" });
});

test("Wertezeile: x mit Einheit, unbenannte Kurve nach der y-Achse, benannte nach ihrem Namen", () => {
  assert.equal(readoutText(LINEAR, 12.5), "12.5 mL · pH 4.76");
  const spezies = {
    box: [0, 0, 1, 1], x: { lim: [0, 14], log: false, label: "pH" }, y: { lim: [0, 1.12], log: false, label: "Species fraction α" },
    series: [{ name: "HA", color: "#1a1a1a", x: [0, 14], y: [1, 0] }, { name: "A⁻", color: "#0072b2", x: [0, 14], y: [0, 1] }],
  };
  assert.equal(readoutText(spezies, 7), "pH 7.00 · HA: 0.5 · A⁻: 0.5");
});

test("Kurz vor dem Äquivalenzpunkt steht beim pH das richtige Volumen", () => {
  const jump = { ...LINEAR, series: [{ name: "", x: [24.99, 25, 25.01], y: [8.13, 8.73, 9.33] }] };
  assert.equal(readoutText(jump, 24.999), "25 mL · pH 8.73");
  assert.equal(readoutText(jump, 24.994), "24.99 mL · pH 8.13");
  assert.equal(readoutText(LINEAR, 37.5), "37.5 mL · pH 12.30");
});

test("Subpixel-Versatz am Pufferpunkt bleibt unsichtbar", () => {
  assert.equal(readoutText(LINEAR, 12.4999), "12.5 mL · pH 4.76");
});

test("Am Bolussprung zählt die neue Gabe, auch am Kurvenende", () => {
  const curve = { x: [0, 8, 8, 16, 16], y: [10, 4.49, 14.49, 6.51, 16.51] };
  assert.equal(valueAt(curve, 8), 14.49);
  assert.equal(valueAt(curve, 16), 16.51);
  assert.ok(Math.abs(valueAt(curve, 8 - 1e-8) - 4.49) < 1e-7);
});

test("Kleine Volumina haben mindestens 100 Schritte", () => {
  const end = 0.0015;
  const data = { ...LINEAR, x: { ...LINEAR.x, lim: [0, end] },
    series: [{ x: [0, end], y: [3.91, 10.7] }] };
  const rows = Array.from({ length: 615 }, (_, i) => readoutText(data, end * i / 614));
  assert.ok(new Set(rows).size >= 101);
  assert.equal(rows.at(-1), "0.0015 mL · pH 10.70");
});

test("Dezimalraster endet am letzten vollständigen Schritt", () => {
  for (const [end, step, last] of [
    [0.3, 0.002, 0.3], [0.15000000000000002, 0.001, 0.15],
    [0.5, 0.005, 0.5], [0.99, 0.005, 0.99], [0.729, 0.005, 0.725],
    [1, 0.01, 1],
  ]) {
    const data = { ...LINEAR, x: { ...LINEAR.x, lim: [0, end] },
      series: [{ x: [0, end], y: [3, 11] }] };
    assert.equal(readoutText(data, step * 0.8).split(" ")[0], String(step));
    assert.equal(readoutText(data, end).split(" ")[0], String(last));
  }
});

test("Die SVG-Position der Gabe fällt beim Rückrechnen nicht vor den Sprung", () => {
  const curve = { x: [0, 40, 40, 48], y: [10, 8, 18, 8] };
  const pk = { box: [59.44, 51.24, 708.12, 420.88], x: { lim: [0, 48] },
    y: { lim: [0, 20] }, series: [curve] };
  const vx = viewPoint(pk, 40, 18).x;
  assert.equal(valueAt(curve, dataX(pk, vx), pk), 18);
  assert.ok(valueAt(curve, dataX(pk, vx - 1e-8), pk) < 9);
});
