"""scripts/server_waechter.py: der gehostete Server gegen einen lokalen Fake-Server.

Jeder Fall spielt eine Antwort des echten Servers nach (200, 429 Tagesdeckel, 429 Rate-Limit,
503, Zeitüberschreitung, kaputtes JSON) und prüft den gemeldeten Zustand. Die Ausgabe darf nie
Text aus der Serverantwort enthalten — sie landet in einem öffentlichen Issue.
"""

import importlib.util
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SKRIPT = Path(__file__).parent.parent / "scripts" / "server_waechter.py"
spec = importlib.util.spec_from_file_location("server_waechter", SKRIPT)
waechter = importlib.util.module_from_spec(spec)
sys.modules["server_waechter"] = waechter  # dataclass braucht das Modul in sys.modules
spec.loader.exec_module(waechter)

GEHEIM = "nutzertext-der-nie-ins-issue-darf"

INIT_OK = {
    "jsonrpc": "2.0",
    "id": 1,
    "result": {"protocolVersion": "2025-06-18", "serverInfo": {"name": "chempane", "version": "0.13.0"}},
}
TOOLS_OK = {"jsonrpc": "2.0", "id": 2, "result": {"tools": [{"name": "generate_molecule"}]}}


def _antwort(status, body, content_type="application/json"):
    return {"status": status, "body": body, "content_type": content_type}


def _json(status, obj):
    return _antwort(status, json.dumps(obj))


GESUND = {
    "healthz": [_antwort(200, "ok", "text/plain")],
    "initialize": [_json(200, INIT_OK)],
    "tools/list": [_json(200, TOOLS_OK)],
}


class _Fake:
    """Antwortet je Probe der Reihe nach aus einer Liste; die letzte Antwort bleibt stehen."""

    def __init__(self, plan, verzoegerung=0.0):
        self.plan = {k: list(v) for k, v in plan.items()}
        self.verzoegerung = verzoegerung
        self.anfragen = []

    def naechste(self, probe):
        self.anfragen.append(probe)
        liste = self.plan[probe]
        return liste.pop(0) if len(liste) > 1 else liste[0]


@pytest.fixture
def fake_server():
    server_liste = []

    def starten(plan, verzoegerung=0.0):
        fake = _Fake(plan, verzoegerung)

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def _senden(self, antwort):
                if fake.verzoegerung:
                    time.sleep(fake.verzoegerung)
                daten = antwort["body"].encode()
                try:
                    self.send_response(antwort["status"])
                    self.send_header("content-type", antwort["content_type"])
                    self.send_header("content-length", str(len(daten)))
                    self.end_headers()
                    self.wfile.write(daten)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def do_GET(self):
                if self.path == "/healthz":
                    self._senden(fake.naechste("healthz"))
                else:
                    self._senden(_antwort(404, "not found", "text/plain"))

            def do_POST(self):
                laenge = int(self.headers.get("content-length", "0"))
                anfrage = json.loads(self.rfile.read(laenge))
                assert self.path == "/mcp"
                assert self.headers["content-type"] == "application/json"
                assert "text/event-stream" in self.headers["accept"]
                self._senden(fake.naechste(anfrage["method"]))

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        server_liste.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}", fake

    yield starten
    for server in server_liste:
        server.shutdown()
        server.server_close()


def _pruefen(url, **kwargs):
    kwargs.setdefault("timeout", 2.0)
    kwargs.setdefault("pause", 0.0)
    return waechter.probe(url, **kwargs)


def test_gesunder_server_ist_ok(fake_server):
    url, fake = fake_server(GESUND)
    ergebnis = _pruefen(url)
    assert (ergebnis.state, ergebnis.check, ergebnis.status) == ("ok", "tools_list", 200)
    assert fake.anfragen == ["healthz", "initialize", "tools/list"]


def test_url_mit_schraegstrich_am_ende(fake_server):
    url, _ = fake_server(GESUND)
    assert _pruefen(url + "/").state == "ok"


def test_sse_antwort_wird_gelesen(fake_server):
    def sse(obj):
        return _antwort(200, f"event: message\ndata: {json.dumps(obj)}\n\n", "text/event-stream")

    url, _ = fake_server({**GESUND, "initialize": [sse(INIT_OK)], "tools/list": [sse(TOOLS_OK)]})
    assert _pruefen(url).state == "ok"


