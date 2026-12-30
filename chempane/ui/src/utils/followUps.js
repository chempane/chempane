// Knöpfe „Continue in chat“ (U3): jeder Knopf schreibt genau einen Satz an
// Claude (app.sendMessage). Nur Lieferbares: ein Knopf, dessen Wunsch der
// Server nicht erfüllen kann, wäre ein Versprechen ohne Deckung.
//
// Reine Funktionen: Payload (+ Panel-Zustand) → [{ id, label, text, color? }].
// Der Satz ist vollständiges Englisch und nennt den Stoff — so, wie ein Nutzer
// ihn tippen würde. Er steht danach sichtbar im Chat.
import { groupInfo } from "./groupInfo.js";
import { canUseTool } from "./remoteTools.js";
import { concertedKind } from "./mechanismFamilies.js";
import { describeAtom, elementName } from "./atomInfo.js";
import { describeStereo } from "./modelContext.js";
import { fmtRf } from "./tlcSpots.js";
import { noteSentence } from "./selection.js";
import { quote } from "./calculation.js";
import { differences, inOrder, pointText } from "./plotPoints.js";
import { spanText } from "../protein/residues.js";
import { between, joined, namedParts } from "../protein/selection.js";
import { atomText, COMPUTED } from "./measure3d.js";
import { equationText } from "./reactionSpecies.js";

// Längere Namen passen nicht in einen Knopf (320 px), der Satz trägt sie trotzdem.
const MAX_LABEL_NAME = 24;

/** Wie der Satz den Stoff nennt: Name, sonst SMILES. */
function ref({ name, smiles }) {
  return (name || "").trim() || (smiles || "").trim() || "this compound";
}

// --- Mechanismus-Regel ---------------------------------------------------------
// Welche Mechanismus-Knöpfe es gibt, entscheidet der Server: generate_molecule
// legt `followUpMechanisms` ins Payload (mechanism_substrate.follow_up_mechanisms),
// gerechnet mit genau dem Partner, den der Satz unten nennt. Das Panel kennt weder
// Bindungen noch Stereochemie; die frühere Schätzung aus Atomabständen bot
// Dichlormethan, Bernsteinsäure, Lactone, umlagernde Kationen und Gemische an, die
// der Server ablehnt (11.12.2026, tests/test_mechanism_follow_ups.py). Fehlt die
// Liste (Datenblatt, älteres Payload), gibt es keinen Mechanismus-Knopf.
// Reihenfolge = welcher Knopf vorn steht; E2 kommt zusätzlich als eigener Knopf.
// E1 bekommt keinen: für tertiäre Halogenide steht SN1 da, beide über dasselbe Kation.
const MAIN_MECHANISMS = [
  { key: "fischer_ester:acid", type: "fischer_ester", role: "acid" },
  { key: "fischer_ester:alcohol", type: "fischer_ester", role: "alcohol" },
  { key: "sn2", type: "sn2", role: "substrate" },
  { key: "sn1", type: "sn1", role: "substrate" },
  { key: "ester_hydrolysis_base", type: "ester_hydrolysis_base", role: "ester" },
  { key: "addition_hx", type: "addition_hx", role: "alkene" },
];

/** Der vordere Mechanismus-Knopf aus der Serverliste — oder null. */
export function mechanismFor(mechanisms) {
  const ok = new Set(Array.isArray(mechanisms) ? mechanisms : []);
  const hit = MAIN_MECHANISMS.find((m) => ok.has(m.key));
  return hit ? { type: hit.type, role: hit.role } : null;
}

/** E2 als zusätzlicher Knopf, wenn der Server ihn zeichnet. */
export function eliminationFor(mechanisms) {
  return Array.isArray(mechanisms) && mechanisms.includes("e2") ? { type: "e2", role: "substrate" } : null;
}

