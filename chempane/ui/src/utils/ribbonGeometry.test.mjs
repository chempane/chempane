// Bandform des gehosteten Panels gegen chempane/protein_cartoon.py (Werte: scripts/ribbon_fixture.py)
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { create } from "../protein/ribbonEngine.js";
import { buildMesh, buildTube } from "../protein/ribbonGeometry.js";

const F = JSON.parse(readFileSync(new URL("./__fixtures__/ribbon.json", import.meta.url), "utf8"));

function near(got, want, name) {
  assert.equal(got.length, want.length, name);
  got.forEach((row, i) => row.forEach((v, k) => assert.ok(Math.abs(v - want[i][k]) < 2e-3, `${name}[${i}][${k}]: ${v} statt ${want[i][k]}`)));
}

test("Band, Pfeil und Röhre stimmen mit der Python-Zeichnung überein", () => {
  const tube = buildTube(F.ca, F.o, F.ss, 6);
  near(tube.centers, F.centers, "centers");
  near(tube.dims, F.dims, "dims");
  near(tube.sides, F.sides, "sides");
  assert.deepEqual(tube.residue, F.residue);
});

test("Netz: Vorderseiten zeigen nach außen, keine ungültigen Werte", () => {
  const seg = { ca: F.ca, o: F.o, ss: F.ss };
  for (const trace of [false, true]) {
    const { positions: p, normals: n, index, owner } = buildMesh([seg, { ca: [[0, 0, 0]], o: [null], ss: "C" }], { trace });
    assert.ok(p.every(Number.isFinite) && n.every(Number.isFinite));
    assert.equal(owner.length / 2, p.length / 3);
    assert.ok(Math.max(...index) < p.length / 3);
    let wrong = 0, faces = 0;
    for (let t = 0; t < index.length; t += 3) {
      const [a, b, c] = [index[t], index[t + 1], index[t + 2]].map((v) => [p[3 * v], p[3 * v + 1], p[3 * v + 2]]);
      const u = b.map((v, k) => v - a[k]), w = c.map((v, k) => v - a[k]);
      const f = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]];
      if (Math.hypot(...f) < 1e-3) continue;
      faces++;
      const m = index[t];
      if (f[0] * n[3 * m] + f[1] * n[3 * m + 1] + f[2] * n[3 * m + 2] < 0) wrong++;
    }
    assert.ok(faces > 1000 && wrong / faces < 0.01, `${wrong} von ${faces} Flächen verkehrt herum`);
  }
});

test("ohne O-Atome entsteht trotzdem ein gültiges Band", () => {
  const tube = buildTube(F.ca, F.ca.map(() => null), F.ss, 6);
  assert.ok(tube.sides.flat().every(Number.isFinite));
});

test("nur einzelne Reste: der Zeichner lehnt ab, damit die Spur stehen bleibt", async () => {
  const segs = [{ chain: { id: "A" }, seq0: 1, ca: [[0, 0, 0]], o: [null], ss: "C" }];
  await assert.rejects(create(null, { segs, frame: { cx: 0, cy: 0, halfW: 5, halfH: 5 }, colors: new Map() }), /no ribbon/);
});
