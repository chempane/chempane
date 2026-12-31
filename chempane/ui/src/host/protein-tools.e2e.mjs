// Panel-Werkzeuge der gehosteten Proteinansicht (W21) in echtem Chromium mit WebGL2: Ein Host auf der
// echten AppBridge fragt die Liste ab und ruft jedes Werkzeug. Läuft ohne Netz: Der gehostete Server baut
// die Antworten aus den Strukturen in tests/__fixtures__/pdb, die Seite ist dist/ in der gehosteten Fassung.
// Einzeln: node src/host/protein-tools.e2e.mjs — sonst am Ende von `npm run test:host`.
import { build } from "esbuild";
import { chromium } from "playwright";
import { execFileSync } from "node:child_process";
import { existsSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { MPL_CACHE } from "./testumgebung.mjs";

const here = dirname(fileURLToPath(import.meta.url));
const repo = join(here, "..", "..", "..", "..");
const python = join(repo, ".venv", "bin", "python");
if (!existsSync(python)) throw new Error("venv fehlt — erst `uv sync`");
const SHA = "0123456789abcdef0123456789abcdef01234567";
const shots = mkdtempSync(join(tmpdir(), "protein-tools-"));

const SERVER = `
import asyncio, gzip, json, sys
from pathlib import Path
import requests
from chempane import protein_structure as ps, remote
FIX = Path("tests/__fixtures__/pdb")
def get(url, **kw):
    r = requests.Response(); r.status_code = 200; r._content_consumed = True
    if "best_structures/" in url: r.status_code, r._content = 404, b"{}"
    else: r._content = gzip.decompress((FIX / (url.split("/")[4].removesuffix(".cif") + ".cif.gz")).read_bytes())
    return r
requests.get = get
tool = "generate_protein_or_antibody"
host = remote.create_remote_server((tool,))
out = {"html": remote.remote_app_ui(), "results": {}}
for name in ("lysozyme", "trastuzumab"):
    result = asyncio.run(host.call_tool(tool, {"name": name}))
    out["results"][name] = result.model_dump(mode="json", by_alias=True, exclude_none=True)
json.dump(out, sys.stdout)
`;
const { html, results } = JSON.parse(execFileSync(python, ["-c", SERVER], {
  cwd: repo, maxBuffer: 64e6, env: { ...process.env, ...MPL_CACHE, CHEMPANE_BUILD_SHA: SHA },
}));

let red = 0;
const check = (ok, msg) => {
  console.log(ok ? "✔" : "✘ ROT:", msg);
  if (!ok) red++;
};
const TOOLS = ["capture_view", "highlight_residues", "zoom_to_residues", "rotate_view", "set_color_mode"];
const said = (r) => (r.content || []).filter((c) => c.type === "text").map((c) => c.text).join("\n");
const CAPS = { serverTools: {}, message: { text: {} }, updateModelContext: { text: {}, image: {} } };

const out = join(shots, "host.js");
await build({ entryPoints: [join(here, "host-entry.js")], bundle: true, format: "iife", outfile: out, logLevel: "error" });
const browser = await chromium.launch();

async function open(toolResult, { hostCapabilities = CAPS, prelude, reducedMotion } = {}) {
  const page = await browser.newPage({ viewport: { width: 900, height: 1000 }, reducedMotion });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.setContent('<body style="margin:0"></body>');
  await page.addScriptTag({ path: out });
  await page.evaluate((a) => window.__startHost(a), { html, toolInput: {}, toolResult, hostCapabilities, prelude,
    hostContext: { displayMode: "inline", platform: "web", containerDimensions: { width: 860, maxHeight: 6000 } } });
  const frame = page.frames().at(-1);
  await frame.waitForSelector("[data-protein-viewer]:not([data-protein-viewer=loading])");
  await page.waitForTimeout(1500); // Einblend-Drehung
  const canvas = frame.locator("canvas[data-cartoon]");
  return {
    page, frame, canvas, errors,
    names: async () => (await page.evaluate(() => window.__plotTools())).tools.map((t) => t.name),
    call: (name, args = {}) => page.evaluate(([n, a]) => window.__callPanelTool(n, a), [name, args]),
    pixels: () => canvas.evaluate((el) => el.toDataURL()),
    // Anteil Bildpunkte in der Farbe der Hervorhebung (#c2188f, beleuchtet) und farbige insgesamt
    colours: (url) => page.evaluate(async (src) => {
      const img = new Image();
      img.src = src;
      await img.decode();
      const c = document.createElement("canvas");
      c.width = img.width; c.height = img.height;
      const g = c.getContext("2d");
      g.drawImage(img, 0, 0);
      const d = g.getImageData(0, 0, c.width, c.height).data;
      let hot = 0, strong = 0;
      for (let i = 0; i < d.length; i += 4) {
        const [r, gr, b] = [d[i], d[i + 1], d[i + 2]];
        if (r > 100 && r - gr > 70 && b - gr > 40) hot++;
        if (Math.max(r, gr, b) - Math.min(r, gr, b) > 90) strong++;
      }
      return { hot: hot / (d.length / 4), strong: strong / (d.length / 4), width: img.width, height: img.height };
    }, url),
    contexts: () => page.evaluate(() => window.__modelContexts),
    settle: () => page.waitForTimeout(450),
  };
}

try {
  check(html.length < 715000, `gehostete Panelseite unter 715 kB (${Math.round(html.length / 1000)} kB)`);

  // --- Alle Werkzeuge an einer Kette --------------------------------------------------------
  const p = await open(results.lysozyme);
  check(JSON.stringify(await p.names()) === JSON.stringify(TOOLS), "Host findet die fünf Werkzeuge");
  const start = await p.pixels();

  const seen = await p.call("capture_view");
  await p.settle();
  let last = (await p.contexts()).at(-1);
  const image = last.content.find((c) => c.type === "image");
  check(!seen.isError && seen.content.length === 1 && said(seen).includes(SHA), `capture_view: Text mit Stand („${said(seen).slice(0, 60)}…“)`);
  const view = image && await p.colours(`data:${image.mimeType};base64,${image.data}`);
  check(view?.width === 1024 && view.strong > 0.03, `capture_view: Bild im Panel-Zustand, ${view?.width} × ${view?.height}, ${Math.round(view.strong * 100)} % farbig, ${Math.round(image.data.length / 1000)} kB`);
  check((await p.contexts()).filter((c) => c.content.length > 1).length === 1, "genau ein Bild gesendet");
  check(await p.pixels() === start, "die Aufnahme verändert die Ansicht nicht");

  const marked = await p.call("highlight_residues", { chain: "A", ranges: [{ from: 25, to: 36 }], label: "helix B" });
  await p.settle();
  const hot = await p.colours(await p.pixels());
  check(/Highlighted 12 residues/.test(said(marked)) && hot.hot > 0.003 && hot.strong < view.strong, `highlight_residues: ${(hot.hot * 100).toFixed(1)} % hervorgehoben, Rest zurückgenommen`);
  const near = await p.frame.evaluate(() => {
    const label = document.querySelector("[data-highlight-label] text");
    const a = label.getBoundingClientRect(), s = document.querySelector("[data-protein-viewer]").getBoundingClientRect();
    return { visible: label.getAttribute("visibility"), inside: a.left >= s.left && a.right <= s.right && a.top >= s.top && a.bottom <= s.bottom };
  });
  check(near.visible === "visible" && near.inside, "Beschriftung sichtbar und in der Fläche");
  await p.page.screenshot({ path: join(shots, "hervorgehoben.png") });

  const zoomed = await p.call("zoom_to_residues", { chain: "A", ranges: [{ from: 25, to: 36 }] });
  await p.settle();
  const big = await p.colours(await p.pixels());
  check(!zoomed.isError && big.hot > 3 * hot.hot, `zoom_to_residues: Abschnitt füllt ${(big.hot * 100).toFixed(1)} % statt ${(hot.hot * 100).toFixed(1)} %`);
  await p.page.screenshot({ path: join(shots, "herangezoomt.png") });
  const beforeTurn = await p.pixels();
  const turned = await p.call("rotate_view", { axis: "y", degrees: 180 });
  check(/yaw (-)?180°/.test(said(turned)) && await p.pixels() !== beforeTurn, "rotate_view: Rückseite");
  await p.call("highlight_residues", { chain: "A", ranges: [] });
  const coloured = await p.call("set_color_mode", { mode: "rainbow" });
  await p.settle();
  check(/rainbow/.test(said(coloured)) && await p.frame.getByText("N-terminus").isVisible(), "set_color_mode: Regenbogen samt Legende und Reiter");
  await p.call("capture_view");
  await p.settle();
  last = (await p.contexts()).at(-1);
  check(/rainbow N to C, turned yaw -?180°/.test(last.content[0].text), "Zustand im Kontext folgt der Ansicht");

  for (let i = 0; i < 5; i++) {
    await p.frame.getByRole("button", { name: "Previous view" }).click();
    await p.settle();
  }
  check(await p.pixels() === start && await p.frame.getByRole("button", { name: "Previous view" }).count() === 0,
    "fünfmal „Previous view“ führt bildgenau zum Anfang zurück");
  check((await p.contexts()).at(-1).content.length === 1, "das veraltete Bild ist aus dem Kontext verschwunden");

  // --- Der Nutzer hat Vorrang ---------------------------------------------------------------
  const box = await p.canvas.boundingBox();
  await p.page.mouse.move(box.x + 300, box.y + 200);
  await p.page.mouse.down();
  await p.page.mouse.move(box.x + 340, box.y + 210, { steps: 4 });
  await p.settle();
  const held = await p.pixels();
  let answered = false;
  const waiting = p.call("rotate_view", { axis: "x", degrees: 45 }).then((r) => { answered = true; return r; });
  await p.page.waitForTimeout(700);
  check(!answered && await p.pixels() === held, "solange der Zeiger gedrückt ist, bewegt sich nichts");
  await p.page.mouse.up();
  check(/^Rotated/.test(said(await waiting)) && await p.pixels() !== held, "nach dem Loslassen läuft die Drehung");
  await p.frame.getByRole("button", { name: "Previous view" }).click();
  await p.settle();
  check(await p.pixels() === held, "„Previous view“ stellt die Lage des Nutzers wieder her, nicht die Ausgangslage");
  await p.call("capture_view");
  await p.page.mouse.move(box.x + 300, box.y + 200);
  await p.page.mouse.down();
  await p.page.mouse.move(box.x + 330, box.y + 200, { steps: 3 });
  await p.page.mouse.up();
  await p.settle();
  check((await p.contexts()).at(-1).content.length === 1, "dreht der Nutzer nach der Aufnahme, verschwindet das Bild");

  // Trace zeichnet derselbe Zeichner: Hervorheben gilt auch dort
  await p.frame.getByText("Trace", { exact: true }).click();
  await p.call("highlight_residues", { chain: "A", ranges: [{ from: 25, to: 36 }], label: "helix B" });
  await p.settle();
  check((await p.colours(await p.pixels())).hot > 0.0005, "Hervorheben in der Darstellung Trace");
  check(p.errors.length === 0, `keine Skriptfehler (${p.errors.join(" | ") || "keine"})`);

  // --- Zwei Ketten: Nummern des Eintrags -----------------------------------------------------
  const fab = await open(results.trastuzumab);
  const chains = results.trastuzumab.structuredContent.protein.chains;
  for (const c of chains) {
    const numbers = c.segments.flatMap((s) => s.r.flatMap(([a, n]) => Array.from({ length: n }, (_, i) => a + i)));
    const want = numbers.filter((n) => n >= 95 && n <= 110).length;
    const r = await fab.call("highlight_residues", { chain: c.id, ranges: [{ from: 95, to: 110 }], label: c.label });
    check(said(r).startsWith(`Highlighted ${want} residues.`), `Kette ${c.id}: 95–110 sind ${want} Reste`);
  }
  check(/chain "Q"/.test(said(await fab.call("highlight_residues", { chain: "Q", ranges: [{ from: 1, to: 5 }] }))), "unbekannte Kette nennt die vorhandenen");
  await fab.settle();
  await fab.page.screenshot({ path: join(shots, "fab.png") });
  // Umweg über das Schema: die Beschriftung kommt ohne Kamerabewegung wieder, der Kontext folgt dem Reiter
  const spot = () => fab.frame.evaluate(() => {
    const el = document.querySelector("[data-highlight-label] text"), box = el?.getBoundingClientRect();
    return el ? { shown: el.getAttribute("visibility") === "visible" && box.width > 0, x: Math.round(box.x), y: Math.round(box.y) } : { shown: false };
  });
  const labelled = await spot();
  await fab.call("capture_view");
  await fab.frame.getByRole("tab", { name: "Scheme" }).click();
  await fab.settle();
  const behind = (await fab.contexts()).at(-1);
  check(!(await spot()).shown && behind.content.length === 1 && /domain scheme/.test(behind.content[0].text) && !/Shown as/.test(behind.content[0].text),
    "Schema offen: keine Beschriftung, Kontext nennt das Schema ohne altes 3D-Bild");
  await fab.frame.getByRole("tab", { name: "Structure" }).click();
  await fab.settle();
  check(labelled.shown && JSON.stringify(await spot()) === JSON.stringify(labelled), `zurück zur Struktur: Beschriftung an alter Stelle (${JSON.stringify(await spot())})`);

  // --- Host ohne Kontext, reduzierte Bewegung, kein WebGL2, einzelner Rest -------------------
  const bare = await open(results.lysozyme, { hostCapabilities: { serverTools: {} }, reducedMotion: "reduce" });
  const direct = await bare.call("capture_view");
  check(direct.content.map((c) => c.type).join() === "text,image", "Host ohne Modellkontext: das Bild steht im Ergebnis");
  const began = Date.now();
  await bare.call("rotate_view", { axis: "y", degrees: 90 });
  check(Date.now() - began < 300, "bei reduzierter Bewegung springt die Ansicht sofort");

  const none = "HTMLCanvasElement.prototype.getContext = ((o) => function (t, ...r) { return /webgl/.test(t) ? null : o.call(this, t, ...r); })(HTMLCanvasElement.prototype.getContext);";
  const flat = await open(results.lysozyme, { prelude: none });
  check((await flat.names()).length === 0 && await flat.frame.locator("svg[data-backbone] path").count() > 50, "ohne WebGL2: Spur steht, keine Werkzeuge gelistet");
  check(/Nothing changed/.test(said(await flat.call("highlight_residues", { chain: "A", ranges: [{ from: 1, to: 5 }] }))), "ohne WebGL2: ein Aufruf bekommt eine klare Auskunft");

  const lone = structuredClone(results.lysozyme);
  const [only] = lone.structuredContent.protein.chains;
  only.segments = [{ ca: only.segments[0].ca.slice(0, 8), o: only.segments[0].o.slice(0, 4), ss: "C", r: [[1, 1]] }];
  lone.content = [{ type: "text", text: JSON.stringify(lone.structuredContent) }];
  const single = await open(lone);
  check((await single.names()).length === 0 && await single.frame.locator("svg[data-backbone]").count() === 1 && single.errors.length === 0, "einzelner Rest: Spur ohne Werkzeuge und ohne Fehler");
} finally {
  await browser.close();
}
console.log(`Bilder: ${shots}`);
writeFileSync(join(shots, "fertig"), "");
if (red) {
  console.log(`\n${red} rote Prüfung(en) in protein-tools.e2e.mjs`);
  process.exitCode = 1;
}
