// Die Familien von generate_mechanism (server.py, reaction_type) an einer Stelle:
// lesbarer Name für Untertitel und Platzhalter, und welche in einem einzigen
// konzertierten Schritt laufen (dort heißen die Bilder „views“, nicht „steps“).
export const FAMILY_LABEL = {
  sn2: "SN2",
  sn1: "SN1",
  e2: "E2",
  e1: "E1",
  addition_hx: "HX addition",
  fischer_ester: "Fischer esterification",
  ester_hydrolysis_base: "Basic ester hydrolysis",
};

const CONCERTED = { sn2: "substitution", e2: "elimination" };

/** "substitution" | "elimination" für konzertierte Familien, sonst null. */
export function concertedKind(reactionType) {
  return CONCERTED[reactionType] ?? null;
}
