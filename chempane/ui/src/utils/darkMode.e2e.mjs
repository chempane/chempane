// Dunkelmodus der gehosteten Zeichnung, gerendert (11.12.2026).
//
// Das Panel färbt RDKit-Zeichnungen im Dunkelmodus per CSS um (styles.css: Selektoren auf
// `style*="stroke:#…"` und das Attribut `fill="#…"`). Der gehostete Server schickt die Zeichnung
// kompakt (chempane/remote_budget.compact_svg: gleicher Stil aufeinanderfolgender Pfade auf einer
// Gruppe). Diese Probe rendert dieselbe Zeichnung roh und kompakt mit dem echten Panel-CSS in
// Chromium und vergleicht Pixel für Pixel — hell, dunkel per data-theme und dunkel per
// Systemeinstellung (der zweite, textgleiche CSS-Zweig). Erwartet: 0 abweichende Pixel.
//
// Roh und kompakt entstehen bei jedem Lauf aus Python (uv run): ein eingefrorenes kompaktes SVG
// bewiese nichts über das aktuelle compact_svg. Kein Referenzbild: verglichen wird innerhalb eines
// Laufs, also plattformunabhängig.
//
// DARKMODE_SHOTS=<ordner> legt je Fall ein Vergleichsbild (roh | kompakt, dunkel) dort ab.

import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { chromium } from "playwright";

const SRC = join(dirname(fileURLToPath(import.meta.url)), "..");
const ROOT = join(SRC, "..", "..", "..");
// Dieselben Dateien in derselben Reihenfolge wie main.jsx.
const CSS = ["styles/tokens.css", "styles.css", "styles/frame.css", "styles/b-graphics.css", "styles/c-protein-3d-anki.css"]
  .map((f) => readFileSync(join(SRC, f), "utf8")).join("\n");
// Gegenprobe: dasselbe CSS ohne die Umfärberegeln. Färbt das echte CSS die rohe Zeichnung nicht
// sichtbar anders, wäre „roh gleich kompakt“ trivial wahr.
const CSS_OHNE_UMFAERBUNG = CSS.split("\n").filter((l) => !l.includes("svg:not(.scope-svg svg)")).join("\n");

const CASES = {
  Aspirin: { name_or_smiles: "CC(=O)Oc1ccccc1C(=O)O" },
  "Atorvastatin All H": {
    name_or_smiles: "CC(C)c1c(C(=O)Nc2ccccc2)c(-c2ccccc2)c(-c2ccc(F)cc2)n1CC[C@@H](O)C[C@@H](O)CC(=O)O",
    view: "all_h",
  },
  // N, O, S, Cl, F, Br, P, I und ein Keil an einem Heteroatom.
  Heteroatome: { name_or_smiles: "N[C@@H](F)S(=O)(=O)c1c(I)c(Cl)c(F)c(Br)c1CP(=O)(O)O" },
  "Kuerzel (#191919)": { name_or_smiles: "CC(C)(C)OC(=O)N[C@@H](C)C(=O)O", abbreviate_groups: true },
  "Glucose Haworth": { name_or_smiles: "OC[C@H]1OC(O)[C@H](O)[C@@H](O)[C@@H]1O", view: "haworth" },
  // Große Koordinaten (vierstellig, Vancomycin der größte gezeichnete Fall des Größentests): dort
  // ist der Abstand zweier float-Werte am größten, relative Schritte treffen seltener genau.
  "Naphthaline (200 Schweratome)": { name_or_smiles: "c1ccc2ccccc2c1".repeat(20) },
  "Vancomycin presentation": {
    name_or_smiles: "C[C@H]1[C@H]([C@@](C[C@@H](O1)O[C@@H]2[C@H]([C@@H]([C@H](O[C@H]2OC3=C4C=C5C=C3OC6=C(C=C(C=C6)"
      + "[C@H]([C@H](C(=O)N[C@H](C(=O)N[C@H]5C(=O)N[C@@H]7C8=CC(=C(C=C8)O)C9=C(C=C(C=C9O)O)[C@H](NC(=O)"
      + "[C@H]([C@@H](C1=CC(=C(O4)C=C1)Cl)O)NC7=O)C(=O)O)CC(=O)N)NC(=O)[C@@H](CC(C)C)NC)O)Cl)CO)O)O)(C)N)O",
    annotate_stereo: true, render_style: "presentation",
  },
  // AmbiguousView bekommt kompakte Vorschauen.
  "Stereo-Kandidat": { name_or_smiles: "CC(N)C(Cl)O", stereo_variants: true },
};

const PY = `
import json, sys
from chempane import remote, remote_budget
out = {}
for name, args in json.loads(sys.stdin.read()).items():
    data = remote.remote_generate_molecule(**args).model_dump(mode="json")
    raw = data["candidates"][0]["svg"] if data.get("candidates") else (data["viewSvg"] or data["svg"])
    out[name] = {"raw": raw, "compact": remote_budget.compact_svg(raw)}
print(json.dumps(out))
`;

