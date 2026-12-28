import React, { useEffect, useRef, useState } from "react";
import { Button, Chip } from "./Panel";
import { NOTE_MAX } from "../utils/selection.js";

// Der gemeinsame Auswahl-Baustein (W22). Er kennt keine Chemie: Jede Ansicht gibt ihm ihre Elemente und den
// Text der Statuszeile und zeichnet die Markierung selbst ins Bild. Drei Teile, die einzeln gehen, weil die
// Ansichten sie verschieden anordnen (DC: die Knöpfe stehen in der Rf-Zeile, Spektrum: nur die Statuszeile):
//
//   SelectChips      Knöpfe je Element, davor Knöpfe für „alles“ und „nichts“
//   SelectionStatus  was gewählt ist und was daraus folgt, mit „Pin labels“ und „Clear“
//   useEscape        Escape hebt auf, gleich wo im Panel der Fokus steht
//
// Die Frage an Claude steht in „Continue in chat“ (utils/followUps.js), die Auswahl zusätzlich im Kontext.
// Neue Ansichten (Mechanismus-Pfeile, Punkte in Diagrammen) brauchen nur eine Elementliste mit id und label.
//
// Zur Auswahl gehört auf Wunsch eine eigene Beschriftung (`note`): Sie steht im Bild, im Satz und im Kontext.
//
// Umbrechen statt seitlich rollen und lange Listen erst auf Wunsch: Anthropics Vorgaben für Panels im Chat
// (claude.com/docs/connectors/building/mcp-apps/design-guidelines, gelesen 28.12.2026).

export function useEscape(active, clear) {
  const latest = useRef(clear);
  latest.current = clear;
  useEffect(() => {
    if (!active) return undefined;
    // Die Dateiliste im Fuß und die Kurve behandeln ihr Escape selbst (preventDefault oder stopPropagation)
    const onKey = (e) => {
      if (e.key !== "Escape" || e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey) return;
      e.preventDefault();
      latest.current();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [active]);
}

/**
 * items: [{ id, label, detail?, color? }], selected: [id], lead: [{ label, pressed, onClick }].
 * Mehr als `limit` Knöpfe stehen erst nach „Show all“ da; Gewähltes ist immer dabei.
 * `before` steht in derselben umbrechenden Zeile vor den Knöpfen (Protein: Strang/Helix und Kette).
 * Hover und Fokus sind nur Vorschau (onPreview) und ändern die Auswahl nie.
 */
export function SelectChips({ items, selected, onToggle, onPreview, lead = [], limit = 10, color, label, separator = "", before }) {
  const [open, setOpen] = useState(false);
  const fold = items.length > limit + 1;
  const shown = fold && !open ? items.filter((it, i) => i < limit || selected.includes(it.id)) : items;
  return (
    <div className="select-chips" role="group" aria-label={label}>
      {before}
      {lead.map((l) => (
        <Chip key={l.label} className="select-chip is-lead" color={color} pressed={l.pressed} onClick={l.onClick}><span>{l.label}</span></Chip>
      ))}
      {shown.map((it, i) => (
        <React.Fragment key={it.id}>
          {i > 0 && separator && <span className="visually-hidden">{separator}</span>}
          <Chip className="select-chip" color={it.color || color} pressed={selected.includes(it.id)} data-select={it.id}
            onClick={() => onToggle(it.id)}
            onMouseEnter={onPreview && (() => onPreview(it.id))} onMouseLeave={onPreview && (() => onPreview(null))}
            onFocus={onPreview && (() => onPreview(it.id))} onBlur={onPreview && (() => onPreview(null))}>
            <span>{it.label}</span>
            {it.detail && <span className="select-detail">{it.detail}</span>}
          </Chip>
        </React.Fragment>
      ))}
      {fold && <Button className="select-more" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        {open ? "Show fewer" : `Show all ${items.length}`}
      </Button>}
    </div>
  );
}

/**
 * Eine Zeile, die auch ohne Auswahl steht (`hint`), damit ein Klick das Panel nicht verschiebt.
 * note: { value, set } zeigt das Feld für die eigene Beschriftung.
 * pins: { on, toggle } zeigt „Pin labels“; onClear zeigt „Clear“, solange etwas gewählt ist.
 */
export function SelectionStatus({ text, hint, color, note, pins, onClear, className = "" }) {
  return (
    <div className={`selection-status${text ? " is-active" : ""}${className ? ` ${className}` : ""}`} style={color ? { "--group-color": color } : undefined}>
      <span className="selection-text" role="status">
        {text ? <><span className="group-dot" aria-hidden="true" /><span>{text}</span></> : <span className="selection-hint">{hint}</span>}
      </span>
      {text && (note || pins || onClear) && (
        <span className="selection-actions">
          {note && <input type="text" className="selection-note" value={note.value} maxLength={NOTE_MAX} placeholder="Your label"
            aria-label="Your label for the selection" title="Shown in the picture and passed on with your selection"
            onChange={(e) => note.set(e.target.value)}
            onKeyDown={(e) => {
              // Im Feld beenden Enter und Escape nur die Eingabe; die Auswahl bleibt
              if (e.key !== "Enter" && e.key !== "Escape") return;
              e.preventDefault();
              e.stopPropagation();
              e.currentTarget.blur();
            }} />}
          {pins && <Button className="selection-pins" aria-pressed={pins.on} onClick={pins.toggle}
            title={pins.on ? "Label only the last one" : "Label everything selected"}>Pin labels</Button>}
          {onClear && <Button className="selection-clear" onClick={onClear}>Clear</Button>}
        </span>
      )}
    </div>
  );
}
