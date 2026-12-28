"""Gehostete Rückgratspur und Grenzen."""
import asyncio
import gzip
from contextvars import ContextVar
from pathlib import Path

import pytest
import requests
from mcp.server.mcpserver.exceptions import ToolError

from chempane import protein_structure as ps
from chempane import remote, resolver, server


@pytest.fixture(autouse=True)
def isolated_uniprot(monkeypatch):
    from chempane import databases

    monkeypatch.setattr(databases, "_PROTEIN_RESULTS", {})
    monkeypatch.setattr(databases, "_UNIPROT_RESUME", 0.0)


FIX = Path(__file__).parent / "__fixtures__" / "pdb"
TOOL = "generate_protein_or_antibody"


@pytest.fixture
def calls(monkeypatch):
    urls = []

    def get(url, **kw):
        assert kw["stream"] and not kw["allow_redirects"]
        urls.append(url)
        r = requests.Response()
        r.status_code = 200
        r._content_consumed = True
        if "best_structures/" in url:
            r.status_code, r._content = 404, b"{}"
        elif "prediction/" in url:
            r._content = (FIX / "af_P60716.json").read_bytes()
        else:
            key = url.split("/")[4].removesuffix(".cif")
            r._content = gzip.decompress((FIX / f"{key}.cif.gz").read_bytes())
        return r

    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr(server, "write_files", lambda *a: pytest.fail("file write"))
    monkeypatch.setattr(ps, "_HOSTED_CACHE", {}, raising=False)
    return urls


def call(name):
    host = remote.create_remote_server((TOOL,))
    return asyncio.run(host.call_tool(TOOL, {"name": name}))


@pytest.mark.parametrize("name,key", [
    ("insulin", "3I40"), ("hemoglobin", "2HHB"), ("lysozyme", "1LYZ"), ("trypsin", "2PTN"),
    ("GFP", "1GFL"), ("carbonic anhydrase II", "3KS3"), ("trastuzumab", "1N8Z"), ("IgG", "1HZH"),
])
def test_trace(calls, name, key):
    result = call(name)
    data = result.structured_content
    assert data["remote"] and not data.get("files")
    assert len(result.model_dump_json()) < 110000
    view = data["protein"]
    assert view["source"] == "pdb" and view["identifier"] == key
    # Das Panel zeichnet Bänder oder, ohne WebGL, die Spur: der Text legt sich nicht fest.
    assert "trace" not in view["subtitle"] and "trace" not in data["message"]
    assert view["subtitle"].startswith(f"PDB {key}") and view["chains"]
    assert calls == [ps._MODELSERVER_URL.format(pdb=key)]
    call(name)
    assert len(calls) == 1


def test_gene(calls, monkeypatch):
    monkeypatch.setattr(resolver, "_gene_lookup", lambda name: dict(
        accession="P60716", name="Lipoyl synthase", gene="lipA", organism="Escherichia coli",
        domain="bacterium", reviewed=True, length=321, mass=36072, others=[]))
    view = call("LipA").structured_content["protein"]
    assert view["source"] == "alphafold" and view["identifier"] == "AF-P60716-F1-model_v6"
    assert view["plddtMean"] > 90 and len(calls) == 3


def test_limits(calls, monkeypatch):
    with remote._PROTEIN_SLOT, pytest.raises(ToolError, match="busy"):
        call("insulin")
    with pytest.raises(ToolError, match="specific"):
        call("unknownexample")
    with pytest.raises(ToolError, match="120"):
        call("x" * 121)
    assert not calls
    monkeypatch.setattr(ps, "_HOSTED_BYTES", 100)
    with pytest.raises(ToolError, match="large"):
        call("insulin")
    assert not ps._HOSTED_CACHE


def test_foreign_model_url(calls):
    with pytest.raises(ps.StructureUnavailable):
        ps._hosted_get("https://example.org/a.cif")
    assert not calls


def test_memory_pressure_before_fetch(calls, monkeypatch):
    monkeypatch.setattr(remote, "_protein_memory_busy", lambda: True)
    with pytest.raises(ToolError, match="busy"):
        call("insulin")
    assert not calls


def test_hosted_residue_limit(calls, monkeypatch):
    monkeypatch.setattr(ps, "_HOSTED_RESIDUES", 50)
    with pytest.raises(ToolError, match="50"):
        call("insulin")


def test_only_protein_fields(calls):
    assert set(call("insulin").structured_content) == {
        "type", "name", "subtitle", "message", "protein", "remote", "remoteTools"
    }


def test_cached_structures_are_bounded(calls):
    for name in ("insulin", "lysozyme", "hemoglobin", "insulin"):
        call(name)
    assert len(calls) == 4 and len(ps._HOSTED_CACHE) == 2


def test_protein_source_outage(monkeypatch):
    from chempane import databases

    def offline(*a, **kw):
        raise requests.ConnectionError()

    monkeypatch.setattr(requests, "get", offline)
    monkeypatch.setattr(resolver, "_protein_lookup", databases.uniprot_protein)
    with pytest.raises(ToolError, match="Retry later"):
        call("aquaporin")


@pytest.mark.parametrize("name", ["generate_molecule", "generate_3d"])
def test_active_protein_hint(name):
    for tools in ((name,), (name, TOOL)):
        host = remote.create_remote_server(tools)
        with pytest.raises(ToolError) as err:
            asyncio.run(host.call_tool(name, {"name_or_smiles": "insulin"}))
        assert (TOOL in str(err.value)) == (TOOL in tools)