def test_tagesdeckel_ist_eigener_zustand(fake_server):
    body = {"error": "daily_limit_reached", "retry_after_seconds": 3600, "x": GEHEIM}
    url, fake = fake_server({**GESUND, "initialize": [_json(429, body)]})
    ergebnis = _pruefen(url)
    assert (ergebnis.state, ergebnis.check, ergebnis.status) == ("daily_limit_reached", "initialize", 429)
    # kein Wiederholen: der Deckel ist ein Zustand, kein Schluckauf
    assert fake.anfragen == ["healthz", "initialize"]


def test_rate_limit_ist_eigener_zustand(fake_server):
    body = {"error": "rate_limit_exceeded", "retry_after_seconds": 20}
    url, _ = fake_server({**GESUND, "initialize": [_json(429, body)]})
    ergebnis = _pruefen(url)
    assert (ergebnis.state, ergebnis.check, ergebnis.status) == ("rate_limit_exceeded", "initialize", 429)


def test_unbekannter_429_ist_http_fehler(fake_server):
    url, _ = fake_server({**GESUND, "initialize": [_antwort(429, "slow down", "text/plain")]})
    ergebnis = _pruefen(url)
    assert (ergebnis.state, ergebnis.status) == ("http_error", 429)


def test_503_nach_zwei_wiederholungen(fake_server):
    url, fake = fake_server({**GESUND, "healthz": [_antwort(503, GEHEIM, "text/plain")]})
    ergebnis = _pruefen(url)
    assert (ergebnis.state, ergebnis.check, ergebnis.status) == ("http_error", "healthz", 503)
    assert fake.anfragen == ["healthz"] * 3


def test_einzelner_schluckauf_zaehlt_nicht(fake_server):
    url, fake = fake_server({**GESUND, "healthz": [_antwort(503, "", "text/plain"), _antwort(200, "ok", "text/plain")]})
    assert _pruefen(url).state == "ok"
    assert fake.anfragen == ["healthz", "healthz", "initialize", "tools/list"]


def test_zeitueberschreitung(fake_server):
    url, fake = fake_server(GESUND, verzoegerung=1.0)
    ergebnis = _pruefen(url, timeout=0.2)
    assert (ergebnis.state, ergebnis.check, ergebnis.status) == ("timeout", "healthz", None)
    assert fake.anfragen == ["healthz"] * 3


def test_kaputtes_json(fake_server):
    url, _ = fake_server({**GESUND, "initialize": [_antwort(200, '{"jsonrpc": "2.0", "res')]})
    ergebnis = _pruefen(url)
    assert (ergebnis.state, ergebnis.check, ergebnis.status) == ("invalid_response", "initialize", 200)


def test_initialize_ohne_servername(fake_server):
    ohne = {"jsonrpc": "2.0", "id": 1, "result": {"serverInfo": {}}}
    url, _ = fake_server({**GESUND, "initialize": [_json(200, ohne)]})
    assert _pruefen(url).state == "invalid_response"


def test_tool_fehlt(fake_server):
    andere = {"jsonrpc": "2.0", "id": 2, "result": {"tools": [{"name": "something_else"}]}}
    url, _ = fake_server({**GESUND, "tools/list": [_json(200, andere)]})
    ergebnis = _pruefen(url)
    assert (ergebnis.state, ergebnis.check, ergebnis.status) == ("tool_missing", "tools_list", 200)


def test_nicht_erreichbar():
    ergebnis = _pruefen("http://127.0.0.1:9", timeout=0.5)
    assert (ergebnis.state, ergebnis.check) == ("unreachable", "healthz")


def test_ausgabe_enthaelt_keinen_antworttext(fake_server, capsys):
    body = {"error": "daily_limit_reached", "detail": GEHEIM}
    url, _ = fake_server({**GESUND, "initialize": [_json(429, body)]})
    rc = waechter.main([url, "--timeout", "2", "--pause", "0"])
    out = capsys.readouterr().out
    assert rc == 3
    assert GEHEIM not in out
    zeilen = dict(z.split("=", 1) for z in out.strip().splitlines())
    assert zeilen["state"] == "daily_limit_reached"
    assert zeilen["check"] == "initialize"
    assert zeilen["status"] == "429"
    assert zeilen["checked_at"].endswith("Z")
    assert zeilen["marke"] == "server-waechter-daily_limit_reached-initialize-429"


def test_main_gesund_rc_null(fake_server, capsys):
    url, _ = fake_server(GESUND)
    assert waechter.main([url, "--timeout", "2", "--pause", "0"]) == 0
    assert "state=ok" in capsys.readouterr().out
