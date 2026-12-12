"""Diagramm-Werkzeuge unter gleichzeitigen Aufrufen.

Das MCP-SDK führt synchrone Werkzeuge in Worker-Threads aus (anyio.to_thread), der gehostete
Server lässt vier Aufrufe zugleich zu. matplotlibs Mathtext-Parser ist nicht threadsicher: im
Lasttest vom 12.12.2026 scheiterten 16 % der Energieprofile und 10 % der Dosis-Wirkungs-Kurven
mit `ParseException`, sobald mehrere Diagramme zugleich gezeichnet wurden
(plans/belege/lasttest-2026-12-12/). Jedes Zeichnen läuft deshalb hinter `plot_lock.serial`.
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

import pytest

from chempane import remote

FAELLE = {
    "generate_energy_profile": (remote.remote_generate_energy_profile, {"energies": [0, 85, -40]}),
    "generate_dose_response": (
        remote.remote_generate_dose_response,
        {"ec50": 10, "unit": "nM", "antagonist_concentration": 100, "antagonist_kb": 10, "drug": "Agonist"},
    ),
    "generate_titration_curve": (
        remote.remote_generate_titration_curve,
        {"substance": "Acetic acid", "pka_values": [4.76], "c_acid": 0.1, "v_acid_ml": 25, "c_titrant": 0.1},
    ),
}


def _ohne_zufall(svg: str) -> str:
    """matplotlib schreibt in jedes SVG das Datum und zufällige IDs (clipPath, Marker) — auch nacheinander."""
    svg = re.sub(r"<dc:date>[^<]*</dc:date>", "", svg)
    return re.sub(r"\b[a-z][0-9a-f]{10}\b", "ID", svg)


def test_gleichzeitige_diagramme_scheitern_nicht_und_sind_gleich():
    """8 Threads, 120 Aufrufe gemischt: kein Fehler, und jedes Werkzeug liefert jedes Mal dieselbe Zeichnung."""
    auftraege = [name for _ in range(40) for name in FAELLE]

    def einer(name: str):
        fn, kwargs = FAELLE[name]
        try:
            return name, fn(**kwargs).model_dump(mode="json")["svg"], None
        except Exception as exc:  # der Befund ist die Fehlerquote, also sammeln statt abbrechen
            return name, None, f"{type(exc).__name__}: {str(exc)[:80]}"

    with ThreadPoolExecutor(max_workers=8) as pool:
        ergebnisse = list(pool.map(einer, auftraege))

    fehler = [(name, err) for name, _, err in ergebnisse if err]
    assert not fehler, f"{len(fehler)} von {len(ergebnisse)} Aufrufen gescheitert, z. B. {fehler[0]}"
    for name in FAELLE:
        bilder = {_ohne_zufall(svg) for n, svg, _ in ergebnisse if n == name}
        assert len(bilder) == 1, f"{name}: {len(bilder)} verschiedene Zeichnungen für dieselbe Eingabe"


@pytest.mark.parametrize("name", list(FAELLE))
def test_einzelaufruf_liefert_eine_zeichnung(name):
    fn, kwargs = FAELLE[name]
    assert fn(**kwargs).model_dump(mode="json")["svg"].lstrip().startswith("<")


# Module, die mit matplotlib zeichnen. `render_scope_svg` zeichnet nur mit RDKit und bleibt frei.
ZEICHENMODULE = ("energy_profile", "pk_plots", "ph_plots", "spectrum", "tlc", "calibration_plot", "scope",
                 "igg_scheme", "protein_render")
OHNE_MATPLOTLIB = {("scope", "render_scope_svg")}


def test_jede_zeichenfunktion_laeuft_hinter_der_sperre():
    """Der Thread-Test oben fährt drei Werkzeuge; hier steht, dass keine Zeichenfunktion die Sperre verliert."""
    import importlib

    gefunden = 0
    for modul in ZEICHENMODULE:
        mod = importlib.import_module(f"chempane.{modul}")
        for name, fn in vars(mod).items():
            eigen = callable(fn) and getattr(fn, "__module__", "") == mod.__name__
            if not eigen or not name.startswith("render_") or (modul, name) in OHNE_MATPLOTLIB:
                continue
            gefunden += 1
            assert hasattr(fn, "__wrapped__"), f"{modul}.{name} zeichnet ohne plot_lock.serial"
    assert gefunden >= 18
