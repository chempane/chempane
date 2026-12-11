import test from "node:test";
import assert from "node:assert/strict";
import React from "react";
import MoleculeView from "../MoleculeView.jsx";
import { AppContext } from "../AppContext.js";
import { exportDeps } from "../components/ExportPngButton.jsx";
import { click, render } from "./harness.mjs";
import { MOLECULE } from "./fixtures.mjs";

const REMOTE_ASPIRIN = {
  ...MOLECULE,
  remote: true,
  views: ["all_h"],
  viewRequest: { name_or_smiles: "CC(=O)Oc1ccccc1C(=O)O" },
  files: {},
  cdxml_path: "",
};

test("Remote-Modus zeigt Struktur und Funktionsgruppen, aber keine lokalen/unbrauchbaren Aktionen", async () => {
  const { container, unmount } = render(React.createElement(MoleculeView, { data: REMOTE_ASPIRIN }));
  try {
    assert.ok(container.querySelector(".structure-canvas svg"));
    const chips = [...container.querySelectorAll('[aria-label="Functional groups"] button')];
    assert.ok(chips.length >= 1);
    await click(chips[0]);
    assert.equal(chips[0].getAttribute("aria-pressed"), "true");

    // Kein Data-Tab (nur Structure + Study)
    const tabLabels = [...container.querySelectorAll('[role="tab"]')].map((el) => el.textContent.trim());
    assert.deepEqual(tabLabels, ["Structure", "Study"]);

    // Kein 3D-Knopf, aber 2D + All H bleiben
    const axisLabels = [...container.querySelectorAll("[data-view-axis] button")].map((el) => el.textContent.trim());
    assert.ok(axisLabels.includes("2D"));
    assert.ok(axisLabels.includes("All H"));
    assert.ok(!axisLabels.includes("3D"));

    // Kein Add to Anki, keine lokalen Dateipfade
    assert.equal(container.querySelector(".add-anki"), null);
    assert.equal(container.querySelector(".panel-footer-file"), null);

    // ContinueRow verspricht keine nicht vorhandenen Tools (Mechanismus, IR, Compare)
    const followUpTexts = [...container.querySelectorAll(".continue-row button")].map((el) => el.textContent.trim());
    assert.ok(!followUpTexts.some((t) => /IR|Compare|mechanism/i.test(t)));
  } finally {
    unmount();
  }
});

test("Remote-Modus: Export PNG ruft bei blockierter Zwischenablage niemals save_png auf", async () => {
  const calls = [];
  const app = {
    callServerTool: async (req) => {
      calls.push(req);
      return { isError: true, content: [{ type: "text", text: "Unknown tool: save_png" }] };
    },
  };
  const origSvgToPng = exportDeps.svgToPngBlob;
  const origCopy = exportDeps.copyPngToClipboard;
  exportDeps.svgToPngBlob = async () => new Blob(["png"], { type: "image/png" });
  exportDeps.copyPngToClipboard = async () => {
    throw new Error("clipboard blocked");
  };
  const { container, unmount } = render(
    React.createElement(
      AppContext.Provider,
      { value: app },
      React.createElement(MoleculeView, { data: REMOTE_ASPIRIN })
    )
  );
  try {
    const btn = container.querySelector(".export-png");
    assert.ok(btn);
    await click(btn);
    await new Promise((r) => setTimeout(r, 30));
    assert.equal(calls.length, 0, "Remote Export PNG darf save_png nicht aufrufen");
  } finally {
    exportDeps.svgToPngBlob = origSvgToPng;
    exportDeps.copyPngToClipboard = origCopy;
    unmount();
  }
});

// Gehostet gibt es kein save_png. Ein <a download> im Sandbox-Iframe des Hosts (ohne
// allow-downloads) blockt der Browser still — „Erfolg“ ohne Datei. Erfolg nur, wenn der Host
// den Download über ui/download-file bestätigt; sonst ein ehrlicher Fehler.
async function remoteExport(app) {
  const origSvgToPng = exportDeps.svgToPngBlob;
  const origCopy = exportDeps.copyPngToClipboard;
  const origB64 = exportDeps.blobToBase64;
  const origUrl = URL.createObjectURL;
  let anchorClicks = 0;
  const origClick = window.HTMLAnchorElement.prototype.click;
  exportDeps.svgToPngBlob = async () => new Blob(["png"], { type: "image/png" });
  exportDeps.copyPngToClipboard = async () => {
    throw new Error("clipboard blocked");
  };
  exportDeps.blobToBase64 = async () => "cG5n";
  URL.createObjectURL = () => "blob:fake";
  window.HTMLAnchorElement.prototype.click = function () { anchorClicks += 1; };
  const { container, unmount } = render(
    React.createElement(AppContext.Provider, { value: app }, React.createElement(MoleculeView, { data: REMOTE_ASPIRIN }))
  );
  try {
    const btn = container.querySelector(".export-png");
    assert.ok(btn);
    await click(btn);
    await new Promise((r) => setTimeout(r, 30));
    return { cls: btn.className, text: btn.textContent, label: btn.getAttribute("aria-label"), anchorClicks };
  } finally {
    exportDeps.svgToPngBlob = origSvgToPng;
    exportDeps.copyPngToClipboard = origCopy;
    exportDeps.blobToBase64 = origB64;
    URL.createObjectURL = origUrl;
    window.HTMLAnchorElement.prototype.click = origClick;
    unmount();
  }
}

test("Remote-Modus: ohne Download-Fähigkeit des Hosts meldet Export PNG keinen Erfolg", async () => {
  const app = { getHostCapabilities: () => ({}), callServerTool: async () => ({ isError: true }) };
  const out = await remoteExport(app);
  assert.ok(!/is-ok/.test(out.cls), `Erfolg gemeldet: ${out.text}`);
  assert.ok(/is-error/.test(out.cls), `kein Fehlerzustand: ${out.text}`);
  assert.match(out.label, /Export failed/);
});

test("Remote-Modus: Host mit downloadFile bekommt das PNG und erst seine Zusage zählt", async () => {
  const requests = [];
  const ok = await remoteExport({
    getHostCapabilities: () => ({ downloadFile: {} }),
    downloadFile: async (params) => { requests.push(params); return {}; },
  });
  assert.equal(requests.length, 1);
  const res = requests[0].contents[0];
  assert.equal(res.type, "resource");
  assert.equal(res.resource.mimeType, "image/png");
  assert.equal(res.resource.blob, "cG5n");
  assert.match(res.resource.uri, /\.png$/);
  assert.ok(/is-ok/.test(ok.cls), `kein Erfolg: ${ok.text}`);
  assert.match(ok.label, /Download/);
  assert.equal(ok.anchorClicks, 0);

  const denied = await remoteExport({
    getHostCapabilities: () => ({ downloadFile: {} }),
    downloadFile: async () => ({ isError: true }),
  });
  assert.ok(!/is-ok/.test(denied.cls), `Erfolg trotz Ablehnung: ${denied.text}`);
  assert.ok(/is-error/.test(denied.cls));
});