@pytest.mark.parametrize("platform,available,limit,used,inactive,busy", [
    ("linux", 164988, None, None, None, False),
    ("linux", 32000, None, None, None, True),
    ("linux", 164988, 512, 451, 244, False),
    ("linux", 164988, 512, 451, 0, True),
    ("linux", 32000, 512, 100, 0, True),
    ("linux", None, 512, 200, 0, False),
    ("linux", None, None, None, None, True),
    ("darwin", None, None, None, None, False),
])
def test_memory_sources(monkeypatch, platform, available, limit, used, inactive, busy):
    import sys

    files = {}
    if available is not None:
        files["/proc/meminfo"] = f"MemTotal: 472524 kB\nMemAvailable: {available} kB\n"
    if limit is not None:
        files["/sys/fs/cgroup/memory.max"] = str(limit << 20)
        files["/sys/fs/cgroup/memory.current"] = str(used << 20)
        files["/sys/fs/cgroup/memory.stat"] = f"file 123\ninactive_file {inactive << 20}\n"

    def read(path):
        if str(path) not in files:
            raise FileNotFoundError
        return files[str(path)]

    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(Path, "read_text", read)
    assert remote._protein_memory_busy() is busy


def test_protein_charges_shared_cpu(calls):
    call("insulin")
    assert remote._EMBED_BUDGET.emergency.spent > 0


@pytest.mark.parametrize("name", [
    "MKTAYIAKQRQISFVK", "sequence MKTAYIAK", "peptide:KVFGR", "ACGUACGU", "atggccattgta",
    "AUG GCC UUA", ">name", "Lys-Val-Phe-Gly-Arg", "GlyAlaSer", "PhCCNMe", "MKT\u200bAYIAK",
    "BSYNRYMUTXBXSQ-UHFFFAOYSA-N", "CCO reference", "A\u2060BC", "A\u00a0BC",
])
def test_private_input_never_looked_up(name, monkeypatch):
    attempted = []

    def spy(*args, **kwargs):
        attempted.append(args)

    monkeypatch.setattr(resolver, "_protein_lookup", spy)
    monkeypatch.setattr(resolver, "_gene_lookup", spy)
    with pytest.raises(ToolError):
        call(name)
    assert not attempted


def test_disclose_unrecognized_text():
    assert "any other text" in remote._privacy_fields(("generate_molecule", TOOL))["elsewhere"]


@pytest.mark.parametrize("name", ["p53", "TP53", "EGFR", "BRCA1", "KRAS", "INS", "GAPDH"])
def test_human_symbols(calls, monkeypatch, name):
    from chempane import databases

    gene = "TP53" if name == "p53" else name

    def search(query, timeout, **kwargs):
        assert gene in query and "9606" in query
        return [{"genes": [{"geneName": {"value": gene}}], "primaryAccession": "P60716",
                 "organism": {"taxonId": 9606, "scientificName": "Homo sapiens"}}]

    monkeypatch.setattr(databases, "_gene_search", search)
    assert "Homo sapiens" in call(name).structured_content["message"]


def test_network_outside_cpu_and_deadline(calls, monkeypatch):
    import time
    from threading import Event

    started = Event()
    release = Event()

    def stall(*args, **kwargs):
        started.set()
        release.wait(2)
        raise requests.ConnectionError()

    monkeypatch.setattr(requests, "get", stall)
    monkeypatch.setattr(ps, "_HOSTED_SECONDS", 0.15, raising=False)
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(1) as pool:
        start = time.monotonic()
        result = pool.submit(call, "insulin")
        try:
            assert started.wait(1)
            assert not remote._CPU_SLOT.locked()
            with pytest.raises(ToolError, match="Retry"):
                result.result(timeout=1)
            assert time.monotonic() - start < 1
        finally:
            release.set()


def test_no_partial_model_in_cache(calls):
    token = ps.HOSTED.set(True)
    try:
        with pytest.raises(ps.StructureUnavailable):
            ps.pdb_backbone("3I40", ["A", "Z"])
        assert not ps._HOSTED_CACHE
    finally:
        ps.HOSTED.reset(token)


@pytest.mark.parametrize("value", ["?", "nan"])
def test_invalid_coordinate(calls, monkeypatch, value):
    import re

    get = requests.get

    def invalid(*args, **kwargs):
        r = get(*args, **kwargs)
        r._content = re.sub(rb"(ATOM\s+2\s.*?)(-?\d+\.\d{2,3})", rb"\1" + value.encode(), r.content, count=1)
        return r

    monkeypatch.setattr(requests, "get", invalid)
    with pytest.raises(ToolError, match="unavailable"):
        call("insulin")
    assert not ps._HOSTED_CACHE


def test_bounded_sheet():
    row = {"beg_label_asym_id": "A", "beg_label_seq_id": "1", "end_label_seq_id": "50000"}
    token = ps.HOSTED.set(True)
    try:
        assert not ps._ss_map({"_struct_sheet_range": [row]})
    finally:
        ps.HOSTED.reset(token)


def test_disambiguation(calls, monkeypatch):
    from chempane import protein_catalog

    choice = protein_catalog.curated_choice("insulin")
    choice.others = [{"name": "other hit"}]
    choice.by_name_for = "missing symbol"
    choice.other_reading = "second reading"
    monkeypatch.setattr(resolver, "protein_choice", lambda _: choice)
    text = call("insulin").structured_content["message"]
    for term in ("other hit", "missing symbol", "second reading", "porcine insulin"):
        assert term in text


def test_no_hidden_heme_claim(calls):
    assert "with its four hemes" not in call("hemoglobin").structured_content["message"]


@pytest.mark.parametrize("pdb", ["1ATJ", "8U4C"])
def test_large_entry_uses_chain(calls, pdb):
    token = ps.HOSTED.set(True)
    try:
        with pytest.raises((FileNotFoundError, ps.StructureUnavailable)):
            ps.pdb_backbone(pdb, ["A"])
        assert "/atoms?" in calls[0] and "auth_asym_id=A" in calls[0]
    finally:
        ps.HOSTED.reset(token)


