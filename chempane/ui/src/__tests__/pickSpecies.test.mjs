// W24: einen Stoff der Reaktion wählen. Der Koeffizient im Satz ist der im Bild, auch nach Apply und Undo.
import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import React from "react";

import { AppContext } from "../AppContext";
import { ModelContextProvider } from "../ModelContext";
import ReactionView from "../ReactionView";
import { listSpecies } from "../utils/reactionSpecies.js";
import { buttonByText, click, render, textOf } from "./harness.mjs";

globalThis.ResizeObserver ??= class { observe() {} disconnect() {} };

const mol = (name, coefficient = 1) => ({ svg: `<svg data-name="${name}"></svg>`, name, coefficient });
const PROPANE = { type: "reaction", name: "Combustion of propane", arrow: "forward", conditions: "", files: {},
  reactants: [mol("propane"), mol("oxygen")], products: [mol("carbon dioxide"), mol("water")],
  balance: { balanced: false, summary: "left: +2 C", suggestedCoefficients: [1, 5, 3, 4], suggestedEquation: "C₃H₈ + 5 O₂ → 3 CO₂ + 4 H₂O" },
  request: { reactants: ["propane", "O=O"], products: ["carbon dioxide", "water"] } };
const BALANCED = { ...PROPANE, reactants: [mol("propane"), mol("oxygen", 5)], products: [mol("carbon dioxide", 3), mol("water", 4)],
  balance: { balanced: true, summary: "" } };

let open = null;
afterEach(() => { open?.unmount(); open = null; });
function mount(data) {
  const log = [];
  const app = { getHostCapabilities: () => ({ message: { text: {} }, updateModelContext: { text: {} } }),
    callServerTool: async () => ({ structuredContent: BALANCED, content: [] }),
    updateModelContext: async (p) => (log.push(["context", p.content[0].text]), {}), sendMessage: async (p) => (log.push(["message", p.content[0].text]), {}) };
  open = render(React.createElement(AppContext.Provider, { value: app },
    React.createElement(ModelContextProvider, { app, delay: 0 }, React.createElement(ReactionView, { data }))));
  return { c: open.container, last: (kind) => log.filter(([k]) => k === kind).at(-1)?.[1] };
}
const status = (c) => textOf(c.querySelector(".selection-text"));
const card = (c, name) => c.querySelector(`svg[data-name="${name}"]`).closest("[data-species]");
/** Der Koeffizient, der im Bild vor dem Stoff steht; nichts heißt 1. */
const drawnCoefficient = (c, name) => {
  const before = card(c, name).previousElementSibling;
  return before?.hasAttribute("data-coefficient") ? Number(before.textContent) : 1;
};

test("Klick auf den Stoff oder sein Knopf: Name, Rolle, Koeffizient; ein zweiter Klick löst", async () => {
  const { c, last } = mount(BALANCED);
  await click(card(c, "oxygen").querySelector("svg"));
  assert.equal(status(c), "oxygen · reactant · coefficient 5");
  assert.ok(card(c, "oxygen").hasAttribute("data-picked"));
  await click(buttonByText(c, "Explain its role"));
  assert.match(last("message"), /propane \+ 5 oxygen → 3 carbon dioxide \+ 4 water/);
  assert.match(last("message"), /oxygen is a reactant with the coefficient 5/);
  assert.match(last("context"), /oxygen, reactant, coefficient 5/);
  await click(buttonByText(c, "water"));
  assert.equal(status(c), "water · product · coefficient 4");
  await click(card(c, "water"));
  assert.match(status(c), /^Pick a compound/);
  assert.equal(c.querySelector("[data-picked]"), null);
});

test("Apply coefficients und Undo: Die Auswahl bleibt, Satz und Zeile folgen dem Bild", async () => {
  const { c, last } = mount(PROPANE);
  const check = async (n) => {
    assert.equal(drawnCoefficient(c, "oxygen"), n);
    assert.equal(status(c), `oxygen · reactant · coefficient ${n}`);
    await click(buttonByText(c, "Explain its role"));
    assert.match(last("message"), new RegExp(`oxygen is a reactant with the coefficient ${n}\\b`));
  };
  await click(buttonByText(c, "oxygen"));
  await check(1);
  assert.match(last("message"), /not balanced/);
  await click(buttonByText(c, "Apply coefficients"));
  await check(5);
  assert.doesNotMatch(last("message"), /not balanced/);
  await click(buttonByText(c, "Undo"));
  await check(1);
});

