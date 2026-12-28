// Werkzeuge, mit denen Claude die offene Proteinansicht sieht und steuert (W21). Sie gehören dem Panel,
// nicht dem Server: Der Host fragt sie über tools/list ab und ruft sie über tools/call auf.
//
// Regeln aus der Claude-Doku (claude.com/docs/connectors/building/mcp-apps/app-tools, gelesen 28.12.2026):
// - Name, Titel, Beschreibung und Schema bleiben fest, sonst verfällt „Always allow“. Was sich ändert
//   (Ketten, Nummern, Farbmodi), steht deshalb im Ergebnis, nie in der Beschreibung.
// - Die erste Zeile der Beschreibung muss für sich stehen (bis 200 Zeichen).
// - Was Claude beheben kann, kommt als gewöhnliches Ergebnis; bei isError geht der Text womöglich verloren.
// - Antwort binnen 45 s. Ein Bild im Ergebnis erreicht Claude nur als Text, darum geht es über den
//   Panel-Zustand (ModelContext.attach) und nur ersatzweise ins Ergebnis.
import { AXES, about, angles, times } from "./camera.js";
import { chainIds, select, shownSpans, spanText } from "./residues.js";
import { selectionLine } from "./selection.js";

export const HIGHLIGHT_COLOR = "#c2188f";
export const MODE_NAMES = { ss: "secondary structure", chain: "chain", rainbow: "rainbow N to C", plddt: "confidence" };
const MODE_KEYS = { secondary: "ss", chain: "chain", rainbow: "rainbow", confidence: "plddt" };
export const LABEL_MAX = 40;
const RANGES_MAX = 24;
const PICTURE_EDGE = 1024;
// Wartezeit, wenn der Nutzer das Modell gerade hält; die Tests kürzen sie
export const timing = { hold: 8000, move: 450 };

const RANGES = {
  type: "array",
  maxItems: RANGES_MAX,
  description: "Residue ranges, both ends included, in the numbering of the structure entry.",
  items: {
    type: "object",
    properties: { from: { type: "integer" }, to: { type: "integer" } },
    required: ["from", "to"],
    additionalProperties: false,
  },
};
const CHAIN = { type: "string", description: "Chain ID as shown in the panel, for example A." };
const object = (properties, required = []) => ({ type: "object", properties, required, additionalProperties: false });
const CHANGES = { readOnlyHint: false, destructiveHint: false, openWorldHint: false };

export const VIEW_TOOLS = [
  {
    name: "capture_view",
    title: "Look at the protein view",
    description: "Take a picture of the protein view that is open in this panel, as the user sees it now.\n"
      + "Returns the camera angle, zoom, colours, highlight, structure and chains as text. "
      + "The picture itself is placed in this panel's reported state. Use it before you describe what is visible.",
    inputSchema: object({}),
    annotations: { readOnlyHint: true, destructiveHint: false, openWorldHint: false },
  },
  {
    name: "highlight_residues",
    title: "Highlight residues",
    description: "Highlight residue ranges of one chain in the open protein view, with a label, and fade the rest.\n"
      + "Pass several ranges at once for one feature, such as all strands of a barrel. "
      + "A new highlight replaces the old one; an empty list of ranges removes it. The camera stays where it is.",
    inputSchema: object({
      chain: CHAIN,
      ranges: RANGES,
      label: { type: "string", maxLength: LABEL_MAX, description: "Short label shown next to the section." },
    }, ["chain", "ranges"]),
    annotations: CHANGES,
  },
  {
    name: "zoom_to_residues",
    title: "Zoom to residues",
    description: "Zoom the open protein view to residue ranges of one chain, keeping the current angle.\n"
      + "The section can still be hidden behind other parts; use rotate_view and capture_view to check.",
    inputSchema: object({ chain: CHAIN, ranges: { ...RANGES, minItems: 1 } }, ["chain", "ranges"]),
    annotations: CHANGES,
  },
  {
    name: "rotate_view",
    title: "Rotate the protein",
    description: "Rotate the open protein view around a screen axis by an angle in degrees.\n"
      + "x points right, y up, z towards the viewer. Positive angles move the front to the right (y), "
      + "down (x) or turn the picture counterclockwise (z). y by 180 shows the back.",
    inputSchema: object({
      axis: { type: "string", enum: ["x", "y", "z"] },
      degrees: { type: "number", minimum: -360, maximum: 360 },
    }, ["axis", "degrees"]),
    annotations: CHANGES,
  },
  {
    name: "set_color_mode",
    title: "Change the protein colours",
    description: "Colour the open protein view by secondary structure, chain, rainbow from N to C, or confidence.\n"
      + "Chain needs more than one chain; confidence exists only for predicted models.",
    inputSchema: object({ mode: { type: "string", enum: Object.keys(MODE_KEYS) } }, ["mode"]),
    annotations: CHANGES,
  },
];

