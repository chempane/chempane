// Elektronenpfeile wählen (W24). Der Server beschreibt jeden Pfeil in <desc id="chempane-arrows">
// (chempane/mechanism_arrows.py), die Lage steht in data-geometry. Beides gehört nicht ins DOM: Im Übungsmodus
// verriete es den verdeckten Schritt. Deshalb liest das Panel aus dem Payload und setzt das SVG ohne Block ein.

const DESC = /<desc id="chempane-arrows">([^<]*)<\/desc>/;
const GEOMETRY = / data-geometry='([^']*)'/;
const NS = "http://www.w3.org/2000/svg";
const LAYER = "mech-pick";
const pair = (p) => Array.isArray(p) && p.length === 2 && p.every(Number.isFinite);

/** Die Pfeile eines Schritts: [{ id, n, from, to, detail, src, ctrl, tip }]. Leer, wenn etwas fehlt oder nicht passt. */
export function parseArrows(svg) {
  try {
    const named = JSON.parse(DESC.exec(svg)[1].replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&"));
    const { arrows } = JSON.parse(GEOMETRY.exec(svg)[1]);
    if (named.v !== 1 || named.arrows.length !== arrows.length) return [];
    const list = named.arrows.map(({ id, from, to, detail }, i) => ({ id, n: i + 1, from, to, detail, src: arrows[i].src, ctrl: arrows[i].ctrl, tip: arrows[i].tip }));
    return list.every((a) => [a.id, a.from, a.to, a.detail].every((t) => typeof t === "string" && t) && [a.src, a.ctrl, a.tip].every(pair)) ? list : [];
  } catch {
    return [];
  }
}

/** Das SVG fürs DOM: nie mit Beschreibung, verdeckt auch ohne die Lage der Pfeile. */
export const shownSvg = (svg, covered = false) => {
  const text = String(svg || "").replace(DESC, "");
  return covered ? text.replace(GEOMETRY, "") : text;
};

const onCurve = ({ src, ctrl, tip }, t) => [0, 1].map((k) => (1 - t) ** 2 * src[k] + 2 * t * (1 - t) * ctrl[k] + t * t * tip[k]);

/** Der nächste Pfeil im Umkreis `reach` (SVG-Einheiten). */
export function arrowAt(arrows, { x, y }, reach) {
  let best = null, least = reach;
  for (const a of arrows) {
    for (let i = 0; i <= 32; i += 1) {
      const [px, py] = onCurve(a, i / 32), d = Math.hypot(px - x, py - y);
      if (d <= least) { least = d; best = a; }
    }
  }
  return best;
}

/** Schein hinter dem gewählten Pfeil, gestrichelt für die Vorschau. Nur in der Anzeige, nie im Export. */
export function markArrows(svgEl, chosen, preview) {
  svgEl?.querySelector(`.${LAYER}`)?.remove();
  const list = [chosen, preview !== chosen && preview].filter(Boolean);
  if (!svgEl || !list.length) return;
  const layer = svgEl.ownerDocument.createElementNS(NS, "g");
  layer.setAttribute("class", LAYER);
  for (const a of list) {
    const path = svgEl.ownerDocument.createElementNS(NS, "path");
    path.setAttribute("d", `M ${a.src.join(" ")} Q ${a.ctrl.join(" ")} ${a.tip.join(" ")}`);
    if (a === chosen) path.setAttribute("data-picked", a.id);
    layer.appendChild(path);
  }
  svgEl.appendChild(layer);
}

export const arrowStatus = (a) => (a ? `Arrow ${a.n} · ${a.from} → ${a.to}` : "");
