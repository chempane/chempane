"""Eine Sperre für alles, was matplotlib zeichnet.

Das MCP-SDK führt synchrone Werkzeuge in Worker-Threads aus, ein Host kann also mehrere
Diagramme zugleich anfordern (der gehostete Server lässt vier Aufrufe zugleich zu). matplotlib
ist nicht threadsicher; sichtbar wurde es am Mathtext-Parser: im Lasttest vom 12.12.2026
scheiterten 16 % der Energieprofile und 10 % der Dosis-Wirkungs-Kurven mit `ParseException`.
Jede Funktion, die eine Figur baut, ausmisst oder speichert, läuft deshalb hinter `serial` —
eine Zeichnung nach der anderen je Prozess. Der Durchsatz leidet nicht messbar: das Zeichnen
ist reine Rechenzeit unter dem GIL.
"""

from __future__ import annotations

import functools
import threading

PLOT_LOCK = threading.RLock()  # wiedereintretend: eine Zeichenfunktion darf eine andere rufen


def serial(fn):
    """Dekorator: `fn` läuft nie zugleich mit einer anderen Zeichenfunktion."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        # Hinter der Sperre gilt auch der gemeinsame Stil (plot_style.py): rcParams sind
        # Prozesszustand wie der Mathtext-Parser, also derselbe Ort.
        from matplotlib import rc_context

        from chempane.plot_style import RC

        with PLOT_LOCK, rc_context(RC):
            return fn(*args, **kwargs)

    return wrapper