def test_protocol_error_is_retryable(monkeypatch):
    def bad(*args, **kwargs):
        raise requests.exceptions.BaseHTTPError("broken response")

    monkeypatch.setattr(requests, "get", bad)
    with pytest.raises(ToolError, match="unavailable"):
        call("insulin")


@pytest.mark.parametrize("name", ["EGFR human", "human TP53", "KRAS Homo sapiens"])
def test_human_qualifier(name):
    assert remote._protein_input(name)[1] in {"EGFR", "TP53", "KRAS"}


@pytest.mark.parametrize("name", ["MKT AYI AKQ", "AGUC-UAAG", "DNA ATGCA", "peptide MKTAY", "aUgCuA", "Ala:Gly"])
def test_sequence_variants_stay_local(name):
    with pytest.raises(ValueError):
        remote._protein_input(name)


@pytest.mark.parametrize("name", [
    "DNA polymerase", "RNA polymerase II", "ATP synthase", "DNA gyrase", "NADH dehydrogenase",
    "HIV protease", "HIV-1 protease", "PTEN", "MYC", "ACTB", "ALB", "JAK2", "CDK2", "ACE2", "HER2", "MDM2",
    "BCL2", "PCNA", "GFP", "BSA", "HRP", "CFTR", "human PTEN", "TNF alpha", "HMG-CoA reductase",
    "GTPase KRAS", "insulin receptor", "p53", "TP53", "COX-2", "PARP1", "mTOR", "LDL receptor", "MHC class I",
    "AMP deaminase", "cAMP receptor protein", "BRAF", "CRP", "TIM barrel", "ALK",
])
def test_protein_names_accepted(name):
    assert remote._protein_input(name)[0] == name


@pytest.mark.parametrize("name", [
    "MKTAYIAKQRQISFVKSHFSRQ", "ACDEFGHIKLMNPQRSTVWY", "ATGGCCATTGTAATGG", "Lys-Val-Phe-Gly-Arg",
    "peptide:KVFGR", "BSYNRYMUTXBXSQ-UHFFFAOYSA-N", "PhCCNMe", "KVFGRCELAAAMKRHGLDN",
    "human MKTAYIAK", "protein atggccattgta", "protein GlyAlaSer", "human CCO",
    "CCO", "P69905", "DNA ATGCA human", "MKTAYIAK kinase", "AUG GCC UUA",
    "Lys Val Phe", "mkt ayi akq", "Lys Gly protein", "protein MKTAYIAKASE",
])
def test_protein_non_names_rejected(name):
    with pytest.raises(ValueError):
        remote._protein_input(name)


@pytest.mark.parametrize("name", ["PTEN", "human MYC", "ACTB human", "JAK2", "MKTAY", "ABC123"])
def test_short_symbols_use_human_gene_search(name):
    assert remote._protein_input(name)[1] == name.replace("human", "").strip()


@pytest.mark.parametrize("name", ["GFP", "BSA", "HRP", "DNA polymerase", "ATP synthase"])
def test_protein_names_keep_name_lookup(name):
    assert remote._protein_input(name)[1] is None


def test_unknown_gene_asks_for_name_and_species(monkeypatch):
    from chempane import databases

    monkeypatch.setattr(databases, "human_gene", lambda symbol: None)
    with pytest.raises(ToolError, match="full protein name and species"):
        call("PTEN")


def test_short_peptide_disclosure():
    assert "short peptides" in remote._privacy_fields(("generate_molecule", TOOL))["elsewhere"]


@pytest.mark.parametrize("name", [
    "transferrin", "ferritin", "vimentin", "E-cadherin", "creatine kinase",
    "Epidermal growth factor receptor", "Zinc finger protein 669", "Cytochrome P450 2D7",
    "Transmembrane protein 105", "Small integral membrane protein 26",
])
def test_words_and_numbers_are_not_sequences(name):
    assert remote._protein_input(name) == (name, None)


@pytest.mark.parametrize("symbol", ["CBS", "FOS", "PNP", "ICOS", "CCNC"])
def test_human_genes_with_structure_spelling(symbol):
    assert remote._protein_input(symbol) == (symbol, symbol)


def test_partial_entry_and_gene_reading(calls, monkeypatch):
    from chempane import databases

    monkeypatch.setattr(databases, "human_gene", lambda gene: dict(
        accession="P60716", name="Example", gene=gene, organism="Homo sapiens", length=999))
    data = call("MBP").structured_content
    assert "of 999 residues in the UniProt entry" in data["protein"]["subtitle"]
    assert "Read as a human gene symbol. For another protein give the full name and species." in data["message"]


def test_sequence_disclosure():
    assert "including sequences that are not recognised" in remote._privacy_fields(("generate_molecule", TOOL))["elsewhere"]


@pytest.mark.parametrize("alphabet,minimum", [("ACDEFGHIKLMNPQRSTVWY", 10), ("ACGT", 12)])
def test_random_chains_and_numbered_names(alphabet, minimum):
    import random

    rng = random.Random(1516)
    for _ in range(1000):
        chain = "".join(rng.choices(alphabet, k=rng.randint(minimum, 120)))
        with pytest.raises(ValueError):
            remote._protein_input(chain)
    for number in range(100, 1100):
        assert remote._protein_input(f"Membrane protein {number}")[1] is None


@pytest.mark.parametrize("name", [
    "Protein PIGBOS1", "Protein SFI1 homolog", "26S proteasome subunit", "RNA polymerase III",
    "SH3 domain-containing protein", "Peptide chain release factor 1", "Calcitonin gene-related peptide 2",
    "Gastrin-releasing peptide", "Phosphatidate cytidylyltransferase",
])
def test_protein_words_with_domain_or_chain_labels(name):
    assert remote._protein_input(name) == (name, None)


