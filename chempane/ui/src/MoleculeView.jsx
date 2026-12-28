import React, { useCallback, useEffect, useId, useRef, useState } from "react";
import AmbiguousView from "./AmbiguousView";
import Formula from "./components/Formula";
import FunctionalGroupList, { GroupNote } from "./components/FunctionalGroupList";
import HybridizationRow from "./components/HybridizationRow";
import ExportPngButton from "./components/ExportPngButton";
import { markedSvg } from "./utils/markedSvg.js";
import { fileEntries } from "./components/PanelFooter";
import AddToAnkiButton from "./components/AddToAnkiButton";
import SourceList from "./components/SourceList";
import StereoNote, { useStereoHighlight } from "./components/StereoNote";
import Ball3DCanvas from "./components/Ball3DCanvas";
import StructureCanvas from "./components/StructureCanvas";
import ViewToggle from "./components/ViewToggle";
import ExpandButton from "./components/ExpandButton";
import ContinueRow from "./components/ContinueRow";
import StudyPanel from "./components/StudyPanel";
import { Button, Chip, Facts, Hint, Panel, PanelBody, PanelFoot, PanelHead, PanelState, Stage, StageBar } from "./components/Panel";
import { SelectionStatus, useEscape } from "./components/Selection";
import { useModelContextReport } from "./ModelContext";
import { atomFollowUps, moleculeFollowUps, studyFollowUps } from "./utils/followUps.js";
import { atomLine } from "./utils/atomInfo.js";
import { cleanNote } from "./utils/selection.js";
import { describeStereo, drawnOf, moleculeContext, moleculeSummary, studyItems } from "./utils/modelContext.js";
import { useAppBridge, useHostContext } from "./AppContext";
import { canRequestFullscreen } from "./utils/useHostLayout";
import { panelBackground, serializeLiveSvg } from "./utils/serializeSvg";
import { extractToolError, loadToolData, TOOL_ERROR_FALLBACK } from "./utils/toolData";
import { canUseTool } from "./utils/remoteTools.js";
import { STEREO_COLOR } from "./utils/highlight.js";

// Ein ruhiger Satz statt eines Stacktrace: der Klick muss sichtbar landen,
// sonst sieht ein Fehlschlag aus wie ein toter Knopf.
export const DATA_LOAD_ERROR =
  "The data sheet could not be loaded. Click Data again to retry.";
export const VIEW_LOAD_ERROR =
  "This drawing could not be loaded. Click the button again to retry.";
export const VARIANTS_LOAD_ERROR =
  "The stereoisomers could not be loaded. Click Show variants again to retry.";
export const CONFORMER_LOAD_ERROR =
  "The 3D model could not be loaded. Click 3D again to retry.";

// Spiegel der Server-Grenze (generator.MAX_OPEN_STEREO): mehr offene Elemente
// waeren 16+ Bilder, der Server lehnt ab — dann gar kein Knopf.
const MAX_OPEN_STEREO = 3;

