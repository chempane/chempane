"""generate_molecule(highlight=…): eine bestellte Teilstruktur farbig markieren.

Die Atomindizes sind von Hand aus den SMILES abgelesen (Reihenfolge der Atome
im SMILES), nicht aus dem markierenden Code übernommen:

Aspirin  CC(=O)Oc1ccccc1C(=O)O     C0 C1 O2 O3 c4 c5 c6 c7 c8 c9 C10 O11 O12
          Ester = Methyl-C0, C1(=O2), O3, Aryl-C4 · Carbonsäure = C10, O11, O12
Ibuprofen CC(C)Cc1ccc(cc1)C(C)C(=O)O  Stereozentrum = C10 (CH an Ring, CH3, COOH)
"""

from __future__ import annotations

import io
import re
from pathlib import Path

import pytest
from rdkit import Chem
from rdkit.Chem.Draw import rdMolDraw2D

ASPIRIN = "CC(=O)Oc1ccccc1C(=O)O"
IBUPROFEN = "CC(C)Cc1ccc(cc1)C(C)C(=O)O"
ASPIRIN_ESTER = [0, 1, 2, 3, 4]
ASPIRIN_ACID = [10, 11, 12]


@pytest.fixture
def server(tmp_path, monkeypatch):
    import chempane.server as server

    for const in ("OUTPUT_DIR", "REACTION_DIR", "PLOT_DIR", "ANKI_DIR"):
        monkeypatch.setattr(server, const, tmp_path)
    monkeypatch.setattr(server, "_enrich_properties", lambda smiles: {})
    return server


# --- Was markiert wird ---------------------------------------------------------


def test_aspirin_ester_markiert_genau_die_estergruppe(server):
    hl = server.generate_molecule(ASPIRIN, highlight="ester").highlight
    assert hl is not None
    assert sorted(hl.atomIndices) == ASPIRIN_ESTER
    assert not set(hl.atomIndices) & set(ASPIRIN_ACID)
    assert hl.count == 1
    assert hl.label == "Ester"
    assert hl.group == "Ester"  # Servername der Gruppe: das Panel hält deren Chip fest


def test_gruppenname_ohne_ruecksicht_auf_schreibweise(server):
    hl = server.generate_molecule(ASPIRIN, highlight="  Carboxylic Acid ").highlight
    assert sorted(hl.atomIndices) == ASPIRIN_ACID
    assert hl.group == "Carbonsäure"
    assert hl.label == "Carboxylic acid"


def test_aromatischer_ring(server):
    hl = server.generate_molecule(ASPIRIN, highlight="aromatic ring").highlight
    assert sorted(hl.atomIndices) == [4, 5, 6, 7, 8, 9]
    assert hl.count == 1


def test_ibuprofen_ein_stereozentrum(server):
    hl = server.generate_molecule(IBUPROFEN, highlight="stereocenters").highlight
    assert hl.atomIndices == [10]
    assert hl.count == 1
    assert hl.group == ""


def test_smarts_mit_zwei_treffern_in_aspirin(server):
    hl = server.generate_molecule(ASPIRIN, highlight="C(=O)O").highlight
    assert hl.count == 2
    assert sorted(hl.atomIndices) == [1, 2, 3, 10, 11, 12]
    assert hl.kind == "smarts"


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("heteroatoms", [2, 3, 11, 12]),
        ("rings", [4, 5, 6, 7, 8, 9]),
        ("sp2", [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]),
        ("sp³", [0]),
    ],
)
def test_schluesselwoerter(server, word, expected):
    hl = server.generate_molecule(ASPIRIN, highlight=word).highlight
    assert sorted(hl.atomIndices) == expected


# --- Was abgelehnt wird --------------------------------------------------------


def test_unbekanntes_wort_nennt_gruppen_und_schluesselwoerter(server):
    with pytest.raises(ValueError) as exc:
        server.generate_molecule(ASPIRIN, highlight="banana")
    text = str(exc.value)
    for expected in ("Ester", "Carboxylic acid", "Aromatic ring", "stereocenters", "heteroatoms", "SMARTS"):
        assert expected in text


def test_bekannte_gruppe_die_fehlt_ist_ein_fehler_kein_smarts(server):
    # „amide“ ist eine bekannte Gruppe — Aspirin hat keine; nie stilles Zeichnen ohne Markierung.
    with pytest.raises(ValueError, match="(?i)amide"):
        server.generate_molecule(ASPIRIN, highlight="amide")


def test_schluesselwort_ohne_treffer_ist_ein_fehler(server):
    with pytest.raises(ValueError, match="stereocenters"):
        server.generate_molecule(ASPIRIN, highlight="stereocenters")


