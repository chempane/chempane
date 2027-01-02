import React, { useEffect, useId, useMemo, useRef, useState } from "react";
import { useAppBridge } from "../AppContext";
import { Button } from "./Panel";
import { SelectChips } from "./Selection";
import { useNarrow } from "./PlotSelection";
import { HIGHLIGHT_COLOR } from "../protein/viewTools.js";
import { parseReadout } from "../utils/plotReadout.js";
import { canUseTool } from "../utils/remoteTools.js";
import { extractToolError, loadToolData } from "../utils/toolData.js";
import { changedFields, comparison, fieldId, fieldsOf, fromSlider, isCut, parseNumber, readField, redrawQueue, slider, withUnit, withValues } from "../utils/plotInputs.js";

// Werte an einer Kurve ändern (W27). Gerechnet wird am Server, höchstens ein Aufruf unterwegs; beim Ziehen ändert sich
// nur die Zahl, und die Kurve wird blass, bis sie zu den Werten passt. Alle Felder stehen als Knöpfe mit ihrem Wert da,
// einer davon ist offen: So bleibt die Kurve auch bei 360 px neben dem Regler sichtbar.

// Die Zahlen einer Kurve aus dem SVG-Text, ohne es einzusetzen
const readoutOf = (svg) => parseReadout(new DOMParser().parseFromString(svg, "image/svg+xml"));

const PAUSE = 600; // ms Ruhe, bis Pfeiltasten am Regler rechnen lassen

// Getippte Texte → Werte; was keine Zahl ist, bleibt draußen
const numbers = (texts) => {
  const values = {};
  for (const id in texts) values[id] = parseNumber(texts[id]) ?? undefined;
  return values;
};

/** Zustand für PlotView: `data` ist die gezeigte Kurve, `initial` die von Claude. */
export function usePlotInputs(initial) {
  const app = useAppBridge();
  const fields = useMemo(() => fieldsOf(initial), [initial]);
  const { tool, arguments: base } = initial.inputs || {};
  // Lokal schreibt das Werkzeug Dateien; redraw_plot zeichnet nur. Gehostet schreibt keines.
  const name = initial.remote ? tool : "redraw_plot";
  const [state, setState] = useState({});
  const mine = (old) => (old.of === initial ? old : { of: initial, texts: {} });
  const { texts, shown, busy, error, at, open, picked } = mine(state);
  const set = (patch) => setState((old) => ({ ...mine(old), ...patch }));
  const timer = useRef(0);
  const recent = useRef([]); // Felder in der Reihenfolge ihrer letzten Änderung
  const queue = useMemo(() => {
    const q = redrawQueue({
      call: async (args) => {
        const result = await app.callServerTool({ name, arguments: initial.remote ? args : { tool, arguments: args } });
        const refused = extractToolError(result);
        if (refused) throw new Error(refused);
        const data = await loadToolData(app, result);
        if (!data?.svg || !data.inputs) throw new Error("The server sent no curve.");
        return data;
      },
      show: (data) => set({ shown: data, busy: false }),
      fail: (e) => set({ busy: false, error: e?.message || "The curve could not be redrawn." }),
    });
    q.keep(base, initial);
    return q;
  }, [app, initial]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => { clearTimeout(timer.current); queue.drop(); recent.current = []; }, [queue]);

  const data = shown || initial;
  const wanted = (from) => withValues(base, fields, numbers(from));
  // Nur die Felder vergleichen: Claude Desktop sortiert die Schlüssel der Argumente um, ihr JSON-Text ist dann nie gleich
  const isStale = (from) => changedFields(fields, wanted(from), data.inputs?.arguments || {}).length > 0;
  const stale = isStale(texts);
  // axes: Claudes Kurve kommt blass unter die geänderte, auf deren Achsen
  const [changes, axes, compared] = useMemo(() => {
    if (data === initial) return [[], [], []];
    const list = changedFields(fields, base, data.inputs.arguments);
    return [list, [data, initial].map((d) => readoutOf(d.svg)), comparison(initial, data, list)];
  }, [initial, data]); // eslint-disable-line react-hooks/exhaustive-deps

  const redraw = (from, id, resumed) => {
    clearTimeout(timer.current);
    if (parseNumber(from[id]) === null) { set({ error: "Enter one number, for example 0.25 or 1e-9.", at: id }); return; }
    // Erst den Zustand, dann fragen: Ein schon gerechneter Stand meldet sich sofort zurück
    set({ at: id, error: "", busy: true });
    queue.ask(wanted(from), resumed);
  };
  return {
    fields: app && canUseTool(initial, name) ? fields : [], data, changes, stale, busy, error, at, open, picked, compared, axes, cut: isCut(axes),
    valueOf: (f) => numbers(texts)[fieldId(f)] ?? readField(base, f),
    text: (f) => texts[fieldId(f)] ?? String(readField(base, f)),
    toggle: () => set({ open: !open }),
    pick(id) {
      // Was keine Zahl war, weicht beim Wechsel dem Wert der gezeigten Kurve; ein Satz des Servers bleibt stehen
      const f = fields.find((x) => fieldId(x) === at);
      const bad = f && at in texts && parseNumber(texts[at]) === null;
      if (!bad) { set({ picked: id }); return; }
      const next = { ...texts, [at]: String(readField(data.inputs.arguments, f)) };
      set({ picked: id, error: "", texts: next });
      // change() hat auch den Aufruf für die übrigen Felder verworfen: Ihr Stand gilt weiter, samt schon erfolgter Ablehnung
      recent.current = recent.current.filter((x) => x !== at);
      const last = recent.current.at(-1);
      if (last && isStale(next)) redraw(next, last, true);
    },
    // when: "drag" nur zeigen · "pause" nach einer Ruhe rechnen · "now" sofort
    change(f, text, when) {
      const id = fieldId(f), next = { ...texts, [id]: text };
      clearTimeout(timer.current);
      // Was noch wartet oder unterwegs ist, galt dem vorigen Wert
      queue.drop();
      recent.current = [...recent.current.filter((x) => x !== id), id];
      set({ texts: next, error: "", at: id, busy: false });
      if (when === "now") redraw(next, id);
      if (when === "pause") timer.current = setTimeout(redraw, PAUSE, next, id);
    },
    commit: (f) => { if (fieldId(f) in texts) redraw(texts, fieldId(f)); },
    reset() {
      clearTimeout(timer.current);
      queue.drop();
      recent.current = [];
      set({ texts: {}, shown: null, busy: false, error: "" });
    },
  };
}

