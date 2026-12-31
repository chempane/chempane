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
sys.path.insert(0, ".")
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
TI, SP, PK, DR, CA, EN = ("generate_titration_curve", "generate_species_distribution", "generate_pk_curve", "generate_dose_response",
                          "generate_calibration_curve", "generate_energy_profile")
D3, ME, RX, CM = "generate_3d", "generate_mechanism", "generate_reaction", "compare_molecules"
PH, SO, CO, KI, LA, PS = "calculate_ph", "calculate_solution", "calculate_content", "calculate_pharmacokinetics", "calculate_lab", "predict_spectrum"
host = remote.create_remote_server((P, M, S, T, TI, SP, PK, DR, CA, EN, D3, ME, RX, CM, PH, SO, CO, KI, LA, PS))
STD = {"concentrations": [1, 2, 5, 10, 20], "signals": [0.052, 0.101, 0.255, 0.498, 1.004], "substance": "Caffeine", "x_label": "Concentration [mg/L]"}
SIX = [0.9, 1.6, 2.0, 2.7, 6.2, 10.3]
IR = [{"position": 2985, "intensity": 0.4, "label": "C-H"}, {"position": 1741, "intensity": 0.95, "label": "C=O"}, {"position": 1240, "intensity": 0.9, "label": "C-O"}]
LANES = [{"name": "Starting material", "spots": [{"rf": 0.3, "label": "SM"}]}, {"name": "Reaction", "spots": [{"rf": 0.3, "label": "SM", "intensity": 0.4}, {"rf": 0.65, "label": "Product"}]}]
CASES = {
  "lysozyme": (P, {"name": "lysozyme"}), "trastuzumab": (P, {"name": "trastuzumab"}), "igg": (P, {"name": "antibody"}),
  "ir": (S, {"spectrum_type": "ir", "title": "Ethyl acetate", "peaks": IR}),
  "nmr": (S, {"spectrum_type": "nmr_1h", "title": "Ethyl acetate", "peaks": [{"position": 4.12, "intensity": 0.6, "label": "OCH2"}, {"position": 2.04, "intensity": 0.9, "label": "CH3CO"}]}),
  "ms": (S, {"spectrum_type": "ms", "title": "Ethyl acetate", "peaks": [{"position": 43, "intensity": 1.0}, {"position": 88, "intensity": 0.1}]}),
  "tlc": (T, {"title": "Esterification", "solvent": "hexane/EtOAc 3:1", "lanes": LANES}),
  "tlc1": (T, {"title": "One spot", "lanes": [{"name": "Product", "spots": [{"rf": 0.5}]}]}),
  "titration": (TI, {"substance": "Citric acid", "pka_values": [3.13, 4.76, 6.4], "c_acid": 0.1, "v_acid_ml": 25, "c_titrant": 0.1}),
  "titration6": (TI, {"substance": "EDTA", "pka_values": SIX, "c_acid": 0.01, "v_acid_ml": 20, "c_titrant": 0.1}),
  "species": (SP, {"substance": "Citric acid", "pka_values": [3.13, 4.76, 6.4]}),
  "crowd": (S, {"spectrum_type": "raman", "title": "Twenty bands", "peaks": [{"position": 1500 + 12 * i, "intensity": 1.0} for i in range(20)]}),
  "cd": (S, {"spectrum_type": "cd", "title": "Helix", "peaks": [{"position": 193, "intensity": 1.0, "label": "193"}, {"position": 208, "intensity": -1.0, "label": "208"}, {"position": 222, "intensity": -0.9, "label": "222"}]}),
  "pk": (PK, {"dose_mg": 500, "vd_l": 40, "ke_per_h": 0.15, "ka_per_h": 1.2, "drug": "Drug"}),
  "pkmany": (PK, {"dose_mg": 500, "vd_l": 40, "ke_per_h": 0.15, "ka_per_h": 1.2, "tau_h": 8, "drug": "Drug"}),
  "dose": (DR, {"ec50": 10, "unit": "nM", "antagonist_concentration": 100, "antagonist_kb": 10, "drug": "Agonist"}),
  "calibration": (CA, {**STD, "unknown_signals": [0.35, 0.72]}),
  "residuals": (CA, {**STD, "unknown_signals": [0.35, 1.2], "diagnostics": True}),
  "energy": (EN, {"energies": [0, 85, 30, 60, -40], "title": "Two-step reaction"}),
  "catalysis": (EN, {"energies": [0, 90, -30], "catalyzed_energies": [0, 55, 15, 45, -30], "title": "Catalysis"}),
  "scheme": (EN, {"template": "sn1_e1"}),
  "alanine": (M, {"name_or_smiles": "CC(N)C(=O)O", "label": "Alanine"}),
  "ethanol": (M, {"name_or_smiles": "CCO", "label": "Ethanol"}),
  "water3d": (D3, {"name_or_smiles": "O", "label": "Water"}), "ethene3d": (D3, {"name_or_smiles": "C=C", "label": "Ethene"}),
  "cyclohexane3d": (D3, {"name_or_smiles": "C1CCCCC1", "label": "Cyclohexane"}), "biphenyl3d": (D3, {"name_or_smiles": "c1ccccc1-c1ccccc1", "label": "Biphenyl"}),
  "sn2": (ME, {"reaction_type": "sn2", "substrates": ["CCBr", "[OH-]"], "current_step": 1}),
  "sn1": (ME, {"reaction_type": "sn1", "substrates": ["CC(C)(C)Cl", "O"], "current_step": 2}),
  "e2": (ME, {"reaction_type": "e2", "substrates": ["CC(Br)CC", "CC[O-]"], "current_step": 1}),
  "e1": (ME, {"reaction_type": "e1", "substrates": ["CC(C)(C)Cl", "O"], "current_step": 1}),
  "hx": (ME, {"reaction_type": "addition_hx", "substrates": ["CC=C", "Br"], "current_step": 1}),
  "fischer": (ME, {"reaction_type": "fischer_ester", "substrates": ["CC(=O)O", "CCO"], "current_step": 2}),
  "ester": (ME, {"reaction_type": "ester_hydrolysis_base", "substrates": ["CC(=O)OC", "[OH-]"], "current_step": 1}),
  "combustion": (RX, {"reactants": ["CCC", "O=O"], "products": ["O=C=O", "O"], "name": "Combustion of propane"}),
  "combustion5": (RX, {"reactants": ["CCC", "O=O"], "products": ["O=C=O", "O"], "name": "Combustion of propane", "coefficients": [1, 5, 3, 4]}),
  "aspirin": (CM, {"structures": ["OC(=O)c1ccccc1O", "CC(=O)Oc1ccccc1C(=O)O"], "labels": ["salicylic acid", "aspirin"]}),
  "steroids": (CM, {"structures": ["C[C@]12CCC(=O)C=C1CC[C@@H]1[C@@H]2CC[C@]2(C)[C@@H](O)CC[C@@H]12", "C[C@]12CC[C@H]3[C@@H](CCc4cc(O)ccc34)[C@@H]1CC[C@@H]2O"], "labels": ["testosterone", "estradiol"]}),
  "xylene": (CM, {"structures": ["Cc1ccccc1C", "Cc1ccc(C)cc1"], "labels": ["o-xylene", "p-xylene"]}),
  "codeine": (CM, {"structures": ["CN1CC[C@]23c4c5ccc(O)c4O[C@H]2[C@@H](O)C=C[C@H]3[C@H]1C5", "CN1CC[C@]23c4c5ccc(OC)c4O[C@H]2[C@@H](O)C=C[C@H]3[C@H]1C5"], "labels": ["morphine", "codeine"]}),
  "alanines": (CM, {"structures": ["C[C@H](N)C(=O)O", "C[C@@H](N)C(=O)O"], "labels": ["L-alanine", "D-alanine"]}),
  "buffer": (PH, {"topic": "buffer", "acid_concentration": 0.1, "base_concentration": 0.05, "pka": 4.76}),
  "bufferout": (PH, {"topic": "buffer", "acid_concentration": 0.001, "base_concentration": 0.05, "pka": 4.76}),
  "dilution": (SO, {"topic": "dilution", "stock_concentration": 1, "final_concentration": 0.1, "final_volume_ml": 250}),
  "cross": (SO, {"topic": "mixing", "high": 96, "low": 0, "target": 70, "total": 1000}),
  "hostile": (SO, {"topic": "weigh_in", "substance": "<img src=x onerror=alert(1)>" + "W" * 60, "molar_mass_g": 40, "concentration": 0.1, "volume_ml": 250}),
  "content": (CO, {"method": "titration", "weights_mg": [250.1, 251.3, 249.8, 250.6, 250.2, 250.9], "measurements": [13.80, 13.86, 13.78, 13.82, 13.81, 14.90], "factor_mg_per_ml": 18.02, "blank_ml": 0.05}),
  "css": (KI, {"topic": "steady_state", "dose_mg": 500, "tau_h": 8, "vd_l": 40, "ke_per_h": 0.15, "ka_per_h": 1.2}),
  "budget": (LA, {"analysis": {"method": "uncertainty_budget", "estimate": 10.0, "standard_uncertainties": [0.1] * 100, "sensitivities": [1 + i / 7 for i in range(100)], "coverage_factor": 2.0}}),
  "suitability": (LA, {"analysis": {"method": "system_suitability", "areas": [100.0, 101.0, 99.0], "max_rsd_pct": 0.5, "width_5_min": 0.2, "front_5_min": 0.09,
    "symmetry_limits": [0.8, 1.5], "retention_min": [5.0, 5.2], "half_widths_min": [0.1, 0.1], "min_resolution": 2.0}}),
  "bands": (PS, {"topic": "ir_bands", "structure": "CCOC(C)=O"}), "protons": (PS, {"topic": "nmr_signals", "structure": "CCOC(C)=O"}),
  "same": (CM, {"structures": ["CCO", "CCO"], "labels": ["ethanol", "alcohol"]}),
}
out = {"html": remote.remote_app_ui(), "results": {}}
for key, (tool, args) in CASES.items():
    out["results"][key] = asyncio.run(host.call_tool(tool, args)).model_dump(mode="json", by_alias=True, exclude_none=True)
