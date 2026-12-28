// Wertanzeige unter dem Zeiger (19.12.2026): das Diagramm trägt seine Kurven als Zahlen im SVG;
// die Bühne meldet, dass sie ablesbar ist, und zeichnet Lot, Punkte und Wertezeile ins SVG.
import assert from "node:assert/strict";
import { test } from "node:test";

import React from "react";

import PlotView from "../PlotView";
import { LAYER_ID, drawReadout, parseReadout } from "../utils/plotReadout.js";
import { click, render } from "./harness.mjs";

const DATA = {
  box: [50, 30, 710, 420],
  x: { lim: [0, 14], log: false, label: "pH" },
  y: { lim: [0, 1.12], log: false, label: "Species fraction α" },
  series: [
    { name: "HA", color: "#1a1a1a", x: [0, 14], y: [1, 0] },
    { name: "A⁻", color: "#0072b2", x: [0, 14], y: [0, 1] },
  ],
};
const desc = (data) => `<desc id="chempane-readout">${JSON.stringify(data).replace(/&/g, "&amp;").replace(/</g, "&lt;")}</desc>`;
const svgWith = (inner) => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 720 468">${inner}<g id="figure_1"></g></svg>`;

function mount(svg) {
  const view = render(React.createElement(PlotView, { data: { type: "plot", name: "x", svg } }));
  return { ...view, stage: view.container.querySelector(".plot-svg"), svgEl: view.container.querySelector(".plot-svg svg") };
}

test("Diagramm mit Kurvendaten: die Bühne ist als ablesbar markiert", () => {
  const { stage, svgEl, unmount } = mount(svgWith(desc(DATA)));
  assert.equal(stage.getAttribute("data-readout"), "true");
  assert.deepEqual(parseReadout(svgEl).box, DATA.box);
  unmount();
});

test("Diagramm ohne Kurvendaten oder mit kaputten: keine Markierung, kein Fehler", () => {
  for (const inner of ["", '<desc id="chempane-readout">{kaputt</desc>', desc({ box: [1, 2] })]) {
    const { stage, svgEl, unmount } = mount(svgWith(inner));
    assert.equal(stage.hasAttribute("data-readout"), false);
    assert.equal(parseReadout(svgEl), null);
    unmount();
  }
});

test("Zeiger in der Mitte: Lot, ein Punkt je Kurve, Wertezeile; außerhalb wird abgeräumt", () => {
  const { svgEl, unmount } = mount(svgWith(desc(DATA)));
  const readout = parseReadout(svgEl);
  assert.equal(drawReadout(svgEl, readout, 380), "pH 7.00 · HA: 0.5 · A⁻: 0.5");
  const layer = svgEl.querySelector(`#${LAYER_ID}`);
  assert.equal(layer.getAttribute("pointer-events"), "none", "die Ebene fängt den Zeiger nicht ab");
  assert.equal(layer.querySelectorAll("line").length, 1);
  const punkte = [...layer.querySelectorAll("circle")];
  assert.deepEqual(punkte.map((p) => p.getAttribute("fill")), ["#1a1a1a", "#0072b2"]);
  // Beide Kurven schneiden sich bei pH 7 auf 0,5: gleiche Stelle, x in der Mitte der Fläche.
  assert.deepEqual(punkte.map((p) => p.getAttribute("cx")), ["380.00", "380.00"]);
  assert.equal(punkte[0].getAttribute("cy"), punkte[1].getAttribute("cy"));
  assert.equal(layer.querySelector("text").textContent, "pH 7.00 · HA: 0.5 · A⁻: 0.5");

  assert.equal(drawReadout(svgEl, readout, 20), "", "links neben der Achsenfläche");
  assert.equal(svgEl.querySelector(`#${LAYER_ID}`).childNodes.length, 0);
  assert.equal(svgEl.querySelectorAll(`#${LAYER_ID}`).length, 1, "die Ebene wird wiederverwendet");
  unmount();
});

