"""Frist für den 3D-Abruf am lokalen HTTP-Server, ohne externes Netz."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import BoundedSemaphore, Thread
from time import monotonic, sleep

from chempane import databases


def test_troepfelnder_body_gibt_3d_platz_an_der_frist_frei(monkeypatch):
    sent = bytearray()

    class SlowBody(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", "60")
            self.end_headers()
            for _ in range(60):
                try:
                    self.wfile.write(b"x")
                except ConnectionError:
                    break
                sent.extend(b"x")
                sleep(0.02)

        def log_message(self, *args):
            pass

    # Ein freier Platz. Erst der Abschluss des Workers gibt ihn wieder frei.
    slot = BoundedSemaphore(1)
    monkeypatch.setattr(databases, "_3D_SLOTS", slot)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    with ThreadingHTTPServer(("127.0.0.1", 0), SlowBody) as server:
        url = f"http://127.0.0.1:{server.server_port}/{{key}}"
        monkeypatch.setattr(databases, "_PUBCHEM_3D_URL", url)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            timeout = 0.3
            start = monotonic()
            result = databases.pubchem_3d_sdf_by_inchikey("key", timeout=timeout)
            returned = monotonic() - start
            assert slot.acquire(timeout=2)
            elapsed = monotonic() - start
            print(f"Frist {timeout:.3f}s, Rückkehr {returned:.3f}s, Platz frei {elapsed:.3f}s")
            assert result is None
            assert len(sent) >= 3
            assert elapsed <= timeout + 0.2
        finally:
            server.shutdown()
            thread.join()
