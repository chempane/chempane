import React, { useCallback, useLayoutEffect, useRef, useState } from "react";
import AtomHighlights from "./AtomHighlights";
import AtomTooltip from "./AtomTooltip";
import { Stage } from "./Panel";
import { resolveHighlight } from "../utils/highlight";
import { clientToViewBox, getSvgTransform, viewBoxToScreen } from "../utils/svgCoords";

// Die Struktur mit Atom-Hover — aus MoleculeView herausgeloest, damit das
// Datenblatt-Panel dieselbe Flaeche zeigen kann statt einer zweiten Kopie.
//
// Aufgeteilt wird nach Besitz des Zustands: `hoveredAtom`/`tooltipPos` sieht
// nur diese Komponente, `hoveredGroup` teilt sie sich mit der Gruppenliste in
// der Seitenspalte — deshalb kommt der von aussen (kontrolliert).
//
// Panel-Umbau A (17.11.2026, §4 Stage): die Fläche IST die Bühne (div.stage.stage-plain) — volle
// Breite, kein Rahmen, Höhe --stage-h im Chat bzw. der Rest in Fill. Die Maße kommen aus frame.css;
// das frühere Inline-flex „1 1 70%“ hätte in der Flex-Spalte des Panels die Höhe überstimmt.
export default function StructureCanvas({
  svg,
  atoms,
  groups,
  hoveredGroup,
  onHoverGroup,
  // Explizite Atomliste (Stereo-Hinweis) — schlaegt die gehoverte Gruppe.
  highlightAtoms,
  // Festgehaltenes Einzelatom (Index) und Klick-Rückruf (U4).
  pinnedAtom,
  onPickAtom,
  // Markierung von außen ohne Gruppe der Liste (Hybridisierung): { atomIndices, color }.
  overlay,
  // Beschriftung markierter Atome: [{ idx, text }].
  labels,
  style,
}) {
  const [hoveredAtom, setHoveredAtom] = useState(null);
  const [tooltipPos, setTooltipPos] = useState({ x: 0, y: 0 });
  const svgContainerRef = useRef(null);
  // AtomHighlights misst die Bühne über den Ref, den es erst nach dem ersten Rendern gibt, und
  // rechnet nur beim Rendern. Eine Markierung, die ohne Hover steht (bestellte Markierung,
  // generate_molecule highlight=…), braucht deshalb einen Durchgang nach dem Einhängen und einen
  // nach jeder Größenänderung der Bühne — sonst säße der Glow dort, wo die Atome vor dem
  // Einpassen des Panels waren (Host-Test 11.12.2026: Glow neben dem Stereozentrum).
  const [, setLayoutTick] = useState(0);
  useLayoutEffect(() => {
    setLayoutTick((n) => n + 1);
    const el = svgContainerRef.current;
    if (!el || typeof ResizeObserver === "undefined") return undefined;
    const observer = new ResizeObserver(() => setLayoutTick((n) => n + 1));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  // Nächstes Atom unter dem Zeiger (15 px Fangradius) — Hover und Klick teilen
  // dieselbe Rechnung; der Klick trifft per eigener Koordinate, nicht über den Hover-Zustand.
  const atomAt = useCallback(
    (clientX, clientY) => {
      if (!atoms || atoms.length === 0) return null;
      const t = getSvgTransform(svgContainerRef);
      if (!t) return null;
      const point = clientToViewBox(t, clientX, clientY);
      let closest = null;
      let closestDist = Infinity;
      for (const atom of atoms) {
        const dist = Math.hypot(atom.x - point.x, atom.y - point.y);
        if (dist < closestDist) {
          closestDist = dist;
          closest = atom;
        }
      }
      return closest && closestDist <= 15 / t.scale ? { atom: closest, t } : null;
    },
    [atoms]
  );

  const handleMouseMove = useCallback(
    (e) => {
      const hit = atomAt(e.clientX, e.clientY);
      if (hit) {
        setHoveredAtom(hit.atom);
        setTooltipPos(viewBoxToScreen(hit.t, hit.atom.x, hit.atom.y));
        if (groups) {
          const group = groups.find((g) => g.atomIndices.includes(hit.atom.idx));
          onHoverGroup?.(group ? group.name : null);
        }
      } else {
        setHoveredAtom(null);
        // Nur die Vorschau: eine festgehaltene Auswahl (pinned) bleibt davon unberührt.
        onHoverGroup?.(null);
      }
    },
    [atomAt, groups, onHoverGroup]
  );

  // U4: Klick auf ein Atom hält seine Gruppe fest (oder das Atom selbst).
  const handleClick = useCallback(
    (e) => {
      if (!onPickAtom) return;
      const hit = atomAt(e.clientX, e.clientY);
      if (!hit) return;
      const group = groups?.find((g) => g.atomIndices.includes(hit.atom.idx));
      onPickAtom(hit.atom, group || null);
    },
    [atomAt, groups, onPickAtom]
  );

  // Bewusst NUR das Atom: die Gruppe kann auch von der Seitenspalte gesetzt
  // sein, und die verlaesst man beim Weg dorthin genau ueber diese Kante.
  const handleMouseLeave = useCallback(() => {
    setHoveredAtom(null);
  }, []);

  return (
    <Stage
      className="structure-canvas"
      ref={svgContainerRef}
      onMouseMove={handleMouseMove}
      onMouseLeave={handleMouseLeave}
      onClick={handleClick}
      data-pickable={onPickAtom ? "" : undefined}
      style={{ ...style, ...(onPickAtom && hoveredAtom ? { cursor: "pointer" } : null) }}
    >
      {svg ? (
        <div className="structure-drawing" dangerouslySetInnerHTML={{ __html: svg }} />
      ) : (
        <p className="hint">No structure available</p>
      )}
      <AtomHighlights
        atoms={atoms}
        highlight={resolveHighlight({ groups, hoveredGroup, atomIndices: highlightAtoms, pinnedAtom, overlay })}
        svgContainerRef={svgContainerRef}
        labels={labels}
      />
      <AtomTooltip atom={hoveredAtom} position={tooltipPos} />
    </Stage>
  );
}
