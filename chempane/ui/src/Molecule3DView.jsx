import React, { useRef, useState } from "react";
import Ball3DCanvas from "./components/Ball3DCanvas";
import Formula from "./components/Formula";
import ExportPngButton from "./components/ExportPngButton";
import { canUseTool } from "./utils/remoteTools.js";
import ExpandButton, { useCanExpand } from "./components/ExpandButton";
import { fileEntries } from "./components/PanelFooter";
import { Button, Facts, Panel, PanelFoot, PanelHead, Stage, StageBar } from "./components/Panel";
import ContinueRow from "./components/ContinueRow";
import { useNarrow } from "./components/PlotSelection";
import { SelectChips, SelectionStatus, useEscape } from "./components/Selection";
import { HIGHLIGHT_COLOR } from "./protein/viewTools.js";
import { useModelContextReport } from "./ModelContext";
import { atoms3dFollowUps } from "./utils/followUps.js";
import { atomLabel, atomStatus, measure, pickAtom } from "./utils/measure3d.js";
import { genericContext } from "./utils/modelContext.js";
import { panelBackground, serializeLiveSvg } from "./utils/serializeSvg";
import { formulaOfAtoms, massOfAtoms } from "./utils/atoms3d.js";

// Chat-Einstieg für generate_3d (Spezifikation §5.11, Umbau C 17.11.2026): Kopf → StageBar
// (Hinweis, Reset view) → 3D-Bühne in voller Inhaltsbreite → Formel und Molmasse als Kernwerte
// → Fuß (SDF hinter „Files“, Export der aktuellen Drehlage). Der Viewer selbst (Ball3DCanvas)
// ist derselbe wie hinter dem 3D-Knopf im Molekülpanel. Maße: frame.css (.stage-3d) und
// styles/c-protein-3d-anki.css (.m3d-*): im Chat volle Breite × bis 720, in Fill der Rest,
// aber nie höher als breit — der übrige Platz fällt unter den Fuß, nicht neben die Kuhle.

export default function Molecule3DView({ data }) {
  const atoms = data.atoms || [];
  // Auswahl (W24): Atomnummern in der Reihenfolge des Antippens; ein neues Ergebnis beginnt leer
  const [state, setState] = useState(null);
  const [hovered, setHovered] = useState(null);
  const ids = state?.data === data ? state.ids : [];
  const pick = (id) => setState({ data, ids: pickAtom(ids, id) });
  const clear = () => setState(null);
  useEscape(ids.length > 0, clear);
  const value = measure(atoms, ids, data);
  const status = value?.status || (ids.length ? atomStatus(data, ids[0]) : "");
  const { flush } = useModelContextReport(genericContext("molecule3d", data) + (status ? `\nSelected by the user: ${status}` : ""), data.name || "molecule3d");
  const narrow = useNarrow();
  const viewer = useRef(null);
  const canExpand = useCanExpand();
  // Reset view: neu einhängen stellt die Ausgangsdrehung wieder her (samt Einblend-Drehung).
  const [turn, setTurn] = useState(0);
  // Formel und Molmasse liefert der Server aus dem RDKit-Molekül (Isotope, Ladung). Die Atomliste
  // trägt nur Elementsymbole; aus ihr wird nur noch für alte Ergebnisse ohne diese Felder gerechnet.
  const formula = data.formula || formulaOfAtoms(atoms);
  const mass = typeof data.molar_mass === "number" ? data.molar_mass : massOfAtoms(atoms);
  return (
    <Panel kind="molecule3d" fill className="m3d-panel">
      <PanelHead
        title={data.name}
        subtitle={data.subtitle || "3D conformer (ETKDG + force field)"}
        expand={canExpand ? <ExpandButton /> : null}
      />
      {/* Der Knopf trägt bewusst kein SVG: Aufrufer suchen das Modell als erstes SVG der Bühne. */}
      <StageBar
        hint="Drag to rotate · explicit hydrogens"
        right={<Button className="reset-view" onClick={() => setTurn((t) => t + 1)} title="Back to the starting rotation">Reset view</Button>}
      />
      <Stage variant="3d" ref={viewer} className="m3d-stage">
        <Ball3DCanvas key={turn} atoms={atoms} bonds={data.bonds || []} onPick={pick}
          marks={{ ids, label: (i) => atomLabel(data, i), value: value?.value, preview: hovered }} />
      </Stage>
      {atoms.length > 0 && (
        <div className="select-panel plot-select">
          <SelectChips label="Atoms" limit={narrow ? 3 : 10} color={HIGHLIGHT_COLOR} selected={ids} onToggle={pick} onPreview={setHovered}
            items={atoms.map((_, i) => ({ id: i, label: atomLabel(data, i) }))} />
          <SelectionStatus text={status} color={HIGHLIGHT_COLOR} onClear={clear}
            hint="Pick atoms in order: two give the distance, three the angle, four the torsion angle" />
        </div>
      )}
      <Facts items={[
        { label: "Formula", value: formula ? <Formula text={formula} /> : null },
        { label: "Molar mass", value: mass != null ? `${mass.toFixed(2)} g/mol` : null },
      ]} />
      <ContinueRow actions={atoms3dFollowUps(data, ids, value)} flush={flush} />
      <PanelFoot files={fileEntries(data.files)}>
        <ExportPngButton size="sm" filename={`${data.name || "molecule"}-3d`} allowServerSave={canUseTool(data, "save_png")}
          getSvg={() => serializeLiveSvg(viewer.current?.querySelector("svg"))}
          background={() => panelBackground(viewer.current)} />
      </PanelFoot>
    </Panel>
  );
}
