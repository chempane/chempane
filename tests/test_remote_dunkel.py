"""Dunkelmodus der gehosteten Zeichnung (11.12.2026).

Das Panel färbt RDKit-Zeichnungen im Dunkelmodus per CSS um (ui/src/styles.css): die Selektoren
lesen die Farbe am Element — `style*="stroke:#…"` für Bindungen, das Attribut `fill="#…"` für
Atomsymbole. `compact_svg` (remote_budget) hebt gleiche Stile aufeinanderfolgender Pfade auf eine
Gruppe. Dieser Test hält ohne Browser fest, dass danach jede Farbe, die ein Selektor in der rohen
Zeichnung erreicht, auch in der kompakten erreicht wird — an dem Element, das sie trägt (Pfad oder
Gruppe), in derselben Form (Stil oder Attribut), in beiden Theme-Zweigen.

Die gerenderte Probe dazu (Chromium, Pixelvergleich roh gegen kompakt, hell und dunkel) ist
ui/src/utils/darkMode.e2e.mjs.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from lxml import etree

from chempane import remote, remote_budget

CSS = (Path(__file__).resolve().parents[1] / "chempane" / "ui" / "src" / "styles.css").read_text(encoding="utf-8")
_SVG = "{http://www.w3.org/2000/svg}"

# Eine Regel des Dunkelmodus: Theme-Zweig, Elemente, Form (style*= oder Attribut), Eigenschaft, Farbe.
_REGEL = re.compile(
    r'(:root(?:\[data-theme="dark"\]|:not\(\[data-theme="light"\]\))) svg:not\(\.scope-svg svg\) '
    r'(:is\([a-z, ]+\)|[a-z]+)\[(style\*|fill|stroke)="(?:(fill|stroke):)?(#[0-9A-Fa-f]{6})"\]'
)


def _regeln() -> dict[str, set[tuple[str, str, str, str]]]:
    """Je Theme-Zweig die Menge (Element, Form, Eigenschaft, Farbe), die ein Selektor erreicht."""
    out: dict[str, set] = {}
    for zweig, elemente, form, eigenschaft, farbe in _REGEL.findall(CSS):
        namen = re.findall(r"[a-z]+", elemente.removeprefix(":is")) if elemente.startswith(":is") else [elemente]
        if form == "style*":
            art, prop = "style", eigenschaft
        else:
            art, prop = "attr", form
        for name in namen:
            out.setdefault(zweig, set()).add((name, art, prop, farbe.upper()))
    return out


REGELN = _regeln()


def _deklariert(el, prop: str) -> tuple[str, str] | None:
    """(Form, Farbe), wenn das Element `prop` selbst setzt — im style oder als Attribut."""
    for teil in (el.get("style") or "").split(";"):
        if ":" in teil:
            k, v = (x.strip() for x in teil.split(":", 1))
            if k == prop:
                return "style", v.upper()
    if el.get(prop) is not None:
        return "attr", el.get(prop).upper()
    return None


def _erreicht(svg: str, zweig: str) -> list[tuple]:
    """Je gemaltem Element und Eigenschaft: die wirksame Farbe und ob ein Selektor sie umfärbt.

    Umgefärbt wird am Element, das die Farbe deklariert (es selbst oder der nächste Vorfahr):
    trifft der Selektor dort, erben die Kinder den neuen Wert.
    """
    wurzel = etree.fromstring(re.sub(r"^<\?xml[^>]*\?>", "", svg.strip()).encode())
    out = []

    def gehen(el, kette):
        tag = el.tag.replace(_SVG, "") if isinstance(el.tag, str) else ""
        kette = [*kette, el]
        if tag in ("path", "text", "ellipse", "rect", "circle", "line", "polygon"):
            for prop in ("stroke", "fill"):
                for träger in reversed(kette):
                    dekl = _deklariert(träger, prop)
                    if dekl:
                        art, farbe = dekl
                        name = träger.tag.replace(_SVG, "")
                        out.append((tag, prop, farbe, (name, art, prop, farbe) in REGELN[zweig]))
                        break
                else:
                    out.append((tag, prop, "", False))
        for kind in el:
            gehen(kind, kette)

    gehen(wurzel, [])
    return out


ZEICHNUNGEN = {
    "Aspirin": {"name_or_smiles": "CC(=O)Oc1ccccc1C(=O)O"},
    "Atorvastatin All H": {
        "name_or_smiles": "CC(C)c1c(C(=O)Nc2ccccc2)c(-c2ccccc2)c(-c2ccc(F)cc2)n1CC[C@@H](O)C[C@@H](O)CC(=O)O",
        "view": "all_h",
    },
    # N, O, S, Cl, F, Br, P, I und ein Keil an einem Heteroatom.
    "Heteroatome": {"name_or_smiles": "N[C@@H](F)S(=O)(=O)c1c(I)c(Cl)c(F)c(Br)c1CP(=O)(O)O"},
    "Kürzel (#191919)": {"name_or_smiles": "CC(C)(C)OC(=O)N[C@@H](C)C(=O)O", "abbreviate_groups": True},
    "Glucose Haworth": {"name_or_smiles": "OC[C@H]1OC(O)[C@H](O)[C@@H](O)[C@@H]1O", "view": "haworth"},
    "Ladungen grayscale": {"name_or_smiles": "[NH3+]CC([O-])=O", "render_style": "grayscale"},
}


def test_css_hat_beide_theme_zweige_mit_denselben_regeln():
    assert set(REGELN) == {':root[data-theme="dark"]', ':root:not([data-theme="light"])'}
    a, b = REGELN.values()
    assert a == b
    # Jede Elementfarbe hat beide Formen: Bindung (stroke im style) und Symbol (fill-Attribut).
    for farbe in ("#000000", "#191919", "#FF0000", "#0000FF", "#CCCC00", "#00CC00", "#33CCCC", "#A52A2A",
                  "#FF7F00", "#A020F0", "#7F4C19", "#A01EEF"):
        assert ("path", "style", "stroke", farbe) in a, farbe
        assert ("path", "attr", "fill", farbe) in a, farbe


@pytest.mark.parametrize("fall", list(ZEICHNUNGEN))
@pytest.mark.parametrize("zweig", sorted(REGELN))
def test_kompakte_zeichnung_wird_genauso_umgefaerbt(fall, zweig):
    data = remote.remote_generate_molecule(**ZEICHNUNGEN[fall]).model_dump(mode="json")
    roh = data["viewSvg"] or data["svg"]
    kompakt = remote_budget.compact_svg(roh)
    vorher, nachher = _erreicht(roh, zweig), _erreicht(kompakt, zweig)
    assert any(r[3] for r in vorher), "die rohe Zeichnung muss etwas Umfärbbares enthalten"
    fehlt = sorted({(t, p, f) for (t, p, f, ok), (_, _, _, ok2) in zip(vorher, nachher, strict=True) if ok and not ok2})
    neu = sorted({(t, p, f) for (t, p, f, ok), (_, _, _, ok2) in zip(vorher, nachher, strict=True) if ok2 and not ok})
    assert not fehlt, f"{fall}: nach der Kompaktierung nicht mehr umgefärbt: {fehlt}"
    assert not neu, f"{fall}: nach der Kompaktierung zusätzlich umgefärbt: {neu}"


def test_stereo_auswahl_wird_genauso_umgefaerbt():
    data = remote.remote_generate_molecule(name_or_smiles="CC(N)C(Cl)O", stereo_variants=True).model_dump(mode="json")
    assert data["candidates"]
    for kandidat in data["candidates"]:
        for zweig in REGELN:
            vorher = _erreicht(kandidat["svg"], zweig)
            nachher = _erreicht(remote_budget.compact_svg(kandidat["svg"]), zweig)
            assert [r[3] for r in vorher] == [r[3] for r in nachher]
