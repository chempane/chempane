"""Vergleichswerte der Bandform aus protein_cartoon.py für ui/src/utils/ribbonGeometry.test.mjs."""

import json
import math
from pathlib import Path

import numpy as np

from chempane.protein_cartoon import build_tube

ZIEL = Path(__file__).parent.parent / "chempane/ui/src/utils/__fixtures__/ribbon.json"


def main() -> None:
    # Schleife, Helix, Schleife, Strang mit Pfeil, Schleife; ein Rest ohne O
    ss = "CC" + "H" * 9 + "CCC" + "E" * 6 + "CC"
    ca, o = [], []
    for i in range(len(ss)):
        if i < 12:
            a = math.radians(100 * i)
            ca.append([2.3 * math.cos(a), 2.3 * math.sin(a), 1.5 * i])
            o.append([2.6 * math.cos(a + 0.3), 2.6 * math.sin(a + 0.3), 1.5 * i + 2.2])
        else:
            k = i - 12
            z = (-1) ** k
            ca.append([4.0 + 3.3 * k, 0.8 * z, 18.0 + 0.4 * k])
            o.append([4.5 + 3.3 * k, 0.8 * z + 0.4, 18.0 + 0.4 * k + 2.2 * z])
    ca, o = np.round(ca, 1), np.round(o, 1)
    o[13] = np.nan
    tube = build_tube(ca, o, ss, 6)
    ZIEL.write_text(json.dumps({
        "ss": ss, "ca": ca.tolist(), "o": [None if np.isnan(p).any() else p.tolist() for p in o],
        "centers": tube.centers.round(4).tolist(), "sides": tube.sides.round(4).tolist(),
        "dims": np.stack([tube.width, tube.thickness, tube.exponent], axis=1).round(4).tolist(),
        "residue": tube.residue.tolist(),
    }) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
