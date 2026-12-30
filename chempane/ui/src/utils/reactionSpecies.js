// Einen Stoff der Reaktion wählen (W24). Alles steht im Payload: Name, Seite und der gezeichnete Koeffizient.

/** [{ id, name, input, coefficient, role }], Edukte vor Produkten. Die id hängt nur am Platz: So überlebt die
 *  Auswahl „Apply coefficients“ und „Undo“, der Koeffizient kommt aus der gerade gezeigten Gleichung. */
export function listSpecies(data) {
  // Bei ⇒ übergibt der Server das Zielmolekül als Edukt und die Vorstufen als Produkte
  const roles = data.arrow === "retro" ? ["target", "precursor"] : ["reactant", "product"];
  return ["reactants", "products"].flatMap((key, side) => (data[key] || []).map((m, i) => {
    const input = String(data.request?.[key]?.[i] ?? "").trim();
    return { id: `${key}:${i}`, name: String(m?.name || "").trim() || input || `${roles[side]} ${i + 1}`, input,
      coefficient: m?.coefficient || 1, role: roles[side] };
  }));
}

export const speciesStatus = (s) => (s ? `${s.name} · ${s.role} · coefficient ${s.coefficient}` : "");

const side = (list) => list.map((s) => `${s.coefficient > 1 ? `${s.coefficient} ` : ""}${s.name}`).join(" + ");
const SIGN = { equilibrium: "⇌", retro: "⇒" };

/** „propane + 5 oxygen → 3 carbon dioxide + 4 water“, wie gezeichnet. */
export function equationText(data) {
  const list = listSpecies(data);
  return [side(list.filter((s) => s.id.startsWith("reactants"))), side(list.filter((s) => s.id.startsWith("products")))]
    .join(` ${SIGN[data.arrow] || "→"} `);
}