// initialSheet: ein schon geholtes DatabasePayload (DatabaseView, Etappe 3) — dann startet
// die Ansicht im Data-Reiter und holt nichts nach; Struktur, 3D, Study wie gewohnt.
export default function MoleculeView({ data, expandable = true, initialSheet = null }) {
  const app = useAppBridge();
  const hostContext = useHostContext();
  const uid = useId();
  // Hover = Vorschau, pinned = festgehaltene Auswahl (U4): getrennt, damit das
  // Verlassen eines Atoms oder Chips die Auswahl nie löscht. Angezeigt wird der
  // Hover, sonst die Auswahl. pinned: {kind:"group",name} | {kind:"atom",idx,el} | {kind:"ordered"} | null.
  // Hat das Modell eine Markierung bestellt (generate_molecule highlight=…), startet das Panel mit ihr:
  // eine Gruppe als festgehaltener Chip, alles andere als {kind:"ordered"} — derselbe eine Pin,
  // also ersetzen andere Chips sie und Clear löst sie wie jede Auswahl.
  const [hoveredGroup, setHoveredGroup] = useState(null);
  const [pinned, setPinned] = useState(() => orderedPin(data));
  // Hybridisierung: eigene Vorschau, aber derselbe eine Pin — eine Gruppe oder ein Atom
  // festzuhalten löst das Etikett und umgekehrt (nie zwei Festlegungen zugleich).
  const [hybHover, setHybHover] = useState(null);
  const [hybPinned, setHybPinned] = useState(null);
  // Zugeklappt, bis jemand danach fragt: die Zeile kostet Höhe, und das Panel soll ohne sie
  // aussehen wie vorher (bei 1000×700 rollte der Structure-Reiter sonst).
  const [hybOpen, setHybOpen] = useState(false);
  const [turn3d, setTurn3d] = useState(0); // „Reset view“ hängt das 3D-Modell neu ein (Etappe 5)
  const [view, setView] = useState(initialSheet ? "data" : "structure");
  // Lernmodus (U4b): Schlüssel der aufgedeckten Stücke ("name", "formula",
  // "mass", "cas", "group:<Name>") und die Gruppe, die gerade leuchtet.
  const [revealed, setRevealed] = useState([]);
  const [studyFocus, setStudyFocus] = useState(null);
  // Skelettformel ⇄ alle H ⇄ Fischer ⇄ Haworth — eine eigene Achse neben
  // Struktur/Daten. Das Payload sagt nur, welche Ansichten es gibt; der erste
  // Klick holt die Zeichnung, danach Cache wie beim Datenblatt (26.10.:
  // eager waren sie mehr als die Hälfte jeder Antwort). Ein zweiter Klick auf
  // denselben Knopf führt zur Skelettformel zurück.
  // Hat das Modell eine Ansicht selbst angefordert (view=…), liegt sie schon
  // im Payload: das Panel startet dort und lädt sie nicht noch einmal.
  const [drawing, setDrawing] = useState(() => (data.initialView && data.viewSvg ? data.initialView : "skeletal"));
  const [drawingCache, setDrawingCache] = useState(() => (data.initialView && data.viewSvg
    ? { [data.initialView]: { svg: data.viewSvg, atoms: data.viewAtoms || [], newman: data.newman, message: data.message || "" } } : {}));
  // Newman: drawingCache.newman ist die gezeigte Zeichnung; dieser Cache hält jede
  // geholte Bindung × Winkel ("C2-C3|180", "C2-C3|default" für den Standardwinkel).
  const [newmanCache, setNewmanCache] = useState(() => (data.initialView === "newman" && data.viewSvg && data.newman
    ? newmanEntries({ svg: data.viewSvg, atoms: [], newman: data.newman }) : {}));
  const [newmanBusy, setNewmanBusy] = useState("");
  const newmanInFlight = useRef(new Set());
  const wantedNewman = useRef("");
  const [drawingBusy, setDrawingBusy] = useState("");
  // false, true (Laden gescheitert: erneut klicken) oder der Satz des Servers, warum es die
  // Zeichnung nicht gibt (gehostet: zu groß für eine Antwort) — dann hilft kein zweiter Klick.
  const [drawingFailed, setDrawingFailed] = useState(false);
  // Ansichten, die der Server mit Begründung verweigert hat: ein weiterer Klick fragt nicht neu.
  const refusedDrawing = useRef({});
  // Je Ansicht ein eigener Flug: ein zweiter Klick auf eine andere Ansicht,
  // während die erste lädt, holt seine Zeichnung selbst — der zuletzt gewählte
  // Zustand gewinnt (Fund d, 09.11.). Nur derselbe Knopf doppelt wird geblockt.
  const drawingInFlight = useRef(new Set());
  const wantedDrawing = useRef(drawing);
  // 3D-Knopf: dieselbe Achse wie All H, nur ein anderes Werkzeug dahinter
  // (generate_3d, lazy, dann Cache). Zeigt er, weicht die 2D-Zeichnung —
  // eine Zeichenfläche, nie zwei. Ein 2D-Knopf holt sie zurück.
  const [conformer, setConformer] = useState(null);
  const [show3d, setShow3d] = useState(false);
  const [conformerBusy, setConformerBusy] = useState(false);
  const [conformerFailed, setConformerFailed] = useState(false);
  const conformerInFlight = useRef(false);
  const wanted3d = useRef(false);
  const viewer3d = useRef(null); // Fläche der Kuhle: Export PNG liest dort das aktuelle SVG
  // Gecachtes DatabasePayload. Nur Erfolge landen hier — ein Fehlschlag bleibt
  // wiederholbar, statt sich als leeres Datenblatt einzubrennen.
  const [sheet, setSheet] = useState(initialSheet);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);
  const inFlight = useRef(false); // blockiert den re-entranten Doppelklick
  // Zuletzt geaeusserter Wunsch des Nutzers. Waehrend das Datenblatt laedt,
  // kann er zurueck auf die Struktur klicken — das eintreffende Ergebnis darf
  // ihm die Ansicht dann nicht wieder wegziehen. Bei PubChem-Latenz ist das
  // kein Randfall.
  const wanted = useRef(initialSheet ? "data" : "structure");
  // Stereo-Varianten: einmal geholt, dann gecacht wie das Datenblatt.
  const [variants, setVariants] = useState(null);
  const [showVariants, setShowVariants] = useState(false);
  const [variantsLoading, setVariantsLoading] = useState(false);
  const [variantsFailed, setVariantsFailed] = useState(false);
  const variantsInFlight = useRef(false);

  const props = data.properties || {};
  // Welchen PubChem-Datensatz die Zahlen beschreiben. Steht im Kopf, weil ein
  // falsch aufgeloester Name sonst nirgends auffaellt: die Struktur passt dann
  // zu den Werten, nur eben zum falschen Stoff.
  // Panel-Umbau A (§5.2): das Datenblatt (lookup_molecule_data) kennt den Titel nicht, nur die CID —
  // dann steht „PubChem CID n“ im Untertitel statt gar keiner Herkunft.
  const record = props.pubchemTitle
    ? `PubChem: ${props.pubchemTitle}${props.cid ? ` (CID ${props.cid})` : ""}`
    : props.cid ? `PubChem CID ${props.cid}` : "";
  const groups = data.functionalGroups || [];
  // Die Indizes gelten für die Atomliste der Skelettformel; ohne sie (abgekürzte Gruppen) keine Chips.
  const hybGroups = data.atoms?.length ? data.hybridization || [] : [];
  const canHyb = hybGroups.length > 0 && !(show3d && conformer) && (drawingCache[drawing] ? drawing : "skeletal") === "skeletal";
  // Die bestellte Markierung gilt der Skelettformel (Atomindizes wie dort); eine Gruppe folgt dem Chip.
  const ordered = data.highlight?.atomIndices?.length ? data.highlight : null;
  const orderedActive = Boolean(ordered) && (pinned?.kind === "ordered"
    || (pinned?.kind === "group" && Boolean(ordered.group) && pinned.name === ordered.group));
  const orderedOverlay = pinned?.kind === "ordered" && ordered && !(show3d && conformer)
    && (drawingCache[drawing] ? drawing : "skeletal") === "skeletal"
    ? { atomIndices: ordered.atomIndices, color: ordered.color } : undefined;
  // W22: Das Stereozentrum teilt sich den einen Pin mit Gruppe und Atom
  const stereo = useStereoHighlight(data.stereoWarnings || [], pinned?.kind === "stereo", () => {
    setHybPinned(null);
    setPinned((p) => (p?.kind === "stereo" ? null : { kind: "stereo" }));
  });
  const formula = data.formula ?? props.formula;
  const smiles = data.smiles ?? props.smiles;
  // SMILES zuerst: die sind laut Tool-Doku immer aufloesbar, ein Name kann
  // danebengehen.
  const query = smiles || data.name || "";
  // Export folgt der Ansicht: der PNG-Knopf nimmt dieselbe Zeichnung wie die Flaeche.
  // Projektionen tragen keine Atomliste — dort gibt es keine Overlays.
  const views = data.viewRequest ? data.views || [] : [];
  const shown = drawingCache[drawing] ? drawing : "skeletal";
  const { svg, atoms } = drawingCache[shown] || { svg: data.svg, atoms: data.atoms };
  // Gehostet und groß (chempane/remote_budget.py): hinter einer angeforderten Ansicht kann die
  // Skelettformel fehlen — der 2D-Knopf holt sie dann über viewRequest nach.
  const skeletal = drawingCache.skeletal || { svg: data.svg, atoms: data.atoms };
  const skeletalMissing = !skeletal.svg && Boolean(data.viewRequest);
  // Der Hinweis des Servers zur gezeigten Zeichnung (gehostet: verkleinert, Ansicht zu groß).
  const shownMessage = drawingCache[shown] ? drawingCache[shown].message || ""
    : (data.initialView && data.viewSvg ? "" : data.message || "");
  // Export PNG nimmt die bestellte Markierung mit, solange die Vorschau sie zeigt (Skelettformel,
  // nicht gelöst): Vorschau und Datei bleiben gleich. Ein Chip, den der Nutzer selbst drückt, bleibt
  // eine Lesehilfe im Panel und geht nicht in die Datei.
  const exportSvg = orderedActive && shown === "skeletal" ? markedSvg(svg, atoms, ordered) : svg;

  // „2D“: zurück zur Skelettformel — sie steckt im Payload, nichts zu laden. Fehlt sie
  // (gehostet, großes Molekül mit angeforderter Ansicht), holt der Klick sie einmal nach.
  // Jeder Weg zurück zur Skelettformel läuft hierüber: 2D-Knopf, zweiter Klick auf den gedrückten
  // Ansichtsknopf (toggleDrawing), 3D aus über der Skelettformel (toggle3d). Fund 11.12.2026: der
  // zweite Klick ging früher an loadSkeletal vorbei und ließ „No structure available“ stehen.
  function showSkeletal() {
    wanted3d.current = false;
    setShow3d(false);
    wantedDrawing.current = "skeletal";
    setDrawing("skeletal");
    // Der Hinweis galt dem fehlgeschlagenen Laden, nicht der Skelettformel.
    setDrawingFailed(false);
    setConformerFailed(false);
    if (skeletalMissing) loadSkeletal();
  }

  async function loadSkeletal() {
    if (drawingInFlight.current.has("skeletal")) return;
    drawingInFlight.current.add("skeletal");
    setDrawingBusy("skeletal");
    try {
      if (!app?.callServerTool) throw new Error("keine App-Bruecke");
      const result = await app.callServerTool({ name: "generate_molecule", arguments: { ...data.viewRequest } });
      const reason = hostedRefusal(data, result);
      const payload = reason ? null : await loadToolData(app, result);
      if (!payload?.svg) throw Object.assign(new Error("keine Zeichnung"), { reason: reason || (data.remote ? payload?.message : "") });
      setDrawingCache((c) => ({ ...c, skeletal: { svg: payload.svg, atoms: payload.atoms || [], message: payload.message || "" } }));
    } catch (err) {
      if (wantedDrawing.current === "skeletal") setDrawingFailed(err?.reason || true);
    } finally {
      drawingInFlight.current.delete("skeletal");
      const still = wantedDrawing.current;
      setDrawingBusy(drawingInFlight.current.has(still) ? still : "");
    }
  }

  async function toggleDrawing(next) {
    // Aus 3D heraus holt der Klick die Zeichnung zurück — auch wenn ihr Knopf
    // vor dem 3D-Klick schon gedrückt war; erst der nächste Klick geht zur Skelettformel.
    const was3d = show3d;
    wanted3d.current = false;
    setShow3d(false);
    if (shown === next && !was3d) {
      showSkeletal();
      return;
    }
    wantedDrawing.current = next;
    if (drawingCache[next]) {
      setDrawing(next);
      setDrawingFailed(false);
      return;
    }
    if (refusedDrawing.current[next]) {
      setDrawingFailed(refusedDrawing.current[next]);
      return;
    }
    if (drawingInFlight.current.has(next)) return;
    drawingInFlight.current.add(next);
    setDrawingBusy(next);
    setDrawingFailed(false);
    try {
      if (!app?.callServerTool) throw new Error("keine App-Bruecke");
      const result = await app.callServerTool({
        name: "generate_molecule",
        arguments: { ...data.viewRequest, view: next },
      });
      // Gehostet sagt der Server, warum es eine Ansicht nicht gibt (zu groß): als Ablehnung
      // oder als Antwort ohne viewSvg mit Begründung in `message`. Das Panel zeigt diesen Satz.
      const reason = hostedRefusal(data, result);
      const payload = reason ? null : await loadToolData(app, result);
      if (!payload?.viewSvg) {
        const why = reason || (data.remote ? payload?.message || "" : "");
        if (why) refusedDrawing.current[next] = why;
        throw Object.assign(new Error("keine Zeichnung"), { reason: why });
      }
      const entry = { svg: payload.viewSvg, atoms: payload.viewAtoms || [], newman: payload.newman, message: payload.message || "" };
      setDrawingCache((c) => ({ ...c, [next]: entry }));
      // Der Knopf fragt ohne Bindung und Winkel: das ist der Standardwinkel dieser Bindung.
      if (payload.newman) setNewmanCache((c) => ({ ...c, ...newmanEntries(entry, true) }));
      // Wer inzwischen anderswohin geklickt hat, behält seine Ansicht.
      if (wantedDrawing.current === next) setDrawing(next);
    } catch (err) {
      // Der Hinweis gilt nur der Ansicht, die der Nutzer noch will.
      if (wantedDrawing.current === next) setDrawingFailed(err?.reason || true);
    } finally {
      drawingInFlight.current.delete(next);
      const still = wantedDrawing.current;
      setDrawingBusy(drawingInFlight.current.has(still) ? still : "");
    }
  }

  // Newman: andere Bindung (dihedral undefined = Standardwinkel) oder anderer Winkel.
  // Je Bindung × Winkel ein Flug; der zuletzt gewünschte Zustand gewinnt.
  async function loadNewman(bond, dihedral) {
    const key = `${bond}|${dihedral ?? "default"}`;
    wantedNewman.current = key;
    setDrawingFailed(false);
    const hit = newmanCache[key];
    if (hit) {
      setDrawingCache((c) => ({ ...c, newman: hit }));
      return;
    }
    if (newmanInFlight.current.has(key)) return;
    newmanInFlight.current.add(key);
    setNewmanBusy(key);
    try {
      if (!app?.callServerTool) throw new Error("keine App-Bruecke");
      const args = { ...data.viewRequest, view: "newman", newman_bond: bond };
      if (dihedral != null) args.newman_dihedral = dihedral;
      const result = await app.callServerTool({ name: "generate_molecule", arguments: args });
      const payload = await loadToolData(app, result);
      if (!payload?.viewSvg || !payload.newman) throw new Error("keine Zeichnung");
      const entry = { svg: payload.viewSvg, atoms: [], newman: payload.newman };
      setNewmanCache((c) => ({ ...c, ...newmanEntries(entry), [key]: entry }));
      if (wantedNewman.current === key) setDrawingCache((c) => ({ ...c, newman: entry }));
    } catch {
      if (wantedNewman.current === key) setDrawingFailed(true);
    } finally {
      newmanInFlight.current.delete(key);
      setNewmanBusy(newmanInFlight.current.has(wantedNewman.current) ? wantedNewman.current : "");
    }
  }

  async function toggle3d() {
    if (show3d) {
      // Darunter liegt die Skelettformel: derselbe Rückweg wie der 2D-Knopf (lädt nach, wenn sie fehlt).
      if (shown === "skeletal") {
        showSkeletal();
        return;
      }
      wanted3d.current = false;
      setShow3d(false);
      return;
    }
    wanted3d.current = true;
    if (conformer) {
      setShow3d(true);
      return;
    }
    if (conformerInFlight.current) return;
    conformerInFlight.current = true;
    setConformerBusy(true);
    setConformerFailed(false);
    try {
      if (!app?.callServerTool) throw new Error("keine App-Bruecke");
      const args = { name_or_smiles: query };
      if (data.name && data.name !== smiles) args.label = data.name;
      const result = await app.callServerTool({ name: "generate_3d", arguments: args });
      const payload = await loadToolData(app, result);
      if (!payload?.atoms?.length) throw new Error("kein Konformer");
      setConformer(payload);
      if (wanted3d.current) setShow3d(true);
    } catch {
      setConformerFailed(true);
    } finally {
      setConformerBusy(false);
      conformerInFlight.current = false;
    }
  }

  const handleView = useCallback(
    async (next) => {
      wanted.current = next;
      // Struktur und Lernmodus sind lokal — kein Toolaufruf.
      if (next === "structure" || next === "study") {
        setView(next);
        // Der Lernmodus zeigt die Skelettformel; gehostet kann sie nachzuladen sein.
        if (next === "study" && skeletalMissing) loadSkeletal();
        return;
      }
      if (sheet) {
        setView("data"); // schon geholt — kein zweiter Netzweg
        return;
      }
      if (inFlight.current) return;
      inFlight.current = true;
      setLoading(true);
      setFailed(false);
      try {
        if (!query) throw new Error("kein Stoff bekannt");
        if (!app?.callServerTool) throw new Error("keine App-Bruecke");
        const result = await app.callServerTool({
          name: "lookup_molecule_data",
          arguments: { name: query },
        });
        // loadToolData deckt alles ab: die harte isError-Flagge des SDK,
        // Claude Desktops gestripptes structuredContent und (M2) die
        // zurückgehaltenen Bilder eines großen Datenblatts.
        const payload = await loadToolData(app, result);
        if (!payload) throw new Error("kein verwertbares Payload");
        setSheet(payload);
      } catch {
        setFailed(true);
      } finally {
        setLoading(false);
        inFlight.current = false;
        // Nur umschalten, wenn der Nutzer inzwischen nicht zurueckgewechselt
        // hat. Geholt ist trotzdem geholt — der Cache steht.
        if (wanted.current === "data") setView("data");
      }
    },
    // skeletalMissing: der Lernmodus holt die fehlende Skelettformel nach (loadSkeletal).
    [app, query, sheet, skeletalMissing]
  );

  const is3d = show3d && Boolean(conformer);
  // Die Datenseite zeigt keine Kuhle — dort exportiert die Fußzeile die 2D-Zeichnung.
  const footer3d = is3d && view === "structure";
  const stereoCount = (data.stereoWarnings || []).length;
  const canShowVariants = Boolean(query) && stereoCount > 0 && stereoCount <= MAX_OPEN_STEREO;

  async function openVariants() {
    if (variants) {
      setShowVariants(true);
      return;
    }
    if (variantsInFlight.current) return;
    variantsInFlight.current = true;
    setVariantsLoading(true);
    setVariantsFailed(false);
    try {
      if (!app?.callServerTool) throw new Error("keine App-Bruecke");
      const args = { name_or_smiles: query, stereo_variants: true };
      // Ein SMILES als Name vor „(S)-“ waere unlesbar — dann nur der Deskriptor.
      if (data.name && data.name !== smiles) args.label = data.name;
      const result = await app.callServerTool({ name: "generate_molecule", arguments: args });
      const payload = await loadToolData(app, result);
      if (!payload || payload.type !== "ambiguous") throw new Error("keine Varianten");
      setVariants(payload);
      setShowVariants(true);
    } catch {
      setVariantsFailed(true);
    } finally {
      setVariantsLoading(false);
      variantsInFlight.current = false;
    }
  }

  // Ein Atom bleibt nur festgehalten, solange die gezeigte Zeichnung es enthält: im Lernmodus die Skelettformel,
  // sonst die gewählte Ansicht; 3D-Modell und Projektionen zeigen keine Markierung. Schweratome behalten ihre Nummer
  // (AddHs hängt die H hinten an). Das Datenblatt zeichnet nichts und ändert deshalb nichts.
  const markable = view === "study" ? skeletal.atoms : is3d ? [] : atoms;
  const atomGone = pinned?.kind === "atom" && view !== "data"
    && !(markable || []).some((a) => a.idx === pinned.idx && a.el === pinned.el);
  useEffect(() => {
    if (atomGone) setPinned((p) => (p?.kind === "atom" ? null : p));
  }, [atomGone]);

  function pinGroup(name) {
    setHybPinned(null);
    setPinned((p) => (p?.kind === "group" && p.name === name ? null : { kind: "group", name }));
  }
  function pickAtom(atom, group) {
    // Erster Klick: die Gruppe; noch einer auf ein Atom derselben Gruppe: das Atom allein (W22)
    const inside = group && ((pinned?.kind === "group" && pinned.name === group.name)
      || (pinned?.kind === "atom" && group.atomIndices.includes(pinned.idx)));
    if (group && !inside) return pinGroup(group.name);
    setHybPinned(null);
    setPinned((p) => (p?.kind === "atom" && p.idx === atom.idx ? null : { kind: "atom", idx: atom.idx, el: atom.el }));
  }
  function toggleHybridization() {
    setHybOpen((open) => !open);
    setHybHover(null);
    setHybPinned(null);
  }
  function pinHybridization(name) {
    setPinned(null);
    setHybPinned((p) => (p === name ? null : name));
  }
  const clearPin = () => setPinned(null);
  // Ein markiertes Atom gilt der gezeigten Zeichnung, im Lernmodus der Skelettformel
  const drawn = { ...(view === "study" ? skeletal : { svg, atoms }), smiles };
  const atomText = pinned?.kind === "atom" ? atomLine(drawn, pinned.idx) : "";
  const stereoText = pinned?.kind === "stereo" ? describeStereo(data.stereoWarnings, drawnOf(data)) : "";
  // Der Zeiger steht nach dem Klick noch auf dem Atom: Die Vorschau seiner Gruppe darf es nicht gleich wieder verdecken
  const preview = pinned?.kind === "atom" && groups.find((g) => g.name === hoveredGroup)?.atomIndices.includes(pinned.idx) ? null : hoveredGroup;
  const pinNote = { value: pinned?.note || "", set: (note) => setPinned((p) => p && { ...p, note }) };
  const atomLabels = pinned?.kind === "atom" ? [{ idx: pinned.idx, text: cleanNote(pinned.note) || `${pinned.el}${pinned.idx + 1}` }]
    : pinned?.kind === "stereo" ? stereo.highlightAtoms.map((idx) => ({ idx, text: `${data.atoms?.find((a) => a.idx === idx)?.el || ""}${idx + 1}` })) : [];
  useEscape(Boolean(pinned || hybPinned) && view !== "data" && !(showVariants && variants), () => { clearPin(); setHybPinned(null); });

  const items = studyItems(data);
  const reveal = (key) => {
    setRevealed((r) => (r.includes(key) ? r : [...r, key]));
    if (key.startsWith("group:")) setStudyFocus(key.slice(6));
  };
  const nameOpen = revealed.includes("name") || !data.name;
  const left = items.filter((i) => !revealed.includes(i.key)).length;
  const counter = left === 0 ? "Everything revealed" : `${left} of ${items.length} still covered`;

  // Zeigt das Panel die Stereo-Varianten, ist diese Struktur verdeckt: dann meldet
  // sie nichts — sonst läse Claude die Ausgangsstruktur samt alter Auswahl.
  const hiddenByVariants = showVariants && Boolean(variants);
  const { flush, canAsk } = useModelContextReport(
    hiddenByVariants ? "" : moleculeContext(data, { view, drawing: shown, is3d: show3d && Boolean(conformer), pinned, drawn, revealed, sources: sheet?.sources,
      hybridization: canHyb && hybOpen ? hybPinned : null,
      newman: shown === "newman" ? drawingCache.newman?.newman : undefined }),
    hiddenByVariants ? "" : moleculeSummary(data),
  );
  const remote = Boolean(data.remote);
  // Gehostet: nur Knöpfe, deren Werkzeug der Server registriert hat (utils/remoteTools.js).
  const can3d = canUseTool(data, "generate_3d");
  const canSave = canUseTool(data, "save_png");
  const followUps = view === "study"
    ? [...(atomText ? atomFollowUps({ name: data.name, smiles, pinned, drawn, study: true, nameRevealed: nameOpen }) : []),
      ...studyFollowUps({ name: data.name, smiles, nameRevealed: nameOpen })]
    : moleculeFollowUps({ name: data.name, smiles, groups, mechanisms: data.followUpMechanisms, pinned, remote, remoteTools: data.remoteTools,
      warnings: data.stereoWarnings, drawn: pinned?.kind === "stereo" ? drawnOf(data) : drawn });

  if (showVariants && variants) {
    return (
      <AmbiguousView data={variants}
        subtitle={`${variants.candidates.length} stereoisomers. Pick one to draw it with wedges.`}
        backBar={<Button icon="chevron-left" className="candidate-back" onClick={() => setShowVariants(false)}>
          Back to the structure
        </Button>} />
    );
  }

  // Panel-Umbau A (17.11.2026): eine Spalte aus den
  // Bausteinen in components/Panel.jsx — Kopf, StageBar (Achse; in 3D Hinweis und Reset view), Bühne über
  // die volle Breite, Kernwerte als Zeile darunter, Hinweise, Gruppen, Continue, Fuß mit Files-Schalter.
  // Die rechte Kernwert-Spalte, der Bühnenrahmen und die Linie unter dem Kopf entfallen.
  const study = view === "study";
  const facts = [
    { key: "formula", label: "Formula", value: formula && <Formula text={formula} />, copy: formula || undefined },
    { key: "mass", label: "Molar mass", value: molarMass(props.mw) },
    { key: "cas", label: "CAS", value: props.cas, copy: props.cas || undefined },
  ];
  const axis = (views.length > 0 || (can3d && query)) && <div className="seg view-axis" data-view-axis="" role="group" aria-label="Drawing">
    <AxisButton pressed={!show3d && shown === "skeletal"} busy={drawingBusy === "skeletal"} onClick={showSkeletal}
      title="Skeletal formula">2D</AxisButton>
    {/* Newman nur lokal: der gehostete Server zeichnet ihn nicht. */}
    {DRAWING_TOGGLES.filter((t) => views.includes(t.key) && !(remote && t.key === "newman")).map((t) =>
      <AxisButton key={t.key} pressed={!show3d && shown === t.key} busy={drawingBusy === t.key}
        onClick={() => toggleDrawing(t.key)}
        title={!show3d && shown === t.key ? "Back to the skeletal formula" : t.title}>{t.label}</AxisButton>)}
    {can3d && query && <AxisButton pressed={show3d} busy={conformerBusy} onClick={toggle3d}
      title={show3d ? "Back to the 2D drawing" : "Rotatable 3D model (ETKDG + force field)"}>3D</AxisButton>}
  </div>;

  return (
    <Panel kind="molecule" fill className="molecule-panel" data-view-mode={view}>
      {/* Im Lernmodus ersetzt `heading` Titel, Untertitel (samt title-Attribut) und Found as ganz:
          dann steht vom Namen nichts im DOM, nur der Aufdeck-Knopf und der Zähler. */}
      <PanelHead
        heading={study && (nameOpen
          ? <><h2 className="panel-title">{data.name || "Molecule"}</h2>
              <p className="panel-subtitle study-counter" role="status">{counter}</p></>
          : <><button type="button" className="study-name" onClick={() => reveal("name")}>Which compound is this? Show name</button>
              <p className="panel-subtitle study-counter" role="status">{counter}</p></>)}
        title={data.name || "Molecule"}
        subtitle={record}
        subtitleTitle={record || undefined}
        foundAs={data.foundAs}
        tabs={query && <ViewToggle view={view} onChange={handleView} loading={loading} idPrefix={uid} study showData={canUseTool(data, "lookup_molecule_data")} />}
        // expandable=false: Einbettungen, in denen ein anderer Teil das Panel vergrößert.
        expand={expandable && canRequestFullscreen(hostContext) && app?.requestDisplayMode && <ExpandButton app={app} hostContext={hostContext} />}
      />
      {study ? (
        <StudyPanel uid={uid} svg={skeletal.svg} atoms={skeletal.atoms} groups={groups} revealed={revealed}
          focusGroup={studyFocus} onReveal={reveal} onFocusGroup={setStudyFocus}
          facts={facts.filter((f) => f.value).map(({ key, label, value }) => ({ key, label, value }))}
          pinnedAtom={pinned?.kind === "atom" ? pinned.idx : undefined} atomText={atomText} atomLabels={pinned?.kind === "atom" ? atomLabels : []}
          note={pinNote} onClearAtom={clearPin}
          onPickAtom={(atom) => { setStudyFocus(null); setHybPinned(null);
            setPinned((p) => (p?.kind === "atom" && p.idx === atom.idx ? null : { kind: "atom", idx: atom.idx, el: atom.el })); }}
          onRevealAll={() => setRevealed(items.map((i) => i.key))}
          onCover={() => { setRevealed([]); setStudyFocus(null); }} />
      ) : view === "structure" ? (
        <PanelBody id={`${uid}-structure`} role="tabpanel" aria-labelledby={`${uid}-tab-structure`} data-view="structure">
          {/* Achse an fester Stelle über der Bühne (Etappe 3); in 3D rechts Hinweis und Reset view (§5.1). */}
          <StageBar left={axis}
            hint={is3d ? "Drag to rotate · explicit hydrogens" : undefined}
            right={is3d && <Button className="reset-view" onClick={() => setTurn3d((t) => t + 1)}
              title="Back to the starting rotation">Reset view</Button>} />
          {is3d
            ? <Stage variant="3d" className="structure-canvas structure-3d" data-view-3d="" ref={viewer3d}>
                <Ball3DCanvas key={turn3d} atoms={conformer.atoms} bonds={conformer.bonds || []} />
              </Stage>
            : <StructureCanvas svg={svg} atoms={atoms} groups={groups}
                hoveredGroup={hybHover ? null : preview || (pinned?.kind === "group" ? pinned.name : null)}
                overlay={(canHyb && hybOpen ? hybGroups.find((g) => g.name === (hybHover || hybPinned)) : undefined) || orderedOverlay}
                pinnedAtom={pinned?.kind === "atom" ? pinned.idx : undefined}
                onHoverGroup={setHoveredGroup} onPickAtom={pickAtom} highlightAtoms={stereo.highlightAtoms} labels={atomLabels} />}
          {!is3d && shown === "newman" && drawingCache.newman?.newman
            && <NewmanControls info={drawingCache.newman.newman} busy={newmanBusy} onLoad={loadNewman} />}
          {/* Kernwerte und Stereo-Satz teilen eine umbrechende Zeile: im Chat steht der Satz rechts neben
              den Werten (spart eine Zeile, Methylphenidat 741 → ~693 px bei 860), schmal bricht er darunter um. */}
          <div className="facts-line">
            <Facts aria-label="Molecule details" items={facts} />
            {!is3d && <StereoNote {...stereo.noteProps} onShowVariants={canShowVariants ? openVariants : undefined}
              variantsBusy={variantsLoading} />}
          </div>
          {!is3d && orderedActive && <HighlightNote highlight={ordered} onClear={clearPin} />}
          {!is3d && !svg && drawingBusy === "skeletal" && <Note>Loading the skeletal formula…</Note>}
          {drawingFailed && <Note>{drawingFailed === true ? VIEW_LOAD_ERROR : drawingFailed}</Note>}
          {!is3d && !drawingFailed && shownMessage && <Note>{shownMessage}</Note>}
          {conformerFailed && <Note>{CONFORMER_LOAD_ERROR}</Note>}
          {/* Stereo, Gruppen und der Projektionssatz beziehen sich auf die 2D-Zeichnung — in 3D aus.
              Der Satz steht dort, wo er etwas erklärt: mit Fischer-Knopf unter Fischer (offene
              Kette), ohne ihn unter Haworth (Glykosid: warum es keine Fischer-Projektion gibt). */}
          {!is3d && shown === (views.includes("fischer") ? "fischer" : "haworth") && data.projectionNote
            && <Note>{data.projectionNote}</Note>}

          {!is3d && variantsFailed && <Note>{VARIANTS_LOAD_ERROR}</Note>}
          {/* Fischer eines Ringzuckers zeigt die offene Kette; die Gruppen stammen aus der
              Ringform (Halbacetal statt Aldehyd) und stünden dort falsch. Das Etikett
              „Functional groups“ lebt nur noch als Name der Sektion (§5.1). */}
          {!is3d && (groups.length > 0 || canHyb || atomText || stereoText) && !(shown === "fischer" && data.projectionNote)
            && <section className="group-section" aria-label="Functional groups">
              <div className="group-section-row">
                <FunctionalGroupList groups={groups} pinnedGroup={pinned?.kind === "group" ? pinned.name : null}
                  onHoverGroup={setHoveredGroup} onPin={pinGroup} />
                {canHyb && <Button className="hybridization-toggle" aria-expanded={hybOpen} onClick={toggleHybridization}
                  title="Show the hybridization of each heavy atom">Hybridization</Button>}
                {(atomText || stereoText) && !preview
                  ? <SelectionStatus text={atomText || `Open: ${stereoText}`} note={atomText ? pinNote : undefined} onClear={clearPin}
                      color={atomText ? undefined : STEREO_COLOR} />
                  : groups.length > 0
                  && <GroupNote groups={groups} hoveredGroup={hoveredGroup} pinned={pinned} canAsk={canAsk} onClear={clearPin} />}
              </div>
            </section>}
          {canHyb && hybOpen
            && <HybridizationRow groups={hybGroups} hovered={hybHover} pinned={hybPinned}
              onHover={setHybHover} onPin={pinHybridization} />}
        </PanelBody>
      ) : (
        <PanelBody id={`${uid}-data`} role="tabpanel" aria-labelledby={`${uid}-tab-data`} data-view="data" className="data-panel">
          {sheet
            ? <SourceList sources={sheet.sources} />
            : <PanelState kind={failed ? "error" : "loading"} role="status" message={failed ? DATA_LOAD_ERROR : "Loading the data sheet…"} />}
        </PanelBody>
      )}
      <ContinueRow actions={followUps} flush={flush} />
      {/* Fuß (§4 PanelFoot): Files-Schalter links, Aktionen rechts. In 3D die SDF-Datei des
          Konformers und Export der aktuellen Drehlage — die Kuhle ist reines SVG. */}
      {/* Im Lernmodus ohne Files und ohne Export: beide tragen den Namen (Dateiname). hideFiles
          lässt Schalter und Liste ganz weg, nicht nur zugeklappt. */}
      <PanelFoot files={remote ? [] : (footer3d ? fileEntries(conformer.files) : fileEntries(data.files))} hideFiles={study || remote}>
        {study ? null : footer3d
          ? <ExportPngButton filename={`${data.name || "molecule"}-3d`}
              allowServerSave={canSave}
              getSvg={() => serializeLiveSvg(viewer3d.current?.querySelector("svg"))}
              background={() => panelBackground(viewer3d.current)} />
          : svg && <ExportPngButton svg={exportSvg} filename={data.name || "molecule"} allowServerSave={canSave} />}
        {canUseTool(data, "export_anki_deck") && smiles && <AddToAnkiButton smiles={smiles} name={data.name} formula={formula} cas={props.cas} />}
      </PanelFoot>
    </Panel>
  );
}

