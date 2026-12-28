import React, { useEffect, useMemo, useRef, useState } from "react";
import { flushSync } from "react-dom";
import BackboneCanvas from "./components/BackboneCanvas";
import Tabs from "./components/Tabs";
import ExpandButton, { useCanExpand } from "./components/ExpandButton";
import ExportPngButton from "./components/ExportPngButton";
import IgGScheme, { SCHEME_LEGEND } from "./components/IgGScheme";
import { fileEntries } from "./components/PanelFooter";
import { Button, Hint, Panel, PanelFoot, PanelHead, Stage, StageBar } from "./components/Panel";
import ContinueRow from "./components/ContinueRow";
import { SelectChips, SelectionStatus, useEscape } from "./components/Selection";
import { toggled } from "./utils/selection.js";
import { useAppBridge } from "./AppContext";
import { useModelContextReport } from "./ModelContext";
import { proteinFollowUps } from "./utils/followUps.js";
import { proteinContext } from "./utils/modelContext.js";
import { panelBackground, serializeLiveSvg } from "./utils/serializeSvg";
import { loadEngine } from "./protein/loadEngine";
import { create as createRibbon } from "./protein/ribbonEngine";
import { layout, ligandMmcif, proteinMmcif, decodeLigands } from "./protein/proteinData";
import { HIGHLIGHT_COLOR, LABEL_SIZE, labelColor, MODE_NAMES, offerViewTools, placeLabels, prepareViewTools, runViewTool } from "./protein/viewTools";
import { chainIds, sections, spanText } from "./protein/residues";
import { claudeStatus, marksOf, partSpan, selectionStatus, shortName, userHighlight } from "./protein/selection";
import { ELEMENT_COLOR, PLDDT_COLOR, PLDDT_NAME, SS_COLOR, SS_NAME, rainbow, residueColorer } from "./protein/colors";

// Chat-Einstieg für Proteine (E8, Cartoon seit E13): generate_molecule und
// generate_3d liefern type "protein". Kopf = Protein, Organismus, Quelle.
// Zeichenfläche: Cartoon über die Mol*-Engine (WebGL, erst hier geladen —
// protein/loadEngine.js). Startet sie nicht (kein WebGL-Kontext, Script
// blockiert, Engine wirft), bleibt die SVG-Spur stehen, die während des
// Ladens ohnehin schon zu sehen ist — nie eine leere Fläche.
// Umschalter: Farbe nach Sekundärstruktur / Kette / Regenbogen N→C /
// Konfidenz (nur AlphaFold); Darstellung Cartoon / Spur; Ansicht zurücksetzen.
//
// Umbau C (17.11.2026, Spezifikation §5.12): Hauptreiter Structure/Scheme im Kopf, die Achsen
// als Unterreiter und „Reset“ als ruhiger Knopf in der StageBar, Bühne volle Breite × 440 (Chat; bis W22 520)
// in Struktur und Schema gleich, darunter Legende als Zeile und genau eine Hint-Zeile
// (Bildunterschrift des Schemas, Herkunft). Maße und Farben der Flächen: styles/c-protein-3d-anki.css.
//
// W21 (28.12.2026): Claude sieht und steuert die gehostete Bänderansicht über Panel-Werkzeuge
// (protein/viewTools.js). Lokal (Mol*) gibt es sie nicht: Claude ruft Werkzeuge nur bei entfernten Konnektoren.
// Jede Änderung legt die Ansicht davor auf einen Stapel, „Previous view“ nimmt sie Schritt für Schritt zurück.
//
// W22 (28.12.2026): Stränge und Helices als Knöpfe unter dem Bild. Auswahl des Nutzers und Hervorhebung durch
// Claude teilen sich einen Platz (`marked`): Es gilt immer genau eine, und Bild, Statuszeile, Kontext und Satz
// lesen dieselbe. Ersetzt der Nutzer Claudes Hervorhebung, holt „Previous view“ sie zurück.

const MODES = [
  ["ss", "Secondary"],
  ["chain", "Chain"],
  ["rainbow", "Rainbow N→C"],
  ["plddt", "Confidence"],
];
const STYLES = [
  ["cartoon", "Cartoon"],
  ["trace", "Trace"],
];
// Einblend-Drehung wie der Molekül-3D-Viewer (Ball3DCanvas): ~40° um y, 1,2 s
const INTRO_TURN = 0.7;
const INTRO_MS = 1200;

