import React, { useState } from "react";
import ExpandButton, { useCanExpand } from "./components/ExpandButton";
import ContinueRow from "./components/ContinueRow";
import { SelectionStatus, useEscape } from "./components/Selection";
import { Button, Hint, Panel, PanelHead } from "./components/Panel";
import { useModelContextReport } from "./ModelContext";
import { HIGHLIGHT_COLOR } from "./protein/viewTools.js";
import { calculationFollowUps } from "./utils/followUps.js";
import { genericContext } from "./utils/modelContext.js";
import { bands, equation, label, quote } from "./utils/calculation.js";

// Rechenwerkzeuge und Spektrenvorhersage (W26): Ergebnis, Warnungen, Rechenweg. Jeder Schritt ist ein Knopf; die
// Frage nennt Formel und eingesetzte Zahlen. Alle Zahlen kommen fertig vom Server, das Panel rechnet nichts.
// Regler und Eingabefelder (W27) gehören über die Schritte und brauchen ein eigenes Payload-Feld `inputs`.

const FOLD = 4; // so viele Schritte einer Gruppe stehen da, der Rest auf Wunsch

function Group({ title, steps, chosen, onPick }) {
  const [open, setOpen] = useState(false);
  const fold = steps.length > FOLD + 1;
  const shown = fold && !open ? steps.filter((s, i) => i < FOLD || s.warn || s.id === chosen) : steps;
  return (
    <section className="calc-group">
      {title && <h3 className="calc-heading">{title}</h3>}
      {shown.map((s, i) => (
        <button key={s.id} type="button" className="calc-step" data-select={s.id} aria-pressed={s.id === chosen} onClick={() => onPick(s.id)}>
          <span className="calc-label">{label(s)}</span>
          <strong className="calc-value">{s.title ? equation(s) : s.display}</strong>
          {/* Zwanzig Messungen haben eine Formel: Sie steht einmal */}
          {s.formula && s.formula !== shown[i - 1]?.formula && <span className="calc-formula">{s.formula}</span>}
          {s.substituted && <span className="calc-formula is-put">{s.substituted}</span>}
          {s.note && <span className={`calc-note${s.warn ? " is-warn" : ""}`}>{s.note}</span>}
        </button>
      ))}
      {fold && <Button className="select-more" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Show fewer" : `Show all ${steps.length}`}</Button>}
    </section>
  );
}

function CalcTable({ table, chosen, onPick }) {
  return (
    <div className="calc-table">
      <table>
        {table.title && <caption>{table.title}</caption>}
        <thead><tr>{table.columns.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
        <tbody>
          {table.rows.map((row, r) => (
            <tr key={r} data-picked={table.pick && chosen === `row${r}` ? "" : undefined} onClick={table.pick ? () => onPick(`row${r}`) : undefined}>
              {row.map((cell, c) => (
                <td key={c}>
                  {table.pick && c === 0
                    ? <button type="button" data-select={`row${r}`} aria-pressed={chosen === `row${r}`} onClick={(e) => { e.stopPropagation(); onPick(`row${r}`); }}>{cell}</button>
                    : cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function CalculationView({ data }) {
  const [state, setState] = useState(null); // { data, id }: ein neues Ergebnis beginnt ohne Auswahl
  const steps = data.steps || [], tables = data.tables || [], notes = data.notes || [];
  const id = state?.data === data ? state.id : null;
  const rows = bands(tables);
  const chosen = steps.find((s) => s.id === id) || rows.find((b) => b.id === id) || null;
  const pick = (next) => setState(next === id ? null : { data, id: next });
  useEscape(Boolean(chosen), () => setState(null));
  const { flush } = useModelContextReport(genericContext("calculation", data) + (chosen ? `\nSelected by the user: ${quote(chosen)}` : ""), data.name);
  const canExpand = useCanExpand();

  const results = (data.results || []).map((r) => steps.find((s) => s.id === r)).filter(Boolean);
  const said = results.map(equation).join(" · ");
  const groups = [];
  for (const s of steps) {
    if (groups.at(-1)?.title !== (s.group || "")) groups.push({ title: s.group || "", steps: [] });
    groups.at(-1).steps.push(s);
  }
  return (
    <Panel kind="calculation" className="calc-panel">
      <PanelHead title={data.name} expand={canExpand ? <ExpandButton /> : null} />
      {results.length > 0 && (
        <div className="calc-results" role="group" aria-label="Result">
          {results.map((s) => (
            <button key={s.id} type="button" className="calc-result" aria-pressed={s.id === id} onClick={() => pick(s.id)}>
              <span className="calc-label">{s.title || s.symbol}</span>
              <strong>{s.title ? equation(s) : s.display}</strong>
            </button>
          ))}
        </div>
      )}
      {data.headline && data.headline !== said && <p className="calc-headline">{data.headline}</p>}
      {notes.filter((n) => n.warn).map((n, i) => <Hint key={i} tone="warn" className="calc-hint">{n.text}</Hint>)}
      {tables.map((t, i) => <CalcTable key={i} table={t} chosen={id} onPick={pick} />)}
      {groups.map((g, i) => <Group key={i} {...g} chosen={id} onPick={pick} />)}
      {(steps.length > 0 || rows.length > 0) && (
        <SelectionStatus text={chosen ? chosen.status || `${label(chosen)}: ${equation(chosen)}` : ""} color={HIGHLIGHT_COLOR}
          hint={rows.length ? "Pick a band to ask about it" : "Pick a step to ask about it"} onClear={() => setState(null)} />
      )}
      {notes.filter((n) => !n.warn).map((n, i) => <Hint key={i} className="calc-hint">{n.text}</Hint>)}
      <ContinueRow actions={calculationFollowUps(data, chosen)} flush={flush} />
    </Panel>
  );
}
