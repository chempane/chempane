// Text für Claude (U4b): Claude sieht das Panel nicht, nur diesen Text, den der
// Host mit der nächsten Nachricht mitschickt (app.updateModelContext). Er nennt,
// was gezeigt und ausgewählt ist — gebaut nur aus Payload und Nutzerzustand,
// nie aus Größe oder Anzeigemodus: ein abgelöstes Panel (Seitenpanel → Chat)
// ändert damit seinen Text nicht und bleibt still.
//
// Der Host behält nur das letzte Update, also trägt jeder Text den vollen Zustand.
import { groupInfo } from "./groupInfo.js";
import { cleanNote } from "./selection.js";
import { concertedKind } from "./mechanismFamilies.js";
import { chainIds, elements, shownSpans, spanText } from "../protein/residues.js";
import { selectionLine } from "../protein/selection.js";
import { describeAtom, elementName } from "./atomInfo.js";

export const MAX_CONTEXT = 3800;

const HEAD = "Chem-MCP panel next to the chat (the user sees it; you do not):";

function clip(text) {
  return text.length <= MAX_CONTEXT ? text : `${text.slice(0, MAX_CONTEXT - 1)}…`;
}

export { elementName };

const DRAWINGS = {
  skeletal: "2D skeletal formula",
  all_h: "2D formula with all hydrogens drawn",
  fischer: "Fischer projection",
  haworth: "Haworth projection",
  chair: "chair conformation",
  newman: "Newman projection",
};

const dash = (bond) => String(bond || "").replace("-", "–");

/** Newman-Ansicht als Satz: Bindung, vorderes und hinteres Atom, Winkel, Konformation. */
export function newmanLine(n) {
  if (!n?.bond) return DRAWINGS.newman;
  const atom = (a) => `C${a.locant} (${(a.substituents || []).map((s) => s.label).join(", ")})`;
  const name = n.conformation || (n.staggered ? "staggered" : n.eclipsed ? "eclipsed" : "no named conformation");
  const others = (n.bonds || []).filter((b) => b !== n.bond).map(dash);
  const open = [n.front, n.rear].filter((a) => a?.unspecified).map((a) => `C${a.locant}`);
  return `Newman projection along ${dash(n.bond)}, front ${atom(n.front)}, rear ${atom(n.rear)} `
    + `(clockwise, reference first), dihedral ${n.dihedral}°, ${name}`
    + (others.length ? `; other bonds: ${others.join(", ")}` : "")
    + (open.length ? `; configuration at ${open.join(", ")} not specified by the input` : "");
}

const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

function compoundLine(name, formula, smiles) {
  const bits = [formula && `formula ${formula}`, smiles && `SMILES ${smiles}`].filter(Boolean);
  return `Compound: ${name || smiles || "unnamed"}${bits.length ? ` (${bits.join(", ")})` : ""}`;
}

function groupsLine(groups) {
  if (!groups?.length) return "";
  return `Functional groups: ${groups.map((g) => `${groupInfo(g.name).label} ×${g.count ?? 1}`).join(", ")}`;
}

function stereoLine(warnings) {
  const list = warnings || [];
  const atoms = list.filter((w) => w.kind === "atom").length;
  const bonds = list.filter((w) => w.kind === "double_bond").length;
  const parts = [atoms && plural(atoms, "undefined stereocentre"), bonds && plural(bonds, "undefined double bond")].filter(Boolean);
  return parts.length ? `Stereochemistry: ${parts.join(", ")} (the input leaves the configuration open)` : "";
}

/** Die Skelettformel als { atoms, svg, smiles } für utils/atomInfo.js. */
export const drawnOf = (data) => ({ atoms: data.atoms, svg: data.svg, smiles: data.smiles ?? data.properties?.smiles });

/** Ein Atom samt Nachbarn, soweit die Zeichnung sie hergibt. */
const atomText = (pinned, data) => describeAtom(data.drawn ?? drawnOf(data), pinned.idx)
  || `${elementName(pinned.el)} atom (${pinned.el}, atom index ${pinned.idx})`;

