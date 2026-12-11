import React from "react";
import { Chip } from "./Panel";

// Hybridisierung der Schweratome als zweite Chip-Zeile unter den funktionellen Gruppen;
// MoleculeView klappt sie über den Knopf „Hybridization“ auf (Standard: zu).
// Wie dort: Hover/Fokus ist Vorschau (onHover), ein Klick hält fest (onPin), aria-pressed
// meint die Festlegung. Die Erklärung des gezeigten Etiketts steht darunter — sie trägt
// die Konvention (konjugiertes freies Elektronenpaar, endständige Atome), nicht das Etikett.
export default function HybridizationRow({ groups, hovered, pinned, onHover, onPin }) {
  if (!groups?.length) return null;
  const active = groups.find((g) => g.name === (hovered || pinned));
  return <section className="group-section hybridization-section" aria-label="Hybridization">
    <div className="group-section-row">
      <div className="functional-groups">
        {groups.map((g) => <Chip key={g.name} className="hybridization-chip" color={g.color} count={g.count}
          pressed={pinned === g.name}
          onMouseEnter={() => onHover?.(g.name)} onMouseLeave={() => onHover?.(null)}
          onFocus={() => onHover?.(g.name)} onBlur={() => onHover?.(null)}
          onClick={() => onPin?.(g.name)}>
          <span>{g.name}</span>
        </Chip>)}
      </div>
    </div>
    {active?.note && <p className="hybridization-note" role="status" style={{ "--group-color": active.color }}>
      <strong>{active.name}</strong>{" — "}{active.note}
    </p>}
  </section>;
}
