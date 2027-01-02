import React, { useCallback, useEffect, useMemo, useState } from "react";
import { SelectChips, SelectionStatus, useEscape } from "./Selection";
import { HIGHLIGHT_COLOR } from "../protein/viewTools.js";
import { cleanNote, toggled } from "../utils/selection.js";
import { READOUT_ID } from "../utils/plotReadout.js";
import { differences, drawPoints, parsePoints, pointAt, pointText, pointsStatus } from "../utils/plotPoints.js";

// Auswahl in Kurven, Spektren und Energieprofilen (W22, W23). Zwei Arten teilen sich einen Platz: die freie
// Ablesung an der Kurve (PlotFigure hält sie, auch auf Claudes mark_plot_value hin) und benannte Punkte aus dem
// SVG. Es gilt immer genau eine; wer die andere setzt, löst die erste, im Bild, in der Zeile und im Kontext.

// So kurz, dass der Wert neben dem Namen in den Knopf passt, sonst steht er nur in der Statuszeile
const SHORT = 18;

/** `key`: Eine Auswahl gilt für diese Kurve, auch nachdem das Panel sie mit anderen Werten neu gezeichnet hat (W27). */
export function usePlotSelection(data, key = data) {
  const block = useMemo(() => parsePoints(data.svg), [data.svg]);
  const readable = Boolean(data.svg?.includes(`id="${READOUT_ID}"`));
  const [state, setState] = useState(null); // { key, data, note, reading: { text, release } } oder { key, data, note, ids }
  const [hovered, setHovered] = useState(null);
  // Punkte überstehen das Neuzeichnen, wenn es sie noch gibt. Ablesung und eigene Beschriftung galten den alten Werten.
  const same = state?.data === data ? state : null;
  // Weg heißt weg: Sonst stünde die Ablesung nach „Reset“ wieder da, ohne Zeichen im neuen Bild
  useEffect(() => setState((s) => (s?.reading && s.data !== data ? null : s)), [data]);
  const reading = same?.reading || null;
  const picked = (state?.key === key && state.ids) || [];
  const ids = same ? picked : picked.filter((id) => block?.points.some((p) => p.id === id));
  const note = same?.note || "", own = cleanNote(note);

  // PlotFigure meldet jede Ablesung und jedes Lösen. Pfeiltasten rücken denselben Punkt zurecht, ein Klick oder
  // Claude setzt einen neuen: Die eigene Beschriftung galt dem alten.
  const mark = useCallback((text, release, via) => setState((s) => {
    const old = s?.data === data ? s : null;
    if (!text) return old?.reading ? null : s;
    return { key, data, reading: { text, release }, note: via === "key" && old?.reading ? old.note : "" };
  }), [data, key]);
  const choose = (next) => {
    setState(next.length ? { key, data, ids: next, note: ids.length ? note : "" } : null);
    reading?.release();
  };
  const clear = () => (reading ? reading.release() : choose([]));
  useEscape(Boolean(reading || ids.length), clear);

  const chosen = useMemo(() => ids.map((id) => block?.points.find((p) => p.id === id)).filter(Boolean), [block, ids.join("\n")]); // eslint-disable-line react-hooks/exhaustive-deps
  const preview = (hovered?.data === data && block?.points.find((p) => p.id === hovered.id)) || null;
  const decorate = useCallback((svgEl) => drawPoints(svgEl, block, { chosen, preview, note: own }), [block, chosen, preview, own]);
  // Klick ins Bild: true, wenn er einem Punkt galt. Balken des Massenspektrums zählen auf ganzer Höhe.
  const pick = (at, reach) => {
    const hit = pointAt(block, at, reach, !readable && block?.plot === "spectrum_ms");
    if (hit) choose(toggled(ids, hit.id));
    return Boolean(hit);
  };
  const labelled = own ? `, labelled "${own}" by the user` : "";
  const status = reading?.text || (block ? pointsStatus(block, chosen) : "");
  const context = reading ? `\nSelected reading: ${reading.text}${labelled}`
    : chosen.length ? `\nSelected by the user: ${chosen.slice(0, 40).map((p) => pointText(block, p)).join("; ")}`
      + `${differences(block, chosen).map((d) => ` (${d})`).join("")}${labelled}` : "";
  return {
    block, readable, chosen, note, status, context, clear, choose, point: reading?.text || "",
    setNote: (text) => setState((s) => (s?.key === key ? { ...s, data, note: text } : s)),
    preview: (id) => setHovered(id === null ? null : { data, id }),
    // Für PlotFigure
    figure: { onMark: mark, note: reading ? own : "", decorate, onPick: block ? pick : undefined },
  };
}

const NARROW = "(max-width: 619px)";
export function useNarrow() {
  const media = typeof window.matchMedia === "function" ? window.matchMedia(NARROW) : null;
  const [narrow, setNarrow] = useState(Boolean(media?.matches));
  useEffect(() => {
    if (!media) return undefined;
    const update = () => setNarrow(media.matches);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return narrow;
}

/**
 * Knöpfe und Statuszeile; ohne Punkte und ohne Kurvenwerte nichts, wie vor W23. `aside` (Schalter „Key values“)
 * steht am Ende der Statuszeile, damit er keine eigene Zeile kostet. `tight`: Darunter stehen noch Werte; schmal
 * bleibt dann eine Zeile Knöpfe, der Rest kommt auf Wunsch.
 */
export default function PlotSelection({ selection: s, aside = null, tight = false }) {
  const narrow = useNarrow() && tight;
  if (!s.block && !s.readable) return aside;
  const points = s.block?.points || [];
  const details = !narrow && !s.block?.schematic && points.every((p) => p.text.length <= SHORT);
  const ids = s.chosen.map((p) => p.id);
  const hint = !points.length ? "Click the curve to mark a value, arrow keys move it"
    : s.block.between ? "Pick a difference to ask about it" : points.length === 1 ? "Pick the point to mark it" : "Pick a point, or two to compare them";
  return (
    <div className={`select-panel plot-select${points.length ? " has-points" : ""}`}>
      {points.length > 0 && (
        <SelectChips label={s.block.between ? "Differences" : "Points in the diagram"} limit={narrow ? 2 : 10} color={HIGHLIGHT_COLOR} selected={ids} onPreview={s.preview}
          items={points.map((p) => ({ id: p.id, label: p.label, detail: details && p.label !== p.text ? p.text : "" }))}
          onToggle={(id) => s.choose(toggled(ids, id))} />
      )}
      <div className="plot-status">
        <SelectionStatus className={s.point ? "plot-reading" : ""} text={s.status} hint={hint} color={s.point ? undefined : HIGHLIGHT_COLOR}
          note={{ value: s.note, set: s.setNote }} onClear={s.clear} />
        {aside}
      </div>
    </div>
  );
}
