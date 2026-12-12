// Gehosteter Server mit weiteren Werkzeugen (CHEMPANE_REMOTE_TOOLS): Knöpfe erscheinen nur,
// wenn ihr Werkzeug im Payload gelistet ist; Export ruft dort nie save_png.
import test from "node:test";
import assert from "node:assert/strict";
import React from "react";
import MoleculeView from "../MoleculeView.jsx";
import PlotView from "../PlotView.jsx";
import ReactionView from "../ReactionView.jsx";
import Molecule3DView from "../Molecule3DView.jsx";
import SpectrumView from "../SpectrumView.jsx";
import TlcView from "../TlcView.jsx";
import { AppContext } from "../AppContext.js";
import { exportDeps } from "../components/ExportPngButton.jsx";
import { buttonByText, click, render } from "./harness.mjs";
import { MOLECULE, SVG } from "./fixtures.mjs";

// jsdom kennt keinen ResizeObserver; ScaledRow (Reaktion) braucht nur, dass es ihn gibt.
if (!globalThis.ResizeObserver) {
  globalThis.ResizeObserver = class {
    observe() {}
    disconnect() {}
  };
}

const TOOLS = ["generate_molecule", "generate_3d", "generate_reaction", "generate_energy_profile",
  "generate_titration_curve", "generate_species_distribution", "predict_spectrum", "calculate_ph",
  "generate_spectrum", "generate_tlc", "generate_calibration_curve", "generate_pk_curve", "generate_dose_response",
  "calculate_solution", "calculate_content", "calculate_pharmacokinetics"];

const REMOTE_MOLECULE = {
  ...MOLECULE, remote: true, remoteTools: TOOLS, views: ["all_h"],
  viewRequest: { name_or_smiles: "CC(=O)Oc1ccccc1C(=O)O" }, files: {}, cdxml_path: "",
};

function mount(element, app) {
  return render(React.createElement(AppContext.Provider, { value: app }, element));
}

test("Molekül gehostet mit generate_3d: 3D-Knopf ja, Data-Tab und Anki nein", () => {
  const { container, unmount } = mount(React.createElement(MoleculeView, { data: REMOTE_MOLECULE }), {});
  try {
    const axis = [...container.querySelectorAll("[data-view-axis] button")].map((el) => el.textContent.trim());
    assert.ok(axis.includes("3D"), axis.join(","));
    const tabs = [...container.querySelectorAll('[role="tab"]')].map((el) => el.textContent.trim());
    assert.deepEqual(tabs, ["Structure", "Study"]);
    assert.equal(container.querySelector(".add-anki"), null);
    assert.equal(container.querySelector(".panel-footer-file"), null);
  } finally {
    unmount();
  }
});

test("Molekül gehostet ohne generate_3d in der Liste: kein 3D-Knopf", () => {
  const data = { ...REMOTE_MOLECULE, remoteTools: ["generate_molecule", "predict_spectrum"] };
  const { container, unmount } = mount(React.createElement(MoleculeView, { data }), {});
  try {
    const axis = [...container.querySelectorAll("[data-view-axis] button")].map((el) => el.textContent.trim());
    assert.ok(!axis.includes("3D"), axis.join(","));
  } finally {
    unmount();
  }
});

// Export bei blockierter Zwischenablage: lokal speichert der Server die Datei (save_png),
// gehostet gibt es das Werkzeug nicht — dann lädt der Browser herunter.
async function exportCalls(element, selector = ".export-png") {
  const calls = [];
  const app = { callServerTool: async (req) => { calls.push(req); return { isError: true, content: [] }; } };
  const orig = { ...exportDeps };
  exportDeps.svgToPngBlob = async () => new Blob(["png"], { type: "image/png" });
  exportDeps.copyPngToClipboard = async () => { throw new Error("clipboard blocked"); };
  exportDeps.blobToBase64 = async () => "cG5n";
  const { container, unmount } = mount(element, app);
  try {
    const btn = container.querySelector(selector) || buttonByText(container, "Export PNG");
    assert.ok(btn, "kein Export-Knopf");
    await click(btn);
    await new Promise((r) => setTimeout(r, 30));
    return calls.map((c) => c.name);
  } finally {
    Object.assign(exportDeps, orig);
    unmount();
  }
}