function mechanismAction(mech, who) {
  if (mech.type === "fischer_ester") {
    const text = mech.role === "acid"
      ? `Show me the Fischer esterification mechanism for ${who} with methanol, step by step.`
      : `Show me the Fischer esterification mechanism for acetic acid with ${who}, step by step.`;
    return { id: "mechanism", label: "Fischer esterification mechanism", text };
  }
  if (mech.type === "ester_hydrolysis_base") {
    return { id: "mechanism", label: "Saponification mechanism",
      text: `Show me the mechanism of the basic hydrolysis (saponification) of ${who} with hydroxide, step by step.` };
  }
  if (mech.type === "addition_hx") {
    return { id: "mechanism", label: "HBr addition mechanism",
      text: `Show me the mechanism of the addition of HBr to ${who}, step by step.` };
  }
  if (mech.type === "sn2") {
    return { id: "mechanism", label: "SN2 mechanism",
      text: `Show me the SN2 mechanism of ${who} with hydroxide as the nucleophile, step by step.` };
  }
  return { id: "mechanism", label: "SN1 mechanism",
    text: `Show me the SN1 mechanism of ${who} in water, step by step.` };
}

// --- Molekül --------------------------------------------------------------------

/**
 * Knöpfe unter einer Strukturformel. `pinned` = festgehaltene Auswahl (U4):
 * eine Gruppe bringt zwei Knöpfe vorn, die sich auf sie beziehen.
 */
export function moleculeFollowUps({ name, smiles, groups, mechanisms, pinned, remote = false, remoteTools, drawn, warnings }) {
  const who = ref({ name, smiles });
  const short = (name || "").trim();
  const quizLabel = short && short.length <= MAX_LABEL_NAME && short !== smiles
    ? `Quiz me on ${short}` : "Quiz me on this compound";
  // Gehostet nur, was der Server dort registriert hat (utils/remoteTools.js).
  const has = (tool) => canUseTool({ remote, remoteTools }, tool);
  const mech = has("generate_mechanism") ? mechanismFor(mechanisms) : null;
  const elim = has("generate_mechanism") ? eliminationFor(mechanisms) : null;
  const general = [
    ...(mech ? [mechanismAction(mech, who)] : []),
    ...(elim ? [{ id: "elimination", label: "E2 mechanism",
      text: `Show me the E2 elimination of ${who} with ethoxide as the base, step by step.` }] : []),
    ...(has("predict_spectrum")
      ? [{ id: "ir", label: "Predict the IR bands", text: `Predict the IR bands of ${who}.` }] : []),
    ...(has("compare_molecules")
      ? [{ id: "compare", label: "Compare with a related compound",
          text: `Compare ${who} with a closely related compound and draw both structures side by side.` }] : []),
    { id: "quiz", label: quizLabel, text: `Quiz me on ${who}: ask one question at a time and wait for my answer.` },
  ];
  const group = pinned?.kind === "group" ? (groups || []).find((g) => g.name === pinned.name) : null;
  if (group) {
    const label = groupInfo(group.name).label.toLowerCase();
    return [
      { id: "group-explain", label: `Explain this ${label}`, color: group.color,
        text: `Explain the ${label} group in ${who}: where it sits in the structure and how it shapes the compound's properties.` },
      { id: "group-reactions", label: "Reactions of this group", color: group.color,
        text: `What are the typical reactions of the ${label} group in ${who}?` },
      ...general.slice(0, 3),
    ];
  }
  if (pinned?.kind === "atom") {
    const own = atomFollowUps({ name, smiles, pinned, drawn });
    if (own.length) return [...own, ...general.slice(0, 3)];
  }
  if (pinned?.kind === "stereo") {
    const own = stereoFollowUps({ name, smiles, warnings, drawn });
    if (own.length) return [...own, ...general.slice(0, 3)];
  }
  return [
    { id: "explain", label: "Explain the structure", text: `Explain the structure of ${who} and its functional groups.` },
    ...general,
  ];
}

// Die Nummern des Panels kennt Claude nicht sicher; deshalb trägt der Satz Nachbarn und SMILES mit.
const withSmiles = (name, smiles) => (smiles && smiles !== name ? ` (SMILES ${smiles})` : "");

