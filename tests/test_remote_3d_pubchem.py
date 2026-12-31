"""Tests für den PubChem-3D-Abruf im gehosteten generate_3d (mit Mock statt Netz)."""

from __future__ import annotations

import pytest
import requests
from rdkit import Chem
from rdkit.Chem import AllChem

from chempane import remote, structure3d
from chempane.resolver import Resolved


@pytest.fixture(autouse=True)
def _leerer_konformerspeicher(monkeypatch):
    monkeypatch.setattr(remote, "_CONFORMERS", {})


def _sdf_for(smiles: str, *, is_3d: bool = True) -> str:
    mol = Chem.AddHs(Chem.MolFromSmiles(smiles))
    if is_3d:
        params = AllChem.ETKDGv3()
        params.randomSeed = 42
        assert AllChem.EmbedMolecule(mol, params) == 0
    else:
        AllChem.Compute2DCoords(mol)
    return Chem.MolToMolBlock(mol)


class _Resp:
    def __init__(self, *, status_code=200, json_data=None, text=""):
        self.status_code = status_code
        self._json = json_data
        self.text = text

    def iter_content(self, chunk_size):
        data = self.text.encode()
        for start in range(0, len(data), chunk_size):
            yield data[start:start + chunk_size]

    def close(self):
        pass

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def json(self):
        if self._json is None:
            raise ValueError("no json")
        return self._json


def _mock_name(monkeypatch, smiles: str):
    """Löst einen Stoffnamen ohne Netz als Resolved(..., user_structure=False) auf."""
    mol = Chem.MolFromSmiles(smiles)
    monkeypatch.setattr(
        remote,
        "resolve",
        lambda _name: Resolved(smiles, mol, found_as="PubChem", user_structure=False),
    )


def _mock_requests(monkeypatch, *, sdf="", sdf_status=200, exc=None):
    calls: list[tuple[str, dict]] = []

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        if exc is not None:
            raise exc
        if "/record/SDF" in url:
            return _Resp(status_code=sdf_status, text=sdf)
        raise AssertionError(f"Unerwartete URL: {url}")

    monkeypatch.setattr(requests, "get", fake_get)
    return calls


def test_pubchem_3d_treffer_spart_einbettung(monkeypatch):
    smiles = "CCO"
    _mock_name(monkeypatch, smiles)
    calls = _mock_requests(monkeypatch, sdf=_sdf_for(smiles))

    embed_calls = 0

    def spy_embed(mol, **kwargs):
        nonlocal embed_calls
        embed_calls += 1
        raise AssertionError("embed_3d darf bei gültigem PubChem-3D-Eintrag nicht laufen")

    monkeypatch.setattr(structure3d, "embed_3d", spy_embed)

    payload = remote.remote_generate_3d("ethanol", label="ethanol")
    assert embed_calls == 0
    assert payload.name == "ethanol"
    assert payload.formula == "C2H6O"
    assert any(a["symbol"] == "H" for a in payload.atoms)
    assert len(calls) == 1
    inchikey = Chem.MolToInchiKey(Chem.MolFromSmiles(smiles))
    assert calls[0][0].endswith(f"/inchikey/{inchikey}/record/SDF?record_type=3d")


def test_ohne_pubchem_3d_eintrag_faellt_auf_embed_zurueck(monkeypatch):
    _mock_name(monkeypatch, "CCO")
    _mock_requests(monkeypatch, sdf="", sdf_status=404)

    embed_calls = 0
    echt = structure3d.embed_3d

    def spy_embed(mol, **kwargs):
        nonlocal embed_calls
        embed_calls += 1
        return echt(mol, **kwargs)

    monkeypatch.setattr(structure3d, "embed_3d", spy_embed)

    payload = remote.remote_generate_3d("ethanol")
    assert embed_calls == 1
    assert payload.formula == "C2H6O"


def test_falscher_inchikey_faellt_auf_embed_zurueck(monkeypatch):
    # Angefragt: Ethanol (CCO); PubChem liefert Methanol (CO)
    _mock_name(monkeypatch, "CCO")
    _mock_requests(monkeypatch, sdf=_sdf_for("CO"))

    embed_calls = 0
    echt = structure3d.embed_3d

    def spy_embed(mol, **kwargs):
        nonlocal embed_calls
        embed_calls += 1
        return echt(mol, **kwargs)

    monkeypatch.setattr(structure3d, "embed_3d", spy_embed)

    payload = remote.remote_generate_3d("ethanol")
    assert embed_calls == 1
    assert payload.formula == "C2H6O"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"exc": requests.Timeout("timeout")},
        {"sdf": "NOT AN SDF"},
        {"sdf": _sdf_for("CCO", is_3d=False)},
        {"sdf_status": 404},
    ],
)
def test_fehler_und_nicht_3d_fallen_still_zurueck(monkeypatch, kwargs):
    _mock_name(monkeypatch, "CCO")
    _mock_requests(monkeypatch, **kwargs)

    embed_calls = 0
    echt = structure3d.embed_3d

    def spy_embed(mol, **kwargs):
        nonlocal embed_calls
        embed_calls += 1
        return echt(mol, **kwargs)

    monkeypatch.setattr(structure3d, "embed_3d", spy_embed)

    payload = remote.remote_generate_3d("ethanol")
    assert embed_calls == 1
    assert payload.formula == "C2H6O"


