// Werte an einer Kurve ändern (W27): Zahl ↔ Regler, Argumente, Warteschlange, Zahlenvergleich und Sätze.
import assert from "node:assert/strict";
import { test } from "node:test";
import { changedFields, changeFollowUps, comparison, fieldId, fieldsOf, fromSlider, inputsContext, isCut, parseNumber, redrawQueue, slider, withValues } from "./plotInputs.js";

const LOG = { name: "c_acid", symbol: "c(acid)", label: "Acid concentration", unit: "mol/L", min: 0.01, max: 10, log: true };
const PKA = (index) => ({ name: "pka_values", index, symbol: `pKa${index + 1}`, label: `pKa${index + 1}`, min: 0, max: 14, step: 0.01 });
const ARGS = { substance: "Citric acid", pka_values: [3.13, 4.76], c_acid: 0.1 };
const points = (list) => `<svg><desc id="chempane-points">${JSON.stringify({ v: 1, plot: "x", points: list })}</desc></svg>`;
const point = (id, label, text, kind) => ({ id, label, text, kind, at: [1, 1] });

test("Zahlen: Komma, Punkt, Exponent, echtes Minus; alles andere ist keine", () => {
  for (const [text, value] of [["0,2", 0.2], ["0.2", 0.2], ["1e-9", 1e-9], ["1E3", 1000], [" .5 ", 0.5], ["5.", 5], ["−0.1", -0.1], ["+2", 2], [0.25, 0.25]]) assert.equal(parseNumber(text), value, String(text));
  for (const text of ["", " ", "abc", "1,000,5", "1.2.3", "1 2", "0x10", "Infinity", "NaN", "1e999", "--1", "e5", "5 mL"]) assert.equal(parseNumber(text), null, text);
});

test("Komma mit drei Ziffern dahinter: 1,000 kann tausend heißen und wird nicht als 1 gerechnet", () => {
  for (const text of ["1,000", "12,500", "-1,000", "1,125", "1,000e3"]) assert.equal(parseNumber(text), null, text);
  for (const [text, value] of [["0,125", 0.125], ["1,25", 1.25], ["1,0000", 1], ["1.000", 1], ["1000", 1000], ["1000,125", 1000.125]]) assert.equal(parseNumber(text), value, text);
});

test("Logarithmischer Regler: jede Stufe hat zwei gültige Ziffern und findet sich selbst wieder", () => {
  const s = slider(LOG, 0.1);
  assert.deepEqual([s.min, s.max, s.step], [0, 270, 1]);
  for (let pos = s.min; pos <= s.max; pos++) {
    const v = fromSlider(LOG, pos);
    assert.equal(v, Number(v.toPrecision(2)), String(v));
    assert.equal(slider(LOG, v).value, pos);
  }
  assert.deepEqual([0, 90, 180, 270].map((p) => fromSlider(LOG, p)), [0.01, 0.1, 1, 10]);
});

test("Regler über sehr kleine und sehr große Bereiche bleibt genau", () => {
  for (const e of [-300, -9, -3, 3, 200]) {
    const f = { ...LOG, min: Number(`1e${e}`), max: Number(`1e${e + 3}`) };
    assert.equal(fromSlider(f, 90), Number(`1e${e + 1}`));
    assert.equal(slider(f, f.max).value, 270);
  }
});

test("Ein Wert außerhalb weitet den Regler, statt am Ende zu kleben", () => {
  assert.equal(slider(LOG, 100).max, 360);
  assert.equal(slider(LOG, 100).value, 360);
  assert.equal(slider(LOG, 0.001).min, -90);
  assert.equal(slider(PKA(0), -3).min, -3);
  assert.equal(slider(PKA(0), 20).max, 20);
  // 0 und Negatives haben auf der logarithmischen Skala keinen Platz: Anschlag links, kein NaN
  for (const v of [0, -1]) assert.equal(slider(LOG, v).value, 0);
});

test("Linearer Regler ohne Rundungsreste", () => {
  assert.equal(fromSlider(PKA(0), 0.1 + 0.2), 0.3);
  assert.equal(fromSlider(PKA(0), "4.76"), 4.76);
});