const HISTORY_MAX = 20;

// Austauschbare Naht für die DOM-Tests (jsdom hat kein WebGL).
export const viewerDeps = { loadEngine, createRibbon };

function introWanted() {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return false;
  return !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function legendFor(mode, protein) {
  if (mode === "chain") return protein.chains.map((c) => [c.color, `${c.label} (${c.id})`]);
  if (mode === "plddt") return ["4", "3", "2", "1"].map((k) => [PLDDT_COLOR[k], PLDDT_NAME[k]]);
  if (mode === "rainbow") return [[rainbow(0), "N-terminus"], [rainbow(1), "C-terminus"]];
  return ["H", "E", "C"].map((k) => [SS_COLOR[k], SS_NAME[k]]);
}

/** „heme b (HEM) ×4“, „Zn²⁺“ — gleiche Gruppen zusammengefasst. */
export function ligandLegend(ligands = []) {
  const groups = new Map();
  for (const l of decodeLigands(ligands)) {
    const key = `${l.name}|${l.code}`;
    const g = groups.get(key) || { ...l, count: 0 };
    g.count += 1;
    groups.set(key, g);
  }
  return [...groups.values()].map((g) => {
    // Ion: Elementfarbe der Kugel; organische Gruppe (auch Häm mit Fe): grau wie
    // ihre Kohlenstoff-Stäbe — Fe-Orange läse sich sonst wie eine Kettenfarbe
    const ion = g.elements.length === 1;
    const label = g.code.length <= 2 || g.name === g.code ? g.name : `${g.name} (${g.code})`;
    return { color: ion ? ELEMENT_COLOR[g.elements[0]] || ELEMENT_COLOR.C : ELEMENT_COLOR.C, text: label + (g.count > 1 ? ` ×${g.count}` : "") };
  });
}

/** CSS-Farbe → "#rrggbb" (die Engine braucht Hex; der Host liefert rgb()). */
export function cssHex(color, doc = typeof document !== "undefined" ? document : null) {
  if (/^#[0-9a-f]{6}$/i.test(color || "")) return color;
  const m = /rgba?\(\s*(\d+)[\s,]+(\d+)[\s,]+(\d+)/i.exec(color || "");
  if (m) return "#" + m.slice(1, 4).map((v) => Number(v).toString(16).padStart(2, "0")).join("");
  return "#ffffff";
}

/** Halbe Ausdehnung in x/y (Å) um den Mittelpunkt der Box — für die Ruhekamera. */
export function frameOf(segs, ligands = []) {
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  const take = ([x, y]) => { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); };
  for (const s of segs) s.ca.forEach(take);
  for (const l of decodeLigands(ligands)) l.xyz.forEach(take);
  if (!Number.isFinite(x0)) return { cx: 0, cy: 0, halfW: 10, halfH: 10 };
  return { cx: (x0 + x1) / 2, cy: (y0 + y1) / 2, halfW: (x1 - x0) / 2 + 2.5, halfH: (y1 - y0) / 2 + 2.5 };
}

/**
 * Untertitel des Servers → { origin, note }: der Untertitel nennt nur die Herkunft (PDB, Ketten,
 * Reste); „from the complex with … ; the antigen is not shown“ wandert in die Hint-Zeile (§5.12).
 */
export function splitSubtitle(text = "") {
  const parts = String(text || "").split(" · ");
  const at = parts.findIndex((p) => /^from the /i.test(p));
  if (at < 0) return { origin: String(text || ""), note: "" };
  return { origin: parts.slice(0, at).concat(parts.slice(at + 1)).join(" · "), note: parts[at] };
}

/** Farbe Richtung Hintergrund zurücknehmen; ein Rest der Färbung bleibt erkennbar. */
function faded(color, paper) {
  const part = (hex, i) => parseInt(hex.slice(i, i + 2), 16);
  return "#" + [1, 3, 5].map((i) => Math.round(part(color, i) * 0.24 + part(paper, i) * 0.76).toString(16).padStart(2, "0")).join("");
}

function sceneColors(segs, mode, highlight = null, paper = "#ffffff") {
  const colorOf = residueColorer(segs, mode);
  const colors = new Map();
  for (const seg of segs) seg.ca.forEach((_, i) => {
    const key = `${seg.chain.id}:${seg.seq0 + i}`;
    const own = colorOf(seg, i);
    colors.set(key, !highlight ? own : highlight.keys.has(key) ? HIGHLIGHT_COLOR : faded(own, paper));
  });
  return colors;
}

const KINDS = [["E", "Strands"], ["H", "Helices"]];

const highlightText = (h) => `${h.label ? `${h.label}: ` : ""}${h.chain} ${spanText(h.shown, 6)}`;
const xml = (t) => t.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);

export default function ProteinView({ data }) {
  const app = useAppBridge();
  const protein = data.protein || { chains: [] };
  const viewer = useRef(null);
  const host = useRef(null);
  const ctl = useRef(null);
  const [mode, setMode] = useState(protein.colorBy === "chain" ? "chain" : "ss");
  const [style, setStyle] = useState("cartoon");
  const [engine, setEngine] = useState("loading"); // loading | ready | failed
  const [resetKey, setResetKey] = useState(0);
  // Claude: { segs, chain, label, keys, points, shown } · Nutzer: { segs, by: "user", parts, keys, points }
  const [marked, setMarked] = useState(null);
  const [kind, setKind] = useState("E"); // Knöpfe für Stränge oder Helices …
  const [chain, setChain] = useState(null); // … dieser Kette (null = die erste)
  const [pinLabels, setPinLabels] = useState(true);
  const [history, setHistory] = useState([]); // Ansichten vor Claudes Änderungen, die letzte zuletzt
  const [paper, setPaper] = useState("#ffffff");
  // Antikörper: Struktur | Schema; allgemeiner Fall öffnet auf dem Schema
  const scheme = protein.scheme || null;
  const [pane, setPane] = useState(scheme?.start === "scheme" ? "scheme" : "structure");
  const onScheme = scheme && pane === "scheme";
  const isModel = protein.source === "alphafold";
  const modes = MODES.filter(([key]) => (key !== "plddt" || isModel) && (key !== "chain" || protein.chains.length > 1));
  const segs = useMemo(() => layout(protein), [protein]);
  const ligands = useMemo(() => ligandLegend(protein.ligands), [protein.ligands]);
  const ready = engine === "ready";
  // Hervorhebung und Stapel gelten nur für das Protein, zu dem sie gehören; der Stapel nur in 3D (Kamera)
  const highlight = marked?.segs === segs ? marked : null;
  const byChain = useMemo(() => new Map(chainIds(segs).map((id) => [id, sections(segs, id)]).filter(([, list]) => list.length)), [segs]);
  const listed = byChain.get(chain) ? chain : [...byChain.keys()][0];
  const kinds = KINDS.filter(([k]) => (byChain.get(listed) || []).some((p) => p.kind === k));
  const shownKind = kinds.some(([k]) => k === kind) ? kind : kinds[0]?.[0];
  const choices = (byChain.get(listed) || []).filter((p) => p.kind === shownKind);
  const parts = highlight?.parts || [];
  const marks = useMemo(() => marksOf(highlight, pinLabels), [highlight, pinLabels]);
  const steps = ready ? history.filter((h) => h.segs === segs) : [];
  const { flush, attach, dropPicture } = useModelContextReport(
    // Ohne laufende 3D-Ansicht steht die SVG-Spur da, gleich welche Darstellung gewählt ist
    proteinContext(data, { segs, colour: MODE_NAMES[mode], style: ready ? style : "trace", highlight, scheme: Boolean(onScheme) }), data.name || "protein");
  // Etappe 5: Untertitel = was man sieht (Eintrag, Ketten, Reste); der Bedienhinweis steht
  // knapp unter der Fläche wie beim 3D-Modell, statt als zweite Zeile im Kopf.
  const hint = ready
    ? "Drag to rotate · pinch or ⌘/Ctrl+scroll to zoom · right-drag to move"
    : "Drag to rotate";
  const { origin, note } = splitSubtitle(protein.subtitle);
  const subtitle = `${origin}${isModel && !(protein.subtitle || "").includes("predicted") ? " · predicted" : ""}`;
  const canExpand = useCanExpand();

  // Engine starten — einmal je Datensatz; Fehlschlag = SVG-Spur bleibt.
  useEffect(() => {
    let alive = true;
    let made = null;
    setEngine("loading");
    (async () => {
      try {
        if (!segs.length) throw new Error("no backbone");
        const frame = frameOf(segs, protein.ligands);
        const colors = sceneColors(segs, mode);
        const background = cssHex(panelBackground(host.current));
        setPaper(background);
        if (data.remote) {
          // Gehostet: kleiner eigener Zeichner, das Panel bleibt unter der Größengrenze des Verzeichnisses
          made = await viewerDeps.createRibbon(host.current, { segs, frame, colors, fallback: SS_COLOR.C },
            { background, style, onLost: () => alive && setEngine("failed"), onDraw: followLabel, onUser: () => live.current.dropPicture() });
        } else {
          const api = await viewerDeps.loadEngine();
          if (!alive || !host.current) return;
          made = await api.create(host.current, {
            protein: proteinMmcif(segs), ligands: ligandMmcif(protein.ligands), colors, fallback: SS_COLOR.C,
          }, { background, style, frame });
        }
        if (!alive) {
          made.dispose();
          return;
        }
        ctl.current = made;
        setEngine("ready");
      } catch (err) {
        if (/no ribbon/.test(err?.message || "")) {
          if (alive) setEngine("trace"); // nur einzelne Reste: kein Ausfall, die Spur zeigt sie
          return;
        }
        if (alive) setEngine("failed");
        if (typeof console !== "undefined") console.warn("protein cartoon unavailable, showing the backbone trace:", err?.message || err);
      }
    })();
    return () => {
      alive = false;
      ctl.current = null;
      made?.dispose();
    };
    // Farbe/Darstellung folgen per eigenem Effekt, ohne Neuaufbau
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [segs, protein.ligands, data.remote]);

  // Einblend-Drehung erst nach dem Umschalten auf „ready“: dann stehen Leisten
  // und Hinweis, und die Ruhelage passt zur endgültigen Fläche
  useEffect(() => {
    if (!ready || !introWanted()) return undefined;
    const id = requestAnimationFrame(() => ctl.current?.intro?.(INTRO_TURN, INTRO_MS));
    return () => cancelAnimationFrame(id);
  }, [ready]);

  useEffect(() => {
    if (ready) ctl.current?.setColors(sceneColors(segs, mode, highlight, paper)).catch(() => setEngine("failed"));
  }, [mode, ready, segs, highlight, highlight ? paper : ""]);
  useEffect(() => {
    if (ready) ctl.current?.setStyle(style).catch(() => setEngine("failed"));
  }, [style, ready]);

  // Hell/dunkel folgt dem Host auch nach dem Start (Desktop schaltet live um)
  useEffect(() => {
    if (!ready || typeof window.matchMedia !== "function") return undefined;
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const follow = () => {
      const background = cssHex(panelBackground(host.current));
      ctl.current?.setBackground?.(background);
      setPaper(background);
    };
    mq.addEventListener?.("change", follow);
    return () => mq.removeEventListener?.("change", follow);
  }, [ready]);

  // Maß der Bildfläche für die SVG-Spur: viewBox = Pixel der Fläche, damit der
  // Rückfall sie ausfüllt wie der Cartoon (sonst 480 × 330 mit Briefkasten).
  // Ohne Layout (jsdom) bleibt es beim Vorgabemaß der Spur.
  const [stageSize, setStageSize] = useState({});
  useEffect(() => {
    const el = viewer.current;
    if (!el || typeof ResizeObserver === "undefined") return undefined;
    const measure = () => {
      const w = Math.round(el.clientWidth), h = Math.round(el.clientHeight);
      if (w > 0 && h > 0) setStageSize((s) => (s.width === w && s.height === h ? s : { width: w, height: h }));
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const resetView = () => {
    setMarked(null);
    dropPicture();
    if (ready) ctl.current?.resetView();
    else setResetKey((k) => k + 1);
  };

  // --- Claudes Werkzeuge (W21) ---------------------------------------------------------------
  // Der Zeichner lebt länger als ein Rendern: Er und die Werkzeuge lesen den Stand immer über `live`.
  const labels = useRef(null);
  const live = useRef({});
  live.current = { mode, style, pane, highlight, marks, segs, dropPicture, modes: modes.map(([key]) => key) };
  const lastProject = useRef(null);

  // Nach jedem Bild: Beschriftungen an ihre Abschnitte rücken, ohne React
  function followLabel(project, w, h) {
    lastProject.current = [project, w, h];
    const els = labels.current?.children;
    if (!els?.length) return;
    placeLabels(live.current.marks, project, w, h).forEach((at, i) => {
      els[i]?.setAttribute("visibility", at ? "visible" : "hidden");
      if (!at || !els[i]) return;
      els[i].setAttribute("x", at.x.toFixed(1));
      els[i].setAttribute("y", at.y.toFixed(1));
    });
  }
  // „Pin labels“ ändert keine Farbe, also zeichnet der Zeichner nicht neu: mit der letzten Projektion nachrücken
  useEffect(() => { if (ready && lastProject.current) followLabel(...lastProject.current); });
  const labelSpots = () => [...(labels.current?.children || [])]
    .filter((el) => el.getAttribute("visibility") === "visible")
    .map((el) => ({ x: Number(el.getAttribute("x")), y: Number(el.getAttribute("y")), text: el.textContent }));

  // --- Auswahl des Nutzers (W22) ---------------------------------------------------------------
  const ownLabel = highlight?.note || "";
  function choose(next) {
    // Claudes Hervorhebung ginge sonst verloren; nur sie, Kamera und Farben hat der Nutzer nicht angefasst
    if (highlight && !highlight.parts && ready) setHistory([...steps, { segs, highlight }].slice(-HISTORY_MAX));
    dropPicture();
    setMarked(userHighlight(segs, next, ownLabel));
  }
  const setNote = (text) => {
    dropPicture();
    setMarked(userHighlight(segs, parts, text));
  };
  const chosen = parts.map((p) => p.id);
  const pickIds = (ids) => {
    const all = new Map([...byChain.values()].flat().map((p) => [p.id, p]));
    choose(ids.map((id) => all.get(id)).filter(Boolean));
  };
  const every = choices.map((p) => p.id);
  const hasAll = every.length > 0 && every.every((id) => chosen.includes(id));
  useEscape(Boolean(highlight) && !onScheme, () => choose([]));

  function apply(next) {
    flushSync(() => {
      if ("highlight" in next) setMarked(next.highlight);
      if ("mode" in next) setMode(next.mode);
      if ("style" in next) setStyle(next.style);
      if ("pane" in next) setPane(next.pane);
    });
  }

  useEffect(() => prepareViewTools(app), [app]);
  useEffect(() => {
    if (!ready || !data.remote || !ctl.current?.picture) return undefined;
    const structure = [
      `${protein.title || data.name} (${isModel ? "AlphaFold model" : "PDB"} ${protein.identifier || "unknown"},`,
      `chain${chainIds(segs).length > 1 ? "s" : ""} ${chainIds(segs).join(", ")}).`,
    ].join(" ");
    const build = document.querySelector('meta[name="chempane-build"]')?.content || "unknown";
    const env = {
      segs: () => segs,
      engine: () => ctl.current,
      state: () => live.current,
      facts: () => ({ structure, build }),
      still: () => !introWanted(),
      change(patch) {
        const { mode, style, pane, highlight } = live.current; // eslint-disable-line no-shadow
        // Die Hervorhebung nur, wenn Claude sie ändert: Eine Auswahl, die der Nutzer nach einer Drehung trifft,
        // soll „Previous view“ nicht mit der Drehung zurücknehmen
        const before = { segs, camera: ctl.current.getView(), mode, style, pane, ...("highlight" in patch ? { highlight } : {}) };
        // Hinter dem Schema sähe der Nutzer die Änderung nicht
        flushSync(() => setHistory((h) => [...h.filter((s) => s.segs === segs), before].slice(-HISTORY_MAX)));
        live.current.dropPicture();
        apply({ ...patch, pane: "structure" });
      },
      paint(ctx, scale) {
        const spots = labelSpots();
        if (!spots.length) return;
        ctx.font = `600 ${LABEL_SIZE * scale}px system-ui, sans-serif`;
        ctx.textAlign = "center";
        ctx.lineJoin = "round";
        ctx.lineWidth = 4 * scale;
        ctx.strokeStyle = cssHex(panelBackground(host.current));
        ctx.fillStyle = labelColor(ctx.strokeStyle);
        for (const spot of spots) {
          ctx.strokeText(spot.text, spot.x * scale, spot.y * scale);
          ctx.fillText(spot.text, spot.x * scale, spot.y * scale);
        }
      },
      attach,
    };
    return offerViewTools(app, (name, args) => runViewTool(env, name, args));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, app, segs, data.remote, attach]);

  function previousView() {
    const before = steps[steps.length - 1];
    if (!before) return;
    setHistory(steps.slice(0, -1));
    dropPicture();
    apply(before);
    if (before.camera) ctl.current?.setView?.(before.camera, introWanted() ? 300 : 0);
  }

  async function exportSource() {
    if (onScheme) return serializeLiveSvg(viewer.current?.querySelector("svg[data-igg-scheme]"));
    if (ready && ctl.current) {
      const box = host.current.getBoundingClientRect();
      const w = Math.round(box.width), h = Math.round(box.height);
      const snap = await ctl.current.snapshot(3);
      const behind = cssHex(panelBackground(host.current));
      return `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">`
        + `<image href="${snap.url}" width="${w}" height="${h}"/>`
        + labelSpots().map((spot) => `<text x="${spot.x}" y="${spot.y}" text-anchor="middle" font-family="system-ui, sans-serif" font-size="${LABEL_SIZE}" font-weight="600" `
          + `fill="${labelColor(behind)}" stroke="${behind}" stroke-width="4" stroke-linejoin="round" paint-order="stroke">${xml(spot.text)}</text>`).join("")
        + "</svg>";
    }
    return serializeLiveSvg(viewer.current?.querySelector("svg[data-backbone]"));
  }

  // Eine Hint-Zeile unter der Legende: Bildunterschrift (Schema), „from the complex …“, dann die Quelle.
  const sentence = (t) => (t && !/[.!?]$/.test(t) ? `${t}.` : t);
  const noteText = [sentence(scheme?.caption), sentence(note ? note[0].toUpperCase() + note.slice(1) : ""), protein.citation]
    .filter(Boolean).join(" ");
  const legend = onScheme ? SCHEME_LEGEND : legendFor(mode, protein);

  return (
    <Panel kind="protein" fill className="protein-panel">
      <PanelHead
        title={protein.title || data.name}
        subtitle={subtitle}
        tabs={scheme ? (
          <Tabs label="View" value={pane} onChange={setPane}
            tabs={[{ key: "structure", label: "Structure" }, { key: "scheme", label: "Scheme" }]} />
        ) : null}
        expand={canExpand ? <ExpandButton /> : null}
      />
      {/* Die StageBar bleibt auch im Schema stehen (dann nur der Hinweis), damit die Bühne beim
          Reiterwechsel weder in der Höhe noch in der Lage springt. */}
      <StageBar
        className="protein-bar"
        left={onScheme ? null : (
          <>
            {modes.length > 1 && (
              <Tabs label="Colour by" size="sm" value={mode} onChange={setMode} tabs={modes.map(([key, label]) => ({ key, label }))} />
            )}
            {ready && (
              <Tabs label="Representation" size="sm" value={style} onChange={setStyle} tabs={STYLES.map(([key, label]) => ({ key, label }))} />
            )}
          </>
        )}
        hint={onScheme ? "Domain scheme, not to scale" : "Drag to rotate"}
        right={onScheme && !steps.length ? null : (
          <>
            {steps.length > 0 && (
              <Button className="protein-previous" onClick={previousView} title="Back to the previous view">Previous view</Button>
            )}
            {!onScheme && <Button className="protein-reset" onClick={resetView} title="Back to the starting view">Reset</Button>}
          </>
        )}
      />
      <Stage ref={viewer} data-protein-viewer={engine} className="protein-stage" title={onScheme ? undefined : hint}>
        {!ready && <BackboneCanvas key={resetKey} chains={protein.chains} colorBy={mode} {...stageSize}
          colors={highlight ? sceneColors(segs, mode, highlight, paper) : null} marks={marks} labelFill={labelColor(paper)} />}
        <div ref={host} data-cartoon-host="" className="protein-cartoon-host" data-shown={ready && !onScheme ? "" : undefined} />
        {/* Hinter dem Schema nur ausgeblendet: Der Zeichner rückt die Beschriftung erst beim nächsten Bild zurecht */}
        {ready && data.remote && marks.length > 0 && (
          <svg data-highlight-label="" aria-hidden="true" style={{ display: onScheme ? "none" : undefined, position: "absolute", inset: 0, width: "100%", height: "100%", pointerEvents: "none" }}>
            <g ref={labels}>
              {marks.map((m) => (
                <text key={m.text} visibility="hidden" textAnchor="middle" fontSize={LABEL_SIZE} fontWeight="600"
                  style={{ fill: labelColor(paper), stroke: "var(--bg)", strokeWidth: 4, strokeLinejoin: "round", paintOrder: "stroke" }}>
                  {m.text}
                </text>
              ))}
            </g>
          </svg>
        )}
        {onScheme && (
          <div className="protein-scheme">
            <IgGScheme highlight={scheme.highlight} caption={scheme.caption} />
          </div>
        )}
      </Stage>
      {byChain.size > 0 && (
        <div className="select-panel" data-behind={onScheme ? "" : undefined} aria-hidden={onScheme ? true : undefined}>
          <SelectChips key={`${listed}:${shownKind}`} label={`${shownKind === "E" ? "Strands" : "Helices"} of chain ${listed}`} color={HIGHLIGHT_COLOR}
            lead={[
              { label: byChain.size > 1 ? "Whole protein" : "Whole chain", pressed: !highlight, onClick: () => choose([]) },
              ...(choices.length > 1 ? [{ label: shownKind === "E" ? "All strands" : "All helices", pressed: hasAll,
                onClick: () => pickIds(hasAll ? chosen.filter((id) => !every.includes(id)) : [...chosen.filter((id) => !every.includes(id)), ...every]) }] : []),
            ]}
            items={choices.map((p) => ({ id: p.id, label: shortName(p), detail: partSpan(p) }))}
            selected={chosen} onToggle={(id) => pickIds(toggled(chosen, id))}
            before={(kinds.length > 1 || byChain.size > 1) && (
              <div className="select-axes">
                {kinds.length > 1 && <Tabs label="Kind of section" size="sm" value={shownKind} onChange={setKind}
                  tabs={kinds.map(([key, name]) => ({ key, label: name }))} />}
                {byChain.size > 1 && <Tabs label="Chain" size="sm" value={listed} onChange={setChain}
                  tabs={[...byChain.keys()].map((id) => ({ key: id, label: id, title: `Chain ${id}` }))} />}
              </div>
            )} />
          <SelectionStatus color={HIGHLIGHT_COLOR}
            text={highlight ? (highlight.parts ? selectionStatus(parts, byChain.size) : claudeStatus(highlight)) : ""}
            hint={`Pick a ${shownKind === "E" ? "strand" : "helix"} to mark it in the structure`}
            note={parts.length && (data.remote || !ready) ? { value: ownLabel, set: setNote } : undefined}
            pins={parts.length > 1 && !ownLabel.trim() && (data.remote || !ready) ? { on: pinLabels, toggle: () => { dropPicture(); setPinLabels((on) => !on); } } : undefined}
            onClear={() => choose([])} />
        </div>
      )}
      <div className="protein-extras">
        <div className="protein-legend">
          {highlight && !highlight.parts && !onScheme && (
            <span data-highlight="" className="legend-item">
              <span className="legend-swatch" style={{ background: HIGHLIGHT_COLOR }} />
              {highlightText(highlight)}
            </span>
          )}
          {legend.map(([color, text]) => (
            <span key={text} className="legend-item">
              <span className="legend-swatch" style={{ background: color }} />
              {text}
            </span>
          ))}
          {!onScheme && ligands.map(({ color, text }) => (
            <span key={`lig-${text}`} data-ligand="" className="legend-item">
              <span className="legend-swatch is-dot" style={{ background: color }} />
              {text}
            </span>
          ))}
        </div>
        {engine === "failed" && !onScheme && (
          <Hint tone="warn">3D cartoon unavailable here (no WebGL) — showing the backbone trace.</Hint>
        )}
        {noteText && <Hint className="protein-note" data-scheme-caption={scheme?.caption ? "" : undefined} title={noteText}>{noteText}</Hint>}
      </div>
      <ContinueRow actions={proteinFollowUps(data, onScheme ? null : highlight)} flush={flush} />
      <PanelFoot files={fileEntries(data.files)}>
        <ExportPngButton size="sm" allowServerSave={!data.remote}
          filename={`${data.name || "protein"}-${data.remote && !ready ? "trace" : "cartoon"}`}
          getSvg={exportSource}
          background={() => panelBackground(viewer.current)} />
      </PanelFoot>
    </Panel>
  );
}
