"""The gate: every request has a limit, and turning one away costs little memory and time."""
import asyncio
import http.client
import json
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import psutil

from server.meter import Call, FileMeter, read_totals
from server.settings import Settings
from server.traffic import Gate

HEAD = {"content-type": "application/json", "accept": "application/json, text/event-stream", "mcp-protocol-version": "2025-11-25"}


def body(tool="about", **args):
    return json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}}).encode()


def post(server, data):
    """(status, text) of one request on a line of its own."""
    c = http.client.HTTPConnection("127.0.0.1", server.port, timeout=30)
    try:
        c.request("POST", "/mcp", data, HEAD)
        r = c.getresponse()
        return r.status, r.read().decode()
    except OSError:
        return 0, ""                       # refused and closed before we had sent it all
    finally:
        c.close()


def test_every_kind_of_request_falls_under_the_limit():
    now, through, said = [0.0], [], []

    async def app(scope, receive, send):
        through.append(scope["path"])

    async def receive():
        return {"type": "http.request", "body": b"{}"}

    async def send(m):
        if "status" in m:
            said.append(m["status"])
    gate = Gate(app, replace(Settings(), requests_per_second=10), clock=lambda: now[0])

    async def go(n):
        for k in range(n):
            method, path = [("POST", "/mcp"), ("GET", "/mcp"), ("GET", "/wrong"), ("DELETE", "/mcp"), ("PUT", "/health")][k % 5]
            await gate({"type": "http", "method": method, "path": path, "headers": []}, receive, send)
    asyncio.run(go(100))
    assert len(through) == 20 and said == [429] * 80   # twice the limit in one burst
    now[0] += 1
    asyncio.run(go(100))
    assert len(through) == 30
    assert gate.inside == gate.large == 0
    for _ in range(50):                                # the health check is never refused, and takes nothing away
        asyncio.run(gate({"type": "http", "method": "GET", "path": "/health", "headers": []}, receive, send))
    assert len(through) == 80


def test_large_requests_at_once_do_not_fill_the_memory(start):
    """Forty of 2.4 MB, each a list of empty lists, took the server to 2.7 GB."""
    s = start(MCP_WORKERS=1)
    main, peak, going = psutil.Process(s.proc.pid), [0], [True]

    def watch():
        while going[0]:
            peak[0] = max(peak[0], main.memory_info().rss >> 20)
            time.sleep(0.02)
    lists = body("build", ops=[{"op": "put", "x": [[]] * 600_000}])
    text = body("check_model", model="0 " + "x" * 1_900_000)
    with ThreadPoolExecutor(42) as pool:
        w = pool.submit(watch)
        try:
            first = list(pool.map(lambda _: post(s, lists)[0], range(40)))
            then = list(pool.map(lambda _: post(s, text)[0], range(40)))
        finally:
            going[0] = False
        w.result()
    assert set(first) <= {400, 503, 0} and 400 in first and set(then) <= {200, 503, 0} and 200 in then
    assert peak[0] < 500, peak
    assert not s.call("build", ops=[{"op": "put", "part": "3001", "at": [0, 0, 0]}])[1]


def half_sent(server):
    """Sends half a request and waits: seconds until the server ends it."""
    c = socket.create_connection(("127.0.0.1", server.port))
    c.settimeout(30)
    t0 = time.monotonic()
    c.sendall(b"POST /mcp HTTP/1.1\r\nhost: localhost:8080\r\ncontent-type: application/json\r\ncontent-length: 500\r\n\r\n{")
    try:
        while c.recv(1000):
            pass
    except ConnectionError:
        pass
    c.close()
    return time.monotonic() - t0


def test_half_a_request_is_not_waited_for_long(start, tmp_path):
    s = start(MCP_WORKERS=1, MCP_RECEIVE_SMALL_SECONDS=4, MCP_STOP_USD=0.05, MCP_STORE=f"folder:{tmp_path}/one", MCP_BOOK_USD=0.001)
    assert 3 < half_sent(s) < 6
    while "used up" not in post(s, body())[1]:
        from server.shelf import FolderShelf
        shelf = FolderShelf(f"{tmp_path}/one/spend")
        for x in shelf.list():
            shelf.write(x.name, b'{"usd": 1, "told": []}', x.revision)
        time.sleep(0.2)
        assert s.proc.poll() is None and time.time() - s.started < 60
    assert half_sent(s) < 2                              # the money is used up: one second
    assert post(s, body(query="x" * 100_000))[0] in (503, 0)     # and nothing large is read