const text = (value) => ({ type: "text", text: value });

/** Eingabe, die nichts ändert, aber sagt, was stattdessen geht. */
class Declined extends Error {}
const decline = (reason) => { throw new Declined(`Nothing changed. ${reason}`); };

function readRanges(value, least) {
  if (!Array.isArray(value) || value.length < least || value.length > RANGES_MAX) {
    decline(`Give ${least} to ${RANGES_MAX} ranges, each as {"from": 75, "to": 90}.`);
  }
  return value.map((r) => {
    if (!Number.isInteger(r?.from) || !Number.isInteger(r?.to)) decline("Each range needs whole numbers for from and to.");
    if (r.from > r.to) decline(`The range ${r.from} to ${r.to} runs backwards; from must not be greater than to.`);
    return [r.from, r.to];
  });
}

function pick(segs, chain, ranges) {
  const ids = chainIds(segs);
  if (!ids.includes(chain)) decline(`There is no chain ${JSON.stringify(chain ?? null)} in this view. Chains: ${ids.join(", ")}.`);
  const shown = shownSpans(segs, chain);
  if (!shown) decline(`This result carries no residue numbers for chain ${chain}. Draw the protein again, then retry.`);
  const found = select(segs, chain, ranges);
  if (!found.points.length) decline(`None of these residues are drawn. Chain ${chain} shows ${spanText(shown, 12)}.`);
  const { isolated, missing, ...rest } = found;
  const note = (missing > 0 ? ` ${missing} of the requested numbers are not in the structure; chain ${chain} shows ${spanText(shown, 12)}.` : "")
    + (isolated > 0 ? ` ${isolated} requested residue${isolated === 1 ? " stands" : "s stand"} alone between gaps and ${isolated === 1 ? "is" : "are"} not drawn.` : "");
  return { ...rest, note };
}

/** Eine Zeile über die Ansicht, wie sie jetzt steht. */
export function describeView({ style, mode, highlight, pane }, camera, about_ = {}) {
  const { yaw, pitch, roll } = angles(camera.turn);
  const turned = yaw || pitch || roll ? `turned yaw ${yaw}°, pitch ${pitch}°, roll ${roll}° from the starting view` : "starting angle";
  return [
    `View: ${style === "trace" ? "trace" : "cartoon"}, coloured by ${MODE_NAMES[mode]}, ${turned}, zoom ${camera.zoom.toFixed(1)}×`
      + (!highlight ? ", no highlight"
        : highlight.parts ? `, selected by the user: ${selectionLine(highlight.parts, highlight.note)}`
          : `, highlighted ${highlight.label ? `"${highlight.label}" ` : ""}(chain ${highlight.chain} ${spanText(highlight.shown, 24)})`) + ".",
    pane === "scheme" && "The user has the domain scheme open instead of this 3D view.",
    about_.structure,
    about_.build && `Panel build: ${about_.build}.`,
  ].filter(Boolean).join(" ");
}

/**
 * Ein Werkzeug ausführen. `env` kommt von der Ansicht:
 * segs(), state() → {mode, style, highlight, pane, modes}, engine() → Zeichner oder null,
 * change(patch) merkt sich die Ansicht für „Previous view“ und ändert sie,
 * paint(ctx, scale) beschriftet das Bild, attach(block, note) → Promise<boolean>, facts() → {structure, build}.
 */