function pinnedLine(pinned, groups, highlight, data = {}) {
  if (!pinned) return "";
  if (pinned.kind === "group") {
    const group = (groups || []).find((g) => g.name === pinned.name);
    const info = groupInfo(pinned.name);
    const where = group?.atomIndices?.length ? `, atom indices ${group.atomIndices.join(", ")}` : "";
    const ordered = highlight?.group && highlight.group === pinned.name ? " It was marked on request (highlight)." : "";
    return `Pinned selection: the ${info.label} group${info.formula ? ` (${info.formula})` : ""}${where}.${ordered} `
      + "When the user says \"this\" or \"this group\", they mean this selection.";
  }
  // Bestellte Markierung ohne Gruppen-Chip (Schlüsselwort, SMARTS): generate_molecule highlight=….
  if (pinned.kind === "ordered" && highlight?.atomIndices?.length) {
    const atoms = highlight.atomIndices.slice(0, 40).join(", ") + (highlight.atomIndices.length > 40 ? ", …" : "");
    return `Marked on request: ${highlight.label} (${highlight.count}), atom indices ${atoms}. `
      + "When the user says \"this\" or \"these\", they mean this marking.";
  }
  if (pinned.kind === "atom") {
    const group = (groups || []).find((g) => g.atomIndices?.includes(pinned.idx));
    const own = cleanNote(pinned.note);
    return `Pinned selection: a single ${atomText(pinned, data)}${own ? `, labelled "${own}" by the user` : ""}, `
      + `${group ? `part of the ${groupInfo(group.name).label} group` : "not part of a detected functional group"}. `
      + `Atom index ${pinned.idx}; the panel counts atoms from 1, these are not IUPAC locants. When the user says \"this atom\", they mean it.`;
  }
  if (pinned.kind === "stereo") {
    return `Pinned selection: ${describeStereo(data.stereoWarnings, drawnOf(data))}, configuration not specified by the input. `
      + "When the user says \"this centre\" or \"this stereocentre\", they mean it.";
  }
  return "";
}

/** Offene Stereoelemente in Worten, mit Nachbarn: „carbon atom 2 (CH), bonded to …“. */
export function describeStereo(warnings, drawn) {
  const el = new Map((drawn?.atoms || []).map((a) => [a.idx, a.el]));
  const parts = (warnings || []).filter((w) => w.atoms?.length).map((w) => (w.kind === "double_bond"
    ? `the double bond between ${w.atoms.slice(0, 2).map((i) => `${el.get(i) || "?"}${i + 1}`).join(" and ")}`
    : `the stereocentre at ${describeAtom(drawn, w.atoms[0]) || `atom ${w.atoms[0] + 1}`}`));
  return parts.slice(0, 12).join("; ") + (parts.length > 12 ? `; and ${parts.length - 12} more` : "");
}

// --- Lernmodus ------------------------------------------------------------------

/** Was der Lernmodus verdecken kann, in fester Reihenfolge (Kopf, Kernwerte, Gruppen). */
export function studyItems(data) {
  const props = data.properties || {};
  const formula = data.formula ?? props.formula;
  const items = [];
  if (data.name) items.push({ key: "name", label: "name" });
  if (formula) items.push({ key: "formula", label: "formula" });
  if (props.mw) items.push({ key: "mass", label: "molar mass" });
  if (props.cas) items.push({ key: "cas", label: "CAS" });
  (data.functionalGroups || []).forEach((g, i) => {
    items.push({ key: `group:${g.name}`, label: `functional group ${i + 1} (${groupInfo(g.name).label})`, group: g, index: i });
  });
  return items;
}

function studyLines(data, revealed) {
  const open = new Set(revealed || []);
  const items = studyItems(data);
  const covered = items.filter((i) => !open.has(i.key));
  const shown = items.filter((i) => open.has(i.key));
  const lines = ["View: Study mode — the user is testing themselves on this structure; the drawing stays visible."];
  if (covered.length === 0) {
    lines.push("Everything is revealed.");
    return lines;
  }
  lines.push(`Still covered: ${covered.map((i) => i.label).join(", ")} (${covered.length} of ${items.length} still covered).`);
  if (shown.length) lines.push(`Revealed: ${shown.map((i) => i.label).join(", ")}.`);
  lines.push("Do not reveal covered information (above all the name) unless the user explicitly asks for it; give hints instead.");
  return lines;
}

