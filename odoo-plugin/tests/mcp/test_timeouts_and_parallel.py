"""A call that gets no answer ends, and never holds up another call.

Covers: the profile timeout on the XML-RPC path (Odoo 14-18), parallel tool
calls, the hard deadline per call, and keep-alive reuse for reads.

Every test runs against local sockets and a throwaway ODOO_MCP_HOME.

Run standalone:   python -m pytest tests/mcp/test_timeouts_and_parallel.py
"""

from __future__ import annotations

import json
import socket
import sys
import threading
import time
import xmlrpc.client
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "mcp"))

import odoo_client  # noqa: E402
from fake_odoo import FakeOdoo  # noqa: E402
from test_mcp_routing import home_with, odoo  # noqa: E402
from test_mcp_server import Client  # noqa: E402

TIMEOUT = 5          # the smallest "timeout" a profile accepts
COUNT = {"model": "res.partner"}


# --------------------------------------------------------------------------
# Fixtures
# --------------------------------------------------------------------------


@pytest.fixture
def black_hole():
    """A socket that accepts connections and never answers."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(16)
    srv.settimeout(0.2)
    held, stop = [], threading.Event()

    def accept():
        while not stop.is_set():
            try:
                held.append(srv.accept()[0])
            except OSError:
                pass

    thread = threading.Thread(target=accept, daemon=True)
    thread.start()
    yield "http://127.0.0.1:%d" % srv.getsockname()[1]
    stop.set()
    thread.join(2)
    for conn in held:
        conn.close()
    srv.close()


class SlowOdoo(FakeOdoo):
    """A fake Odoo 17 that speaks HTTP/1.1 (keep-alive), counts its connections,
    and stalls the methods named in `stall` until `release` is set."""

    protocol_version = "HTTP/1.1"
    stall = frozenset()
    release = None
    connections = 0

    def setup(self):
        type(self).connections += 1
        super().setup()

    def do_POST(self):
        cls = type(self)
        if cls.stall and self.path.startswith("/xmlrpc/2/object"):
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length)
            params, _ = xmlrpc.client.loads(raw)
            if params[4] in cls.stall:
                cls.release.wait(60)
                return                       # hang up without an answer
            self.rfile = _Replay(raw)        # let FakeOdoo read the body again
        super().do_POST()


class _Replay:
    def __init__(self, data):
        self._data = data

    def read(self, n=-1):
        return self._data


def slow_odoo(db="acme", stall=()):
    handler = type("SlowOdoo_%s" % db, (SlowOdoo,), {
        "live_db": db, "key_valid": True, "stall": frozenset(stall),
        "release": threading.Event(), "connections": 0})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, "http://127.0.0.1:%d" % server.server_address[1]


@pytest.fixture
def make_odoo():
    started = []

    def make(**kw):
        server, url = slow_odoo(**kw)
        started.append(server)
        return server.RequestHandlerClass, url

    yield make
    for server in started:
        server.RequestHandlerClass.release.set()
        server.shutdown()


def send(client, name, arguments):
    """Send a tools/call without waiting for its answer; returns the request id."""
    client._id += 1
    msg = {"jsonrpc": "2.0", "id": client._id, "method": "tools/call",
           "params": {"name": name, "arguments": arguments}}
    client.proc.stdin.write(json.dumps(msg) + "\n")
    client.proc.stdin.flush()
    return client._id


def read_answer(client):
    """The next answer on stdout as (id, text, is_error)."""
    line = client.proc.stdout.readline()
    assert line, "server closed stdout"
    resp = json.loads(line)
    res = resp["result"]
    return resp["id"], res["content"][0]["text"], res["isError"]


# --------------------------------------------------------------------------
# The transport
# --------------------------------------------------------------------------


def profile(url, timeout=1):
    return SimpleNamespace(url=url, timeout=timeout, verify_ssl=True, db="acme",
                           username="admin", api_key="k-123456",
                           base_context=lambda: {}, secrets=lambda: ("k-123456",))


def test_xmlrpc_call_times_out_on_a_socket_that_never_answers(black_hole):
    client = odoo_client.OdooClient(profile(black_hole, timeout=1))
    started = time.monotonic()
    with pytest.raises(odoo_client.OdooTimeout) as err:
        client._rpc("object", "execute_kw", "acme", 2, "k", "res.partner", "search_count", [[]])
    assert time.monotonic() - started < 4
    assert "no answer in 1s" in str(err.value)
    assert 'Raise "timeout" in the profile' in str(err.value)


def test_timeout_on_a_call_that_changes_data_says_it_may_have_applied(black_hole):
    client = odoo_client.OdooClient(profile(black_hole, timeout=1))
    client._uid, client._flavor = 2, "xmlrpc"
    with pytest.raises(odoo_client.OdooTimeout) as write:
        client.write("res.partner", [7], {"name": "X"})
    assert "may or may not have been applied" in str(write.value)
    with pytest.raises(odoo_client.OdooTimeout) as read:
        client.search_count("res.partner", [])
    assert "may or may not" not in str(read.value)


def test_version_probe_that_times_out_is_not_asked_twice(black_hole):
    client = odoo_client.OdooClient(profile(black_hole, timeout=1))
    started = time.monotonic()
    with pytest.raises(odoo_client.OdooTimeout):
        client.version()
    assert time.monotonic() - started < 1.9, "one wait, not one per protocol"


def test_https_transport_carries_the_timeout_and_the_tls_setting():
    client = odoo_client.OdooClient(profile("https://odoo.invalid", timeout=7))
    conn = client._transport("object", False).make_connection("odoo.invalid")
    assert conn.timeout == 7
    client.p.verify_ssl = False
    transport = client._transport("object", False)
    assert transport.make_connection("odoo.invalid").timeout == 7
    assert transport.context is not None and not transport.context.check_hostname


def test_reads_reuse_one_connection_and_writes_open_a_fresh_one(make_odoo):
    handler, url = make_odoo()
    client = odoo_client.OdooClient(profile(url, timeout=5))
    client._uid, client._flavor = 2, "xmlrpc"
    for _ in range(3):
        assert client.search_count("res.partner", []) == 1
    assert handler.connections == 1, "three reads, one connection"
    client.write("res.partner", [7], {"name": "X"})
    assert handler.connections == 2, "a write never rides on an idle connection"


def test_idle_connection_past_its_age_is_not_reused(make_odoo, monkeypatch):
    handler, url = make_odoo()
    client = odoo_client.OdooClient(profile(url, timeout=5))
    client._uid, client._flavor = 2, "xmlrpc"
    client.search_count("res.partner", [])
    monkeypatch.setattr(odoo_client, "KEEPALIVE_IDLE_SECONDS", 0)
    client.search_count("res.partner", [])
    assert handler.connections == 2


# --------------------------------------------------------------------------
# The server process
# --------------------------------------------------------------------------


def test_dead_instance_times_out_and_a_healthy_one_answers_meanwhile(
        tmp_path, black_hole, make_odoo):
    """The acceptance case of the bug report."""
    _, good = make_odoo()
    env = home_with(tmp_path, {
        "dead": odoo(black_hole, db="acme", timeout=TIMEOUT),
        "good": odoo(good, db="acme", timeout=TIMEOUT)}, default="good")
    with Client(env_extra=env) as c:
        c.handshake()
        started = time.monotonic()
        dead_id = send(c, "odoo_count", dict(COUNT, instance="dead"))
        good_id = send(c, "odoo_count", dict(COUNT, instance="good"))

        first, text, err = read_answer(c)
        assert first == good_id, "the healthy instance answers while the dead one waits"
        assert not err and '"count": 1' in text, text
        assert time.monotonic() - started < TIMEOUT

        second, text, err = read_answer(c)
        waited = time.monotonic() - started
        assert second == dead_id and err
        assert "no answer in %ds" % TIMEOUT in text, text
        assert waited < TIMEOUT + 5, "took %.1fs" % waited

        # and right after the timeout the server is still serving
        text, err = c.text("odoo_count", dict(COUNT, instance="good"))
        assert not err and '"count": 1' in text, text


def test_call_stalled_after_login_times_out_with_the_write_note(tmp_path, make_odoo):
    """The reported shape: the instance answered before, then one call got nothing."""
    _, url = make_odoo(stall=("write", "search_read"))
    env = home_with(tmp_path, {"stage": odoo(url, db="acme", timeout=TIMEOUT)})
    with Client(env_extra=env) as c:
        c.handshake()
        text, err = c.text("odoo_count", COUNT)          # login + a call that works
        assert not err and '"count": 1' in text, text

        started = time.monotonic()
        text, err = c.text("odoo_search", dict(COUNT, fields=["name"]))
        assert err and "no answer in %ds" % TIMEOUT in text, text
        assert "may or may not" not in text
        assert time.monotonic() - started < TIMEOUT + 5

        text, err = c.text("odoo_write", dict(COUNT, ids=[7], values={"name": "X"}))
        assert err and "may or may not have been applied" in text, text

        text, err = c.text("odoo_count", COUNT)
        assert not err and '"count": 1' in text, text


def test_three_calls_sent_together_all_answer(tmp_path, make_odoo):
    _, url = make_odoo()
    env = home_with(tmp_path, {"stage": odoo(url, db="acme", timeout=TIMEOUT)})
    with Client(env_extra=env) as c:
        c.handshake()
        ids = {send(c, "odoo_search", {"model": m, "fields": ["name"]})
               for m in ("hr.employee", "res.users", "hr.job")}
        answers = [read_answer(c) for _ in ids]
        assert {a[0] for a in answers} == ids
        for _, text, err in answers:
            assert not err and text.startswith("[acme/stage · acme · full]"), text


def test_hard_deadline_answers_once_and_drops_the_late_result(tmp_path, make_odoo):
    handler, url = make_odoo(stall=("search_read",))
    env = home_with(tmp_path, {"stage": odoo(url, db="acme", timeout=30)})
    env["ODOO_MCP_CALL_DEADLINE"] = "2"
    with Client(env_extra=env) as c:
        c.handshake()
        text, err = c.text("odoo_count", COUNT)
        assert not err, text

        started = time.monotonic()
        stuck = send(c, "odoo_search", dict(COUNT, fields=["name"]))
        rid, text, err = read_answer(c)
        assert rid == stuck and err
        assert "did not finish in 2s" in text and "Other calls are not affected" in text, text
        assert time.monotonic() - started < 6

        handler.release.set()        # the stuck call now fails late; that must stay silent
        time.sleep(1.0)
        text, err = c.text("odoo_count", COUNT)
        assert not err and '"count": 1' in text, "exactly one answer per request: %s" % text


def test_calls_in_flight_still_answer_when_stdin_closes(tmp_path, make_odoo):
    _, url = make_odoo()
    env = home_with(tmp_path, {"stage": odoo(url, db="acme", timeout=TIMEOUT)})
    with Client(env_extra=env) as c:
        c.handshake()
        rid = send(c, "odoo_count", COUNT)
        c.proc.stdin.close()
        got, text, err = read_answer(c)
        assert got == rid and not err and '"count": 1' in text, text