export async function runViewTool(env, name, args) {
  const input = args && typeof args === "object" ? args : {};
  try {
    const tool = VIEW_TOOLS.find((t) => t.name === name);
    if (!tool) return { isError: true, content: [text(`Unknown tool: ${name}.`)] };
    if (!env.engine()) decline("The 3D view is not running in this panel, so it cannot be changed or captured.");
    if (name !== "capture_view" && !(await env.engine().idle(timing.hold))) {
      decline("The user is holding the model right now. Try again in a moment.");
    }
    const ctl = env.engine();
    if (!ctl) decline("The 3D view stopped while this was waiting.");
    const segs = env.segs();
    const now = () => describeView(env.state(), ctl.getView(), env.facts());
    const move = (view) => ctl.setView(view, env.still() ? 0 : timing.move);

    if (name === "capture_view") {
      // Läuft noch eine Bewegung (Einblend-Drehung), springt sie ans Ziel: Bild und Winkel gehören zusammen
      await ctl.setView(ctl.getView());
      const shot = ctl.picture(PICTURE_EDGE, env.paint);
      const block = { type: "image", data: shot.url.slice(shot.url.indexOf(",") + 1), mimeType: "image/jpeg" };
      // Bis der Host antwortet, kann der Nutzer weiterdrehen: Der Text beschreibt die Lage auf dem Bild
      const seen = now();
      const attached = await env.attach(block, `Attached picture: ${seen}`);
      const size = `Captured (${shot.width} × ${shot.height} px).`;
      if (attached) return { content: [text(`${size} The picture is now in this panel's reported state; read that state to see it. ${seen}`)] };
      const moved = env.engine() === ctl && now() === seen ? "" : " The view has changed since this picture was taken.";
      return { content: [text(`${size} ${seen}${moved}`), block] };
    }
    if (name === "highlight_residues") {
      const ranges = readRanges(input.ranges, 0);
      if (!ranges.length) {
        if (!env.state().highlight) return { content: [text(`There was no highlight. ${now()}`)] };
        env.change({ highlight: null });
        return { content: [text(`Highlight removed. ${now()}`)] };
      }
      if (input.label != null && typeof input.label !== "string") decline("The label must be text.");
      const label = (input.label || "").replace(/\s+/g, " ").trim();
      if (label.length > LABEL_MAX) decline(`The label has ${label.length} characters; ${LABEL_MAX} fit.`);
      const { note, ...found } = pick(segs, input.chain, ranges);
      env.change({ highlight: { segs, chain: input.chain, label, ...found } });
      return { content: [text(`Highlighted ${found.keys.size} residues.${note} ${now()}`)] };
    }
    if (name === "zoom_to_residues") {
      const found = pick(segs, input.chain, readRanges(input.ranges, 1));
      env.change({});
      await move(ctl.framing(found.points));
      return { content: [text(`Zoomed to chain ${input.chain} ${spanText(found.shown, 24)}.${found.note} ${now()}`)] };
    }
    if (name === "rotate_view") {
      if (!Object.hasOwn(AXES, input.axis)) decline("The axis must be x, y or z.");
      if (!Number.isFinite(input.degrees) || Math.abs(input.degrees) > 360) decline("Give degrees as a number from -360 to 360.");
      env.change({});
      const view = ctl.getView();
      // In Dritteln fahren: der kürzeste Weg zu 270° liefe sonst rückwärts
      const parts = Math.max(1, Math.ceil(Math.abs(input.degrees) / 120));
      const step = about(AXES[input.axis], (input.degrees / parts) * (Math.PI / 180));
      let turn = view.turn;
      for (let i = 0; i < parts; i++) {
        turn = times(step, turn);
        await move({ ...view, turn });
        if (ctl.getView().turn !== turn) break; // der Nutzer hat übernommen
      }
      return { content: [text(`Rotated. ${now()}`)] };
    }
    const mode = Object.hasOwn(MODE_KEYS, input.mode) ? MODE_KEYS[input.mode] : null;
    const { modes } = env.state();
    const offered = Object.keys(MODE_KEYS).filter((k) => modes.includes(MODE_KEYS[k])).join(", ");
    if (!mode || !modes.includes(mode)) decline(`This structure can be coloured by: ${offered}.`);
    if (mode !== env.state().mode) env.change({ mode });
    return { content: [text(`Coloured by ${MODE_NAMES[mode]}. ${now()}`)] };
  } catch (err) {
    if (err instanceof Declined) return { content: [text(err.message)] };
    return { isError: true, content: [text(`The view tool failed: ${err?.message || err}`)] };
  }
}

// --- Angebot an den Host ------------------------------------------------------------------------

// Die App hat je einen Platz für tools/list und tools/call, und den belegt plotReadout.js schon vor dem
// Verbinden. Dieses Paket hängt sich davor und reicht alles Fremde weiter. Eine Host-Fähigkeit dafür gibt
// es nicht (McpUiHostCapabilities, ext-apps 2.0.4): Ein Host, der Panel-Werkzeuge nicht kennt, fragt nie.
const offers = new WeakMap();

