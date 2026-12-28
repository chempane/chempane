// Auswahl-Baustein (W22) im gehosteten Panel, echtes Chromium mit WebGL2, ohne Netz: je Panel Klick → Markierung im
// Bild → Statuszeile → gesendeter Satz, Kontext vor Nachricht, Escape, dazu Bilder hell/dunkel, breit/360 px.
// Einzeln: node src/host/selection.e2e.mjs [Ordner für die Bilder] — sonst am Ende von `npm run test:host`.
import { build } from "esbuild";
import { chromium } from "playwright";
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { MPL_CACHE } from "./testumgebung.mjs";

const here = dirname(fileURLToPath(import.meta.url));
const repo = join(here, "..", "..", "..", "..");
const python = join(repo, ".venv", "bin", "python");
if (!existsSync(python)) throw new Error("venv fehlt — erst `uv sync`");
const alone = process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1];
const shots = (alone && process.argv[2]) || mkdtempSync(join(tmpdir(), "auswahl-"));
mkdirSync(shots, { recursive: true });

const SERVER = `
import asyncio, gzip, json, sys
from pathlib import Path
import requests
from chempane import remote
FIX = Path("tests/__fixtures__/pdb")
def get(url, **kw):
    r = requests.Response(); r.status_code = 404; r._content_consumed = True; r._content = b"{}"
    name = url.split("/")[4].removesuffix(".cif") if url.count("/") > 3 else ""
    if (FIX / (name + ".cif.gz")).exists(): r.status_code, r._content = 200, gzip.decompress((FIX / (name + ".cif.gz")).read_bytes())
    return r
requests.get = requests.post = get
P, M, S, T = "generate_protein_or_antibody", "generate_molecule", "generate_spectrum", "generate_tlc"
host = remote.create_remote_server((P, M, S, T))
IR = [{"position": 2985, "intensity": 0.4, "label": "C-H"}, {"position": 1741, "intensity": 0.95, "label": "C=O"}, {"position": 1240, "intensity": 0.9, "label": "C-O"}]
LANES = [{"name": "Starting material", "spots": [{"rf": 0.3, "label": "SM"}]}, {"name": "Reaction", "spots": [{"rf": 0.3, "label": "SM", "intensity": 0.4}, {"rf": 0.65, "label": "Product"}]}]
CASES = {
  "lysozyme": (P, {"name": "lysozyme"}), "trastuzumab": (P, {"name": "trastuzumab"}), "igg": (P, {"name": "antibody"}),
  "ir": (S, {"spectrum_type": "ir", "title": "Ethyl acetate", "peaks": IR}),
  "nmr": (S, {"spectrum_type": "nmr_1h", "title": "Ethyl acetate", "peaks": [{"position": 4.12, "intensity": 0.6, "label": "OCH2"}, {"position": 2.04, "intensity": 0.9, "label": "CH3CO"}]}),
  "ms": (S, {"spectrum_type": "ms", "title": "Ethyl acetate", "peaks": [{"position": 43, "intensity": 1.0}, {"position": 88, "intensity": 0.1}]}),
  "tlc": (T, {"title": "Esterification", "solvent": "hexane/EtOAc 3:1", "lanes": LANES}),
  "tlc1": (T, {"title": "One spot", "lanes": [{"name": "Product", "spots": [{"rf": 0.5}]}]}),
  "alanine": (M, {"name_or_smiles": "CC(N)C(=O)O", "label": "Alanine"}),
  "ethanol": (M, {"name_or_smiles": "CCO", "label": "Ethanol"}),
}
out = {"html": remote.remote_app_ui(), "results": {}}
for key, (tool, args) in CASES.items():
    out["results"][key] = asyncio.run(host.call_tool(tool, args)).model_dump(mode="json", by_alias=True, exclude_none=True)
json.dump(out, sys.stdout)
`;
const { html, results } = JSON.parse(execFileSync(python, ["-c", SERVER], { cwd: repo, maxBuffer: 96e6, env: { ...process.env, ...MPL_CACHE } }));

let red = 0;
const check = (ok, msg) => {
  console.log(ok ? "✔" : "✘ ROT:", msg);
  if (!ok) red++;
};
const CAPS = { serverTools: {}, message: { text: {} }, updateModelContext: { text: {}, image: {} } };
const out = join(mkdtempSync(join(tmpdir(), "auswahl-host-")), "host.js");
await build({ entryPoints: [join(here, "host-entry.js")], bundle: true, format: "iife", outfile: out, logLevel: "error" });
const browser = await chromium.launch();

