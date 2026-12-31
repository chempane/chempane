// Reine Teile des Rechen-Panels (W26): Beschriftung und Satzbausteine aus den Schritten des Servers.

/** Überschrift eines Schritts; ohne eigene die Größe selbst („c“). */
export const label = (s) => s.title || s.symbol || "Result";

/** „pH = 4.46“; steht das Zeichen schon im Ergebnis oder gibt es keins, nur das Ergebnis. */
export const equation = (s) => (s.symbol && s.symbol !== label(s) ? `${s.symbol} = ${s.display}` : s.display || "");

/** Ein Schritt in Worten für Kontext und Frage: Überschrift, Formel, eingesetzte Zahlen, Ergebnis. */
export function quote(s) {
  if (s.status) return s.status;
  const working = [s.formula, s.substituted && `with numbers ${s.substituted}`].filter(Boolean).join(", ");
  return `${label(s)}${working ? ` (${working})` : ""}: ${equation(s)}`;
}

/** Wählbare Tabellenzeilen (IR-Banden) als Elemente mit derselben Kennung wie die Zeile. */
export const bands = (tables) => tables.filter((t) => t.pick).flatMap((t) => t.rows.map((row, i) => (
  { id: `row${i}`, band: true, short: `${row[0]} · ${row[1]}`, status: t.columns.map((c, k) => `${c}: ${row[k]}`).join(" · ") })));
