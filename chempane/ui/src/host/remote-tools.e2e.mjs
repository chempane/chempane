// End-to-End Host-Test für den gehosteten Server MIT Schalter (CHEMPANE_REMOTE_TOOLS):
// startet `python -m chempane.remote` auf einem freien Loopback-Port, ruft jedes Werkzeug der
// Liste einmal über Streamable HTTP und rendert jedes Panel-Ergebnis im echten Panel
// (sandboxed iframe + AppBridge). Dazu zwei Knopfwege: 3D aus der Strukturformel heraus und
// „Apply coefficients“ in der Reaktion. Der Stand ohne Schalter bleibt bei remote.e2e.mjs.
//
// Liste als erstes Argument: alle Werkzeuge hinter dem Schalter, die Ausrollliste
// oder der frühere Stand ohne 3D. Die beiden Teillisten als Kommaliste wie auf dem Host.
import { MPL_CACHE } from "./testumgebung.mjs";
import { Client, StreamableHTTPClientTransport } from "@modelcontextprotocol/client";
import { build } from "esbuild";
import { chromium } from "playwright";
import { spawn } from "node:child_process";
import { createServer } from "node:net";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { mkdtempSync, existsSync, readFileSync, readdirSync } from "node:fs";
import { tmpdir } from "node:os";

const here = dirname(fileURLToPath(import.meta.url));
const repo = join(here, "..", "..", "..", "..");
const pyBin = join(repo, ".venv", "bin", "python");
if (!existsSync(pyBin)) throw new Error("venv fehlt — erst `uv sync`");

const MODE = process.argv[2] || "all";
if (!["all", "live", "ohne-3d"].includes(MODE)) throw new Error(`Unbekannte Liste: ${MODE}`);
const snapshot = join(repo, "tests", "__snapshots__", "remote", `tools-${MODE}.json`);
const EXPECTED = JSON.parse(readFileSync(snapshot, "utf8")).map((t) => t.name);
const WITH_3D = EXPECTED.includes("generate_3d");
const SWITCH = MODE === "all" ? "all" : EXPECTED.join(",");

