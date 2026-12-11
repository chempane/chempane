// Gehostet und groß (chempane/remote_budget.py, 11.12.2026): der Server verkleinert ein
// Ergebnis stufenweise, damit es unter Desktops Grenze bleibt. Das Panel darf dabei nie leer
// bleiben und muss sagen, was fehlt: die Skelettformel hinter einer Ansicht holt der 2D-Knopf
// nach, ein Hinweis des Servers (`message`) steht unter der Zeichnung, und eine verweigerte
// Ansicht zeigt den Satz des Servers statt „erneut klicken“.
import test from "node:test";
import assert from "node:assert/strict";
import React, { act } from "react";
import MoleculeView, { VIEW_LOAD_ERROR } from "../MoleculeView.jsx";
import { AppContext } from "../AppContext.js";
import { buttonByText, click, render, textOf } from "./harness.mjs";
import { MOLECULE } from "./fixtures.mjs";

const ALL_H_SVG = "<svg xmlns='http://www.w3.org/2000/svg' data-test='all-h' viewBox='0 0 10 10'><path d='M1 1l2 2'/></svg>";
const VIEW_REQUEST = { name_or_smiles: "CC(=O)Oc1ccccc1C(=O)O" };
const ATOMS_LEFT_OUT = "This structure is too large for the interactive drawing here: the picture is complete, "
  + "but hovering atoms and marking functional groups in it are off.";
const VIEW_TOO_LARGE = "The All H drawing of this structure is too large to show here (180,000 characters); "
  + "the skeletal formula is shown instead.";

const REMOTE = { ...MOLECULE, remote: true, views: ["all_h"], viewRequest: VIEW_REQUEST, files: {}, message: "" };
// Stufe „Skelettformel per Klick“: angefordert war All H, die Skelettformel fehlt.
const OHNE_2D = { ...REMOTE, svg: "", atoms: [], initialView: "all_h", viewSvg: ALL_H_SVG, viewAtoms: MOLECULE.atoms };

function mount(data, callServerTool) {
  const calls = [];
  const app = {
    callServerTool: async (req) => {
      calls.push(req);
      return callServerTool(req);
    },
  };
  const view = render(React.createElement(AppContext.Provider, { value: app },
    React.createElement(MoleculeView, { data })));
  return { ...view, calls };
}

const result = (payload) => ({ structuredContent: payload, content: [{ type: "text", text: JSON.stringify(payload) }] });
// Antworten des Servers kommen asynchron: erst nach act() sind die Folge-Renders da.
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const drawing = (container) => container.querySelector(".structure-canvas .structure-drawing svg");

test("fehlt die Skelettformel hinter einer Ansicht, holt 2D sie nach und zeigt sie", async () => {
  const { container, calls, unmount } = mount(OHNE_2D, async () => result({ ...REMOTE, initialView: "", viewSvg: "" }));
  try {
    assert.equal(drawing(container)?.getAttribute("data-test"), "all-h", "Start auf der angeforderten Ansicht");
    await click(buttonByText(container, "2D"));
    await settle();
    assert.deepEqual(calls.map((c) => c.arguments), [VIEW_REQUEST], "2D fragt ohne view= nach");
    assert.ok(drawing(container), "Skelettformel nach dem Klick sichtbar");
    assert.notEqual(drawing(container).getAttribute("data-test"), "all-h");
    // Einmal geholt ist geholt.
    await click(buttonByText(container, "All H"));
    await click(buttonByText(container, "2D"));
    assert.equal(calls.length, 1);
  } finally {
    unmount();
  }
});

test("der Lernmodus holt eine fehlende Skelettformel ebenfalls nach", async () => {
  const { container, calls, unmount } = mount(OHNE_2D, async () => result({ ...REMOTE, initialView: "", viewSvg: "" }));
  try {
    await click(buttonByText(container, "Study"));
    await settle();
    assert.equal(calls.length, 1);
    assert.ok(container.querySelector(".structure-drawing svg"), "Lernmodus ohne Zeichnung");
  } finally {
    unmount();
  }
});

test("ein Hinweis des Servers steht unter der Zeichnung", () => {
  const data = { ...REMOTE, atoms: [], message: ATOMS_LEFT_OUT };
  const { container, unmount } = mount(data, async () => assert.fail("kein Aufruf erwartet"));
  try {
    assert.ok(drawing(container), "Zeichnung bleibt");
    assert.match(textOf(container), /hovering atoms and marking functional groups in it are off/);
  } finally {
    unmount();
  }
});

test("Ansicht zu groß: Skelettformel mit Begründung, kein leeres Panel", () => {
  const data = { ...REMOTE, message: VIEW_TOO_LARGE };
  const { container, unmount } = mount(data, async () => assert.fail("kein Aufruf erwartet"));
  try {
    assert.ok(drawing(container));
    assert.match(textOf(container), /All H drawing of this structure is too large/);
  } finally {
    unmount();
  }
});

test("lokale Payloads ohne message zeigen keinen neuen Hinweis", () => {
  const { container, unmount } = mount({ ...MOLECULE }, async () => assert.fail("kein Aufruf erwartet"));
  try {
    assert.equal(container.querySelector(".panel-note"), null);
  } finally {
    unmount();
  }
});