// Gehostet begründet der Server eine Absage (zu groß für eine Antwort, chempane/remote_budget.py):
// diesen Satz zeigt das Panel statt „erneut klicken“. Lokal bleibt ein Fehlschlag wiederholbar.
function hostedRefusal(data, result) {
  if (!data.remote) return "";
  const text = extractToolError(result);
  return text && text !== TOOL_ERROR_FALLBACK ? text : "";
}

// Expand liegt seit Etappe 3 in components/ExpandButton.jsx (alle Views); Re-Export für BatchView.
export { ExpandButton };

const DRAWING_TOGGLES = [
  { key: "all_h", label: "All H", title: "Draw every hydrogen atom" },
  { key: "fischer", label: "Fischer", title: "Fischer projection" },
  { key: "haworth", label: "Haworth", title: "Haworth projection" },
  { key: "chair", label: "Chair", title: "Chair conformation" },
  { key: "newman", label: "Newman", title: "Newman projection along a C–C bond" },
];

// Cache-Einträge einer geholten Newman-Zeichnung: unter Bindung × Winkel und,
// beim Standardwinkel der Bindung, zusätzlich unter "…|default".
function newmanEntries(entry, isDefault = false) {
  const n = entry.newman;
  const out = { [`${n.bond}|${n.dihedral}`]: entry };
  if (isDefault) out[`${n.bond}|default`] = entry;
  return out;
}