test("Kurvenwerte starten geschlossen und kosten nur geöffnet Figurenhöhe", async () => {
  const notes = ["Start: 2", "Buffer point: 4", "Equivalence point: 9"];
  const { container, unmount } = render(React.createElement(PlotView, {
    data: { type: "plot", name: "x", svg: svgWith(desc(DATA)), notes },
  }));
  try {
    const button = container.querySelector("button[aria-expanded]");
    const lines = () => container.querySelector(".plot-panel").style.getPropertyValue("--plot-notes");
    assert.equal(button?.textContent, "Key values (3)");
    for (const step of [0, 1, 2]) {
      const open = step === 1;
      assert.equal(button.getAttribute("aria-expanded"), String(open));
      assert.equal(lines(), open ? "3" : "0");
      for (const note of notes) assert.equal(container.textContent.includes(note), open);
      if (step < 2) await click(button);
    }
  } finally { unmount(); }
});

test("Neues Ergebnis im selben Panel startet wieder geschlossen", async () => {
  const view = (name) => React.createElement(PlotView, { data: {
    name, svg: svgWith(desc(DATA)), notes: ["Start", "Buffer", "Equivalence"],
  } });
  const { container, rerender, unmount } = render(view("A"));
  try {
    const toggle = () => container.querySelector("button[aria-expanded]");
    await click(toggle());
    assert.equal(toggle().getAttribute("aria-expanded"), "true");
    rerender(view("B"));
    assert.equal(toggle().getAttribute("aria-expanded"), "false");
  } finally { unmount(); }
});

test("Claude kann nur die offene Kurve markieren, Escape löst den Punkt", async () => {
  const { act } = React;
  const { AppContext } = await import("../AppContext.js");
  const { installPlotTools } = await import("../utils/plotReadout.js");
  const app = { sendToolListChanged: async () => {} };
  installPlotTools(app);
  assert.deepEqual((await app.onlisttools()).tools, []);
  const data = { type: "plot", name: "Acid", svg: svgWith(desc(DATA)) };
  const view = render(React.createElement(AppContext.Provider, { value: app }, React.createElement(PlotView, { data })));
  const mark = (x) => app.oncalltool({ name: "mark_plot_value", arguments: { x } });
  assert.equal((await app.onlisttools()).tools[0].name, "mark_plot_value");
  for (const x of [null, "7", -1, 15, NaN]) assert.ok((await mark(x)).isError);
  await act(async () => { assert.match((await mark(7)).content[0].text, /pH 7.00/); });
  const stage = view.container.querySelector(".plot-svg");
  assert.match(stage.querySelector(".plot-readout").textContent, /HA: 0.5/);
  const key = async (key) => act(async () => {
    stage.dispatchEvent(new window.KeyboardEvent("keydown", { key, bubbles: true }));
  });
  await key("ArrowRight");
  assert.match(stage.querySelector(".plot-readout").textContent, /pH 7.14/);
  assert.match(view.container.querySelector(".selection-status.is-active")?.textContent ?? "", /pH 7.14/);
  await key("Escape");
  assert.equal(stage.querySelector(".plot-readout"), null);
  assert.equal(view.container.querySelector(".selection-status.is-active"), null);
  view.unmount();
  assert.ok((await mark(7)).isError);
  assert.deepEqual((await app.onlisttools()).tools, []);
});

test("Orale Gabe: nur der Zeiger rastet ein, die Interpolation daneben bleibt erhalten", () => {
  const data = {
    box: [0, 0, 600, 300],
    x: { lim: [0, 40], label: "Time t [h]" },
    y: { lim: [0, 10], label: "Plasma concentration C [mg/L]" },
    series: [
      { name: "single", x: [0, 40], y: [3, 0] },
      { name: "oral", x: [0, 16, 17, 40], y: [0, 4.534, 9, 0] },
    ],
    doses: [[16, 1.12486, 4.53412]],
  };
  const { svgEl, unmount } = mount(svgWith(desc(data)));
  try {
    for (const scale of [0.5, 2]) {
      for (const dx of [-2.99, 0, 2.99]) {
        assert.equal(drawReadout(svgEl, data, 240 + dx / scale, scale), "16 h · single: 1.12 mg/L · oral: 4.53 mg/L");
        const layer = svgEl.querySelector("#" + LAYER_ID);
        assert.equal(layer.querySelector("line").getAttribute("x1"), "240");
        assert.deepEqual([...layer.querySelectorAll("circle")].map(p => p.getAttribute("cy")), ["266.25", "163.98"]);
      }
      const x = 240 + 3.01 / scale;
      assert.equal(drawReadout(svgEl, data, x, scale), drawReadout(svgEl, data, x));
    }
    assert.equal(drawReadout(svgEl, data, 240.3), "16.02 h · single: 1.8 mg/L · oral: 4.62 mg/L");
    // Bei starker Vergrößerung rundet die Zeit auch jenseits der drei Pixel auf 16 h.
    assert.equal(drawReadout(svgEl, data, 240.3, 12), "16.02 h · single: 1.8 mg/L · oral: 4.62 mg/L");
  } finally { unmount(); }
});