# Fehlerfall: die Meldung, wie der Server sie über die Leitung gibt
from mcp.server.mcpserver.exceptions import ToolError
try: asyncio.run(host.call_tool(PH, {"topic": "buffer", "pka": 4.76}))
except ToolError as exc: out["results"]["refused"] = {"content": [{"type": "text", "text": str(exc)}], "isError": True}
# Alter Chat: dasselbe Diagramm, wie es vor W23 gespeichert wurde
import copy, re
out["results"]["old"] = copy.deepcopy(out["results"]["titration"])
old = out["results"]["old"]["structuredContent"]
old["svg"] = re.sub(r'<desc id="chempane-points">.*?</desc>', "", old["svg"])
out["results"]["old"]["content"][0]["text"] = json.dumps(old)
# Namen statt SMILES: der Test löst nichts im Netz auf
for key in ("combustion", "combustion5"):
    data = out["results"][key]["structuredContent"]
    for species, name in zip(data["reactants"] + data["products"], ("propane", "oxygen", "carbon dioxide", "water")): species["name"] = name
    out["results"][key]["content"][0]["text"] = json.dumps(data)
# Vergleichswerte aus RDKit, auf genau den Koordinaten, die das Panel bekommt
from tests.test_measure3d_fixture import rdkit_value
PICKS = {"water3d": [[0, 1], [1, 0, 2]], "ethene3d": [[0, 1], [2, 0, 1], [2, 0, 1, 4]],
         "cyclohexane3d": [[0, 3], [0, 1, 2], [0, 1, 2, 3], [1, 2, 3, 4]], "biphenyl3d": [[5, 6], [4, 5, 6], [4, 5, 6, 7]]}
