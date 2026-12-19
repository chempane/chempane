import React, { useEffect, useRef } from "react";
import { Stage } from "./Panel";
import { drawReadout, parseReadout } from "../utils/plotReadout.js";
import { clientToViewBox, getSvgTransform } from "../utils/svgCoords.js";
import { naturalHeight, naturalWidth } from "../utils/svgSize";

// Diagrammfläche für Spektrum, DC-Platte, die Kurven-Plots und den Strukturvergleich
// (Etappe 1, 16.11.2026). Seit dem Panel-Umbau (17.11.2026, Spezifikation §5.8) ist die
// Fläche selbst die Bühne: Stage „plain“ ohne Rahmen, Polster und eigene Fläche — der Plotgrund
// färbt sich über --plot-paper mit dem Panel. Größe und Thema regelt styles/b-graphics.css über
// .plot-svg. Das SVG selbst bleibt unverändert — „Export PNG“ und die Datei bekommen weiter
// das helle Original.

/** matplotlib (Kurven, Spektrum, DC) oder RDKit (Strukturvergleich)? */
export function svgSource(svg) {
  return /xmlns:rdkit=/.test(svg || "") ? "rdkit" : "matplotlib";
}

/** Wertanzeige unter dem Zeiger (19.12.2026): trägt das SVG seine Kurven als Zahlen mit
 *  (utils/plotReadout.js), zeichnet die Bühne beim Überfahren ein Lot, je Kurve einen Punkt und
 *  die Werte dazu — in das eingesetzte SVG selbst, also in dessen Koordinaten und ohne dass sich
 *  die Höhe des Panels ändert. Die Zeichnung in `data.svg` bleibt unberührt (Export, Datei). */
function useReadout(ref, svg) {
  useEffect(() => {
    const stage = ref.current;
    const svgEl = stage?.querySelector("svg");
    const readout = parseReadout(svgEl);
    if (!readout) return undefined;
    stage.setAttribute("data-readout", "true");
    const move = (event) => {
      const t = getSvgTransform(ref);
      if (t) drawReadout(svgEl, readout, clientToViewBox(t, event.clientX, event.clientY).x);
    };
    const leave = () => drawReadout(svgEl, readout, null);
    stage.addEventListener("pointermove", move);
    stage.addEventListener("pointerdown", move);
    stage.addEventListener("pointerleave", leave);
    return () => {
      stage.removeEventListener("pointermove", move);
      stage.removeEventListener("pointerdown", move);
      stage.removeEventListener("pointerleave", leave);
      stage.removeAttribute("data-readout");
    };
  }, [ref, svg]);
}

export default function PlotFigure({ svg, kind = "" }) {
  const ref = useRef(null);
  useReadout(ref, svg);
  // Seitenverhältnis der Figur (Höhe/Breite): in Fill passt sich die Bühne einer hochformatigen
  // DC-Platte an, statt unter ihr leer zu bleiben (Etappe 5, b-graphics.css).
  const w = naturalWidth(svg), h = naturalHeight(svg);
  return (
    <Stage
      ref={ref}
      variant="plain"
      className={kind ? `plot-svg ${kind}-svg` : "plot-svg"}
      data-svg-source={svgSource(svg)}
      data-plot-kind={kind || "plot"}
      style={w && h ? { "--plot-aspect": (h / w).toFixed(4) } : undefined}
      dangerouslySetInnerHTML={{ __html: svg }}
    />
  );
}
