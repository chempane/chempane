#!/usr/bin/env python3
"""Prüft, ob der gehostete Server antwortet: /healthz, MCP-initialize, tools/list.

Aufruf: python3 scripts/server_waechter.py https://mcp.chempane.com [--timeout 15] [--pause 5]

Gibt vier bis fünf Zeilen `schlüssel=wert` aus (state, check, status, checked_at, marke) und endet mit
0 (gesund), 3 (Problem gemeldet) oder einem anderen Code (Skriptfehler). Alle Werte stammen aus festen
Listen oder sind Zahlen — kein Byte der Serverantwort erreicht die Ausgabe, denn sie landet in einem
öffentlichen Issue und im Workflow.

Warum nicht nur /healthz: Der Health-Check meldet 200, auch wenn /mcp wegen des Tagesdeckels mit 429
abweist (gemessen 11.12.2026). Nur Standardbibliothek, damit der Workflow kein `uv sync` braucht.
"""

from __future__ import annotations

import argparse
import json
import socket
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone

USER_AGENT = "chempane-server-waechter/1"
TOOL = "generate_molecule"
WIEDERHOLUNGEN = 2  # nach dem ersten Versuch; ein einzelner Netzschluckauf öffnet kein Issue

# Zustände, die ohne Wiederholung gemeldet werden: sie sind Antworten des Servers, kein Schluckauf.
_ENDGUELTIG = {"daily_limit_reached", "rate_limit_exceeded", "tool_missing"}

_HEADER = {
    "content-type": "application/json",
    "accept": "application/json, text/event-stream",
    "user-agent": USER_AGENT,
}
_INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "server-waechter", "version": "1"},
    },
}
_TOOLS_LIST = {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}


@dataclass(frozen=True)
class Ergebnis:
    state: str  # ok · daily_limit_reached · rate_limit_exceeded · http_error · timeout · unreachable · invalid_response · tool_missing
    check: str  # healthz · initialize · tools_list
    status: int | None  # HTTP-Status, None ohne Antwort


def _abrufen(url: str, daten: bytes | None, header: dict[str, str], timeout: float) -> tuple[int, bytes]:
    """(status, body) — auch für 4xx/5xx; Netzfehler steigen als Ausnahme auf."""
    anfrage = urllib.request.Request(url, data=daten, headers=header, method="POST" if daten else "GET")
    try:
        with urllib.request.urlopen(anfrage, timeout=timeout) as antwort:  # noqa: S310 (URL kommt vom Workflow)
            return antwort.status, antwort.read(1_000_000)
    except urllib.error.HTTPError as fehler:
        with fehler:
            return fehler.code, fehler.read(10_000)


def _json_lesen(body: bytes) -> object | None:
    """JSON direkt oder aus der ersten `data:`-Zeile einer SSE-Antwort; None, wenn nichts passt."""
    text = body.decode("utf-8", errors="replace").strip()
    if text.startswith("event:") or text.startswith("data:"):
        daten = [z[5:].strip() for z in text.splitlines() if z.startswith("data:")]
        text = daten[0] if daten else ""
    try:
        return json.loads(text)
    except ValueError:
        return None


def _limit_zustand(body: bytes) -> str:
    """429 mit bekannter Fehlerkennung → eigener Zustand, sonst http_error."""
    daten = _json_lesen(body)
    fehler = daten.get("error") if isinstance(daten, dict) else None
    if fehler in ("daily_limit_reached", "rate_limit_exceeded"):
        return fehler
    return "http_error"


def _healthz_bewerten(status: int, _body: bytes) -> str:
    return "ok" if status == 200 else "http_error"


def _initialize_bewerten(status: int, body: bytes) -> str:
    if status == 429:
        return _limit_zustand(body)
    if status != 200:
        return "http_error"
    daten = _json_lesen(body)
    try:
        name = daten["result"]["serverInfo"]["name"]  # type: ignore[index]
    except (KeyError, TypeError):
        return "invalid_response"
    return "ok" if isinstance(name, str) and name else "invalid_response"


