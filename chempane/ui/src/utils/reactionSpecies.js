// Einen Stoff der Reaktion wählen (W24). Alles steht im Payload: Name, Seite und der gezeichnete Koeffizient.

const VALENCE = { B: 3, C: 4, N: 3, O: 2, P: 3, S: 2, F: 1, Cl: 1, Br: 1, I: 1 };
const small = (n, digits) => (n > 1 ? [...String(n)].map((d) => digits[d]).join("") : "");

/** „O“ → „H₂O“, „[NH4+]“ → „NH₄⁺“: Unter einem einzelnen Schweratom lässt der Server die Beschriftung weg, weil die
 *  Zeichnung die Formel schon zeigt. Leer bei allem, was kein einzelnes Atom in SMILES ist. */
function oneAtomFormula(smiles) {
  const [, plain, el, h, n, sign, q] = /^(?:(Cl|Br|[BCNOPSFI])|\[([A-Z][a-z]?)(H(\d)?)?(?:([+-])(\d)?)?\])$/.exec(smiles) || [];
  const symbol = plain || el;
  if (!symbol) return "";
  const count = plain ? VALENCE[plain] : h ? Number(n || 1) : 0;
  const hs = count ? `H${small(count, "₀₁₂₃₄₅₆₇₈₉")}` : "";
  const charge = sign ? Number(q ?? 1) : 0; // „+0“ ist keine Ladung
  const first = !(charge && sign === "-") && /^(O|S|F|Cl|Br|I)$/.test(symbol);
  return (first ? hs + symbol : symbol + hs) + (charge ? small(charge, "⁰¹²³⁴⁵⁶⁷⁸⁹") + (sign === "+" ? "⁺" : "⁻") : "");
}

/** [{ id, name, input, entered, twin, coefficient, role }], Edukte vor Produkten. Der Server nennt eine SMILES-Eingabe
 *  nach ihrer Summenformel; `entered` hält Isomere auseinander, `twin` heißt: Der Name kommt mehrmals vor. Die id hängt nur am Platz: So überlebt die
 *  Auswahl „Apply coefficients“ und „Undo“, der Koeffizient kommt aus der gerade gezeigten Gleichung. */
export function listSpecies(data) {
  // Bei ⇒ übergibt der Server das Zielmolekül als Edukt und die Vorstufen als Produkte
  const roles = data.arrow === "retro" ? ["target", "precursor"] : ["reactant", "product"];
  const list = ["reactants", "products"].flatMap((key, side) => (data[key] || []).map((m, i) => {
    const input = String(data.request?.[key]?.[i] ?? "").trim();
    return { id: `${key}:${i}`, name: String(m?.name || "").trim() || oneAtomFormula(input) || input || `${roles[side]} ${i + 1}`, input,
      coefficient: m?.coefficient || 1, role: roles[side] };
  }));
  return list.map((s) => ({ ...s, entered: s.input && s.input !== s.name ? ` It was entered as ${s.input}.` : "",
    twin: list.filter((o) => o.name === s.name).length > 1 }));
}

export const speciesStatus = (s) => (s ? `${s.name}${s.twin && s.entered ? ` (${s.input})` : ""} · ${s.role} · coefficient ${s.coefficient}` : "");

const side = (list) => list.map((s) => `${s.coefficient > 1 ? `${s.coefficient} ` : ""}${s.name}`).join(" + ");
const SIGN = { equilibrium: "⇌", retro: "⇒" };

/** „propane + 5 oxygen → 3 carbon dioxide + 4 water“, wie gezeichnet. */
export function equationText(data) {
  const list = listSpecies(data);
  return [side(list.filter((s) => s.id.startsWith("reactants"))), side(list.filter((s) => s.id.startsWith("products")))]
    .join(` ${SIGN[data.arrow] || "→"} `);
}