function FieldControl({ inputs, f }) {
  const id = useId();
  const range = useRef(null), narrow = useNarrow();
  const keyed = useRef(true); // ohne Zeiger (Tasten, Bedienungshilfen) erst nach einer Pause rechnen
  const latest = useRef(null);
  const value = inputs.valueOf(f), at = slider(f, value);
  latest.current = (pos) => inputs.change(f, String(fromSlider(f, pos)), keyed.current ? "pause" : "now");
  useEffect(() => {
    // Reacts onChange hört auf `input`; das Loslassen meldet nur das echte change
    const el = range.current, released = () => latest.current(Number(el.value));
    el.addEventListener("change", released);
    return () => el.removeEventListener("change", released);
  }, []);
  const wrong = inputs.error && inputs.at === fieldId(f);
  return (
    <div className="input-control">
      <label htmlFor={id}>{f.label}</label>
      <input ref={range} type="range" min={at.min} max={at.max} step={at.step} value={at.value} aria-label={f.label} aria-valuetext={withUnit(value, f)}
        onPointerDown={() => { keyed.current = false; }} onKeyDown={() => { keyed.current = true; }}
        // Zurück auf den Anfang gezogen meldet der Browser kein change
        onPointerUp={() => inputs.commit(f)}
        onChange={(e) => inputs.change(f, String(fromSlider(f, Number(e.target.value))), "drag")} />
      <input id={id} className="selection-note" type="text" inputMode="decimal" autoComplete="off" value={inputs.text(f)} aria-invalid={wrong ? true : undefined}
        aria-describedby={`${id}-state`} onChange={(e) => inputs.change(f, e.target.value, "drag")} onBlur={() => { if (!inputs.error) inputs.commit(f); }}
        onKeyDown={(e) => { if (e.key === "Enter") inputs.commit(f); }} />
      <span className="input-unit">{f.unit}</span>
      <div className="input-foot">
        <p id={`${id}-state`} className={inputs.error ? "is-error" : undefined} role="status">{stateText(inputs, narrow)}</p>
        <Button disabled={!inputs.stale && !inputs.changes.length && !inputs.error} onClick={inputs.reset}>Reset</Button>
      </div>
    </div>
  );
}

function stateText({ error, busy, stale, changes, compared, cut }, narrow) {
  if (error) return error;
  if (busy) return "Redrawing…";
  if (stale) return "The curve still shows the old value";
  if (!changes.length) return "Drag or type a value to redraw the curve";
  // Ändert sich keine genannte Zahl (Emax), steht dort der geänderte Wert selbst
  const list = compared.length ? compared : changes.map(({ f, from, to }) => ({ label: f.symbol, from, to: withUnit(to, f) }));
  return [...list.slice(0, narrow ? 1 : 2).map((c) => `${c.label} ${c.from} → ${c.to}`), `Pale line: before${cut ? ", cut off at the axis" : ""}`].join(" · ");
}

/** Schalter für die Zeile unter der Kurve. */
export function InputsToggle({ inputs }) {
  if (!inputs.fields.length) return null;
  return (
    <Button className="plot-toggle" icon={inputs.open ? "chevron-down" : "chevron-right"} aria-expanded={Boolean(inputs.open)} onClick={inputs.toggle}>Change values</Button>
  );
}

export default function PlotInputs({ inputs }) {
  const { fields } = inputs;
  if (!inputs.open || !fields.length) return null;
  const f = fields.find((x) => fieldId(x) === inputs.picked) || fields[0];
  const changed = new Set(inputs.changes.map((c) => fieldId(c.f)));
  return (
    <section className="select-panel plot-select plot-inputs" aria-label="Change values">
      <SelectChips label="Values of this curve" limit={20} selected={[fieldId(f)]} color={HIGHLIGHT_COLOR} onToggle={inputs.pick}
        items={fields.map((x) => ({ id: fieldId(x), label: `${changed.has(fieldId(x)) ? "• " : ""}${x.symbol}`, detail: withUnit(inputs.text(x), x) }))} />
      <FieldControl key={fieldId(f)} inputs={inputs} f={f} />
    </section>
  );
}
