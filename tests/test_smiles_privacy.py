"""E12: Ein eingegebenes SMILES verlässt den Rechner standardmäßig nie.

Unveröffentlichte Strukturen bleiben lokal (10.11.2026). Der Test fängt jeden HTTP-Aufruf auf `requests`-Ebene ab
(`Session.send` — darüber laufen auch `requests.get/post` und die eigene
IPv4-Session des NCI-Wegs) und sperrt Sockets als Rückfallnetz. Für jedes Tool,
das eine Struktur annimmt, wird ein Fantasie-SMILES eingegeben und geprüft, dass
weder das SMILES (wie eingegeben, kanonisch, Kekulé) noch der InChI in URL oder
Body steht. Der InChIKey darf vorkommen: er ist ein Hash, aus dem sich die
Struktur nicht zurückrechnen lässt.

Zwei Netz-Szenarien: PubChem kennt den Schlüssel nicht (alles 404 → genau dann
griff früher der SMILES-POST) und PubChem kennt ihn (Folgeaufrufe mit Titel/CID).
Die Positivkontrolle mit Opt-in beweist, dass der Detektor anschlägt.
"""

from __future__ import annotations

import json
import socket
from urllib.parse import unquote_plus

import pytest
import requests
from rdkit import Chem

from chempane import resolver
from chempane import server as srv

# Beim Import festgehalten, bevor die autouse-Attrappen aus conftest greifen:
# genau diese Wege (UniProt-Nachfrage, NCI-Session) soll der Abfang sehen.
_ECHTER_PROTEIN_LOOKUP = resolver._protein_lookup
_ECHTES_NCI_GET = resolver._nci_get
_ECHTER_GEN_LOOKUP = resolver._gene_lookup

# Fantasie-Strukturen: es gibt sie (Stand 10.11.2026) in keiner Datenbank.
BROMID = "N#Cc1ccc(nc1)C1(CBr)CC2(C1)OCC(F)(F)CO2"
ALKOHOL = "N#Cc1ccc(nc1)C1(CO)CC2(C1)OCC(F)(F)CO2"
AMID = "O=C(NC1CC2(C1)CC(F)(F)C2)c1cnc(Cl)c(OC(F)F)c1"
CHIRAL = "N#Cc1ccc(nc1)C(F)C1CC2(C1)OCC(F)(F)CO2"  # ein unbestimmtes Stereozentrum
STRUKTUREN = (BROMID, ALKOHOL, AMID, CHIRAL)

_ENV = "CHEMPANE_SMILES_LOOKUP"


def _nadeln(smiles: str) -> set[str]:
    """Alles, woraus sich die Struktur zurückgewinnen lässt — nicht der InChIKey."""
    mol = Chem.MolFromSmiles(smiles)
    kekule = Chem.Mol(mol)
    Chem.Kekulize(kekule, clearAromaticFlags=True)
    inchi = Chem.MolToInchi(mol)
    return {
        smiles,
        Chem.MolToSmiles(mol),
        Chem.MolToSmiles(kekule, kekuleSmiles=True),
        inchi,
        inchi.removeprefix("InChI=1S/"),
    }


NADELN = set().union(*(_nadeln(s) for s in STRUKTUREN))
SCHLUESSEL = {Chem.MolToInchiKey(Chem.MolFromSmiles(s)) for s in STRUKTUREN}


class Abfang:
    """Zeichnet jeden HTTP-Aufruf auf und antwortet wie PubChem & Co."""

    def __init__(self, bekannt: bool):
        self.bekannt = bekannt
        self.aufrufe: list[tuple[str, str, str]] = []
        self.sockets: list[str] = []

    def antwort(self, request) -> requests.Response:
        body = request.body or ""
        if isinstance(body, bytes):
            body = body.decode("utf-8", "replace")
        self.aufrufe.append((request.method, unquote_plus(request.url), unquote_plus(body)))
        status, payload = 404, {"Fault": {"Code": "PUGREST.NotFound"}}
        url = request.url
        if self.bekannt and "/compound/inchikey/" in url:
            key = url.split("/compound/inchikey/")[1].split("/")[0]
            if key in SCHLUESSEL:
                status = 200
                if "/synonyms/" in url:
                    payload = {"InformationList": {"Information": [
                        {"CID": 999999001, "Synonym": ["Fantasy compound", "50-00-0"]}
                    ]}}
                else:
                    payload = {"PropertyTable": {"Properties": [{
                        "CID": 999999001, "Title": "Fantasy compound",
                        "MolecularFormula": "C1", "MolecularWeight": "1.0", "InChIKey": key,
                    }]}}
        r = requests.Response()
        r.status_code = status
        r.url = request.url
        r.request = request
        r.headers["Content-Type"] = "application/json"
        r._content = json.dumps(payload).encode()
        return r

    def lecks(self) -> list[str]:
        return [
            f"{m} {u} body={b[:200]!r} enthält {n!r}"
            for m, u, b in self.aufrufe
            for n in NADELN
            if n in u or n in b
        ]


@pytest.fixture(params=[False, True], ids=["pubchem-kennt-nichts", "pubchem-kennt-den-schluessel"])
def abfang(request, monkeypatch, tmp_path):
    fang = Abfang(bekannt=request.param)
    monkeypatch.setattr(requests.Session, "send", lambda self, req, **kw: fang.antwort(req))

    def kein_socket(*args, **kwargs):
        fang.sockets.append(repr(args[1:] or kwargs))
        raise OSError("Socket im Abfang-Test gesperrt")

    monkeypatch.setattr(socket.socket, "connect", kein_socket)
    monkeypatch.setattr(socket, "create_connection", kein_socket)
    # Die autouse-Attrappen aus conftest zurücknehmen: der Abfang soll sehen,
    # was der echte Code verschickt.
    monkeypatch.setattr(resolver, "_protein_lookup", _ECHTER_PROTEIN_LOOKUP)
    monkeypatch.setattr(resolver, "_nci_get", _ECHTES_NCI_GET)
    monkeypatch.setattr(resolver, "_gene_lookup", _ECHTER_GEN_LOOKUP)
    monkeypatch.setattr(srv, "_TITLE_CACHE", {})
    for const in ("OUTPUT_DIR", "REACTION_DIR", "SPECTRUM_DIR", "TLC_DIR", "SCOPE_DIR",
                  "ANKI_DIR", "PLOT_DIR", "THREED_DIR", "PROTEIN_DIR"):
        monkeypatch.setattr(srv, const, tmp_path / const.lower())
    monkeypatch.delenv(_ENV, raising=False)
    yield fang
    assert not fang.sockets, f"am requests-Abfang vorbei ins Netz: {fang.sockets[:3]}"