@pytest.mark.parametrize("name", ["Zinc finger CCCH domain-containing protein 3", "Heat shock protein HSP 90-alpha"])
def test_domain_labels_in_names(name):
    assert remote._protein_input(name) == (name, None)


@pytest.mark.parametrize("name", ["peptide KVFGR human", "peptide mktayiaq", "peptide MKTAY mouse"])
def test_explicit_peptide_label(name):
    with pytest.raises(ValueError):
        remote._protein_input(name)


@pytest.mark.parametrize("name,primary,alias,acc,pdb,chain", [
    ("transferrin", "Serotransferrin", False, "P02787", "2HAV", "A"),
    ("human transferrin", "Serotransferrin", False, "P02787", "2HAV", "A"),
    ("E-cadherin", "Cadherin-1", True, "P12830", "7STZ", "C"),
])
def test_hosted_short_names_prefer_human(monkeypatch, calls, name, primary, alias, acc, pdb, chain):
    from urllib.parse import unquote

    from chempane import databases, protein_catalog

    short = name.removeprefix("human ")
    desc = {"recommendedName": {"fullName": {"value": primary}}}
    key = {"shortNames": [{"value": short}]}
    if alias:
        desc["alternativeNames"] = [dict(key, fullName={"value": "Epithelial cadherin"})]
    else:
        desc["recommendedName"].update(key)
    human = {"primaryAccession": acc, "proteinDescription": desc,
             "organism": {"taxonId": 9606, "scientificName": "Homo sapiens"}}
    fish = {"primaryAccession": "FISH", "organism": {"scientificName": "Danio rerio"},
            "proteinDescription": {"recommendedName": {"fullName": {"value": short}}}}
    seen = []

    def search(url, timeout):
        seen.append(unquote(url))
        r = requests.Response()
        r.status_code = 200
        r.json = lambda: {"results": [human] if "organism_id:9606" in seen[-1] else [fish]}
        return r

    def load(choice):
        assert choice.accession == (acc,)
        assert (choice.structure.pdb, choice.structure.chains) == (pdb, (chain,))
        return ps.pdb_backbone("1LYZ", ["A"])

    monkeypatch.setattr(databases, "_protein_request", search)
    monkeypatch.setattr(resolver, "_protein_lookup", lambda n: databases.uniprot_protein(
        protein_catalog.organism_hint(n)[0], organism=protein_catalog.organism_hint(n)[1]))
    monkeypatch.setattr(server, "_load_protein_structure", load)
    msg = call(name).structured_content["message"]
    assert primary in msg and "Homo sapiens" in msg and len(seen) == 1
    assert ("iron-free" if pdb == "2HAV" else "EC1") in msg


@pytest.mark.parametrize("name,genes", [
    ("actin", ("ACTB", "ACTG1")), ("human actin", ("ACTB", "ACTG1")),
    ("collagen", ("COL1A1", "COL2A1")), ("creatine kinase", ("CKM", "CKB")),
    ("DNA polymerase", ("POLA1", "POLB")), ("ferritin", ("FTH1", "FTL")),
    ("ATP synthase", ("ATP5F1A", "ATP5F1B")),
])
def test_family_asks_for_retryable_members(calls, name, genes):
    with pytest.raises(ToolError) as err:
        call(name)
    assert not calls and "insulin" not in str(err.value)
    for symbol in genes:
        assert symbol in str(err.value)
        assert remote._protein_input(symbol)[1] == symbol


def test_mbp_fragment_is_not_a_full_fold(monkeypatch, calls):
    from chempane import databases

    monkeypatch.setattr(databases, "human_gene", lambda gene: dict(
        accession="P02686", name="Myelin basic protein", gene=gene, organism="Homo sapiens", length=304))
    monkeypatch.setattr(server, "_load_protein_structure", lambda choice: ps.pdb_backbone("1LYZ", ["A"]))
    assert "bound peptide" in call("MBP").structured_content["message"]


def test_more_than_one_human_variant_requires_a_choice(monkeypatch, calls):
    monkeypatch.setattr(resolver, "_protein_lookup", lambda name: dict(
        name="Aquaporin-0", accession="P30301", organism="Homo sapiens",
        others=[{"name": "Aquaporin-1", "accession": "P29972"}]))
    with pytest.raises(ToolError, match="Aquaporin-0.*Aquaporin-1"):
        call("aquaporin")
    assert not calls


def test_explicit_zebrafish_does_not_default_to_human():
    from chempane import protein_catalog

    assert protein_catalog.organism_hint("zebrafish E-cadherin") == ("e-cadherin", "Danio rerio")
    assert not protein_catalog.human_family_prompt("Danio rerio actin")


def test_explicit_species_never_substituted(monkeypatch, calls):
    from chempane import databases

    def search(url, timeout):
        assert "Danio%20rerio" in url
        r = requests.Response()
        r.status_code = 200
        r.json = lambda: {"results": [{
            "primaryAccession": "P12830", "organism": {"scientificName": "Homo sapiens"},
            "proteinDescription": {"recommendedName": {"fullName": {"value": "E-cadherin"}}},
        }]}
        return r

    monkeypatch.setattr(databases, "_protein_request", search)
    monkeypatch.setattr(resolver, "_protein_lookup", lambda n: databases.uniprot_protein(
        "E-cadherin", organism="Danio rerio"))
    with pytest.raises(ToolError, match="specific"):
        call("zebrafish E-cadherin")
    assert not calls