/** Ein markiertes Atom. `study`: Der Satz nennt den Stoff nicht, solange sein Name verdeckt ist. */
export function atomFollowUps({ name, smiles, pinned, drawn, study = false, nameRevealed = true }) {
  const what = describeAtom(drawn, pinned?.idx);
  if (!what) return [];
  const el = elementName(drawn.atoms.find((a) => a.idx === pinned.idx).el);
  if (study) {
    const hidden = !nameRevealed;
    return [{ id: "atom", label: `Give me a hint about this ${el} atom`,
      text: `Give me a hint about one atom in ${hidden ? "the compound in the panel" : ref({ name, smiles })}${withSmiles("", smiles)}: ${what}.${noteSentence(pinned.note)} `
        + `What should I look at to work out its role? ${hidden ? "Don't tell me its name or anything I still have covered" : "Don't give away anything I still have covered"}.` }];
  }
  return [{ id: "atom", label: `Explain this ${el} atom`,
    text: `Explain one atom in ${ref({ name, smiles })}${withSmiles(name, smiles)}: ${what}.${noteSentence(pinned.note)} `
      + "What is its role in the structure, and how does it shape the compound's reactivity?" }];
}

/** Die festgehaltenen offenen Stereoelemente. */
export function stereoFollowUps({ name, smiles, warnings, drawn }) {
  const list = (warnings || []).filter((w) => w.atoms?.length);
  if (!list.length) return [];
  const centre = list.some((w) => w.kind === "atom"), bond = list.some((w) => w.kind === "double_bond");
  const label = list.length > 1 ? "Explain these open stereo elements" : centre ? "Explain this stereocentre" : "Explain this double bond";
  return [{ id: "stereo", label,
    text: `In ${ref({ name, smiles })}${withSmiles(name, smiles)} the configuration is left open at ${describeStereo(list, drawn)}. `
      + `Explain how the substituents decide ${centre && bond ? "R or S and E or Z" : centre ? "R or S" : "E or Z"} here, and what differs between the isomers.` }];
}

/**
 * Lernmodus: der Name ist verdeckt, der Satz landet aber sichtbar im Chat.
 * Deshalb nennt er den Stoff per SMILES (Claude erkennt ihn daran, der Nutzer
 * liest den Namen nicht mit), bis der Name aufgedeckt ist.
 */
export function studyFollowUps({ name, smiles, nameRevealed }) {
  const hidden = !nameRevealed && Boolean(smiles);
  const who = hidden ? `the compound in the panel (SMILES ${smiles})` : ref({ name, smiles });
  const keep = hidden ? "Don't tell me its name or anything I still have covered" : "Don't give away anything I still have covered";
  return [
    { id: "hint", label: "Give me a hint", text: `Give me a hint about ${who}. ${keep}.` },
    { id: "quiz", label: "Quiz me on this compound",
      text: `Quiz me on ${who}: ask one question at a time and wait for my answer. ${keep} before I answer.` },
    { id: "next", label: "Next: a similar compound",
      text: `Draw a compound similar to ${who} for me to study next. Don't tell me its name; I want to work it out.` },
  ];
}

// --- Reaktion und Mechanismus ------------------------------------------------------

function sides(data) {
  const names = (list, fallback) => (list || []).map((m, i) => (m?.name || "").trim() || fallback?.[i] || "").filter(Boolean);
  return {
    left: names(data.reactants, data.request?.reactants),
    right: names(data.products, data.request?.products),
  };
}

