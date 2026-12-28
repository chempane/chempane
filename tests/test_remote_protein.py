"""Gehostete Rückgratspur und Grenzen."""
import asyncio
import gzip
from pathlib import Path

import pytest
import requests
from mcp.server.mcpserver.exceptions import ToolError

from chempane import protein_structure as ps
from chempane import remote, resolver, server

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
    assert "trace" in view["subtitle"] and view["chains"]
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
