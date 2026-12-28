import React, { useCallback, useState } from "react";
import ExportPngButton from "./components/ExportPngButton";
import ExpandButton, { useCanExpand } from "./components/ExpandButton";
import { fileEntries } from "./components/PanelFooter";
import ContinueRow from "./components/ContinueRow";
import PlotFigure from "./components/PlotFigure";
import { Panel, PanelFoot, PanelHead, PanelState } from "./components/Panel";
import { useModelContextReport } from "./ModelContext";
import { SPECTRUM_NAMES, spectrumFollowUps } from "./utils/followUps.js";
import { SelectionStatus, useEscape } from "./components/Selection";
import { READOUT_ID } from "./utils/plotReadout.js";
import { cleanNote } from "./utils/selection.js";
import { genericContext } from "./utils/modelContext.js";
import { canUseTool } from "./utils/remoteTools.js";

// W22: Die festgehaltene Ablesung steht in Statuszeile, Satz und Kontext, wie bei den Kurven (PlotView).
// MS trägt keine Kurvendaten (nur Balken): Dort gibt es nichts festzuhalten und keine Statuszeile.
export default function SpectrumView({ data }) {
  const [reading, setReading] = useState(null); // { data, text, release }
  const [noted, setNoted] = useState({ data: null, text: "" });
  // PlotFigure löst den Punkt auch selbst (erneuter Klick, Escape auf der Kurve); die Beschriftung galt ihm und geht mit.
  const mark = useCallback((text, release) => {
    setReading(text ? { data, text, release } : null);
    if (!text) setNoted({ data: null, text: "" });
  }, [data]);
  const held = reading?.data === data ? reading : null;
  const point = held?.text || "";
  const note = point && noted.data === data ? noted.text : "";
  const clear = () => held?.release();
  useEscape(Boolean(point), clear);
  const { flush } = useModelContextReport(genericContext("spectrum", data)
    + (point ? `\nSelected reading: ${point}${cleanNote(note) ? `, labelled "${cleanNote(note)}" by the user` : ""}` : ""), data.name || "spectrum");
  const typeLabel = SPECTRUM_NAMES[data.spectrum_type] || data.spectrum_type;
  const canExpand = useCanExpand();
  const title = data.name || `${typeLabel} spectrum`;
  const subtitle = `${typeLabel} · schematic, drawn from the given peak list`;

  if (!data.svg) {
    return (
      <Panel kind="spectrum" className="plot-panel">
        <PanelHead title={title} subtitle={subtitle} />
        <PanelState kind="empty" message="No spectrum data available." />
      </Panel>
    );
  }

  return (
    <Panel kind="spectrum" fill className="plot-panel">
      <PanelHead title={title} subtitle={subtitle} expand={canExpand ? <ExpandButton /> : null} />
      <PlotFigure svg={data.svg} kind="spectrum" onMark={mark} note={cleanNote(note)} />
      {data.svg.includes(`id="${READOUT_ID}"`) && (
        <SelectionStatus className="spectrum-reading" text={point} hint="Click the curve to mark a value, arrow keys move it"
          note={{ value: note, set: (text) => setNoted({ data, text }) }} onClear={clear} />
      )}
      <ContinueRow actions={spectrumFollowUps(data, point, note)} flush={flush} />
      <PanelFoot files={fileEntries(data.files)}>
        <ExportPngButton svg={data.svg} filename={data.name || "spectrum"} size="sm"
          allowServerSave={canUseTool(data, "save_png")} />
      </PanelFoot>
    </Panel>
  );
}
