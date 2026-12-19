"""scripts/anthropic_sync.py: Anthropic-Doku und Paketversionen im Blick behalten.

Alles ohne Netz: der Abruf wird als Funktion hineingereicht.
"""

import importlib.util
import json
import re
from pathlib import Path

SKRIPT = Path(__file__).parent.parent / "scripts" / "anthropic_sync.py"
spec = importlib.util.spec_from_file_location("anthropic_sync", SKRIPT)
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)

INDEX = """# Claude Docs

> Index

- [Design guidelines](https://claude.com/docs/connectors/building/mcp-apps/design-guidelines.md): Design MCP Apps that feel native.
- [Get started](https://claude.com/docs/connectors/getting-started.md): Connect Claude to an app.
- [Open links](https://claude.com/docs/connectors/building/mcp-apps/external-links.md): Declare allowed link destinations.
Eine Zeile ohne Link.
"""


def test_index_wird_in_eintraege_zerlegt():
    eintraege = sync.parse_index(INDEX)
    assert [e["url"] for e in eintraege] == [
        "https://claude.com/docs/connectors/building/mcp-apps/design-guidelines.md",
        "https://claude.com/docs/connectors/getting-started.md",
        "https://claude.com/docs/connectors/building/mcp-apps/external-links.md",
    ]
    assert eintraege[0]["titel"] == "Design guidelines"
    assert eintraege[0]["beschreibung"].startswith("Design MCP Apps")


def test_auswahl_nach_pfadmuster():
    eintraege = sync.parse_index(INDEX)
    gewaehlt = sync.waehle(eintraege, ["/connectors/building/mcp-apps/"])
    assert len(gewaehlt) == 2 and all("mcp-apps" in e["url"] for e in gewaehlt)


def test_normalisierung_ignoriert_leerraum_aber_nicht_inhalt():
    a = "Titel\n\n\n\nText   mit  Leerraum  \n"
    b = "Titel\n\nText mit Leerraum\n"
    assert sync.fingerabdruck(a) == sync.fingerabdruck(b)
    assert sync.fingerabdruck(a) != sync.fingerabdruck(b + "Neuer Satz")


def test_vergleich_findet_neu_geaendert_und_weg():
    alt = {
        "u1": {"hash": "aaa", "titel": "Eins"},
        "u2": {"hash": "bbb", "titel": "Zwei"},
        "u3": {"hash": "ccc", "titel": "Drei"},
    }
    neu = {
        "u1": {"hash": "aaa", "titel": "Eins"},
        "u2": {"hash": "XXX", "titel": "Zwei"},
        "u4": {"hash": "ddd", "titel": "Vier"},
    }
    r = sync.vergleiche(alt, neu)
    assert r["neu"] == ["u4"]
    assert r["geaendert"] == ["u2"]
    assert r["weg"] == ["u3"]


def test_versionsvergleich_nennt_hauptversionen():
    zeilen = sync.versionsbericht(
        {"ext-apps": "^1.7.4", "mcp": ">=1.27,<2", "mcpb": "2.1.2"},
        {"ext-apps": "2.0.3", "mcp": "2.3.0", "mcpb": "2.1.2"},
    )
    status = {z["name"]: z["status"] for z in zeilen}
    assert status["ext-apps"] == "NEUE HAUPTVERSION"
    assert status["mcp"] == "NEUE HAUPTVERSION"
    assert status["mcpb"] == "aktuell"


def test_versionsvergleich_kleine_aenderung():
    z = sync.versionsbericht({"x": "1.7.4"}, {"x": "1.9.0"})[0]
    assert z["status"] == "neuere Nebenversion"


def test_pins_werden_aus_den_projektdateien_gelesen():
    pins = sync.lese_pins(Path(__file__).parent.parent)
    assert re.search(r"\d+\.\d+\.\d+", pins["ext-apps"]), pins["ext-apps"]  # eine Version, nicht eine feste Hauptversion
    assert pins["mcpb"].count(".") == 2
    assert "mcp" in pins


