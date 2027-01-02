// Werte ändern im Panel (W27): Schalter, Felder, Aufruf lokal und gehostet, Fehler, Zurück, Auswahl. Echte Server,
// gezählte Aufrufe und Bilder prüft src/host/plot-inputs.e2e.mjs.
import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import React, { act } from "react";

import PlotView from "../PlotView";
import { AppContext } from "../AppContext";
import { ModelContextProvider } from "../ModelContext";
import { buttonByText, click, render, textOf } from "./harness.mjs";

const FIELDS = [
  { name: "c_acid", symbol: "c(acid)", label: "Acid concentration", unit: "mol/L", min: 0.01, max: 10, log: true },
  { name: "pka_values", index: 0, symbol: "pKa", label: "pKa", min: 0, max: 14, step: 0.01 },
];
// Kurve mit Achse, Punkt und zwei Notizen; x wächst mit der Konzentration
function curve(c, extra = {}) {
  const v = c * 250;
  const readout = { box: [50, 30, 700, 420], x: { lim: [0, v * 1.5], log: false, label: "Titrant volume [mL]" }, y: { lim: [0, 14], log: false, label: "pH" }, series: [{ name: "", color: "#1a1a1a", x: [0, v, v * 1.5], y: [3, 8.7, 12] }] };
  const points = { v: 1, plot: "titration", x: { name: "V", unit: "mL" }, y: { name: "pH", unit: "" }, delta: [], points: [{ id: "ep1", kind: "equivalence", label: "EP", text: `${v} mL`, at: [480, 180], x: v, y: 8.7 }] };
  return { type: "plot", name: "Acetic acid", subtitle: "Titration curve", files: { png: "/out/titration.png" }, notes: [`Start at ${c}.`],
    svg: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 720 468" width="720pt" height="468pt"><desc id="chempane-readout">${JSON.stringify(readout)}</desc><desc id="chempane-points">${JSON.stringify(points)}</desc><g id="axes_1"><g id="patch_2"></g><g id="line2d_17"><path d="M 0 0 L ${v} 1"/></g></g></svg>`,
    inputs: { tool: "generate_titration_curve", arguments: { substance: "Acetic acid", pka_values: [4.76], c_acid: c }, fields: FIELDS }, ...extra };
}
const answer = (data) => ({ content: [{ type: "text", text: JSON.stringify(data) }] });
const open = new Set();
afterEach(() => { for (const u of open) u(); open.clear(); });

function mount(data, reply = async ({ arguments: a }) => answer({ ...curve((a.arguments || a).c_acid), files: {}, ...(data.remote ? { remote: true, remoteTools: data.remoteTools } : {}) })) {
  const calls = [], log = [];
  const app = {
    getHostCapabilities: () => ({ message: { text: {} }, updateModelContext: { text: {} }, serverTools: {} }),
    sendToolListChanged: async () => {},
    callServerTool: async (p) => { calls.push(p); return reply(p); },
    updateModelContext: async (p) => (log.push(["context", p.content[0].text]), {}),
    sendMessage: async (p) => (log.push(["message", p.content[0].text]), {}),
  };
  const view = render(React.createElement(AppContext.Provider, { value: app },
    React.createElement(ModelContextProvider, { app, delay: 5000 }, React.createElement(PlotView, { data }))));
  open.add(view.unmount);
  const $ = (s) => view.container.querySelector(s), wait = (ms = 0) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
  const set = (el, value) => { Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set.call(el, value); el.dispatchEvent(new window.Event("input", { bubbles: true })); };
  return { $, calls, log, wait, c: view.container, button: (t) => buttonByText(view.container, t),
    field: () => $('.input-control input[type="text"]'), range: () => $('.input-control input[type="range"]'), state: () => textOf($(".input-foot p")),
    async type(text, key = "Enter") { await act(async () => set(this.field(), text)); await act(async () => this.field().dispatchEvent(new window.KeyboardEvent("keydown", { key, bubbles: true }))); await wait(); },
    async slide(pos, drop = true) {
      await act(async () => { this.range().dispatchEvent(new window.Event("pointerdown", { bubbles: true })); set(this.range(), String(pos)); });
      if (drop) { await act(async () => this.range().dispatchEvent(new window.Event("change", { bubbles: true }))); await wait(); }
    } };
}
const shown = (v) => /M 0 0 L ([\d.]+) 1/.exec(v.$('[id^="line2d"] path')?.outerHTML)?.[1];