// Hybridisierung: die Zählung immer, die Atome nur für das festgehaltene Etikett
// (Element + laufende Nummer der Atomliste) — sonst füllte sie bei großen Molekülen den Text.
function hybridizationLines(data, pinnedName) {
  const hyb = data.hybridization || [];
  if (!hyb.length) return [];
  const lines = [`Hybridization (heavy atoms): ${hyb.map((g) => `${g.name} ${g.count}`).join(" · ")}`];
  const pinned = hyb.find((g) => g.name === pinnedName);
  if (pinned) {
    const el = new Map((data.atoms || []).map((a) => [a.idx, a.el]));
    const atoms = pinned.atomIndices.slice(0, 40).map((i) => `${el.get(i) || "?"}${i + 1}`).join(", ");
    lines.push(`Pinned hybridization group: ${pinned.name} (${atoms}${pinned.atomIndices.length > 40 ? ", …" : ""}) — ${pinned.note}`);
  }
  return lines;
}

// --- Views ----------------------------------------------------------------------

/**
 * MoleculeView. `state`: { view: "structure"|"data"|"study", drawing, is3d, newman (Newman-Objekt),
 * pinned: {kind:"group",name} | {kind:"atom",idx,el} | {kind:"ordered"} (data.highlight) | null, revealed: [keys] }.
 */
export function moleculeContext(data, state = {}) {
  const props = data.properties || {};
  const formula = data.formula ?? props.formula;
  const smiles = data.smiles ?? props.smiles;
  const lines = [HEAD, compoundLine(data.name, formula, smiles)];
  if (props.pubchemTitle) lines.push(`PubChem record: ${props.pubchemTitle}${props.cid ? ` (CID ${props.cid})` : ""}`);
  const facts = [props.mw && `molar mass ${/g\/mol/.test(props.mw) ? props.mw : `${props.mw} g/mol`}`, props.cas && `CAS ${props.cas}`].filter(Boolean);
  if (facts.length) lines.push(`Key facts: ${facts.join(", ")}`);
  if (state.view === "study") {
    lines.push(...studyLines(data, state.revealed));
  } else if (state.view === "data") {
    // Quellen nennen, sobald das Datenblatt da ist (Datenblatt-Einstieg, Etappe 3: wie databaseContext).
    const sources = (state.sources || []).map((src) => src.source || src.type).filter(Boolean);
    lines.push(sources.length ? `View: Data sheet — sources ${sources.join(", ")}` : "View: Data sheet (database entries for the compound)");
  } else {
    const drawing = state.is3d ? "rotatable 3D ball-and-stick model"
      : state.drawing === "newman" ? newmanLine(state.newman)
        : DRAWINGS[state.drawing || "skeletal"] || state.drawing;
    lines.push(`View: Structure — ${drawing}`);
  }
  const groups = data.functionalGroups || [];
  for (const line of [groupsLine(groups), stereoLine(data.stereoWarnings)]) if (line) lines.push(line);
  if (state.view !== "study") {
    const pin = pinnedLine(state.pinned, groups, data.highlight, { ...data, drawn: state.drawn });
    if (pin) lines.push(pin);
    lines.push(...hybridizationLines(data, state.hybridization));
  } else if (state.pinned?.kind === "atom") {
    // Ohne die Gruppe zu nennen: Sie kann noch verdeckt sein
    const own = cleanNote(state.pinned.note);
    lines.push(`The user marked the ${atomText(state.pinned, { ...data, drawn: state.drawn })}${own ? `, labelled "${own}" by the user` : ""}. When they say "this atom", they mean it.`);
  }
  return clip(lines.join("\n"));
}