/** Mechanismus aus dem Reaktionsnamen — nur Familien, die generate_mechanism kann. */
export function mechanismFromReactionName(name) {
  const n = String(name || "");
  if (/saponif|ester hydrolysis|verseif/i.test(n)) return { type: "ester_hydrolysis_base", label: "basic ester hydrolysis" };
  if (/fischer|esterif/i.test(n)) return { type: "fischer_ester", label: "Fischer esterification" };
  if (/markovnikov|markownikoff|(?<!de)hydrohalogenation|addition of H(Cl|Br|I)\b/i.test(n)) {
    return { type: "addition_hx", label: "HX addition" };
  }
  if (/(^|[\s(])E\s?2\b/.test(n)) return { type: "e2", label: "E2" };
  if (/(^|[\s(])E\s?1\b/.test(n)) return { type: "e1", label: "E1" };
  if (/\bS\s?N\s?2\b/i.test(n)) return { type: "sn2", label: "SN2" };
  if (/\bS\s?N\s?1\b/i.test(n)) return { type: "sn1", label: "SN1" };
  return null;
}

const ROLE_QUESTION = {
  reactant: "What happens to it in this reaction", product: "How is it formed in this reaction",
  target: "Why is it cut like this", precursor: "What does it contribute to the target",
};

/** Ein gewählter Stoff (reactionSpecies.listSpecies): Rolle und Koeffizient wie gezeichnet. */
function speciesFollowUps(data, s) {
  const cond = [data.conditions, data.conditions_below].filter(Boolean).join("; ");
  const open = data.balance && !data.balance.balanced ? " The equation is not balanced as drawn." : "";
  return [
    { id: "species", label: "Explain its role",
      text: `In the reaction ${data.name ? `"${data.name}" ` : ""}(${equationText(data)}${cond ? `; ${cond}` : ""}), ${s.name} is ${s.role === "target" ? "the" : "a"} ${s.role} with the coefficient ${s.coefficient}.${s.entered}${open} `
        + `${ROLE_QUESTION[s.role]}, and what does its coefficient say?` },
    ...(canUseTool(data, "generate_molecule") ? [{ id: "draw", label: "Draw this compound",
      text: `Draw ${s.name}${s.input && s.input !== s.name ? ` (${s.input})` : ""}.` }] : []),
  ];
}

export function reactionFollowUps(data, species = null) {
  if (species) return [...speciesFollowUps(data, species), ...reactionFollowUps(data)];
  const { left, right } = sides(data);
  const equation = `${left.join(" + ")} → ${right.join(" + ")}`;
  const actions = [];
  const mech = canUseTool(data, "generate_mechanism") ? mechanismFromReactionName(data.name) : null;
  // Gehostet reichen Titel wie „SN2“ allein nicht. Der Server muss die
  // Familie für genau dieses Substratpaar freigeben.
  const allowed = !data.remote || (left.length === 2 && Array.isArray(data.followUpMechanisms)
    && data.followUpMechanisms.includes(mech?.type));
  if (mech && left.length && allowed) {
    actions.push({ id: "mechanism", label: "Show the mechanism",
      text: `Show me the ${mech.label} mechanism for ${left.join(" and ")}, step by step.` });
  }
  if (left.length || right.length) {
    const cond = data.conditions ? ` (${data.conditions})` : "";
    const lead = data.name ? `Explain the ${data.name}` : "Explain this reaction";
    actions.push({ id: "explain", label: "Explain this reaction", text: `${lead}: ${equation}${cond}.` });
  }
  return actions;
}

export function mechanismFollowUps(data, { mode, step, revealed, arrow }) {
  const steps = data.steps || [];
  const name = data.name || "this reaction";
  const concerted = Boolean(concertedKind(data.reaction_type));
  const item = concerted ? "view" : "step";
  // Lernmodus (11.12.2026): solange der Schritt verdeckt ist, nur ein Hinweis — der Satz steht sichtbar
  // im Chat und nennt deshalb weder die Bezeichnung des Schritts noch, was darin passiert.
  if (mode === "practice" && steps[step] && !(revealed || []).includes(step)) {
    return [{ id: "hint", label: `Give me a hint for this ${item}`,
      text: `I'm practising the mechanism "${name}" in the panel: ${item} ${step + 1} of ${steps.length}, `
        + `arrows still covered. Give me one hint for this ${item}. Don't tell me the answer or describe the arrows.` }];
  }
  const first = (mode === "step" || mode === "practice") && steps[step]
    ? { id: "step", label: `Explain this ${item}`,
        text: `Explain ${item} ${step + 1} of ${steps.length} in the mechanism "${name}": ${steps[step].label}.` }
    : { id: "overview", label: "Explain this mechanism",
        text: concerted ? `Explain the concerted step in "${name}" using the views shown.` : `Explain the mechanism "${name}" step by step.` };
  const energy = canUseTool(data, "generate_energy_profile") ? ENERGY_SHAPE[data.reaction_type] : null;
  return [
    ...(arrow && steps[step] ? [{ id: "arrow", label: "Explain this arrow",
      text: `Explain one electron arrow in ${item} ${step + 1} of ${steps.length} (${steps[step].label}) of the mechanism "${name}": it runs ${arrow.detail}. `
        + "Why do the electrons move from there to there, and what does this arrow change in the bonds and charges?" }] : []),
    first,
    ...(energy ? [{ id: "energy", label: "Energy profile",
      text: `Draw the energy profile of "${name}" (${energy}), schematic without numbers.` }] : []),
    { id: "quiz", label: "Quiz me on this mechanism",
      text: `Quiz me on the mechanism "${name}": ask one question at a time and wait for my answer.` },
  ];
}

// generate_energy_profile hat Vorlagen für SN1/E1 und SN2/E2 (server.py, Vorlagen
// sn1_e1 und sn2_e2), keine für Fischer-Veresterung, HX-Addition und Verseifung:
// dort kein Knopf.
const ENERGY_SHAPE = {
  sn1: "SN1: two steps via a carbocation",
  e1: "E1: two steps via a carbocation",
  sn2: "SN2: one concerted step",
  e2: "E2: one concerted step",
};

// --- 3D-Molekül (W24) ---------------------------------------------------------------

const QUESTION_3D = {
  distance: (m) => (m.bonded ? "Is this a typical length for this bond, and what determines it?" : "What does this distance say about the shape of the molecule?"),
  angle: (m) => (m.bonded ? "What determines this angle at the middle atom?" : "What does this angle say about the shape of the molecule?"),
  "torsion angle": (m) => (m.bonded ? "Which conformation is this around the middle bond, and why is it favourable or not?" : "What does this torsion angle say about the shape of the molecule?"),
};

/** `ids` = gewählte Atome, `value` = measure3d.measure. Der Wert ist gerechnet; der Satz sagt es. */
export function atoms3dFollowUps(data, ids = [], value = null) {
  if (!data.atoms?.length) return [];
  const who = ref(data);
  const count = " Atoms are counted from 1 in the model's atom list.";
  const own = !ids.length ? [] : !value ? [{ id: "atoms", label: "Explain this atom",
    text: `Explain the atom ${atomText(data, ids[0])} in the 3D model of ${who}: what is the geometry around it, and why?${count}` }]
    : [{ id: "atoms", label: `Explain this ${value.kind}`,
      text: `In the 3D model of ${who}, the ${value.kind} ${ids.map((i) => atomText(data, i)).join("–")} is `
        + (value.value ? `${value.value} ${COMPUTED} (calculated, not experimental)${value.bonded || value.kind === "distance" ? "" : "; not all neighbours in this list are bonded"}. ${QUESTION_3D[value.kind](value)}`
          : `not defined ${COMPUTED}, because ${value.why}. What does that say about the shape of the molecule?`) + count }];
  return [...own,
    { id: "shape", label: "Explain the shape", text: `Explain the 3D shape of ${who} and what causes it.` },
    ...(canUseTool(data, "generate_molecule") ? [{ id: "draw", label: "Draw the structural formula", text: `Draw the structural formula of ${who}.` }] : [])];
}

// --- Laborgrafiken und Protein -----------------------------------------------------

// compare_molecules nimmt lokal 2–4 Strukturen, gehostet genau zwei.
const COMPARE_MIN = 2;
const COMPARE_MAX = 4;

function joinNames(names) {
  if (names.length <= 1) return names.join("");
  return `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
}

/** Batch-Übersicht (Etappe 2): eine Zeile für alle Stoffe statt einer je Karte. */
export function batchFollowUps(molecules, data = {}) {
  const names = (molecules || []).map((m) => ref({ name: m?.name, smiles: m?.smiles ?? m?.properties?.smiles }));
  if (names.length === 0) return [];
  const all = joinNames(names);
  const actions = [];
  const max = data.remote ? 2 : COMPARE_MAX;
  if (canUseTool(data, "compare_molecules") && names.length >= COMPARE_MIN && names.length <= max) {
    actions.push({ id: "compare", label: "Compare these compounds",
      text: `Compare ${all}: draw them side by side and explain the structural differences.` });
  }
  actions.push({ id: "groups", label: "Explain their functional groups",
    text: `Which functional groups do ${all} have, and how do they differ?` });
  actions.push({ id: "quiz", label: "Quiz me on these compounds",
    text: `Quiz me on ${all}: ask one question at a time and wait for my answer.` });
  return actions;
}

// Namen der Spektrenarten, auch für den Kopf des Panels
export const SPECTRUM_NAMES = {
  ir: "IR", nir: "NIR", raman: "Raman", uv_vis: "UV/Vis", fluorescence: "Fluorescence", ord: "ORD", cd: "CD",
  nmr_1h: "¹H NMR", nmr_13c: "¹³C NMR", ms: "MS",
};

// --- Benannte Punkte in Diagrammen (W23) ---------------------------------------------------------------

const PLOT_NAMES = {
  titration: "titration curve", species: "species distribution", pk: "concentration-time curve",
  dose_response: "dose-response curve", calibration: "calibration plot", energy: "energy profile",
};

/** Die Frage hängt daran, was die Punkte in diesem Diagramm bedeuten. */
function pointsQuestion(plot, list) {
  const [a, b] = list, two = list.length === 2;
  const all = (kind) => list.every((p) => p.kind === kind);
  if (plot === "spectrum_ms") {
    return two ? "Which fragments could these be, and what loss does the mass difference correspond to?"
      : `Which fragment${b ? "s" : ""} could ${b ? "these" : "this"} be?`;
  }
  if (plot.startsWith("spectrum_")) {
    return !b ? "Which structural feature gives this signal?"
      : `What distinguishes these ${two ? "two " : ""}signals, and which structural features cause them?`;
  }
  switch (plot) {
    case "titration":
      if (!b && a.kind === "equivalence") return a.y === 7 ? "What determines the pH at this point?" : "Why is the pH at this equivalence point not 7?";
      if (!b) return "Why does the solution buffer here, and how does the pH relate to the pKa?";
      return all("equivalence") ? "Why does the pH differ between these equivalence points?" : "What happens in the solution between these points?";
    case "species":
      return b ? "What does the distance between these pKa values mean for the species in between?"
        : "What does this pKa mean for the two species that cross here?";
    case "pk": return "What determines how high and how early this maximum is?";
    case "dose_response":
      if (b) return "What does this shift say about the antagonist?";
      return a.id === "ec50" ? "What does this EC50 say about the potency?" : "Why does the antagonist shift the EC50?";
    case "calibration":
      if (b) return all("sample") ? "What does the difference between these samples mean, and how reliable is it?" : "How do these points relate to the calibration line?";
      if (a.kind === "sample") return "How is this sample read off the line, and how reliable is the result?";
      return a.kind === "intercept" ? "What does this x-intercept say about the content of the sample?" : "How well does this standard fit the line?";
    case "energy": {
      if (!b) {
        return { reactants: "What does this level mean for the reaction?", products: "What does this level mean for the reaction?",
          ts: "What does this transition state mean for the reaction?", intermediate: "What does this intermediate mean for the reaction?" }[a.kind];
      }
      if (!two) return "How do these levels shape the course of the reaction?";
      if (a.kind === "ts" && b.kind === "ts") return a.group !== b.group ? "How does the catalyst change the barrier?" : "Which of these transition states matters more for the rate, and why?";
      if (a.kind === "reactants" && b.kind === "products") return "What does the overall change mean for the reaction?";
      return a.kind !== "products" && b.kind === "ts" ? "What does this barrier mean for the rate of the reaction?" : "What does the difference between these levels mean?";
    }
    default: return b ? "How do these points relate to each other?" : "What does this point mean?";
  }
}

/** `selection` = { block, chosen } aus usePlotSelection. Punkte, Werte und Differenz stehen ausgeschrieben im Satz. */
export function pointFollowUps(data, { block, chosen } = {}, note = "") {
  if (!block || !chosen?.length) return [];
  const list = inOrder(block, chosen), many = list.length > 1;
  const said = joined(list.slice(0, 60).map((p) => pointText(block, p)));
  if (block.between) {
    const [a, b] = block.between, which = many ? "these differences" : "this difference";
    return [{ id: "points", label: `Explain ${which}`,
      text: `Explain ${which} between ${a} (left) and ${b} (right): ${said}.${noteSentence(note, many)} How does this change the properties?` }];
  }
  const spectrum = block.plot.startsWith("spectrum_");
  const type = spectrum ? `${SPECTRUM_NAMES[data.spectrum_type] || ""} spectrum`.trim() : PLOT_NAMES[block.plot] || "plot";
  // Spektren sind immer schematisch, beim Energieprofil sagt es der Block
  const where = `the ${spectrum || block.schematic ? "schematic " : ""}${type}${data.name ? ` "${data.name}"` : ""}`;
  const delta = differences(block, chosen);
  const word = spectrum ? "signal" : "point";
  return [{ id: "points", label: many ? `Compare these ${list.length === 2 ? "two " : ""}${word}s` : `Explain this ${word}`,
    text: `${many ? "Compare" : "Explain"} ${said} in ${where}.`
      + (delta.length ? ` ${delta.join(", ")}${block.delta.some((d) => d.of === "y") ? ` from ${list[0].label} to ${list[1].label}` : ""}.` : "")
      + (block.schematic ? " The diagram carries no energy values." : "")
      + `${noteSentence(note, many)} ${pointsQuestion(block.plot, list)}` }];
}

/** `point` = festgehaltene Ablesung samt Einheit („1740 cm⁻¹ · Transmission 12 %“). */
export function spectrumFollowUps(data, point = "", note = "", selection = undefined) {
  const named = point ? [] : pointFollowUps(data, selection, note);
  if (named.length) return [...named, ...spectrumFollowUps(data)];
  if (point) {
    const type = SPECTRUM_NAMES[data.spectrum_type] || data.spectrum_type || "";
    return [{ id: "reading", label: "Explain this point",
      text: `Explain this point in the schematic ${type ? `${type} ` : ""}spectrum${data.name ? ` of ${data.name}` : ""}: ${point}.${noteSentence(note)} `
        + "Which structural feature gives a signal there? If the point lies between the signals, say so." },
      ...spectrumFollowUps(data)];
  }
  const of = data.name ? ` of ${data.name}` : "";
  const kind = data.spectrum_type ? `${data.spectrum_type} ` : "";
  return [{ id: "explain", label: "Explain this spectrum",
    text: `Explain the ${kind}spectrum${of}: which signals belong to which structural features?` }];
}

const spotText = (s) => `the ${s.color ? `${s.color} ` : ""}spot at Rf ${fmtRf(s.rf)}${s.label ? ` ("${s.label}")` : ""} in the lane "${s.lane}"`;

/** `spots` = gewählte Flecken aus tlcSpots.listSpots. */
export function tlcFollowUps(data, spots = [], note = "") {
  if (spots.length) {
    const plate = `on the TLC plate${data.name ? ` "${data.name}"` : ""}${data.solvent ? ` (mobile phase ${data.solvent})` : ""}`;
    const rest = tlcFollowUps(data);
    if (spots.length === 1) {
      return [{ id: "spots", label: "Explain this spot",
        text: `Explain ${spotText(spots[0])} ${plate}: what does its Rf value say about the compound?${noteSentence(note)}` }, ...rest];
    }
    const delta = spots.length === 2 ? ` Their ΔRf is ${fmtRf(Math.abs(spots[0].rf - spots[1].rf))}.` : "";
    return [{ id: "spots", label: spots.length === 2 ? "Compare these two spots" : "Compare these spots",
      text: `Compare ${joined(spots.slice(0, 60).map(spotText))} ${plate}.${delta}${noteSentence(note, true)} What do the Rf values say about the compounds, and could any of them be the same substance?` }, ...rest];
  }
  const lanes = (data.lanes || []).map((l) => l.name).filter(Boolean);
  const which = lanes.length ? ` with the lanes ${lanes.join(", ")}` : "";
  return [{ id: "explain", label: "Explain this TLC plate",
    text: `Explain this TLC plate${which}: what do the Rf values say about the compounds?` }];
}

/** Rechnung (W26): Der Satz trägt Formel und Zahlen, damit Claude denselben Schritt meint. */
export function calculationFollowUps(data, chosen = null) {
  if (!data.name) return [];
  const where = `"${data.name}"`;
  if (!chosen) {
    return [{ id: "explain", label: "Explain the result",
      text: `What does the result of ${where}${data.headline ? ` (${data.headline})` : ""} mean, and which assumptions does it rest on?` }];
  }
  if (chosen.band) {
    return [{ id: "band", label: "Explain this band",
      text: `Explain this entry of ${where}: ${quote(chosen)}. Which vibration causes it, and how do I recognise it in the spectrum?` }];
  }
  const ask = [{ id: "step", label: "Explain this step", text: `Explain this step of ${where}: ${quote(chosen)}. Why is it calculated this way?` }];
  if (chosen.formula && chosen.substituted) {
    ask.push({ id: "change", label: "What if a value doubles?",
      text: `In ${where}, take this step: ${quote(chosen)}. Which input matters most, and what is the result if it doubles?` });
  }
  return ask;
}

export function plotFollowUps(data, selection = undefined) {
  if (selection?.point) {
    return [{ id: "reading", label: "Explain this point",
      text: `Explain this reading on the current plot: ${selection.point}${selection.note ? `.${noteSentence(selection.note)}` : ""}` }, ...plotFollowUps(data)];
  }
  if (selection?.chosen?.length) return [...pointFollowUps(data, selection, selection.note), ...plotFollowUps(data)];
  if (!data.name) return [];
  // compare_molecules kommt als „plot“-Payload; sein Untertitel ist fest (server.py).
  if (/^Structure comparison/i.test(data.subtitle || "")) {
    return [{ id: "explain", label: "Explain the differences",
      text: `Explain the structure comparison ${data.name}: what do the highlighted differences mean for the properties of the compounds?` }];
  }
  return [{ id: "explain", label: "Explain this plot", text: `Explain the plot "${data.name}" and what it shows.` }];
}

/** Der Satz zur Auswahl: Nummern, Name, Eintrag und Kette stehen drin, denn der Kontexttext ist kein Versprechen. */
function proteinSelection(data, highlight) {
  const p = data.protein || {};
  const entry = p.identifier ? `, ${p.source === "alphafold" ? "AlphaFold model" : "PDB"} ${p.identifier}` : "";
  if (!highlight.parts) {
    const label = highlight.label ? ` "${highlight.label}"` : "";
    return { id: "selection", label: "Explain the marked part",
      text: `Explain the marked part${label} of ${data.name}${entry} chain ${highlight.chain}, residues ${spanText(highlight.shown, 40)}.` };
  }
  const { parts } = highlight, chains = namedParts(parts), gap = between(parts);
  const what = chains.length === 1
    ? `${chains[0].text} of ${data.name}${entry} chain ${chains[0].chain}`
    : `${joined(chains.map((c) => `${c.text} of chain ${c.chain}`))} in ${data.name}${entry}`;
  const word = parts.length > 1 ? "these sections" : parts[0].kind === "E" ? "this strand" : "this helix";
  return { id: "selection", label: `Explain ${word}`,
    text: `Explain ${what}: ${parts.length > 1 ? "how these sections sit relative to each other and what they do" : `where ${word} sits in the structure and what it does`}.`
      + (gap ? ` The Cα atoms of their middle residues (${gap.at.join(" and ")}) are ${gap.text} apart.` : "")
      + noteSentence(highlight.note, parts.length > 1)
      + " Strands and helices are counted along the chain, as the panel does." };
}

export function proteinFollowUps(data, highlight = null) {
  if (!data.name) return [];
  return [...(highlight ? [proteinSelection(data, highlight)] : []),
    { id: "explain", label: "Explain this protein", text: `Explain the structure and function of ${data.name}.` }];
}
