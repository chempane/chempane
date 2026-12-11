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
// generate_mechanism kann sieben Familien (server.py). Knöpfe gibt es für:
// fischer_ester (eine Carbonsäure oder ein primärer/sekundärer Alkohol), sn2
// (Methyl-, primäres oder sekundäres Alkylchlorid/-bromid/-iodid), sn1 (tertiäres
// oder benzylisches Alkylhalogenid), zusätzlich e2 für ein solches Halogenid mit
// β-H, ester_hydrolysis_base (genau ein Alkylester) und addition_hx (ein
// Kohlenwasserstoff mit genau einer C=C, kein Ethen). e1 bekommt keinen eigenen
// Knopf: für tertiäre Halogenide steht schon SN1 da, und beide laufen über
// dasselbe Kation. Die Gruppennamen kommen deutsch vom Server
// (svg_renderer._FUNCTIONAL_GROUPS): "Carbonsäure", "Hydroxyl" (nur [OX2H1][CX4],
// Phenol heißt eigens "Phenol"), "Halogenid" ([#6][F,Cl,Br,I] — auch Aryl und F,
// beides lehnt der Server ab, deshalb hier gefiltert).
const LEAVING = new Set(["Cl", "Br", "I"]);

function byIdx(atoms) {
  return new Map((atoms || []).map((a) => [a.idx, a]));
}

/** Kohlenstoff der Gruppe, der dem Atom `x` am nächsten liegt (= sein Bindungspartner). */
function partnerCarbon(atom, members) {
  let best = null;
  let bestD = Infinity;
  for (const m of members) {
    if (m.el !== "C" || m.idx === atom.idx) continue;
    const d = Math.hypot(m.x - atom.x, m.y - atom.y);
    if (d < bestD) {
      bestD = d;
      best = m;
    }
  }
  return best;
}

/**
 * sp3 = vier Bindungspartner. Das Payload trägt keine Bindungen, aber die
 * 2D-Zeichnung hat einheitliche Bindungslängen: schwere Nachbarn sind die Atome
 * im Abstand der C–X-Bindung (25 % Toleranz), dazu die impliziten H.
 */
function isSp3Carbon(c, x, atoms) {
  const bond = Math.hypot(x.x - c.x, x.y - c.y);
  if (!(bond > 0)) return false;
  const heavy = (atoms || []).filter((a) => a.idx !== c.idx && a.el !== "H"
    && Math.hypot(a.x - c.x, a.y - c.y) <= bond * 1.25).length;
  return heavy + (c.hCount ?? 0) === 4;
}

function halideMechanism(group, atoms, aromatic) {
  const map = byIdx(atoms);
  const members = group.atomIndices.map((i) => map.get(i)).filter(Boolean);
  for (const x of members) {
    if (!LEAVING.has(x.el)) continue;
    const c = partnerCarbon(x, members);
    if (!c || aromatic.has(c.idx)) continue;
    // Der Server verlangt ein Halogen an sp3-Kohlenstoff (mechanism_substrate):
    // Vinyl- und Säurechloride lehnt er ab. Lässt sich sp3 nicht belegen, kein Knopf.
    if (!isSp3Carbon(c, x, atoms)) continue;
    return (c.hCount ?? 0) >= 1 ? "sn2" : "sn1";
  }
  return null;
}

/** Schwere Nachbarn eines Atoms: Atome im Abstand einer Bindung (einheitliche 2D-Bindungslängen). */
function heavyNeighbours(atom, atoms, bond) {
  return (atoms || []).filter((a) => a.idx !== atom.idx && a.el !== "H"
    && Math.hypot(a.x - atom.x, a.y - atom.y) <= bond * 1.25);
}

/** E2 für ein Alkylhalogenid (Cl/Br/I an sp3-C), dessen Nachbar-C ein H trägt (β-H). */
export function eliminationFor(groups, atoms) {
  const list = groups || [];
  const halide = list.find((g) => g.name === "Halogenid");
  if (!halide || !atoms?.length) return null;
  const aromatic = new Set(list.find((g) => g.name === "Aromat")?.atomIndices || []);
  const map = byIdx(atoms);
  const members = halide.atomIndices.map((i) => map.get(i)).filter(Boolean);
  for (const x of members) {
    if (!LEAVING.has(x.el)) continue;
    const c = partnerCarbon(x, members);
    if (!c || aromatic.has(c.idx) || !isSp3Carbon(c, x, atoms)) continue;
    const bond = Math.hypot(x.x - c.x, x.y - c.y);
    const beta = heavyNeighbours(c, atoms, bond).filter((b) => b.el === "C" && b.idx !== x.idx
      && !aromatic.has(b.idx) && (b.hCount ?? 0) >= 1 && isSp3Carbon(b, c, atoms));
    if (beta.length) return { type: "e2", role: "substrate" };
  }
  return null;
}

/**
 * HX-Addition: ein reiner Kohlenwasserstoff mit genau zwei nicht-aromatischen
 * sp²-C, die aneinander gebunden sind (eine isolierte C=C). Ethen fällt weg — sein
 * Kation wäre primär, das lehnt der Server ab. Alles Weitere (Gemisch, Umlagerung)
 * begründet der Server selbst.
 */
