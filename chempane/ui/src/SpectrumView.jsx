import React from "react";
import ExportPngButton from "./components/ExportPngButton";
import ExpandButton, { useCanExpand } from "./components/ExpandButton";
import { fileEntries } from "./components/PanelFooter";
import ContinueRow from "./components/ContinueRow";
import PlotFigure from "./components/PlotFigure";
import { Panel, PanelFoot, PanelHead, PanelState } from "./components/Panel";
import { useModelContextReport } from "./ModelContext";
import { SPECTRUM_NAMES, spectrumFollowUps } from "./utils/followUps.js";
import PlotSelection, { usePlotSelection } from "./components/PlotSelection";
import { genericContext } from "./utils/modelContext.js";
import { canUseTool } from "./utils/remoteTools.js";

// Ablesung und Banden stehen in Statuszeile, Satz und Kontext, wie bei den Kurven (PlotView). MS trägt keine
// Kurvendaten (nur Balken): Dort gibt es nur die benannten Peaks (W23).
export default function SpectrumView({ data }) {
  const selection = usePlotSelection(data);
  const { flush } = useModelContextReport(genericContext("spectrum", data) + selection.context, data.name || "spectrum");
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
      <PlotFigure svg={data.svg} kind="spectrum" {...selection.figure} />
      <PlotSelection selection={selection} />
      <ContinueRow actions={spectrumFollowUps(data, selection.point, selection.note, selection)} flush={flush} />
      <PanelFoot files={fileEntries(data.files)}>
        <ExportPngButton svg={data.svg} filename={data.name || "spectrum"} size="sm"
          allowServerSave={canUseTool(data, "save_png")} />
      </PanelFoot>
    </Panel>
  );
}
