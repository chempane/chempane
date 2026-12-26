"""Tests für den PubChem-3D-Abruf im gehosteten generate_3d (mit Mock statt Netz)."""

from __future__ import annotations

import pytest
import requests
from rdkit import Chem
from rdkit.Chem import AllChem

from chempane import remote, structure3d
from chempane.resolver import Resolved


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


def _mock_requests(monkeypatch, *, cid=702, cid_status=200, sdf="", sdf_status=200, exc=None):
    calls: list[tuple[str, dict]] = []

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        if exc is not None:
            raise exc
        if "/cids/JSON" in url:
            if cid_status != 200 or cid is None:
                return _Resp(status_code=cid_status if cid_status != 200 else 404)
            return _Resp(json_data={"IdentifierList": {"CID": [cid]}})
        if "/record/SDF" in url:
            return _Resp(status_code=sdf_status, text=sdf)
        raise AssertionError(f"Unerwartete URL: {url}")

    monkeypatch.setattr(requests, "get", fake_get)
    return calls


def test_pubchem_3d_treffer_spart_einbettung(monkeypatch):
    smiles = "CCO"
    _mock_name(monkeypatch, smiles)
    calls = _mock_requests(monkeypatch, cid=702, sdf=_sdf_for(smiles))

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
    assert len(calls) == 2
    inchikey = Chem.MolToInchiKey(Chem.MolFromSmiles(smiles))
    assert f"/inchikey/{inchikey}/cids/JSON" in calls[0][0]
    assert "/cid/702/record/SDF?record_type=3d" in calls[1][0]


def test_ohne_pubchem_3d_eintrag_faellt_auf_embed_zurueck(monkeypatch):
    _mock_name(monkeypatch, "CCO")
    _mock_requests(monkeypatch, cid=5234, sdf="", sdf_status=404)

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
    _mock_requests(monkeypatch, cid=887, sdf=_sdf_for("CO"))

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
        {"cid": 702, "sdf": "NOT AN SDF"},
        {"cid": 702, "sdf": _sdf_for("CCO", is_3d=False)},
        {"cid": None, "cid_status": 404},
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
    calls = _mock_requests(monkeypatch, cid=2244, sdf=_sdf_for(smiles))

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
        if "/cids/" in url:
            return _Resp(json_data={"IdentifierList": {"CID": [60823]}})
        assert "/record/SDF" in url
        return _Resp(text=sdf)

    monkeypatch.setattr(requests, "get", get)
    embed = Mock(side_effect=AssertionError("Einbettung trotz Treffer"))
    monkeypatch.setattr(structure3d, "embed_3d", embed)
    for i in range(2):
        start = len(calls)
        assert remote.remote_generate_3d("atorvastatin").formula == "C33H35FN2O5"
        assert any("/name/" in url for url in calls[start:]) == (i == 0)
        assert sum("/record/SDF" in url for url in calls[start:]) == 1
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
    assert result.subtitle == "PubChem 3D · Stereo unspecified, one possible form shown"