// (-180, 180], wie der Server den Winkel meldet.
function wrapAngle(a) {
  const r = ((a % 360) + 360) % 360;
  return r > 180 ? r - 360 : r;
}

const angleText = (a) => `${a < 0 ? "−" : ""}${Math.abs(a)}°`;
const bondText = (b) => b.replace("-", "–");

// Unter der Newman-Zeichnung: Bindungs-Chips (bei mehr als einer Bindung) und
// das Drehen des hinteren Atoms in 60°-Schritten, daneben Name und Winkel.
function NewmanControls({ info, busy, onLoad }) {
  const name = info.conformation || (info.staggered ? "staggered" : info.eclipsed ? "eclipsed" : "no named conformation");
  const rotate = (step) => onLoad(info.bond, wrapAngle(info.dihedral + step));
  const busyKey = (step) => `${info.bond}|${wrapAngle(info.dihedral + step)}`;
  return <div className="newman-controls" data-newman-controls="" role="group" aria-label="Newman projection">
    {(info.bonds || []).length > 1 && <div className="newman-bonds" role="group" aria-label="Bond">
      {info.bonds.map((b) => <Chip key={b} className="newman-bond" pressed={b === info.bond}
        aria-busy={busy === `${b}|default`} title={`View along ${bondText(b)}`}
        onClick={() => b !== info.bond && onLoad(b)}>{bondText(b)}</Chip>)}
    </div>}
    <div className="newman-rotate">
      <Button data-newman-rotate="-60" aria-busy={busy === busyKey(-60)} onClick={() => rotate(-60)}
        title="Turn the rear carbon 60° counterclockwise">−60°</Button>
      <span className="newman-conformation" role="status">{name} · {angleText(info.dihedral)}</span>
      <Button data-newman-rotate="+60" aria-busy={busy === busyKey(60)} onClick={() => rotate(60)}
        title="Turn the rear carbon 60° clockwise">+60°</Button>
    </div>
  </div>;
}

