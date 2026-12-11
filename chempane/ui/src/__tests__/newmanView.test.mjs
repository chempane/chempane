// Newman-Ansicht: Knopf in der Ansichten-Achse, Bindungs-Chips, Drehen des
// hinteren Atoms in 60°-Schritten. Jeder Klick holt die Zeichnung über
// generate_molecule(view="newman", …) — einmal je Bindung und Winkel, danach Cache.
import assert from "node:assert/strict";
import { test } from "node:test";

import React from "react";

import { AppContext } from "../AppContext";
import MoleculeView from "../MoleculeView";
import { moleculeContext } from "../utils/modelContext.js";
import { MOLECULE, lookupSuccess } from "./fixtures.mjs";
import { buttonByText, click, render, textOf } from "./harness.mjs";

const REQUEST = { name_or_smiles: "CCCC" };
const BONDS = ["C1-C2", "C2-C3", "C3-C4"];
const NAMES = { 180: "antiperiplanar (anti)", 60: "synclinal (gauche)", "-60": "synclinal (gauche)",
  120: "anticlinal (eclipsed)", "-120": "anticlinal (eclipsed)", 0: "synperiplanar (eclipsed)" };

function newman(bond = "C2-C3", dihedral = 180) {
  return {
    bond, dihedral, bonds: BONDS, defaultBond: "C2-C3",
    conformation: NAMES[dihedral] || "",
    staggered: Math.abs(dihedral) % 120 === 60, eclipsed: Math.abs(dihedral) % 120 === 0,
    front: { locant: 2, substituents: [{ label: "CH3", angle: 0 }, { label: "H", angle: 120 }, { label: "H", angle: 240 }], reference: "CH3", unspecified: false },
    rear: { locant: 3, substituents: [{ label: "CH3", angle: dihedral }, { label: "H", angle: dihedral + 120 }, { label: "H", angle: dihedral + 240 }], reference: "CH3", unspecified: false },
    note: "",
  };
}

const svgFor = (bond, dihedral) => `<svg viewBox='0 0 40 20'><text data-newman='${bond}|${dihedral}'>CH3</text></svg>`;

function renderNewman(data) {
  const calls = [];
  const app = { callServerTool: async (req) => {
    calls.push(req);
    const a = req.arguments;
    const bond = a.newman_bond || "C2-C3";
    const dihedral = a.newman_dihedral ?? 180;
    return lookupSuccess({ type: "molecule", svg: "<svg/>", initialView: "newman",
      viewSvg: svgFor(bond, dihedral), viewAtoms: [], newman: newman(bond, dihedral) });
  } };
  const view = render(React.createElement(AppContext.Provider, { value: app },
    React.createElement(MoleculeView, { data })));
  const drawn = () => view.container.querySelector(".structure-drawing [data-newman]")?.getAttribute("data-newman") ?? null;
  return { ...view, calls, drawn };
}

const BUTANE = { ...MOLECULE, views: ["all_h", "newman"], viewRequest: REQUEST };

test("„Newman“ holt die Standardbindung, zeigt Bindungs-Chips und den Konformationsnamen", async () => {
  const { container, calls, drawn, unmount } = renderNewman(BUTANE);
  assert.equal(container.querySelector("[data-newman-controls]"), null, "Steuerung ohne Newman-Ansicht");
  await click(buttonByText(container, "Newman"));
  assert.equal(calls.length, 1);
  assert.deepEqual(calls[0].arguments, { ...REQUEST, view: "newman" });
  assert.equal(drawn(), "C2-C3|180");
  const chips = [...container.querySelectorAll("[data-newman-controls] .newman-bond")];
  assert.deepEqual(chips.map((c) => c.textContent.trim()), ["C1–C2", "C2–C3", "C3–C4"]);
  assert.deepEqual(chips.map((c) => c.getAttribute("aria-pressed")), ["false", "true", "false"]);
  assert.match(textOf(container.querySelector("[data-newman-controls]")), /antiperiplanar \(anti\) · 180°/);
  unmount();
});

test("Drehen in 60°-Schritten holt je Winkel einmal, zurück kommt aus dem Cache", async () => {
  const { container, calls, drawn, unmount } = renderNewman(BUTANE);
  await click(buttonByText(container, "Newman"));
  await click(container.querySelector("[data-newman-rotate='+60']"));
  assert.deepEqual(calls[1].arguments, { ...REQUEST, view: "newman", newman_bond: "C2-C3", newman_dihedral: -120 });
  assert.equal(drawn(), "C2-C3|-120");
  assert.match(textOf(container.querySelector("[data-newman-controls]")), /anticlinal \(eclipsed\) · −120°/);
  await click(container.querySelector("[data-newman-rotate='-60']"));
  assert.equal(calls.length, 2, "zurück zu 180° lädt neu statt aus dem Cache");
  assert.equal(drawn(), "C2-C3|180");
  await click(container.querySelector("[data-newman-rotate='-60']"));
  assert.deepEqual(calls[2].arguments, { ...REQUEST, view: "newman", newman_bond: "C2-C3", newman_dihedral: 120 });
  unmount();
});

test("Ein Bindungs-Chip holt die andere Bindung beim Standardwinkel", async () => {
  const { container, calls, drawn, unmount } = renderNewman(BUTANE);
  await click(buttonByText(container, "Newman"));
  await click(buttonByText(container, "C1–C2"));
  assert.deepEqual(calls[1].arguments, { ...REQUEST, view: "newman", newman_bond: "C1-C2" });
  assert.equal(drawn(), "C1-C2|180");
  await click(buttonByText(container, "C2–C3"));
  assert.equal(calls.length, 2, "bekannte Bindung lädt neu");
  assert.equal(drawn(), "C2-C3|180");
  // Ein zweiter Klick auf „Newman“ führt zur Skelettformel zurück.
  await click(buttonByText(container, "Newman"));
  assert.equal(drawn(), null);
  assert.equal(container.querySelector("[data-newman-controls]"), null);
  unmount();
});

test("Hat das Modell view=newman angefordert, startet das Panel dort ohne Nachladen", () => {
  const data = { ...BUTANE, initialView: "newman", viewSvg: svgFor("C2-C3", 60), viewAtoms: [], newman: newman("C2-C3", 60) };
  const { container, calls, drawn, unmount } = renderNewman(data);
  assert.equal(calls.length, 0);
  assert.equal(drawn(), "C2-C3|60");
  assert.match(textOf(container.querySelector("[data-newman-controls]")), /synclinal \(gauche\) · 60°/);
  unmount();
});

test("Im gehosteten Panel gibt es keinen Newman-Knopf", () => {
  const { container, unmount } = renderNewman({ ...BUTANE, remote: true });
  const labels = [...container.querySelectorAll("[data-view-axis] button")].map((b) => b.textContent.trim());
  assert.ok(labels.includes("All H"));
  assert.ok(!labels.includes("Newman"));
  unmount();
});

test("Der Modellkontext nennt Bindung, Atome und Konformation", () => {
  const text = moleculeContext(BUTANE, { view: "structure", drawing: "newman", newman: newman("C2-C3", 60) });
  assert.match(text, /View: Structure — Newman projection along C2–C3/);
  assert.match(text, /front C2 \(CH3, H, H\)/);
  assert.match(text, /rear C3 \(CH3, H, H\)/);
  assert.match(text, /dihedral 60°, synclinal \(gauche\)/);
  assert.match(text, /other bonds: C1–C2, C3–C4/);
});