test("Zu, bis jemand öffnet; dann steht jedes Feld mit seinem Wert da", async () => {
  const v = mount(curve(0.1));
  assert.equal(v.$(".plot-inputs"), null);
  assert.equal(v.button("Change values").getAttribute("aria-expanded"), "false");
  await click(v.button("Change values"));
  assert.deepEqual([...v.c.querySelectorAll(".plot-inputs .select-chip")].map(textOf), ["c(acid)0.1 mol/L", "pKa4.76"]);
  assert.equal(v.field().value, "0.1");
  assert.equal(v.range().getAttribute("aria-valuetext"), "0.1 mol/L");
  assert.equal(v.calls.length, 0);
});

test("Ohne Eingaben, ohne App oder ohne Werkzeug gibt es keinen Schalter", () => {
  const { inputs: _, ...old } = curve(0.1);
  assert.equal(mount(old).button("Change values"), undefined);
  assert.equal(mount(curve(0.1, { remote: true, remoteTools: ["generate_molecule"] })).button("Change values"), undefined);
});

test("Lokal geht der Aufruf an redraw_plot, gehostet an das Kurvenwerkzeug", async () => {
  for (const [data, want] of [
    [curve(0.1), { name: "redraw_plot", arguments: { tool: "generate_titration_curve", arguments: { substance: "Acetic acid", pka_values: [4.76], c_acid: 0.2 } } }],
    [curve(0.1, { remote: true, remoteTools: ["generate_titration_curve"] }), { name: "generate_titration_curve", arguments: { substance: "Acetic acid", pka_values: [4.76], c_acid: 0.2 } }],
  ]) {
    const v = mount(data);
    await click(v.button("Change values")); await v.type("0,2");
    assert.deepEqual(v.calls, [want]);
    assert.equal(shown(v), "50");
  }
});

test("Ziehen zeigt nur die Zahl und die alte Kurve blass; erst das Loslassen rechnet", async () => {
  const v = mount(curve(0.1));
  await click(v.button("Change values"));
  for (let p = 91; p <= 100; p++) await v.slide(p, false);
  assert.deepEqual([v.calls.length, v.field().value, shown(v)], [0, "0.2", "25"]);
  assert.ok(v.$(".plot-svg[data-stale]"));
  assert.match(v.state(), /still shows the old value/);
  await v.slide(100);
  assert.deepEqual([v.calls.length, shown(v), v.$(".plot-svg[data-stale]")], [1, "50", null]);
});

test("Nach der Änderung: blasse Vorher-Kurve, Vergleich, Punkt am Feld, keine alten Dateien", async () => {
  const v = mount(curve(0.1));
  await click(v.button("Change values")); await v.type("0.2");
  const line = v.$("#chempane-ghost polyline").getAttribute("points").split(" ");
  // Alte Kurve endet bei 37,5 von jetzt 75 mL: Mitte der Achse
  assert.equal(line.at(-1).split(",")[0], "375.0");
  assert.equal(v.state(), "EP 25 mL → 50 mL · Pale line: before");
  assert.match(textOf(v.$('.plot-inputs [data-select="c_acid"]')), /^• c\(acid\)0\.2 mol\/L$/);
  assert.doesNotMatch(textOf(v.c), /titration\.png/);
});