out["rdkit"] = {key: [[ids, rdkit_value(out["results"][key]["structuredContent"]["atoms"], ids)] for ids in picks] for key, picks in PICKS.items()}
json.dump(out, sys.stdout)
`;
const { html, results, rdkit } = JSON.parse(execFileSync(python, ["-c", SERVER], { cwd: repo, maxBuffer: 96e6, env: { ...process.env, ...MPL_CACHE } }));

let red = 0;
const check = (ok, msg) => {
  console.log(ok ? "✔" : "✘ ROT:", msg);
  if (!ok) red++;
};
const CAPS = { serverTools: {}, message: { text: {} }, updateModelContext: { text: {}, image: {} } };
const out = join(mkdtempSync(join(tmpdir(), "auswahl-host-")), "host.js");
await build({ entryPoints: [join(here, "host-entry.js")], bundle: true, format: "iife", outfile: out, logLevel: "error" });
const browser = await chromium.launch();

async function open(key, { width = 860, colorScheme = "light", hostCapabilities = CAPS, prelude, mode, answer, ready = "[data-panel]" } = {}) {
  const page = await browser.newPage({ viewport: { width: width + 20, height: 1300 }, colorScheme, reducedMotion: "reduce" });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.setContent(`<body style="margin:0;background:${colorScheme === "dark" ? "#262624" : "#faf9f5"}"></body>`);
  await page.addScriptTag({ path: out });
  if (answer) await page.exposeFunction("__callTool", () => results[answer]);
  await page.evaluate((a) => window.__startHost(a), { html, toolInput: {}, toolResult: results[key], hostCapabilities, prelude,
    hostContext: { displayMode: mode || "inline", platform: "web", theme: colorScheme, availableDisplayModes: ["inline", "fullscreen"],
      containerDimensions: mode ? { width, height: 700 } : { width, maxHeight: 6000 } } });
  const f = page.frames().at(-1);
  await f.waitForSelector(ready);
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
  check(html.length < 715000, `gehostete Panelseite unter 715 kB (${Math.round(html.length / 1000)} kB)`);

  // TEIL=w22 lässt W24 aus, TEIL=w24, TEIL=w25 und TEIL=w26 laufen allein: für Umgebungen mit kurzer Laufzeit je Aufruf
  const part = (name) => !process.env.TEIL || process.env.TEIL === name;
  if (part("w22")) {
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
  await pictures("ir", "spektrum", async (p) => { await curve(p, 0.62); await p.f.locator("input.selection-note").fill("ester C=O"); });

  // --- Benannte Punkte je Diagrammtyp (W23) --------------------------------------------------------------
  // Abstand der Ringmitte zum gezeichneten Marker, Balkenende oder Kurvenzug, auf dem Schirm in SVG-Einheiten
  const ringOff = (p, id) => p.f.evaluate((want) => {
    const svg = document.querySelector(".plot-svg svg"), m = svg.getScreenCTM();
    const r = svg.querySelector(`[data-point="${want}"]`).getBoundingClientRect();
    const [x, y] = [r.x + r.width / 2, r.y + r.height / 2];
    let best = Infinity;
    const near = (a, b) => { best = Math.min(best, Math.hypot(a - x, b - y) / m.a); };
    for (const u of svg.querySelectorAll('[id="axes_1"] g[clip-path] > use')) { const b = u.getBoundingClientRect(); near(b.x + b.width / 2, b.y + b.height / 2); }
    for (const path of svg.querySelectorAll('[id="axes_1"] path[clip-path]')) {
      if (path.closest('[id^="xtick"], [id^="ytick"]')) continue;
      const n = path.getTotalLength(), steps = Math.min(6000, Math.ceil(n * 2));
      if (!n) continue; // Matplotlib zeichnet zu jedem einzelnen Marker einen leeren Linienzug
      for (let i = 0; i <= steps; i++) { const q = path.getPointAtLength((n * i) / steps); near(q.x * m.a + m.e, q.y * m.d + m.f); }
    }
    return best;
  }, id);
  const tapPoint = async (p, key, id) => {
    const data = JSON.parse(await p.f.evaluate(() => document.querySelector("#chempane-points").textContent));
    const { at } = data.points.find((q) => q.id === id);
    const spot = await p.f.evaluate(([x, y]) => { const m = document.querySelector(".plot-svg svg").getScreenCTM(); return [x * m.a + m.e, y * m.d + m.f]; }, at);
    const frame = await (await p.f.frameElement()).boundingBox();
    await p.page.mouse.click(frame.x + spot[0] + 5, frame.y + spot[1] - 4);
    await p.page.waitForTimeout(80);
  };
  // [Fall, erster Punkt, zweiter Punkt, Zeile zu beiden, Muster in Satz und Kontext]
  const DIAGRAMS = [
    ["titration", "ep1", "ep3", "EP 1 → EP 3 · ΔV 50 mL · ΔpH 5.45", /ΔV 50 mL.*ΔpH 5\.45/s],
    ["species", "pka1", "pka2", "pKa1, pKa2 · ΔpKa 1.63", /ΔpKa 1\.63/],
    ["ir", "peak2", "peak3", "C-O, C=O · Δ 501 cm⁻¹", /C=O \(1741 cm⁻¹\).*Δ 501 cm⁻¹/s],
    ["nmr", "peak1", "peak2", "CH3CO, OCH2 · Δ 2.08 ppm", /Δ 2\.08 ppm/],
    ["cd", "peak1", "peak2", "193, 208 · Δ 15 nm", /Δ 15 nm/],
    ["ms", "peak1", "peak2", "m/z 43, m/z 88 · Δm/z 45", /Δm\/z 45/],
    ["dose", "ec50", "ec50-shifted", "EC50, EC50 with antagonist · Dose ratio r = 11", /Dose ratio r = 11/],
    ["calibration", "sample1", "sample2", "Sample 1 → Sample 2 · Δ concentration 7.39 mg/L · Δ signal 0.37", /Δ concentration 7\.39 mg\/L.*Δ signal 0\.37/s],
    ["residuals", "std1", "std5", "Standard 1 → Standard 5 · Δ concentration 19 mg/L · Δ signal 0.952", /residual .*Δ signal 0\.952/s],
    ["energy", "p1", "p2", "Reactants → TS1 · ΔE 85 kJ/mol", /ΔE 85 kJ\/mol/],
    ["catalysis", "p2", "cat2", "TS → Cat. TS1 · ΔE −35 kJ/mol", /ΔE −35 kJ\/mol/],
    ["scheme", "p1", "p2", "R–X → TS1 · schematic, no energy values", /R–X.*TS1/s],
  ];
  const press = (p, id) => p.f.locator(`[data-select="${id}"]`).click();
  const reveal = async (p) => { const more = p.f.getByRole("button", { name: /^Show all/ }); if (await more.count()) await more.click(); await p.fit(); };
  for (const [key, one, two, said, asked] of DIAGRAMS) {
    const p = await open(key);
    console.log(`Höhe ${key}:`, await p.height());
    await reveal(p);
    const cold = await p.height();
    await press(p, one);
    const first = await ringOff(p, one);
    await press(p, two);
    const second = await ringOff(p, two);
    check(Math.max(first, second) < 1, `${key}: Ringe sitzen auf der Zeichnung (${first.toFixed(2)}, ${second.toFixed(2)} Einheiten)`);
    check(await p.height() <= 700, `${key}: Panel im Chat höchstens 700 px (${await p.height()})`);
    check(await p.status() === said, `${key}: „${await p.status()}“`);
    check(await p.height() === cold, `${key}: die Auswahl verschiebt das Panel nicht (${cold} → ${await p.height()})`);
    const log = await p.ask();
    check(both(log, asked), `${key}: Kontext vor Nachricht, beide mit Punkten und Differenz`);
    if (key === "scheme") check(log.every(([, t]) => !/\b(80|45|58|15)\b/.test(t)) && /schematic energy profile.*no energy values/s.test(log[1][1]), "scheme: der Satz sagt schematisch und nennt keinen Vorlagenwert");
    await p.f.locator("body").press("Escape");
    check(await p.f.locator("#chempane-points-layer").count() === 0 && /^Pick a point/.test(await p.status()), `${key}: Escape löst`);
    await tapPoint(p, key, two);
    check(await p.f.locator(`[data-point="${two}"]`).count() === 1 && await p.f.locator(".plot-readout").count() === 0, `${key}: Klick ins Bild nahe am Punkt wählt ihn`);
    if (await p.f.locator(".plot-svg[data-readout]").count()) {
      const tools = await p.names();
      check(tools.join() === "mark_plot_value", `${key}: kein neues Panel-Werkzeug (${tools.join()})`);
      const x = JSON.parse(await p.f.evaluate(() => document.querySelector("#chempane-readout").textContent)).x;
      const middle = x.log ? Math.sqrt(x.lim[0] * x.lim[1]) : (x.lim[0] + x.lim[1]) / 2;
      await p.page.evaluate((v) => window.__markPlot(v), middle);
      await p.page.waitForTimeout(80);
      check(await p.f.locator("[data-point]").count() === 0 && await p.f.locator(".plot-readout").count() === 1, `${key}: mark_plot_value löst den Punkt ab`);
      await press(p, one);
      check(await p.f.locator("[data-point]").count() === 1 && await p.f.locator(".plot-readout").count() === 0, `${key}: der Punkt löst die Ablesung ab`);
    }
    check(p.errors.length === 0, `${key}: keine Skriptfehler (${p.errors.join(" | ") || "keine"})`);
    await p.close();
  }
  {
    const p = await open("pk");
    await press(p, "cmax");
    check(await ringOff(p, "cmax") < 1 && /^Cmax · [\d.]+ mg\/L at [\d.]+ h$/.test(await p.status()), `PK: „${await p.status()}“`);
    await p.close();
    const many = await open("pkmany");
    check(await many.f.locator("[data-select]").count() === 0 && await many.f.locator(".selection-status").count() === 1, "PK mit Mehrfachgabe: keine Knöpfe, Ablesung wie bisher");
    await many.close();
    const old = await open("old");
    check(await old.f.locator("[data-select]").count() === 0 && old.errors.length === 0, "alter Chat ohne Block: keine Knöpfe, kein Fehler");
    await curve(old, 0.5);
    check(/ mL · pH /.test(await old.status()), `alter Chat: Ablesung geht („${await old.status()}“)`);
    await old.close();
    const mute = await open("titration", { hostCapabilities: { serverTools: {}, updateModelContext: { text: {} } } });
    await press(mute, "ep1");
    check(await mute.f.locator("[data-testid='continue-row']").count() === 0 && await mute.f.locator("[data-point]").count() === 1, "Diagramm ohne `message`: kein Frageknopf, Auswahl geht");
    await mute.close();
    for (const [key, n] of [["titration6", 12], ["crowd", 20]]) {
      const all = await open(key);
      check(await all.f.locator("[data-select]").count() === 10, `${key}: zehn Knöpfe, der Rest auf Wunsch`);
      await reveal(all);
      let worst = 0;
      const ids = await all.f.locator("[data-select]").evaluateAll((els) => els.map((e) => e.getAttribute("data-select")));
      for (const id of ids) { await press(all, id); worst = Math.max(worst, await ringOff(all, id)); }
      check(ids.length === n && worst < 1 && /^\d+ points selected · /.test(await all.status()), `${key}: ${ids.length} Punkte, größter Abstand ${worst.toFixed(2)}, „${await all.status()}“`);
      await all.close();
    }
  }
  for (const [key, one, two] of DIAGRAMS) await pictures(key, `w23-${key}`, async (p) => { await reveal(p); await press(p, one); await press(p, two); await p.page.mouse.move(2, 2); });
  await pictures("pk", "w23-pk", async (p) => { await press(p, "cmax"); await p.page.mouse.move(2, 2); });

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
  }
  if (part("w24")) {
  // --- 3D-Molekül (W24) ------------------------------------------------------------------------------------
  const centre = async (loc) => { const b = await loc.boundingBox(); return [b.x + b.width / 2, b.y + b.height / 2]; };
  const ball = (p, i) => p.f.locator(`circle[data-atom="${i}"]`);
  const pressed = (p) => p.f.locator('.select-chip[aria-pressed="true"]').allInnerTexts();
  const drag = async (p, [x, y], dx, dy) => {
    await p.page.mouse.move(x, y); await p.page.mouse.down();
    await p.page.mouse.move(x + dx / 2, y + dy / 2, { steps: 4 }); await p.page.mouse.move(x + dx, y + dy, { steps: 4 });
    await p.page.mouse.up();
  };
  const number = (text) => Number(/(?:distance|angle) (−?[\d.]+)/.exec(text)[1].replace("−", "-"));
  for (const [key, list] of Object.entries(rdkit)) {
    const p = await open(key);
    for (const [ids, expected] of list) {
      const { atoms } = results[key].structuredContent;
      const more = p.f.locator(".select-more[aria-expanded=false]");
      if (await more.count()) await more.click();
      for (const i of ids) await p.f.locator(`[data-select="${i}"]`).click();
      const text = await p.status(), at = await ball(p, ids[0]).getAttribute("cx");
      const wrong = Math.abs(((number(text) - expected + 540) % 360) - 180);
      check(wrong <= (ids.length === 2 ? 0.00501 : 0.0501) && /in this computed conformer/.test(text), `3D ${key}: „${text}“, RDKit ${expected.toFixed(3)}`);
      await drag(p, await centre(p.f.locator(".m3d-stage")), 90, 60);
      check(await p.status() === text && await ball(p, ids[0]).getAttribute("cx") !== at, `3D ${key}: nach dem Drehen derselbe Wert (${ids.map((i) => atoms[i].symbol + (i + 1)).join("–")})`);
      await p.f.locator("body").press("Escape");
    }
    check(p.errors.length === 0, `3D ${key}: keine Skriptfehler`);
    await p.close();
  }
  {
    const p = await open("water3d");
    console.log("Höhe 3D im Chat 860:", await p.height());
    const cold = await p.height();
    for (let i = 0; i < 3; i += 1) for (const [dx, dy] of [[60, 0], [0, -45], [9, 9], [-5, 0]]) {
      await drag(p, await centre(ball(p, i)), dx, dy);
      if ((await pressed(p)).length) check(false, `3D: Ziehen ${dx}/${dy} ab Atom ${i + 1} wählt nie`);
    }
    check((await pressed(p)).length === 0, "3D: zwölfmal vom Atom aus gezogen, nie etwas gewählt");
    await p.f.getByRole("button", { name: "Reset view" }).click();
    await p.page.mouse.click(...await centre(ball(p, 1)));
    await p.page.mouse.click(...await centre(ball(p, 0)));
    check(/^H2–O1 · distance 0\.97 Å in this computed conformer · bonded$/.test(await p.status()), `3D: zwei Klicks ins Bild „${await p.status()}“`);
    check(await p.height() === cold, "3D: Klicks verschieben das Panel nicht");
    check(both(await p.ask(), /0\.97 Å in this computed conformer/), "3D: Kontext vor Nachricht, beide mit dem Wert");
    check(!/measured/i.test(JSON.stringify(await p.log())), "3D: nirgends „measured“");
    await p.f.locator("body").press("Escape");
    await p.f.locator('[data-select="0"]').focus();
    await p.page.keyboard.press("Enter"); await p.page.keyboard.press("Tab"); await p.page.keyboard.press("Space");
    check((await pressed(p)).join() === "O1,H2", "3D: Tastatur mit Tab, Enter und Leertaste");
    await p.close();
  }
  // Schmal stehen drei Atome da, die übrigen hinter „Show all“; Gewähltes bleibt nach „Show fewer“ stehen
  await pictures("cyclohexane3d", "3d-torsion", async (p) => { await p.f.locator(".select-more").click(); for (const i of [0, 1, 2, 3]) await p.f.locator(`[data-select="${i}"]`).click(); await p.f.locator(".select-more").click(); await p.page.mouse.move(2, 2); });
  await pictures("water3d", "3d-winkel", async (p) => { for (const i of [1, 0, 2]) await p.f.locator(`[data-select="${i}"]`).click(); await p.page.mouse.move(2, 2); });

  // --- Mechanismus (W24) -----------------------------------------------------------------------------------
  const named = (svg) => { const m = /<desc id="chempane-arrows">([^<]*)<\/desc>/.exec(svg); return m ? JSON.parse(m[1].replace(/&gt;/g, ">").replace(/&lt;/g, "<").replace(/&amp;/g, "&")).arrows : []; };
  // Mitte des Bogens auf dem Schirm
  const onArrow = (p, n) => p.f.locator(".mech-step-svg path.arrow").nth(n).evaluate((path) => {
    const q = path.getPointAtLength(path.getTotalLength() / 2), m = path.getScreenCTM();
    return [q.x * m.a + m.e, q.y * m.d + m.f];
  });
  const markedArrow = (p) => p.f.locator(".mech-pick path[data-picked]").evaluateAll((l) => l.map((e) => e.getAttribute("data-picked")).join());
  const LEAK = /lone pair| bond →|chempane-arrows|data-geometry|Arrow \d/;
  for (const key of ["sn2", "sn1", "e2", "e1", "hx", "fischer", "ester"]) {
    const p = await open(key);
    const { steps } = results[key].structuredContent;
    const heights = new Set();
    let hits = 0, all = 0;
    await p.f.locator(".mech-dot").first().click();
    for (let i = 0; i < steps.length; i += 1) {
      if (i) await p.f.getByRole("button", { name: "Next" }).click();
      const list = named(steps[i].svg);
      heights.add(await p.height());
      for (const [n, a] of list.entries()) {
        all += 1;
        await p.page.mouse.click(...await onArrow(p, n));
        heights.add(await p.height());
        const log = await p.ask();
        if (await markedArrow(p) === a.id && await p.status() === `Arrow ${n + 1} · ${a.from} → ${a.to}` && log[1][1].includes(a.detail) && log[0][1].includes(a.detail)) hits += 1;
        else console.log("   daneben:", key, i + 1, n + 1, await markedArrow(p), await p.status());
      }
    }
    check(all > 0 && hits === all, `Mechanismus ${key}: ${hits} von ${all} Pfeilen per Klick ins Bild, Zeile, Satz und Kontext mit Start und Ziel`);
    console.log(`   Höhen ${key}:`, [...heights].join(", "));
    // Übungsmodus: Schritt für Schritt verdeckt, dann aufgedeckt
    await p.f.getByRole("tab", { name: "Practice" }).click();
    let quiet = true, same = true;
    for (let i = 0; i < steps.length; i += 1) {
      if (i) await p.f.locator(".mech-next").click();
      const dom = await p.f.evaluate(() => document.body.innerHTML);
      if (LEAK.test(dom.replace(/<script[\s\S]*?<\/script>/g, ""))) quiet = false;
      const before = await p.height();
      await p.f.locator(".mech-practice-reveal").click();
      if (await p.height() !== before) { same = false; console.log("   Sprung:", key, i + 1, before, await p.height()); }
    }
    check(quiet, `Mechanismus ${key}: verdeckt steht nichts davon im DOM`);
    if (!same) console.log(`   Hinweis: Aufdecken ändert die Höhe (${key})`);
    check(p.errors.length === 0, `Mechanismus ${key}: keine Skriptfehler`);
    await p.close();
  }
  {
    const p = await open("e2");
    await p.f.locator(".select-chip").nth(1).focus();
    await p.page.keyboard.press("Enter");
    check(await markedArrow(p) === "arrow2", "Mechanismus: Tastatur wählt");
    await p.f.locator("body").press("Escape");
    check(await markedArrow(p) === "", "Mechanismus: Escape löst");
    await p.close();
  }
  await pictures("e2", "mechanismus", async (p) => { await p.f.locator(".select-chip").nth(1).click(); await p.page.mouse.move(2, 2); });

  // --- Reaktion (W24) --------------------------------------------------------------------------------------
  {
    const p = await open("combustion", { answer: "combustion5" });
    const drawn = () => p.f.locator('[data-species="reactants:1"]').evaluate((el) => (el.previousElementSibling?.hasAttribute("data-coefficient") ? Number(el.previousElementSibling.textContent) : 1));
    const agree = async (n, when) => {
      const [, [, text]] = await p.ask();
      check(await drawn() === n && await p.status() === `oxygen · reactant · coefficient ${n}` && text.includes(`oxygen is a reactant with the coefficient ${n}.`), `Reaktion ${when}: Koeffizient ${n} im Bild, in der Zeile und im Satz`);
    };
    const cold = await p.height();
    await p.f.locator('[data-species="reactants:1"] svg').click();
    check(await p.height() === cold, "Reaktion: der Klick verschiebt das Panel nicht");
    await agree(1, "wie gezeichnet");
    await p.f.getByRole("button", { name: "Apply coefficients" }).click();
    await p.f.getByRole("button", { name: "Undo" }).waitFor();
    await agree(5, "nach Apply coefficients");
    await p.shot("reaktion-angewendet");
    await p.f.getByRole("button", { name: "Undo" }).click();
    await agree(1, "nach Undo");
    await p.f.locator("body").press("Escape");
    check(await p.f.locator("[data-picked]").count() === 0, "Reaktion: Escape löst");
    await p.f.locator('[data-select="products:1"]').focus();
    await p.page.keyboard.press("Enter");
    check(/^water · product/.test(await p.status()) && p.errors.length === 0, "Reaktion: Tastatur wählt, keine Skriptfehler");
    await p.close();
  }
  await pictures("combustion5", "reaktion", async (p) => { await p.f.locator('[data-select="reactants:1"]').click(); await p.page.mouse.move(2, 2); });
  }

  if (part("w25")) {
  // Vergleich: jede Markierung im Bild ist eine Fläche (Atom) oder ein Balken (Bindung) in der Farbe des Servers
  const spotsOf = (p, id) => p.f.evaluate((want) => {
    const svg = document.querySelector(".plot-svg svg"), m = svg.getScreenCTM();
    const q = JSON.parse(document.querySelector("#chempane-points").textContent).points.find((x) => x.id === want);
    const rings = [...document.querySelectorAll(`#chempane-points-layer circle[data-point="${want}"]`)].map((c) => { const b = c.getBoundingClientRect(); return [b.x + b.width / 2, b.y + b.height / 2, b.width]; });
    const spots = [q.at, q.also].filter(Boolean).map(([x, y]) => [x * m.a + m.e, y * m.d + m.f]);
    const middle = svg.getBoundingClientRect(); return { rings, spots, middle: middle.x + middle.width / 2 };
  }, id);
  const COMPARED = [
    ["aspirin", ["diff1"], "salicylic acid", /OH → OCOCH₃/],
    ["codeine", ["diff1"], "morphine", /OH → OCH₃/],
    ["xylene", ["diff1", "diff2"], "o-xylene", /o-xylene \(left\) and p-xylene \(right\)/],
    ["steroids", ["diff1"], "testosterone", /testosterone \(left\) and estradiol \(right\): difference 1 \(marked: 1 atom left, 7 bonds right\)/],
  ];
  for (const [key, ids, left, asked] of COMPARED) {
    const p = await open(key);
    await p.fit();
    const cold = await p.height();
    check(cold <= 700, `${key}: Panel im Chat höchstens 700 px (${cold})`);
    check(await p.status() === "Pick a difference to ask about it", `${key}: Hinweis nennt, was zu tun ist`);
    for (const id of ids) {
      await p.f.locator(`[data-select="${id}"]`).click();
      const { rings, spots, middle } = await spotsOf(p, id);
      check(rings.length === spots.length && rings.every(([x, y], i) => Math.hypot(x - spots[i][0], y - spots[i][1]) < 1), `${key} ${id}: je Zeichnung ein Ring am gemeldeten Ort`);
      check(spots.length < 2 || (spots[0][0] - middle) * (spots[1][0] - middle) < 0, `${key} ${id}: die Ringe liegen in beiden Hälften`);
    }
    console.log(`Zeile ${key}: ${await p.status()}`);
    check(await p.height() === cold, `${key}: die Auswahl verschiebt das Panel nicht (${cold} → ${await p.height()})`);
    const log = await p.ask();
    check(both(log, new RegExp(left)) && asked.test(log[1][1]) && !/Δ/.test(log[1][1]), `${key}: Kontext vor Nachricht, Satz nennt beide und keine Differenz`);
    console.log(`Satz ${key}: ${log[1][1]}`);
    await p.f.locator("body").press("Escape");
    check(await p.f.locator("#chempane-points-layer").count() === 0, `${key}: Escape löst`);
    // Klick ins Bild, links wie rechts
    const { spots } = await spotsOf(p, ids[0]);
    const frame = await (await p.f.frameElement()).boundingBox();
    for (const [x, y] of spots) {
      await p.page.mouse.click(frame.x + x + 4, frame.y + y - 3);
      await p.page.waitForTimeout(80);
      check(await p.f.locator(`[data-select="${ids[0]}"][aria-pressed="true"]`).count() === 1, `${key}: Klick bei ${x < frame.width / 2 ? "links" : "rechts"} wählt ${ids[0]}`);
      await p.f.locator("body").press("Escape");
    }
    await p.f.locator(`[data-select="${ids[0]}"]`).focus();
    await p.page.keyboard.press("Enter");
    check(await p.f.locator(`[data-select="${ids[0]}"][aria-pressed="true"]`).count() === 1 && p.errors.length === 0, `${key}: Tastatur wählt, keine Skriptfehler`);
    await p.close();
  }
  for (const key of ["alanines", "same"]) {
    const p = await open(key);
    check(await p.f.locator("button.select-chip").count() === 0 && await p.f.locator(".selection-status").count() === 0 && p.errors.length === 0, `${key}: kein benannter Unterschied, keine Knöpfe, kein Fehler`);
    await p.close();
  }
  await pictures("aspirin", "vergleich-aspirin", async (p) => { await p.f.locator('[data-select="diff1"]').click(); await p.fit(); await p.page.mouse.move(2, 2); });
  await pictures("steroids", "vergleich-steroide", async (p) => { await p.f.locator('[data-select="diff1"]').click(); await p.fit(); await p.page.mouse.move(2, 2); });
  await pictures("xylene", "vergleich-xylol", async (p) => { for (const id of ["diff1", "diff2"]) await p.f.locator(`[data-select="${id}"]`).click(); await p.fit(); await p.page.mouse.move(2, 2); });
  }
  if (part("w26")) {
  // --- Rechnungen (W26) --------------------------------------------------------------------------------------
  const CALC = ["buffer", "bufferout", "dilution", "cross", "content", "css", "budget", "suitability", "bands", "protons"];
  for (const width of [860, 360]) for (const key of CALC) {
    const p = await open(key, { width }), d = results[key].structuredContent, at = `${key} ${width}px`;
    // Das Panel selbst, nicht die Seite: Ein kurzes Panel füllt den Rahmen nicht, und ein Sprung bliebe unsichtbar
    const tall = () => p.f.locator("[data-panel]").evaluate((el) => Math.ceil(el.getBoundingClientRect().height));
    const cold = await tall();
    console.log(`Höhe ${at}: ${cold}`);
    const picks = p.f.locator("[data-select]");
    const n = await picks.count();
    check(n > 0 && await p.sideways() <= 0, `${at}: ${n} wählbare Einträge, nichts läuft seitlich über`);
    let jump = 0, wrong = 0;
    for (let i = 0; i < Math.min(n, 12); i++) {
      await picks.nth(i).click();
      jump = Math.max(jump, Math.abs(await tall() - cold));
      if (await p.f.locator('[data-select][aria-pressed="true"]').count() !== 1) wrong++;
    }
    check(jump === 0 && wrong === 0, `${at}: jede Wahl trifft genau einen Eintrag und verschiebt das Panel nicht (${jump} px, ${wrong} falsch)`);
    const warn = d.notes?.filter((x) => x.warn) || [];
    const boxes = await p.f.locator(".calc-warnings p").allInnerTexts();
    const first = await picks.last().evaluate((el) => el.getBoundingClientRect().top);
    const top = warn.length ? await p.f.locator(".calc-warnings").evaluate((el) => el.getBoundingClientRect().bottom) : 0;
    check(boxes.length === warn.length && top <= first, `${at}: ${warn.length} Warnung(en) im Kasten vor dem Rechenweg`);
    if (width === 860) {
      const id = await picks.nth(Math.min(n, 12) - 1).getAttribute("data-select");
      const step = d.steps?.find((s) => s.id === id);
      const log = await p.ask();
      const said = step ? step.display : d.tables[0].rows[Number(id.slice(3))][0];
      check(log.length === 2 && log[0][0] === "context" && log[1][0] === "message" && log.every(([, t]) => t.includes(said) && t.includes(d.name)), `${at}: Kontext vor Nachricht, beide nennen Rechnung und Ergebnis „${said}“`);
      console.log(`Satz ${key}: ${log[1][1]}`);
    }
    await p.f.locator("body").press("Escape");
    check(await p.f.locator('[data-select][aria-pressed="true"]').count() === 0 && p.errors.length === 0, `${at}: Escape löst, keine Skriptfehler`);
    await p.close();
  }
  {
    // Tastaturweg: allein mit Tab und Leertaste vom Anfang bis zur Frage
    const p = await open("buffer");
    const now = () => p.f.evaluate(() => [document.activeElement.dataset.select || "", document.activeElement.textContent, getComputedStyle(document.activeElement).outlineStyle + getComputedStyle(document.activeElement).boxShadow]);
    await p.f.locator("[data-select]").first().focus();
    let seen = [], ring = true;
    for (let i = 0; i < 12; i++) {
      const [id, , look] = await now();
      if (id) { seen.push(id); ring &&= look !== "nonenone"; }
      if (seen.length === 2) break;
      await p.page.keyboard.press("Tab");
    }
    await p.page.keyboard.press("Space");
    check(new Set(seen).size === 2 && ring && await p.f.locator(`[data-select="${seen[1]}"][aria-pressed="true"]`).count() === 1, `Tastatur: Tab geht von Schritt zu Schritt (${seen}), sichtbar, Leertaste wählt`);
    let text = "";
    for (let i = 0; i < 12 && text !== "Explain this step"; i++) { await p.page.keyboard.press("Tab"); text = (await now())[1]; }
    await p.page.keyboard.press("Enter"); await p.page.waitForTimeout(80);
    const log = (await p.log()).slice(-2);
    check(text === "Explain this step" && log[1]?.[0] === "message", "Tastatur: Tab erreicht die Frage, Enter schickt sie");
    await p.close();
  }
  for (const width of [860, 360]) {
    const p = await open("hostile", { width });
    check(await p.f.locator("img").count() === 0 && await p.sideways() <= 0 && p.errors.length === 0, `fremder Name ${width}px: bleibt Text und läuft nicht über`);
    await p.close();
  }
  {
    const p = await open("refused", { ready: "body *" });
    await p.page.waitForTimeout(400);
    const shown = (await p.f.locator("body").innerText()).replace(/\s+/g, " "), said = results.refused.content[0].text.replace(/^Error executing tool \w+: /, "").replace(/\s+/g, " ").trim();
    check(shown.includes(said) && p.errors.length === 0, `Fehlerfall: das Panel zeigt die Meldung „${said.slice(0, 90)}“ statt leer zu bleiben`);
    await p.close();
  }
  {
    // Lange Rechenwege stehen gefaltet da, und der Rest kommt auf Wunsch
    const p = await open("budget"), few = await p.f.locator("[data-select]").count();
    await p.f.locator("button.select-more").click();
    const all = await p.f.locator("[data-select]").count();
    check(few <= 10 && all === results.budget.structuredContent.steps.length, `Budget mit 100 Beiträgen: erst ${few} Einträge, dann alle ${all}`);
    await p.close();
  }
  const last = (d) => async (p) => { await p.f.locator("[data-select]").nth(d).click(); await p.fit(); await p.page.mouse.move(2, 2); };
  await pictures("buffer", "puffer", last(0));
  await pictures("bufferout", "puffer-ausserhalb", last(0));
  await pictures("cross", "mischungskreuz", last(0));
  await pictures("content", "gehalt", last(0));
  await pictures("css", "css", last(1));
  await pictures("budget", "unsicherheitsbudget", last(0));
  await pictures("bands", "ir-banden", last(1));
  }
} finally {
  await browser.close();
}
console.log(`Bilder: ${shots}`);
if (red) {
  console.log(`\n${red} rote Prüfung(en) in selection.e2e.mjs`);
  process.exitCode = 1;
}
