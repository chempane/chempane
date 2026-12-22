"""Claude-Code-Plugin-Marketplace und Install-Links im README (Distribution 07.11.2026).

Drei Stellen beschreiben denselben Start (`uvx chempane`): die `.mcp.json`
des Plugins, der VS-Code-Link und der Cursor-Deeplink. Die Links sind kodiert,
ein Tippfehler darin fällt beim Lesen nicht auf, sondern erst beim Nutzer, dem
VS Code oder Cursor einen kaputten Server anbietet. Darum hier dekodiert.

Das Format selbst prüft `claude plugin validate --strict .` (braucht die
Claude-Code-CLI, deshalb nicht im Gate).
"""

import base64
import json
import re
import struct
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
CHEMPANE_PLUGIN = ROOT / "plugins" / "chempane"
START = {"command": "uvx", "args": ["chempane"]}


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_marketplace_listet_die_plugins_aus_den_unterordnern():
    market = _json(ROOT / ".claude-plugin" / "marketplace.json")
    assert market["name"] == "chempane"
    assert market["owner"] == {"name": "chempane"}
    by_name = {e["name"]: e for e in market["plugins"]}
    assert set(by_name) == {"chempane"}
    # Unterordner statt "./": sonst landet das ganze Repo im Plugin-Cache.
    assert by_name["chempane"]["source"] == "./plugins/chempane"
    # Eintragsname = Manifestname, sonst findet `install <name>@…` das Plugin nicht.
    assert _json(CHEMPANE_PLUGIN / ".claude-plugin" / "plugin.json")["name"] == "chempane"
    assert not (ROOT / "plugins" / "chemdraw-mcp").exists()


def test_chempane_plugin_erfuellt_directory_anforderungen():
    manifest = _json(CHEMPANE_PLUGIN / ".claude-plugin" / "plugin.json")
    # Der Anzeigename trägt das Suchwort; `name` bleibt die dauerhafte Kennung.
    assert manifest["displayName"] == "chempane: Chemistry Drawing"
    # Die Suche im Directory ist nicht dokumentiert: das Suchwort steht deshalb in jedem Feld, das sie lesen könnte.
    assert manifest["description"].startswith("Chemistry, drawn and worked out inside Claude. ")
    assert {"chemistry", "molecule", "chemical-structure", "rdkit", "smiles"} <= set(manifest["keywords"])
    # Ohne Verified-Status blockt das Portal zusätzliche Felder wie `network`.
    assert "network" not in manifest
    assert manifest["documentationUrl"] == "https://github.com/chempane/chempane/blob/main/docs/remote-connector.md"
    assert manifest["termsOfServiceUrl"] == "https://github.com/chempane/chempane/blob/main/docs/remote-terms.md"
    assert manifest["supportUrl"] == "https://github.com/chempane/chempane/issues"
    assert manifest["privacyPolicyUrl"] == "https://mcp.chempane.com/privacy"
    market = _json(ROOT / ".claude-plugin" / "marketplace.json")["plugins"][0]
    assert market["description"] == manifest["description"]
    icon_rel = manifest["icon"]
    assert not icon_rel.startswith("..")
    icon_path = (CHEMPANE_PLUGIN / icon_rel).resolve()
    assert icon_path.is_relative_to(CHEMPANE_PLUGIN.resolve())
    raw = icon_path.read_bytes()
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", raw[16:24])
    assert width == height
    assert 512 <= width <= 2048
    assert len(raw) < 2 * 1024 * 1024
    # Portal-Scanner extrahiert druckbare Zeichen aus dem Bild und prüft sie auf Shell-Muster.
    printable_concat = bytes(c for c in raw if 32 <= c < 127).decode("ascii")
    printable_spaced = re.sub(rb"[^ -~]+", b" ", raw).decode("ascii")
    shell_pat = re.compile(
        r"(?:curl|wget|fetch|iwr|irm|iex|bash|zsh|dash|ksh|pwsh|powershell|ncat|eval|exec|base64|chmod|http|ftp|\bnc\b|\$\(|sh)",
        re.I,
    )
    assert not shell_pat.search(printable_concat), shell_pat.findall(printable_concat)
    assert not shell_pat.search(printable_spaced), shell_pat.findall(printable_spaced)

    # Remote-MCP-Server statt lokalem uvx (lokale MCP-Server sind nur für Verified-Orgs erlaubt).
    server = _json(CHEMPANE_PLUGIN / ".mcp.json")["mcpServers"]["chempane"]
    assert server == {
        "type": "http",
        "url": "https://mcp.chempane.com/mcp",
    }
    readme = (CHEMPANE_PLUGIN / "README.md").read_text(encoding="utf-8")
    ohne_code = re.sub(r"```.*?```", "", readme, flags=re.S)
    assert len(ohne_code.split()) >= 40
    for eintrag in (
        "https://mcp.chempane.com/mcp",
        "https://mcp.chempane.com/privacy",
        "pubchem.ncbi.nlm.nih.gov",
        "cactus.nci.nih.gov",
    ):
        assert eintrag in readme, eintrag
    assert "uvx chempane==" not in readme
    # Das Plugin-README beschreibt nur das Remote-Plugin (keine Aufforderung zum lokalen Server-Install
    # und keine Werkzeuge, die das gehostete Plugin nicht enthält — sonst Portal-Blocker).
    for verboten in ("Local server", "install the local server", "3D conformers", "Anki decks"):
        assert verboten not in readme, verboten
    assert (CHEMPANE_PLUGIN / "LICENSE").is_file()