test("Reset holt Claudes Kurve ohne Aufruf zurück, derselbe Wert kommt danach aus dem Panel", async () => {
  const v = mount(curve(0.1));
  await click(v.button("Change values"));
  assert.equal(v.button("Reset").disabled, true);
  await v.type("0.2"); await click(v.button("Reset"));
  assert.deepEqual([v.calls.length, shown(v), v.field().value, v.$("#chempane-ghost")], [1, "25", "0.1", null]);
  await v.type("0.2");
  assert.deepEqual([v.calls.length, shown(v)], [1, "50"]);
  await v.type("0.1");
  assert.deepEqual([v.calls.length, shown(v), v.$("#chempane-ghost")], [1, "25", null]);
});

test("Der Server lehnt ab: sein Satz steht am Feld, die Kurve bleibt, Verlassen wiederholt nichts", async () => {
  const v = mount(curve(0.1), async () => ({ isError: true, content: [{ type: "text", text: "Error executing tool redraw_plot: Concentrations and volume must be positive." }] }));
  await click(v.button("Change values")); await v.type("-1");
  assert.equal(v.state(), "Concentrations and volume must be positive.");
  assert.equal(v.field().getAttribute("aria-invalid"), "true");
  assert.deepEqual([shown(v), v.field().value], ["25", "-1"]);
  await act(async () => v.field().dispatchEvent(new window.FocusEvent("focusout", { bubbles: true }))); await v.wait();
  assert.equal(v.calls.length, 1);
  await click(v.button("Reset"));
  assert.deepEqual([v.field().value, v.field().getAttribute("aria-invalid")], ["0.1", null]);
});

test("Keine Zahl: Hinweis beim Verlassen, kein Aufruf", async () => {
  const v = mount(curve(0.1));
  await click(v.button("Change values")); await v.type("viel", "a");
  assert.equal(v.calls.length, 0);
  await act(async () => v.field().dispatchEvent(new window.FocusEvent("focusout", { bubbles: true }))); await v.wait();
  assert.match(v.state(), /^Enter one number/);
  assert.equal(v.calls.length, 0);
});

test("Regler weg und zurück ohne change-Ereignis: Loslassen rechnet, die Kurve bleibt nicht blass stehen", async () => {
  // Startwert 0,125 liegt neben dem Raster 0,01: Der Browser meldet beim Zurückziehen 0,13 und danach kein change
  const data = curve(0.1);
  data.inputs.arguments.pka_values = [0.125];
  const v = mount(data);
  await click(v.button("Change values"));
  await click(v.$(".plot-inputs .select-chip:nth-of-type(2)"));
  await v.slide(0.5, false);
  await v.slide(0.13, false);
  assert.equal(v.calls.length, 0, "beim Ziehen kein Aufruf");
  await act(async () => v.range().dispatchEvent(new window.Event("pointerup", { bubbles: true })));
  await v.wait();
  assert.equal(v.calls.length, 1);
  assert.deepEqual(v.calls[0].arguments.arguments.pka_values, [0.13]);
});

test("Ein Klick auf den Regler ohne Bewegung ändert nichts", async () => {
  const v = mount(curve(0.1));
  await click(v.button("Change values"));
  for (const type of ["pointerdown", "pointerup"]) await act(async () => v.range().dispatchEvent(new window.Event(type, { bubbles: true })));
  await v.wait();
  assert.equal(v.calls.length, 0);
});

test("Anderes Feld gewählt: Was keine Zahl war, weicht dem gerechneten Wert, und der Hinweis geht mit", async () => {
  const v = mount(curve(0.1));
  await click(v.button("Change values"));
  await v.type("0.2");
  await v.type("abc");
  assert.match(v.state(), /Enter one number/);
  await click(v.$(".plot-inputs .select-chip:nth-of-type(2)"));
  assert.doesNotMatch(v.state(), /Enter one number/);
  const chips = [...v.c.querySelectorAll(".plot-inputs .select-chip")].map(textOf);
  assert.ok(chips[0].endsWith("0.2 mol/L"), chips[0]);
  assert.equal(v.$(".plot-svg").hasAttribute("data-stale"), false);
  assert.equal(v.calls.length, 1, "nichts neu gerechnet");
});