// Ein Knopf der Ansicht-Achse. Lädt er, dreht sich derselbe Spinner wie am
// Daten-Reiter — aria-busy allein sähe aus wie ein toter Klick.
function AxisButton({ pressed, busy = false, onClick, title, children }) {
  return <button type="button" aria-pressed={pressed} aria-busy={busy}
    onClick={onClick} title={title}>
    {busy && <span className="seg-spinner" aria-hidden="true" />}{children}
  </button>;
}

// Anfangs-Pin aus der bestellten Markierung: eine erkannte Gruppe hält ihren Chip fest, sonst "ordered".
function orderedPin(data) {
  const h = data.highlight;
  if (!h?.atomIndices?.length || !data.atoms?.length) return null;
  if (h.group && (data.functionalGroups || []).some((g) => g.name === h.group)) return { kind: "group", name: h.group };
  return { kind: "ordered" };
}

// Eine Zeile, was auf Bestellung markiert ist, mit „Clear“ — wie die Gruppen-Notiz, nur mit Herkunft.
function HighlightNote({ highlight, onClear }) {
  return <div className="highlight-note" role="status" style={{ "--group-color": highlight.color }}>
    <span className="group-dot" aria-hidden="true" />
    <span>Marked as requested: <strong>{highlight.label}</strong>{highlight.count > 1 ? ` ×${highlight.count}` : ""}</span>
    <Button className="group-note-clear" onClick={onClear}>Clear</Button>
  </div>;
}

// Hinweis unter der Bühne (§4 Hint): ruhig, höchstens zwei Zeilen; role=status, damit er angesagt wird.
function Note({ children }) {
  return <Hint className="panel-note" role="status">{children}</Hint>;
}

// Der Server liefert "233.31 g/mol", aeltere Payloads nur die Zahl.
function molarMass(mw) {
  if (mw == null || mw === "") return null;
  return /g\/mol/.test(String(mw)) ? String(mw) : `${mw} g/mol`;
}