test("Argumente: Liste, Skalar, Ersetztes nur bei echter Änderung", () => {
  const fields = [LOG, PKA(0), PKA(1)];
  const next = withValues(ARGS, fields, { c_acid: 0.2, "pka_values[1]": 5 });
  assert.deepEqual(next, { substance: "Citric acid", pka_values: [3.13, 5], c_acid: 0.2 });
  assert.deepEqual(ARGS.pka_values, [3.13, 4.76]);
  const pk = { vd_l: 40, ke_per_h: 0.15, clearance_l_per_h: 6 }, ke = { name: "ke_per_h", replaces: ["clearance_l_per_h"] };
  assert.deepEqual(withValues(pk, [ke], { ke_per_h: 0.15 }), pk);
  assert.deepEqual(withValues(pk, [ke], { ke_per_h: 0.3 }), { vd_l: 40, ke_per_h: 0.3 });
  // Keine Zahl (undefined): Der alte Wert gilt weiter
  assert.deepEqual(withValues(ARGS, fields, { c_acid: undefined }), ARGS);
});

test("Nur brauchbare Felder; alte Chats haben keine", () => {
  assert.deepEqual(fieldsOf({ svg: "<svg/>" }), []);
  assert.deepEqual(fieldsOf({ inputs: {} }), []);
  const ok = { inputs: { tool: "t", arguments: ARGS, fields: [LOG, PKA(0), PKA(5), { ...LOG, min: 0 }, { ...PKA(0), step: 0 }, { ...LOG, name: "fehlt" }, null] } };
  assert.deepEqual(fieldsOf(ok).map(fieldId), ["c_acid", "pka_values[0]"]);
});

// --- Warteschlange -------------------------------------------------------------------------------------

function queue() {
  const calls = [], log = [];
  const q = redrawQueue({
    call: (args) => new Promise((resolve, reject) => calls.push({ args, ok: () => resolve(`Kurve ${args}`), bad: () => reject(new Error(`Fehler ${args}`)) })),
    show: (data) => log.push(data), fail: (e) => log.push(e.message),
  });
  return { q, calls, log, flush: () => new Promise((r) => setTimeout(r)) };
}

test("Höchstens ein Aufruf unterwegs, nachgeholt wird nur der letzte", async () => {
  const { q, calls, log, flush } = queue();
  for (let i = 1; i <= 10; i++) q.ask(i);
  assert.equal(calls.length, 1);
  calls[0].ok(); await flush();
  assert.deepEqual(calls.map((c) => c.args), [1, 10]);
  assert.deepEqual(log, []); // die 1 wollte niemand mehr
  calls[1].ok(); await flush();
  assert.deepEqual(log, ["Kurve 10"]);
});

test("Zurück auf den laufenden Wert: kein zweiter Aufruf", async () => {
  const { q, calls, log, flush } = queue();
  q.ask(1); q.ask(2); q.ask(1);
  calls[0].ok(); await flush();
  assert.equal(calls.length, 1);
  assert.deepEqual(log, ["Kurve 1"]);
});

test("Nach drop kommt eine späte Antwort nicht mehr an, liegt aber bereit", async () => {
  const { q, calls, log, flush } = queue();
  q.keep(0, "Claude"); q.ask(1); q.ask(2); q.drop();
  calls[0].ok(); await flush();
  assert.deepEqual([calls.length, log], [1, []]);
  q.ask(1); q.ask(0);
  assert.deepEqual([calls.length, log], [1, ["Kurve 1", "Claude"]]);
});

test("Ein Fehler wird gemeldet, nicht gemerkt und nicht von selbst wiederholt", async () => {
  const { q, calls, log, flush } = queue();
  q.ask(1); calls[0].bad(); await flush();
  assert.deepEqual([calls.length, log], [1, ["Fehler 1"]]);
  q.ask(1); calls[1].ok(); await flush();
  assert.deepEqual(log, ["Fehler 1", "Kurve 1"]);
  // Der Fehler eines überholten Wunsches interessiert nicht, der nächste läuft trotzdem
  q.ask(3); q.ask(4); calls[2].bad(); await flush(); calls[3].ok(); await flush();
  assert.deepEqual(log.slice(2), ["Kurve 4"]);
});

// --- Vergleich und Sätze ---------------------------------------------------------------------------------

