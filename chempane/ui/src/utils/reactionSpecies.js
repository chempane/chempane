// Einen Stoff der Reaktion wählen (W24). Alles steht im Payload: Name, Seite und der gezeichnete Koeffizient.

/** [{ id, name, input, entered, twin, coefficient, role }], Edukte vor Produkten. Der Server nennt eine SMILES-Eingabe
 *  nach ihrer Summenformel; `entered` hält Isomere auseinander, `twin` heißt: Der Name kommt mehrmals vor. Die id hängt nur am Platz: So überlebt die
 *  Auswahl „Apply coefficients“ und „Undo“, der Koeffizient kommt aus der gerade gezeigten Gleichung. */
export function listSpecies(data) {
  // Bei ⇒ übergibt der Server das Zielmolekül als Edukt und die Vorstufen als Produkte
  const roles = data.arrow === "retro" ? ["target", "precursor"] : ["reactant", "product"];
  const list = ["reactants", "products"].flatMap((key, side) => (data[key] || []).map((m, i) => {
    const input = String(data.request?.[key]?.[i] ?? "").trim();
    return { id: `${key}:${i}`, name: String(m?.name || "").trim() || input || `${roles[side]} ${i + 1}`, input,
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
