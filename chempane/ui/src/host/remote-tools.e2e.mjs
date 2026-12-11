// End-to-End Host-Test für den gehosteten Server MIT Schalter (CHEMPANE_REMOTE_TOOLS=all):
// startet `python -m chempane.remote` auf einem freien Loopback-Port, ruft jedes Werkzeug der
// Positivliste einmal über Streamable HTTP und rendert jedes Panel-Ergebnis im echten Panel
// (sandboxed iframe + AppBridge). Dazu zwei Knopfwege: 3D aus der Strukturformel heraus und
// „Apply coefficients“ in der Reaktion. Der Stand ohne Schalter bleibt bei remote.e2e.mjs.
import { Client, StreamableHTTPClientTransport } from "@modelcontextprotocol/client";
import { build } from "esbuild";
import { chromium } from "playwright";
import { spawn } from "node:child_process";
import { createServer } from "node:net";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { mkdtempSync, existsSync, readdirSync } from "node:fs";
import { tmpdir } from "node:os";

const here = dirname(fileURLToPath(import.meta.url));
const repo = join(here, "..", "..", "..", "..");
const pyBin = join(repo, ".venv", "bin", "python");
if (!existsSync(pyBin)) throw new Error("venv fehlt — erst `uv sync`");

const EXPECTED = ["generate_molecule", "generate_3d", "generate_reaction", "generate_energy_profile",
  "generate_titration_curve", "generate_species_distribution", "predict_spectrum", "calculate_ph"];

// Je Werkzeug ein Aufruf; `ready` ist der Selektor, an dem das Panel als gerendert gilt.
const CASES = [
  { name: "generate_molecule", args: { name_or_smiles: "CC(=O)Oc1ccccc1C(=O)O", label: "Aspirin" }, ready: ".structure-canvas svg" },
  { name: "generate_3d", args: { name_or_smiles: "Cn1c(=O)c2c(ncn2C)n(C)c1=O", label: "Caffeine" }, ready: ".m3d-stage svg" },
  { name: "generate_reaction", args: { reactants: ["[H][H]", "O=O"], products: ["O"] }, ready: ".reaction-panel svg" },
  { name: "generate_energy_profile", args: { template: "sn1_e1", title: "SN1" }, ready: ".plot-panel svg" },
  { name: "generate_titration_curve", args: { substance: "Acetic acid", pka_values: [4.76], c_acid: 0.1, v_acid_ml: 25, c_titrant: 0.1 }, ready: ".plot-panel svg" },
  { name: "generate_species_distribution", args: { substance: "Phosphoric acid", pka_values: [2.15, 7.2, 12.35] }, ready: ".plot-panel svg" },
  { name: "predict_spectrum", args: { topic: "ir_bands", structure: "CC(=O)Oc1ccccc1C(=O)O" }, text: /Expected IR bands/ },
  { name: "calculate_ph", args: { topic: "weak_acid", concentration: 0.1, pka: 4.76 }, text: /pH = 2\.88/ },
];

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

async function waitHealth(url, timeoutMs = 15000) {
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
    // matplotlib legt sonst beim ersten Import seinen Schriftcache unter HOME an (Bibliothek, kein Werkzeug).
    MPLCONFIGDIR: mkdtempSync(join(tmpdir(), "chempane-remote-mpl-")),
    CHEMPANE_REMOTE_HOST: "127.0.0.1",
    CHEMPANE_REMOTE_PORT: String(port),
    CHEMPANE_REMOTE_RATE_LIMIT: "200",
    CHEMPANE_REMOTE_TOOLS: "all",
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
  for (const c of CASES) {
    const result = await client.callTool({ name: c.name, arguments: c.args });
    check(!result.isError, `${c.name}: Aufruf über Streamable HTTP erfolgreich`);
    if (c.text) {
      const text = (result.content || []).map((b) => b.text || "").join("");
      check(c.text.test(text), `${c.name}: Textantwort (${text.split("\n")[0]})`);
      continue;
    }
    const sc = result.structuredContent;
    check(sc?.remote === true && JSON.stringify(sc.remoteTools) === JSON.stringify(EXPECTED),
      `${c.name}: Payload trägt remote=true und die Werkzeugliste`);
    check(Object.keys(sc.files || {}).length === 0 && !sc._deferred, `${c.name}: keine Dateien, nichts zurückgehalten`);
    const { frame } = await openPanel(c.args, result);
    await frame.waitForSelector(c.ready);
    check(true, `${c.name}: Panel erscheint (${c.ready})`);
    frames[c.name] = frame;
  }

  // Strukturformel: 3D-Knopf da (generate_3d registriert), Data-Tab und Anki weiter nicht.
  const mol = frames.generate_molecule;
  const ui = await mol.evaluate(() => ({
    tabs: [...document.querySelectorAll('[role="tab"]')].map((e) => e.textContent.trim()),
    axis: [...document.querySelectorAll("[data-view-axis] button")].map((e) => e.textContent.trim()),
    anki: Boolean(document.querySelector(".add-anki")),
    follow: [...document.querySelectorAll("[data-testid='continue-row'] button")].map((e) => e.textContent.trim()),
  }));
  check(ui.axis.includes("3D"), `3D-Knopf im gehosteten Panel (${ui.axis.join(", ")})`);
  check(JSON.stringify(ui.tabs) === JSON.stringify(["Structure", "Study"]) && !ui.anki, "kein Data-Tab, kein Anki");
  check(ui.follow.some((t) => /IR bands/.test(t)) && !ui.follow.some((t) => /mechanism|Compare/i.test(t)),
    `Folgeknöpfe nur für registrierte Werkzeuge (${ui.follow.join(" | ")})`);
  await mol.locator("[data-view-axis] button", { hasText: "3D" }).click();
  await mol.waitForSelector(".structure-3d svg");
  check(called.includes("generate_3d"), "3D-Knopf holt den Konformer über generate_3d");

  // Reaktion: „Apply coefficients“ wiederholt den Aufruf mit Koeffizienten.
  const rx = frames.generate_reaction;
  await rx.locator("button", { hasText: "Apply coefficients" }).click();
  await rx.waitForSelector("[data-testid='balance-badge'][data-state='balanced']");
  check(called.filter((n) => n === "generate_reaction").length === 1, "Apply coefficients über generate_reaction");

  check(!called.includes("save_png") && !called.includes("load_panel_part") && !called.includes("lookup_molecule_data"),
    `kein Aufruf eines nicht registrierten Werkzeugs (${called.join(", ")})`);
  check(readdirSync(wegwerfHome).length === 0, "HOME des Servers ist nach allen Aufrufen leer");

  console.log("✅ Remote-Host-Test mit CHEMPANE_REMOTE_TOOLS=all komplett grün.");
} finally {
  await browser?.close();
  await client.close().catch(() => {});
  proc.kill("SIGTERM");
  if (stderr && process.env.DEBUG_REMOTE_E2E) console.error(stderr);
}