// Je Werkzeug ein Aufruf; `ready` ist der Selektor, an dem das Panel als gerendert gilt.
const CASES = [
  { name: "generate_molecule", args: { name_or_smiles: "CC(=O)Oc1ccccc1C(=O)O", label: "Aspirin" }, ready: ".structure-canvas svg" },
  { name: "generate_protein_or_antibody", args: { name: "insulin" }, ready: "[data-protein-viewer=ready]" },
  { name: "compare_molecules", args: { structures: ["CCO", "CCN"] }, ready: ".plot-svg svg" },
  { name: "generate_mechanism", args: { reaction_type: "sn2", substrates: ["CCBr", "[OH-]"] }, ready: ".mech-tile-svg svg" },
  { name: "generate_3d", args: { name_or_smiles: "Cn1c(=O)c2c(ncn2C)n(C)c1=O", label: "Caffeine" }, ready: ".m3d-stage svg" },
  { name: "generate_reaction", args: { reactants: ["[H][H]", "O=O"], products: ["O"], name: "SN2" }, ready: ".reaction-panel svg" },
  { name: "generate_energy_profile", args: { template: "sn1_e1", title: "SN1" }, ready: ".plot-panel svg" },
  { name: "generate_titration_curve", args: { substance: "Acetic acid", pka_values: [4.76], c_acid: 0.1, v_acid_ml: 25, c_titrant: 0.1 }, ready: ".plot-panel svg" },
  { name: "generate_species_distribution", args: { substance: "Phosphoric acid", pka_values: [2.15, 7.2, 12.35] }, ready: ".plot-panel svg" },
  { name: "predict_spectrum", args: { topic: "ir_bands", structure: "CC(=O)Oc1ccccc1C(=O)O" }, text: /Expected IR bands/, ready: ".calc-table" },
  { name: "calculate_ph", args: { topic: "weak_acid", concentration: 0.1, pka: 4.76 }, text: /pH = 2\.88/, ready: ".calc-step" },
  { name: "generate_spectrum", args: { spectrum_type: "ir", title: "Aspirin IR", peaks: [{ position: 1750, label: "C=O" }, { position: 2950, width: 300, intensity: 0.5 }] }, ready: ".plot-panel svg" },
  { name: "generate_tlc", args: { title: "Esterification", solvent: "Toluene/EtOAc 8:2", lanes: [{ name: "Acid", spots: [{ rf: 0.3 }] }, { name: "Co-spot", spots: [{ rf: 0.3 }, { rf: 0.65 }] }] }, ready: ".plot-panel svg" },
  { name: "generate_calibration_curve", args: { concentrations: [2, 4, 6, 8], signals: [0.1, 0.2, 0.3, 0.4], unknown_signals: [0.25], substance: "Caffeine" }, ready: ".plot-panel svg" },
  { name: "generate_pk_curve", args: { dose_mg: 500, vd_l: 40, half_life_h: 6, ka_per_h: 1.2, tau_h: 8, drug: "Example" }, ready: ".plot-panel svg" },
  { name: "generate_dose_response", args: { ec50: 10, antagonist_concentration: 100, antagonist_kb: 10, drug: "Agonist" }, ready: ".plot-panel svg" },
  { name: "calculate_solution", args: { topic: "weigh_in", substance: "NaOH", concentration: 0.1, volume_ml: 250 }, text: /Weigh 0\.9999 g of NaOH/, ready: ".calc-step" },
  { name: "calculate_lab", args: { analysis: { method: "area_percent", areas: [30, 70], response_factors: [1, 2] } }, text: /46\.1538/, ready: ".calc-step" },
  { name: "calculate_content", args: { method: "titration", weights_mg: [150.2, 149.8, 151.0], measurements: [8.31, 8.29, 8.36], factor_mg_per_ml: 18.02 }, text: /Outlier check \(Grubbs\)/, ready: ".calc-step" },
  { name: "calculate_pharmacokinetics", args: { topic: "oral", dose_mg: 500, vd_l: 40, half_life_h: 6, ka_per_h: 1.2 }, text: /Cmax = /, ready: ".calc-step" },
];
const activeCases = CASES.filter((c) => MODE === "all" || EXPECTED.includes(c.name));

function freePort() {
  return new Promise((resolve, reject) => {
    const s = createServer();
    s.listen(0, "127.0.0.1", () => {
      const { port } = s.address();
      s.close(() => resolve(port));
    });
    s.on("error", reject);
  });
}

// 60 s: beim allerersten Lauf auf einem Rechner baut matplotlib seinen Schriftcache.
async function waitHealth(url, timeoutMs = 60000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const r = await fetch(url);
      if (r.ok) return await r.json();
    } catch {
      // server still starting
    }
    await new Promise((r) => setTimeout(r, 150));
  }
  throw new Error(`Remote server did not become healthy at ${url}`);
}

const port = await freePort();
const baseUrl = `http://127.0.0.1:${port}`;
const wegwerfHome = mkdtempSync(join(tmpdir(), "chempane-remote-home-"));
const proc = spawn(pyBin, ["-m", "chempane.remote"], {
  cwd: repo,
  env: {
    ...process.env,
    HOME: wegwerfHome,
    ...MPL_CACHE,
    CHEMPANE_REMOTE_HOST: "127.0.0.1",
    CHEMPANE_REMOTE_PORT: String(port),
    CHEMPANE_REMOTE_RATE_LIMIT: "200",
    CHEMPANE_REMOTE_TOOLS: SWITCH,
  },
  stdio: ["ignore", "pipe", "pipe"],
});

let stderr = "";
proc.stderr.on("data", (d) => { stderr += d.toString(); });

const check = (ok, msg) => {
  if (!ok) throw new Error("ROT: " + msg);
  console.log("✔", msg);
};

let browser;
const client = new Client({ name: "remote-tools-e2e", version: "0.0.0" });