def test_getipptes_smiles_geht_nie_nach_aussen(monkeypatch):
    smiles = "CC(=O)Oc1ccccc1C(=O)O"
    calls = _mock_requests(monkeypatch, sdf=_sdf_for(smiles))

    payload = remote.remote_generate_3d(smiles)

    assert payload.formula == "C9H8O4"
    assert calls == []


def test_name_und_cache_nutzen_pubchem_ohne_einbettung(monkeypatch):
    from unittest.mock import Mock

    from chempane import outbound, resolver

    monkeypatch.setattr(resolver, "_ROUTE_CACHE", {})
    monkeypatch.setattr(resolver, "_ROUTE_CACHE_SINCE", {})
    smiles = "CC(C)c1c(C(=O)Nc2ccccc2)c(-c2ccccc2)c(-c2ccc(F)cc2)n1CC[C@@H](O)C[C@@H](O)CC(=O)O"
    sdf = _sdf_for(smiles)
    calls = []
    slot = Mock(wraps=outbound.pubchem_slot)
    monkeypatch.setattr(outbound, "pubchem_slot", slot)

    def get(url, **kwargs):
        calls.append(url)
        if "/name/" in url:
            return _Resp(json_data={"PropertyTable": {"Properties": [{"SMILES": smiles}]}})
        assert "/record/SDF" in url
        return _Resp(text=sdf)

    monkeypatch.setattr(requests, "get", get)
    embed = Mock(side_effect=AssertionError("Einbettung trotz Treffer"))
    monkeypatch.setattr(structure3d, "embed_3d", embed)
    for i in range(2):
        start = len(calls)
        assert remote.remote_generate_3d("atorvastatin").formula == "C33H35FN2O5"
        assert any("/name/" in url for url in calls[start:]) == (i == 0)
        assert sum("/record/SDF" in url for url in calls[start:]) == (1 if i == 0 else 0)
        embed.assert_not_called()
    assert slot.call_count == len(calls)


@pytest.mark.parametrize(("requested", "supplied", "accept"), [
    ("CC(O)C(=O)O", "C[C@H](O)C(=O)O", True),
    ("C[C@H](O)C(=O)O", "C[C@@H](O)C(=O)O", False),
    ("CCO", "CO", False),
    ("CC(=O)O", "CC(=O)[O-]", False),
    ("CCO", "[13CH3]CO", False),
    ("[13CH3]CO", "CCO", False),
    ("C/C=C/C", "C/C=C\\C", False),
])
def test_identitaet_des_konformers(requested, supplied, accept):
    key = Chem.MolToInchiKey(Chem.MolFromSmiles(requested))
    assert remote._matches_3d_identity(key, Chem.MolFromSmiles(supplied)) is accept


def test_ibuprofen_zeigt_eine_moegliche_form(monkeypatch):
    _mock_name(monkeypatch, "CC(C)Cc1ccc(C(C)C(=O)O)cc1")
    _mock_requests(monkeypatch, sdf=_sdf_for("CC(C)Cc1ccc([C@H](C)C(=O)O)cc1"))
    result = remote.remote_generate_3d("ibuprofen")
    assert result.subtitle == "PubChem 3D · Computed conformer · Stereo unspecified, one possible form shown"


def test_ein_abruf_nur_mit_restzeit_nach_drossel(monkeypatch):
    from chempane import databases, outbound

    calls = _mock_requests(monkeypatch, sdf=_sdf_for("CCO"))
    now = [100.0]
    monkeypatch.setattr(databases, "monotonic", lambda: now[0], raising=False)
    monkeypatch.setattr(outbound, "pubchem_slot", lambda: now.__setitem__(0, now[0] + 1.75))
    key = Chem.MolToInchiKey(Chem.MolFromSmiles("CCO"))
    assert databases.pubchem_3d_sdf_by_inchikey(key)
    assert len(calls) == 1
    assert calls[0][0].endswith(f"/inchikey/{key}/record/SDF?record_type=3d")
    assert calls[0][1]["timeout"] == pytest.approx(1.25)


def test_langsame_antwort_blockiert_nicht_den_rueckfall(monkeypatch):
    import threading

    from chempane import databases

    release = threading.Event()
    started = threading.Event()
    finished = threading.Event()

    def slow(*args, **kwargs):
        started.set()
        release.wait(2)
        finished.set()
        return _Resp(status_code=404)

    monkeypatch.setattr(requests, "get", slow)
    try:
        assert databases.pubchem_3d_sdf_by_inchikey("key", timeout=0.15) is None
        assert started.is_set()
        assert not release.is_set()
        assert finished.is_set() is False
    finally:
        release.set()