def _tools_bewerten(status: int, body: bytes) -> str:
    if status == 429:
        return _limit_zustand(body)
    if status != 200:
        return "http_error"
    daten = _json_lesen(body)
    try:
        tools = daten["result"]["tools"]  # type: ignore[index]
        namen = {t.get("name") for t in tools if isinstance(t, dict)}
    except (KeyError, TypeError, AttributeError):
        return "invalid_response"
    return "ok" if TOOL in namen else "tool_missing"


def _einmal(check, url, daten, header, bewerten, timeout) -> Ergebnis:
    try:
        status, body = _abrufen(url, daten, header, timeout)
    except (TimeoutError, socket.timeout):
        return Ergebnis("timeout", check, None)
    except urllib.error.URLError as fehler:
        art = "timeout" if isinstance(fehler.reason, (TimeoutError, socket.timeout)) else "unreachable"
        return Ergebnis(art, check, None)
    except (ConnectionError, OSError):
        return Ergebnis("unreachable", check, None)
    return Ergebnis(bewerten(status, body), check, status)


def _mit_wiederholung(check, url, daten, header, bewerten, timeout, pause) -> Ergebnis:
    for versuch in range(WIEDERHOLUNGEN + 1):
        ergebnis = _einmal(check, url, daten, header, bewerten, timeout)
        if ergebnis.state == "ok" or ergebnis.state in _ENDGUELTIG or versuch == WIEDERHOLUNGEN:
            return ergebnis
        time.sleep(pause)
    raise AssertionError("unerreichbar")


def probe(base_url: str, timeout: float = 15.0, pause: float = 5.0) -> Ergebnis:
    """Drei Proben nacheinander; die erste, die scheitert, bestimmt das Ergebnis."""
    basis = base_url.rstrip("/")
    ergebnis = _mit_wiederholung(
        "healthz", basis + "/healthz", None, {"user-agent": USER_AGENT}, _healthz_bewerten, timeout, pause
    )
    if ergebnis.state != "ok":
        return ergebnis
    ergebnis = _mit_wiederholung(
        "initialize", basis + "/mcp", json.dumps(_INITIALIZE).encode(), _HEADER, _initialize_bewerten, timeout, pause
    )
    if ergebnis.state != "ok":
        return ergebnis
    # Der Server läuft zustandslos (stateless_http): tools/list braucht keine Session.
    header = {**_HEADER, "mcp-protocol-version": _INITIALIZE["params"]["protocolVersion"]}
    return _mit_wiederholung(
        "tools_list", basis + "/mcp", json.dumps(_TOOLS_LIST).encode(), header, _tools_bewerten, timeout, pause
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check that a hosted chempane server answers MCP requests.")
    parser.add_argument("url", help="base URL, e.g. https://mcp.chempane.com")
    parser.add_argument("--timeout", type=float, default=15.0, help="seconds per request (default 15)")
    parser.add_argument("--pause", type=float, default=5.0, help="seconds between retries (default 5)")
    args = parser.parse_args(argv)
    if not args.url.startswith(("http://", "https://")):
        parser.error("url must start with http:// or https://")

    ergebnis = probe(args.url, timeout=args.timeout, pause=args.pause)
    status = "" if ergebnis.status is None else str(ergebnis.status)
    print(f"state={ergebnis.state}")
    print(f"check={ergebnis.check}")
    print(f"status={status}")
    print(f"checked_at={datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
    # Fingerabdruck ohne Zeit: gleicher Zustand = kein neuer Kommentar im Issue
    print(f"marke=server-waechter-{ergebnis.state}-{ergebnis.check}-{status or 'none'}")
    return 0 if ergebnis.state == "ok" else 3


if __name__ == "__main__":
    sys.exit(main())