def _inchi(smiles: str) -> str:
    return Chem.MolToInchi(Chem.MolFromSmiles(smiles))


AUFRUFE = {
    "generate_molecule": lambda: srv.generate_molecule(BROMID),
    "generate_molecule(InChI)": lambda: srv.generate_molecule(_inchi(BROMID)),
    "generate_molecule(CXSMILES)": lambda: srv.generate_molecule(AMID + " |$;;;;;;;;;;;;;;;;;;;;;;$|"),
    "batch_generate": lambda: srv.batch_generate([BROMID, AMID]),
    "compare_molecules": lambda: srv.compare_molecules([BROMID, ALKOHOL]),
    "generate_reaction": lambda: srv.generate_reaction([BROMID, "[OH-]"], [ALKOHOL, "[Br-]"]),
    "generate_mechanism": lambda: srv.generate_mechanism("sn2", [BROMID, "[OH-]"]),
    "generate_3d": lambda: srv.generate_3d(AMID),
    "predict_spectrum(ir)": lambda: srv.predict_spectrum("ir_bands", AMID),
    "predict_spectrum(nmr)": lambda: srv.predict_spectrum("nmr_signals", AMID),
    "export_anki_deck": lambda: srv.export_anki_deck(
        deck_name="E12 probe",
        cards=[{"front": {"structure": BROMID}, "back": {"text": "fantasy"}}],
    ),
    "lookup_molecule_data": lambda: srv.lookup_molecule_data(AMID),
    **{
        f"lookup({topic})": (lambda topic=topic: srv.lookup(AMID, topic))
        for topic in ("properties", "safety", "physical", "biochem", "pathway")
    },
    "lookup(properties, InChI)": lambda: srv.lookup(_inchi(AMID), "properties"),
    "generate_molecule(stereo_variants)": lambda: srv.generate_molecule(CHIRAL, stereo_variants=True),
    "generate_molecule(view=all_h)": lambda: srv.generate_molecule(BROMID, view="all_h"),
    "generate_scope_table": lambda: srv.generate_scope_table(
        entries=[{"label": "1a", "structure": AMID}, {"label": "1b", "structure": ALKOHOL}],
        reaction={"reactants": [BROMID], "products": [ALKOHOL], "conditions": "NaOH"},
    ),
    # Schreibweisen, die RDKit als Ganzes nicht liest, die aber erkennbar eine
    # Struktur sind: nie in die Namenskaskade (E12, Advisor-Befund).
    "generate_molecule(SMILES + Etikett)": lambda: srv.generate_molecule(BROMID + " batch-7"),
    "generate_molecule((S)- + SMILES)": lambda: srv.generate_molecule("(S)-" + BROMID),
    "lookup(SMILES + Etikett)": lambda: srv.lookup(AMID + " batch-7", "biochem"),
    "generate_molecule(Etikett + SMILES)": lambda: srv.generate_molecule("batch-7 " + BROMID),
    # E8: Protein-Weg. Genkürzel + "Organismus" geht als Organismusfilter an
    # UniProt — ein SMILES an dieser Stelle darf dort nicht ankommen.
    "generate_molecule(Genkürzel + SMILES)": lambda: srv.generate_molecule("RecA " + BROMID),
    "generate_3d(Genkürzel + SMILES)": lambda: srv.generate_3d("LipA " + AMID),
    "lookup(Genkürzel + SMILES)": lambda: srv.lookup("RecA from " + AMID, "biochem"),
    "generate_3d(Protein + SMILES)": lambda: srv.generate_3d("lysozyme " + BROMID),
    # 10.11.2026: eigener Protein-Eingang — dieselbe Regel wie generate_molecule.
    "generate_protein_or_antibody": lambda: srv.generate_protein_or_antibody(AMID),
    "generate_protein_or_antibody(Genkürzel + SMILES)": lambda: srv.generate_protein_or_antibody("RecA " + BROMID),
    "generate_protein_or_antibody(Protein + SMILES)": lambda: srv.generate_protein_or_antibody("lysozyme " + BROMID),
}

# Reaktions-SMILES: ein klarer Fehler statt einer Namenssuche.
UNLESBAR = {
    "generate_molecule(Reaktions-SMILES)": lambda: srv.generate_molecule(BROMID + ">>" + ALKOHOL),
    "lookup(Reaktions-SMILES)": lambda: srv.lookup(BROMID + ">>" + ALKOHOL, "biochem"),
}


@pytest.mark.parametrize("name", list(AUFRUFE))
def test_kein_smiles_und_kein_inchi_im_netzverkehr(abfang, name):
    try:
        AUFRUFE[name]()
    except (resolver.NameResolutionError, ValueError):
        pass  # ein klarer Fehler ist erlaubt — nur hinausgehen darf nichts
    assert not abfang.lecks(), "\n".join(abfang.lecks())


def test_lookup_peptidsequenz_geht_nicht_als_name_hinaus(abfang):
    """Eine baubare Sequenz ist eine Struktur wie in resolve(): nur ihr InChIKey geht hinaus."""
    sequenz = "Trp-Phe-Ser-Gly-Ala"
    srv.lookup(sequenz, "biochem")
    assert abfang.aufrufe, "gar nicht gefragt — der Test prüft dann nichts"
    assert not any(sequenz in u or sequenz in b for _, u, b in abfang.aufrufe), abfang.aufrufe


