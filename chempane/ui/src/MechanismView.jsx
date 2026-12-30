import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import Tabs from "./components/Tabs";
import ExportPngButton from "./components/ExportPngButton";
import ExpandButton, { useCanExpand } from "./components/ExpandButton";
import ContinueRow from "./components/ContinueRow";
import { Button, Hint, Icon, Panel, PanelFoot, PanelHead, PanelState, Stage, StageBar } from "./components/Panel";
import { SelectChips, SelectionStatus, useEscape } from "./components/Selection";
import { HIGHLIGHT_COLOR } from "./protein/viewTools.js";
import { useModelContextReport } from "./ModelContext";
import { mechanismFollowUps } from "./utils/followUps.js";
import { canUseTool } from "./utils/remoteTools.js";
import { mechanismContext } from "./utils/modelContext.js";
import { composeSvg } from "./utils/composeSvg";
import { naturalHeight, naturalWidth } from "./utils/svgSize";
import { overviewLayout, ARROW_H, ARROW_W, TILE_PAD } from "./utils/mechanismLayout.js";
import { FAMILY_LABEL, concertedKind } from "./utils/mechanismFamilies.js";
import { arrowAt, arrowStatus, markArrows, parseArrows, shownSvg } from "./utils/mechanismArrows.js";
import { clientToViewBox, getSvgTransform } from "./utils/svgCoords.js";
import { arrowCount, practiceQuestion, practiceRevealLabel } from "./utils/mechanismPractice.js";

// Lesbare Angabe der Familie für den Untertitel (Etappe 5: vorher stand dort der Rohwert „sn2“).

/** „SN1 · 3 steps“ — die Familie nur, wenn der Titel sie nicht schon nennt. */
export function mechanismSubtitle(data, total) {
  const label = FAMILY_LABEL[data.reaction_type];
  const named = label && String(data.name || "").toLowerCase().includes(label.toLowerCase());
  const count = concertedKind(data.reaction_type)
    ? `One concerted step · ${total} view${total === 1 ? "" : "s"}`
    : `${total} step${total === 1 ? "" : "s"}`;
  return [label && !named ? label : null, count,
    data.reversible ? "each step an equilibrium" : null].filter(Boolean).join(" · ");
}

// Punkte je Schritt: Name „Step n“ (Tests, Probe), der gezeigte trägt aria-current. Aussehen in b-graphics.css.
function StepIndicator({ current, total, onStepClick, itemLabel }) {
  return (
    <span className="mech-dots">
      {Array.from({ length: total }, (_, i) => (
        <button
          key={i}
          type="button"
          className="mech-dot"
          aria-label={`${itemLabel} ${i + 1}`}
          aria-current={current === i ? "step" : undefined}
          onClick={() => onStepClick(i)}
        />
      ))}
    </span>
  );
}

// Pfeil zwischen zwei Schritten: in einer Zeile waagrecht, zwischen zwei Zeilen senkrecht.
// reversible (Fischer): jeder Schritt ist ein Gleichgewicht — zwei Halbpfeile ⇌ statt eines
// einfachen Pfeils (Etappe E2). Maße wie ARROW_W/ARROW_H in utils/mechanismLayout.js.
function StepArrow({ reversible, down = false }) {
  const stroke = { stroke: "currentColor", strokeWidth: 1.5, fill: "none" };
  return (
    <div
      className="mech-arrow"
      data-arrow={reversible ? "equilibrium" : "forward"}
      data-arrow-dir={down ? "down" : "right"}
      title={reversible ? "equilibrium" : undefined}
      style={{ display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0,
        width: down ? "100%" : ARROW_W, height: down ? ARROW_H : undefined }}
    >
      {down ? (
        reversible ? (
          <svg width="20" height="26" viewBox="0 0 20 26">
            <line x1="7" y1="2" x2="7" y2="23" {...stroke} />
            <polyline points="3,17 7,23" {...stroke} />
            <line x1="13" y1="3" x2="13" y2="24" {...stroke} />
            <polyline points="17,9 13,3" {...stroke} />
          </svg>
        ) : (
          <svg width="20" height="26" viewBox="0 0 20 26">
            <line x1="10" y1="2" x2="10" y2="16" {...stroke} />
            <polygon points="6,16 10,24 14,16" fill="currentColor" />
          </svg>
        )
      ) : reversible ? (
        <svg width="26" height="20" viewBox="0 0 26 20">
          <line x1="2" y1="7" x2="23" y2="7" {...stroke} />
          <polyline points="17,3 23,7" {...stroke} />
          <line x1="3" y1="13" x2="24" y2="13" {...stroke} />
          <polyline points="9,17 3,13" {...stroke} />
        </svg>
      ) : (
        <svg width="26" height="20" viewBox="0 0 26 20">
          <line x1="2" y1="10" x2="16" y2="10" {...stroke} />
          <polygon points="16,6 24,10 16,14" fill="currentColor" />
        </svg>
      )}
    </div>
  );
}

