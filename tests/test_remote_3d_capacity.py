"""Ein einzelner langsamer 3D-Aufruf darf die anderen Werkzeuge nicht aufhalten."""

from concurrent.futures import ThreadPoolExecutor, wait
from threading import Event
from types import SimpleNamespace

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from starlette.testclient import TestClient

from chempane import remote, structure3d


@pytest.mark.parametrize("count", [4, 8])
def test_slow_3d_leaves_room_for_draw_and_rejects_excess_calls(monkeypatch, count):
    entered, finish = Event(), Event()
    resolve = remote.resolve
    calls = []

    def slow(name):
        if name == "CCO":
            calls.append(name)
            entered.set()
            assert finish.wait(10)
        return resolve(name)

    monkeypatch.setattr(remote, "resolve", slow)
    cfg = remote.RemoteConfig(tools=("generate_molecule", "generate_3d"), max_concurrent=4)
    with TestClient(remote.create_remote_app(cfg)) as client, ThreadPoolExecutor(count + 1) as pool:
        def call(name, smiles):
            req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                   "params": {"name": name, "arguments": {"name_or_smiles": smiles}}}
            response = client.post("/mcp", json=req, headers={"Accept": "application/json, text/event-stream"})
            assert response.status_code == 200
            return response.json()["result"]

        first = pool.submit(call, "generate_3d", "CCO")
        try:
            assert entered.wait(3)
            extra = [pool.submit(call, "generate_3d", "CCO") for _ in range(count - 1)]
            draw = pool.submit(call, "generate_molecule", "CC(=O)Nc1ccc(O)cc1")
            assert client.get("/healthz").status_code == 200
            assert not wait([draw, *extra], timeout=2).not_done
            assert draw.result()["structuredContent"]["properties"]["formula"] == "C8H9NO2"
            for future in extra:
                result = future.result()
                assert result["isError"] and "retry" in result["content"][0]["text"].lower()
            assert len(calls) == 1
        finally:
            finish.set()
        assert first.result()["structuredContent"]["formula"] == "C2H6O"
        assert call("generate_3d", "CCO")["structuredContent"]["formula"] == "C2H6O"


@pytest.mark.parametrize("failed", [False, True])
def test_cpu_debt_charged_even_on_failure_but_cached_geometry_stays_available(monkeypatch, failed):
    monkeypatch.setattr(remote, "_CONFORMERS", {})
    clock = SimpleNamespace(wall=1000.0, cpu=0.0)
    monkeypatch.setattr(remote, "time", SimpleNamespace(
        monotonic=lambda: clock.wall, thread_time=lambda: clock.cpu,
    ))
    embed = structure3d.embed_3d
    calls = []

    def costly(mol, **kw):
        calls.append(mol)
        if len(calls) == 2:
            clock.cpu += 3
            if failed:
                raise ValueError("embedding failed")
        return embed(mol, **kw)

    monkeypatch.setattr(structure3d, "embed_3d", costly)
    remote.remote_generate_3d("CCO")
    if failed:
        with pytest.raises(ValueError, match="embedding failed"):
            remote.remote_generate_3d("CCC")
    else:
        remote.remote_generate_3d("CCC")
    assert remote.remote_generate_3d("CCO", label="cached").name == "cached"
    clock.wall += 119
    with pytest.raises(ToolError, match="retry"):
        remote.remote_generate_3d("CCN")
    assert len(calls) == 2
    clock.wall += 2
    assert remote.remote_generate_3d("CCN").formula == "C2H7N"