export function moleculeSummary(data) {
  const props = data.properties || {};
  const formula = data.formula ?? props.formula;
  const who = data.name || data.smiles || props.smiles || "unnamed";
  return formula ? `${who} (${formula})` : who;
}

// Ein Eintrag aus `failed` (server.py batch_generate) ist die Eingabe selbst,
// bei Familiennamen mit " (ambiguous: …)" dahinter. Mehr Grund liefert der
// Server nicht, also ein fester Satz für alles andere.
export function splitBatchFailure(entry) {
  const m = /^(.*) \((ambiguous: .*)\)$/.exec(String(entry));
  return m ? { input: m[1], reason: m[2] } : { input: String(entry), reason: "could not be resolved" };
}

function massText(mw) {
  if (mw == null || mw === "") return "";
  return /g\/mol/.test(String(mw)) ? String(mw) : `${mw} g/mol`;
}

/**
 * BatchView, Übersicht (Etappe 2): die Stoffliste. Ist ein Stoff geöffnet, meldet
 * dessen MoleculeView sich selbst und die Übersicht meldet "" — dieser Text gilt
 * also nur, solange kein Detail offen ist.
 */
export function batchContext(data) {
  const molecules = data.molecules || [];
  const lines = [HEAD, `Batch of ${plural(molecules.length, "structure")} as an overview grid; `
    + "the user can open one for its tabs, data sheet and export (none is open now):"];
  molecules.forEach((m, i) => {
    const mass = massText(m.properties?.mw);
    lines.push(`${i + 1}. ${moleculeSummary(m)}${mass ? `, ${mass}` : ""}`);
  });
  const failed = (data.failed || []).map(splitBatchFailure);
  if (failed.length) lines.push(`Not drawn: ${failed.map((f) => `${f.input} (${f.reason})`).join("; ")}`);
  return clip(lines.join("\n"));
}

/** DatabaseView: Datenblatt mit lokalem Weg zur Struktur. */
export function databaseContext(data, state = {}) {
  const lines = [HEAD, compoundLine(data.name, data.formula, data.smiles)];
  const sources = (data.sources || []).map((s) => s.source || s.type).filter(Boolean);
  lines.push(state.view === "structure"
    ? "View: Structure (from the data sheet)"
    : `View: Data sheet${sources.length ? ` — sources ${sources.join(", ")}` : ""}`);
  const groups = data.functionalGroups || [];
  for (const line of [groupsLine(groups), stereoLine(data.stereoWarnings), pinnedLine(state.pinned, groups)]) {
    if (line) lines.push(line);
  }
  return clip(lines.join("\n"));
}

function sideNames(list, fallback) {
  return (list || []).map((m, i) => (m?.name || "").trim() || fallback?.[i] || "?");
}

export function reactionContext(data, species = null) {
  const left = sideNames(data.reactants, data.request?.reactants);
  const right = sideNames(data.products, data.request?.products);
  const lines = [HEAD, `Reaction: ${data.name || "unnamed"}`, `Equation: ${left.join(" + ")} → ${right.join(" + ")}`];
  if (data.conditions || data.conditions_below) lines.push(`Conditions: ${[data.conditions, data.conditions_below].filter(Boolean).join("; ")}`);
  if (data.balance) lines.push(`Balance: ${data.balance.balanced ? "balanced" : "not balanced"}`);
  if (data.balance?.balanced && typeof data.balance.atomEconomy === "number") lines.push(`Atom economy: ${data.balance.atomEconomy.toFixed(1)} %`);
  if (species) lines.push(`Selected by the user: ${species.name}, ${species.role}, coefficient ${species.coefficient}.${species.entered} When the user says "this compound", they mean it.`);
  return clip(lines.join("\n"));
}