@pytest.mark.parametrize("name", list(UNLESBAR))
def test_reaktions_smiles_geht_nicht_hinaus(abfang, name):
    try:
        text = UNLESBAR[name]()
    except resolver.NameResolutionError as exc:
        assert exc.kind == "invalid_smiles"
        assert "generate_reaction" in str(exc)
    else:
        assert "not sent" in text and "generate_reaction" in text
    assert not abfang.lecks(), "\n".join(abfang.lecks())
    assert not any(BROMID in u or BROMID in b for _, u, b in abfang.aufrufe)


@pytest.mark.parametrize("wert", ["", "0", "false", "no", "off", "${user_config.smiles_lookup}"])
def test_aus_werte_lassen_den_schutz_an(abfang, monkeypatch, wert):
    monkeypatch.setenv(_ENV, wert)
    srv.generate_molecule(BROMID)
    srv.lookup(AMID, "properties")
    assert not abfang.lecks(), "\n".join(abfang.lecks())


@pytest.mark.parametrize("wert", ["1", "true", "TRUE", "yes", "on"])
def test_opt_in_stellt_den_alten_weg_wieder_her(abfang, monkeypatch, wert):
    """Positivkontrolle: mit Opt-in geht das SMILES hinaus — der Detektor lebt."""
    monkeypatch.setenv(_ENV, wert)
    srv.lookup(AMID, "properties")
    assert any(AMID in u for _, u, _ in abfang.aufrufe), abfang.aufrufe
    if not abfang.bekannt:
        srv.generate_molecule(BROMID)
        posts = [b for m, _, b in abfang.aufrufe if m == "POST"]
        assert any(BROMID in b for b in posts), abfang.aufrufe


def test_der_inchikey_darf_hinaus(abfang):
    srv.generate_molecule(BROMID)
    key = Chem.MolToInchiKey(Chem.MolFromSmiles(BROMID))
    assert any(key in u for _, u, _ in abfang.aufrufe), abfang.aufrufe


# --- Was der Nutzer ohne Opt-in sieht -----------------------------------------


def test_lookup_ohne_treffer_sagt_was_lokal_lief_und_wie_man_einschaltet(abfang):
    if abfang.bekannt:
        pytest.skip("nur sinnvoll, wenn PubChem den Schlüssel nicht kennt")
    text = srv.lookup(AMID, "safety")
    key = Chem.MolToInchiKey(Chem.MolFromSmiles(AMID))
    assert "Read as a structure" in text
    assert key in text
    assert "C14H13ClF4N2O2" in text  # lokal gerechnet
    assert "not sent to any database" in text
    assert _ENV + "=1" in text
    assert "extension settings of Claude Desktop" in text


def test_lookup_mit_treffer_nennt_den_weg(abfang):
    if not abfang.bekannt:
        pytest.skip("nur sinnvoll, wenn PubChem den Schlüssel kennt")
    text = srv.lookup(AMID, "properties")
    assert "999999001" in text
    assert "The structure itself was not sent" in text


def test_wasser_bleibt_wasser_in_den_zeichenwerkzeugen(abfang):
    """Parse-first in resolve() unverändert: "O" ist Wasser, "CCC" Propan."""
    assert srv.generate_molecule("O").properties["formula"] == "H2O"
    assert srv.generate_molecule("CCC").properties["formula"] == "C3H8"


# Nachauftrag 1: kurze reine Buchstabenfolgen sind in `lookup` Namen (Akronyme,
# Genkürzel). Gemessen 10.11.2026: 37 von 49 Biochemie-Akronymen sind als SMILES
# lesbar, alle mit 2–4 Zeichen (NOS, PC, CBS, PNP, INS, FOS, PCOS, FCCP …); ein
# reines Buchstaben-SMILES bis 5 Zeichen ist höchstens Pentan/Diethylether/
# 1,3-Propandiol — nichts Vertrauliches.
AKRONYME = ["NO", "PC", "NOS", "CBS", "PNP", "INS", "FOS", "PCOS", "FCCP", "CCCCC"]
GENKUERZEL = ["LipA", "TrpA", "MiaB", "RecA", "GroEL", "LacZ", "Ac", "Bn", "Co", "Sn"]


@pytest.mark.parametrize("name", AKRONYME + GENKUERZEL)
def test_kurze_buchstabenfolgen_gehen_in_lookup_als_name(abfang, name):
    srv.lookup(name, "biochem")
    assert any(f"q={name}&" in u or f"query={name}" in u for _, u, _ in abfang.aufrufe), abfang.aufrufe


@pytest.mark.parametrize("name", GENKUERZEL)
def test_genkuerzel_sind_nie_eine_struktur(name):
    from rdkit import rdBase

    with rdBase.BlockLogs():
        assert resolver.parse_smiles_input(name) is None
        assert resolver.structure_notation(name) is None
    assert srv._typed_structure(name) is None


@pytest.mark.parametrize("smiles", ["CCCCCC", "OCCOCCO", "CC(C)O", "C=O"])
def test_ab_sechs_zeichen_oder_mit_smiles_zeichen_bleibt_es_struktur(abfang, smiles):
    srv.lookup(smiles, "biochem")
    assert not any(smiles in u for _, u, _ in abfang.aufrufe), abfang.aufrufe


def test_namen_gehen_weiter_als_namen_hinaus(abfang):
    srv.lookup("Aspirin", "properties")
    assert any("/compound/name/Aspirin/" in u for _, u, _ in abfang.aufrufe)


def test_datenblatt_hinweis_warum_cas_fehlt(abfang, monkeypatch):
    if abfang.bekannt:
        pytest.skip("nur sinnvoll, wenn PubChem den Schlüssel nicht kennt")
    payload = srv.generate_molecule(BROMID)
    assert "not sent" in payload.properties["lookupNote"]
    assert payload.properties["formula"] == "C14H13BrF2N2O2"
    monkeypatch.setenv(_ENV, "1")
    assert "lookupNote" not in srv.generate_molecule(BROMID).properties


def test_datenblatt_ohne_hinweis_wenn_pubchem_den_schluessel_kennt(abfang):
    if not abfang.bekannt:
        pytest.skip("nur sinnvoll, wenn PubChem den Schlüssel kennt")
    assert "lookupNote" not in srv.generate_molecule(BROMID).properties


