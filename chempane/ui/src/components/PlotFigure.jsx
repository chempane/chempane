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
function useReadout(ref, svg, onMark, note) {
  const app = useAppBridge();
  const noted = useRef(note);
  const redraw = useRef(null);
  noted.current = note;
  useEffect(() => { redraw.current?.(); }, [note]);
  useEffect(() => {
    const stage = ref.current;
    const svgEl = stage?.querySelector("svg");
    const readout = parseReadout(svgEl);
    if (!readout) return undefined;
    stage.setAttribute("data-readout", "true");
    const [left, , right] = readout.box;
    let pinned = null;
    const hint = "Click to mark a value. Use arrow keys to move and Escape to clear.";
    stage.tabIndex = 0;
    stage.title = hint;
    stage.setAttribute("role", "group");
    stage.setAttribute("aria-label", hint);
    const pin = (point) => {
      const text = drawPoint(svgEl, readout, point, noted.current);
      redraw.current = point ? () => drawPoint(svgEl, readout, point, noted.current) : null;
      pinned = point?.guide ?? null;
      stage.setAttribute("aria-label", text ? text + ". " + hint : hint);
      onMark?.(text, () => pin(null));
      return text;
    };
    const release = offerPlot(app, (x) => {
      const point = readoutPoint(readout, { requestedX: x });
      if (!point || !(point.guide >= left && point.guide <= right)) return "";
      return pin(point);
    });
    const move = (event) => {
      if (pinned !== null && event.type !== "click") return;
      const t = getSvgTransform(ref);
      if (!t) return;
      const x = clientToViewBox(t, event.clientX, event.clientY).x;
      const point = readoutPoint(readout, { viewX: x, cssScale: t.scale });
      if (event.type === "click") pin(point && pinned !== null && Math.abs(pinned - point.guide) < 2 ? null : point);
      else drawPoint(svgEl, readout, point);
    };
    const leave = () => { if (pinned === null) drawPoint(svgEl, readout, null); };
    const key = (e) => {
      const step = (right - left) / (e.shiftKey ? 10 : 100);
      const x = pinned ?? (left + right) / 2;
      const targets = { ArrowLeft: x - step, ArrowRight: x + step, Home: left, End: right, Escape: null };
      if (!Object.hasOwn(targets, e.key) || e.altKey || e.ctrlKey || e.metaKey) return;
      e.preventDefault();
      e.stopPropagation();
      pin(e.key === "Escape" ? null : readoutPoint(readout, { viewX: Math.max(left, Math.min(right, targets[e.key])) }));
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

// onMark(text, release): festgehaltene Ablesung und wie man sie löst · note: eigene Beschriftung am Punkt ·
// decorate(svgEl): zeichnet eine Auswahl ins eingesetzte SVG · onPick({x, y}): Klick in SVG-Koordinaten (W22)
export default function PlotFigure({ svg, kind = "", onMark, note = "", decorate, onPick }) {
  const ref = useRef(null);
  useReadout(ref, svg, onMark, note);
  useEffect(() => { decorate?.(ref.current?.querySelector("svg")); }, [svg, decorate]);
  const pick = onPick && ((e) => {
    const t = getSvgTransform(ref);
    if (t) onPick(clientToViewBox(t, e.clientX, e.clientY));
  });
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
      onClick={pick}
      dangerouslySetInnerHTML={{ __html: svg }}
    />
  );
}