test("Draw this compound: mit der Eingabe, wenn sie anders heißt; gehostet nur mit generate_molecule", async () => {
  const { c, last } = mount(PROPANE);
  await click(buttonByText(c, "oxygen"));
  await click(buttonByText(c, "Draw this compound"));
  assert.equal(last("message"), "Draw oxygen (O=O).");
  await click(buttonByText(c, "propane"));
  await click(buttonByText(c, "Draw this compound"));
  assert.equal(last("message"), "Draw propane.");
  open.unmount();
  for (const [remoteTools, there] of [[["generate_reaction"], false], [["generate_reaction", "generate_molecule"], true]]) {
    const { c: hosted } = mount({ ...PROPANE, remote: true, remoteTools });
    await click(buttonByText(hosted, "oxygen"));
    assert.equal(Boolean(buttonByText(hosted, "Draw this compound")), there);
    if (!there) open.unmount();
  }
});

test("Retrosynthese: Zielmolekül und Vorstufe statt Edukt und Produkt", async () => {
  const { c } = mount({ ...BALANCED, arrow: "retro" });
  await click(buttonByText(c, "propane"));
  assert.equal(status(c), "propane · target · coefficient 1");
  await click(buttonByText(c, "water"));
  assert.equal(status(c), "water · precursor · coefficient 4");
});

test("Zweimal derselbe Name sind zwei Stoffe; Fremdtext bleibt Text", async () => {
  const evil = '<img src=x onerror="alert(1)">';
  const { c } = mount({ ...BALANCED, reactants: [mol("a"), { ...mol("a"), svg: "" }], products: [{ svg: "", name: evil, coefficient: 1 }] });
  const twins = [...c.querySelectorAll(".select-chip")].filter((b) => b.textContent === "a");
  await click(twins[1]);
  assert.deepEqual(twins.map((b) => b.getAttribute("aria-pressed")), ["false", "true"]);
  await click(buttonByText(c, evil));
  assert.equal(c.querySelector("img"), null);
  assert.ok(status(c).startsWith(evil));
});

test("Zwei Isomere mit derselben Summenformel: Zeile, Satz und Kontext nennen die Eingabe", async () => {
  const { c, last } = mount({ ...BALANCED, products: [mol("C₄H₈"), mol("C₄H₈")], request: { reactants: ["propane", "O=O"], products: ["C=CCC", "CC=CC"] } });
  const twins = [...c.querySelectorAll(".select-chip")].filter((b) => b.textContent === "C₄H₈");
  for (const [i, smiles] of ["C=CCC", "CC=CC"].entries()) {
    await click(twins[i]);
    assert.equal(status(c), `C₄H₈ (${smiles}) · product · coefficient 1`);
    await click(buttonByText(c, "Explain its role"));
    assert.ok(last("message").includes(`It was entered as ${smiles}.`), last("message"));
    assert.ok(last("context").includes(`It was entered as ${smiles}.`), last("context"));
  }
});

test("Ein Schweratom als SMILES: Der Server lässt die Beschriftung leer, der Knopf nennt trotzdem die Formel", async () => {
  const inputs = ["O", "N", "Cl", "[OH-]", "[NH4+]", "[Ca+2]", "C", "[13CH4]"];
  const { c } = mount({ ...BALANCED, reactants: inputs.map(() => mol("")), products: [], request: { reactants: inputs, products: [] } });
  assert.deepEqual([...c.querySelectorAll(".select-chip")].map((b) => b.textContent), ["H₂O", "NH₃", "HCl", "OH⁻", "NH₄⁺", "Ca²⁺", "CH₄", "[13CH4]"]);
});

test("Einzelnes Atom aus SMILES: Eine Ladung 0 ist keine Ladung", async () => {
  const names = (inputs) => listSpecies({ reactants: inputs.map(() => ({ name: "" })), products: [], request: { reactants: inputs } }).map((s) => s.name);
  assert.deepEqual(names(["[NH3+0]", "[OH2-0]", "[Na+0]"]), ["NH₃", "H₂O", "Na"]);
  assert.deepEqual(names(["[NH4+]", "[OH-]", "[Ca+2]", "[OH2]"]), ["NH₄⁺", "OH⁻", "Ca²⁺", "H₂O"]);
});