async function open(key, { width = 860, colorScheme = "light", hostCapabilities = CAPS, prelude, mode } = {}) {
  const page = await browser.newPage({ viewport: { width: width + 20, height: 1300 }, colorScheme, reducedMotion: "reduce" });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.setContent(`<body style="margin:0;background:${colorScheme === "dark" ? "#262624" : "#faf9f5"}"></body>`);
  await page.addScriptTag({ path: out });
  await page.evaluate((a) => window.__startHost(a), { html, toolInput: {}, toolResult: results[key], hostCapabilities, prelude,
    hostContext: { displayMode: mode || "inline", platform: "web", theme: colorScheme, availableDisplayModes: ["inline", "fullscreen"],
      containerDimensions: mode ? { width, height: 700 } : { width, maxHeight: 6000 } } });
  const f = page.frames().at(-1);
  await f.waitForSelector("[data-panel]");
  if (["lysozyme", "trastuzumab", "igg"].includes(key)) await f.waitForSelector("[data-protein-viewer]:not([data-protein-viewer=loading])");
  const p = {
    page, f, errors,
    height: () => f.evaluate(() => Math.ceil(document.documentElement.scrollHeight)),
    async fit() { if (!mode) { const h = await p.height(); await page.evaluate((x) => { document.querySelector("iframe").style.height = `${x}px`; }, h); await page.waitForTimeout(150); } },
    chip: (text) => f.locator("button.select-chip", { hasText: text }).first(),
    status: async () => (await f.locator(".selection-status .selection-text").first().innerText()).trim(),
    ask: async () => {
      await f.locator("[data-testid='continue-row'] button").first().click();
      await page.waitForTimeout(80);
      return page.evaluate(() => window.__bridgeLog.slice(-2));
    },
    log: () => page.evaluate(() => window.__bridgeLog),
    names: async () => (await page.evaluate(() => window.__plotTools())).tools.map((t) => t.name),
    hot: () => f.locator("canvas[data-cartoon]").evaluate(async (el) => {
      const c = document.createElement("canvas"); c.width = el.width; c.height = el.height;
      const g = c.getContext("2d"); g.drawImage(el, 0, 0);
      const d = g.getImageData(0, 0, c.width, c.height).data;
      let n = 0;
      for (let i = 0; i < d.length; i += 4) if (d[i] > 90 && d[i] - d[i + 1] > 70 && d[i + 2] - d[i + 1] > 40) n++;
      return n / (d.length / 4);
    }),
    sideways: () => f.evaluate(() => document.documentElement.scrollWidth - innerWidth),
    async shot(name) { await p.fit(); await page.screenshot({ path: join(shots, `${name}.png`), clip: { x: 0, y: 0, width: width + 20, height: Math.min(1300, (mode ? 700 : await p.height()) + 4) } }); },
    close: () => page.close(),
  };
  await p.fit();
  return p;
}
const both = (log, re) => log.length === 2 && log[0][0] === "context" && log[1][0] === "message" && log.every(([, t]) => re.test(t));

// Dieselben Schritte in vier Ansichten: hell/dunkel × breit/360 px, je ein Bild mit Auswahl
async function pictures(key, name, act) {
  for (const colorScheme of ["light", "dark"]) for (const width of [860, 360]) {
    const p = await open(key, { width, colorScheme });
    await act(p);
    await p.page.waitForTimeout(250);
    check(await p.sideways() <= 0 && p.errors.length === 0, `${name} ${colorScheme} ${width}px: läuft nicht seitlich über, keine Skriptfehler`);
    await p.shot(`${name}-${colorScheme === "light" ? "hell" : "dunkel"}-${width}`);
    await p.close();
  }
}

