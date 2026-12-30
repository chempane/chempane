import assert from "node:assert/strict";
import { test } from "node:test";
import { arrowAt, arrowStatus, parseArrows, shownSvg } from "./mechanismArrows.js";
import { mechanismFollowUps } from "./followUps.js";

const block = (arrows, v = 1) => `<desc id="chempane-arrows">${JSON.stringify({ v, arrows })}</desc>`;
const ONE = { id: "arrow1", electrons: 2, from: "lone pair on O⁻", to: "C", detail: "from a lone pair on O⁻ (HO⁻) to C (CH₃, bonded to Br)" };
const TWO = { id: "arrow2", electrons: 2, from: "C–Br bond", to: "Br", detail: "from the C–Br bond (CH₃–Br) to Br (bonded to CH₃)" };
const GEO = [{ src: [0, 0], ctrl: [50, 40], tip: [100, 0] }, { src: [120, 0], ctrl: [140, 30], tip: [160, 0] }];
const svg = (desc = block([ONE, TWO]), geo = GEO) => `<svg viewBox='0 0 200 100'>${desc}<g class='mechanism-overlay' data-geometry='${JSON.stringify({ arrows: geo })}'></g></svg>`;

test("liest Pfeile mit Worten und Lage", () => {
  const [a, b] = parseArrows(svg());
  assert.deepEqual([a.n, a.from, a.to, a.tip], [1, "lone pair on O⁻", "C", [100, 0]]);
  assert.equal(arrowStatus(b), "Arrow 2 · C–Br bond → Br");
});

test("alter Chat, neuere Fassung, falsche Zahl oder kaputter Block: keine Pfeile, kein Fehler", () => {
  for (const s of [undefined, "", svg(""), svg(block([ONE, TWO], 2)), svg(block([ONE])), svg('<desc id="chempane-arrows">{</desc>'),
    svg(block([{ ...ONE, to: 3 }, TWO])), svg(undefined, [GEO[0], { ...GEO[1], tip: null }])]) assert.deepEqual(parseArrows(s), []);
});

test("Fürs DOM ohne Beschreibung, verdeckt auch ohne Lage; sonst bleibt das SVG gleich", () => {
  assert.equal(shownSvg(svg()), svg(""));
  assert.doesNotMatch(shownSvg(svg(), true), /desc|geometry|lone pair/);
  assert.equal(shownSvg("<svg></svg>"), "<svg></svg>");
});

test("Treffer: der nächste Bogen in Reichweite, daneben keiner", () => {
  const arrows = parseArrows(svg());
  assert.equal(arrowAt(arrows, { x: 50, y: 22 }, 8).id, "arrow1");
  assert.equal(arrowAt(arrows, { x: 140, y: 13 }, 8).id, "arrow2");
  assert.equal(arrowAt(arrows, { x: 110, y: 60 }, 8), null);
});

test("Der Satz nennt Schritt, Start und Ziel; verdeckt bleibt es beim Hinweis", () => {
  const data = { name: "SN2 — CH3Br + hydroxide", reaction_type: "sn2", steps: [{ svg: svg(), label: "Backside attack" }, { svg: "", label: "Products" }] };
  const [arrow] = parseArrows(svg());
  const [first] = mechanismFollowUps(data, { mode: "step", step: 0, arrow });
  assert.equal(first.label, "Explain this arrow");
  assert.ok(first.text.includes(ONE.detail) && /view 1 of 2 \(Backside attack\)/.test(first.text), first.text);
  assert.equal(mechanismFollowUps(data, { mode: "practice", step: 0, revealed: [0], arrow })[0].id, "arrow");
  const covered = mechanismFollowUps(data, { mode: "practice", step: 0, revealed: [], arrow });
  assert.deepEqual(covered.map((a) => a.id), ["hint"]);
  assert.doesNotMatch(covered[0].text, /lone pair|Br\)/);
});