@pytest.mark.parametrize("accession,pdb,detail", [
    ("P09884", "4QCL", "V516A"), ("Q07864", "9NE6", "PCNA"),
])
def test_polymerase_examples_identify_construct(accession, pdb, detail):
    from chempane import protein_catalog

    choice = protein_catalog.from_gene_record(dict(accession=accession, organism="Homo sapiens"), "polymerase")
    protein_catalog.select_hosted_example(choice)
    assert (choice.structure.pdb, choice.structure.chains) == (pdb, ("A",))
    assert detail in choice.structure.note


@pytest.mark.parametrize("accession,pdb,detail", [
    ("P02452", "29OC", "C-propeptide"), ("P02458", "5NIR", "vWC"), ("P25705", "8H9E", "F1"), ("P15056", "8VYS", "V600E"),
    ("P60709", "8OI8", "R183W"), ("P00533", "7SYD", "extracellular"), ("P38398", "8RS8", "BRCT"),
])
def test_dynamic_structure_note_follows_pdb_id(calls, monkeypatch, accession, pdb, detail):
    monkeypatch.setattr(resolver, "_protein_lookup", lambda name: dict(
        name="Example", accession=accession, organism="Homo sapiens"))

    def load(choice):
        choice.structure.pdb = pdb
        choice.structure.chains = ("A",)
        return ps.pdb_backbone("1LYZ", ["A"])

    monkeypatch.setattr(server, "_load_protein_structure", load)
    assert detail in call("example protein").structured_content["protein"]["subtitle"]


def test_apolipoprotein_example_identifies_truncation():
    from chempane import protein_catalog

    choice = protein_catalog.from_uniprot_record({"accession": "P02647"}, "Apolipoprotein A-I")
    protein_catalog.select_hosted_example(choice)
    assert choice.structure.pdb == "3R2P" and "truncated" in choice.structure.note


def test_collagen_example_shows_three_chains():
    from chempane import protein_catalog

    choice = protein_catalog.from_gene_record(dict(accession="P02458", organism="Homo sapiens"), "COL2A1")
    protein_catalog.select_hosted_example(choice)
    assert (choice.structure.pdb, choice.structure.chains) == ("6HG7", ("A", "B", "C"))
    assert "engineered triple helix" in choice.structure.note


def _reviewed(primary, alias="", species="Homo sapiens"):
    desc = {"recommendedName": {"fullName": {"value": primary}}}
    if alias:
        desc["alternativeNames"] = [{"fullName": {"value": alias}}]
    return {"primaryAccession": "P12345", "proteinDescription": desc,
            "organism": {"scientificName": species}, "sequence": {"length": 300}}


@pytest.mark.parametrize("query,primary,alias,other", [
    ("beta-lactamase", "Dipeptidase 1", "Beta-lactamase", "Beta-lactamase TEM"),
    ("transferase", "Other synthase", "Transferase", "Transferase alpha"),
    ("histone H3", "Histone H3-7", "", "Histone H3.1"),
    ("tubulin", "Tubulin alpha chain", "", "Tubulin beta chain"),
    ("example", "Example D", "", "Example 2"),
])
def test_hosted_conflicts_require_candidates(monkeypatch, calls, query, primary, alias, other):
    from chempane import databases

    def search(url, timeout):
        r = requests.Response()
        r.status_code = 200
        entry = _reviewed(primary, alias) if "9606" in url else _reviewed(other, species="Other species")
        r.json = lambda: {"results": [entry]}
        return r

    monkeypatch.setattr(databases, "_protein_request", search)
    monkeypatch.setattr(resolver, "_protein_lookup", databases.uniprot_protein)
    with pytest.raises(ToolError) as err:
        call(query)
    assert other in str(err.value) and not calls


def test_single_suffix_is_not_a_match(monkeypatch):
    from chempane import databases

    r = requests.Response()
    r.status_code = 200
    r.json = lambda: {"results": [_reviewed("Example D")]}
    monkeypatch.setattr(databases, "_protein_request", lambda *args: r)
    monkeypatch.setattr(resolver, "_protein_lookup", databases.uniprot_protein)
    with pytest.raises(ToolError, match="Example D"):
        call("example")


@pytest.mark.parametrize("length,warning", [(1000, "fragment"), (80, "fusion")])
def test_label_unrepresentative_chain(monkeypatch, calls, length, warning):
    monkeypatch.setattr(resolver, "_protein_lookup", lambda name: dict(
        name="Example", accession="P12345", organism="Homo sapiens", length=length))
    monkeypatch.setattr(server, "_load_protein_structure", lambda choice: ps.pdb_backbone("1LYZ", ["A"]))
    assert warning in call("example protein").structured_content["subtitle"]


@pytest.mark.parametrize("count", [12, 31, 849])
def test_next_experimental_chain_before_bad_extent(monkeypatch, count):
    from types import SimpleNamespace

    monkeypatch.setattr(ps, "HOSTED", ContextVar("hosted", default=True))
    entries = [dict(pdb_id=pdb, chain_id="A") for pdb in ("1AAA", "2BBB")]
    monkeypatch.setattr(ps, "_get", lambda url: SimpleNamespace(status_code=200, json=lambda: {"P12345": entries}))
    monkeypatch.setattr(ps, "pdb_backbone", lambda pdb, chains: SimpleNamespace(
        residue_count=count if pdb == "1AAA" else 342, identifier=pdb))
    bb, chain = ps.structure_for_accession("P12345", length=348)
    assert (bb.identifier, chain) == ("2BBB", "A")


def test_ubiquitin_is_mature_chain(monkeypatch, calls):
    def load(choice):
        assert choice.structure.pdb == "1UBQ" and choice.structure.chains == ("A",)
        return ps.pdb_backbone("1LYZ", ["A"])

    monkeypatch.setattr(server, "_load_protein_structure", load)
    monkeypatch.setattr(resolver, "_protein_lookup", lambda n: None)
    assert "Ubiquitin" in call("ubiquitin").structured_content["message"]