try {
  const health = await waitHealth(`${baseUrl}/healthz`);
  check(health.status === "ok", `/healthz ok (${health.version})`);
  check(stderr.includes("tools=" + EXPECTED.join(",")), "Startzeile nennt die aktiven Werkzeuge");

  await client.connect(new StreamableHTTPClientTransport(new URL(`${baseUrl}/mcp`)));
  const { tools } = await client.listTools();
  check(JSON.stringify(tools.map((t) => t.name)) === JSON.stringify(EXPECTED), `Werkzeugliste mit Schalter (${tools.length})`);
  check(tools.every((t) => t.annotations?.readOnlyHint === true && t.annotations?.destructiveHint === false),
    "alle Werkzeuge readOnlyHint=true, destructiveHint=false");

  const resource = await client.readResource({ uri: "ui://chem-app/index.html" });
  const out = join(mkdtempSync(join(tmpdir(), "remote-tools-host-")), "host.js");
  await build({ entryPoints: [join(here, "host-entry.js")], bundle: true, format: "iife", outfile: out, logLevel: "error" });
  browser = await chromium.launch();

  const hostContext = {
    displayMode: "inline",
    availableDisplayModes: ["inline", "fullscreen"],
    platform: "web",
    containerDimensions: { width: 860, maxHeight: 6000 },
  };
  const called = [];
  async function openPanel(args, result) {
    const page = await browser.newPage({ viewport: { width: 900, height: 1000 } });
    await page.setContent('<body style="margin:0"></body>');
    await page.addScriptTag({ path: out });
    await page.exposeFunction("__callTool", (req) => { called.push(req.name); return client.callTool(req); });
    await page.evaluate((a) => window.__startHost(a), {
      html: resource.contents[0].text, toolInput: args, toolResult: result, hostContext,
    });
    return { page, frame: page.frames().at(-1) };
  }

  const frames = {};
  check(JSON.stringify(activeCases.map((c) => c.name).sort()) === JSON.stringify([...EXPECTED].sort()),
    "je gelistetem Werkzeug genau ein Panel- oder Textfall");
  for (const c of activeCases) {
    const result = await client.callTool({ name: c.name, arguments: c.args });
    check(!result.isError, `${c.name}: Aufruf über Streamable HTTP erfolgreich`);
    if (c.text) {
      // W26: der Text wörtlich im ersten Block, die Daten im zweiten und in structuredContent
      const [text, daten] = (result.content || []).map((b) => b.text || "");
      check(c.text.test(text) && text === result.structuredContent?.text, `${c.name}: Textantwort (${text.split("\n")[0]})`);
      for (const [weg, antwort] of [["structuredContent", result], ["nur Textblöcke", { content: result.content, isError: false }]]) {
        const { page, frame } = await openPanel(c.args, antwort);
        await frame.waitForSelector(c.ready);
        check(await frame.locator("[data-panel=calculation]").count() === 1 && !("text" in JSON.parse(daten)), `${c.name}: Panel erscheint (${weg})`);
        await page.close();
      }
      continue;
    }
    const sc = result.structuredContent;
    check(sc?.remote === true && JSON.stringify(sc.remoteTools) === JSON.stringify(EXPECTED),
      `${c.name}: Payload trägt remote=true und die Werkzeugliste`);
    check(Object.keys(sc.files || {}).length === 0 && !sc._deferred, `${c.name}: keine Dateien, nichts zurückgehalten`);
    const { page, frame } = await openPanel(c.args, result);
    await frame.waitForSelector(c.ready);
    check(true, `${c.name}: Panel erscheint (${c.ready})`);
    if (c.name === "compare_molecules") {
      const highlighted = await frame.locator(".plot-svg svg ellipse").evaluateAll((els) =>
        els.map((el) => el.cx.baseVal.value < el.ownerSVGElement.viewBox.baseVal.width / 2 ? "left" : "right"));
      check(highlighted.includes("left") && highlighted.includes("right"), "Vergleich markiert Unterschiede auf beiden Seiten");
      check(await frame.getByRole("button", { name: "Explain the differences" }).isVisible(),
        "Vergleich bietet eine Erklärung der Unterschiede an");
    }
    if (c.name === "generate_mechanism") {
      check(sc.substrates_drawn && await frame.locator(".mech-tile-svg svg").count() === sc.steps.length,
        "SN2 zeichnet die übergebenen Substrate und alle Ansichten");
      await frame.locator(".mech-tile").first().click();
      check(await frame.locator(".mech-step-svg .mechanism-overlay path.arrow").count() === 2,
        "SN2 zeigt nach dem Öffnen der ersten Ansicht beide Elektronenpfeile");
      check(await frame.getByRole("button", { name: "Energy profile" }).isVisible(),
        "SN2 bietet das eingeschaltete Energieprofil an");
    }
    if (c.name === "generate_protein_or_antibody") {
      check(resource.contents[0].text.length < 715000, "Panelseite bleibt klein (Verzeichnis: unter 2 MB)");
      const canvas = frame.locator("canvas[data-cartoon]");
      const picture = () => canvas.evaluate((el) => el.toDataURL());
      // Anteil farbiger Bildpunkte: ein leeres oder einfarbiges Bild fällt durch
      const coloured = await canvas.evaluate((el) => {
        const flat = document.createElement("canvas");
        flat.width = 200; flat.height = 120;
        const ctx = flat.getContext("2d");
        ctx.drawImage(el, 0, 0, 200, 120);
        const d = ctx.getImageData(0, 0, 200, 120).data;
        let n = 0;
        for (let i = 0; i < d.length; i += 4) if (Math.max(d[i], d[i + 1], d[i + 2]) - Math.min(d[i], d[i + 1], d[i + 2]) > 60) n++;
        return n / (d.length / 4);
      });
      check(coloured > 0.05, `Bänder sind gezeichnet (${Math.round(coloured * 100)} % farbig)`);
      await page.waitForTimeout(1500); // Einblend-Drehung
      const rest = await picture();
      const box = await canvas.boundingBox();
      await page.mouse.move(box.x + 300, box.y + 200);
      await page.mouse.down();
      await page.mouse.move(box.x + 420, box.y + 240, { steps: 8 });
      await page.mouse.up();
      await page.waitForTimeout(100);
      const turned = await picture();
      check(turned !== rest, "Ziehen dreht die Bänder");
      await frame.getByRole("button", { name: "Reset" }).click();
      await page.waitForTimeout(100);
      check(await picture() === rest, "Reset führt genau in die Ausgangslage zurück");
      await frame.getByText("Trace", { exact: true }).click();
      await page.waitForTimeout(100);
      const trace = await picture();
      check(trace !== rest, "Trace zeichnet die Röhre");
      await frame.getByText("Cartoon", { exact: true }).click();
      await frame.getByText("Rainbow N→C", { exact: true }).click();
      await page.waitForTimeout(100);
      check(await picture() !== rest && await picture() !== trace, "Farbschema wechselt ohne neues Netz");
    }
    frames[c.name] = frame;
  }

  // Alle Lehrbeispiele zusätzlich über den echten HTTP-Transport prüfen.
  const docs = join(repo, "docs");
  const methods = new Set();
  for (const file of readdirSync(docs).filter(f => /^lab-.*[.]md$/.test(f) && f !== "lab-graphics.md")) {
    for (const [, body] of readFileSync(join(docs, file), "utf8").matchAll(/```json\n([\s\S]*?)\n```/g)) {
      const analysis = JSON.parse(body);
      const result = await client.callTool({ name: "calculate_lab", arguments: { analysis } });
      check(!result.isError && /\d/.test(result.content[0]?.text ?? ""), `HTTP: ${analysis.method}`);
      methods.add(analysis.method);
    }
  }
  check(methods.size > 0, `HTTP: ${methods.size} Labormethoden geprüft`);

  // Messreihe → Originalprobe mit Zahlen im sichtbaren Panel.
  async function showCalibrationValues(frame) {
    const toggle = frame.getByRole("button", { name: /^Key values \(\d+\)$/ });
    check(await toggle.getAttribute("aria-expanded") === "false", "Kalibrierwerte starten eingeklappt");
    await toggle.click();
    check(await toggle.getAttribute("aria-expanded") === "true", "Klick öffnet die Kalibrierwerte");
  }

  const assayArgs = {
    concentrations: [2, 4, 6, 8, 10], signals: [0.102, 0.198, 0.303, 0.401, 0.498],
    assay: { unit: "mg/L", samples: [
      { readings: [0.351, 0.348, 0.352], dilution_factors: [2, 5], stock_ml: 100, sample_mg: 250 },
    ] },
  };
  const assayResult = await client.callTool({ name: "generate_calibration_curve", arguments: assayArgs });
  check(!assayResult.isError, "Gehalt aus Kalibrierung über Streamable HTTP");
  const { frame: assayFrame } = await openPanel(assayArgs, assayResult);
  await assayFrame.waitForSelector(".plot-panel svg");
  await showCalibrationValues(assayFrame);
  for (const value of ["70.0369 mg/L", "7.00369 mg", "2.80147 %"]) {
    check(await assayFrame.getByText(value, { exact: true }).isVisible(), "Kalibrierung zeigt " + value);
  }

  const assayNotes = await assayFrame.locator(".plot-note").allTextContents();
  check(assayNotes[0]?.startsWith("Sample 1 (") && assayNotes[1]?.startsWith("Stock (sample 1)")
    && assayNotes[2]?.startsWith("Mass fraction (sample 1)"), "Rechenweg bleibt in Probenreihenfolge");

  const diagnosticArgs = {
    ...assayArgs, diagnostics: true, y_label: "Absorbance",
    assay: { unit: "mg/L", samples: [{ ...assayArgs.assay.samples[0], reference: 7 }] },
  };
  const diagnosticResult = await client.callTool({ name: "generate_calibration_curve", arguments: diagnosticArgs });
  check(!diagnosticResult.isError, "Kalibrierdiagnostik über Streamable HTTP");
  const { frame: diagnosticFrame } = await openPanel(diagnosticArgs, diagnosticResult);
  await diagnosticFrame.waitForSelector(".plot-panel svg");
  check(await diagnosticFrame.getByText("Residuals", { exact: true }).isVisible(), "Residuen im Diagramm");
  await showCalibrationValues(diagnosticFrame);
  for (const value of ["95% CI", "2.75373", "2.84922", "100.053 %"]) {
    check(await diagnosticFrame.getByText(value).isVisible(), "Kalibrierdiagnostik zeigt " + value);
  }

  for (const [args, expected] of [
    [{ concentrations: [0, 2, 4], signals: [6.5, 10.5, 14.5], blank_signal: 0.5, diagnostics: true,
      standard_addition: { unit: "mg/L", aliquot_ml: 5, final_ml: 25, dilution_factor: 2 } }, "15 mg/L"],
    [{ concentrations: [1, 4, 9], signals: [21, 81, 61], blank_signal: 1,
      assay: { unit: "mg/L", internal_standard: { concentrations: [1, 2, 3], signals: [12, 22, 12], blank: 2 },
        samples: [{ readings: [51, 101], is_readings: [12, 22], is_concentration: 4, dilution_factors: [3] }] } }, "30 mg/L"],
  ]) {
    const result = await client.callTool({ name: "generate_calibration_curve", arguments: args });
    check(!result.isError, "Kalibrierverfahren über HTTP");
    const { frame } = await openPanel(args, result);
    await frame.waitForSelector(".plot-panel svg");
    await showCalibrationValues(frame);
    check(await frame.getByText(expected).first().isVisible(), "Kalibrierverfahren zeigt " + expected);
  }

  // Strukturformel: 3D-Knopf nur mit generate_3d in der Liste, Data-Tab und Anki nie.
  const mol = frames.generate_molecule;
  const ui = await mol.evaluate(() => ({
    tabs: [...document.querySelectorAll('[role="tab"]')].map((e) => e.textContent.trim()),
    axis: [...document.querySelectorAll("[data-view-axis] button")].map((e) => e.textContent.trim()),
    anki: Boolean(document.querySelector(".add-anki")),
    follow: [...document.querySelectorAll("[data-testid='continue-row'] button")].map((e) => e.textContent.trim()),
  }));
  check(ui.axis.includes("3D") === WITH_3D,
    `${WITH_3D ? "3D-Knopf" : "kein 3D-Knopf"} im gehosteten Panel (${ui.axis.join(", ")})`);
  check(JSON.stringify(ui.tabs) === JSON.stringify(["Structure", "Study"]) && !ui.anki, "kein Data-Tab, kein Anki");
  check(ui.follow.some((t) => /IR bands/.test(t))
      && ui.follow.includes("Compare with a related compound") === EXPECTED.includes("compare_molecules"),
    `Folgeknöpfe nur für registrierte Werkzeuge (${ui.follow.join(" | ")})`);

  // Ein Titel allein ist kein Nachweis für passende Substrate. Dagegen
  // darf der Server für Bromethan die Substitution ausdrücklich freigeben.
  check(await frames.generate_reaction.getByRole("button", { name: "Show the mechanism" }).count() === 0,
    "ein Reaktionsname ohne freigegebene Familie bietet keinen Mechanismus an");
  const args = { name_or_smiles: "CCBr", label: "Bromoethane" };
  const bromo = await client.callTool({ name: "generate_molecule", arguments: args });
  check(!bromo.isError && Boolean(bromo.structuredContent?.followUpMechanisms?.includes("sn2"))
    === EXPECTED.includes("generate_mechanism"), "SN2-Freigabe in der Struktur folgt der Werkzeugliste");
  const { frame, page } = await openPanel(args, bromo);
  await frame.waitForSelector(".structure-canvas svg");
  if (EXPECTED.includes("generate_mechanism")) {
    await frame.getByRole("button", { name: "SN2 mechanism" }).click();
    await page.waitForFunction(() => window.__messages.length === 1);
    check(await page.evaluate(() => /SN2 mechanism of Bromoethane with hydroxide/.test(window.__messages[0].content[0].text)),
      "SN2-Knopf nennt Stoff und Partner in der Nachricht an den Testhost");
  } else {
    check(await frame.getByRole("button", { name: /mechanism/i }).count() === 0,
      "kein Mechanismus-Knopf ohne Werkzeug");
  }
  if (!WITH_3D) {
    const all3d = await mol.evaluate(() => [...document.querySelectorAll("button")].map((e) => e.textContent.trim())
      .filter((t) => /\b3D\b|conformer/i.test(t)));
    check(all3d.length === 0, `kein Knopf nennt 3D (${all3d.join(" | ") || "keiner"})`);
  }
  if (WITH_3D) {
    await mol.locator("[data-view-axis] button", { hasText: "3D" }).click();
    await mol.waitForSelector(".structure-3d svg");
    check(called.includes("generate_3d"), "3D-Knopf holt den Konformer über generate_3d");
  }

  // Reaktion: „Apply coefficients“ wiederholt den Aufruf mit Koeffizienten.
  const rx = frames.generate_reaction;
  await rx.locator("button", { hasText: "Apply coefficients" }).click();
  await rx.waitForSelector("[data-testid='balance-badge'][data-state='balanced']");
  check(called.filter((n) => n === "generate_reaction").length === 1, "Apply coefficients über generate_reaction");

  check(called.every((n) => EXPECTED.includes(n)),
    `kein Aufruf eines nicht registrierten Werkzeugs (${called.join(", ")})`);
  check(readdirSync(wegwerfHome).length === 0, "HOME des Servers ist nach allen Aufrufen leer");

  console.log(`✅ Remote-Host-Test mit CHEMPANE_REMOTE_TOOLS=${MODE} (${EXPECTED.length} Werkzeuge) komplett grün.`);
} finally {
  await browser?.close();
  await client.close().catch(() => {});
  proc.kill("SIGTERM");
  if (stderr && process.env.DEBUG_REMOTE_E2E) console.error(stderr);
}