def test_sdf_bricht_beim_lesen_ab(monkeypatch):
    from chempane import databases

    read = []
    closed = []

    class Oversized(_Resp):
        def iter_content(self, chunk_size):
            for _ in range(10):
                read.append(chunk_size)
                yield b"x" * chunk_size

        def close(self):
            closed.append(True)

    monkeypatch.setattr(databases, "_PUBCHEM_3D_MAX_BYTES", 1024)
    def get(*args, **kwargs):
        assert kwargs["stream"] is True
        return Oversized()

    monkeypatch.setattr(requests, "get", get)
    assert databases.pubchem_3d_sdf_by_inchikey("key") is None
    assert read and sum(read[:-1]) <= 1024 < sum(read)
    assert closed == [True]


@pytest.mark.parametrize(("requested", "supplied"), [
    ("Oc1ccccn1", "O=c1cccc[nH]1"),
    ("CC([NH3+])C(=O)[O-]", "CC(N)C(=O)O"),
])
def test_gleicher_standardkey_aber_andere_protonenlage(monkeypatch, requested, supplied):
    mol = Chem.MolFromSmiles(requested)
    assert Chem.MolToInchiKey(mol) == Chem.MolToInchiKey(Chem.MolFromSmiles(supplied))
    _mock_requests(monkeypatch, sdf=_sdf_for(supplied))
    assert remote._pubchem_3d_mol(mol) is None


def test_stereohinweis_unterscheidet_amidine_und_offene_konfiguration():
    faelle = {
        "NC(=N)N": False,
        "CC(=N)N": False,
        "CN(C)C(=N)N=C(N)N": False,
        "CN(C)C(=N)NC(=N)N": False,
        "N=C(N)NCCC[C@H](N)C(=O)O": False,
        "N=C(N)NCCCC(N)C(=O)O": True,
        "CC=CC": True,
        "C/C=C/C": False,
        "OC1OC(O)C(O)C(O)C1O": True,
        "CC=NO": True,
        "CC(N)=NO": True,
        "CC(=NC)N": True,
    }
    assert {s: "Stereo unspecified" in remote.remote_generate_3d(s).subtitle for s in faelle} == faelle


def test_konformer_nach_struktur_ohne_label_und_getrennt_vom_namen(monkeypatch):
    from unittest.mock import Mock

    embed = Mock(wraps=structure3d.embed_3d)
    monkeypatch.setattr(structure3d, "embed_3d", embed)
    calls = _mock_requests(monkeypatch, sdf=_sdf_for("CCO"))
    a = remote.remote_generate_3d("CCO", label="first")
    b = remote.remote_generate_3d("OCC", label="second")
    assert a.atoms == b.atoms and b.name == "second" and not calls
    assert embed.call_count == 1
    with monkeypatch.context() as patch:
        _mock_name(patch, "CCO")
        for name in ("ethanol", "ethyl alcohol"):
            assert remote.remote_generate_3d(name).subtitle.startswith("PubChem 3D")
        assert len(calls) == 1
    assert remote.remote_generate_3d("CCO").subtitle.startswith("RDKit 3D")
    assert len(calls) == embed.call_count == 1


def test_konformer_trennt_tautomere_und_verfaellt(monkeypatch):
    from unittest.mock import Mock

    embed = Mock(wraps=structure3d.embed_3d)
    monkeypatch.setattr(structure3d, "embed_3d", embed)
    for s in ("Oc1ccccn1", "O=c1cccc[nH]1") * 2:
        remote.remote_generate_3d(s)
    assert embed.call_count == 2
    now = remote.time.monotonic()
    monkeypatch.setattr(remote, "time", Mock(wraps=remote.time, monotonic=lambda: now + 301))
    remote.remote_generate_3d("Oc1ccccn1")
    assert embed.call_count == 3


def test_stereohinweis_schweigt_wenn_der_kaefig_alles_festlegt():
    """Cuban und Adamantan haben genau eine Form; RDKit nennt die Brückenköpfe trotzdem offen."""
    faelle = {
        "C12C3C4C1C5C2C3C45": False,  # Cuban
        "C1C2CC3CC1CC(C2)C3": False,  # Adamantan
        "C1CC2CCC1C2": False,  # Norbornan
        "CC(O)C12CC3CC(CC(C3)C1)C2": True,  # 1-Adamantylethanol: Carbinol-C offen
        "CC1(C)C2CCC1(C)C(=O)C2": True,  # Campher: zwei Enantiomere
        "C1CCC2CCCCC2C1": True,  # Decalin: cis/trans
        "CC1CCC(C)CC1": True,  # 1,4-Dimethylcyclohexan: cis/trans
    }
    assert {s: remote._has_open_stereo(Chem.MolFromSmiles(s)) for s in faelle} == faelle