def test_kaputter_inchi_geht_nicht_in_die_namenskaskade(abfang):
    with pytest.raises(resolver.NameResolutionError) as info:
        srv.generate_molecule("InChI=1S/C14H13ClF4N2O2/c15-garbage")
    assert info.value.kind == "invalid_smiles"
    assert abfang.aufrufe == []


# --- Sichtbarkeit: server.log und chemdraw-doctor -------------------------------


def test_server_log_vermerkt_den_zustand_beim_start(monkeypatch, caplog):
    import logging

    monkeypatch.setattr(srv, "_configure_logging", lambda log_dir: None)
    monkeypatch.setattr(srv.mcp, "run", lambda **kw: None)
    monkeypatch.delenv(_ENV, raising=False)
    with caplog.at_level(logging.INFO, logger="chempane.server"):
        srv.main()
    assert "SMILES lookup: off" in caplog.text
    caplog.clear()
    monkeypatch.setenv(_ENV, "true")
    with caplog.at_level(logging.INFO, logger="chempane.server"):
        srv.main()
    assert "SMILES lookup: on" in caplog.text


def test_doctor_zeigt_den_zustand(monkeypatch):
    from chempane import doctor

    assert doctor.check_smiles_lookup in doctor.DEFAULT_CHECKS
    monkeypatch.delenv(_ENV, raising=False)
    aus = doctor.check_smiles_lookup()
    assert aus.status == doctor.OK
    assert "off" in aus.detail and "InChIKey" in aus.detail
    assert "server.log" in aus.detail  # der laufende Server kann anders eingestellt sein
    monkeypatch.setenv(_ENV, "1")
    an = doctor.check_smiles_lookup()
    assert an.status == doctor.NOTE
    assert "on" in an.detail


# --- Doku: wörtlich, was hinausgeht ---------------------------------------------

from pathlib import Path  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("datei", ["docs/tools.md", "README.md"])
def test_doku_nennt_schalter_und_datenweg(datei):
    from chempane.privacy import SETTING_TITLE

    text = (_ROOT / datei).read_text(encoding="utf-8")
    assert "What leaves your machine" in text
    # Seit Release 0.12.0 nennt die Nutzerdoku den neuen Variablennamen.
    assert f"{_ENV}=1" in text
    assert SETTING_TITLE in text
    assert "InChIKey" in text
    assert "CHEMDRAW_NO_SMILES_UPLOAD" not in text
    assert "nothing leaves your machine" not in text.lower()


def test_alter_schalter_ist_ueberall_weg():
    treffer = [
        str(p.relative_to(_ROOT))
        for p in [*(_ROOT / "chempane").rglob("*.py"), _ROOT / "docs" / "tools.md",
                  _ROOT / "README.md", _ROOT / "mcpb" / "manifest.json"]
        if "CHEMDRAW_NO_SMILES_UPLOAD" in p.read_text(encoding="utf-8")
    ]
    assert treffer == []


def test_datensatz_ohne_titel_fragt_keine_namensquelle(monkeypatch):
    """PubChem kennt den Schlüssel, nennt aber keinen Namen (gemessen: SMILES „NOS“ →
    CID 19079503 ohne Title): dann nicht „CID 19079503“ als Namen an ChEBI/KEGG schicken."""
    monkeypatch.delenv(_ENV, raising=False)
    monkeypatch.setattr(srv, "pubchem_properties_by_inchikey", lambda key: {"CID": 19079503})
    for fn in ("chebi_lookup", "uniprot_search", "uniprot_protein", "kegg_find"):
        monkeypatch.setattr(srv, fn, lambda *a, fn=fn, **k: pytest.fail(f"{fn} gefragt"))
    for topic in ("biochem", "pathway"):
        text = srv.lookup(AMID, topic)
        assert "19079503" in text and "no name" in text



# --- Nachauftrag 2: unlesbare Struktur-Schreibweisen nie als Name ----------------

ABKUERZUNGEN = {
    # Eingabe → erwartetes kanonisches SMILES nach dem lokalen Ersetzen
    "c1ccccc1C(=O)OMe": "COC(=O)c1ccccc1",
    "PhC(=O)CC1CCN(Boc)CC1": "CC(C)(C)OC(=O)N1CCC(CC(=O)c2ccccc2)CC1",
    "CC(=O)N(Me)Bn": "CC(=O)N(C)Cc1ccccc1",
    "AcN1CCC(OEt)CC1": "CCOC1CCN(C(C)=O)CC1",
    "O=C(OtBu)C(C)N(Ts)C": "CC(C(=O)OC(C)(C)C)N(C)S(=O)(=O)c1ccc(C)cc1",
    "C1CC(Ph)CC1Et": "CCC1CCC(c2ccccc2)C1",
}


@pytest.mark.parametrize("eingabe", list(ABKUERZUNGEN))
def test_gaengige_abkuerzungen_werden_lokal_aufgeloest(abfang, eingabe):
    payload = srv.generate_molecule(eingabe)
    smiles = payload.properties["smiles"]
    erwartet = Chem.MolToSmiles(Chem.MolFromSmiles(ABKUERZUNGEN[eingabe]))
    assert Chem.MolToSmiles(Chem.MolFromSmiles(smiles)) == erwartet
    assert not any(eingabe in u or eingabe in b for _, u, b in abfang.aufrufe)


UNLESBARE = [
    "CC(=O)Oc1ccccc1C(=O)O?",  # Tippfehler
    "CC(=O)OCMeC",  # Me mitten in der Kette: nicht eindeutig
    "C(=O)OMx",  # unbekannte Abkürzung
    "PhC(=O)C(Bz)C",  # Bz steht nicht auf der Liste
]


@pytest.mark.parametrize("eingabe", UNLESBARE)
def test_unlesbare_schreibweise_bricht_lokal_ab(abfang, eingabe):
    with pytest.raises(resolver.NameResolutionError) as info:
        srv.generate_molecule(eingabe)
    assert info.value.kind == "invalid_smiles"
    assert "nothing was sent" in str(info.value)
    text = srv.lookup(eingabe, "biochem")
    assert "not sent" in text
    assert abfang.aufrufe == []