function StepTile({ step, index, scale, onStepClick, itemLabel }) {
  const w = naturalWidth(step.svg) || 300;
  const h = naturalHeight(step.svg) || 200;
  const caption = step.is_transition_state ? `[${step.label}]‡` : step.label;
  return (
    <div
      role="button"
      tabIndex={0}
      className="mech-tile"
      aria-label={`Open ${itemLabel.toLowerCase()} ${index + 1}: ${step.label}`}
      onClick={() => onStepClick(index)}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onStepClick(index);
        }
      }}
      style={{ padding: TILE_PAD, width: Math.round(w * scale) + 2 * TILE_PAD }}
    >
      <div
        className="mech-tile-svg"
        dangerouslySetInnerHTML={{ __html: shownSvg(step.svg) }}
        style={{ width: Math.round(w * scale), height: Math.round(h * scale) }}
      />
      <div className={step.is_transition_state ? "mech-tile-caption is-ts" : "mech-tile-caption"} title={caption}>
        {caption}
      </div>
    </div>
  );
}

// Übersicht (Etappe 5): Zeilen aus Schritten mit Pfeilen dazwischen, so wenige Zeilen wie die
// Breite in lesbarer Größe erlaubt (utils/mechanismLayout.js). Kein eigener Rollbereich:
// passt es nicht in die Höhe, wächst das Panel.
function OverviewMode({ steps, reversible, layout, onStepClick, itemLabel }) {
  return (
    <div className="mech-overview" data-rows={layout.rows.length}>
      {layout.rows.map((row, r) => (
        <React.Fragment key={r}>
          {r > 0 && <StepArrow reversible={reversible} down />}
          <div className="mech-overview-row">
            {row.map((i, k) => (
              <React.Fragment key={i}>
                {k > 0 && <StepArrow reversible={reversible} />}
                <StepTile step={steps[i]} index={i} scale={layout.scale} onStepClick={onStepClick} itemLabel={itemLabel} />
              </React.Fragment>
            ))}
          </div>
        </React.Fragment>
      ))}
    </div>
  );
}

// Schrittmodus (Spezifikation §5.7): Back/Next als ruhige Knöpfe mit Chevron in der StageBar,
// dazwischen Zähler „Step n / N“ (eigenes Element — test:host sucht den Text exakt), Bezeichnung
// und Punkte; darunter die Bühne ohne Karte.
function StepBar({ steps, current, setCurrentStep, itemLabel }) {
  const step = steps[current];
  const total = steps.length;
  const label = step.is_transition_state ? `[${step.label}]‡` : step.label;
  return (
    <StageBar
      className="mech-nav"
      left={(
        <>
          <Button icon="chevron-left" onClick={() => setCurrentStep(Math.max(0, current - 1))} disabled={current === 0}>
            Back
          </Button>
          <div className="mech-nav-center">
            <span className="mech-counter">{itemLabel} {current + 1} / {total}</span>
            <span className={step.is_transition_state ? "mech-step-label is-ts" : "mech-step-label"} title={label}>{label}</span>
            <StepIndicator current={current} total={total} onStepClick={setCurrentStep} itemLabel={itemLabel} />
          </div>
        </>
      )}
      right={(
        <Button className="mech-next" onClick={() => setCurrentStep(Math.min(total - 1, current + 1))} disabled={current === total - 1}>
          Next<Icon name="chevron-right" />
        </Button>
      )}
    />
  );
}

