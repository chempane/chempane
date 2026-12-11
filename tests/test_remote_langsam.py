"""Langsame Anfragen dürfen die wenigen Rechenplätze des gehosteten Servers nicht belegen.

Echte Sockets gegen uvicorn: der TestClient liefert den Body immer sofort.
"""

from __future__ import annotations

import json
import socket
import threading
import time
import urllib.error
import urllib.request

import uvicorn

from chempane.remote import RemoteConfig, create_remote_app

_INIT = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "p", "version": "0"}},
}


def _frei() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _starte(cfg: RemoteConfig):
    server = uvicorn.Server(uvicorn.Config(create_remote_app(cfg), host="127.0.0.1", port=cfg.port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            return server, thread
        time.sleep(0.05)
    raise RuntimeError("uvicorn startet nicht")


def _kopf(port: int, laenge: str) -> bytes:
    return (
        f"POST /mcp HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nContent-Type: application/json\r\n"
        f"Accept: application/json, text/event-stream\r\n{laenge}\r\n\r\n"
    ).encode()


def _antwortcode(sock: socket.socket, timeout: float) -> int:
    sock.settimeout(timeout)
    daten = sock.recv(200)
    return int(daten.split(b" ", 2)[1])


def test_langsamer_body_belegt_keinen_platz():
    port = _frei()
    cfg = RemoteConfig(port=port, max_concurrent=2, queue_wait_seconds=1.0, body_timeout_seconds=1.0)
    server, thread = _starte(cfg)
    langsam = []
    try:
        for _ in range(2):
            s = socket.create_connection(("127.0.0.1", port))
            s.sendall(_kopf(port, "Content-Length: 60000") + b"{")
            langsam.append(s)
        time.sleep(0.3)
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/mcp",
            data=json.dumps(_INIT).encode(),
            headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"},
        )
        try:
            status = urllib.request.urlopen(req, timeout=10).status
        except urllib.error.HTTPError as exc:
            status = exc.code
        assert status == 200, "eine normale Anfrage muss trotz zwei hängender Bodies durchkommen"
        # Die hängenden Anfragen enden nach der Zeitgrenze mit 408 statt offen zu bleiben.
        assert [_antwortcode(s, 5) for s in langsam] == [408, 408]
    finally:
        for s in langsam:
            s.close()
        server.should_exit = True
        thread.join(5)


def test_chunked_body_ueber_der_grenze_wird_abgewiesen():
    port = _frei()
    cfg = RemoteConfig(port=port, max_request_body_bytes=8192, body_timeout_seconds=2.0)
    server, thread = _starte(cfg)
    try:
        with socket.create_connection(("127.0.0.1", port)) as s:
            s.sendall(_kopf(port, "Transfer-Encoding: chunked"))
            stueck = b"x" * 4096
            try:
                for _ in range(4):
                    s.sendall(f"{len(stueck):x}\r\n".encode() + stueck + b"\r\n")
                s.sendall(b"0\r\n\r\n")
            except OSError:
                pass  # der Server darf die Verbindung nach der Antwort schließen
            assert _antwortcode(s, 5) == 413
    finally:
        server.should_exit = True
        thread.join(5)