test("Der Host ist weg: Meldung statt leerem Panel, der nächste Wert geht wieder", async () => {
  let down = true;
  const v = mount(curve(0.1), async ({ arguments: a }) => { if (down) throw new Error("503 Service Unavailable"); return answer(curve(a.arguments.c_acid)); });
  await click(v.button("Change values")); await v.type("0.2");
  assert.deepEqual([v.state(), shown(v)], ["503 Service Unavailable", "25"]);
  down = false; await v.type("0.3");
  assert.equal(shown(v), "75");
});

test("Kontext und Fragen nennen die Änderung, nach Reset nicht mehr", async () => {
  const v = mount(curve(0.1));
  await click(v.button("Change values")); await v.type("0.2");
  await click(v.button("Explain the change"));
  const [context, message] = v.log.slice(-2);
  assert.deepEqual([context[0], message[0]], ["context", "message"]);
  assert.match(context[1], /The user changed c_acid from 0\.1 to 0\.2 mol\/L in the panel\./);
  assert.match(message[1], /I changed Acid concentration from 0\.1 to 0\.2 mol\/L.*EP: 25 mL → 50 mL/);
  await click(v.button("Reset"));
  assert.equal(v.button("Explain the change"), undefined);
});

test("Ein gewählter Punkt bleibt gewählt, seine eigene Beschriftung fällt weg", async () => {
  const v = mount(curve(0.1));
  await click(v.$('.plot-select [data-select="ep1"]'));
  const note = v.$(".selection-status .selection-note");
  await act(async () => { Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set.call(note, "mein EP"); note.dispatchEvent(new window.Event("input", { bubbles: true })); });
  assert.equal(v.$(".selection-status .selection-note").value, "mein EP");
  await click(v.button("Change values")); await v.type("0.2");
  assert.equal(v.$('.plot-select [data-select="ep1"]').getAttribute("aria-pressed"), "true");
  assert.equal(v.$(".selection-status .selection-note").value, "");
  assert.match(textOf(v.$(".selection-text")), /EP · 50 mL/);
});

test("Ein fremder Name bleibt Text, auch die blasse Kurve trägt nur Zahlen", async () => {
  const v = mount(curve(0.1, { name: "<img src=x onerror=alert(1)>" }));
  await click(v.button("Change values")); await v.type("0.2");
  assert.equal(v.$("img"), null);
  assert.match(v.$("#chempane-ghost").innerHTML, /^<polyline points="[-\d., ]+"( xmlns="[^"]+")?(\/>|><\/polyline>)$/);
});

// Fremdprüfung vor 0.17.0: drei Lagen, in denen ein überholter Stand noch wirkte
function slowServer() {
  const waiting = [];
  const reply = ({ arguments: a }) => new Promise((ok, bad) => waiting.push({ c: a.arguments.c_acid, ok: () => { const data = curve(a.arguments.c_acid); ok(answer({ ...data, files: {}, inputs: { ...data.inputs, arguments: a.arguments } })); }, bad: (m) => bad(new Error(m)) }));
  return { waiting, reply };
}

test("Weitergezogen, während gerechnet wird: Der wartende Wunsch fällt weg, die alte Antwort erscheint nicht", async () => {
  const { waiting, reply } = slowServer(), v = mount(curve(0.1), reply);
  await click(v.button("Change values"));
  await v.type("0.2"); await v.type("0.3");
  await v.slide(120, false);
  await act(async () => waiting[0].ok()); await v.wait();
  assert.deepEqual(waiting.map((w) => w.c), [0.2], "beim Ziehen startet kein Aufruf");
  assert.equal(shown(v), "25");
  await v.slide(120);
  assert.deepEqual(waiting.map((w) => w.c), [0.2, 0.4]);
  await act(async () => waiting[1].ok()); await v.wait();
  assert.equal(shown(v), "100");
});

test("Ein später Fehler des alten Werts sperrt den neuen nicht", async () => {
  const { waiting, reply } = slowServer(), v = mount(curve(0.1), reply);
  await click(v.button("Change values"));
  await v.type("0.2"); await v.type("0.3", "a");
  assert.match(v.state(), /still shows the old value/);
  await act(async () => waiting[0].bad("too extreme")); await v.wait();
  assert.doesNotMatch(v.state(), /too extreme/);
  await act(async () => v.field().dispatchEvent(new window.FocusEvent("focusout", { bubbles: true }))); await v.wait();
  assert.deepEqual(waiting.map((w) => w.c), [0.2, 0.3]);
});

test("Nach Reset kommt eine alte Ablesung nicht zurück, weder in der Zeile noch im Kontext", async () => {
  const v = mount(curve(0.1));
  await click(v.button("Change values"));
  await act(async () => v.$(".plot-svg").dispatchEvent(new window.KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true })));
  assert.ok(v.$(".plot-reading"), "Ablesung gesetzt");
  await v.type("0.2");
  assert.equal(Boolean(v.$(".plot-reading")), false);
  await click(v.button("Reset"));
  assert.equal(shown(v), "25");
  assert.equal(Boolean(v.$(".plot-reading")), false);
  await v.type("0.2"); await click(v.button("Explain the change"));
  assert.doesNotMatch(v.log.findLast(([kind]) => kind === "context")[1], /Selected reading/);
});