def test_unlesbare_schreibweise_mit_opt_in_wie_bisher(abfang, monkeypatch):
    monkeypatch.setenv(_ENV, "1")
    with pytest.raises(resolver.NameResolutionError) as info:
        srv.generate_molecule(UNLESBARE[0])
    assert info.value.kind != "invalid_smiles"  # Namenskaskade lief: not_found
    assert any(UNLESBARE[0] in u for _, u, _ in abfang.aufrufe)


def _namen_aus_den_routing_faellen() -> list[str]:
    import re as _re

    text = (_ROOT / "evals" / "tool-routing" / "cases.yaml").read_text(encoding="utf-8")
    woerter = set()
    for prompt in _re.findall(r'prompt: "([^"]*)"', text):
        woerter.update(prompt.split())
    return sorted(woerter)


def _namen_aus_der_identitaetsliste() -> list[str]:
    daten = json.loads((_ROOT / "tests" / "identity" / "stoffe.json").read_text(encoding="utf-8"))
    return [e["eingabe"] for e in daten["stoffe"] if not e.get("fehler") == "invalid_smiles"]


SYSTEMATISCHE_NAMEN = [
    "2-(4-isobutylphenyl)propanoic acid", "N,N-dimethylformamide",
    "(2S)-2-amino-3-phenylpropanoic acid", "1,2-dichlorobenzene", "cyclo(Gly-Pro)",
    "peptide:AGS", "Ala-Gly-Ser", "hemin", "heme d1",
    "beta-D-glucopyranose", "β-D-glucopyranose", "heme b", "CID 2244", "50-78-2",
    "7732-18-5", "BSYNRYMUTXBXSQ-UHFFFAOYSA-N", "Acetylsalicylsäure", "Natriumchlorid",
    "Ac-Ala-NH2", "Boc-Gly-OH", "Boc2O", "Ac2O", "Et3N", "Et2O", "MeOH", "EtOAc", "PhD",
    "Co(II)", "Fe(III) chloride", "Cu(II)", "[18F]FDG", "[11C]raclopride", "H2O2",
    "Ca(OH)2", "B(OH)3", "Pd(PPh3)4", "PhB(OH)2", "Me3SiCl", "nBuLi", "tBuOK",
    "(S)-(−)-timolol", "(R)-carvone", "L-Dopa", "D-(+)-glucose", "vitamin B12",
    "SN2", "1H-NMR", "EC50", "t½", "Hexan/EE", "7:3", "N2", "O2", "(F", "(20",
    "Strukturformel", "Weinsäure", "Diels-Alder-Reaktion", "3D-Modell", "pKs",
    "Boc-Ala-OH", "Asp-Phe-OMe", "Met-enkephalin", "Fmoc-Gly-OH", "H-Gly-OMe",
    "Ac-Ala-Gly-NH2", "OAc", "MeCN", "PhMe", "BnOH", "TsCl", "AcOH",
]


@pytest.mark.parametrize(
    "name",
    sorted(set(SYSTEMATISCHE_NAMEN + _namen_aus_den_routing_faellen()
               + _namen_aus_der_identitaetsliste())),
)
def test_echte_namen_gelten_nie_als_unlesbare_struktur(name):
    """Die gefährliche Richtung: kein Name darf als kaputtes SMILES abgelehnt
    oder per Abkürzung umgedeutet werden. Lesbare SMILES (z. B. "O") zählen
    nicht — sie sind Strukturen nach der alten Parse-first-Regel."""
    from rdkit import rdBase

    with rdBase.BlockLogs():
        if resolver.parse_smiles_input(name) is not None:
            return
        found = resolver.structure_notation(name)
    assert found is None or found[0] in ("InChI", "molfile", "CXSMILES"), (name, found)


# --- Gehosteter Server (chempane.remote) mit allen Werkzeugen hinter dem Schalter -----------------
# Je gehostetes Werkzeug: eine getippte Struktur (wo es eine nimmt) geht an keinen Dienst, Zahlen und
# Texte gehen nirgendwohin, und ein Name geht nur an die Empfänger der Datenschutzseite.
_EMPFAENGER = {"pubchem.ncbi.nlm.nih.gov", "cactus.nci.nih.gov", "rest.uniprot.org"}
_TEXT = "Probe batch-7"

