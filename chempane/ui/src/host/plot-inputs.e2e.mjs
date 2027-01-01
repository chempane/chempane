// Werte an den Kurven ändern (W27) in echtem Chromium gegen die echten Server, lokal und gehostet: Aufrufe gezählt,
// langsame und verspätete Antworten, Fehler, Ausgabeordner, Sätze an Claude, Tastatur, dazu Bilder hell/dunkel.
// Einzeln: node src/host/plot-inputs.e2e.mjs [Ordner für die Bilder] — sonst am Ende von `npm run test:host`.
// TEIL=wege|breit|schmal|bilder|achse läuft allein: für Umgebungen mit kurzer Laufzeit je Aufruf.
import { build } from "esbuild";
import { chromium } from "playwright";
import { spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { MPL_CACHE } from "./testumgebung.mjs";

const here = dirname(fileURLToPath(import.meta.url));
const repo = join(here, "..", "..", "..", "..");
const python = join(repo, ".venv", "bin", "python");
if (!existsSync(python)) throw new Error("venv fehlt — erst `uv sync`");
const alone = process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1];
const shots = (alone && process.argv[2]) || mkdtempSync(join(tmpdir(), "regler-"));
mkdirSync(shots, { recursive: true });
const ordner = mkdtempSync(join(tmpdir(), "regler-ausgabe-"));

// Beide Server in einem Prozess, je Zeile ein Aufruf. Fester Salz: gleiche Kurve = gleiches SVG.
const SERVER = `
import asyncio, json, sys
sys.path.insert(0, ".")
from pathlib import Path
import matplotlib
matplotlib.rcParams["svg.hashsalt"] = "W27"
from chempane import remote, server
server.PLOT_DIR = Path(sys.argv[1])
hosts = {"remote": remote.create_remote_server(("all",)), "local": server.create_server("full")}
print(json.dumps({"remote": remote.remote_app_ui(), "local": server.chem_app_ui()}), flush=True)
for line in sys.stdin:
    ask = json.loads(line)
    try: out = asyncio.run(hosts[ask["host"]].call_tool(ask["name"], ask["arguments"])).model_dump(mode="json", by_alias=True, exclude_none=True)
    except Exception as exc: out = {"content": [{"type": "text", "text": str(exc)}], "isError": True}
    print(json.dumps(out), flush=True)
`;
const child = spawn(python, ["-c", SERVER, ordner], { cwd: repo, env: { ...process.env, ...MPL_CACHE }, stdio: ["pipe", "pipe", "ignore"] });
const lines = createInterface({ input: child.stdout })[Symbol.asyncIterator]();
const read = async () => JSON.parse((await lines.next()).value);
const html = await read();
let last = Promise.resolve();
const call = (host, name, args) => (last = last.then(() => { child.stdin.write(`${JSON.stringify({ host, name, arguments: args })}\n`); return read(); }));