function alkeneMechanism(groups, atoms, hybridization) {
  if (!atoms?.length || !hybridization?.length) return null;
  if (atoms.some((a) => a.el !== "C" && a.el !== "H")) return null;
  const aromatic = new Set((groups || []).find((g) => g.name === "Aromat")?.atomIndices || []);
  const sp2 = new Set(hybridization.find((h) => h.name === "sp²")?.atomIndices || []);
  const map = byIdx(atoms);
  const ends = [...sp2].filter((i) => !aromatic.has(i)).map((i) => map.get(i)).filter(Boolean);
  if (ends.length !== 2) return null;
  const [a, b] = ends;
  const d = Math.hypot(a.x - b.x, a.y - b.y);
  if (!(d > 0)) return null;
  // Gebunden: kein anderes Atom liegt näher an a als b
  const nearest = Math.min(...atoms.filter((o) => o.idx !== a.idx).map((o) => Math.hypot(o.x - a.x, o.y - a.y)));
  if (d > nearest * 1.25) return null;
  const subs = (atom, partner) => heavyNeighbours(atom, atoms, d).filter((n) => n.idx !== partner.idx).length;
  if (subs(a, b) + subs(b, a) === 0) return null;
  return { type: "addition_hx", role: "alkene" };
}

/** Basische Esterhydrolyse: genau eine Estergruppe, deren Alkoxy-C sp³ ist (kein Aryl-, kein Vinylester). */
function esterMechanism(groups, atoms) {
  const list = groups || [];
  const ester = list.find((g) => g.name === "Ester");
  if (!ester || (ester.count ?? 1) !== 1) return null;
  if (!atoms?.length) return { type: "ester_hydrolysis_base", role: "ester" };
  const aromatic = new Set(list.find((g) => g.name === "Aromat")?.atomIndices || []);
  const map = byIdx(atoms);
  const members = ester.atomIndices.map((i) => map.get(i)).filter(Boolean);
  // Alkoxy-O: das O der Gruppe mit zwei C-Nachbarn in der Gruppe; sein C außerhalb des C=O ist das Alkoxy-C
  for (const o of members.filter((m) => m.el === "O")) {
    const cs = members.filter((m) => m.el === "C");
    const near = cs.map((c) => [c, Math.hypot(c.x - o.x, c.y - o.y)]).sort((p, q) => p[1] - q[1]);
    if (near.length < 2 || near[1][1] > near[0][1] * 1.25) continue;
    if (near.slice(0, 2).some(([c]) => aromatic.has(c.idx))) return null;
    // Alkoxy-C = das der beiden, das kein C=O trägt (kein zweites O der Gruppe in Bindungsnähe); sp³ verlangt
    const bond = near[0][1];
    const alkoxy = near.slice(0, 2).map(([c]) => c).find((c) =>
      members.filter((m) => m.el === "O" && Math.hypot(m.x - c.x, m.y - c.y) <= bond * 1.25).length === 1);
    if (!alkoxy || !isSp3Carbon(alkoxy, o, atoms)) return null;
    return { type: "ester_hydrolysis_base", role: "ester" };
  }
  return null;
}

function isPrimaryOrSecondaryAlcohol(group, atoms) {
  if (!atoms?.length) return true; // ohne Atomliste nicht prüfbar — der Server nennt dann den Grund
  const map = byIdx(atoms);
  const members = group.atomIndices.map((i) => map.get(i)).filter(Boolean);
  const o = members.find((a) => a.el === "O");
  const c = o && partnerCarbon(o, members);
  return Boolean(c) && (c.hCount ?? 0) >= 1;
}

/** Welchen Mechanismus der Stoff hergibt — oder null (E2 zusätzlich: eliminationFor). */
export function mechanismFor(groups, atoms, hybridization) {
  const list = groups || [];
  const find = (name) => list.find((g) => g.name === name);
  if (find("Carbonsäure")) return { type: "fischer_ester", role: "acid" };
  const alcohol = find("Hydroxyl");
  // Nur ein Stoff mit genau einer Hydroxylgruppe: bei Polyolen (Zucker) wäre offen,
  // welche OH-Gruppe gemeint ist, und der Vorschlag passt nicht zum Stoff.
  if (alcohol && (alcohol.count ?? 1) === 1 && isPrimaryOrSecondaryAlcohol(alcohol, atoms)) {
    return { type: "fischer_ester", role: "alcohol" };
  }
  const halide = find("Halogenid");
  if (halide && atoms?.length) {
    const aromatic = new Set(find("Aromat")?.atomIndices || []);
    const type = halideMechanism(halide, atoms, aromatic);
    if (type) return { type, role: "substrate" };
  }
  return esterMechanism(list, atoms) || alkeneMechanism(list, atoms, hybridization);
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
export function moleculeFollowUps({ name, smiles, groups, atoms, hybridization, pinned, remote = false, remoteTools }) {
  const who = ref({ name, smiles });
  const short = (name || "").trim();
  const quizLabel = short && short.length <= MAX_LABEL_NAME && short !== smiles
    ? `Quiz me on ${short}` : "Quiz me on this compound";
  // Gehostet nur, was der Server dort registriert hat (utils/remoteTools.js).
  const has = (tool) => canUseTool({ remote, remoteTools }, tool);
  const mech = has("generate_mechanism") ? mechanismFor(groups, atoms, hybridization) : null;
  const elim = has("generate_mechanism") ? eliminationFor(groups, atoms) : null;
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
  if (mech && left.length) {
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

// compare_molecules nimmt 2–4 Strukturen (server.py): mehr bietet der Knopf nicht an.
const COMPARE_MIN = 2;
const COMPARE_MAX = 4;

function joinNames(names) {
  if (names.length <= 1) return names.join("");
  return `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
}

/** Batch-Übersicht (Etappe 2): eine Zeile für alle Stoffe statt einer je Karte. */
export function batchFollowUps(molecules) {
  const names = (molecules || []).map((m) => ref({ name: m?.name, smiles: m?.smiles ?? m?.properties?.smiles }));
  if (names.length === 0) return [];
  const all = joinNames(names);
  const actions = [];
  if (names.length >= COMPARE_MIN && names.length <= COMPARE_MAX) {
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