# Name → Liste von Argumenten, die keine Netzanfrage auslösen dürfen (Struktur getippt oder nur Zahlen/Texte).
GEHOSTET_OHNE_NETZ = {
    "generate_protein_or_antibody": [{"name": AMID}],
    "compare_molecules": [{"structures": ["CCO", "CCN"], "labels": ["A", "B"], "title": _TEXT}],
    "generate_mechanism": [{"reaction_type": "sn2", "substrates": ["CCBr", "[OH-]"]}],
    "generate_molecule": [{"name_or_smiles": BROMID, "label": _TEXT}, {"name_or_smiles": _inchi(AMID)},
                          {"name_or_smiles": CHIRAL, "stereo_variants": True}],
    "generate_3d": [{"name_or_smiles": AMID, "label": _TEXT}],
    "generate_reaction": [{"reactants": [BROMID, "[OH-]"], "products": [ALKOHOL, "[Br-]"],
                           "conditions": _TEXT, "name": _TEXT}],
    "generate_energy_profile": [{"energies": [0, 80, -20], "labels": ["A", "TS", "B"], "title": _TEXT}],
    "generate_titration_curve": [{"substance": _TEXT, "pka_values": [4.76], "c_acid": 0.1, "v_acid_ml": 25,
                                  "c_titrant": 0.1, "indicator": {"name": _TEXT, "ph_range": [8.2, 10]}}],
    "generate_species_distribution": [{"substance": _TEXT, "pka_values": [2.1, 7.2], "labels": ["a", "b", "c"]}],
    "predict_spectrum": [{"topic": "ir_bands", "structure": AMID}, {"topic": "nmr_signals", "structure": BROMID},
                         {"topic": "assign_wavenumber", "wavenumber": 1715}],
    "calculate_ph": [{"topic": "buffer", "acid_concentration": 0.1, "base_concentration": 0.1, "pka": 4.76}],
    "generate_spectrum": [{"spectrum_type": "ir", "peaks": [{"position": 1715, "label": _TEXT}], "title": _TEXT}],
    "generate_tlc": [{"lanes": [{"name": _TEXT, "spots": [{"rf": 0.4, "label": _TEXT}]}], "title": _TEXT,
                      "solvent": _TEXT, "detection": _TEXT}],
    "generate_calibration_curve": [{"concentrations": [1, 2, 3], "signals": [0.11, 0.2, 0.31],
                                    "unknown_signals": [0.25], "substance": _TEXT, "x_label": _TEXT},
                                   {"concentrations": [1, 2, 3], "signals": [0.1, 0.2, 0.3], "substance": _TEXT,
                                    "assay": {"unit": "mg/L", "samples": [
                                        {"readings": [0.19, 0.21], "stock_ml": 100, "sample_mg": 250,
                                         "reference": 2}]}, "diagnostics": True}],
    "generate_pk_curve": [{"dose_mg": 500, "vd_l": 40, "half_life_h": 6, "ka_per_h": 1.2, "tau_h": 8,
                           "drug": _TEXT}],
    "generate_dose_response": [{"ec50": 10, "antagonist_concentration": 100, "antagonist_kb": 10, "drug": _TEXT}],
    "calculate_solution": [{"topic": "weigh_in", "substance": "NaOH", "concentration": 0.1, "volume_ml": 250},
                           {"topic": "molar_mass", "substance": "CuSO4·5H2O"}],
    "calculate_lab": [{"analysis": {"method": "area_percent", "areas": [30, 70], "response_factors": [1, 2]}}],
    "calculate_content": [{"method": "titration", "weights_mg": [100, 101, 99], "measurements": [5.6, 5.7, 5.5],
                           "factor_mg_per_ml": 18.02}],
    "calculate_pharmacokinetics": [{"topic": "oral", "dose_mg": 500, "vd_l": 40, "half_life_h": 6, "ka_per_h": 1.2}],
}
# Werkzeuge, die einen Namen über resolve() auflösen: Name → Argumente.
GEHOSTET_NAME = {
    "generate_protein_or_antibody": {"name": "aquaporin"},
    "compare_molecules": {"structures": ["Koffein", "CCN"]},
    "generate_mechanism": {"reaction_type": "sn2", "substrates": ["Koffein", "[OH-]"]},
    "generate_molecule": {"name_or_smiles": "Koffein"},
    "generate_3d": {"name_or_smiles": "Koffein"},
    "generate_reaction": {"reactants": ["Koffein"], "products": ["O"]},
    "predict_spectrum": {"topic": "ir_bands", "structure": "Koffein"},
}


@pytest.fixture(scope="module")
def gehostet():
    from chempane.remote import create_remote_server

    return create_remote_server(("all",))


def _gehostet_rufen(server, name, args):
    import asyncio

    return asyncio.run(server.call_tool(name, args))


def test_jedes_gehostete_werkzeug_hat_einen_datenschutzfall():
    from chempane.remote import REMOTE_TOOL_NAMES

    fehlend = [n for n in REMOTE_TOOL_NAMES if n not in GEHOSTET_OHNE_NETZ]
    assert not fehlend, f"Kein Datenschutzfall für {fehlend}"


def _gehostete_namen():
    from chempane.remote import REMOTE_TOOL_NAMES

    return list(REMOTE_TOOL_NAMES)


@pytest.mark.parametrize("name", _gehostete_namen())
def test_gehostet_struktur_zahlen_und_texte_gehen_nirgendwohin(abfang, gehostet, name):
    for args in GEHOSTET_OHNE_NETZ[name]:
        if name == "generate_protein_or_antibody":
            from mcp.server.mcpserver.exceptions import ToolError

            with pytest.raises(ToolError, match="protein name"):
                _gehostet_rufen(gehostet, name, args)
            continue
        result = _gehostet_rufen(gehostet, name, args)
        assert not result.is_error, (name, args, result.content[0].text[:200])
    assert not abfang.lecks(), "\n".join(abfang.lecks())
    assert abfang.aufrufe == [], f"{name}: Netzanfrage ohne Namen: {abfang.aufrufe[:3]}"


@pytest.mark.parametrize("name", sorted(GEHOSTET_NAME))
def test_gehostet_ein_name_geht_nur_an_die_genannten_empfaenger(abfang, gehostet, name, monkeypatch):
    from urllib.parse import urlparse

    from mcp.server.mcpserver.exceptions import ToolError

    from chempane.remote import REMOTE_TOOL_NAMES

    assert name in REMOTE_TOOL_NAMES
    monkeypatch.setattr(resolver, "_opsin_lookup", lambda *a, **kw: None)
    monkeypatch.setattr(resolver, "_ROUTE_CACHE", {})
    try:
        _gehostet_rufen(gehostet, name, GEHOSTET_NAME[name])
    except ToolError:
        pass  # Die Attrappe kennt den Namen nicht — gezählt wird, wohin gefragt wurde.
    assert abfang.aufrufe, "Gar nicht gefragt: der Test prüft dann nichts."
    hosts = {urlparse(u).hostname for _, u, _ in abfang.aufrufe}
    assert hosts <= _EMPFAENGER, hosts - _EMPFAENGER
    if name == "generate_protein_or_antibody":
        assert hosts == {"rest.uniprot.org"}


def test_gehostet_name_tools_sind_genau_die_offenen():
    """Wer einen Namen auflöst, ist openWorldHint=True — und hat hier einen Empfängerfall."""
    import asyncio

    from chempane.remote import create_remote_server

    offen = {t.name for t in asyncio.run(create_remote_server(("all",)).list_tools())
             if t.annotations and t.annotations.open_world_hint}
    assert offen == set(GEHOSTET_NAME)