try {
  check(html.length < 720000, `gehostete Panelseite unter 720 kB (${Math.round(html.length / 1000)} kB)`);

  // --- Protein ---------------------------------------------------------------------------------------
  {
    const p = await open("lysozyme");
    console.log("Höhe Lysozym im Chat 860:", await p.height());
    const tools = await p.names();
    await p.f.getByRole("tab", { name: "Helices" }).click();
    check(await p.hot() < 0.001, "Protein: ohne Auswahl nichts markiert");
    const cold = await p.height();
    await p.chip("α1").click();
    await p.page.waitForTimeout(150);
    const one = await p.hot();
    check(one > 0.002, `Protein: Klick markiert im Bild (${(one * 100).toFixed(2)} %)`);
    check(await p.height() === cold, "Protein: der Klick verschiebt das Panel nicht");
    check(await p.f.locator("[data-highlight-label] text[visibility=visible]").count() === 1, "Protein: Beschriftung im Bild");
    check(/^α-helix 1 · \d+–\d+ · \d+ residues · [\d.]+ Å end to end$/.test(await p.status()), `Protein: Statuszeile „${await p.status()}“`);
    check(both(await p.ask(), /\(α-helix 1\)/), "Protein: Kontext vor Nachricht, beide mit der Auswahl");
    await p.chip("α2").click();
    check(/Å between their middle Cα atoms \(\d+, \d+\)/.test(await p.status()), `Protein: Abstand bei zweien „${await p.status()}“`);
    await p.f.locator("input.selection-note").fill("my pair");
    check(await p.f.locator("[data-highlight-label] text").allTextContents().then((t) => t.join()) === "my pair", "Protein: eigene Beschriftung im Bild");
    await p.f.locator("input.selection-note").press("Escape");
    check(await p.hot() > one, "Escape im Textfeld beendet nur die Eingabe");
    await p.f.locator("body").press("Escape");
    await p.page.waitForTimeout(150);
    check(await p.hot() < 0.001 && /^Pick a/.test(await p.status()), "Protein: Escape hebt auf, im Bild und in der Zeile");
    check(JSON.stringify(await p.names()) === JSON.stringify(tools) && tools.length === 5, "Protein: dieselben fünf Werkzeuge wie vorher");
    check(p.errors.length === 0, `Protein: keine Skriptfehler (${p.errors.join(" | ") || "keine"})`);
    await p.close();
  }
  for (const key of ["trastuzumab", "igg"]) {
    const p = await open(key);
    console.log(`Höhe ${key} im Chat 860:`, await p.height());
    // Der allgemeine Antikörper öffnet auf dem Schema
    if (await p.f.getByRole("tab", { name: "Structure" }).count()) await p.f.getByRole("tab", { name: "Structure" }).click();
    const stage = () => p.f.locator("[data-protein-viewer]").evaluate((e) => Math.round(e.getBoundingClientRect().height));
    const before = await stage();
    await p.page.waitForTimeout(300);
    const chains = await p.f.getByRole("tablist", { name: "Chain" }).getByRole("tab").allInnerTexts();
    // Jede Kette: Die Nummern auf den Knöpfen gibt es in der Struktur, und jeder Knopf markiert etwas
    let bad = 0, all = 0;
    for (const id of chains) {
      await p.f.getByRole("tablist", { name: "Chain" }).getByRole("tab", { name: id, exact: true }).click();
      const more = p.f.getByRole("button", { name: /^Show all/ });
      if (await more.count()) await more.click();
      const chain = results[key].structuredContent.protein.chains.find((c) => c.id === id);
      const numbers = new Set(chain.segments.flatMap((s) => s.r.flatMap(([a, n]) => Array.from({ length: n }, (_, i) => a + i))));
      for (const t of await p.f.locator("[data-select] .select-detail").allInnerTexts()) {
        all++;
        const [a, b] = t.split("–").map(Number);
        if (!numbers.has(a) || !numbers.has(b ?? a)) bad++;
      }
    }
    check(chains.length >= 2 && all > 10 && bad === 0, `${key}: ${chains.length} Ketten, ${all} Stränge, alle Nummern stehen in der Struktur`);
    await p.chip("All strands").click();
    await p.page.waitForTimeout(200);
    check(await p.hot() > 0.002, `${key}: „All strands“ markiert`);
    await p.shot(`${key}-alle-straenge`);
    const scheme = p.f.getByRole("tab", { name: "Scheme" });
    if (await scheme.count()) {
      await scheme.click();
      await p.page.waitForTimeout(450);
      check(await stage() === before && !(await p.chip("All strands").isVisible()), `${key}: Schema: Bühne springt nicht, Knöpfe unsichtbar`);
      check(!/Selected by/.test((await p.log()).at(-1)[1]), `${key}: hinter dem Schema schweigt die Auswahl im Kontext`);
    }
    check(p.errors.length === 0, `${key}: keine Skriptfehler`);
    await p.close();
  }
  {
    const p = await open("lysozyme", { hostCapabilities: { serverTools: {}, updateModelContext: { text: {} } } });
    await p.chip("β1").click();
    check(await p.f.locator("[data-testid='continue-row']").count() === 0 && await p.hot() > 0.0005, "ohne `message`: kein Frageknopf, Auswahl geht");
    await p.close();
    const none = "HTMLCanvasElement.prototype.getContext = ((o) => function (t, ...r) { return /webgl/.test(t) ? null : o.call(this, t, ...r); })(HTMLCanvasElement.prototype.getContext);";
    const flat = await open("lysozyme", { prelude: none });
    await flat.chip("β1").click();
    check(await flat.f.locator("svg[data-backbone] path[stroke='#c2188f']").count() >= 3 && await flat.f.locator("svg[data-backbone] [data-mark]").count() === 1 && flat.errors.length === 0,
      "ohne WebGL2: Knöpfe da, Markierung und Beschriftung in der Spur");
    await flat.shot("protein-ohne-webgl2");
    await flat.close();
    for (const key of ["lysozyme", "trastuzumab"]) {
    const wide = await open(key, { mode: "fullscreen", width: 1000 });
    const g = await wide.f.evaluate(() => ({ over: document.documentElement.scrollHeight - innerHeight, stage: Math.round(document.querySelector("[data-protein-viewer]").getBoundingClientRect().height) }));
    check(g.over <= 0 && g.stage >= 240, `Seitenpanel 1000×700, ${key}: kein Rollen, Bühne ${g.stage} px (${g.over} px zu hoch)`);
    await wide.shot(`protein-seitenpanel-${key}`);
    await wide.close();
    }
  }
  await pictures("lysozyme", "protein", async (p) => {
    await p.f.getByRole("tab", { name: "Helices" }).click();
    await p.chip("α1").click();
    await p.chip("α2").click();
  });

  // --- Spektrum ----------------------------------------------------------------------------------------
  const curve = async (p, share) => {
    const box = await p.f.locator(".plot-svg").boundingBox();
    await p.page.mouse.click(box.x + box.width * share, box.y + box.height / 2);
    await p.page.waitForTimeout(80);
  };
  for (const [key, unit] of [["ir", "cm⁻¹"], ["nmr", "ppm"]]) {
    const p = await open(key);
    console.log(`Höhe ${key}:`, await p.height());
    await curve(p, 0.6);
    const said = await p.status();
    check(new RegExp(`^[\\d.]+ ${unit} · `).test(said) && await p.f.locator(".plot-readout").count() === 1, `Spektrum ${key}: „${said}“ in Zeile und Bild`);
    await p.f.locator("input.selection-note").fill("my peak");
    check(await p.f.locator(".plot-note-label").innerHTML() === "my peak", `Spektrum ${key}: eigene Beschriftung am Punkt`);
    const log = await p.ask();
    check(both(log, /my peak/) && log.every(([, t]) => t.includes(said)), `Spektrum ${key}: Kontext vor Nachricht, beide mit Wert und Einheit`);
    await p.f.locator("body").press("Escape");
    check(await p.f.locator(".plot-readout").count() === 0, `Spektrum ${key}: Escape löst`);
    await p.close();
  }
  {
    const p = await open("ms");
    check(await p.f.locator(".selection-status").count() === 0 && await p.f.getByRole("button", { name: "Explain this spectrum" }).count() === 1, "Spektrum MS: keine Ablesung, alles wie vorher");
    await p.close();
  }
  await pictures("ir", "spektrum", async (p) => { await curve(p, 0.62); await p.f.locator("input.selection-note").fill("ester C=O"); });

  // --- DC ------------------------------------------------------------------------------------------------
  {
    const p = await open("tlc");
    console.log("Höhe DC:", await p.height());
    await p.chip("0.65").click();
    const ring = p.f.locator("[data-spot]");
    check(await ring.count() === 1, "DC: Ring um den gewählten Fleck, Zuordnung im echten SVG gefunden");
    // Der Ring sitzt auf einem Fleck: Mitte des Rings = Mitte eines gezeichneten Flecks
    const off = await p.f.evaluate(() => {
      const mid = (e) => { const b = e.getBoundingClientRect(); return [b.x + b.width / 2, b.y + b.height / 2]; };
      const [x, y] = mid(document.querySelector("[data-spot]"));
      return Math.min(...[...document.querySelectorAll('g[id^="patch_"] > path[clip-path]')].slice(1).map(mid).map(([a, b]) => Math.hypot(a - x, b - y)));
    });
    check(off < 1, `DC: Ring sitzt auf dem Fleck (${off.toFixed(2)} px daneben)`);
    const spot = await p.f.locator('g[id="patch_5"] path').boundingBox();
    await p.page.mouse.click(spot.x + spot.width / 2, spot.y + spot.height / 2);
    check(await ring.count() === 2 && /^ΔRf 0\.35 · different lanes/.test(await p.status()), `DC: Klick auf den Fleck wählt dazu, „${await p.status()}“`);
    check(both(await p.ask(), /Rf 0\.65 .*Product.*Reaction|Reaction.*Rf 0\.65/), "DC: Kontext vor Nachricht, beide mit Bahn, Rf und Name");
    await p.f.locator("body").press("Escape");
    check(await ring.count() === 0, "DC: Escape löst");
    await p.close();
    const lone = await open("tlc1");
    await lone.chip("0.50").click();
    check(await lone.f.locator("[data-spot]").count() === 1 && await lone.status() === "Product · Rf 0.50", "DC: eine Bahn, ein Fleck");
    await lone.close();
  }
  await pictures("tlc", "dc", async (p) => { await p.chip("0.65").click(); await p.f.locator("button.select-chip", { hasText: "0.30" }).nth(1).click(); });

  // --- Molekül ---------------------------------------------------------------------------------------------
  // Mitte eines Atoms auf dem Schirm, aus dem Payload gerechnet wie im Panel (viewBox „meet“)
  const atomAt = async (p, key, idx) => {
    const a = results[key].structuredContent.atoms[idx];
    const box = await p.f.locator(".structure-drawing svg").boundingBox();
    const vb = await p.f.locator(".structure-drawing svg").evaluate((s) => { const v = s.viewBox.baseVal; return [v.x, v.y, v.width, v.height]; });
    const s = Math.min(box.width / vb[2], box.height / vb[3]);
    return [box.x + (box.width - vb[2] * s) / 2 + (a.x - vb[0]) * s, box.y + (box.height - vb[3] * s) / 2 + (a.y - vb[1]) * s];
  };
  {
    const p = await open("alanine");
    console.log("Höhe Molekül:", await p.height());
    await p.page.mouse.click(...await atomAt(p, "alanine", 0));
    check(await p.status() === "Carbon atom 1 (CH3), bonded to C2", `Molekül: Nachbarn aus der echten Zeichnung „${await p.status()}“`);
    check((await p.f.locator(".atom-labels").textContent()) === "C1", "Molekül: Nummer am Atom");
    check(both(await p.ask(), /carbon atom 1 \(CH3\), bonded to C2 \(CH\)/), "Molekül: Kontext vor Nachricht, beide mit dem Atom");
    await p.page.mouse.click(...await atomAt(p, "alanine", 2));
    const group = await p.f.locator("[data-testid='continue-row'] button").first().innerText();
    await p.page.mouse.click(...await atomAt(p, "alanine", 2));
    check(/amine/.test(group) && /^Nitrogen atom 3 \(NH2\)/.test(await p.status()), `Molekül: erst die Gruppe („${group}“), dann das Atom („${await p.status()}“)`);
    await p.f.locator("[data-testid='stereo-note'] button").click();
    check(both(await p.ask(), /stereocentre at carbon atom 2 \(CH\), bonded to C1 \(CH3\), N3 \(NH2\) and C4 \(C\)/), "Molekül: Stereozentrum mit seinen Nachbarn");
    await p.f.locator("body").press("Escape");
    check(await p.f.locator(".atom-labels").count() === 0, "Molekül: Escape löst");
    await p.f.getByRole("tab", { name: "Study" }).click();
    await p.page.mouse.click(...await atomAt(p, "alanine", 2));
    const dom = await p.f.evaluate(() => document.querySelector("[data-panel]").outerHTML);
    const [, [, asked]] = await p.ask();
    check(/^Nitrogen atom 3/.test(await p.status()) && !/alanine|amine|carboxyl/i.test(dom) && !/alanine|amine|carboxyl/i.test(asked), "Lernmodus: Atom markiert, weder Name noch Gruppe in Panel oder Frage");
    await p.shot("molekuel-lernmodus");
    await p.close();
    const plain = await open("ethanol");
    check(await plain.f.locator("[data-testid='stereo-note']").count() === 0, "Molekül ohne Stereozentrum: kein Hinweis");
    await plain.page.mouse.click(...await atomAt(plain, "ethanol", 1));
    if (/alcohol/i.test(await plain.f.locator("[data-testid='continue-row'] button").first().innerText())) await plain.page.mouse.click(...await atomAt(plain, "ethanol", 1));
    check(await plain.status() === "Carbon atom 2 (CH2), bonded to C1, O3", `Molekül ohne Stereozentrum: „${await plain.status()}“`);
    await plain.close();
  }
  await pictures("alanine", "molekuel", async (p) => {
    await p.page.mouse.click(...await atomAt(p, "alanine", 0));
    await p.f.locator("input.selection-note").fill("side chain");
    await p.page.mouse.move(2, 2);
  });
} finally {
  await browser.close();
}
console.log(`Bilder: ${shots}`);
if (red) {
  console.log(`\n${red} rote Prüfung(en) in selection.e2e.mjs`);
  process.exitCode = 1;
}
