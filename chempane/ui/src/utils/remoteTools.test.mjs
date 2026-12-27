// Gehosteter Server mit CHEMPANE_REMOTE_TOOLS: Folge-Knöpfe, die ein Werkzeug voraussetzen,
// folgen der Werkzeugliste im Payload. Ohne Liste bleibt es beim bisherigen gehosteten Stand.
import assert from "node:assert/strict";
import { test } from "node:test";

import { canUseTool } from "./remoteTools.js";
import { batchFollowUps, mechanismFollowUps, moleculeFollowUps, reactionFollowUps } from "./followUps.js";

const ACID = { name: "Carbonsäure", atomIndices: [0, 1, 2], count: 1 };
const MECH = ["fischer_ester:acid"]; // followUpMechanisms, wie der lokale Server es für Essigsäure liefert
const ids = (actions) => actions.map((a) => a.id);

test("canUseTool: lokal alles, gehostet nur die gelisteten Werkzeuge", () => {
  assert.equal(canUseTool({}, "generate_3d"), true);
  assert.equal(canUseTool({ remote: true }, "generate_3d"), false);
  assert.equal(canUseTool({ remote: true, remoteTools: ["generate_molecule"] }, "generate_3d"), false);
  assert.equal(canUseTool({ remote: true, remoteTools: ["generate_molecule", "generate_3d"] }, "generate_3d"), true);
});

test("Molekül gehostet ohne Liste: nur Erklären und Quiz, wie bisher", () => {
  const actions = moleculeFollowUps({ name: "Aspirin", smiles: "CC(=O)O", groups: [ACID], mechanisms: MECH, remote: true });
  assert.deepEqual(ids(actions), ["explain", "quiz"]);
});

test("Molekül gehostet mit predict_spectrum: IR-Knopf, aber kein Mechanismus und kein Vergleich", () => {
  const actions = moleculeFollowUps({
    name: "Aspirin", smiles: "CC(=O)O", groups: [ACID], mechanisms: MECH, remote: true,
    remoteTools: ["generate_molecule", "generate_3d", "predict_spectrum"],
  });
  assert.deepEqual(ids(actions), ["explain", "ir", "quiz"]);
});

test("Molekül lokal: Mechanismus, IR und Vergleich unverändert", () => {
  const actions = moleculeFollowUps({ name: "Aspirin", smiles: "CC(=O)O", groups: [ACID], mechanisms: MECH });
  assert.deepEqual(ids(actions), ["explain", "mechanism", "ir", "compare", "quiz"]);
});

test("Reaktion gehostet: kein Mechanismus-Knopf ohne generate_mechanism", () => {
  const data = { name: "Fischer esterification", reactants: [{ name: "acetic acid" }], products: [{ name: "ester" }] };
  assert.ok(ids(reactionFollowUps(data)).includes("mechanism"));
  const hosted = { ...data, remote: true, remoteTools: ["generate_molecule", "generate_reaction"] };
  assert.deepEqual(ids(reactionFollowUps(hosted)), ["explain"]);
});

test("Mechanismus gehostet: Energieprofil nur mit generate_energy_profile", () => {
  const data = { name: "SN1", reaction_type: "sn1", steps: [{ label: "a" }], remote: true, remoteTools: [] };
  assert.ok(!ids(mechanismFollowUps(data, { mode: "overview", step: 0 })).includes("energy"));
  const withTool = { ...data, remoteTools: ["generate_energy_profile"] };
  assert.ok(ids(mechanismFollowUps(withTool, { mode: "overview", step: 0 })).includes("energy"));
});

test("Gehostet entscheidet die Freigabe am Substrat zusätzlich zur Werkzeugliste", () => {
  const reaction = {
    name: "SN2", reactants: [{ name: "H2" }, { name: "O2" }], products: [{ name: "water" }],
    remote: true, remoteTools: ["generate_reaction", "generate_mechanism"],
  };
  assert.deepEqual(ids(reactionFollowUps(reaction)), ["explain"]);
  assert.deepEqual(ids(reactionFollowUps({ ...reaction, followUpMechanisms: ["sn1"] })), ["explain"]);

  const mol = { name: "Bromoethane", remote: true, mechanisms: ["sn2", "e2"] };
  const enabled = { ...mol, remoteTools: ["generate_mechanism"] };
  assert.deepEqual(ids(moleculeFollowUps(enabled)), ["explain", "mechanism", "elimination", "quiz"]);
  assert.deepEqual(ids(moleculeFollowUps({ ...enabled, mechanisms: [] })), ["explain", "quiz"]);
  assert.deepEqual(ids(moleculeFollowUps({ ...mol, remoteTools: ["compare_molecules"] })), ["explain", "compare", "quiz"]);
});

test("Vergleich im Stapel gehostet nur für zwei Strukturen und mit Werkzeug", () => {
  const mols = ["CCO", "CCN", "CCC"].map((smiles) => ({ smiles }));
  const hosted = { remote: true, remoteTools: ["compare_molecules"] };
  assert.deepEqual(ids(batchFollowUps(mols, hosted)), ["groups", "quiz"]);
  assert.deepEqual(ids(batchFollowUps(mols.slice(0, 2), hosted)), ["compare", "groups", "quiz"]);
  assert.deepEqual(ids(batchFollowUps(mols.slice(0, 2), { remote: true })), ["groups", "quiz"]);
});
