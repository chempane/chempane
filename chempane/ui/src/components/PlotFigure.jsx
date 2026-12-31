import React, { useEffect, useRef } from "react";
import { Stage } from "./Panel";
import { useAppBridge } from "../AppContext";
import { drawPoint, parseReadout, offerPlot, readoutPoint } from "../utils/plotReadout.js";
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
function useReadout(ref, svg, onMark, note, onPick) {
  const app = useAppBridge();
  const picker = useRef(onPick);
  picker.current = onPick;
  const noted = useRef(note);
  const redraw = useRef(null);
  noted.current = note;
  useEffect(() => { redraw.current?.(); }, [note]);
  useEffect(() => {
    const stage = ref.current;
    const svgEl = stage?.querySelector("svg");
    const readout = parseReadout(svgEl);
    // Ein Klick nahe an einem benannten Punkt oder Fleck gilt ihm, nicht der Kurve
    const picked = (event, t) => Boolean(t && picker.current?.(clientToViewBox(t, event.clientX, event.clientY), PICK_REACH / t.scale));
    if (!readout) {
      const click = (event) => { picked(event, getSvgTransform(ref)); };
      stage?.addEventListener("click", click);
      return () => stage?.removeEventListener("click", click);
    }
    stage.setAttribute("data-readout", "true");
    const [left, , right] = readout.box;
    let pinned = null;
    const hint = "Click to mark a value. Use arrow keys to move and Escape to clear.";
    stage.tabIndex = 0;
    stage.title = hint;
    stage.setAttribute("role", "group");
    stage.setAttribute("aria-label", hint);
    const pin = (point, via) => {
      const text = drawPoint(svgEl, readout, point, noted.current);
      redraw.current = point ? () => drawPoint(svgEl, readout, point, noted.current) : null;
      pinned = point?.guide ?? null;
      stage.setAttribute("aria-label", text ? text + ". " + hint : hint);
      onMark?.(text, () => pin(null), via);
      return text;
    };
    const release = offerPlot(app, (x) => {
      const point = readoutPoint(readout, { requestedX: x });
      if (!point || !(point.guide >= left && point.guide <= right)) return "";
      return pin(point, "tool");
    });
    const move = (event) => {
      if (pinned !== null && event.type !== "click") return;
      const t = getSvgTransform(ref);
      if (!t) return;
      if (event.type === "click" && picked(event, t)) {
        if (pinned === null) drawPoint(svgEl, readout, null);
        return;
      }
      const x = clientToViewBox(t, event.clientX, event.clientY).x;
      const point = readoutPoint(readout, { viewX: x, cssScale: t.scale });
      if (event.type === "click") pin(point && pinned !== null && Math.abs(pinned - point.guide) < 2 ? null : point, "click");
      else drawPoint(svgEl, readout, point);
    };
    const leave = () => { if (pinned === null) drawPoint(svgEl, readout, null); };
    const key = (e) => {
      const step = (right - left) / (e.shiftKey ? 10 : 100);
      const x = pinned ?? (left + right) / 2;
      const targets = { ArrowLeft: x - step, ArrowRight: x + step, Home: left, End: right, Escape: null };
      if (!Object.hasOwn(targets, e.key) || e.altKey || e.ctrlKey || e.metaKey) return;
      // Ohne festgehaltene Ablesung gehört Escape der Auswahl der benannten Punkte (useEscape)
      if (e.key === "Escape" && pinned === null) return;
      e.preventDefault();
      e.stopPropagation();
      pin(e.key === "Escape" ? null : readoutPoint(readout, { viewX: Math.max(left, Math.min(right, targets[e.key])) }), "key");
    };
    const listeners = { pointermove: move, pointerdown: move, click: move, pointerleave: leave, keydown: key };
    for (const [type, fn] of Object.entries(listeners)) stage.addEventListener(type, fn);
    return () => {
      release?.();
      redraw.current = null;
      for (const [type, fn] of Object.entries(listeners)) stage.removeEventListener(type, fn);
      for (const name of ["tabindex", "title", "role", "aria-label"]) stage.removeAttribute(name);
      stage.removeAttribute("data-readout");
    };
  }, [ref, svg, app, onMark]);
}

// So nah (CSS-Pixel) gilt ein Klick dem benannten Punkt; ein Finger trifft etwa so genau
const PICK_REACH = 14;

// onMark(text, release, via): festgehaltene Ablesung, wie man sie löst und woher sie kam (click, key, tool) ·
// note: eigene Beschriftung am Punkt · decorate(svgEl): zeichnet eine Auswahl ins eingesetzte SVG ·
// onPick({x, y}, reach): Klick in SVG-Koordinaten, true = er galt einem Punkt und nicht der Kurve (W22, W23)
// stale: Die Kurve passt nicht mehr zu den Werten am Regler (W27)
export default function PlotFigure({ svg, kind = "", onMark, note = "", decorate, onPick, stale = false }) {
  const ref = useRef(null);
  useReadout(ref, svg, onMark, note, onPick);
  useEffect(() => { decorate?.(ref.current?.querySelector("svg")); }, [svg, decorate]);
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
      data-pickable={onPick ? "" : undefined}
      data-stale={stale ? "" : undefined}
      dangerouslySetInnerHTML={{ __html: svg }}
    />
  );
}
