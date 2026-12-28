import React, { createContext, useCallback, useContext, useEffect, useId, useMemo, useRef } from "react";
import { buildModelContext } from "./utils/modelContext.js";

// Genau ein Besitzer für app.updateModelContext (U4b). Der Host behält nur das
// letzte Update — senden mehrere Stellen, gewinnt zufällig eine. Deshalb melden
// die Views (je Karte eine Meldung) hier ihren Text, und nur dieser Provider
// sendet: entprellt, nur bei geändertem Text, nur mit Host-Fähigkeit, Fehler still.

/** Kann der Host diese Fähigkeit mit Text? `{}` ohne Modalitäten gilt als ja. */
export function hostCan(app, capability) {
  try {
    const cap = app?.getHostCapabilities?.()?.[capability];
    if (!cap || typeof cap !== "object") return false;
    return Object.keys(cap).length === 0 || Boolean(cap.text);
  } catch {
    return false;
  }
}

/** Nimmt der Host Bilder im Modellkontext? `{}` ohne Modalitäten heißt: nichts ausgeschlossen, also versuchen. */
export function hostTakesPictures(app) {
  try {
    const cap = app?.getHostCapabilities?.()?.updateModelContext;
    return Boolean(cap && typeof cap === "object" && (Object.keys(cap).length === 0 || cap.image));
  } catch {
    return false;
  }
}

// Antwortet der Host nicht, darf das Panel-Werkzeug nicht an seiner 45-s-Grenze scheitern
const PICTURE_WAIT = 10000;

const Ctx = createContext(null);

export function ModelContextProvider({ app, delay = 300, children }) {
  const reports = useRef(new Map()); // id → { text, summary, focus, picture?: { block, note } }
  const lastSent = useRef(null);
  const timer = useRef(null);
  const focusCounter = useRef(0);

  const api = useMemo(() => {
    // Rückgabe: hat der Host genau diesen Stand angenommen?
    const send = async () => {
      clearTimeout(timer.current);
      timer.current = null;
      if (!hostCan(app, "updateModelContext") || typeof app?.updateModelContext !== "function") return false;
      const entries = [...reports.current.values()];
      const picture = entries.find((e) => e.picture)?.picture || null;
      const text = [buildModelContext(entries), picture?.note].filter(Boolean).join("\n");
      const last = lastSent.current;
      if (!text || (last && last.text === text && last.picture === picture)) return false;
      const mine = { text, picture };
      lastSent.current = mine;
      try {
        await app.updateModelContext({ content: [{ type: "text", text }, ...(picture ? [picture.block] : [])] });
        return true;
      } catch {
        if (lastSent.current === mine) lastSent.current = null;
        return false;
      }
    };
    const schedule = () => {
      clearTimeout(timer.current);
      timer.current = setTimeout(send, delay);
    };
    return {
      canContext: hostCan(app, "updateModelContext"),
      // Für Hinweistexte: Knöpfe gibt es nur mit `message`. Der Kontext ist kein Versprechen —
      // Desktop meldet die Fähigkeit, das Modell sah den Text im Handtest U5b (12.11.2026) nicht.
      canAsk: hostCan(app, "message") && typeof app?.sendMessage === "function",
      report(id, entry, interacted) {
        if (!entry) {
          if (reports.current.delete(id)) schedule();
          return;
        }
        const prev = reports.current.get(id);
        const focus = interacted ? ++focusCounter.current : prev?.focus || 0;
        reports.current.set(id, { ...entry, focus });
        schedule();
      },
      remove(id) {
        if (reports.current.delete(id)) schedule();
      },
      // Ein Bild an die Meldung hängen (capture_view). Es gilt für genau diesen Zustand: Die nächste
      // Meldung der View ersetzt es, `dropPicture` nimmt es zurück, sobald der Nutzer selbst dreht.
      async attach(id, block, note) {
        const entry = reports.current.get(id);
        if (!entry || !hostTakesPictures(app)) return false;
        const shown = { ...entry, picture: { block, note } };
        reports.current.set(id, shown);
        let late = 0;
        const taken = await Promise.race([send(), new Promise((r) => { late = setTimeout(r, PICTURE_WAIT, false); })]);
        clearTimeout(late);
        // Während des Wartens gedreht oder umgeschaltet: Dann ist das Bild schon wieder zurückgenommen
        if (reports.current.get(id) !== shown) return false;
        if (!taken) {
          reports.current.set(id, entry);
          schedule();
        }
        return taken;
      },
      dropPicture(id) {
        const entry = reports.current.get(id);
        if (!entry?.picture) return;
        const { picture: _, ...rest } = entry;
        reports.current.set(id, rest);
        schedule();
      },
      // Sofort senden (vor sendMessage): Satz und Auswahl müssen zusammenpassen.
      flush(id) {
        const entry = id && reports.current.get(id);
        if (entry) entry.focus = ++focusCounter.current;
        send();
      },
    };
  }, [app, delay]);

  useEffect(() => () => clearTimeout(timer.current), []);

  return <Ctx.Provider value={api}>{children}</Ctx.Provider>;
}

/**
 * Eine View meldet ihren Zustandstext. `text` = voller Text, `summary` = eine
 * Zeile für den Stapel-Überblick. Rückgabe: `flush` (vor sendMessage aufrufen)
 * ob der Host Kontext annimmt (`canContext`) und ob es Chat-Knöpfe gibt (`canAsk`, für Hinweistexte),
 * dazu `attach(block, note)` → Promise<boolean> und `dropPicture()` für ein Bild der Ansicht.
 */
export function useModelContextReport(text, summary = "") {
  const ctx = useContext(Ctx);
  const id = useId();
  const previous = useRef(null);
  useEffect(() => {
    if (!ctx) return;
    // Erste Meldung = Anfangszustand; jede Änderung danach kam vom Nutzer.
    const interacted = previous.current !== null && previous.current !== text;
    previous.current = text;
    ctx.report(id, text ? { text, summary } : null, interacted);
  }, [ctx, id, text, summary]);
  useEffect(() => () => ctx?.remove(id), [ctx, id]);
  const flush = useCallback(() => ctx?.flush(id), [ctx, id]);
  const attach = useCallback(async (block, note) => Boolean(await ctx?.attach(id, block, note)), [ctx, id]);
  const dropPicture = useCallback(() => ctx?.dropPicture(id), [ctx, id]);
  return { flush, attach, dropPicture, canContext: Boolean(ctx?.canContext), canAsk: Boolean(ctx?.canAsk) };
}