# Gemischte Schreibweisen, die lokal schon einmal hinausgingen (E8, E12): Struktur mit Etikett, Genkürzel
# oder Proteinwort davor, Reaktions-SMILES. Ein Fehler ist erlaubt, hinausgehen darf die Struktur nicht.
GEHOSTET_GEMISCHT = {
    "generate_protein_or_antibody": ["LipA " + AMID, "CCO", "batch7_c1ccccc1CCN", _inchi(AMID)],
    "compare_molecules": ["CCO batch-7", "batch7_c1ccccc1CCN"],
    "generate_mechanism": ["CCBr batch-7", "CCCCNCCCl ELN-4711"],
    "generate_molecule": [BROMID + " batch-7", "(S)-" + BROMID, "batch-7 " + BROMID, "RecA " + BROMID,
                          "lysozyme " + BROMID, BROMID + ">>" + ALKOHOL, AMID + " |$;;;;;;;;;;;;;;;;;;;;;;$|"],
    "generate_3d": ["LipA " + AMID, "lysozyme " + BROMID, AMID + " batch-7", BROMID + ">>" + ALKOHOL],
    "generate_reaction": [BROMID + " batch-7", "RecA " + BROMID, "lysozyme " + AMID],
    "predict_spectrum": ["lysozyme " + BROMID, AMID + " batch-7", BROMID + ">>" + ALKOHOL, "RecA " + AMID],
}


def _gemischt_args(name: str, text: str) -> dict:
    if name == "generate_protein_or_antibody":
        return {"name": text}
    if name == "compare_molecules":
        return {"structures": ["CCN", text]}
    if name == "generate_mechanism":
        return {"reaction_type": "sn2", "substrates": [text, "[OH-]"]}
    if name == "generate_reaction":
        return {"reactants": [text, "[OH-]"], "products": [ALKOHOL]}
    if name == "predict_spectrum":
        return {"topic": "ir_bands", "structure": text}
    return {"name_or_smiles": text}


@pytest.mark.parametrize("name", sorted(GEHOSTET_GEMISCHT))
def test_gehostet_gemischte_schreibweise_laesst_die_struktur_nicht_hinaus(abfang, gehostet, name):
    from mcp.server.mcpserver.exceptions import ToolError

    for text in GEHOSTET_GEMISCHT[name]:
        try:
            _gehostet_rufen(gehostet, name, _gemischt_args(name, text))
        except ToolError:
            pass
    assert not abfang.lecks(), "\n".join(abfang.lecks())


@pytest.mark.parametrize("trenner", [" ", ",", ":", "\t"])
def test_etikett_oder_name_bleibt_lokal(abfang, trenner):
    from chempane import remote

    for parts in (("CCO", "batch-7"), ("CCCCNCCCl", "ELN-4711"), ("batch-7", "CCCCNCCCl"),
                  ("lot", "CCO"), ("sample", "CCCO", "test"), ("CCN", "sample"),
                  ("ELN-7", "CO"), ("N", "lot"), ("batch", "InChI=1S/CH4/h1H4")):
        text = trenner.join(parts)
        for draw in (remote.remote_generate_molecule, resolver.resolve):
            with pytest.raises((resolver.NameResolutionError, ValueError)) as exc:
                draw(text)
            assert not abfang.aufrufe and not abfang.sockets, text
            assert "label" in str(exc.value) or "control characters" in str(exc.value)
        assert "label" in srv.lookup(text, "properties")
        assert not abfang.aufrufe and not abfang.sockets, text


def test_reine_smiles_wie_bisher_zeichnen(abfang):
    for text in ("CCCP", "NBS", "CNS", "CCO", "CCC", "COC", "CCN", "PC", "NOS"):
        result = resolver.resolve(text)
        assert result.user_structure and result[0] == text
    assert not abfang.aufrufe


def test_eingabetrennung_und_namen(abfang, monkeypatch):
    from chempane import remote

    assert remote.remote_generate_molecule("CCO", label="ethanol").properties["formula"] == "C2H6O"
    assert not abfang.aufrufe
    names = []
    monkeypatch.setattr(resolver, "resolve_name_route", lambda name: names.append(name) or ("C", ""))
    for name in (
        "N acetylcysteine", "N methylpyrrolidone", "O desmethyltramadol", "S adenosylmethionine",
        "vitamin C", "vitamin B12", "coenzyme Q10", "PCP hydrochloride", "NO synthase",
        "CO dehydrogenase", "C peptide", "omega 3",
    ):
        assert not resolver.resolve(name).user_structure
        assert names[-1] == name
    with pytest.raises(resolver.NameResolutionError, match="label"):
        resolver.resolve("vitamin CCCCC")


def test_weitere_trenner_und_umhuellungen(abfang):
    for text in ("N,N-dimethylformamide,CCCCO", "lot (CCO)", "CCO/lot", "CCO—lot", "lot=CCO",
                 "lot 'CCO'", "lot:CCO:rest", "lot-CCCCNCCCl", "lot `CCO`", "CCO_batch"):
        with pytest.raises(resolver.NameResolutionError, match="label"):
            resolver.resolve(text)
        assert not abfang.aufrufe, text


@pytest.mark.parametrize("text", ["CCO", "CCC", "COC", "CCN", "PC", "NOS"])
def test_lookup_kurze_woerter_wie_bisher_als_namen(abfang, text):
    srv.lookup(text, "properties")
    assert any(f"/compound/name/{text}/" in u for _, u, _ in abfang.aufrufe)
    abfang.aufrufe.clear()
    srv.lookup(text, "biochem")
    assert any("uniprot.org" in u and text in u for _, u, _ in abfang.aufrufe)


@pytest.mark.parametrize("name", [
    "amphotericin B", "mitomycin C", "cephalosporin C", "gramicidin S", "bisphenol S",
    "Substance P", "N acetylglucosamine", "P cresol", "polymyxin B", "C reactive protein",
    "protein C", "factor B", "hepatitis B vaccine", "compound B", "F actin", "I 131",
    "N ethylmaleimide", "S nitrosoglutathione", "O acetylserine", "N N dimethylformamide",
    "PBS buffer", "NOS inhibitor", "NO donor", "protein S", "N formylmethionine",
    "interferon B", "CN hydrolase", "NO scavenger", "N acetylglucosamine.", "C reactive protein.",
])
def test_namen_mit_einzelbuchstaben_oder_kuerzeln(name):
    assert resolver.structure_notation(name) is None
    assert srv._typed_structure(name) is None


