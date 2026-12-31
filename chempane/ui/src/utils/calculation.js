// Reine Teile des Rechen-Panels (W26): Beschriftung und Satzbausteine aus den Schritten des Servers.

/** Überschrift eines Schritts; ohne eigene die Größe selbst („c“). */
export const label = (s) => s.title || s.symbol || "Result";

/** „pH = 4.46“; steht das Zeichen schon in der Überschrift oder gibt es keins, nur das Ergebnis. Reine Formelschritte
    (Geschwindigkeitsgesetz, Standardfehler) haben keins: leer. */
export const equation = (s) => (s.display && s.symbol && s.symbol !== label(s) ? `${s.symbol} = ${s.display}` : s.display || "");

/** Formel; ohne Ergebnis trägt sie das Zeichen, das sonst nirgends stünde („A = 1 cm × ε × c“). */
export const formula = (s) => (s.formula && !s.display && s.symbol && s.symbol !== label(s) ? `${s.symbol} = ${s.formula}` : s.formula || "");

/** „Buffer capacity: β = 0.0023“ für die Statuszeile, ohne Ergebnis nur die Überschrift. */
export const summary = (s) => [label(s), equation(s)].filter(Boolean).join(": ");

/** Ein Schritt in Worten für Kontext und Frage: Überschrift, Formel, eingesetzte Zahlen, Ergebnis. */
export function quote(s) {
  if (s.status) return s.status;
  const working = [formula(s), s.substituted && `with numbers ${s.substituted}`].filter(Boolean).join(", ");
  return [`${label(s)}${working ? ` (${working})` : ""}`, equation(s)].filter(Boolean).join(": ");
}

/** Wählbare Tabellenzeilen (IR-Banden) als Elemente mit derselben Kennung wie die Zeile. */
export const bands = (tables) => tables.filter((t) => t.pick).flatMap((t) => t.rows.map((row, i) => (
  { id: `row${i}`, band: true, short: `${row[0]} · ${row[1]}`, status: t.columns.map((c, k) => `${c}: ${row[k]}`).join(" · ") })));