test("verweigert der Server eine angeklickte Ansicht, steht sein Satz da und es gibt keinen Neuversuch", async () => {
  const { container, calls, unmount } = mount(REMOTE, async () => result({ ...REMOTE, message: VIEW_TOO_LARGE }));
  try {
    await click(buttonByText(container, "All H"));
    await settle();
    const text = textOf(container);
    assert.match(text, /All H drawing of this structure is too large/);
    assert.ok(!text.includes(VIEW_LOAD_ERROR), "kein „erneut klicken“ bei einer begründeten Absage");
    assert.ok(drawing(container), "die Skelettformel bleibt stehen");
    await click(buttonByText(container, "All H"));
    assert.equal(calls.length, 1, "eine begründete Absage fragt nicht noch einmal");
  } finally {
    unmount();
  }
});

test("eine Ablehnung (isError) zeigt die Meldung des Servers", async () => {
  const refusal = "This structure is too large to draw here (300,000 characters; the limit is 110,000). "
    + "Try a smaller molecule or another view, or install chempane locally, which has no such limit.";
  const { container, unmount } = mount(REMOTE, async () => ({
    isError: true, content: [{ type: "text", text: `Error executing tool generate_molecule: ${refusal}` }] }));
  try {
    await click(buttonByText(container, "All H"));
    await settle();
    assert.match(textOf(container), /too large to draw here/);
    assert.ok(drawing(container));
  } finally {
    unmount();
  }
});

test("eine verkleinerte Ansicht trägt ihren Hinweis mit", async () => {
  const { container, unmount } = mount(REMOTE, async () => result({
    ...REMOTE, initialView: "all_h", viewSvg: ALL_H_SVG, viewAtoms: [], svg: "", atoms: [], message: ATOMS_LEFT_OUT }));
  try {
    await click(buttonByText(container, "All H"));
    await settle();
    assert.equal(drawing(container)?.getAttribute("data-test"), "all-h");
    assert.match(textOf(container), /hovering atoms and marking functional groups in it are off/);
    await click(buttonByText(container, "2D"));
    assert.doesNotMatch(textOf(container), /hovering atoms/, "der Hinweis gilt der Ansicht, nicht der Skelettformel");
  } finally {
    unmount();
  }
});

// Fund 11.12.2026: Ein zweiter Klick auf den gedrückten Ansichtsknopf führt zur Skelettformel
// zurück. Fehlt sie (Stufe „Skelettformel per Klick“), muss dieser Weg sie genauso nachladen wie
// der 2D-Knopf — sonst steht „No structure available“ da und der Server wird nie gefragt.
test("Abwählen der angeforderten Ansicht holt die fehlende Skelettformel nach", async () => {
  const { container, calls, unmount } = mount(OHNE_2D, async () => result({ ...REMOTE, initialView: "", viewSvg: "" }));
  try {
    assert.equal(drawing(container)?.getAttribute("data-test"), "all-h");
    await click(buttonByText(container, "All H"));
    await settle();
    assert.deepEqual(calls.map((c) => c.arguments), [VIEW_REQUEST], "der Rückweg fragt ohne view= nach");
    assert.ok(drawing(container), "Skelettformel nach dem Abwählen sichtbar");
    assert.notEqual(drawing(container).getAttribute("data-test"), "all-h");
    assert.doesNotMatch(textOf(container), /No structure available/);
  } finally {
    unmount();
  }
});

const CONFORMER = {
  type: "molecule3d", name: "Aspirin",
  atoms: [{ symbol: "C", x: 0, y: 0, z: 0 }, { symbol: "O", x: 1.2, y: 0, z: 0 }],
  bonds: [{ a: 0, b: 1, order: 2 }],
  files: {},
};

test("scheitert das Nachladen, holt der Weg aus 3D zurück zur Skelettformel sie erneut", async () => {
  let skeletalCalls = 0;
  const data = { ...OHNE_2D, remoteTools: ["generate_molecule", "generate_3d"] };
  const { container, calls, unmount } = mount(data, async (req) => {
    if (req.name === "generate_3d") return result(CONFORMER);
    skeletalCalls += 1;
    if (skeletalCalls === 1) throw new Error("Netz weg");
    return result({ ...REMOTE, initialView: "", viewSvg: "" });
  });
  try {
    await click(buttonByText(container, "2D"));
    await settle();
    assert.match(textOf(container), /could not be loaded/, "der erste Versuch scheitert sichtbar");
    await click(buttonByText(container, "3D"));
    await settle();
    await click(buttonByText(container, "3D"));
    await settle();
    assert.equal(skeletalCalls, 2, "zurück aus 3D fragt erneut nach der Skelettformel");
    assert.deepEqual(calls.filter((c) => c.name === "generate_molecule").map((c) => c.arguments), [VIEW_REQUEST, VIEW_REQUEST]);
    assert.ok(drawing(container), "Skelettformel sichtbar");
    assert.doesNotMatch(textOf(container), /No structure available|could not be loaded/);
  } finally {
    unmount();
  }
});