let red = 0;
const check = (ok, msg) => {
  console.log(ok ? "✔" : "✘ ROT:", msg);
  if (!ok) red++;
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const T = "generate_titration_curve", S = "generate_species_distribution", P = "generate_pk_curve", D = "generate_dose_response";
const CASES = {
  titration: [T, { substance: "Acetic acid with NaOH", pka_values: [4.76], c_acid: 0.1, v_acid_ml: 25, c_titrant: 0.1 }],
  citric: [T, { substance: "Citric acid with NaOH", pka_values: [3.13, 4.76, 6.4], c_acid: 0.1, v_acid_ml: 25, c_titrant: 0.1 }],
  hostile: [T, { substance: "<img src=x onerror=alert(1)>", pka_values: [4.76], c_acid: 0.1, v_acid_ml: 25, c_titrant: 0.1 }],
  species: [S, { substance: "Citric acid", pka_values: [3.13, 4.76, 6.4] }],
  dose: [D, { ec50: 10, unit: "nM", antagonist_concentration: 100, antagonist_kb: 10, drug: "Agonist" }],
  oral: [P, { dose_mg: 500, vd_l: 40, ke_per_h: 0.15, ka_per_h: 1.2, bioavailability: 0.8, drug: "Drug" }],
  window: [P, { dose_mg: 500, vd_l: 40, ke_per_h: 0.15, ka_per_h: 1.2, bioavailability: 0.8, tau_h: 8, mec_mg_per_l: 5, mtc_mg_per_l: 20, drug: "Drug" }],
};
const CAPS = { serverTools: {}, message: { text: {} }, updateModelContext: { text: {} } };
const out = join(mkdtempSync(join(tmpdir(), "regler-host-")), "host.js");
await build({ entryPoints: [join(here, "host-entry.js")], bundle: true, format: "iife", outfile: out, logLevel: "error" });
const browser = await chromium.launch();

async function open(key, { host = "remote", width = 860, colorScheme = "light", mode, strip = false, touch = false } = {}) {
  const [tool, args] = CASES[key];
  const toolResult = await call(host, tool, args);
  if (strip) { delete toolResult.structuredContent.inputs; toolResult.content[0].text = JSON.stringify(toolResult.structuredContent); }
  const page = await browser.newPage({ viewport: { width: width + 20, height: 1300 }, colorScheme, reducedMotion: "reduce", hasTouch: touch, isMobile: touch });
  const errors = [], calls = [];
  // delay: ms je Antwort · answer: ersetzt die Antwort (Fehlerfälle) · peak: gleichzeitig offene Aufrufe
  const net = { delay: 0, answer: null, peak: 0, open: 0 };
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.setContent(`<body style="margin:0;background:${colorScheme === "dark" ? "#262624" : "#faf9f5"}"></body>`);
  await page.addScriptTag({ path: out });
  await page.exposeFunction("__callTool", async (params) => {
    calls.push(params);
    net.peak = Math.max(net.peak, ++net.open);
    const { delay, answer } = net;
    const result = answer ? await answer(params) : await call(host, params.name, params.arguments);
    await sleep(delay);
    net.open--;
    return result;
  });
  await page.evaluate((a) => window.__startHost(a), { html: html[host], toolInput: args, toolResult, hostCapabilities: CAPS,
    hostContext: { displayMode: mode || "inline", platform: touch ? "mobile" : "web", theme: colorScheme, availableDisplayModes: ["inline", "fullscreen"],
      containerDimensions: mode ? { width, height: 700 } : { width, maxHeight: 6000 } } });
  const f = page.frames().at(-1);
  await f.waitForSelector("[data-panel]");
  const range = f.locator('.input-control input[type="range"]'), field = f.locator('.input-control input[type="text"]');
  const p = {
    page, f, errors, calls, net, tool, args, range, field,
    height: () => f.locator("[data-panel]").evaluate((el) => Math.ceil(el.getBoundingClientRect().height)),
    async fit() { if (!mode) { const h = await f.evaluate(() => Math.ceil(document.documentElement.scrollHeight)); await page.evaluate((x) => { document.querySelector("iframe").style.height = `${x}px`; }, h); await page.waitForTimeout(100); } },
    async change() { await f.getByRole("button", { name: "Change values" }).click(); await p.fit(); },
    pick: (id) => f.locator(`.plot-inputs [data-select="${id}"]`).click(),
    async type(text, key = "Enter") { await field.fill(text); await field.press(key); },
    state: async () => (await f.locator(".input-foot p").innerText()).trim(),
    settled: () => f.waitForFunction(() => (document.querySelector(".input-foot .is-error") || !document.querySelector("[data-stale]")) && !/Redrawing/.test(document.querySelector(".input-foot p")?.textContent || "")),
    // Die Kurve im Bild, als Zahlen aus dem SVG; ohne Ringe und blasse Kurve
    curve: () => f.locator(".plot-svg > svg").evaluate((svg) => { const c = svg.cloneNode(true); for (const id of ["chempane-ghost", "chempane-points-layer", "chempane-readout-layer"]) c.querySelector(`#${id}`)?.remove(); return c.outerHTML; }),
    ghost: () => f.locator("#chempane-ghost polyline").count(),
    log: () => page.evaluate(() => window.__bridgeLog),
    sideways: () => f.evaluate(() => document.documentElement.scrollWidth - innerWidth),
    async drag(steps, dx = 120, hold = 0) {
      const b = await range.boundingBox(), x = b.x + (await range.evaluate((el) => (el.value - el.min) / (el.max - el.min))) * (b.width - 16) + 8, y = b.y + b.height / 2;
      await page.mouse.move(x, y); await page.mouse.down();
      for (let i = 1; i <= steps; i++) { await page.mouse.move(x + (dx * i) / steps, y); if (hold) await sleep(hold / steps); }
      return () => page.mouse.up();
    },
    async shot(name) { await p.fit(); await page.mouse.move(2, 2); await page.screenshot({ path: join(shots, `${name}.png`), clip: { x: 0, y: 0, width: width + 20, height: Math.min(1300, mode ? 700 : (await p.height()) + 24) } }); },
    close: () => page.close(),
  };
  await p.fit();
  return p;
}
// Die Kurve, die ein frischer Aufruf mit diesen Werten liefert, so eingesetzt wie im Panel
const fresh = async (p, args) => {
  const svg = (await call("remote", p.tool, args)).structuredContent.svg;
  return p.f.evaluate((s) => { const d = document.createElement("div"); d.innerHTML = s; return d.querySelector("svg").outerHTML; }, svg);
};
const prints = () => readdirSync(ordner).sort().map((n) => [n, createHash("md5").update(readFileSync(join(ordner, n))).digest("hex"), statSync(join(ordner, n)).mtimeMs].join(" ")).join("\n");

const part = (name) => !process.env.TEIL || process.env.TEIL === name;
try {
  if (part("wege")) {
  // --- Aufrufe gezählt, Rundlauf, Zurück ---------------------------------------------------------------
  for (const host of ["remote", "local"]) {
    const p = await open("titration", { host }), claude = await p.curve(), shut = await p.height(), before = prints();
    check(await p.f.locator(".plot-inputs").count() === 0, `${host}: Das Panel bleibt zu, bis jemand „Change values“ öffnet`);
    await p.change();
    const tall = await p.height();
    console.log(`Höhe Titration 860 ${host}: zu ${shut}, offen ${tall}`);
    const release = await p.drag(60, 120, 900);
    check(p.calls.length === 0 && await p.f.locator("[data-stale]").count() === 1 && await p.curve() === claude, `${host}: Beim Ziehen kein Aufruf, die alte Kurve steht blass da`);
    const shown = await p.field.inputValue();
    check(shown !== "0.1" && await p.range.getAttribute("aria-valuetext") === `${shown} mol/L`, `${host}: Zahlenfeld und Regler zeigen denselben Wert (${shown})`);
    await release(); await p.settled();
    const want = { ...p.args, c_acid: Number(shown) };
    check(p.calls.length === 1, `${host}: langes Ziehen = 1 Aufruf (${p.calls.length})`);
    check(await p.curve() === await fresh(p, want), `${host}: Kurve gleich der eines frischen Aufrufs mit ${shown} mol/L`);
    check(await p.ghost() === 1 && /EP 25 mL/.test(await p.state()), `${host}: Claudes Kurve blass darunter, Zahlenvergleich: ${await p.state()}`);
    await p.field.press("Enter"); await p.field.blur(); await sleep(100);
    check(p.calls.length === 1, `${host}: derselbe Wert rechnet nicht noch einmal`);
    await p.f.getByRole("button", { name: "Reset" }).click();
    check(p.calls.length === 1 && await p.curve() === claude && await p.ghost() === 0 && await p.field.inputValue() === "0.1", `${host}: Reset = 0 Aufrufe, Claudes Kurve und Wert zurück`);
    await p.type(shown); await sleep(100);
    check(p.calls.length === 1 && await p.ghost() === 1, `${host}: schon Gerechnetes kommt aus dem Panel`);
    if (host === "local") {
      check(p.calls.every((c) => c.name === "redraw_plot"), "lokal: gerufen wird nur redraw_plot");
      check(prints() === before && before.includes("titration-"), `lokal: Ausgabeordner unverändert (${before.split("\n").length} Dateien, Prüfsumme und Zeit)`);
      check(await p.f.locator(".panel-foot").innerText().then((t) => !/titration-/.test(t)), "lokal: Der Fuß nennt zur geänderten Kurve keine Datei von Claude");
    }
    check(p.errors.length === 0, `${host}: keine Skriptfehler`);
    await p.close();
  }

  // --- Langsame Antwort: höchstens ein Aufruf unterwegs, der letzte Wunsch zählt --------------------------
  {
    const p = await open("titration");
    await p.change();
    p.net.delay = 700;
    for (let i = 1; i <= 10; i++) await p.type(`0.${10 + i}`);
    check(await p.state() === "Redrawing…", "langsam: Das Panel sagt, dass es rechnet");
    await p.settled();
    check(p.calls.length <= 2 && p.net.peak === 1, `langsam: zehn schnelle Änderungen = ${p.calls.length} Aufrufe, höchstens ${p.net.peak} zugleich`);
    check(await p.curve() === await fresh(p, { ...p.args, c_acid: 0.2 }), "langsam: gezeigt ist der letzte Wert");
    // Antwort auf einen überholten Wunsch: erst 0.5 unterwegs, dann zurück auf Claudes Wert
    const n = p.calls.length;
    await p.type("0.5"); await sleep(100);
    await p.f.getByRole("button", { name: "Reset" }).click();
    await sleep(1100);
    check(p.calls.length === n + 1 && await p.ghost() === 0 && await p.field.inputValue() === "0.1", "langsam: Eine späte Antwort überschreibt Reset nicht");
    await p.type("0.5"); await sleep(100);
    check(p.calls.length === n + 1 && await p.ghost() === 1, "langsam: Die späte Antwort war nicht umsonst, sie liegt bereit");
    await p.close();
  }
  {
    // Vertauscht: die erste Antwort langsam, die zweite schnell
    const p = await open("titration");
    await p.change();
    p.net.delay = 900; await p.type("0.3"); await sleep(60);
    p.net.delay = 0; await p.type("0.4");
    await sleep(1500);
    check(p.net.peak === 1 && await p.curve() === await fresh(p, { ...p.args, c_acid: 0.4 }), "vertauscht: Der spätere Wunsch gewinnt");
    await p.close();
  }

  // --- Fehler: alte Kurve bleibt, Meldung da, keine Wiederholung ------------------------------------------
  {
    const p = await open("window"), claude = await p.curve();
    await p.change();
    await p.pick("mec_mg_per_l"); await p.type("30"); await p.settled();
    await sleep(300);
    check(await p.curve() === claude && (await p.state()).startsWith("mec_mg_per_l (30) must lie below mtc_mg_per_l (20): the therapeutic window") && await p.field.getAttribute("aria-invalid") === "true", `MEC über MTC: Wortlaut des Servers am Feld: ${(await p.state()).slice(0, 80)}`);
    check(await p.f.locator("[data-stale]").count() === 1, "MEC über MTC: Man sieht, dass die Kurve die alte ist");
    // Beide Grenzen schieben: Der zweite Wert macht den ersten gültig
    await p.pick("mtc_mg_per_l"); await p.type("60"); await p.settled();
    check(await p.curve() === await fresh(p, { ...p.args, mec_mg_per_l: 30, mtc_mg_per_l: 60 }), "MEC und MTC nacheinander geschoben: Beide gelten");
    for (const [what, answer, said] of [
      ["429", async () => { throw new Error("Request failed with status code 429"); }, /429/],
      ["503", async () => { throw new Error("Request failed with status code 503"); }, /503/],
      ["Fehler ohne Text", async () => ({ content: [], isError: true }), /without a message/],
      ["Antwort ohne Kurve", async () => ({ content: [{ type: "text", text: "{}" }] }), /no curve/],
    ]) {
      const shown = await p.curve(), n = p.calls.length;
      p.net.answer = answer;
      await p.pick("dose_mg"); await p.type(String(600 + n)); await sleep(900);
      check(await p.curve() === shown && said.test(await p.state()) && p.calls.length === n + 1, `${what}: Kurve bleibt, Meldung „${await p.state()}“, keine Wiederholung`);
      p.net.answer = null;
    }
    await p.type("700"); await p.settled();
    check(await p.curve() === await fresh(p, { ...p.args, mec_mg_per_l: 30, mtc_mg_per_l: 60, dose_mg: 700 }), "Nach dem Fehler rechnet der nächste Wert wieder");
    check(p.errors.length === 0, "Fehlerfälle: keine Skriptfehler");
    await p.close();
  }

  // --- Eingaben: leer, Komma, wissenschaftlich, Minus -----------------------------------------------------
  {
    const p = await open("titration");
    await p.change();
    for (const text of ["", "abc", "1,000,5", "1 2", "0x10"]) {
      await p.type(text); await sleep(60);
      check(p.calls.length === 0 && /Enter one number/.test(await p.state()), `Eingabe „${text}“: Hinweis, kein Aufruf`);
    }
    for (const [text, value] of [["0,2", 0.2], ["2e-1", 0.2], ["1e-9", 1e-9], [" .5 ", 0.5]]) {
      await p.type(text); await p.settled();
      check(p.calls.at(-1).arguments.c_acid === value, `Eingabe „${text}“ gilt als ${value}`);
    }
    check(p.calls.length === 3, `„0,2“ und „2e-1“ sind derselbe Stand (${p.calls.length} Aufrufe)`);
    await p.type("−0.1"); await sleep(400);
    check(p.calls.at(-1).arguments.c_acid === -0.1 && /must be positive/.test(await p.state()), "Eingabe „−0.1“: Der Server sagt, warum nicht");
    await p.close();
  }

  // --- Sätze an Claude, Auswahl, Beschriftung --------------------------------------------------------------
  {
    const p = await open("titration");
    await p.f.locator('.plot-select [data-select="ep1"]').click();
    await p.f.locator(".selection-status .selection-note").fill("my EP");
    await p.change(); await p.type("0.2"); await p.settled(); await sleep(500);
    check(await p.f.locator('.plot-select [data-select="ep1"][aria-pressed="true"]').count() === 1 && await p.f.locator(".selection-status .selection-note").inputValue() === "", "Auswahl: EP bleibt gewählt, die eigene Beschriftung fällt weg");
    check(/EP · 50 mL/.test(await p.f.locator(".selection-text").innerText()), `Auswahl: Die Zeile nennt den neuen Wert (${await p.f.locator(".selection-text").innerText()})`);
    await p.f.getByRole("button", { name: "Explain the change" }).click(); await sleep(150);
    let log = await p.log();
    const [context, message] = log.slice(-2).map(([, t]) => t);
    console.log(`Satz: ${message}\nKontext: ${context}`);
    check(log.at(-2)[0] === "context" || log.some(([k]) => k === "context"), "Kontext vor Nachricht");
    const ctx = log.filter(([k]) => k === "context").at(-1)[1];
    check(ctx.includes("The user changed c_acid from 0.1 to 0.2 mol/L in the panel.") && ctx.includes("v_acid_ml 25 mL") && ctx.includes("Equivalence point 1: 50 mL, pH 8.79"), "Kontext nennt Änderung, alle Eingaben und die neuen Werte");
    check(/Acid concentration from 0\.1 to 0\.2 mol\/L/.test(message) && /EP: 25 mL · pH 8\.73 → 50 mL/.test(message), "Satz nennt Änderung und Wirkung");
    await p.f.getByRole("button", { name: "Explain this point" }).click(); await sleep(150);
    log = await p.log();
    check(log.at(-1)[1].includes("changed Acid concentration from 0.1 to 0.2 mol/L"), "Auch die Frage zum Punkt nennt die Änderung");
    await p.f.getByRole("button", { name: "Reset" }).click(); await sleep(600);
    await p.f.getByRole("button", { name: "Explain this point" }).click(); await sleep(150);
    log = await p.log();
    check(!/changed/.test(log.at(-1)[1]) && !/changed/.test(log.filter(([k]) => k === "context").at(-1)[1]) && await p.f.getByRole("button", { name: "Explain the change" }).count() === 0, "Nach Reset nennt nichts mehr eine Änderung");
    await p.close();
  }

  // --- Tastatur ------------------------------------------------------------------------------------------
  {
    const p = await open("titration");
    await p.f.getByRole("button", { name: "Change values" }).focus();
    await p.page.keyboard.press("Enter"); await p.fit();
    let where = "";
    for (let i = 0; i < 12 && where !== "range"; i++) { await p.page.keyboard.press("Tab"); where = await p.f.evaluate(() => document.activeElement.type); }
    for (let i = 0; i < 25; i++) await p.page.keyboard.press("ArrowRight");
    check(where === "range" && p.calls.length === 0, "Tastatur: 25 Pfeiltasten rechnen nicht einzeln");
    await sleep(700); await p.settled();
    check(p.calls.length === 1 && p.calls[0].arguments.c_acid === 0.35, `Tastatur: nach einer Pause genau ein Aufruf (c = ${p.calls[0]?.arguments.c_acid})`);
    await p.page.keyboard.press("Tab"); await p.page.keyboard.press("Tab");
    check(await p.f.evaluate(() => document.activeElement.textContent) === "Reset", "Tastatur: Tab führt über das Zahlenfeld zu Reset");
    await p.close();
  }

  // --- Alte Chats, Fremdtext ---------------------------------------------------------------------------------
  {
    const a = await open("titration", { strip: true }), b = await open("titration");
    check(await a.f.getByRole("button", { name: "Change values" }).count() === 0 && await a.curve() === await b.curve() && await a.height() === await b.height(), "Alter Chat ohne Eingaben: kein Schalter, sonst gleich hoch und gleich gezeichnet");
    await a.close(); await b.close();
    const p = await open("hostile"); await p.change(); await p.type("0.2"); await p.settled();
    check(await p.f.locator("img").count() === 0 && p.errors.length === 0, "Fremder Name bleibt Text, auch nach dem Neuzeichnen");
    await p.close();
  }

  }
  // --- Alle Felder aller Kurven an beiden Enden des Reglers, kein Springen --------------------------------------
  for (const width of [part("breit") && 860, part("schmal") && 360].filter(Boolean)) for (const key of ["citric", "species", "dose", "oral", "window"]) {
    const p = await open(key, { width });
    await p.change();
    const ids = await p.f.locator(".plot-inputs [data-select]").evaluateAll((els) => els.map((e) => e.dataset.select));
    // Was über und am Regler steht, bleibt liegen; die Kernwerte darunter dürfen mit längeren Zahlen umbrechen
    const place = () => p.f.locator(".input-control").evaluate((el) => Math.round(el.getBoundingClientRect().bottom - document.querySelector("[data-panel]").getBoundingClientRect().top));
    const cold = await place(), tall = await p.height();
    let jump = 0, odd = [];
    for (const id of ids) {
      await p.pick(id);
      const now = p.range;
      for (const end of ["Home", "End"]) {
        await now.focus(); await now.press(end); await sleep(650); await p.settled();
        const state = await p.state();
        if (/must|Enter|could|extreme/.test(state)) odd.push(`${id} ${end}: ${state.slice(0, 60)}`); else jump = Math.max(jump, Math.abs(await place() - cold));
        await p.f.getByRole("button", { name: "Reset" }).click();
      }
    }
    const figure = await p.f.locator(".plot-svg").evaluate((el) => el.getBoundingClientRect().top), control = await p.f.locator(".input-control").evaluate((el) => el.getBoundingClientRect().bottom);
    console.log(`Höhe ${key} ${width}: offen ${tall}, Kurve bis Regler ${Math.round(control - figure)} px, ${ids.length} Felder`);
    check(jump <= 0 && await p.sideways() <= 0 && p.errors.length === 0, `${key} ${width}px: ${ids.length} Felder an beiden Enden, nichts springt (${jump} px), nichts läuft über${odd.length ? ` · abgelehnt: ${odd.join(" | ")}` : ""}`);
    check(control - figure <= 640, `${key} ${width}px: Kurve und Regler passen zusammen auf einen Schirm (${Math.round(control - figure)} px)`);
    await p.close();
  }

  // --- Bilder ------------------------------------------------------------------------------------------------
  if (part("bilder")) for (const [key, id, value] of [["titration", "c_acid", "0.2"], ["citric", "pka_values[2]", "9"], ["dose", "antagonist_concentration", "1000"], ["window", "tau_h", "12"], ["oral", "ka_per_h", "0.15"], ["species", "pka_values[1]", "5.5"]]) {
    for (const colorScheme of ["light", "dark"]) for (const width of [860, 360]) {
      const p = await open(key, { width, colorScheme });
      await p.change(); await p.pick(id); await p.type(value); await p.settled();
      check(await p.sideways() <= 0 && p.errors.length === 0, `${key} ${colorScheme} ${width}px: geändert, läuft nicht über`);
      await p.shot(`${key}-${colorScheme === "light" ? "hell" : "dunkel"}-${width}`);
      await p.close();
    }
  }

  // --- Vorher-Kurve viel höher, viel breiter, viel kleiner: auf den neuen Achsen, im Achsenfeld, Schrift lesbar -------
  if (part("achse")) for (const [name, key, id, value, cut] of [
    ["ka-gleich-ke", "oral", "ka_per_h", "0.15", true], ["dosis-zehntel", "oral", "dose_mg", "50", true], ["dosis-zehnfach", "oral", "dose_mg", "5000", false],
    ["ke-zehnfach", "oral", "ke_per_h", "1.5", true], ["tau-lang", "window", "tau_h", "48", false], ["saeure-zwanzigstel", "titration", "c_acid", "0.005", true],
    ["saeure-zehnfach", "titration", "c_acid", "1", false], ["ec50-tausendstel", "dose", "ec50", "0.01", true], ["emax-halb", "dose", "emax", "50", true], ["pka-weit", "species", "pka_values[2]", "12", false],
  ]) for (const [colorScheme, width] of [["light", 860], ["dark", 360]]) {
    const p = await open(key, { width, colorScheme }), old = await p.f.locator("#chempane-readout").textContent();
    await p.change(); await p.pick(id); await p.type(value); await p.settled(); await p.fit(); await p.page.mouse.move(2, 2);
    // Jede Ecke der blassen Kurve nachgerechnet: Zahlen der alten Kurve, Achsen der neuen
    const off = await p.f.evaluate((text) => {
      const before = JSON.parse(text), now = JSON.parse(document.querySelector("#chempane-readout").textContent), [x0, y0, x1, y1] = now.box;
      const at = (a, v) => { const t = a.log ? Math.log10 : (n) => n; return (t(v) - t(a.lim[0])) / (t(a.lim[1]) - t(a.lim[0])); };
      return Math.max(...[...document.querySelectorAll("#chempane-ghost polyline")].flatMap((line, k) => line.getAttribute("points").split(" ").map((q, i) => {
        const [x, y] = q.split(",").map(Number), s = before.series[k];
        return Math.hypot(x - (x0 + at(now.x, s.x[i]) * (x1 - x0)), y - (y1 - at(now.y, s.y[i]) * (y1 - y0)));
      })));
    }, old);
    // Bildpunkte mit und ohne blasse Kurve: Jeder Unterschied liegt im Achsenfeld
    const box = await p.f.locator(".plot-svg > svg").evaluate((svg) => { const m = svg.getScreenCTM(), [x0, y0, x1, y1] = JSON.parse(svg.querySelector("#chempane-readout").textContent).box; return [x0 * m.a + m.e, y0 * m.d + m.f, x1 * m.a + m.e, y1 * m.d + m.f]; });
    const clip = { x: 0, y: 0, width, height: Math.ceil(box[3]) + 40 };
    const shown = await p.page.screenshot({ clip });
    await p.f.evaluate(() => { document.querySelector("#chempane-ghost").style.visibility = "hidden"; });
    const bare = await p.page.screenshot({ clip });
    await p.f.evaluate(() => { document.querySelector("#chempane-ghost").style.visibility = ""; });
    const [inside, outside] = await p.page.evaluate(async ([a, b, [l, t, r, d]]) => {
      const px = async (b64) => { const i = new Image(); i.src = `data:image/png;base64,${b64}`; await i.decode(); const c = document.createElement("canvas"); c.width = i.width; c.height = i.height; const g = c.getContext("2d"); g.drawImage(i, 0, 0); return g.getImageData(0, 0, i.width, i.height); };
      const [x, y] = [await px(a), await px(b)], n = [0, 0];
      for (let i = 0; i < x.data.length; i += 4) {
        if (Math.abs(x.data[i] - y.data[i]) + Math.abs(x.data[i + 1] - y.data[i + 1]) + Math.abs(x.data[i + 2] - y.data[i + 2]) < 12) continue;
        const cx = (i / 4) % x.width, cy = Math.floor(i / 4 / x.width);
        n[cx < l - 1 || cx > r + 1 || cy < t - 1 || cy > d + 1 ? 1 : 0]++;
      }
      return n;
    }, [shown.toString("base64"), bare.toString("base64"), box]);
    const state = await p.state(), names = state.split(" · ").map((x) => x.split(" ")[0]);
    check(off < 0.1 && inside > 20 && outside === 0, `${name} ${width}px: blasse Kurve auf den neuen Achsen (${off.toFixed(2)}), ${inside} Bildpunkte im Achsenfeld, ${outside} daneben`);
    const wide = await p.f.locator(".input-foot p").evaluate((el) => el.scrollHeight <= el.clientHeight + 1 && el.scrollWidth <= el.clientWidth + 1);
    check(/cut off/.test(state) === cut && wide, `${name} ${width}px: Zeile vollständig zu sehen: ${state}`);
    await p.shot(`achse-${name}-${colorScheme === "light" ? "hell" : "dunkel"}-${width}`);
    await p.close();
  }
} finally {
  await browser.close();
  child.stdin.end();
}
console.log(`Bilder: ${shots}`);
if (red) {
  console.log(`\n${red} rote Prüfung(en) in plot-inputs.e2e.mjs`);
  process.exitCode = 1;
}