def test_pruefung_mit_fake_abruf_und_stand(tmp_path):
    seiten = {
        "https://x/index.txt": "- [A](https://x/a.md): Seite A\n- [B](https://x/b.md): Seite B\n",
        "https://x/a.md": "Inhalt A",
        "https://x/b.md": "Inhalt B",
    }
    quellen = {"indizes": [{"name": "x", "url": "https://x/index.txt", "einschliessen": ["/"]}]}
    stand_datei = tmp_path / "stand.json"
    cache = tmp_path / "cache"

    erster = sync.pruefe(quellen, stand_datei, cache, abruf=seiten.__getitem__, aktualisieren=True)
    assert sorted(erster["neu"]) == ["https://x/a.md", "https://x/b.md"]
    assert json.loads(stand_datei.read_text())["seiten"]

    seiten["https://x/b.md"] = "Inhalt B, jetzt anders"
    zweiter = sync.pruefe(quellen, stand_datei, cache, abruf=seiten.__getitem__, aktualisieren=False)
    assert zweiter["geaendert"] == ["https://x/b.md"]
    assert zweiter["neu"] == [] and zweiter["weg"] == []
    # ohne --update bleibt der gespeicherte Stand unverändert (erst nach dem Lesen wird er übernommen)
    gespeichert = json.loads(stand_datei.read_text())["seiten"]["https://x/b.md"]["hash"]
    assert gespeichert == sync.fingerabdruck("Inhalt B")
    # mit --update wird er übernommen
    sync.pruefe(quellen, stand_datei, cache, abruf=seiten.__getitem__, aktualisieren=True)
    uebernommen = json.loads(stand_datei.read_text())["seiten"]["https://x/b.md"]["hash"]
    assert uebernommen == sync.fingerabdruck("Inhalt B, jetzt anders")


def test_veralteter_stand_wird_gemeldet(tmp_path):
    stand = tmp_path / "stand.json"
    stand.write_text(json.dumps({"geprueft": "2026-09-01", "seiten": {}}))
    assert "veraltet" in sync.alterswarnung(stand, heute="2026-10-03", tage=7)
    assert sync.alterswarnung(stand, heute="2026-09-03", tage=7) == ""
    assert "noch nie" in sync.alterswarnung(tmp_path / "fehlt.json", heute="2026-10-03", tage=7)


def test_gleiche_version_mit_weniger_stellen_ist_aktuell():
    """„>=2.3,<3“ gegen 2.3.0 ist derselbe Stand — (2, 3) < (2, 3, 0) war ein Fehlalarm."""
    zeile = sync.versionsbericht({"mcp": ">=2.3,<3"}, {"mcp": "2.3.0"})[0]
    assert zeile["status"] == "aktuell"
    assert sync.versionsbericht({"mcp": ">=2.3,<3"}, {"mcp": "2.3.1"})[0]["status"] == "neuere Nebenversion"


# --- Täglicher Wächter (12.11.2026): Meldung nur, wenn sich für uns etwas ändert ---


def test_index_mit_bindestrich_beschreibung_wird_gelesen():
    # platform.claude.com/llms.txt trennt Titel und Beschreibung mit „ - “ statt „: “
    e = sync.parse_index(
        "- [Overview](https://platform.claude.com/docs/en/release-notes/overview.md) - Claude Platform release notes\n"
        "- [Models overview](https://platform.claude.com/docs/en/models/overview.md)\n"
    )
    assert [x["url"] for x in e] == [
        "https://platform.claude.com/docs/en/release-notes/overview.md",
        "https://platform.claude.com/docs/en/models/overview.md",
    ]
    assert e[0]["beschreibung"] == "Claude Platform release notes"


def test_meldepflichtig_bei_seitenaenderung_und_hauptversion_nicht_bei_nebenversion():
    ruhig = {"neu": [], "geaendert": [], "weg": []}
    neben = [{"name": "ext-apps", "status": "neuere Nebenversion"}]
    haupt = [{"name": "mcp", "status": "NEUE HAUPTVERSION"}]
    assert sync.meldepflichtig(ruhig, neben) is False
    assert sync.meldepflichtig(ruhig, haupt) is True
    assert sync.meldepflichtig({**ruhig, "geaendert": ["u"]}, neben) is True
    assert sync.meldepflichtig({**ruhig, "neu": ["u"]}, []) is True
    assert sync.meldepflichtig({**ruhig, "weg": ["u"]}, []) is True


