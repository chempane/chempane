// Wertanzeige unter dem Zeiger: die Rechnung ohne Browser-Layout.
import assert from "node:assert/strict";
import { test } from "node:test";

import { dataX, formatValue, readoutPoint, readoutText, splitLabel, valueAt, viewPoint } from "./plotReadout.js";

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

const oralPK = {
  box: [50.08, 51.24, 701.64, 420.88],
  x: { lim: [0, 40], label: "Time [h]" }, y: { lim: [0, 10], label: "C [mg/L]" },
  series: [
    { name: "single", x: [0, 32, 40], y: [0, 0.127, 0] },
    { name: "oral", x: [0, 32, 40], y: [0, 5.03, 0] },
  ],
  doses: [[8, 3.40925, 3.40925], [16, 1.12486, 4.53412], [24, 0.37107, 4.90518], [32, 0.12241, 5.02759]],
};

test("Chat und Wertezeile unterscheiden Nachbarzeiten von exakten Gabezeiten", () => {
  for (const requestedX of [16, 16.002, 16.04, 15.96, 16.0000004, 15.9999996, 8.004, 24.001, 32.03]) {
    const point = readoutPoint(oralPK, { requestedX });
    assert.equal(point.x, requestedX);
    assert.equal(point.text.split(" · ")[0], `${requestedX} h`, `Chat ${requestedX}`);
    assert.equal(readoutText(oralPK, requestedX), point.text);
    if (requestedX === 16) assert.equal(point.text, "16 h · single: 1.12 mg/L · oral: 4.53 mg/L");
  }
});

test("Gabezeiten bleiben nach vielen Pfeiltasten von beiden Achsenrändern aus exakt", () => {
  const pk = oralPK;
  const [left, , right] = pk.box;
  const starts = { Home: left, Mitte: (left + right) / 2, End: right };
  const expected = new Map();
  for (const [t, single, total] of pk.doses) {
    const viewX = viewPoint(pk, t, 0).x + 2;
    starts[`Klick ${t} h`] = readoutPoint(pk, { viewX, cssScale: 1 }).guide;
    expected.set(`${t} h`, `${t} h · single: ${formatValue(single)} mg/L · oral: ${formatValue(total)} mg/L`);
  }
  for (const t of [9.575050647676355, 12.002, 19.96, 28.03]) {
    const viewX = viewPoint(pk, t, 0).x;
    const click = readoutPoint(pk, { viewX, cssScale: 1 });
    starts[`Klick ${formatValue(t)} h`] = click.guide;
  }
  for (const [name, start] of Object.entries(starts)) {
    for (const steps of [100, 10]) {
      for (const dir of [-1, 1]) {
        let pinned = start;
        for (let i = 1; i <= steps; i++) {
          const viewX = Math.max(left, Math.min(right, pinned + dir * (right - left) / steps));
          const point = readoutPoint(pk, { viewX });
          const head = point.text.split(" · ")[0];
          if (expected.has(head)) {
            const path = `${name}, ${i}× ${steps === 10 ? "Shift+" : ""}${dir < 0 ? "←" : "→"}`;
            assert.equal(point.text, expected.get(head), path);
            assert.equal(point.x, parseFloat(head), path);
          }
          pinned = point.guide;
          if (pinned === left || pinned === right) break;
        }
      }
    }
  }
});

// Zeiten wie auf dem Server durch Multiplikation bilden. Die synthetische
// Interpolation unterscheidet sich absichtlich von den berechneten Talwerten.
function repeatedPK(tau, count) {
  const end = count * tau;
  return {
    ...oralPK, box: [50.08, 51.24, 708.12, 420.88],
    x: { lim: [0, end], label: "Time [h]" },
    series: [
      { name: "single", x: [0, end], y: [1.41, 1.41] },
      { name: "oral", x: [0, end], y: [9.42, 9.42] },
    ],
    doses: Array.from({ length: count - 1 }, (_, i) =>
      [(i + 1) * tau, i === 2 ? 1.404202215 : 1 / (i + 1), i === 2 ? 9.416961699 : i + 1]),
  };
}

const fractionalPK = repeatedPK(4.8, 7);
const thirdDose = "14.4 h · single: 1.4 mg/L · oral: 9.42 mg/L";

test("Zeiger zeigt die dritte Gabe von 4.8 h ohne Gleitkomma-Rest", () => {
  const viewX = viewPoint(fractionalPK, 3 * 4.8, 0).x;
  assert.equal(readoutPoint(fractionalPK, { viewX, cssScale: 1 }).text, thirdDose);
});