def test_half_sent_requests_do_not_shut_others_out(start):
    """Sixty hanging at a time, with room for forty: a build goes through all the same, and they are soon gone."""
    s = start(MCP_WORKERS=1)
    half = b"POST /mcp HTTP/1.1\r\nhost: localhost:1\r\ncontent-type: application/json\r\ncontent-length: 500\r\n\r\n{"
    socks = [socket.create_connection(("127.0.0.1", s.port)) for _ in range(60)]
    for c in socks:
        c.sendall(half)
    time.sleep(0.5)
    for _ in range(5):
        status, text = post(s, body("build", ops=[{"op": "put", "part": "3001", "at": [0, 0, 0]}]))
        assert status == 200 and "Draft: d_" in text
    t0 = time.monotonic()
    for c in socks:
        c.settimeout(5)
        assert b" 408 " in c.recv(1000)
        c.close()
    assert time.monotonic() - t0 < 4


def test_half_sent_large_requests_do_not_shut_out_large_models(start):
    """Twelve announce 70,000 bytes and send one: they hold one byte each, not a place each."""
    s = start(MCP_WORKERS=1)
    socks = [socket.create_connection(("127.0.0.1", s.port)) for _ in range(12)]
    for c in socks:
        c.sendall(b"POST /mcp HTTP/1.1\r\nhost: localhost:1\r\ncontent-type: application/json\r\ncontent-length: 70000\r\n\r\n{")
    time.sleep(0.5)
    model = "".join(f"1 4 {100 * (k % 50)} 0 {100 * (k // 50)} 1 0 0 0 1 0 0 0 1 3001.dat\n" for k in range(1800))
    for _ in range(3):
        status, text = post(s, body("check_model", model=model))
        assert status == 200 and "1,800 parts" in text, text[:300]
    for c in socks:
        c.close()


def test_large_requests_share_room_for_the_bytes_that_have_arrived():
    """300,000 bytes in all: two that are there with 120,000 leave no room for a third, and give the room back when they end."""
    said, inside = [], []

    async def go():
        hold = asyncio.Event()

        async def app(scope, receive, send):
            inside.append(1)
            await hold.wait()
        gate = Gate(app, replace(Settings(), large_bytes=300_000))

        async def one(n):
            chunks = [{"type": "http.request", "body": b"x" * 40_000, "more_body": k < n - 1} for k in range(n)]

            async def receive():
                return chunks.pop(0)

            async def send(m):
                if "status" in m:
                    said.append(m["status"])
            await gate({"type": "http", "method": "POST", "path": "/mcp", "headers": [(b"content-length", b"%d" % (n * 40_000))]}, receive, send)
        first = [asyncio.create_task(one(3)) for _ in range(2)]
        await asyncio.sleep(0.05)
        assert len(inside) == 2 and gate.large == 240_000
        await one(3)
        assert said == [503] and gate.large == 240_000
        hold.set()
        await asyncio.gather(*first)
        assert gate.large == gate.inside == 0
        await one(3)
        assert len(inside) == 3
    asyncio.run(go())


def test_an_answer_nobody_fetches_is_given_up(start):
    """Nobody reads, so the answers fill the buffers of the two systems first: on Linux the sender's alone may grow to 4 MB, on a Mac they
    are far smaller. Only then does the server itself hold one. 1,500 answers have some 11 MB, so they cannot all find room."""
    s = start(MCP_WORKERS=1, MCP_RECEIVE_SECONDS=2)
    assert len(s.call("about")[0]) > 7_000
    c = socket.socket()
    c.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    c.connect(("127.0.0.1", s.port))
    data = body()
    one = b"POST /mcp HTTP/1.1\r\nhost: localhost:8080\r\n" + "".join(f"{k}: {v}\r\n" for k, v in HEAD.items()).encode() \
        + b"content-length: %d\r\n\r\n" % len(data) + data
    c.setblocking(False)
    rest = one * 1500
    mine = lambda: [x for x in psutil.Process(s.proc.pid).net_connections("tcp") if x.raddr and x.raddr.port == c.getsockname()[1]]  # noqa: E731
    t0 = time.monotonic()
    while not mine() and time.monotonic() - t0 < 10:      # a loaded machine takes the connection a little later
        time.sleep(0.02)
    assert mine()
    t0 = time.monotonic()
    while mine() and time.monotonic() - t0 < 90:          # far longer than it takes to fill the buffers, on a slow machine too
        try:
            rest = rest[c.send(rest):]
        except BlockingIOError:
            pass
        except OSError:
            break
        time.sleep(0.02)
    assert not mine()
    c.close()


def test_nothing_about_the_caller_is_asked():
    """The address is not a person: no part of the server may look at it."""
    from conftest import ROOT
    for f in (ROOT / "server").glob("*.py"):
        assert "client.host" not in f.read_text() and "forwarded" not in f.read_text().lower(), f


def test_meter_writes_a_line_per_call(tmp_path):
    m = FileMeter(tmp_path / "m.jsonl")
    m.record(Call("build", "ok", cpu=1.5, wall=2.0, waited=0.1, bytes_in=10, bytes_out=20))
    m.record(Call("check_model", "out_of_time", cpu=3.0, wall=3.0))
    assert read_totals(tmp_path / "m.jsonl") == {"calls": 2, "cpu": 4.5, "wall": 5.0}