def _link(muster: str) -> str:
    treffer = re.findall(muster, README)
    assert len(treffer) == 1, f"erwartet genau einen Link für {muster!r}, gefunden {treffer}"
    return treffer[0]


def test_vscode_link_dekodiert_zur_startkonfiguration():
    link = _link(r"https://vscode\.dev/redirect\?url=[^)\s]+")
    innen = unquote(parse_qs(urlparse(link).query)["url"][0])
    assert innen.startswith("vscode:mcp/install?"), innen
    config = json.loads(unquote(innen.removeprefix("vscode:mcp/install?")))
    assert config == {"name": "chempane", **START}


def test_cursor_deeplink_traegt_dieselbe_konfiguration():
    link = _link(r"cursor://anysphere\.cursor-deeplink/mcp/install\?[^`\s]+")
    query = parse_qs(urlparse(link).query)
    assert query["name"] == ["chempane"]
    assert json.loads(base64.b64decode(query["config"][0])) == START
    # Auf GitHub ist cursor:// nicht klickbar, deshalb steht die Config auch im Klartext da.
    assert '{"command":"uvx","args":["chempane"]}' in README


def test_readme_nennt_claude_code_und_codex_befehle():
    for befehl in (
        "claude plugin marketplace add chempane/chempane",
        "claude plugin install chempane@chempane",
        "codex mcp add chempane -- uvx chempane",
    ):
        assert befehl in README, befehl


def test_plugin_readme_nennt_jeden_empfaenger_von_stoffnamen():
    # Codex-Prüfung 07.12.2026: Was der gehostete Server weitergibt, muss im Listing vollständig stehen.
    from pathlib import Path

    wurzel = Path(__file__).resolve().parent.parent
    for datei in ("plugins/chempane/README.md", "docs/remote-connector.md"):
        text = " ".join((wurzel / datei).read_text(encoding="utf-8").split())
        for wort in ("PubChem", "NCI Chemical Identifier Resolver", "UniProt"):
            assert wort in text, (datei, wort)
        assert "cannot be resolved offline" not in text, datei
    readme = (wurzel / "plugins/chempane/README.md").read_text(encoding="utf-8")
    # "glucose" allein öffnet die Isomerenauswahl; das Beispiel muss ein eindeutiger Name sein.
    assert "Show glucose as" not in readme
    assert "beta-D-glucose as a Haworth projection" in readme