function drawings() {
  const run = spawnSync("uv", ["run", "--project", ROOT, "python", "-c", PY], {
    cwd: ROOT, input: JSON.stringify(CASES), encoding: "utf8", maxBuffer: 64 * 1024 * 1024,
  });
  if (run.status !== 0) throw new Error(`Python lieferte keine Zeichnungen:\n${run.stderr}`);
  return JSON.parse(run.stdout);
}

const MODES = {
  hell: { colorScheme: "light", theme: "light" },
  "dunkel (data-theme)": { colorScheme: "light", theme: "dark" },
  "dunkel (System)": { colorScheme: "dark", theme: "" },
};

function page(svgs, theme, css = CSS) {
  const attr = theme ? ` data-theme="${theme}"` : "";
  const cells = svgs.map((s) => `<div class="structure-drawing" style="width:640px;height:480px">${s}</div>`).join("");
  return `<!doctype html><html${attr}><head><style>${css}</style>`
    + `<style>body{margin:0}#shot{display:flex;width:max-content}</style></head><body><div id="shot">${cells}</div></body></html>`;
}

let browser;
let svgs;
const contexts = {};
before(async () => {
  svgs = drawings();
  browser = await chromium.launch();
  for (const scheme of ["light", "dark"]) {
    contexts[scheme] = await browser.newContext({ colorScheme: scheme, viewport: { width: 1400, height: 600 }, deviceScaleFactor: 1 });
  }
});
after(async () => {
  await browser?.close();
});

async function shot(svgList, mode, css = CSS) {
  const p = await contexts[mode.colorScheme].newPage();
  try {
    await p.setContent(page(svgList, mode.theme, css));
    return await p.locator("#shot").screenshot({ animations: "disabled" });
  } finally {
    await p.close();
  }
}

// Zählt abweichende Pixel zweier PNGs im Browser (Canvas), ohne zusätzliche Abhängigkeit.
async function differingPixels(a, b) {
  const p = await contexts.light.newPage();
  try {
    return await p.evaluate(async ([x, y]) => {
      const load = (b64) => new Promise((ok, fail) => {
        const img = new Image();
        img.onload = () => ok(img);
        img.onerror = fail;
        img.src = `data:image/png;base64,${b64}`;
      });
      const [ia, ib] = await Promise.all([load(x), load(y)]);
      if (ia.width !== ib.width || ia.height !== ib.height) return -1;
      const data = (img) => {
        const c = document.createElement("canvas");
        c.width = img.width;
        c.height = img.height;
        const ctx = c.getContext("2d");
        ctx.drawImage(img, 0, 0);
        return ctx.getImageData(0, 0, c.width, c.height).data;
      };
      const da = data(ia), db = data(ib);
      let n = 0;
      for (let i = 0; i < da.length; i += 4) {
        if (da[i] !== db[i] || da[i + 1] !== db[i + 1] || da[i + 2] !== db[i + 2] || da[i + 3] !== db[i + 3]) n++;
      }
      return n;
    }, [a.toString("base64"), b.toString("base64")]);
  } finally {
    await p.close();
  }
}

for (const name of Object.keys(CASES)) {
  test(`${name}: roh und kompakt sehen gleich aus, hell und dunkel`, async () => {
    const { raw, compact } = svgs[name];
    assert.ok(compact.length < raw.length, "die kompakte Zeichnung ist kürzer");
    const rendered = {};
    const report = {};
    for (const [label, mode] of Object.entries(MODES)) {
      rendered[label] = await shot([raw], mode);
      report[label] = await differingPixels(rendered[label], await shot([compact], mode));
    }
    const dark = MODES["dunkel (data-theme)"];
    const recoloured = await differingPixels(rendered["dunkel (data-theme)"], await shot([raw], dark, CSS_OHNE_UMFAERBUNG));
    console.log(`# ${name}: abweichende Pixel roh/kompakt ${JSON.stringify(report)}; umgefärbt (roh, dunkel) ${recoloured}`);
    assert.ok(recoloured > 1000, `der Dunkelmodus färbt die rohe Zeichnung nicht um (${recoloured} Pixel)`);
    assert.deepEqual(report, Object.fromEntries(Object.keys(MODES).map((k) => [k, 0])));
    if (process.env.DARKMODE_SHOTS) {
      mkdirSync(process.env.DARKMODE_SHOTS, { recursive: true });
      const file = join(process.env.DARKMODE_SHOTS, `${name.replace(/[^\w]+/g, "-").replace(/-+$/, "")}.png`);
      writeFileSync(file, await shot([raw, compact], MODES["dunkel (data-theme)"]));
    }
  });
}
