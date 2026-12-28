// Restnummern (wie im PDB-Eintrag) ↔ gezeichnete Reste. Der Server schickt je Segment `r` = Läufe
// [erste Nummer, Anzahl] (protein_view.py). Fehlen sie (Antworten vor W21), ist die Zuordnung nur bei
// einem einzigen lückenlosen Segment sicher — sonst bleibt sie unbekannt, statt still falsch zu sein.
// Gewählt und gemeldet wird nur, was der Zeichner auch zeigt (`drawable`).
import { drawable, effectiveSs } from "./ribbonGeometry.js";

const whole = (text) => (/^-?\d+$/.test(String(text ?? "")) ? Number(text) : null);

/** Nummer je Rest eines Segments, null = unbekannt. */
export function numbersOf(seg, only) {
  const runs = Array.isArray(seg.runs) ? seg.runs : [];
  const out = runs.flatMap(([first, n]) => Array.from({ length: n }, (_, i) => first + i));
  if (out.length) return out.length === seg.ca.length ? out : null;
  const first = whole(seg.chain.first), last = whole(seg.chain.last);
  if (!only || first === null || last === null || last - first + 1 !== seg.ca.length) return null;
  return seg.ca.map((_, i) => first + i);
}

/** Nummern (in Kettenreihenfolge) → [[von, bis], …]. */
export function spans(numbers) {
  const out = [];
  for (const n of numbers) {
    const last = out[out.length - 1];
    if (last && (n === last[1] + 1 || n === last[1])) last[1] = n;
    else out.push([n, n]);
  }
  return out;
}

// Negative Nummern (Tags vor Rest 1) blieben mit einem Strich unlesbar: „-5 to -1“
export function spanText(list, max = Infinity) {
  const one = ([a, b]) => (a === b ? `${a}` : a < 0 || b < 0 ? `${a} to ${b}` : `${a}–${b}`);
  return list.slice(0, max).map(one).join(", ") + (list.length > max ? `, … (${list.length} in total)` : "");
}

/** Ketten, von denen etwas gezeichnet ist. */
export const chainIds = (segs) => [...new Set(segs.filter(drawable).map((s) => s.chain.id))];

/** Gezeigte Bereiche einer Kette, null = Nummern unbekannt. */
export function shownSpans(segs, id) {
  const own = segs.filter((s) => s.chain.id === id && drawable(s));
  return own.some((s) => !s.num) ? null : spans(own.flatMap((s) => s.num));
}

/**
 * Reste einer Kette nach Nummer: { keys: "Kette:label_seq_id" wie in der Farbtabelle, points: Cα,
 * shown: gezeichnete Bereiche, isolated: Zahl der verlangten Reste, die einzeln stehen und kein Band ergeben,
 * missing: Zahl der verlangten Nummern, die in der Struktur fehlen }.
 */
export function select(segs, id, ranges) {
  const keys = new Set(), points = [], found = [], alone = [];
  const inside = (n) => ranges.some(([a, b]) => n >= a && n <= b);
  for (const seg of segs) {
    if (seg.chain.id !== id || !seg.num) continue;
    seg.num.forEach((n, i) => {
      if (!inside(n)) return;
      if (!drawable(seg)) { alone.push(n); return; }
      keys.add(`${id}:${seg.seq0 + i}`);
      points.push(seg.ca[i]);
      found.push(n);
    });
  }
  const merged = [...ranges].sort((p, q) => p[0] - q[0]).reduce((out, [a, b]) => {
    const last = out[out.length - 1];
    if (last && a <= last[1] + 1) last[1] = Math.max(last[1], b);
    else out.push([a, b]);
    return out;
  }, []);
  const asked = merged.reduce((sum, [a, b]) => sum + b - a + 1, 0);
  const drawn = new Set(found);
  const isolated = new Set(alone.filter((n) => !drawn.has(n))).size;
  return { keys, points, shown: spans(found), isolated, missing: asked - drawn.size - isolated };
}

/**
 * Helices und Stränge einer Kette als einzelne Abschnitte, von N nach C gezählt, so wie sie gezeichnet werden
 * (kurze Stücke zählen als Schleife). Schlüssel und Punkte kommen aus der Lage in der Kette, nicht aus der
 * Nummer: Bei Einschubcodes (82, 82A, 82B) tragen mehrere Reste dieselbe Nummer.
 */
export function sections(segs, id) {
  const out = [], seen = { H: 0, E: 0 };
  for (const seg of segs) {
    if (seg.chain.id !== id || !seg.num || !drawable(seg)) continue;
    const ss = effectiveSs(seg.ss.padEnd(seg.ca.length, "C"));
    for (const { 0: run, index } of ss.matchAll(/H+|E+/g)) {
      const kind = run[0], points = seg.ca.slice(index, index + run.length), mid = (points.length - 1) >> 1;
      seen[kind] += 1;
      out.push({
        id: `${id}:${kind}${seen[kind]}`, chain: id, kind, number: seen[kind],
        from: seg.num[index], to: seg.num[index + run.length - 1],
        keys: points.map((_, i) => `${id}:${seg.seq0 + index + i}`), points,
        middle: { number: seg.num[index + mid], point: points[mid] },
      });
    }
  }
  return out;
}

/** Dieselben Abschnitte nur als Nummern: { H: [[von, bis], …], E: […] }. */
export function elements(segs, id) {
  const out = { H: [], E: [] };
  for (const { kind, from, to } of sections(segs, id)) out[kind].push([from, to]);
  return out;
}
