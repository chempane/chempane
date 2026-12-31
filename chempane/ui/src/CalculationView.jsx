import React, { useState } from "react";
import ExpandButton, { useCanExpand } from "./components/ExpandButton";
import ContinueRow from "./components/ContinueRow";
import { SelectionStatus, useEscape } from "./components/Selection";
import { Button, Panel, PanelHead } from "./components/Panel";
import { useModelContextReport } from "./ModelContext";
import { HIGHLIGHT_COLOR } from "./protein/viewTools.js";
import { calculationFollowUps } from "./utils/followUps.js";
import { genericContext } from "./utils/modelContext.js";
import { bands, equation, formula, label, quote, summary } from "./utils/calculation.js";

// Rechenwerkzeuge und Spektrenvorhersage (W26): Ergebnis, Warnungen, Rechenweg. Jeder Schritt ist ein Knopf; die
// Frage nennt Formel und eingesetzte Zahlen. Alle Zahlen kommen fertig vom Server, das Panel rechnet nichts.
// Regler und Eingabefelder (W27) gehören über die Schritte und brauchen ein eigenes Payload-Feld `inputs`.

const FOLD = 5; // so viele Schritte einer Gruppe stehen da, der Rest auf Wunsch

function Group({ title, steps, chosen, onPick }) {
  const [open, setOpen] = useState(false);
  const fold = steps.length > FOLD + 1;
  const shown = fold && !open ? steps.filter((s, i) => i < FOLD || s.warn || s.id === chosen) : steps;
  return (
    <section className="calc-group">
      {title && <h3 className="calc-heading">{title}</h3>}
      {shown.map((s, i) => (
        <button key={s.id} type="button" className="calc-step" data-select={s.id} aria-pressed={s.id === chosen} onClick={() => onPick(s.id)}>
          <span className={`calc-label${s.warn ? " is-warn" : ""}`}>{label(s)}</span>
          <strong className="calc-value">{s.title ? equation(s) : s.display}</strong>
          {/* Zwanzig Messungen haben eine Formel: Sie steht einmal */}
          <span className="calc-math">
            {s.formula && s.formula !== shown[i - 1]?.formula && <span>{formula(s)}</span>}
            {s.substituted && <span className="is-put">{s.substituted}</span>}
          </span>
          {s.note && <span className={`calc-note${s.warn ? " is-warn" : ""}`}>{s.note}</span>}
        </button>
      ))}
      {fold && <Button className="select-more" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Show fewer" : `Show all ${steps.length}`}</Button>}
    </section>
  );
}

function CalcTable({ table, chosen, onPick }) {
  const group = table.columns.indexOf("Group");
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
                  {c === group && table.notes?.[r] && <span className="calc-note">{table.notes[r]}</span>}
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
  // Der Ergebnissatz steht nur da, wenn er mehr sagt als die Werte darüber
  const more = /\d/.test(results.reduce((rest, s) => rest.replace(s.display || "", ""), data.headline || ""));
  const groups = [];
  // Ein Ergebnis ohne Rechenweg steht schon oben und ist dort wählbar
  const bare = (s) => results.includes(s) && !s.formula && !s.substituted && !s.note;
  for (const s of steps.filter((x) => !bare(x))) {
    if (groups.at(-1)?.title !== (s.group || "")) groups.push({ title: s.group || "", steps: [] });
    groups.at(-1).steps.push(s);
  }
  return (
    <Panel kind="calculation" className="calc-panel">
      <PanelHead title={data.name} expand={canExpand ? <ExpandButton /> : null} />
      {results.length > 0 && (
        <div className="calc-results" role="group" aria-label="Result">
          {results.map((s) => (
            <button key={s.id} type="button" className="calc-result" data-select={bare(s) ? s.id : undefined} aria-pressed={s.id === id} onClick={() => pick(s.id)}>
              <span className={`calc-label${s.warn ? " is-warn" : ""}`}>{s.title || s.symbol}</span>
              <strong className={s.value === undefined && s.display?.length > 16 ? "is-text" : undefined}>{s.title ? equation(s) : s.display}</strong>
            </button>
          ))}
        </div>
      )}
      {more && <p className="calc-headline">{data.headline}</p>}
      {notes.some((n) => n.warn) && <div className="calc-warnings">{notes.filter((n) => n.warn).map((n, i) => <p key={i}>{n.text}</p>)}</div>}
      {tables.map((t, i) => <CalcTable key={i} table={t} chosen={id} onPick={pick} />)}
      {groups.map((g, i) => <Group key={i} {...g} chosen={id} onPick={pick} />)}
      {(steps.length > 0 || rows.length > 0) && (
        <SelectionStatus text={chosen ? chosen.short || summary(chosen) : ""} color={HIGHLIGHT_COLOR}
          hint={rows.length ? "Pick a band to ask about it" : "Pick a result or step to ask about it"} onClear={() => setState(null)} />
      )}
      {notes.some((n) => !n.warn) && <div className="calc-notes">{notes.filter((n) => !n.warn).map((n, i) => <p key={i}>{n.text}</p>)}</div>}
      <ContinueRow actions={calculationFollowUps(data, chosen)} flush={flush} />
    </Panel>
  );
}
