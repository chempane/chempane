import React, { useState } from "react";
import ExportPngButton from "./components/ExportPngButton";
import ExpandButton, { useCanExpand } from "./components/ExpandButton";
import { fileEntries } from "./components/PanelFooter";
import ContinueRow from "./components/ContinueRow";
import PlotFigure from "./components/PlotFigure";
import { Button, Facts, Hint, Panel, PanelFoot, PanelHead, PanelState } from "./components/Panel";
import { useModelContextReport } from "./ModelContext";
import { plotFollowUps } from "./utils/followUps.js";
import { canUseTool } from "./utils/remoteTools.js";
import { READOUT_ID } from "./utils/plotReadout.js";
import { genericContext } from "./utils/modelContext.js";

// Notizen tragen Markdown-Fettdruck (**4.616**) — für Claude und die Exportdatei; das
// Panel setzt ihn als <strong> statt die Sterne zu zeigen (Etappe 5). Nur Paare, ein
// einzelnes Sternchen bleibt Text.
export function noteParts(note) {
  return String(note ?? "").split(/\*\*(.+?)\*\*/g)
    .map((text, i) => (i % 2 ? <strong key={i}>{text}</strong> : text));
}

// „t½ = 6 h · CL = 4.62 L/h“: jedes Stück „Name = Wert“ mit kurzem Namen ist ein Kernwert
// (Spezifikation §5.8: Notizen als Facts-Zeile). Ein Satz („Signal 0.47 → 4.616 (x = …)“,
// „90 % of steady state after …“) bleibt ganz — er wird ein Hinweis, nie halb zerlegt.
const FACT = /^([^=→()]{1,24}?)\s+=\s+(.+)$/;

/** Notizen → { facts: [{label, value}], sentences: [note] } */
export function splitNotes(notes) {
  const facts = [];
  const sentences = [];
  for (const note of notes || []) {
    const pieces = String(note ?? "").split(" · ").map((p) => FACT.exec(p.trim()));
    // Ein Satz nach dem Wert gehört zum Hinweis. Dezimalpunkte bleiben erlaubt.
    if (pieces.every(match => match && !/[.!?]\s+\S/.test(match[2]))) {
      for (const [, label, value] of pieces) facts.push({ label, value: noteParts(value), key: `${facts.length}:${label}` });
    } else {
      sentences.push(note);
    }
  }
  return { facts, sentences };
}

export default function PlotView({ data }) {
  const [selection, setSelection] = useState(null);
  const mark = React.useCallback(text => setSelection(text ? { data, text } : null), [data]);
  const point = selection?.data === data ? selection.text : "";
  const context = genericContext("plot", data) + (point ? "\nSelected reading: " + point : "");
  const { flush } = useModelContextReport(context, data.name || "plot");
  const actions = plotFollowUps(data) || [];
  if (point) actions.unshift({ id: "reading", label: "Explain this point", text: "Explain this reading on the current plot: " + point });
  const [expandedFor, setExpandedFor] = useState(null);
  const expanded = expandedFor === data;
  const canExpand = useCanExpand();
  if (!data.svg) {
    return (
      <Panel kind="plot" className="plot-panel">
        <PanelHead title={data.name} subtitle={data.subtitle} />
        <PanelState kind="empty" message="No diagram data available." />
      </Panel>
    );
  }

  const { facts, sentences } = splitNotes(data.notes);
  // Die Kalibriergerade hat Messpunkte statt einer kontinuierlichen Wertanzeige.
  const fold = sentences.length >= 3 && (
    data.svg.includes(`id="${READOUT_ID}"`) || data.svg.includes('id="chempane-calibration"')
  );
  const show = !fold || expanded;
  // b-graphics.css berücksichtigt die Zeilenzahl nur, wenn die Werte unter der Figur stehen.
  const lines = show ? (facts.length ? 1 : 0) + sentences.length : 0;
  const notes = show && (
    <>
      <Facts items={facts} className="plot-notes" />
      {sentences.map((note, i) => <Hint key={i} className="plot-note">{noteParts(note)}</Hint>)}
    </>
  );
  return (
    <Panel kind="plot" fill className={fold && expanded ? "plot-panel values-open" : "plot-panel"}
      style={{ "--plot-notes": lines }}>
      <PanelHead title={data.name} subtitle={data.subtitle} expand={canExpand ? <ExpandButton /> : null} />
      <PlotFigure svg={data.svg} onMark={mark} />
      {point && <output className="plot-selection" aria-label="Selected point">{point}</output>}
      {fold ? (
        <div className="plot-values">
          <Button className="plot-toggle" icon={expanded ? "chevron-down" : "chevron-right"}
            aria-expanded={expanded} onClick={() => setExpandedFor(expanded ? null : data)}>
            Key values ({data.notes.length})
          </Button>
          {expanded && <div className="plot-values-list">{notes}</div>}
        </div>
      ) : notes}
      <ContinueRow actions={actions} flush={flush} />
      <PanelFoot files={fileEntries(data.files)}>
        <ExportPngButton svg={data.svg} filename={data.name || "plot"} size="sm"
          allowServerSave={canUseTool(data, "save_png")} />
      </PanelFoot>
    </Panel>
  );
}
