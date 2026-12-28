"""Ein einzelner langsamer 3D-Aufruf darf die anderen Werkzeuge nicht aufhalten."""

import threading
from concurrent.futures import ThreadPoolExecutor, wait
from functools import wraps
from threading import Event
from types import SimpleNamespace

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from rdkit import Chem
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


@pytest.fixture
def metered(monkeypatch):
    clock = SimpleNamespace(wall=1000.0, cpu=0.0, cost=3.0)
    monkeypatch.setattr(remote, "_CONFORMERS", {})
    monkeypatch.setattr(remote, "time", SimpleNamespace(
        monotonic=lambda: clock.wall, thread_time=lambda: clock.cpu,
    ))
    embed = structure3d.embed_3d

    def costly(mol, **kw):
        clock.cpu += clock.cost
        return embed(mol, **kw)

    monkeypatch.setattr(structure3d, "embed_3d", costly)
    return clock


def _model(client, text, ip, proxy="192.0.2.1"):
    req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
           "params": {"name": "generate_3d", "arguments": {"name_or_smiles": text}}}
    response = client.post("/mcp", json=req, headers={
        "Accept": "application/json, text/event-stream", "Fly-Client-IP": proxy, "CF-Connecting-IP": ip,
    })
    return response.json()["result"]


def _app():
    return remote.create_remote_app(remote.RemoteConfig(
        tools=("generate_molecule", "generate_3d"), trust_proxy=True, proxy_ranges=("192.0.2.0/24",),
    ))


def test_separate_credits_through_trusted_proxy(metered):
    with TestClient(_app()) as client:
        a, b = "198.51.100.1", "198.51.100.2"
        assert not _model(client, "CCO", a)["isError"]
        assert not _model(client, "CCN", b)["isError"]
        assert not _model(client, "CCO", a)["isError"]
        error = _model(client, "CCC", a)["content"][0]["text"]
        assert "your network" in error and "121 seconds" in error
        metered.wall += 121
        assert not _model(client, "CCC", a)["isError"]


@pytest.mark.parametrize("proxy", ["192.0.2.1", "203.0.113.1"])
def test_same_ipv6_prefix_or_untrusted_forwarder_share_credit(metered, proxy):
    with TestClient(_app()) as client:
        assert not _model(client, "CCO", "2001:db8::1", proxy)["isError"]
        other = "2001:db8::2" if proxy == "192.0.2.1" else "2001:db8:1::1"
        assert "your network" in _model(client, "CCC", other, proxy)["content"][0]["text"]


def test_emergency_limit_spares_next_network_and_recovers(metered):
    with TestClient(_app()) as client:
        metered.cost = 15
        assert not _model(client, "CCO", "198.51.100.1")["isError"]
        metered.cost = 2
        assert not _model(client, "CCN", "198.51.100.2")["isError"]
        assert "server-wide" in _model(client, "CCC", "198.51.100.3")["content"][0]["text"]
        assert not _model(client, "CCO", "198.51.100.3")["isError"]
        metered.wall += 31
        assert not _model(client, "CCC", "198.51.100.3")["isError"]


def test_bounded_accounts_expire_without_evicting_debt(metered, monkeypatch):
    monkeypatch.setattr(remote, "_MAX_ACCOUNTS", 1, raising=False)
    with TestClient(_app()) as client:
        assert not _model(client, "CCO", "198.51.100.1")["isError"]
        assert "capacity" in _model(client, "CCC", "198.51.100.2")["content"][0]["text"]
        assert "your network" in _model(client, "CCC", "198.51.100.1")["content"][0]["text"]
        assert "198.51.100" not in repr(remote._EMBED_BUDGET)
        metered.wall += 181
        client.get("/healthz")
        assert not remote._EMBED_BUDGET.accounts
        assert not _model(client, "CCC", "198.51.100.2")["isError"]


def test_3d_privacy_explains_network_credit_only_when_enabled():
    for active in (True, False):
        cfg = remote.RemoteConfig(operator="example", contact="contact",
                                  tools=("generate_molecule", "generate_3d") if active else ("generate_molecule",))
        with TestClient(remote.create_remote_app(cfg)) as client:
            assert ("3D CPU credit" in client.get("/privacy").text) is active


def test_access_log_keeps_status_but_omits_address_and_query():
    import logging

    logger = logging.getLogger("uvicorn.access")
    remove = remote.install_log_privacy()
    try:
        record = logger.makeRecord(logger.name, logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                                   ("198.51.100.1:42", "POST", "/mcp?ip=198.51.100.1", "1.1", 200), None)
        assert logger.filter(record)
        assert "198.51.100.1" not in record.getMessage()
        assert "POST /mcp HTTP/1.1" in record.getMessage() and "200" in record.getMessage()
    finally:
        remove()


def test_comparison_and_3d_charge_the_same_cpu_account(monkeypatch):
    clock = SimpleNamespace(wall=1000.0, cpu=0.0)
    monkeypatch.setattr(remote, "time", SimpleNamespace(
        monotonic=lambda: clock.wall, thread_time=lambda: clock.cpu,
    ))
    monkeypatch.setattr(remote, "_CONFORMERS", {})

    def costly(*args, **kwargs):
        clock.cpu += 2
        raise ValueError("timed out")

    monkeypatch.setattr(remote, "_comparison_figure", costly)
    with pytest.raises(ValueError, match="timed out"):
        remote.remote_compare_molecules(["CCO", "CCN"])
    with pytest.raises(ToolError, match="retry"):
        remote.remote_generate_3d("CCO")
    with pytest.raises(ToolError, match="retry"):
        remote.remote_compare_molecules(["CCO", "CCN"])