test("Chat mit der angezeigten Zeit 14.4 liest die berechnete dritte Gabe", () => {
  const point = readoutPoint(fractionalPK, { requestedX: 14.4 });
  assert.equal(point.text, thirdDose);
  assert.equal(point.x, 3 * 4.8);
});

for (const [tau, count] of [[4.8, 7], [0.7, 37], [6.25, 5], [1.23456789, 12]]) {
  const pk = repeatedPK(tau, count);
  const rows = new Map(pk.doses.map(([t, single, total]) => {
    const head = Number(t.toPrecision(6)) + " h";
    return [head, { x: t, text: `${head} · single: ${formatValue(single)} mg/L · oral: ${formatValue(total)} mg/L` }];
  }));
  function checkHead(point) {
    const dose = rows.get(point.text.split(" · ")[0]);
    if (dose) {
      assert.equal(point.x, dose.x);
      assert.equal(point.text, dose.text);
    }
  }

  test(`Intervall ${tau} h: Gabezeit und angezeigte Zahl liefern dieselbe Zeile, Nachbarn bleiben unterscheidbar`, () => {
    for (const [head, { x, text }] of rows) {
      const viewX = viewPoint(pk, x, 0).x;
      for (const args of [{ viewX }, { viewX, cssScale: 1 }, { requestedX: x }, { requestedX: parseFloat(head) }]) {
        const point = readoutPoint(pk, args);
        assert.equal(point.text, text);
        assert.equal(point.x, x);
      }
      for (const time of [x, parseFloat(head)]) assert.equal(readoutText(pk, time), text);
      for (const offset of [-0.002, -4e-7, 4e-7, 0.002]) {
        const requestedX = x + offset;
        const point = readoutPoint(pk, { requestedX });
        checkHead(point);
        assert.equal(point.x, requestedX);
        assert.equal(readoutText(pk, requestedX), point.text);
      }
    }
  });

  test(`Intervall ${tau} h: Tastatur nach Klicks neben einer Gabezeit`, () => {
    const [left, , right] = pk.box;
    const middle = pk.doses[Math.floor(pk.doses.length / 2)][0];
    for (const offset of [26.5, -12, 0, 3.1, -33.5]) {
      const viewX = viewPoint(pk, middle, 0).x + offset;
      const click = readoutPoint(pk, { viewX, cssScale: 1 });
      checkHead(click);
      for (const steps of [100, 10]) for (const dir of [-1, 1]) {
        let pinned = click.guide;
        for (let i = 0; i < steps; i++) {
          const next = pinned + dir * (right - left) / steps;
          if (next < left || next > right) break;
          const point = readoutPoint(pk, { viewX: next });
          checkHead(point);
          pinned = point.guide;
        }
      }
    }
  });
}

test("Intervall 0.7 h: Zeiger und Pfeiltasten zeigen höchstens sieben gültige Stellen", () => {
  const pk = repeatedPK(0.7, 37);
  // Ausschnitt der echten Kurven um 20.3 h, restliche Stützpunkte vereinfacht.
  pk.series = [
    { name: "single dose", x: [0, 17.785965, 21.485965, 25.9], y: [0, 0.8782, 0.5258, 0] },
    { name: "oral, every 0.7 h", x: [0, 20.3, 20.382456, 25.9], y: [0, 87.5, 88.02, 0] },
  ];
  pk.doses[28] = [29 * 0.7, 0.6197468937671654, 87.50356757474289];
  const [left, , right] = pk.box;
  const check = point => {
    const time = parseFloat(point.text);
    assert.equal(time, Number(time.toPrecision(7)), point.text);
    const dose = pk.doses.find(([t]) => Number(t.toPrecision(6)) === time);
    if (dose) {
      assert.equal(point.x, dose[0]);
      assert.equal(point.text, readoutText(pk, dose[0]));
    }
  };
  for (const offset of [26.5, -26.5, 0, 4.1, -8.7]) {
    const viewX = viewPoint(pk, 19 * 0.7, 0).x + offset;
    const click = readoutPoint(pk, { viewX, cssScale: 1 });
    check(click);
    for (const steps of [100, 10]) for (const dir of [1, -1]) {
      let pinned = click.guide;
      for (let i = 0; i < steps; i++) {
        const next = pinned + dir * (right - left) / steps;
        if (next < left || next > right) break;
        const point = readoutPoint(pk, { viewX: next });
        check(point);
        pinned = point.guide;
      }
    }
  }
  // Unterhalb der Auflösung von sieben Stellen, aber außerhalb der Tastaturtoleranz.
  for (const delta of [-4e-7, 4e-7]) {
    const viewX = viewPoint(pk, 20.3 + delta, 0).x;
    check(readoutPoint(pk, { viewX }));
    check(readoutPoint(pk, { viewX, cssScale: 1e6 }));
  }
});