test("Jeder Name steht einmal, der Punkt geht vor dem Kernwert", () => {
  const curve = (c, t, auc) => ({ svg: points([point("cmax", "Cmax", `${c} mg/L at ${t} h`, "cmax")]), notes: ["t½ = 4.62 h · CL = 6 L/h", `Cmax = ${c} mg/L at tmax = ${t} h · AUC = ${auc} mg·h/L`] });
  assert.deepEqual(comparison(curve(7.43, 1.98, 66.7), curve(3.68, 6.67, 60)), [
    { label: "Cmax", from: "7.43 mg/L at 1.98 h", to: "3.68 mg/L at 6.67 h" }, { label: "AUC", from: "66.7 mg·h/L", to: "60 mg·h/L" }]);
});

test("Das Wichtigste zuerst: Ergebnis, Abgeleitetes, Pufferpunkt, zuletzt der selbst gesetzte Wert", () => {
  const before = { svg: points([point("b", "Buffer point", "12.5 mL", "buffer"), point("ep1", "EP", "25 mL", "equivalence")]), notes: ["t½ = 4 h · Vd = 40 L", "Cmax,ss = 11 mg/L"] };
  const after = { svg: points([point("b", "Buffer point", "25 mL", "buffer"), point("ep1", "EP", "50 mL", "equivalence")]), notes: ["t½ = 8 h · Vd = 80 L", "Cmax,ss = 9 mg/L"] };
  assert.deepEqual(comparison(before, after, [{ f: { symbol: "Vd", label: "Volume of distribution" } }]).map((c) => c.label), ["EP", "Cmax,ss", "t½", "Buffer point", "Vd"]);
});

test("Ein Punkt, der verschwindet oder dazukommt, steht als none da", () => {
  const one = { svg: points([point("ec50", "EC50", "10 nM", "ec50")]), notes: [] };
  const two = { svg: points([point("ec50", "EC50", "10 nM", "ec50"), point("s", "EC50 with antagonist", "110 nM", "ec50")]), notes: [] };
  assert.deepEqual(comparison(one, two), [{ label: "EC50 with antagonist", from: "none", to: "110 nM" }]);
  assert.deepEqual(comparison(two, one), [{ label: "EC50 with antagonist", from: "110 nM", to: "none" }]);
  assert.deepEqual(comparison(one, one), []);
});

test("Reicht die alte Kurve weiter als die neue Achse?", () => {
  const axes = (x, y) => ({ x: { lim: x }, y: { lim: y } }), old = { series: [{ x: [0, 10], y: [0, 7] }] };
  assert.equal(isCut([axes([0, 10], [0, 7]), old]), false);
  for (const a of [axes([0, 10], [0, 4]), axes([0, 5], [0, 7]), axes([1, 10], [0, 7])]) assert.equal(isCut([a, old]), true);
  assert.equal(isCut([]), false);
  assert.equal(isCut([null, old]), false);
});

test("Kontext und Fragen nennen die Änderung nur, wenn es eine gibt", () => {
  const fields = [LOG, PKA(0), PKA(1)], now = { ...ARGS, c_acid: 0.2 };
  const data = { name: "Citric acid", inputs: { arguments: now }, notes: ["Start: pH 2.1"] }, ask = [{ id: "explain", label: "Explain", text: "Explain it." }];
  const changes = changedFields(fields, ARGS, now);
  const context = inputsContext(data, fields, changes);
  assert.match(context, /The user changed c_acid from 0\.1 to 0\.2 mol\/L in the panel\./);
  assert.match(context, /c_acid 0\.2 mol\/L, pka_values\[0\] 3\.13, pka_values\[1\] 4\.76/);
  assert.match(context, /Recomputed values: Start: pH 2\.1/);
  const [change, explain] = changeFollowUps(ask, data, changes, [{ label: "EP", from: "25 mL", to: "50 mL" }]);
  assert.equal(change.text, 'In the plot "Citric acid" I changed Acid concentration from 0.1 to 0.2 mol/L in the panel. This moved EP: 25 mL → 50 mL. Explain why the curve changes this way.');
  assert.equal(explain.text, "Explain it. (In the panel I changed Acid concentration from 0.1 to 0.2 mol/L.)");
  assert.equal(inputsContext(data, fields, []), "");
  assert.equal(changeFollowUps(ask, data, [], []), ask);
});