def test_comparison_lookup_leaves_cpu_slot_free(monkeypatch):
    old = remote.resolve
    entered, finish = Event(), Event()

    def slow(name):
        if name == "CCN":
            entered.set()
            assert finish.wait(5)
        return old(name)

    monkeypatch.setattr(remote, "resolve", slow)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(remote.remote_compare_molecules, ["CCN", "CCC"])
        try:
            assert entered.wait(2)
            assert remote.remote_generate_3d("CCO").formula == "C2H6O"
            # Eine langsame Namenssuche belegt den Vergleichsplatz nicht (Science-Probe 28.12.2026: zweimal „busy“).
            assert remote.remote_compare_molecules(["C", "N"]).svg
        finally:
            finish.set()
        assert future.result().svg


def test_slow_lookups_stay_bounded(monkeypatch):
    finish, entered = Event(), threading.Semaphore(0)

    def slow(name):
        entered.release()
        assert finish.wait(5)
        raise ValueError("done")

    monkeypatch.setattr(remote, "resolve", slow)
    with ThreadPoolExecutor(3) as pool:
        futures = [pool.submit(remote.remote_compare_molecules, ["CCN", "CCC"]) for _ in range(3)]
        try:
            for _ in futures:
                assert entered.acquire(timeout=2)
            with pytest.raises(ToolError, match="busy"):
                remote.remote_compare_molecules(["C", "N"])
        finally:
            finish.set()
        assert all(isinstance(f.exception(), ValueError) for f in futures)


@pytest.mark.parametrize("slot,invoke", [
    ("_COMPARE_SLOT", lambda: remote.remote_compare_molecules(["CCO", "CCCO"])),
    ("_3D_SLOT", lambda: remote.remote_generate_3d("CCO")),
    ("_MECHANISM_SLOT", lambda: remote.remote_generate_mechanism("sn2", ["CCBr", "[OH-]"])),
    ("_CPU_SLOT", lambda: remote.remote_compare_molecules(["CCO", "CCN"])),
])
def test_short_contention_succeeds(slot, invoke):
    started = Event()

    def run():
        started.set()
        return invoke()

    with ThreadPoolExecutor(1) as pool:
        with getattr(remote, slot):
            future = pool.submit(run)
            assert started.wait(1)
            assert not wait([future], timeout=0.1).done
        assert future.result()


def test_burst_leaves_one_slot_free():
    with ThreadPoolExecutor(20) as pool:
        with remote._COMPARE_SLOT:
            futures = [pool.submit(remote.remote_compare_molecules, ["CCO", "CCC"]) for _ in range(20)]
            done, pending = wait(futures, timeout=0.3)
            assert len(pending) == 2
            assert all(isinstance(f.exception(), ToolError) for f in done)
            assert remote.remote_generate_molecule("CCO").properties["formula"] == "C2H6O"
        assert all(f.result().svg for f in pending)


def test_credit_checked_only_after_wait(monkeypatch):
    clock = SimpleNamespace(wall=1000.0, cpu=0.0)
    monkeypatch.setattr(remote, "time", SimpleNamespace(
        monotonic=lambda: clock.wall, thread_time=lambda: clock.cpu,
    ))
    budget = remote._EMBED_BUDGET
    with budget.charge():
        clock.cpu += 1.1
    with ThreadPoolExecutor(1) as pool:
        with remote._CPU_SLOT:
            future = pool.submit(budget.embed, Chem.MolFromSmiles("CCO"))
            assert not wait([future], timeout=0.1).done
            clock.wall += 60
            clock.cpu += 5
        assert future.result()
        assert budget.accounts[None].spent == pytest.approx(0.1)


def test_http_burst_rejects_excess_before_worker_queue(monkeypatch):
    finish = Event()
    entered = Event()
    original = remote.remote_compare_molecules

    @wraps(original)
    def blocked(*args, **kwargs):
        entered.set()
        assert finish.wait(5)
        return original(*args, **kwargs)

    monkeypatch.setitem(remote._EXTRA_TOOLS, "compare_molecules", (
        blocked, *remote._EXTRA_TOOLS["compare_molecules"][1:],
    ))
    cfg = remote.RemoteConfig(tools=("generate_molecule", "compare_molecules"))
    with TestClient(remote.create_remote_app(cfg)) as client, ThreadPoolExecutor(20) as pool:
        def compare():
            req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                   "params": {"name": "compare_molecules", "arguments": {"structures": ["C", "CCC"]}}}
            return client.post("/mcp", json=req, headers={"Accept": "application/json, text/event-stream"})

        futures = [pool.submit(compare) for _ in range(20)]
        try:
            assert entered.wait(2)
            done, pending = wait(futures, timeout=1)
            assert len(pending) == 8
            assert all(f.result().status_code == 503 for f in done)
        finally:
            finish.set()