// Lernmodus (11.12.2026): dieselbe Leiste wie im Schrittmodus, aber der Zähler heißt „Step n of m“ und
// die Bezeichnung steht erst nach dem Aufdecken da (unter der Bühne). Rechts genau eine Handlung:
// aufdecken, weiter, am Ende neu anfangen. Die Punkte tragen nur „Step n“ — neutral.
function PracticeBar({ steps, current, revealed, onStep, onReveal, onRestart, itemLabel }) {
  const total = steps.length;
  const open = revealed.includes(current);
  const last = current === total - 1;
  const action = !open
    ? <Button variant="primary" className="mech-practice-reveal" onClick={onReveal}>{practiceRevealLabel(arrowCount(steps[current].svg), itemLabel)}</Button>
    : last
      ? <Button variant="primary" className="mech-practice-restart" onClick={onRestart}>Start over</Button>
      : <Button className="mech-next" onClick={() => onStep(current + 1)}>Next {itemLabel.toLowerCase()}<Icon name="chevron-right" /></Button>;
  return (
    <StageBar
      className="mech-nav mech-practice-nav"
      left={(
        <>
          <Button icon="chevron-left" onClick={() => onStep(Math.max(0, current - 1))} disabled={current === 0}>
            Back
          </Button>
          <div className="mech-nav-center">
            <span className="mech-counter" role="status">{itemLabel} {current + 1} of {total}</span>
            <StepIndicator current={current} total={total} onStepClick={onStep} itemLabel={itemLabel} />
          </div>
        </>
      )}
      right={action}
    />
  );
}

/** Zeile unter der verdeckten oder aufgedeckten Bühne: Frage, Bezeichnung, am Ende der Abschluss. */
function practiceNote(steps, current, revealed, itemLabel) {
  const step = steps[current];
  if (!revealed.includes(current)) return practiceQuestion(arrowCount(step.svg));
  const label = step.is_transition_state ? `[${step.label}]‡` : step.label;
  if (current < steps.length - 1) return label;
  const total = steps.length;
  return `${label}. All ${total} ${itemLabel.toLowerCase()}${total === 1 ? "" : "s"} revealed.`;
}

// So nah (CSS-Pixel) gilt ein Klick dem Bogen
const PICK_REACH = 12;

/** Ein Schritt auf der Bühne. Verdeckt gibt es weder Pfeillage noch Auswahl, auch nicht im DOM. */
function StepDrawing({ svg, covered, practice, arrows, chosen, preview, onPick }) {
  const ref = useRef(null);
  const html = shownSvg(svg, covered);
  useEffect(() => { markArrows(ref.current?.querySelector("svg"), chosen, preview); }, [html, chosen, preview]);
  const click = (e) => {
    const t = getSvgTransform(ref);
    const hit = t && arrowAt(arrows, clientToViewBox(t, e.clientX, e.clientY), PICK_REACH / t.scale);
    if (hit) onPick(hit.id);
  };
  return (
    <div ref={ref} className="mech-step-svg" data-arrows={practice ? (covered ? "covered" : "shown") : undefined}
      data-pickable={arrows.length ? "" : undefined} onClick={arrows.length ? click : undefined}
      dangerouslySetInnerHTML={{ __html: html }} />
  );
}

// Export folgt der Ansicht: im Schrittmodus der gezeigte Schritt, in der Übersicht alle
// Schritte untereinander mit Pfeilen (eine Spalte — das Panel ordnet sie seit Etappe 5 in
// Zeilen nach der Breite, die Datei bleibt davon unabhängig).
function overviewSvg(steps, reversible) {
  const parts = [];
  steps.forEach((step, i) => {
    if (i > 0) parts.push({ kind: "arrow", reversible });
    parts.push({ kind: "svg", svg: step.svg, caption: step.is_transition_state ? `[${step.label}]‡` : step.label });
  });
  return composeSvg(parts, { direction: "column", gap: 6 });
}

// Höhenbudget der Übersicht im Chat (Panel-Umbau 17.11.2026): eine feste Zahl, nicht aus der
// eigenen Panelhöhe abgeleitet — das Panel ist inhaltsgroß, sonst entstünde eine Mess-Schleife.
// 440 px Bühne + Kopf, Hinweis, Continue-Zeile und Fuß bleiben unter 700 px.
export const OVERVIEW_CHAT_H = 440;

const NO_ARROWS = [];