// Lernmodus im Mechanismus-Panel (11.12.2026), Vorbild studyLines: was offen ist, was verdeckt bleibt,
// und die Bitte, Verdecktes nicht zu verraten. Die Bezeichnung eines verdeckten Schritts steht nur für den
// gerade offenen da — Claude braucht sie für einen treffenden Hinweis; die übrigen nur als Nummer.
function practiceLines(steps, step, revealed, item, notes) {
  const open = new Set(revealed || []);
  const total = steps.length;
  const lines = [`View: Practice mode — the user predicts each ${item} before revealing its curved arrows; the structures stay visible.`];
  const current = steps[step];
  if (current) {
    lines.push(open.has(step)
      ? `Current: ${item} ${step + 1} of ${total}, revealed — ${current.label}`
      : `Current: ${item} ${step + 1} of ${total}, arrows and label still covered (the ${item} is "${current.label}").`);
  }
  const shown = steps.map((s, i) => i).filter((i) => open.has(i));
  const hidden = steps.map((s, i) => i).filter((i) => !open.has(i));
  if (hidden.length === 0) {
    lines.push("Everything is revealed.");
    return lines;
  }
  if ((notes || []).length) {
    lines.push(`Notes on this mechanism, covered in the panel until the last ${item} is revealed (they give away outcomes): ${notes.join(" ")}`);
  }
  if (shown.length) lines.push(`Revealed: ${shown.map((i) => `${item} ${i + 1} (${steps[i].label})`).join(", ")}.`);
  lines.push(`Still covered: ${item}${hidden.length === 1 ? "" : "s"} ${hidden.map((i) => i + 1).join(", ")} (${hidden.length} of ${total}).`);
  lines.push(`Do not reveal the arrows or the outcome of a covered ${item} or the covered notes unless the user explicitly asks for it; give hints instead.`);
  return lines;
}

/** MechanismView. `state`: { mode: "overview"|"step"|"practice", step, revealed: [Schrittindizes] (nur practice) }. */
export function mechanismContext(data, { mode, step, revealed, arrow } = {}) {
  const steps = data.steps || [];
  const lines = [HEAD, `Mechanism: ${data.name || "unnamed"} (${data.reaction_type || "?"})`];
  if (data.substrates_drawn === false) lines.push("Drawn with the textbook example, not the user's substrates.");
  const concerted = concertedKind(data.reaction_type);
  const item = concerted ? "view" : "step";
  if (concerted) lines.push(`The views show a single concerted ${concerted} step.`);
  // Die View gibt `arrow` nur für einen offenen Schritt
  const selected = arrow ? [`Selected by the user: electron arrow ${arrow.n}, ${arrow.detail}. When the user says "this arrow", they mean it.`] : [];
  if (mode === "practice") {
    lines.push(...practiceLines(steps, step, revealed, item, data.notes), ...selected);
    return clip(lines.join("\n"));
  }
  lines.push(mode === "step" && steps[step]
    ? `Showing: ${item} ${step + 1} of ${steps.length} — ${steps[step].label}`
    : `Showing: overview of all ${steps.length} ${item}s`, ...selected);
  return clip(lines.join("\n"));
}

/** Knappe Fassung für Views ohne eigenen Zustand. */
export function genericContext(type, data) {
  const name = data.name ? `: ${data.name}` : "";
  let body;
  switch (type) {
    case "spectrum":
      body = `Schematic ${data.spectrum_type || ""} spectrum${name}`.replace("  ", " ");
      break;
    case "tlc": {
      const lanes = (data.lanes || []).map((l) => `${l.name} (Rf ${(l.spots || []).map((s) => s.rf).join(", ") || "–"})`);
      body = `TLC plate${name}${data.solvent ? `, solvent ${data.solvent}` : ""}${lanes.length ? `\nLanes: ${lanes.join("; ")}` : ""}`;
      break;
    }
    case "plot":
      body = `Diagram${name}${data.subtitle ? ` — ${data.subtitle}` : ""}`;
      break;
    case "calculation":
      body = `Calculation${name}${data.headline ? ` — ${data.headline}` : ""}`;
      break;
    case "protein":
      body = `Protein structure${name}${data.subtitle ? ` — ${data.subtitle}` : ""}`;
      break;
    case "molecule3d":
      body = `Rotatable 3D ball-and-stick model${name}`;
      break;
    case "anki_deck":
      body = `Anki deck${name} with ${plural(data.cards ?? 0, "card")}`;
      break;
    case "scope":
      body = `Substrate scope figure${name} with ${plural((data.entries || []).length, "entry").replace("entrys", "entries")}`;
      break;
    case "ambiguous":
      body = `The name${name} fits several isomers; the user is asked to pick one: ${(data.candidates || []).map((c) => c.label || c.name).filter(Boolean).join(", ")}`;
      break;
    default:
      body = `${type}${name}`;
  }
  return clip(`${HEAD}\n${body}`);
}