def test_organism_prefix_falls_back_to_real_candidates(monkeypatch, calls):
    from urllib.parse import unquote

    from chempane import databases

    def search(url, timeout):
        r = requests.Response()
        r.status_code = 200
        candidate = _reviewed("Coat glycoprotein", species="Example virus")
        r.json = lambda: {"results": [candidate] if 'organism_name:"XYZ"' in unquote(url) else []}
        return r

    monkeypatch.setattr(databases, "_protein_request", search)
    monkeypatch.setattr(resolver, "_protein_lookup", databases.uniprot_protein)
    with pytest.raises(ToolError, match="Coat glycoprotein"):
        call("XYZ coat protein")
    assert not calls


def test_tau_uses_human_mapt(monkeypatch, calls):
    from chempane import databases

    monkeypatch.setattr(databases, "human_gene", lambda gene: dict(
        accession="P10636", name="Microtubule-associated protein tau", gene=gene,
        organism="Homo sapiens", length=758) if gene == "MAPT" else None)
    monkeypatch.setattr(resolver, "_protein_lookup", lambda n: None)
    monkeypatch.setattr(server, "_load_protein_structure", lambda choice: ps.pdb_backbone("1LYZ", ["A"]))
    assert "MAPT" in call("tau").structured_content["message"]


def test_missing_primary_gene_offers_protein_candidates(monkeypatch):
    from chempane import databases

    monkeypatch.setattr(databases, "_gene_search", lambda *args: [])
    monkeypatch.setattr(resolver, "_protein_lookup", lambda n: {"choices": ["Example receptor"]})
    with pytest.raises(ToolError, match="Example receptor"):
        call("CD20")


def test_unique_gene_synonym_uses_primary(monkeypatch, calls):
    from chempane import databases

    hit = _reviewed("Mitogen-activated protein kinase 1")
    hit["genes"] = [{"geneName": {"value": "MAPK1"}, "synonyms": [{"value": "ERK2"}]}]
    monkeypatch.setattr(databases, "_gene_search", lambda *args: [hit])
    monkeypatch.setattr(resolver, "_protein_lookup", lambda n: pytest.fail("foreign alias"))
    monkeypatch.setattr(server, "_load_protein_structure", lambda choice: ps.pdb_backbone("1LYZ", ["A"]))
    msg = call("ERK2").structured_content["message"]
    assert "MAPK1" in msg and "synonym" in msg and "ERK2" in msg


def test_short_form_competes_with_unrelated_alias(monkeypatch, calls):
    from chempane import databases

    target = _reviewed("Programmed cell death protein 1")
    target["proteinDescription"]["recommendedName"]["shortNames"] = [{"value": "Protein PD-1"}]
    r = requests.Response()
    r.status_code = 200
    r.json = lambda: {"results": [target, _reviewed("Ribosomal subunit", "PD-1")]}
    monkeypatch.setattr(databases, "_protein_request", lambda *args: r)
    monkeypatch.setattr(resolver, "_protein_lookup", databases.uniprot_protein)
    with pytest.raises(ToolError, match="Programmed cell death protein 1"):
        call("PD-1")
    assert not calls


def test_product_precedes_interacting_protein(monkeypatch, calls):
    from chempane import databases

    precursor = _reviewed("Pro-glucagon")
    precursor["proteinDescription"]["contains"] = [{"recommendedName": {"fullName": {"value": "Glucagon"}}}]
    r = requests.Response()
    r.status_code = 200
    r.json = lambda: {"results": [_reviewed("Glucagon receptor"), precursor]}
    monkeypatch.setattr(databases, "_protein_request", lambda *args: r)
    monkeypatch.setattr(resolver, "_protein_lookup", databases.uniprot_protein)
    with pytest.raises(ToolError) as err:
        call("Glucagon")
    assert "Pro-glucagon" in str(err.value).split(" / ")[0]


def test_family_choices_exclude_misleading_synonym(monkeypatch, calls):
    from chempane import databases

    r = requests.Response()
    r.status_code = 200
    r.json = lambda: {"results": [_reviewed("Other enzyme", "Transferase"),
                                  _reviewed("Transferase A"), _reviewed("Transferase B")]}
    monkeypatch.setattr(databases, "_protein_request", lambda *args: r)
    monkeypatch.setattr(resolver, "_protein_lookup", databases.uniprot_protein)
    with pytest.raises(ToolError) as err:
        call("transferase")
    assert "Transferase A" in str(err.value) and "Other enzyme" not in str(err.value)


def test_species_suggestions_do_not_mix_in_host(monkeypatch, calls):
    from urllib.parse import unquote

    from chempane import databases

    def search(url, timeout):
        q = unquote(url)
        r = requests.Response()
        r.status_code = 200
        entries = []
        if 'organism_name:"XYZ"' in q:
            entries = [_reviewed("Coat glycoprotein", species="Example virus")]
        elif 'protein_name:"xyz"' in q:
            entries = [_reviewed("Human enzyme")]
        r.json = lambda: {"results": entries}
        return r

    monkeypatch.setattr(databases, "_protein_request", search)
    monkeypatch.setattr(resolver, "_protein_lookup", databases.uniprot_protein)
    with pytest.raises(ToolError) as err:
        call("XYZ coat protein")
    assert "Coat glycoprotein" in str(err.value) and "Human enzyme" not in str(err.value)


def test_family_names_outrank_unrelated_search_hits(monkeypatch, calls):
    from chempane import databases

    def search(url, timeout):
        r = requests.Response()
        r.status_code = 200
        noise = [_reviewed("Other " + n, "Beta-lactamase domain " + n) for n in "ABCDE"]
        targets = [_reviewed("Beta-lactamase " + n, species="Other species") for n in "AB"]
        r.json = lambda: {"results": noise if "9606" in url else targets}
        return r

    monkeypatch.setattr(databases, "_protein_request", search)
    monkeypatch.setattr(resolver, "_protein_lookup", databases.uniprot_protein)
    with pytest.raises(ToolError, match="Beta-lactamase A.*Beta-lactamase B"):
        call("beta-lactamase")