export default function MechanismView({ data }) {
  const steps = data.steps || [];
  const concerted = Boolean(concertedKind(data.reaction_type));
  const itemLabel = concerted ? "View" : "Step";
  const [mode, setMode] = useState(data.current_step === 0 ? "overview" : "step");
  const [currentStep, setCurrentStep] = useState(
    data.current_step > 0 ? data.current_step - 1 : 0
  );
  // Lernmodus: eigener Schritt und eigene Liste des Aufgedeckten — „Step by step“ bleibt, wo es war;
  // das Aufgedeckte bleibt beim Wechsel der Reiter erhalten, bis „Start over“.
  const [practice, setPractice] = useState(false);
  const [practiceStep, setPracticeStep] = useState(0);
  const [revealed, setRevealed] = useState([]);
  const view = practice ? "practice" : mode;
  const state = practice
    ? { mode: "practice", step: Math.min(practiceStep, Math.max(0, steps.length - 1)), revealed }
    : { mode, step: currentStep };
  // Auswahl eines Pfeils (W24): gilt für genau den Schritt, der offen da steht; jeder Wechsel löst sie
  const named = useMemo(() => steps.map((s) => parseArrows(s.svg)), [steps]);
  const selectable = named.some((list) => list.length > 0);
  const covered = practice && !revealed.includes(state.step);
  const arrows = view === "overview" || covered ? NO_ARROWS : named[Math.min(Math.max(0, state.step), steps.length - 1)] || NO_ARROWS;
  const [picked, setPicked] = useState(null);
  const [hovered, setHovered] = useState(null);
  const place = `${view}:${state.step}:${covered}`;
  useEffect(() => { setPicked(null); setHovered(null); }, [data, place]);
  const chosen = (picked?.place === place && arrows.find((a) => a.id === picked.id)) || null;
  const pickArrow = (id) => setPicked(chosen?.id === id ? null : { place, id });
  useEscape(Boolean(chosen), () => setPicked(null));
  state.arrow = chosen;
  const { flush } = useModelContextReport(mechanismContext(data, state), data.name || "mechanism");
  const canExpand = useCanExpand();

  // Übersicht (Etappe 5): Platz der Bühne messen — Breite direkt; Höhe im Chat ein festes Budget,
  // in Fill (Seitenpanel, Vollbild) die Fensterhöhe minus alles außer der Bühne. Beides hängt nicht
  // vom Inhalt der Übersicht ab, deshalb kann die Aufteilung das Maß nicht zurückverändern.
  const panelRef = useRef(null);
  const stageRef = useRef(null);
  const [box, setBox] = useState({ width: 0, height: 0 });
  const sizes = useMemo(
    () => steps.map((s) => ({ w: naturalWidth(s.svg) || 300, h: naturalHeight(s.svg) || 200 })),
    [steps]
  );
  useLayoutEffect(() => {
    const panel = panelRef.current;
    const stage = stageRef.current;
    if (view !== "overview" || !panel || !stage || typeof ResizeObserver === "undefined") return undefined;
    const measure = () => {
      let height = OVERVIEW_CHAT_H;
      if (document.documentElement.hasAttribute("data-host-height")) {
        const cs = getComputedStyle(document.body);
        const total = window.innerHeight - (parseFloat(cs.paddingTop) || 0) - (parseFloat(cs.paddingBottom) || 0);
        const rest = panel.getBoundingClientRect().height - stage.getBoundingClientRect().height;
        height = Math.floor(total - rest);
      }
      const width = Math.floor(stage.clientWidth);
      setBox((b) => (b.width === width && b.height === height ? b : { width, height }));
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(panel);
    ro.observe(stage);
    return () => ro.disconnect();
  }, [view]);
  const layout = useMemo(() => overviewLayout(sizes, box.width, box.height), [sizes, box]);

  if (steps.length === 0) {
    return (
      <Panel kind="mechanism" className="mechanism-panel">
        <PanelHead title={data.name || "Mechanismus"} />
        <PanelState kind="empty" message="No steps available." />
      </Panel>
    );
  }
  // Begrenzen: ein Index jenseits der Liste ließ das ganze Panel weiß werden.
  const shown = Math.min(Math.max(0, currentStep), steps.length - 1);
  const practiceAt = state.step;
  const practiceOpen = practice && revealed.includes(practiceAt);
  const chooseView = (key) => {
    setPractice(key === "practice");
    if (key !== "practice") setMode(key);
  };

  return (
    <Panel ref={panelRef} kind="mechanism" fill className="mechanism-panel" data-mode={view}>
      <PanelHead
        title={data.name || "Mechanismus"}
        subtitle={mechanismSubtitle(data, steps.length)}
        tabs={<Tabs label="Mechanism view" value={view} onChange={chooseView}
          tabs={[{ key: "overview", label: "Overview" }, { key: "step", label: concerted ? "Views" : "Step by step" },
            { key: "practice", label: "Practice" }]} />}
        expand={canExpand ? <ExpandButton /> : null}
      />
      {view === "step" && <StepBar steps={steps} current={shown} setCurrentStep={setCurrentStep} itemLabel={itemLabel} />}
      {practice && <PracticeBar steps={steps} current={practiceAt} revealed={revealed} itemLabel={itemLabel}
        onStep={setPracticeStep}
        onReveal={() => setRevealed((r) => (r.includes(practiceAt) ? r : [...r, practiceAt]))}
        onRestart={() => { setRevealed([]); setPracticeStep(0); }} />}
      {/* Lernmodus: die Bühne behält die Höhe des Schrittmodus (data-mode="step"); data-arrows="covered"
          blendet per b-graphics.css genau die Bogenpfeile aus — das SVG selbst bleibt unverändert. */}
      <Stage ref={stageRef} className="mech-stage" data-mode={practice ? "step" : mode}>
        {practice ? (
          <StepDrawing svg={steps[practiceAt].svg} practice covered={covered} arrows={arrows} chosen={chosen} preview={arrows.find((a) => a.id === hovered)} onPick={pickArrow} />
        ) : mode === "overview" ? (
          <OverviewMode steps={steps} reversible={!!data.reversible} layout={layout} itemLabel={itemLabel}
            onStepClick={(i) => { setCurrentStep(i); setMode("step"); }} />
        ) : (
          <StepDrawing svg={steps[shown].svg} arrows={arrows} chosen={chosen} preview={arrows.find((a) => a.id === hovered)} onPick={pickArrow} />
        )}
      </Stage>
      {practice && <Hint className={practiceOpen ? "mech-practice-note is-open" : "mech-practice-note"}>
        {practiceNote(steps, practiceAt, revealed, itemLabel)}</Hint>}
      {/* Verdeckt bleibt nur der leere Platz stehen, damit das Aufdecken nichts verschiebt */}
      {selectable && view !== "overview" && (
        <div className="select-panel plot-select mech-select" data-behind={covered ? "" : undefined}>
          <SelectChips label="Electron arrows" color={HIGHLIGHT_COLOR} selected={chosen ? [chosen.id] : []} onToggle={pickArrow} onPreview={setHovered}
            items={arrows.map((a) => ({ id: a.id, label: `Arrow ${a.n}`, detail: `${a.from} → ${a.to}` }))} />
          <SelectionStatus text={arrowStatus(chosen)} color={HIGHLIGHT_COLOR} onClear={() => setPicked(null)}
            hint={covered ? "" : arrows.length ? "Pick an arrow to ask about it" : `No electron arrows in this ${itemLabel.toLowerCase()}`} />
        </div>
      )}
      {/* Lernmodus: die Hinweise (Konkurrenz, Orientierung) verraten Ergebnisse — erst nach dem letzten Schritt. */}
      {(!practice || revealed.includes(steps.length - 1) ? data.notes || [] : []).map((note, i) => <Hint key={i} className="mech-note">{note}</Hint>)}
      <ContinueRow actions={mechanismFollowUps(data, state)} flush={flush} />
      {/* Fuß (E3): der Server schreibt für Mechanismen keine Datei — nur die Aktion. */}
      <PanelFoot>
        {/* Lernmodus: Export erst, wenn der Schritt aufgedeckt ist — die Datei hätte sonst Pfeile, die das Panel verdeckt. */}
        {practice && !practiceOpen ? null : (
          <ExportPngButton size="sm" filename={data.name || "mechanism"} allowServerSave={canUseTool(data, "save_png")}
            getSvg={() => (practice ? steps[practiceAt]?.svg : mode === "step" ? steps[shown]?.svg : overviewSvg(steps, !!data.reversible))} />
        )}
      </PanelFoot>
    </Panel>
  );
}