function install(app) {
  if (offers.has(app)) return offers.get(app);
  const offer = { run: null, queue: Promise.resolve() };
  offers.set(app, offer);
  const { onlisttools: list, oncalltool: call } = app;
  // Erst leeren, sonst warnt das SDK vor dem Überschreiben
  app.onlisttools = undefined;
  app.oncalltool = undefined;
  app.onlisttools = async (...rest) => {
    const others = (await list?.(...rest)) || { tools: [] };
    return { ...others, tools: [...others.tools, ...(offer.run ? VIEW_TOOLS : [])] };
  };
  app.oncalltool = async (params, ...rest) => {
    if (!VIEW_TOOLS.some((t) => t.name === params?.name)) {
      return call ? call(params, ...rest) : { isError: true, content: [text(`Unknown tool: ${params?.name}.`)] };
    }
    // Nacheinander: zwei Fahrten zugleich zögen an derselben Kamera
    const result = offer.queue.then(() => (offer.run
      ? offer.run(params.name, params.arguments)
      : { content: [text("Nothing changed. No protein in 3D is open in this panel.")] }));
    offer.queue = result.catch(() => {});
    return result;
  };
  return offer;
}

/** Schon ohne laufende 3D-Ansicht antworten: gelistet wird dann nichts, ein Aufruf bekommt trotzdem die passende Auskunft. */
export function prepareViewTools(app) {
  if (app && typeof app.sendToolListChanged === "function") install(app);
}

/** Werkzeuge anbieten, solange die 3D-Ansicht läuft. Rückgabe: zurückziehen. */
export function offerViewTools(app, run) {
  if (!app || typeof app.sendToolListChanged !== "function") return undefined;
  const offer = install(app);
  const notify = () => Promise.resolve().then(() => app.sendToolListChanged()).catch(() => {});
  offer.run = run;
  notify();
  return () => {
    if (offer.run !== run) return;
    offer.run = null;
    notify();
  };
}

// --- Beschriftung -------------------------------------------------------------------------------

export const LABEL_SIZE = 14;

/** Schriftfarbe der Beschriftung: im Dunkeln aufgehellt, sonst läge der Kontrast unter 4,5 : 1. */
export function labelColor(paper) {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(paper.slice(i, i + 2), 16));
  return 0.299 * r + 0.587 * g + 0.114 * b < 128 ? "#ff7ad0" : HIGHLIGHT_COLOR;
}

/** Platz der Beschriftung: mittig über dem Abschnitt, sonst darunter, immer in der Fläche. null = Abschnitt außerhalb. */
export function placeLabel(points, project, w, h, length) {
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  for (const p of points) {
    const [x, y] = project(p);
    x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
  }
  if (!(x1 >= 0 && x0 <= w && y1 >= 0 && y0 <= h)) return null;
  const half = (length * LABEL_SIZE * 0.58) / 2 + 6;
  const x = half * 2 >= w ? w / 2 : Math.min(w - half, Math.max(half, (Math.max(0, x0) + Math.min(w, x1)) / 2));
  const above = y0 - 12, below = y1 + LABEL_SIZE + 10;
  return { x, y: above >= LABEL_SIZE + 4 ? above : below <= h - 6 ? below : LABEL_SIZE + 4 };
}

/**
 * Plätze für mehrere Beschriftungen [{ text, points }]: jede wie bei placeLabel, bei Überlappung zeilenweise
 * nach unten oder oben gerückt. Findet sich kein Platz, bleibt sie weg: lieber keine als eine unlesbare.
 */
export function placeLabels(marks, project, w, h) {
  const taken = [], line = LABEL_SIZE + 4;
  return marks.map(({ text: name, points }) => {
    const at = placeLabel(points, project, w, h, name.length);
    if (!at) return null;
    const half = (name.length * LABEL_SIZE * 0.58) / 2 + 3;
    for (const step of [0, 1, -1, 2, -2]) {
      const y = at.y + step * line;
      if (y < line || y > h - 6) continue;
      if (taken.some((o) => Math.abs(o.x - at.x) < o.half + half && Math.abs(o.y - y) < line)) continue;
      taken.push({ x: at.x, y, half });
      return { x: at.x, y };
    }
    return null;
  });
}
