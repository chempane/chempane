// W24: Abstand, Winkel und Torsionswinkel aus den Koordinaten des 3D-Konformers, gegen RDKit gerechnet
// (rdMolTransforms auf denselben Koordinaten; scripts-frei erzeugt, siehe __fixtures__/konformere.json).
import assert from "node:assert/strict";
import { test } from "node:test";
import { readFileSync } from "node:fs";
import { atomLabel, atomStatus, measure, pickAtom } from "./measure3d.js";
import { atoms3dFollowUps } from "./followUps.js";

const CASES = JSON.parse(readFileSync(new URL("./__fixtures__/konformere.json", import.meta.url), "utf8"));
const number = (text) => Number(text.replace("−", "-").replace(/[^\d.-]/g, ""));
const turned = (atoms, a, b) => atoms.map((p) => {
  const x = p.x * Math.cos(a) + p.z * Math.sin(a), z = -p.x * Math.sin(a) + p.z * Math.cos(a);
  return { ...p, x, y: p.y * Math.cos(b) - z * Math.sin(b), z: p.y * Math.sin(b) + z * Math.cos(b) };
});

for (const { name, atoms, values } of CASES) {
  test(`${name}: ${values.length} Werte wie RDKit, gedreht dieselben`, () => {
    assert.ok(values.length > 0);
    for (const { ids, value } of values) {
      for (const list of [atoms, turned(atoms, 1.1, -0.7)]) {
        const got = measure(list, ids);
        const digits = ids.length === 2 ? 2 : 1;
        let off = Math.abs(number(got.value) - value);
        if (ids.length === 4) off = Math.min(off, 360 - off); // −180 und 180 sind dieselbe Lage
        assert.ok(off <= 0.5 * 10 ** -digits + 1e-6, `${name} ${ids}: ${got.value} statt ${value}`);
      }
    }
  });
}

test("Torsion: drei Atome auf einer Linie haben keinen Wert, 180° steht ohne Vorzeichen", () => {
  const line = [0, 1, 2.2, 3.2].map((x) => ({ symbol: "C", x, y: 0, z: 0 }));
  assert.equal(measure(line, [0, 1, 2, 3]).value, "");
  assert.match(measure(line, [0, 1, 2, 3]).status, /not defined/);
  const flat = [[0, 1], [0, 0], [1, 0], [1, -1]].map(([x, y]) => ({ symbol: "C", x, y, z: 0 }));
  assert.equal(measure(flat, [0, 1, 2, 3]).value, "180.0°");
});

test("weniger als zwei Atome und unbekannte Nummern ergeben keinen Wert", () => {
  const two = [{ symbol: "O", x: 0, y: 0, z: 0 }, { symbol: "H", x: 1, y: 0, z: 0 }];
  assert.equal(measure(two, [0]), null);
  assert.equal(measure(two, [0, 7]), null);
});

test("Auswahl: erneut antippen nimmt heraus, ein fünftes Atom beginnt neu", () => {
  assert.deepEqual(pickAtom([], 3), [3]);
  assert.deepEqual(pickAtom([3, 1], 3), [1]);
  assert.deepEqual(pickAtom([0, 1, 2, 3], 9), [9]);
});

test("Atome heißen wie im Molekül-Panel, ab 1 gezählt, mit ihren Wasserstoffen", () => {
  const data = { atoms: [{ symbol: "C" }, { symbol: "O" }, { symbol: "H" }, { symbol: "H" }, { symbol: "H" }, { symbol: "H" }],
    bonds: [[0, 1], [0, 2], [0, 3], [0, 4], [1, 5]].map(([a, b]) => ({ a, b, order: 1 })) };
  assert.equal(atomLabel(data, 1), "O2");
  assert.equal(atomStatus(data, 0), "C1 · carbon (CH3), bonded to O2, H3, H4, H5");
  assert.equal(atomStatus(data, 5), "H6 · hydrogen, bonded to O2");
});

// Der Server legt getrennte Teilchen beide in den Ursprung: „Na–Cl 0.00 Å“ wäre erfunden.
test("getrennte Teilchen haben keinen Abstand zueinander, fehlende Koordinaten keinen Wert", () => {
  const at = (symbol, x, z = 0) => ({ symbol, x, y: 0, z });
  const salt = { name: "salt", atoms: [at("Na", 0), at("Cl", 0)], bonds: [] };
  const got = measure(salt.atoms, [0, 1], salt);
  assert.equal(got.value, "");
  assert.match(got.status, /Na1–Cl2 · distance not defined, .*separate/);
  const [first] = atoms3dFollowUps(salt, [0, 1], got);
  assert.match(first.text, /separate/);
  assert.doesNotMatch(first.text, /0\.00|one line/);
  const chain = { atoms: [at("C", 0), at("C", 1.5), at("C", 3), at("O", 9)], bonds: [{ a: 0, b: 1 }, { a: 1, b: 2 }] };
  assert.equal(measure(chain.atoms, [0, 2], chain).value, "3.00 Å");
  assert.equal(measure(chain.atoms, [0, 2, 3], chain).value, "");
  assert.equal(measure([at("O", 0), { symbol: "H", x: 1, y: 0 }], [0, 1]), null);
});

// PubChem zählt Ringe nicht der Reihe nach: C1–C2–C3–C4 lief im Cyclohexan quer durch den Ring (−131°).
test("Winkel und Torsion quer zu den Bindungen sagen es in Zeile und Satz", () => {
  const { atoms } = CASES.find((c) => c.name === "cyclohexane");
  const data = { name: "cyclohexane", atoms, bonds: [[0, 1], [1, 2], [2, 3], [3, 4], [4, 5], [5, 0]].map(([a, b]) => ({ a, b })) };
  assert.doesNotMatch(measure(atoms, [0, 1, 2, 3], data).status, /not along bonds/);
  for (const ids of [[0, 2, 1, 3], [0, 2, 4]]) {
    const got = measure(atoms, ids, data);
    assert.match(got.status, / · not along bonds$/);
    assert.match(atoms3dFollowUps(data, ids, got)[0].text, /not all neighbours in this list are bonded/);
  }
});