def test_plugin_icon_liegt_neben_dem_manifest():
    # Portal-Validierung 08.12.2026: "Icon isn't at .claude-plugin/icon.png" — das Verzeichnis
    # erwartet das Listing-Icon neben plugin.json.
    import json
    from pathlib import Path

    ordner = Path(__file__).resolve().parent.parent / "plugins" / "chempane"
    manifest = json.loads((ordner / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["icon"] == "./.claude-plugin/icon.png"
    assert (ordner / ".claude-plugin" / "icon.png").is_file()
    assert not (ordner / "assets").exists()


def test_plugin_readme_nennt_die_speicherdauer_wie_die_datenschutzseite():
    # 08.12.2026: Der Namensspeicher hält höchstens 24 Stunden (Resolver, /privacy); das
    # Plugin-README sagte noch „bis neuere ihn verdrängen oder der Server neu startet“.
    from chempane import resolver

    text = " ".join((CHEMPANE_PLUGIN / "README.md").read_text(encoding="utf-8").split())
    assert "until newer ones displace them" not in text
    assert f"(up to {resolver._ROUTE_CACHE_MAX})" in text
    # Codex-Prüfung 08.12.: abgelaufene Einträge fallen erst mit der nächsten Anfrage weg — wie /privacy sagen.
    assert "for at most 24 hours; older entries are removed with the next request" in text


def test_plugin_readme_ohne_installationsschritte_und_befehle():
    # Directory-Prüfung 09.12.2026 (v0.12.1, 3464fa2): „Commands or web addresses in the plugin's
    # text", Datei README.md (install). Die Prüfung vergleicht Wörter: Installationsschritte, auch in
    # Prosa, Shell-Befehle, Paketmanager, Variablen und Namen von Einstellungsdateien dürfen in keiner
    # Datei des Plugin-Ordners stehen. Webadressen bleiben im README erlaubt. Die Befehle zum
    # Hinzufügen stehen im README des Repos, nicht im Plugin.
    readme = (CHEMPANE_PLUGIN / "README.md").read_text(encoding="utf-8")
    manifest = (CHEMPANE_PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")
    assert "```" not in readme
    wortliste = (
        r"install|download|setup|set up|marketplace|claude plugin|/plugin|"
        r"\b(?:npm|npx|pip|pipx|uv|uvx|bun|bunx|pnpm|yarn|brew|curl|wget|bash|sudo|terminal|shell)\b|"
        r"settings\.json|\.mcp\.json|plugin\.json|CLAUDE\.md|SessionStart|--[a-z]|\$[A-Za-z{(]|&#"
    )
    for name, text in (("README.md", readme), ("plugin.json", manifest)):
        treffer = re.findall(wortliste, text, flags=re.I)
        assert not treffer, (name, treffer)


def test_plugin_readme_hat_nur_schlichte_links():
    # Ein SMILES mit Stereozentrum wie C[C@@H](O)… ist in Markdown ein Link („C@@H" nach „O"):
    # GitHub und das Listing zeigten das Beispiel bis 3464fa2 als kaputten Link. Die Prüfung meldet
    # außerdem Links, die nicht die Form [Text](Ziel) haben.
    readme = (CHEMPANE_PLUGIN / "README.md").read_text(encoding="utf-8")
    links = re.findall(r"\[([^\]]*)\]\(([^)]*)\)", readme)
    assert links, "das README verlinkt Datenschutz, Anleitung, Support und Bedingungen"
    for text, ziel in links:
        assert ziel.startswith("https://"), (text, ziel)
        assert " " not in ziel, (text, ziel)
    assert "](" not in re.sub(r"\[[^\]]*\]\(https://[^)\s]*\)", "", readme)
    assert "this SMILES string" in readme


def test_plugin_readme_ohne_code_schrift_und_zeichenketten_die_wie_code_aussehen():
    # Directory-Prüfung 12.12.2026: v0.13.0 (7ab2703) abgelehnt mit „Text changed in a plugin with commands —
    # Files include README.md (shell command, variable, or character code)“. Diese Bereinigung (keine
    # Code-Schrift, kein SMILES im Text, keine nackten Hostnamen, keine Einheiten mit Schrägstrich) hat
    # NICHT gereicht: 3a86f5c wurde mit demselben Befund abgelehnt. Welche Stelle die Prüfung meint, zeigt
    # das Portal nicht. Der Test hält nur fest, was wir seitdem aus dem README heraushalten.
    readme = (CHEMPANE_PLUGIN / "README.md").read_text(encoding="utf-8")
    assert "`" not in readme
    ohne_links = re.sub(r"\]\([^)]*\)", "]", readme)
    treffer = re.findall(r"[A-Za-z0-9]\(=|[=@$]|\b[A-Za-z][A-Za-z0-9-]*(?:\.[a-z]{2,})+\b|\w/\w", ohne_links)
    assert not treffer, treffer
    # 13.12.2026: letzte Reste, die einer Wortprüfung wie Adresse oder Zeichencode vorkommen können
    # („Fly.io" war hier bis dahin erlaubt; „U.S." und „&" in der Überschrift). Ob sie der Auslöser waren, ist unbelegt.
    for rest in ("Fly.io", "U.S.", "&"):
        assert rest not in ohne_links, rest