test("Der Host sortiert die Argumente um: Die neue Kurve gilt trotzdem nicht als veraltet", async () => {
  // Claude Desktop liefert gespeicherte Ergebnisse mit alphabetisch sortierten Schlüsseln (gesehen 02.01.2027)
  const sorted = (x) => (Array.isArray(x) ? x.map(sorted) : x && typeof x === "object" ? Object.fromEntries(Object.keys(x).sort().map((k) => [k, sorted(x[k])])) : x);
  const v = mount(sorted(curve(0.1)));
  await click(v.button("Change values"));
  assert.equal(Boolean(v.$(".plot-svg[data-stale]")), false);
  await v.type("0.2");
  assert.equal(shown(v), "50");
  assert.equal(Boolean(v.$(".plot-svg[data-stale]")), false);
  assert.match(v.state(), /Pale line: before/);
});

test("Unfug im zweiten Feld nimmt der laufenden Änderung im ersten nicht die Kurve", async () => {
  for (const early of [false, true]) { // Die Antwort kommt nach dem Feldwechsel oder schon davor
    const { waiting, reply } = slowServer(), v = mount(curve(0.1), reply);
    const chip = (n) => click(v.$(`.plot-inputs .select-chip:nth-of-type(${n})`));
    await click(v.button("Change values"));
    await v.type("0.2");
    await chip(2); await v.type("abc");
    assert.match(v.state(), /Enter one number/);
    if (early) { await act(async () => waiting[0].ok()); await v.wait(); }
    await chip(1);
    if (!early) { await act(async () => waiting[0].ok()); await v.wait(); }
    assert.deepEqual([v.field().value, shown(v), v.$(".plot-svg").hasAttribute("data-stale")], ["0.2", "50", false]);
    assert.deepEqual(waiting.map((w) => w.c), [0.2], "kein zweiter Aufruf");
  }
});