const PLOT = { type: "plot", name: "Titration", subtitle: "x", svg: SVG, files: {}, notes: [] };
const REACTION = {
  type: "reaction", name: "", reactants: [{ svg: SVG, name: "A" }], products: [{ svg: SVG, name: "B" }], files: {},
};
const CONFORMER = {
  type: "molecule3d", name: "Methane", files: {},
  atoms: [{ el: "C", x: 0, y: 0, z: 0 }, { el: "H", x: 1, y: 0, z: 0 }], bonds: [{ a: 0, b: 1, order: 1 }],
};

test("Plot: lokal ruft der Export save_png, gehostet nie", async () => {
  assert.deepEqual(await exportCalls(React.createElement(PlotView, { data: PLOT })), ["save_png"]);
  const hosted = { ...PLOT, remote: true, remoteTools: TOOLS };
  assert.deepEqual(await exportCalls(React.createElement(PlotView, { data: hosted })), []);
});

test("Reaktion und 3D gehostet: Export ruft nie save_png", async () => {
  const reaction = { ...REACTION, remote: true, remoteTools: TOOLS };
  assert.deepEqual(await exportCalls(React.createElement(ReactionView, { data: reaction })), []);
  const conformer = { ...CONFORMER, remote: true, remoteTools: TOOLS };
  assert.deepEqual(await exportCalls(React.createElement(Molecule3DView, { data: conformer })), []);
});

const SPECTRUM = { type: "spectrum", spectrum_type: "ir", name: "Aspirin IR", svg: SVG, files: {} };
const TLC = { type: "tlc", name: "Plate", solvent: "", detection: "", lanes: [{ name: "A", spots: [{ rf: 0.3 }] }],
  svg: SVG, files: {} };

test("Spektrum und DC-Platte: lokal ruft der Export save_png, gehostet nie", async () => {
  assert.deepEqual(await exportCalls(React.createElement(SpectrumView, { data: SPECTRUM })), ["save_png"]);
  assert.deepEqual(await exportCalls(React.createElement(TlcView, { data: TLC })), ["save_png"]);
  const spectrum = { ...SPECTRUM, remote: true, remoteTools: TOOLS };
  assert.deepEqual(await exportCalls(React.createElement(SpectrumView, { data: spectrum })), []);
  const tlc = { ...TLC, remote: true, remoteTools: TOOLS };
  assert.deepEqual(await exportCalls(React.createElement(TlcView, { data: tlc })), []);
});

test("Spektrum, DC-Platte, Plot gehostet: keine Dateizeile, nur Erklär-Folgeknopf", () => {
  for (const [View, data] of [[SpectrumView, SPECTRUM], [TlcView, TLC], [PlotView, PLOT]]) {
    const hosted = { ...data, remote: true, remoteTools: TOOLS };
    const { container, unmount } = mount(React.createElement(View, { data: hosted }), {
      getHostCapabilities: () => ({ message: {} }), sendMessage: async () => ({}) });
    try {
      // Boolean statt Element: assert mit DOM-Element hängt bei Rot (jsdom).
      assert.equal(Boolean(container.querySelector(".panel-footer-file")), false);
      const follow = [...container.querySelectorAll("[data-testid='continue-row'] button")].map((e) => e.textContent.trim());
      assert.ok(follow.length > 0, "keine Folgeknöpfe gerendert — der Test prüft dann nichts");
      assert.ok(follow.every((t) => /^Explain/.test(t)), follow.join(" | "));
    } finally {
      unmount();
    }
  }
});