def test_nicht_abrufbare_seite_gilt_nicht_als_weg(tmp_path):
    # Ein Netzfehler bei einer Seite darf den täglichen Lauf nicht „WEG“ melden lassen.
    index = "- [A](https://x.test/docs/build/a.md): a\n- [B](https://x.test/docs/build/b.md): b\n"
    quellen = {"indizes": [{"name": "t", "url": "https://x.test/llms.txt", "einschliessen": ["/docs/build/"]}]}
    stand = tmp_path / "stand.json"

    def abruf_ok(url):
        return index if url.endswith("llms.txt") else "text " + url

    sync.pruefe(quellen, stand, tmp_path / "cache", abruf=abruf_ok, aktualisieren=True)

    def abruf_b_tot(url):
        if url.endswith("b.md"):
            raise OSError("timeout")
        return abruf_ok(url)

    r = sync.pruefe(quellen, stand, tmp_path / "cache", abruf=abruf_b_tot)
    assert r["weg"] == []
    assert r["abruf_fehler"] == ["https://x.test/docs/build/b.md"]


def test_quellen_decken_desktop_changelog_und_modellseiten_ab():
    quellen = json.loads((SKRIPT.parent.parent / "docs" / "anthropic" / "quellen.json").read_text())
    muster = [m for i in quellen["indizes"] for m in i["einschliessen"]]
    for url in (
        "https://claude.com/docs/cowork/changelog.md",
        "https://platform.claude.com/docs/en/models/overview.md",
        "https://platform.claude.com/docs/en/about-claude/model-deprecations.md",
        "https://platform.claude.com/docs/en/release-notes/overview.md",
    ):
        assert any(re.search(m, url) for m in muster), url


# --- Einzelseiten außerhalb der Indizes (Directory-Richtlinie auf support.claude.com) --------------

HTML_A = """<!DOCTYPE html><html><head><script nonce="abc1">var t=1;</script><style>p{}</style></head>
<body><nav>Menü 17</nav><article><h1>Policy</h1><p>Rule one &amp; two.</p><script>x=2</script></article>
<footer>Updated 3 minutes ago</footer></body></html>"""


def test_html_wird_auf_den_artikeltext_reduziert():
    text = sync.lesbar(HTML_A)
    assert "Rule one & two." in text and "Policy" in text
    for fremd in ("nonce", "var t", "x=2", "Menü", "minutes ago", "<"):
        assert fremd not in text, fremd
    # Markdown und reiner Text bleiben, wie sie sind
    assert sync.lesbar("# Titel\n\nText mit <b>fett</b>") == "# Titel\n\nText mit <b>fett</b>"


def test_einzelseite_meldet_nur_inhaltsaenderung(tmp_path):
    url = "https://support.example/policy"
    seiten = {url: HTML_A}
    quellen = {"indizes": [], "einzelseiten": [{"titel": "Policy", "url": url}]}
    stand_datei, cache = tmp_path / "stand.json", tmp_path / "cache"

    erster = sync.pruefe(quellen, stand_datei, cache, abruf=seiten.__getitem__, aktualisieren=True)
    assert erster["neu"] == [url]
    assert json.loads(stand_datei.read_text())["seiten"][url]["quelle"] == "einzelseite"

    # anderes Drumherum (Nonce, Fußzeile), gleicher Artikel: keine Meldung
    seiten[url] = HTML_A.replace("abc1", "zzz9").replace("3 minutes", "9 hours")
    assert sync.pruefe(quellen, stand_datei, cache, abruf=seiten.__getitem__)["geaendert"] == []

    seiten[url] = HTML_A.replace("Rule one", "Rule zero")
    assert sync.pruefe(quellen, stand_datei, cache, abruf=seiten.__getitem__)["geaendert"] == [url]