def test_split_number_in_candidates(monkeypatch, calls):
    from urllib.parse import unquote

    from chempane import databases

    def search(url, timeout):
        r = requests.Response()
        r.status_code = 200
        name = "Heat shock protein HSP 90-alpha" if "protein_name:90" in unquote(url) else "Hsp90 co-chaperone"
        r.json = lambda: {"results": [_reviewed(name)]}
        return r

    monkeypatch.setattr(databases, "_protein_request", search)
    monkeypatch.setattr(resolver, "_protein_lookup", databases.uniprot_protein)
    with pytest.raises(ToolError, match="Heat shock protein HSP 90-alpha"):
        call("Hsp90")
    assert not calls


def test_scoped_synonym_survives_many_receptors(monkeypatch, calls):
    from chempane import databases

    r = requests.Response()
    r.status_code = 200
    entries = [_reviewed("Growth hormone receptor " + n) for n in "ABCDE"]
    entries.append(_reviewed("Somatotropin", "Growth hormone"))
    r.json = lambda: {"results": entries}
    monkeypatch.setattr(databases, "_protein_request", lambda *args: r)
    monkeypatch.setattr(resolver, "_protein_lookup", lambda n: databases.uniprot_protein(
        "Growth hormone", organism="Homo sapiens"))
    with pytest.raises(ToolError, match="Somatotropin"):
        call("human growth hormone")
    assert not calls


def test_chain_exceeding_mature_length_identifies_precursor(monkeypatch, calls):
    from chempane import databases

    entry = _reviewed("Example protease")
    entry["sequence"]["length"] = 160
    entry["features"] = [
        {"type": kind, "location": {"start": {"value": first}, "end": {"value": last}}}
        for kind, first, last in [("Signal", 1, 10), ("Propeptide", 11, 40)]
    ]
    monkeypatch.setattr(resolver, "_protein_lookup", lambda n: databases._protein_record(entry, n, 0))
    monkeypatch.setattr(server, "_load_protein_structure", lambda choice: ps.pdb_backbone("1LYZ", ["A"]))
    subtitle = call("example protease").structured_content["subtitle"]
    assert "precursor" in subtitle and "120" in subtitle


def test_unmapped_extension_warns_even_when_chain_is_shorter(monkeypatch, calls):
    from types import SimpleNamespace

    monkeypatch.setattr(resolver, "_protein_lookup", lambda name: dict(
        name="Example", accession="P12345", organism="Homo sapiens", length=200))
    old_get = ps._get
    entry = dict(pdb_id="1LYZ", chain_id="A", start=1, end=110)
    monkeypatch.setattr(ps, "_get", lambda url: SimpleNamespace(
        status_code=200, json=lambda: {"P12345": [entry]}) if "best_structures/" in url else old_get(url))
    assert "outside" in call("example protein").structured_content["subtitle"]
    entry["end"] = 129
    assert "outside" not in call("example protein").structured_content["subtitle"]


@pytest.mark.parametrize("acc", ["P02701", "G3ECR1", "A0A123B456"])
def test_retry_exact_entry(monkeypatch, calls, acc):
    from chempane import databases as db

    urls = []
    entry = dict(_reviewed("Example", species="Other (strain X)"), primaryAccession=acc)
    option, = db._protein_candidates([entry], related=False)["choices"]

    def get(url, timeout):
        urls.append(url)
        r = requests.Response()
        r.status_code = 200
        r.json = lambda: entry
        return r

    monkeypatch.setattr(db, "_protein_request", get)
    monkeypatch.setattr(server, "_load_protein_structure", lambda choice: ps.pdb_backbone("1LYZ", ["A"]))
    for query in [option, acc]:
        msg = call(query).structured_content["message"]
        assert acc in msg and "Example" in msg and "Other" in msg
    assert len(urls) == 2 and all(f"/{acc}.json?" in url and "sequence" not in url for url in urls)
    entry["primaryAccession"] = "Q12345"
    with pytest.raises(ToolError, match=acc):
        call(acc)


def test_lookup_cache_and_throttle(monkeypatch):
    from chempane import databases as db

    now = [0]
    urls = []

    def get(url, timeout):
        urls.append(url)
        r = requests.Response()
        r.status_code = 429 if len(urls) == 2 else 200
        r.headers["Retry-After"] = "75"
        r._content = b'{"results":[]}'
        return r

    monkeypatch.setattr(ps, "_hosted_get", get)
    monkeypatch.setattr(db, "monotonic", lambda: now[0])
    token = ps.HOSTED.set(True)
    try:
        for _ in range(2):
            assert db.human_gene("TEST") is None
        assert len(urls) == 1
        now[0] += 86400
        with pytest.raises(ps.StructureUnavailable):
            db.human_gene("TEST")
        now[0] += 74
        with pytest.raises(ps.StructureUnavailable):
            db.human_gene("OTHER")
        assert len(urls) == 2
        now[0] += 1
        assert db.human_gene("OTHER") is None and len(urls) == 3
    finally:
        ps.HOSTED.reset(token)


def test_foreign_exact_and_ranking():
    from chempane import databases as db

    entry = _reviewed("Example", species="Other species")
    noise = _reviewed("Chaperone for example")

    def search(query):
        return [noise] if "9606" in query else [entry]

    assert db._hosted_protein(["example"], "", search)["name"] == "Example"
    entry["proteinDescription"]["recommendedName"]["fullName"]["value"] = "Example 1"
    assert db._hosted_protein(["example"], "", search)["choices"][0].startswith("Example 1")