@pytest.mark.parametrize("name", ["protein C", "C reactive protein"])
@pytest.mark.parametrize("tool", ["lookup", "generate_protein_or_antibody"])
def test_proteinweg_mit_einzelbuchstabe(abfang, name, tool):
    if tool == "lookup":
        srv.lookup(name, "biochem")
    else:
        with pytest.raises(resolver.NameResolutionError):
            srv.generate_protein_or_antibody(name)
    assert any("uniprot.org" in u and name in u for _, u, _ in abfang.aufrufe)


@pytest.mark.parametrize("name", sorted(GEHOSTET_NAME))
def test_alle_gehosteten_namenswege_stoppen_etikett(abfang, gehostet, name):
    from mcp.server.mcpserver.exceptions import ToolError

    try:
        _gehostet_rufen(gehostet, name, _gemischt_args(name, "CCO batch-7"))
    except ToolError as exc:
        assert "label" in str(exc)
    assert not abfang.aufrufe and not abfang.sockets


def test_kennzeichnung_und_nummerierung_ueberstimmen_keine_kette(abfang):
    for text in ("CCCCO II", "CCOCC III", "C batch-7", "CCCCO buffer", "NCCCC inhibitor", "CCOCC hydrochloride",
                 "NO donor ELN-4", "PBS buffer lot", "CO sample", "CCCCO, C reactive protein"):
        with pytest.raises(resolver.NameResolutionError, match="label"):
            resolver.resolve(text)
        assert not abfang.aufrufe, text


@pytest.mark.parametrize("text", [
    "SB 203580", "BI 2536", "CP 55940", "NSC 119875", "PCB 126", "BOC anhydride", "PBS solution",
    "COS cells", "PF 429242", "ICI 182780", "PCI 32765", "SNC 80", "SN 38", "BIBP 3226", "BIBN 4096",
    "PCC reagent", "BOP reagent", "CNO dihydrochloride", "BPO initiator", "NOS substrate",
    "CCN hydrochloride", "RecA CO", "vitamin CCO", "CCO II", "COC III", "CCO buffer",
    "NCC inhibitor", "COC hydrochloride", "CCO, C reactive protein", "N,N-dimethylformamide,CCO",
    "ClCCl reference", "ClCCBr reference", "reference_CCCC",
])
def test_code_oder_kurze_kette_bleibt_namensteil(text):
    assert resolver.structure_notation(text) is None
    assert srv._typed_structure(text) is None


@pytest.mark.parametrize("text", ["1S/C2H6O/c1-2-3/h3H,2H2,1H3", "InChI: 1S/C2H6O/c1-2-3/h3H,2H2,1H3",
                                  "InChI =1S/C2H6O/c1-2-3/h3H,2H2,1H3", "1S/H2O/h1H2"])
def test_unvollstaendige_inchi_bleibt_lokal(abfang, text):
    with pytest.raises(resolver.NameResolutionError, match="InChI=1S/"):
        resolver.resolve(text)
    assert "InChI=1S/" in srv.lookup(text)
    assert not abfang.aufrufe and not abfang.sockets


def test_unterstrich_oder_etikett_auch_bei_kleinen_strukturen(abfang):
    for text in ("c1ccccc1CCN_batch7", "batch7_c1ccccc1CCN", "reference_C=O", "C#N_reference",
                 "CO_batch7", "sample_Cl", "ClCCCCl_reference", "reference_ClCCCCl"):
        with pytest.raises(resolver.NameResolutionError, match="label"):
            resolver.resolve(text)
        assert "label" in srv.lookup(text)
        assert not abfang.aufrufe and not abfang.sockets, text


def test_datenschutzbeispiele_gehen_als_name_hinaus(abfang):
    for text in ("CCO reference", "CCCCNCCClbatch7", "PhCCNMe"):
        with pytest.raises(resolver.NameResolutionError) as err:
            resolver.resolve(text)
        assert err.value.kind == "not_found"
        assert any(f"/compound/name/{text}/" in u for _, u, _ in abfang.aufrufe)


@pytest.mark.parametrize("name", ["compare_molecules", "generate_mechanism"])
@pytest.mark.parametrize("index", [0, 1])
def test_mixed_pair_refused_before_any_name_lookup(abfang, gehostet, name, index):
    from mcp.server.mcpserver.exceptions import ToolError

    pair = ["Koffein", "Koffein"]
    pair[index] = "CCO batch-7"
    args = {"structures": pair} if name == "compare_molecules" else {"reaction_type": "sn2", "substrates": pair}
    with pytest.raises(ToolError, match="label"):
        _gehostet_rufen(gehostet, name, args)
    assert not abfang.aufrufe


@pytest.mark.parametrize("text", ["`CCBr`", "CCBr.", "SMILES: CCBr", "smiles: `CCBr`."])
def test_smiles_huellen_bleiben_lokal(abfang, gehostet, text):
    from mcp.server.mcpserver.exceptions import ToolError

    from chempane import remote

    for draw in (remote.remote_generate_molecule, resolver.resolve):
        try:
            draw(text)
        except (resolver.NameResolutionError, ValueError):
            pass
        assert not abfang.aufrufe and not abfang.sockets
    for name in sorted(GEHOSTET_NAME):
        try:
            _gehostet_rufen(gehostet, name, _gemischt_args(name, text))
        except ToolError:
            pass
        assert not abfang.aufrufe and not abfang.sockets, name


@pytest.mark.parametrize("text", ["CO.", "I.", "'NO'"])
def test_wrapped_abbreviation_suggests_full_name(text):
    from chempane import resolver

    with pytest.raises(ValueError, match="full compound name"):
        resolver.resolve(text)
