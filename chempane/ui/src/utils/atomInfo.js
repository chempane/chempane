// Ein einzelnes Atom in Worten (W22). Das Payload trägt keine Bindungsliste. Zwei Quellen, beide sicherer als
// Abstände zu messen (überbrückte Ringe zeichnen nicht gebundene Atome nah beieinander):
// 1. lokal die Zeichnung: RDKit schreibt an jeden Strich `class='bond-3 atom-3 atom-4'`;
// 2. gehostet das SMILES, denn dort streicht der Server diese Angaben (svg_renderer.compact_svg). Es gilt nur,
//    wenn Elemente und Bindungslängen zur Atomliste passen. Sonst nennt der Text keine Nachbarn.
// Gezählt wird ab 1, wie bei der Hybridisierung; das sind keine IUPAC-Nummern.
const ELEMENTS = {
  C: "carbon", H: "hydrogen", N: "nitrogen", O: "oxygen", S: "sulfur", P: "phosphorus",
  F: "fluorine", Cl: "chlorine", Br: "bromine", I: "iodine", B: "boron", Si: "silicon",
};

export function elementName(el) {
  return ELEMENTS[el] || el || "unknown";
}

function bondsInSvg(svg) {
  const pairs = new Map();
  for (const [, a, b] of String(svg || "").matchAll(/class=['"]bond-\d+ atom-(\d+) atom-(\d+)['"]/g)) pairs.set(`${a}-${b}`, [Number(a), Number(b)]);
  return [...pairs.values()];
}

const TOKEN = /(\[[^\]]+\])|(Cl|Br|[BCNOPSFI])|([bcnops])|(%\d\d|\d)|([().])|([-=#$:/\\~])/y;
const BRACKET = /^\[\d*(?:([A-Z][a-z]?)|([a-z][a-z]?))/;

/** SMILES → { els, bonds }: nur, wer mit wem verbunden ist. null, wenn etwas unbekannt ist. */
export function readSmiles(smiles) {
  const els = [], bonds = [], branch = [], rings = new Map();
  let last = -1;
  TOKEN.lastIndex = 0;
  for (let at = 0; at < String(smiles || "").length; at = TOKEN.lastIndex) {
    TOKEN.lastIndex = at;
    const m = TOKEN.exec(smiles);
    if (!m) return null;
    const [, box, plain, aromatic, ring, sign] = m;
    if (box || plain || aromatic) {
      const [, up, low] = box ? BRACKET.exec(box) || [] : [null, plain, aromatic];
      const el = up || (low && low[0].toUpperCase() + low.slice(1));
      if (!el) return null;
      els.push(el);
      if (last >= 0) bonds.push([last, els.length - 1]);
      last = els.length - 1;
    } else if (ring) {
      if (rings.has(ring)) { bonds.push([rings.get(ring), last]); rings.delete(ring); } else rings.set(ring, last);
    } else if (sign === "(") branch.push(last);
    else if (sign === ")") last = branch.pop() ?? -1;
    else if (sign === ".") last = -1;
  }
  return els.length && !rings.size && !branch.length ? { els, bonds } : null;
}

// Gelten die SMILES-Nummern für diese Atomliste? Elemente in derselben Reihenfolge, und die Bindungen so lang,
// wie RDKit sie zeichnet (alle gleich; überbrückte Ringe strecken einzelne).
function bondsInSmiles(atoms, smiles) {
  const read = readSmiles(smiles);
  if (!read || !(atoms?.length >= read.els.length) || atoms.some((a, i) => a.idx !== i || a.el !== (read.els[i] ?? "H"))) return [];
  const long = read.bonds.map(([a, b]) => Math.hypot(atoms[a].x - atoms[b].x, atoms[a].y - atoms[b].y));
  const usual = [...long].sort((a, b) => a - b)[long.length >> 1];
  const even = long.filter((d) => Math.abs(d - usual) < usual * 0.1).length;
  return usual > 0 && even >= long.length * 0.75 && long.every((d) => d < usual * 2.5) ? read.bonds : [];
}

/** Bindungen der Zeichnung { atoms, svg, smiles } als Paare von Atomnummern; leer = nicht sicher bekannt. */
export function bondsOf({ atoms, svg, smiles } = {}) {
  const drawn = bondsInSvg(svg);
  return drawn.length ? drawn : bondsInSmiles(atoms, smiles);
}

const signed = (q) => (q ? `${Math.abs(q) > 1 ? Math.abs(q) : ""}${q > 0 ? "+" : "−"}` : "");
const withH = (a) => `${a.el}${a.hCount ? `H${a.hCount > 1 ? a.hCount : ""}` : ""}${signed(a.charge)}`;

function around(drawn, idx) {
  const byIdx = new Map((drawn?.atoms || []).map((a) => [a.idx, a]));
  const near = bondsOf(drawn).filter((b) => b.includes(idx)).map(([a, b]) => byIdx.get(a === idx ? b : a)).filter(Boolean);
  return { atom: byIdx.get(idx), near };
}

const joined = (list) => (list.length < 2 ? list.join("") : `${list.slice(0, -1).join(", ")} and ${list.at(-1)}`);

/** Für das Panel: „Carbon atom 2 (CH), bonded to C1, N3, C4“. */
export function atomLine(drawn, idx) {
  const { atom, near } = around(drawn, idx);
  if (!atom) return "";
  return `${elementName(atom.el).replace(/^./, (c) => c.toUpperCase())} atom ${idx + 1} (${withH(atom)})`
    + (near.length ? `, bonded to ${near.map((a) => `${a.el}${a.idx + 1}`).join(", ")}` : "");
}

/** Für Claude: die Nachbarn samt Wasserstoffen, damit das Atom ohne die Nummern des Panels erkennbar ist. */
export function describeAtom(drawn, idx) {
  const { atom, near } = around(drawn, idx);
  if (!atom) return "";
  return `${elementName(atom.el)} atom ${idx + 1} (${withH(atom)})`
    + (near.length ? `, bonded to ${joined(near.map((a) => `${a.el}${a.idx + 1} (${withH(a)})`))}` : "");
}
