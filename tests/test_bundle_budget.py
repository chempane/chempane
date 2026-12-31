"""Größenbudget für das Panel-Bundle (Plan Phase 0, neu angesetzt 12.11.2026).

Das Panel ist eine einzige Datei, aber zwei Lasten: der Teil, den jedes Panel beim
Start parst, und die 3D-Engine (Mol*), die als `text/plain` eingebettet ist und erst
bei einem Protein ausgeführt wird. Gemessen 12.11.2026: Start-Teil 519.911 B,
Engine 2.476.772 B. Ein gemeinsames Budget würde ein Anwachsen des Start-Teils
hinter der großen Engine verstecken — deshalb zwei Grenzen.

Rot heißt nicht „Grenze anheben“: erst nachsehen, was dazugekommen ist. Angehoben
wird nur bewusst, mit dem Grund im selben Commit.

29.12.2026, 650.000 → 670.000 (W23): Die benannten Punkte in sieben Diagrammtypen (lesen, treffen,
Differenz, Zeichnen, Sätze) kosten 12.566 B, der Start-Teil wuchs von 637.499 auf 650.065 B. Rund
74.000 B davon sind durchgehend der Kommentar mit den Lizenztexten, kein Code.

31.12.2026, 670.000 → 685.000 (W26): Das Panel für Rechnungen und Spektrenvorhersage kostet 8.238 B,
der Start-Teil wuchs von 663.299 auf 671.537 B. Die gehostete Seite steht bei 703.706 B, ihre Grenze
stieg im selben Schritt von 700.000 auf 715.000 B (das Verzeichnis verlangt unter 2 MB).
"""

import re
from pathlib import Path

DIST = Path(__file__).resolve().parents[1] / "chempane" / "ui" / "dist" / "index.html"
ENGINE = re.compile(rb'<script type="text/plain" id="chem-cartoon-engine">(.*?)</script>', re.S)

START_BUDGET = 685_000      # jedes Panel parst das beim Start
ENGINE_BUDGET = 2_700_000   # nur bei Proteinen ausgeführt


def split_sizes(html: bytes) -> tuple[int, int]:
    """(Start-Teil, Engine) in Bytes; ohne Engine-Block zählt alles zum Start-Teil."""
    match = ENGINE.search(html)
    engine = len(match.group(1)) if match else 0
    return len(html) - engine, engine


def test_engine_block_wird_gefunden():
    _, engine = split_sizes(DIST.read_bytes())
    assert engine > 0, "Engine-Block nicht gefunden — das Budget würde sonst alles dem Start-Teil anlasten"


def test_start_teil_bleibt_im_budget():
    start, _ = split_sizes(DIST.read_bytes())
    assert start <= START_BUDGET, f"Start-Teil des Panels {start} B > {START_BUDGET} B"


def test_engine_bleibt_im_budget():
    _, engine = split_sizes(DIST.read_bytes())
    assert engine <= ENGINE_BUDGET, f"3D-Engine {engine} B > {ENGINE_BUDGET} B"


def test_ohne_engine_block_zaehlt_alles_zum_start():
    assert split_sizes(b"<html>abc</html>") == (16, 0)