test("Nach Unfug im zweiten Feld: Abgelehntes wird nicht wiederholt, Offenes meldet sich am richtigen Feld", async () => {
  const start = async () => {
    const { waiting, reply } = slowServer(), data = curve(0.1);
    data.inputs.arguments.v_acid_ml = 25;
    data.inputs.fields = [...FIELDS, { name: "v_acid_ml", symbol: "V(acid)", label: "Acid volume", unit: "mL", min: 1, max: 100, step: 1 }];
    const v = mount(data, reply);
    await click(v.button("Change values"));
    return { v, waiting, chip: (n) => click(v.$(`.plot-inputs .select-chip:nth-of-type(${n})`)) };
  };
  // Schon abgelehnt: Der Wechsel zurück fragt nicht noch einmal
  let { v, waiting, chip } = await start();
  await v.type("-1"); await act(async () => waiting[0].bad("must be positive")); await v.wait();
  await chip(2); await v.type("abc"); await chip(1); await v.wait();
  const blur = async () => { await act(async () => v.field().dispatchEvent(new window.FocusEvent("focusout", { bubbles: true }))); await v.wait(); };
  await blur();
  assert.deepEqual([waiting.length, v.field().getAttribute("aria-invalid")], [1, "true"]);
  assert.match(v.state(), /must be positive/);
  // Enter ist ein ausdrücklicher Wunsch und darf noch einmal fragen
  await v.type("-1");
  assert.equal(waiting.length, 2);
  // Noch unterwegs: Die Ablehnung steht am Feld der Konzentration, nicht am pKa
  ({ v, waiting, chip } = await start());
  await v.type("-1"); await chip(2); await v.type("abc"); await chip(1);
  await act(async () => waiting[0].bad("must be positive")); await v.wait();
  assert.match(v.state(), /must be positive/);
  assert.equal(v.field().getAttribute("aria-invalid"), "true");
  // Die Ablehnung kam schon, während der Unfug dastand: gleiches Ergebnis ohne zweiten Aufruf
  ({ v, waiting, chip } = await start());
  await v.type("-1"); await chip(2); await v.type("abc");
  await act(async () => waiting[0].bad("must be positive")); await v.wait();
  await chip(1);
  assert.deepEqual([waiting.length, v.field().getAttribute("aria-invalid")], [1, "true"]);
  // Zwei offene Zahlen: Die Ablehnung steht am zuletzt geänderten Feld
  ({ v, waiting, chip } = await start());
  await v.type("0.2"); await chip(3); await v.type("-5"); await chip(2); await v.type("abc"); await chip(3);
  await act(async () => waiting[0].ok()); await v.wait();
  await act(async () => waiting[1].bad("must be positive")); await v.wait();
  assert.equal(v.field().getAttribute("aria-invalid"), "true");
  // Zweimal Unfug in verschiedenen Feldern: Die Ablehnung bleibt trotzdem am Feld der Konzentration
  ({ v, waiting, chip } = await start());
  await v.type("-1"); await act(async () => waiting[0].bad("must be positive")); await v.wait();
  await chip(2); await v.type("abc"); await chip(3); await v.type("abc"); await chip(1); await v.wait();
  assert.deepEqual([waiting.length, v.field().getAttribute("aria-invalid")], [1, "true"]);
  // Nach einem Fehler noch einmal gefragt: Solange das läuft, gilt die alte Ablehnung nicht mehr
  ({ v, waiting, chip } = await start());
  await v.type("0.2"); await act(async () => waiting[0].bad("timeout")); await v.wait();
  await v.type("0.2"); await chip(2); await v.type("abc"); await chip(1);
  assert.doesNotMatch(v.state(), /timeout/);
  await act(async () => waiting[1].ok()); await v.wait();
  assert.deepEqual([waiting.length, shown(v), /Pale line: before/.test(v.state())], [2, "50", true]);
  // Zwei Wünsche, der zweite wird zu Unfug: Der erste gilt weiter
  ({ v, waiting, chip } = await start());
  await v.type("0.2"); await chip(2); await v.type("5"); await v.type("abc"); await chip(1);
  await act(async () => waiting[0].ok()); await v.wait();
  assert.deepEqual([shown(v), v.$(".plot-svg").hasAttribute("data-stale")], ["50", false]);
  // Pfeiltasten: Die Pause läuft noch, wenn das zweite Feld Unfug bekommt
  ({ v, waiting, chip } = await start());
  await act(async () => v.range().dispatchEvent(new window.KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true })));
  await act(async () => { Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set.call(v.range(), "100"); for (const type of ["input", "change"]) v.range().dispatchEvent(new window.Event(type, { bubbles: true })); });
  await chip(2); await v.type("abc"); await chip(1); await v.wait();
  assert.deepEqual(waiting.map((w) => w.c), [0.2]);
});