def test_smarts_ohne_treffer_ist_ein_fehler(server):
    with pytest.raises(ValueError, match="(?i)smarts"):
        server.generate_molecule(ASPIRIN, highlight="[#7]")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"view": "haworth"},
        {"view": "all_h"},
        {"view": "newman"},
        {"newman_bond": "1-2"},
        {"stereo_variants": True},
        {"abbreviate_groups": True},
    ],
)
def test_unpassende_kombinationen_werden_abgelehnt(server, tmp_path, kwargs):
    with pytest.raises(ValueError, match="highlight"):
        server.generate_molecule(ASPIRIN, highlight="ester", **kwargs)
    assert not list(tmp_path.iterdir()), "abgelehnt heißt: keine Dateien"


def test_unbekanntes_wort_schreibt_keine_dateien(server, tmp_path):
    with pytest.raises(ValueError):
        server.generate_molecule(ASPIRIN, highlight="banana")
    assert not list(tmp_path.iterdir())


# --- Ohne highlight bleibt alles wie vorher ------------------------------------


def test_ohne_highlight_kein_feld_im_ergebnis(server):
    payload = server.generate_molecule(ASPIRIN)
    assert "highlight" not in payload.model_dump(mode="json", by_alias=True)


def test_ohne_highlight_feldgleich_mit_leerem_highlight(server):
    a = server.generate_molecule(ASPIRIN).model_dump(mode="json")
    b = server.generate_molecule(ASPIRIN, highlight="").model_dump(mode="json")
    assert a == b


def test_mit_highlight_bleibt_panel_svg_und_viewrequest_unveraendert(server):
    plain = server.generate_molecule(ASPIRIN)
    marked = server.generate_molecule(ASPIRIN, highlight="ester")
    assert marked.svg == plain.svg  # die Markierung im Panel ist der Glow, nicht das SVG
    assert marked.viewRequest == plain.viewRequest  # Ansichtsklicks ohne highlight


# --- Dateien -------------------------------------------------------------------


def _rgb(hex_color):
    return tuple(int(hex_color[i : i + 2], 16) for i in (1, 3, 5))


def _atom_pixels(mol, size):
    """Pixelorte der Atome im PNG: dieselbe Zeichenfläche, nur ohne Legende gemessen."""
    from chempane.generator import coordination_drawing

    drawer = rdMolDraw2D.MolDraw2DCairo(*size)
    rdMolDraw2D.PrepareAndDrawMolecule(drawer, coordination_drawing(mol), legend="Aspirin")
    drawer.FinishDrawing()
    return {i: drawer.GetDrawCoords(i) for i in range(mol.GetNumAtoms())}


def _near(image, x, y, rgb, radius=9, tol=12):
    """Zählt Pixel der Farbe `rgb` auf einem Ring um (x, y) — nicht in der Mitte, dort sitzt ein Glyph."""
    hits = 0
    for dx in range(-radius, radius + 1):
        for dy in range(-radius, radius + 1):
            if not 4 <= (dx * dx + dy * dy) ** 0.5 <= radius:
                continue
            px = image.getpixel((int(x + dx), int(y + dy)))[:3]
            if all(abs(a - b) <= tol for a, b in zip(px, rgb)):
                hits += 1
    return hits


def test_png_mit_markierung_traegt_die_farbe_an_den_atomen(server):
    from PIL import Image

    from chempane.highlight import file_color
    from chempane.image_export import MOL_PNG_SIZE

    plain = server.generate_molecule(ASPIRIN, label="Aspirin")
    plain_png = Path(plain.files["png"]).read_bytes()
    marked = server.generate_molecule(ASPIRIN, label="Aspirin", highlight="ester")
    marked_png = Path(marked.files["png"]).read_bytes()
    assert marked_png != plain_png

    rgb = _rgb(file_color(marked.highlight.color))
    mol = Chem.MolFromSmiles(ASPIRIN)
    from chempane.generator import generate_2d

    pos = _atom_pixels(generate_2d(mol), MOL_PNG_SIZE)
    img_marked = Image.open(io.BytesIO(marked_png)).convert("RGB")
    img_plain = Image.open(io.BytesIO(plain_png)).convert("RGB")
    for idx in ASPIRIN_ESTER:
        assert _near(img_marked, pos[idx].x, pos[idx].y, rgb) > 5, f"Atom {idx} ohne Markierungsfarbe"
        assert _near(img_plain, pos[idx].x, pos[idx].y, rgb) == 0
    for idx in ASPIRIN_ACID:
        assert _near(img_marked, pos[idx].x, pos[idx].y, rgb) == 0, f"Säure-Atom {idx} markiert"


