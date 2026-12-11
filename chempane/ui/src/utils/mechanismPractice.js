// Lernmodus im Mechanismus-Panel (11.12.2026): reine Helfer für den Reiter „Practice“.
//
// Die Pfeile stecken als eigene Elemente im Schritt-SVG: mechanism_renderer._arrow_svg schreibt
// je Bogenpfeil ein <path class="arrow"> und direkt dahinter die Spitze (<polygon> für 2 e⁻,
// <line> für 1 e⁻). Das Panel blendet sie per CSS aus (b-graphics.css, data-arrows="covered");
// hier wird nur gezählt, damit Knopf und Frage zu einem Bild ohne Pfeile passen.

/** Zahl der Bogenpfeile in einem Schritt-SVG. */
export function arrowCount(svg) {
  return (String(svg || "").match(/<path\s+class=["']arrow["']/g) || []).length;
}

/** Frage unter dem verdeckten Schritt. */
export function practiceQuestion(arrows) {
  return arrows > 0
    ? "What happens next? Which bond breaks, which forms, and where do the electrons go?"
    : "What does this structure show, and what happens next?";
}

/** Knopf, der den verdeckten Schritt aufdeckt. */
export function practiceRevealLabel(arrows, itemLabel = "Step") {
  return arrows > 0 ? "Show arrows" : `Show ${itemLabel.toLowerCase()}`;
}