/**
 * ProteinView (W21): dazu Färbung, Hervorhebung und je Kette die Nummern der gezeichneten Helices und
 * Stränge. Ohne diese Liste müsste Claude für „zeig mir das β-Fass“ Buchstaben in der Antwort abzählen.
 * `state`: { segs, colour (Klartext), style: "cartoon"|"trace" (was zu sehen ist), highlight: { chain, label, shown } | null,
 * scheme: Domänenschema liegt vorn }. Hinter dem Schema entfällt der Zustand der 3D-Ansicht; die Nummern bleiben,
 * weil die Werkzeuge die Struktur wieder nach vorn holen.
 */
export function proteinContext(data, { segs = [], colour, style, highlight, scheme = false } = {}) {
  const lines = [genericContext("protein", data)];
  if (scheme) lines.push("The user has the antibody domain scheme open, not the 3D structure. Residue numbers belong to the Structure tab behind it.");
  else if (colour) lines.push(`Shown as ${style === "trace" ? "trace" : "cartoon"}, coloured by ${colour}.`);
  if (highlight?.parts && !scheme) {
    lines.push(`Selected by the user: ${selectionLine(highlight.parts, highlight.note)}. When the user says "this part", they mean this selection.`);
  } else if (highlight && !scheme) {
    lines.push(`Highlighted: ${highlight.label ? `"${highlight.label}", ` : ""}chain ${highlight.chain} ${spanText(highlight.shown, 24)}. `
      + "When the user says \"this part\", they mean this section.");
  }
  // Viele Ketten: je Kette weniger Stücke, damit der Text unter MAX_CONTEXT jede Kette nennt
  const ids = chainIds(segs);
  const most = Math.max(6, Math.floor(80 / Math.max(1, ids.length)));
  for (const id of ids.slice(0, 12)) {
    const shown = shownSpans(segs, id);
    if (!shown) continue;
    const { H, E } = elements(segs, id);
    lines.push(`Chain ${id}: residues ${spanText(shown, 8)}`
      + (E.length ? `; strands ${spanText(E, most)}` : "") + (H.length ? `; helices ${spanText(H, most)}` : "") + ".");
  }
  return clip(lines.join("\n"));
}

/**
 * Ein Text aus allen Meldungen des Panels. Eine Meldung → ihr Text. Mehrere
 * (seit Etappe 2 meldet batch_generate nur eine View auf einmal; der Pfad bleibt
 * für jede künftige Mehrfach-Ansicht): ein gemeinsamer Überblick plus die Karte, die zuletzt
 * bedient wurde — so überschreiben sich die Karten nicht gegenseitig.
 * `entries`: [{ text, summary, focus }] in Anzeigereihenfolge; focus > 0 = bedient.
 */
export function buildModelContext(entries) {
  const list = (entries || []).filter((e) => e && e.text);
  if (list.length === 0) return "";
  if (list.length === 1) return clip(list[0].text);
  const lines = [`${HEAD} ${list.length} cards side by side.`];
  list.forEach((e, i) => lines.push(`${i + 1}. ${e.summary || "item"}`));
  let focus = -1;
  list.forEach((e, i) => {
    if ((e.focus || 0) > 0 && (focus < 0 || e.focus > list[focus].focus)) focus = i;
  });
  if (focus >= 0) {
    const detail = list[focus].text.startsWith(HEAD) ? list[focus].text.slice(HEAD.length).trimStart() : list[focus].text;
    lines.push("", `In focus — card ${focus + 1} of ${list.length}:`, detail);
  }
  return clip(lines.join("\n"));
}