def test_svg_mit_markierung_traegt_die_farbe(server):
    from chempane.highlight import file_color

    plain = Path(server.generate_molecule(ASPIRIN, label="Aspirin").files["svg"]).read_text()
    marked = server.generate_molecule(ASPIRIN, label="Aspirin", highlight="ester")
    svg = Path(marked.files["svg"]).read_text()
    color = file_color(marked.highlight.color).upper()
    assert color in svg.upper()
    assert color not in plain.upper()


def test_nicht_ascii_legende_mit_markierung(server):
    # Gleicher Dateiname: das unmarkierte Bild lesen, bevor das markierte es überschreibt.
    plain_png = Path(server.generate_molecule(ASPIRIN, label="Acetylsalicylsäure").files["png"]).read_bytes()
    marked = server.generate_molecule(ASPIRIN, label="Acetylsalicylsäure", highlight="ester")
    assert Path(marked.files["png"]).read_bytes() != plain_png
    assert "Acetylsalicyls&#228;ure" in Path(marked.files["svg"]).read_text()


# --- Panel-Namen ---------------------------------------------------------------


def test_englische_gruppennamen_wie_im_panel():
    """Die Namen, die highlight annimmt, sind die Chip-Namen des Panels (groupInfo.js)."""
    from chempane.svg_renderer import _FUNCTIONAL_GROUPS, GROUP_NAMES_EN

    js = (Path(__file__).parents[1] / "chempane/ui/src/utils/groupInfo.js").read_text()
    panel = dict(re.findall(r'^\s*"([^"]+)": \["([^"]+)",', js, flags=re.M))
    assert panel == GROUP_NAMES_EN
    assert set(GROUP_NAMES_EN) == {name for name, _, _ in _FUNCTIONAL_GROUPS} | {"Aromat"}


def test_markierte_heteroatome_behalten_ihre_elementfarbe(server):
    """Im Panel bleibt ein markiertes O rot unter dem Glow — in der Datei auch (Bild = Panel)."""
    from PIL import Image

    from chempane.generator import generate_2d
    from chempane.image_export import MOL_PNG_SIZE

    marked = server.generate_molecule(ASPIRIN, label="Aspirin", highlight="ester")
    img = Image.open(io.BytesIO(Path(marked.files["png"]).read_bytes())).convert("RGB")
    pos = _atom_pixels(generate_2d(Chem.MolFromSmiles(ASPIRIN)), MOL_PNG_SIZE)
    for idx in (2, 3):  # Carbonyl-O und Ester-O der Estergruppe
        red = 0
        for dx in range(-10, 11):
            for dy in range(-10, 11):
                r, g, b = img.getpixel((int(pos[idx].x + dx), int(pos[idx].y + dy)))
                if r > 200 and g < 60 and b < 60:
                    red += 1
        assert red > 5, f"O{idx} ohne Elementfarbe ({red} rote Pixel)"


def test_highlight_bei_einem_protein_wird_abgelehnt(server, monkeypatch):
    from chempane.resolver import NameResolutionError

    def protein(name):
        raise NameResolutionError("protein", name=name, kind="protein", attempts=[], protein=object())

    monkeypatch.setattr(server, "resolve", protein)
    with pytest.raises(ValueError, match="not available for proteins"):
        server.generate_molecule("lysozyme", highlight="ester")


def test_alkene_highlight_in_oseltamivir_carboxylate(server):
    smiles = "CCC(CC)O[C@@H]1C=C(C[C@H](N)[C@H]1NC(C)=O)C(=O)[O-]"
    result = server.generate_molecule(smiles, highlight="Alkene")
    assert result.highlight.atomIndices == [7, 8]
    assert result.highlight.count == 1
    assert any(g.name == "Alkene (carbonyl-conjugated)" for g in result.functionalGroups)


def test_alkenes_exclude_aromatic_bonds_and_keep_shared_atoms():
    from chempane.svg_renderer import extract_functional_groups

    def alkenes(smiles):
        return {g["name"]: g["count"] for g in extract_functional_groups(Chem.MolFromSmiles(smiles))
                if g["name"].startswith("Alkene")}

    assert alkenes("ClC=CCl") == {"Alkene": 1}
    assert alkenes("C=CCC=CC(=O)O") == {"Alkene": 1, "Alkene (carbonyl-conjugated)": 1}
    assert not alkenes("c1ccccc1")
    assert not alkenes("c1ccc2ccccc2c1")
