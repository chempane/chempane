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
export function moleculeFollowUps({ name, smiles, groups, mechanisms, pinned, remote = false, remoteTools }) {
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
  return [
    { id: "explain", label: "Explain the structure", text: `Explain the structure of ${who} and its functional groups.` },
    ...general,
  ];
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

export function reactionFollowUps(data) {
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

export function mechanismFollowUps(data, { mode, step, revealed }) {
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

export function spectrumFollowUps(data) {
  const of = data.name ? ` of ${data.name}` : "";
  const kind = data.spectrum_type ? `${data.spectrum_type} ` : "";
  return [{ id: "explain", label: "Explain this spectrum",
    text: `Explain the ${kind}spectrum${of}: which signals belong to which structural features?` }];
}

export function tlcFollowUps(data) {
  const lanes = (data.lanes || []).map((l) => l.name).filter(Boolean);
  const which = lanes.length ? ` with the lanes ${lanes.join(", ")}` : "";
  return [{ id: "explain", label: "Explain this TLC plate",
    text: `Explain this TLC plate${which}: what do the Rf values say about the compounds?` }];
}

export function plotFollowUps(data) {
  if (!data.name) return [];
  // compare_molecules kommt als „plot“-Payload; sein Untertitel ist fest (server.py).
  if (/^Structure comparison/i.test(data.subtitle || "")) {
    return [{ id: "explain", label: "Explain the differences",
      text: `Explain the structure comparison ${data.name}: what do the highlighted differences mean for the properties of the compounds?` }];
  }
  return [{ id: "explain", label: "Explain this plot", text: `Explain the plot "${data.name}" and what it shows.` }];
}

export function proteinFollowUps(data) {
  if (!data.name) return [];
  return [{ id: "explain", label: "Explain this protein", text: `Explain the structure and function of ${data.name}.` }];
}