test("Chat markiert das genaue Äquivalenzvolumen zwischen zwei Rasterwerten", async () => {
  const { AppContext } = await import("../AppContext.js");
  const { installPlotTools } = await import("../utils/plotReadout.js");
  const app = { sendToolListChanged: async () => {} };
  installPlotTools(app);
  const curve = {
    box: [0, 0, 500, 140],
    x: { lim: [0, 50], label: "Volume [mL]" }, y: { lim: [0, 14], label: "pH" },
    series: [{ x: [25, 25.004, 25.01], y: [8.43, 8.73, 9.1] }],
  };
  const data = { type: "plot", name: "Acid", svg: svgWith(desc(curve)) };
  const view = render(React.createElement(AppContext.Provider, { value: app }, React.createElement(PlotView, { data })));
  try {
    await React.act(async () => {
      const result = await app.oncalltool({ name: "mark_plot_value", arguments: { x: 25.004 } });
      assert.equal(result.content[0].text, "25.004 mL · pH 8.73");
    });
    const layer = view.container.querySelector("#" + LAYER_ID);
    assert.ok(Math.abs(Number(layer.querySelector("line").getAttribute("x1")) - 250.04) < 1e-9);
    assert.equal(layer.querySelector("circle").getAttribute("cx"), "250.04");
    assert.equal(layer.querySelector("circle").getAttribute("cy"), "52.70");
  } finally { view.unmount(); }
});

const oral = {
  box: [0, 0, 600, 300],
  x: { lim: [0, 40], label: "Time [h]" }, y: { lim: [0, 10], label: "C [mg/L]" },
  series: [{ name: "single", x: [0, 40], y: [3, 0] }, { name: "oral", x: [0, 40], y: [0, 6] }],
  doses: [[16, 1.12486, 4.53412], [24, 0.371, 4.9051], [32, 0.122, 5.03]],
};

test("Eingerastetes Lot ist Klickziel und Ausgangspunkt der Pfeiltasten", async () => {
  const { stage, svgEl, unmount } = mount(svgWith(desc(oral)));
  try {
    Object.defineProperty(svgEl, "viewBox", { value: { baseVal: { x: 0, y: 0, width: 720, height: 468 } } });
    svgEl.getBoundingClientRect = () => ({ left: 0, top: 0, width: 360, height: 234 });
    const press = clientX => React.act(async () => {
      stage.dispatchEvent(new window.MouseEvent("click", { clientX, bubbles: true }));
    });
    const line = () => svgEl.querySelector("#" + LAYER_ID + " line");
    await press(122);
    assert.equal(line().getAttribute("x1"), "240");
    await press(120);
    assert.equal(line(), null);
    await press(122);
    await React.act(async () => {
      stage.dispatchEvent(new window.KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }));
    });
    assert.ok(Math.abs(Number(line().getAttribute("x1")) - 246) < 1e-9);
  } finally { unmount(); }
});

test("Auch ohne Zeiger gelten an Gabezeiten beide berechneten Konzentrationen", async () => {
  const { readoutText } = await import("../utils/plotReadout.js");
  const { svgEl, unmount } = mount(svgWith(desc(oral)));
  try {
    for (const [t, single, total] of [[16, 1.12, 4.53], [24, 0.371, 4.91], [32, 0.122, 5.03]]) {
      const text = `${t} h · single: ${single} mg/L · oral: ${total} mg/L`;
      assert.equal(readoutText(oral, t), text);
      assert.equal(drawReadout(svgEl, oral, t * 15), text);
    }
  } finally { unmount(); }
});