def test_unique_foreign_short_name():
    from chempane import databases as db

    target = _reviewed("Example protein", species="Other species")
    target["proteinDescription"]["recommendedName"]["shortNames"] = [{"value": "ExProt"}]
    result = db._hosted_protein(["ExProt"], "", lambda q: [] if "9606" in q else [target])
    assert result["name"] == "Example protein"


def test_accession_with_unverified_label_sends_only_id(monkeypatch, calls):
    from chempane import databases as db

    urls = []

    def get(url, timeout):
        urls.append(url)
        r = requests.Response()
        r.status_code = 404
        return r

    monkeypatch.setattr(db, "_protein_request", get)
    with pytest.raises(ToolError, match="P02701"):
        call("Private label (Unknown, P02701)")
    assert len(urls) == 1 and "/P02701.json?" in urls[0] and "Private" not in urls[0]
    for invalid in ("P0270X", "Q12345-2", "A01234", "A0A123B45", "P02701/../"):
        assert db.protein_accession(invalid) is None
        with pytest.raises(ValueError):
            db.protein_by_accession(invalid)
    assert len(urls) == 1


def test_retry_after_date(monkeypatch):
    from chempane import databases as db

    monkeypatch.setattr(db, "time", lambda: 10)
    assert db._retry_seconds("Thu, 01 Jan 1970 00:01:00 GMT") == 50
    assert db._retry_seconds("not a date") == 60


def test_unavailable_mapping_is_not_no_structure(monkeypatch):
    def offline(*args):
        raise ps.StructureUnavailable("offline")

    def missing(*args):
        raise ps.NoStructure("missing")

    monkeypatch.setattr(ps, "_pdb_chains", offline)
    monkeypatch.setattr(ps, "alphafold_backbone", missing)
    token = ps.HOSTED.set(True)
    try:
        with pytest.raises(ps.StructureUnavailable, match="offline"):
            ps.structure_for_accession("P02701")
    finally:
        ps.HOSTED.reset(token)


def test_hosted_prediction_needs_requested_accession(monkeypatch, calls):
    original = ps._get
    data = requests.Response()
    data.status_code = 200
    data._content = b'[{"uniprotAccession":"P60716-2","cifUrl":"https://alphafold.ebi.ac.uk/files/other.cif"}]'
    monkeypatch.setattr(ps, "_get", lambda url: data if "/prediction/" in url else original(url))
    token = ps.HOSTED.set(True)
    try:
        with pytest.raises(ps.NoStructure):
            ps.alphafold_backbone("P60716")
        assert not calls
        data._content = data.content[:-1] + b',' + (FIX / "af_P60716.json").read_bytes().strip()[1:]
        assert ps.alphafold_backbone("P60716").identifier == "AF-P60716-F1-model_v6"
    finally:
        ps.HOSTED.reset(token)


@pytest.mark.parametrize("smiles", ["C1CCC1", "N1CCC1", "C1COC1", "C1CC12CCC2"])
def test_smiles_shaped_like_an_accession_stays_local(monkeypatch, calls, smiles):
    from chempane import databases as db

    monkeypatch.setattr(db, "_protein_request", lambda *a: pytest.fail("SMILES an UniProt"))
    monkeypatch.setattr(ps, "_hosted_get", lambda *a: pytest.fail("SMILES an UniProt"))
    with pytest.raises(ToolError, match="without a sequence, structure"):
        call(smiles)
    assert not calls


@pytest.mark.parametrize("symbol", ["B4GAT1", "B3GNT8", "P2RY12", "H2BC12", "H2AC25", "R3HDM1", "R3HCC1", "B3GAT1"])
def test_gene_symbol_shaped_like_an_accession_is_a_gene(monkeypatch, symbol):
    """B4GAT1 und B3GNT8 sind zugleich vergebene TrEMBL-Nummern (Fliege, Käfer; UniProt 28.12.2026)."""
    from chempane import databases as db

    gefragt = []
    monkeypatch.setattr(db, "protein_by_accession", lambda acc: pytest.fail("als Nummer gelesen"))
    monkeypatch.setattr(db, "human_gene", lambda gene: gefragt.append(gene))
    monkeypatch.setattr(resolver, "_protein_lookup", lambda n: None)
    with pytest.raises(ToolError):
        call(symbol)
    assert gefragt == [symbol]
    assert db.protein_accession(f"Example (Other species, {symbol})") == symbol


def test_rate_limit_is_capped_and_named(monkeypatch):
    from chempane import databases as db

    assert db._retry_seconds("604800") == 900
    assert db._retry_seconds("Fri, 31 Dec 9999 23:59:59 GMT") == 900
    r = requests.Response()
    r.status_code = 429
    r.headers["Retry-After"] = "60"
    monkeypatch.setattr(ps, "_hosted_get", lambda *a: r)
    for query in ("P02701", "TEST", "human vimentin"):
        with pytest.raises(ToolError, match="UniProt is limiting requests. Retry in about 1 minute"):
            call(query)


def test_empty_search_is_cached_only_briefly(monkeypatch):
    from chempane import databases as db

    now, urls = [0], []

    def get(url, timeout):
        urls.append(url)
        r = requests.Response()
        r.status_code = 200
        r._content = b'{"results":[]}'
        return r

    monkeypatch.setattr(ps, "_hosted_get", get)
    monkeypatch.setattr(db, "monotonic", lambda: now[0])
    token = ps.HOSTED.set(True)
    try:
        db.human_gene("TEST")
        now[0] = 299
        db.human_gene("TEST")
        assert len(urls) == 1
        now[0] = 301
        db.human_gene("TEST")
        assert len(urls) == 2
    finally:
        ps.HOSTED.reset(token)
