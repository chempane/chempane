import React, { useCallback, useState } from "react";
import ExportPngButton from "./components/ExportPngButton";
import ExpandButton, { useCanExpand } from "./components/ExpandButton";
import { fileEntries } from "./components/PanelFooter";
import ContinueRow from "./components/ContinueRow";
import PlotFigure from "./components/PlotFigure";
import PlotInputs, { InputsToggle, usePlotInputs } from "./components/PlotInputs";
import PlotSelection, { usePlotSelection } from "./components/PlotSelection";
import { Button, Facts, Hint, Panel, PanelFoot, PanelHead, PanelState } from "./components/Panel";
import { useModelContextReport } from "./ModelContext";
import { plotFollowUps } from "./utils/followUps.js";
import { canUseTool } from "./utils/remoteTools.js";
import { changeFollowUps, drawGhost, inputsContext, noteFacts } from "./utils/plotInputs.js";
import { READOUT_ID } from "./utils/plotReadout.js";
import { genericContext } from "./utils/modelContext.js";

// Notizen tragen Markdown-Fettdruck (**4.616**) — für Claude und die Exportdatei; das
// Panel setzt ihn als <strong> statt die Sterne zu zeigen (Etappe 5). Nur Paare, ein
// einzelnes Sternchen bleibt Text.
export function noteParts(note) {
  return String(note ?? "").split(/\*\*(.+?)\*\*/g)
    .map((text, i) => (i % 2 ? <strong key={i}>{text}</strong> : text));
}

/** Notizen → { facts: [{label, value}], sentences: [note] } */
export function splitNotes(notes) {
  const facts = [];
  const sentences = [];
  for (const note of notes || []) {
    const found = noteFacts(note);
    if (found) for (const { label, value } of found) facts.push({ label, value: noteParts(value), key: `${facts.length}:${label}` });
    else sentences.push(note);
  }
  return { facts, sentences };
}

export default function PlotView({ data: initial }) {
  const inputs = usePlotInputs(initial), { data, changes } = inputs;
  const selection = usePlotSelection(data, initial);
  const { flush } = useModelContextReport(genericContext("plot", data) + inputsContext(data, inputs.fields, changes) + selection.context, data.name || "plot");
  const { axes } = inputs, { decorate } = selection.figure;
  const draw = useCallback((svgEl) => { drawGhost(svgEl, axes); decorate(svgEl); }, [axes, decorate]);
  const [expandedFor, setExpandedFor] = useState(null);
  const expanded = expandedFor === initial;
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
  // Die Knöpfe der benannten Punkte (W23) kosten neben offenen Werten zwei Zeilen mehr.
  const lines = show ? (facts.length ? 1 : 0) + sentences.length + (selection.block && !fold ? 2 : 0) : 0;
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
      <PlotFigure svg={data.svg} {...selection.figure} decorate={draw} stale={inputs.stale} />
      <PlotSelection selection={selection} tight={Boolean(data.notes?.length)} aside={<><InputsToggle inputs={inputs} />{fold && (
        <Button className="plot-toggle" icon={expanded ? "chevron-down" : "chevron-right"}
          aria-expanded={expanded} onClick={() => setExpandedFor(expanded ? null : initial)}>
          Key values ({data.notes.length})
        </Button>
      )}</>} />
      <PlotInputs inputs={inputs} />
      {fold ? expanded && <div className="plot-values"><div className="plot-values-list">{notes}</div></div> : notes}
      <ContinueRow actions={changeFollowUps(plotFollowUps(data, selection), data, changes, inputs.compared)} flush={flush} />
      <PanelFoot files={fileEntries(data.files)}>
        <ExportPngButton svg={data.svg} filename={data.name || "plot"} size="sm"
          allowServerSave={canUseTool(data, "save_png")} />
      </PanelFoot>
    </Panel>
  );
}
