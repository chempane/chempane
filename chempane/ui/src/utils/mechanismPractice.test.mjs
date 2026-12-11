// Lernmodus im Mechanismus-Panel (11.12.2026): wie viele Bogenpfeile ein Schritt trägt und
// welche Frage das Panel vor dem Aufdecken stellt — reine Funktionen.
import assert from "node:assert/strict";
import { test } from "node:test";

import { arrowCount, practiceQuestion, practiceRevealLabel } from "./mechanismPractice.js";

// So schreibt mechanism_renderer._arrow_svg einen Pfeil: path.arrow, die Spitze direkt dahinter.
const ARROW = '<path class="arrow" d="M 1 1 Q 2 2 3 3" fill="none" stroke="#e74c3c" stroke-width="2.8" /><polygon points="3,3 1,2 2,1" fill="#e74c3c" />';

test("arrowCount zählt die Bogenpfeile des Renderers, sonst nichts", () => {
  assert.equal(arrowCount(`<svg><g class='mechanism-overlay'>${ARROW}${ARROW}</g></svg>`), 2);
  assert.equal(arrowCount("<svg><g class='mechanism-overlay'><line stroke-dasharray='6,3'/></g></svg>"), 0);
  assert.equal(arrowCount(""), 0);
  assert.equal(arrowCount(undefined), 0);
});

test("Frage vor dem Aufdecken: mit Pfeilen nach Bindungen und Elektronen, ohne Pfeile nach dem Bild", () => {
  assert.match(practiceQuestion(2), /What happens next\?/);
  assert.match(practiceQuestion(2), /bond breaks/);
  assert.match(practiceQuestion(2), /electrons/);
  assert.doesNotMatch(practiceQuestion(0), /bond breaks/);
  assert.match(practiceQuestion(0), /What does this/);
});

test("Aufdeck-Knopf: „Show arrows“ nur, wo Pfeile sind", () => {
  assert.equal(practiceRevealLabel(1), "Show arrows");
  assert.equal(practiceRevealLabel(0, "Step"), "Show step");
  assert.equal(practiceRevealLabel(0, "View"), "Show view");
});