def test_quellen_nennen_richtlinie_und_bedingungen_des_verzeichnisses():
    quellen = json.loads((SKRIPT.parent.parent / "docs" / "anthropic" / "quellen.json").read_text())
    urls = " ".join(e["url"] for e in quellen.get("einzelseiten", []))
    assert "anthropic-software-directory-policy" in urls
    assert "anthropic-software-directory-terms" in urls


# --- Agenten-Vorspann (15.12.2026): jede Seite bekam denselben YAML-Kopf, 72 Fehlmeldungen ---------

VORSPANN = """---
agent:
  instructions: Use this search API to find relevant content across this site.
  endpoint: https://claude.com/docs/.well-known/search?q={query}
  method: GET
---

> ## Documentation Index
# Titel

Text.
"""


def test_agenten_vorspann_zaehlt_nicht_zum_inhalt():
    ohne = "> ## Documentation Index\n# Titel\n\nText.\n"
    assert sync.bereinige(VORSPANN) == ohne
    assert sync.fingerabdruck(sync.bereinige(VORSPANN)) == sync.fingerabdruck(ohne)
    # ein anderer Vorspann (z. B. title:) bleibt Inhalt
    eigen = "---\ntitle: Seite\n---\n# Titel\n"
    assert sync.bereinige(eigen) == eigen


def test_pruefung_meldet_nur_den_neuen_vorspann_nicht(tmp_path):
    seiten = {"https://x/index.txt": "- [A](https://x/a.md): a\n", "https://x/a.md": "# Titel\n\nText.\n"}
    quellen = {"indizes": [{"name": "x", "url": "https://x/index.txt", "einschliessen": ["/"]}]}
    stand, cache = tmp_path / "stand.json", tmp_path / "cache"
    sync.pruefe(quellen, stand, cache, abruf=seiten.__getitem__, aktualisieren=True)
    seiten["https://x/a.md"] = VORSPANN.replace("> ## Documentation Index\n", "")
    assert sync.pruefe(quellen, stand, cache, abruf=seiten.__getitem__)["geaendert"] == []


def test_volltext_holt_eine_seite_bereinigt():
    # `--text URL`: der aktuelle Text einer beliebigen Seite, so wie der Cache ihn speichern würde
    seiten = {"https://x/a.md": VORSPANN, "https://x/p": HTML_A}
    assert sync.volltext("https://x/a.md", abruf=seiten.__getitem__).startswith("> ## Documentation Index")
    assert "Rule one & two." in sync.volltext("https://x/p", abruf=seiten.__getitem__)


def test_quellen_decken_entwicklung_einreichung_und_meldungen_ab():
    # Abgleich 15.12.2026: diese Seiten braucht die Quellenkarte (plans/belege/anthropic/quellenkarte.md)
    quellen = json.loads((SKRIPT.parent.parent / "docs" / "anthropic" / "quellen.json").read_text())
    muster = [m for i in quellen["indizes"] for m in i["einschliessen"]]
    assert "https://code.claude.com/docs/llms.txt" in [i["url"] for i in quellen["indizes"]]
    for url in (
        "https://claude.com/docs/skills/how-to.md",
        "https://claude.com/docs/connectors/interactive.md",
        "https://claude.com/docs/claude-science-in-claude/interactive-viewers.md",
        "https://claude.com/docs/claude-science-in-claude/tools-and-environments.md",
        "https://claude.com/docs/claude-science-in-claude/artifacts.md",
        "https://claude.com/docs/connectors/building/skills.md",
        "https://code.claude.com/docs/en/plugins/troubleshooting.md",
        "https://code.claude.com/docs/en/plugins/manifest-reference.md",
        "https://code.claude.com/docs/en/plugin-evals.md",
        "https://platform.claude.com/docs/en/api/ip-addresses.md",
    ):
        assert any(re.search(m, url) for m in muster), url
    # Mods von Claude Code bewusst nicht
    assert not any(re.search(m, "https://code.claude.com/docs/en/plugins/mods/api.md") for m in muster)
