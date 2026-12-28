import React, { useCallback, useMemo, useRef, useState } from "react";
import ExportPngButton from "./components/ExportPngButton";
import ExpandButton, { useCanExpand } from "./components/ExpandButton";
import { fileEntries } from "./components/PanelFooter";
import ContinueRow from "./components/ContinueRow";
import PlotFigure from "./components/PlotFigure";
import { Facts, Panel, PanelFoot, PanelHead, PanelState } from "./components/Panel";
import { useModelContextReport } from "./ModelContext";
import { tlcFollowUps } from "./utils/followUps.js";
import { genericContext } from "./utils/modelContext.js";
import { canUseTool } from "./utils/remoteTools.js";
import { SelectChips, SelectionStatus, useEscape } from "./components/Selection";
import { cleanNote, toggled } from "./utils/selection.js";
import { drawRings, fmtRf, listSpots, locateSpots, same, spotAt, tlcStatus } from "./utils/tlcSpots.js";
import { HIGHLIGHT_COLOR } from "./protein/viewTools.js";

// W22: Die Rf-Zeile trägt die Flecken als Knöpfe statt als Text; ein Klick auf den Fleck in der Platte tut dasselbe.
// Ein Fleck, der wie seine Bahn heißt („Edukt“ auf der Bahn „Edukt“), braucht den
// Namen nicht noch einmal — sonst „Edukt: 0.30 Edukt“ (Desktop-Befund 14.11.2026).
const spotLabel = (s) => fmtRf(s.rf) + (s.label && !same(s.label, s.lane) ? ` ${s.label}` : "");

export default function TlcView({ data }) {
  const spots = useMemo(() => listSpots(data.lanes), [data]);
  const [picked, setPicked] = useState({ data, ids: [], note: "" });
  const [hover, setHover] = useState(null);
  const places = useRef(null);
  const ids = picked.data === data ? picked.ids : [];
  const note = ids.length && picked.data === data ? picked.note : "";
  const chosen = useMemo(() => ids.map((id) => spots.find((s) => s.id === id)).filter(Boolean), [spots, ids.join()]); // eslint-disable-line react-hooks/exhaustive-deps
  const pick = (next) => setPicked({ data, ids: next, note: next.length ? note : "" });
  const status = tlcStatus(chosen);
  const own = cleanNote(note);
  // Ringe, Maßlinie und eigene Beschriftung ins eingesetzte SVG; data.svg (Export, Datei) bleibt, wie es ist
  const decorate = useCallback((svgEl) => {
    places.current = locateSpots(svgEl, data.lanes);
    const at = (id) => spots.findIndex((s) => s.id === id);
    drawRings(svgEl, places.current, { picked: chosen.map((s) => at(s.id)), preview: at(hover), color: HIGHLIGHT_COLOR,
      delta: chosen.length === 2 ? `ΔRf ${fmtRf(Math.abs(chosen[0].rf - chosen[1].rf))}` : "", note: own });
  }, [data, spots, chosen, hover, own]);
  const pickAt = (point) => {
    const i = spotAt(places.current, point);
    if (i >= 0) pick(toggled(ids, spots[i].id));
  };
  useEscape(ids.length > 0, () => pick([]));
  const { flush } = useModelContextReport(genericContext("tlc", data) + (chosen.length
    ? `\nSelected by the user: ${chosen.slice(0, 40).map((s) => `Rf ${fmtRf(s.rf)}${s.label ? ` "${s.label}"` : ""} in lane "${s.lane}"`).join("; ")}`
      + `${chosen.length === 2 ? ` (${status})` : ""}${own ? `, labelled "${own}"` : ""}` : ""), data.name || "tlc");
  const conditions = [
    data.solvent && `Mobile phase: ${data.solvent}`,
    data.detection && `Detection: ${data.detection}`,
  ]
    .filter(Boolean)
    .join(" · ");
  const lanes = data.lanes || [];
  const canExpand = useCanExpand();
  const title = data.name || "TLC plate";
  const subtitle = conditions || "Schematic plate, drawn from the given Rf values";

  if (!data.svg) {
    return (
      <Panel kind="tlc" className="plot-panel">
        <PanelHead title={title} subtitle={subtitle} />
        <PanelState kind="empty" message="No TLC data available." />
      </Panel>
    );
  }

  // Rf-Werte als Kernwert-Zeile (Spezifikation §5.9): Bahn als Etikett, Werte 15/400, keine Mono-Schrift.
  const rf = lanes.map((lane, i) => ({ key: `${i}:${lane.name}`, label: lane.name, value: (lane.spots || []).length === 0 ? "—" : (
    <SelectChips label={`Spots in lane ${lane.name}`} color={HIGHLIGHT_COLOR} separator=" · " selected={ids}
      items={spots.filter((s) => s.laneIndex === i).map((s) => ({ id: s.id, label: spotLabel(s) }))}
      onToggle={(id) => pick(toggled(ids, id))} onPreview={setHover} />
  ) }));
  return (
    <Panel kind="tlc" fill className="plot-panel">
      <PanelHead title={title} subtitle={subtitle} expand={canExpand ? <ExpandButton /> : null} />
      <PlotFigure svg={data.svg} kind="tlc" decorate={decorate} onPick={pickAt} />
      <Facts items={rf} className="tlc-rf" />
      {spots.length > 0 && (
        <SelectionStatus text={status} hint={spots.length > 1 ? "Pick a spot, or two to compare them" : "Pick the spot to ask about it"} color={HIGHLIGHT_COLOR}
          note={{ value: note, set: (text) => setPicked({ data, ids, note: text }) }} onClear={() => pick([])} />
      )}
      <ContinueRow actions={tlcFollowUps(data, chosen, note)} flush={flush} />
      <PanelFoot files={fileEntries(data.files)}>
        <ExportPngButton svg={data.svg} filename={data.name || "tlc"} size="sm"
          allowServerSave={canUseTool(data, "save_png")} />
      </PanelFoot>
    </Panel>
  );
}
