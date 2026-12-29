"""The whole server from outside: its own process, HTTP on localhost, the official MCP client."""
import asyncio
import base64
import io
import json
import math
import os
import re
import subprocess
import sys
import time

import psutil
import pytest
from PIL import Image

from conftest import draft_id, recorded, unpack

PUT = {"op": "put", "part": "3001", "colour": "red", "at": [0, 0, 0], "name": "core"}
TOP = {"op": "stack", "part": "3001", "colour": "blue", "on": "core", "name": "top"}
TOOLS = ["about", "find_parts", "build", "check_model", "picture"]
DOUBTFUL = "1 71 10 -8 10 1 0 0 0 1 0 0 0 1 2555.dat\n1 71 10 -14 2 1 0 0 0 0 -1 0 1 0 4599b.dat\n"
WARNING = "Strength and tipping are not checked"


def workers(server):
    return {p.pid for p in psutil.Process(server.proc.pid).children() if "server.worker" in " ".join(p.cmdline())}


def in_calls(ops, calls=20):
    cut = [round(len(ops) * k / calls) for k in range(calls + 1)]
    return [ops[a:b] for a, b in zip(cut, cut[1:])]


# ------------------------------------------------------------------ the door
def test_tools_and_their_annotations(server):
    async def go(mode):
        from mcp import Client
        async with Client(server.url, mode=mode) as c:
            return (await c.list_tools()).tools
    for mode in ("legacy", "auto", "2026-07-28"):
        tools = asyncio.run(go(mode))
        assert [t.name for t in tools] == TOOLS
        for t in tools:
            a = t.annotations
            assert t.title and t.description and a.read_only_hint is (t.name != "build") and a.open_world_hint is False
            assert a.destructive_hint is (t.name == "build")
            assert t.input_schema["additionalProperties"] is False


@pytest.mark.parametrize("version", ["2025-03-26", "2025-06-18", "2025-11-25"])
def test_one_plain_request_is_enough(server, version):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "about", "arguments": {}}}
    status, text = server.raw(json.dumps(body).encode(), {"mcp-protocol-version": version})
    assert status == 200 and json.loads(text)["result"]["content"][0]["type"] == "text"


def test_no_open_streams(server):
    assert server.raw(None, method="GET")[0] == 405
    assert server.raw(None, method="DELETE")[0] == 405


@pytest.mark.parametrize("body", [b"", b"{", b"[]", b"null", b'{"jsonrpc":"2.0"}', b"\xff\xfe", b"[" * 100_000,
                                  b'{"jsonrpc":"2.0","id":1,"method":"nope"}'])
def test_broken_requests(server, body):
    status, text = server.raw(body)
    assert status in (200, 400, 404) and "Traceback" not in text
    assert server.call("about")[1] is False


def test_too_large_a_request(server):
    import http.client
    c = http.client.HTTPConnection("127.0.0.1", server.port, timeout=10)
    c.putrequest("POST", "/mcp")
    for k, v in {"content-type": "application/json", "content-length": "4000000"}.items():
        c.putheader(k, v)
    c.endheaders()
    assert c.getresponse().status == 413
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "check_model", "arguments": {"model": "0 " + "x" * 2_000_000}}}
    status, text = server.raw(json.dumps(body).encode(), {"mcp-protocol-version": "2025-11-25"})
    assert status == 200 and "too long" in text


def test_a_strange_host_is_sent_away(server):
    assert server.raw(b"{}", {"host": "evil.example"})[0] == 421


# ------------------------------------------------------------------ the tools
def test_about_and_its_examples(server):
    text, bad, _ = server.call("about")
    assert not bad and WARNING in text and len(text) < 14_000
    examples = [json.loads(m) for m in re.findall(r"^\{.*\}$", text, re.M)]
    assert {e["op"] for e in examples} >= {"put", "stack", "turn", "pose", "attach", "attach_pair", "standoff", "reach", "chain", "remove"}
    text, bad, _ = server.call("build", ops=examples)
    assert not bad and "Refused" not in text and "Placed away" not in text and "Check: passed" in text, text


def listing(server):
    """Everything a client is told before it calls a tool: the introduction, and each tool's texts, by where they stand."""
    def ask(method, params):
        body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        return json.loads(server.raw(json.dumps(body).encode())[1])["result"]
    hello = ask("initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}})
    out = {"introduction": hello["instructions"], "server title": hello["serverInfo"]["title"]}

    def walk(at, x):
        for k, v in x.items() if isinstance(x, dict) else enumerate(x) if isinstance(x, list) else ():
            if k in ("description", "title") and isinstance(v, str):
                out[f"{at} {k}"] = v
            walk(f"{at} {k}", v)
    for t in ask("tools/list", {})["tools"]:
        walk(t["name"], t)
    return out


def test_the_listing_describes_and_does_not_instruct(server):
    """The directory's rule: describe what the tool does, and don't tell the assistant how to behave."""
    texts = listing(server)
    assert {"build description", "check_model inputSchema properties brought description"} <= set(texts) and len(texts) > 25
    telling = re.compile(r"\b(you|your|never|always|must|should|do not|don't|please|only where)\b|\b(send|split|ask|use|try|call the)\b", re.I)
    assert {k: v for k, v in texts.items() if telling.search(v)} == {}
    assert all("LEGO" not in re.sub("LEGO® parts", "", v) for v in texts.values())
    assert "One call takes up to 200 steps." in texts["introduction"] and "LEGO® parts" in texts["introduction"]
    assert "Takes up to 200 steps in one call." in texts["build description"] and "LEGO® parts" in texts["find_parts description"]


def test_the_listing_names_the_limit_that_is_set(start):
    texts = listing(start(MCP_OPS_PER_CALL=50))
    assert "One call takes up to 50 steps." in texts["introduction"] and "Takes up to 50 steps in one call." in texts["build description"]


def test_the_advice_stands_in_about(server):
    """How to group the steps, and that "brought" is not for a model of one's own, is said here and not in the listing."""
    text, bad, _ = server.call("about")
    assert not bad and "together in one `build` call" in text and "Split only where the next step depends on an answer" in text
    assert "Never for a model you built." in text


def test_find_parts(server):
    text, bad, _ = server.call("find_parts", query="brick 2 x 4")
    assert not bad and "3001 |" in text and "4 x 2 studs" in text
    assert "3001 |" in server.call("find_parts", query="3001")[0]
    assert "3001 |" in server.call("find_parts", query="3001.dat")[0]
    assert server.call("find_parts", query="")[1] and server.call("find_parts", query="x" * 5000)[1]


def test_build_go_on_undo(server):
    text, bad, _ = server.call("build", ops=[PUT])
    d = draft_id(text)
    assert not bad and "1 part" in text and WARNING in text and "3001.dat" not in text and "check_model" in text
    text, bad, _ = server.call("build", draft=d, text=True)      # the model text only when asked for
    assert not bad and "1 4 " in text and "3001.dat" in text
    text, _, _ = server.call("build", draft=d, ops=[TOP, {"op": "put", "part": "nope", "at": [0, 0, 9]}])
    assert "2 parts" in text and "Refused" in text and "nope" in text and "op 1 " in text and "Check: passed" in text
    text, _, _ = server.call("build", draft=d, undo=1)
    assert "1 part" in text and "Taken back: 1" in text
    assert server.call("build", draft=d)[1] is False      # only a look


def test_an_overlap_made_on_the_grid_is_reported(server):
    text, bad, _ = server.call("build", ops=[PUT, {"op": "put", "part": "3001", "colour": "blue", "at": [1, 0, 1], "name": "wrong"}])
    assert not bad and "Check: not passed" in text and "overlaps" in text and "wrong" in text and "core" in text


def test_parts_that_are_not_joined_are_reported(server):
    text, _, _ = server.call("build", ops=[PUT, {"op": "put", "part": "3001", "at": [10, 0, 0], "name": "far"}])
    assert "Check: not passed" in text and "not joined" in text and "far" in text


def test_check_model(server):
    good = "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n1 1 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
    text, bad, _ = server.call("check_model", model=good)
    assert not bad and "Check: passed" in text and WARNING in text
    text, bad, _ = server.call("check_model", model=good + "1 1 0 -30 0 1 0 0 0 1 0 0 0 1 3001.dat\n1 1 0 0 0 1 0 0 0 1 0 0 0 1 zz9.dat\n")
    assert not bad and "Check: not passed" in text and "line 3" in text and "zz9" in text and WARNING in text


SOUND = "1 4 400 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n1 1 400 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
DEEP = "1 4 800 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n1 1 810 -8 0 1 0 0 0 1 0 0 0 1 3001.dat\n"


def test_a_possible_overlap_is_a_warning(server):
    """A tap in a clip, 1 LDU off: the check cannot tell whether that is wrong, and the answer says so."""
    from check import check
    v = check(DOUBTFUL)
    assert v["verdict"] == "doubtful" and v["ok"] is False
    text, bad, _ = server.call("check_model", model=DOUBTFUL)
    assert not bad and "Check: doubtful" in text and "ok: false" in text and "not passed" not in text
    assert "warning" in text and "1 possible overlap" in text and "no sure overlaps" in text and WARNING in text


def test_sure_and_possible_overlaps_are_told_apart(server):
    text, _, _ = server.call("check_model", model=DOUBTFUL + SOUND + DEEP)
    assert "Check: not passed" in text and "1 sure overlap," in text and "1 possible overlap" in text
    sure, possible = text.index("3001.dat at line 5 overlaps"), text.index("2555.dat at line 1 overlaps")
    assert sure < text.index("Warnings") < possible
    text, _, _ = server.call("check_model", model=DEEP)
    assert "Check: not passed" in text and "Warning" not in text and "possible" not in text


def test_notes_of_the_check_are_passed_on():
    from server.tools import _verdict
    v = {"ok": True, "verdict": "passed", "possible_overlaps": 0, "overlaps": 0, "notes": ["32532.dat is read turned."], "parts": 2,
         "reasons": [], "not_checked": WARNING}
    assert "Note: 32532.dat is read turned." in _verdict(v)


def test_a_part_moved_out_of_an_overlap_is_named(server):
    text, bad, _ = server.call("build", ops=[{"op": "put", "part": "11090", "at": [0, 0, 0], "name": "tube"},
                                             {"op": "attach", "part": "87994", "on": "tube", "src": ["bar"], "host_types": ["clip"], "tries": 900, "name": "bar"}])
    assert not bad and "Check: passed" in text and "run into" in text and "bar: bar on tube's clip" in text


def test_model_text_in_portions(server):
    ops = [{"op": "put", "part": "3024", "at": [0, 0, i]} for i in range(200)]
    d, whole = None, []
    for i in range(0, 1000, 200):
        text, bad, _ = server.call("build", ops=[{**o, "at": [0, 0, o["at"][2] + i]} for o in ops], **({"draft": d} if d else {}))
        d = draft_id(text)
        assert not bad and len(text) < 20_000
    assert "text_from" in text            # too long to send whole: the answer says how to get it
    at = 1
    while at:
        text, bad, _ = server.call("check_model", draft=d, text_from=at)
        assert not bad and len(text) < 150_000
        whole += [l for l in text.splitlines() if l.startswith("1 ") and l.endswith(".dat")]
        m = re.search(r"text_from (\d+)", text)
        at = int(m.group(1)) if m else None
    assert len(whole) == 1000 == len(set(whole))


def test_picture(server):
    d = draft_id(server.call("build", ops=[PUT, TOP])[0])
    text, bad, images = server.call("picture", draft=d, view="front", size=400)
    assert not bad and len(images) == 1 and len(images[0].data) < 130_000
    assert Image.open(io.BytesIO(base64.b64decode(images[0].data))).size == (400, 400)
    assert server.call("picture", model="1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat")[2]


@pytest.mark.parametrize("tool, args", [
    ("build", {}), ("build", {"ops": []}), ("build", {"ops": "x"}), ("build", {"ops": 5}), ("build", {"ops": [1] * 201}),
    ("build", {"undo": 1}), ("build", {"draft": "../../etc/passwd", "ops": [PUT]}), ("build", {"draft": 5}),
    ("build", {"draft": "d_" + "0" * 32, "ops": [PUT]}), ("build", {"ops": [PUT], "undo": -1}),
    ("build", {"ops": [PUT], "file": "x"}), ("check_model", {}), ("check_model", {"model": 7}),
    ("check_model", {"model": "1 4 0", "draft": "x"}), ("check_model", {"draft": "d_" + "0" * 32}),
    ("picture", {}), ("picture", {"model": ""}), ("picture", {"model": "x", "view": "sideways"}),
    ("picture", {"model": "0\n"}), ("picture", {"model": "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat", "size": 100000}),
    ("find_parts", {}), ("find_parts", {"query": 3}),
])
def test_bad_input_gets_a_sentence(server, tool, args):
    text, bad, _ = server.call(tool, **args)
    assert bad and 10 < len(text) < 600 and "Traceback" not in text and "/Users" not in text and "went wrong" not in text, text


@pytest.mark.parametrize("op", [
    None, [], "put", {"op": "eval", "code": "1"}, {"op": "put"}, {"op": "put", "part": "../../x", "at": [0, 0, 0]},
    {"op": "put", "part": "3001", "at": [1e300, 0, 0]}, {"op": "put", "part": "3001", "at": [0, 0, 0], "name": "a\nb"},
    {"op": "put", "part": "3001", "at": [0, 0, 0], "colour": "\x00"}, {"op": {"a": {}}},
])
def test_a_bad_op_is_refused_and_the_rest_goes_on(server, op):
    text, bad, _ = server.call("build", ops=[op, PUT])
    assert not bad and "1 part" in text and "Traceback" not in text
    assert len(workers(server)) == 2


def test_half_characters(server):
    for where in ('{"ops":[{"op":"put","part":"3001","at":[0,0,0],"name":"\\ud800"}]}', '{"draft":"\\ud800"}'):
        body = '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"build","arguments":%s}}' % where
        status, text = server.raw(body.encode(), {"mcp-protocol-version": "2025-11-25"})
        assert status in (200, 400) and "Traceback" not in text
    assert not server.call("build", ops=[PUT])[1]


def test_unknown_tool(server):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "rm", "arguments": {}}}
    status, text = server.raw(json.dumps(body).encode(), {"mcp-protocol-version": "2025-11-25"})
    assert "error" in json.loads(text)


# ------------------------------------------------------------------ whole builds
@pytest.mark.parametrize("name", ["rooster", "crab"])
def test_recorded_build_in_20_calls(server, name):
    """Built through the door in 20 calls: the same model as hands.Draft in one go."""
    import hands
    whole = hands.Draft(hands.Limits(ops_per_call=1000, seconds=900))
    whole.run(recorded(name))

    async def go():
        from mcp import Client
        async with Client(server.url, read_timeout_seconds=240) as c:
            d = None
            for ops in in_calls(recorded(name)):
                text, bad, _ = unpack(await c.call_tool("build", {"ops": ops, **({"draft": d} if d else {})}))
                assert not bad, text
                d = draft_id(text)
            assert "Check: passed" in text
            checked = unpack(await c.call_tool("check_model", {"draft": d, "text_from": 1}))[0]
            assert [l for l in checked.splitlines() if l.startswith("1 ")] == whole.ldr().splitlines()
            undone = unpack(await c.call_tool("build", {"draft": d, "undo": 5}))[0]
            assert f"{whole.parts - 5} parts" in undone
            assert unpack(await c.call_tool("picture", {"draft": d}))[2]
    asyncio.run(go())


def test_two_drafts_at_once(server):
    async def one(name):
        from mcp import Client
        d = None
        async with Client(server.url, read_timeout_seconds=240) as c:
            for ops in in_calls(recorded(name), 8):
                text, bad, _ = unpack(await c.call_tool("build", {"ops": ops, **({"draft": d} if d else {})}))
                assert not bad, text
                d = draft_id(text)
        return d, text

    async def both():
        return await asyncio.gather(one("crab"), one("rooster"))
    (a, ta), (b, tb) = asyncio.run(both())
    assert a != b and "41 parts" in ta and "171 parts" in tb and "Check: passed" in ta and "Check: passed" in tb


def test_two_calls_on_one_draft(server):
    d = draft_id(server.call("build", ops=[PUT])[0])

    async def both():
        return await asyncio.gather(*(server.acall("build", {"draft": d, "ops": [
            {"op": "put", "part": "3001", "at": [0, 0, 3 * k + 3]}]}) for k in range(2)))
    answers = asyncio.run(both())
    kept = sum(not bad for _, bad, _ in answers)
    assert kept >= 1 and all("same time" in t for t, bad, _ in answers if bad)
    assert f"{1 + kept} parts" in server.call("build", draft=d)[0]


# ------------------------------------------------------------------ when things go wrong
def heap(n):
    return "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n" * n


def slow(n):
    """Pairs of large baseplates in each other, every pair turned a little differently: each takes the check about a second."""
    out = []
    for k in range(n):
        a, x, z = 0.1 + k * 1e-4, 2000 * (k % 50), 2000 * (k // 50)
        c, s = math.cos(a), math.sin(a)
        out.append(f"1 2 {x} 0 {z} 1 0 0 0 1 0 0 0 1 3811.dat\n1 4 {x + 10} 5 {z} {c:.6f} 0 {s:.6f} 0 1 0 {-s:.6f} 0 {c:.6f} 3811.dat\n")
    return "".join(out)


def large(n):
    """The largest baseplates side by side, 2,304 studs each: 1,700 of them take about 900 MB, the most the check lets in."""
    return "".join(f"1 2 {960 * (k % 50)} 0 {960 * (k // 50)} 1 0 0 0 1 0 0 0 1 4186.dat\n" for k in range(n))


def test_a_heap_ends_by_itself(start):
    s = start(MCP_WORKERS=1, MCP_CALL_SECONDS=20)
    before = workers(s)
    text, bad, _ = s.call("check_model", model=heap(3000))
    assert not bad and "Check: not passed" in text and "stopped" in text and workers(s) == before


def test_a_runaway_call_is_stopped(start):
    s = start(MCP_WORKERS=1, MCP_CALL_SECONDS=3, MCP_WORKER_MB=6000)
    before = workers(s)
    t0 = time.monotonic()
    text, bad, _ = s.call("check_model", model=slow(200))
    assert bad and "stopped" in text and time.monotonic() - t0 < 12
    text, bad, _ = s.call("build", ops=[PUT])
    assert not bad and not workers(s) & before
    assert [m["outcome"] for m in s.metered() if m["tool"] == "check_model"] == ["out_of_time"]
    assert next(m for m in s.metered() if m["tool"] == "check_model")["cpu"] > 1


def test_a_memory_hog_is_stopped(start):
    s = start(MCP_WORKERS=1, MCP_WORKER_MB=600)
    text, bad, _ = s.call("check_model", model=large(1700))
    assert bad and "memory" in text
    assert not s.call("build", ops=[PUT])[1]


def test_a_killed_worker(start):
    s = start(MCP_WORKERS=2, MCP_WORKER_MB=6000)
    d = draft_id(s.call("build", ops=[PUT])[0])

    async def go():
        call = asyncio.create_task(s.acall("check_model", {"model": slow(200)}))
        busy = None
        while not busy:
            await asyncio.sleep(0.2)
            busy = [p for p in map(psutil.Process, workers(s)) if p.cpu_percent(0.3) > 50]
        busy[0].kill()
        return await call
    text, bad, _ = asyncio.run(go())
    assert bad and "broke off" in text
    text, bad, _ = s.call("build", draft=d, ops=[TOP])
    assert not bad and "2 parts" in text          # the draft is as it was
    for _ in range(100):
        if s.health()["workers_ready"] == 2:
            break
        time.sleep(0.2)
    assert len(workers(s)) == 2


def test_a_worker_s_start_survives_a_pause_without_requests(start):
    """Google gives a container no processor time between requests, but its clock goes on. Here all its processes are stopped in the
    middle of a worker's start for longer than a start may take."""
    s = start(MCP_WORKERS=1, MCP_START_SECONDS=3)
    old = workers(s)
    psutil.Process(*old).kill()
    while not (new := workers(s) - old):
        time.sleep(0.005)
    psutil.Process(s.proc.pid).suspend()
    frozen = [psutil.Process(s.proc.pid), *psutil.Process(s.proc.pid).children(recursive=True)]
    try:
        [p.suspend() for p in frozen]
        time.sleep(4)
    finally:
        [p.resume() for p in frozen[::-1]]
    for _ in range(600):
        if any(m["tool"] == "worker_start" for m in s.metered()[1:]) or "did not start" in s.text():
            break
        time.sleep(0.1)
    assert "did not start" not in s.text() and workers(s) == new
    assert not s.call("build", ops=[PUT])[1]


def test_a_caller_that_hangs_up_is_still_metered(start):
    import http.client
    s = start(MCP_WORKERS=1, MCP_CALL_SECONDS=4, MCP_WORKER_MB=6000)
    c = http.client.HTTPConnection("127.0.0.1", s.port, timeout=10)
    c.request("POST", "/mcp", json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
        "name": "check_model", "arguments": {"model": slow(200)}}}),
        {"content-type": "application/json", "accept": "application/json, text/event-stream", "mcp-protocol-version": "2025-11-25"})
    time.sleep(1)
    c.close()
    for _ in range(100):
        rows = [m for m in s.metered() if m["tool"] == "check_model"]
        if rows:
            break
        time.sleep(0.1)
    assert rows and rows[0]["cpu"] > 1
    assert not s.call("build", ops=[PUT])[1]


def test_busy(start):
    s = start(MCP_WORKERS=1, MCP_WAITING=1, MCP_WAIT_SECONDS=2, MCP_CALL_SECONDS=6, MCP_WORKER_MB=6000)

    async def go():
        return await asyncio.gather(*(s.acall("check_model", {"model": slow(200)}) for _ in range(4)))
    answers = asyncio.run(go())
    assert all(bad for _, bad, _ in answers) and sum("busy" in t.lower() for t, _, _ in answers) == 3
    assert not s.call("about")[1]


def test_without_the_parts_library_only_pictures_are_missing(start):
    s = start(MCP_WORKERS=1, LDRAW_DIR="/nowhere")
    text, bad, _ = s.call("picture", model=heap(1))
    assert bad and "cannot draw" in text and "/nowhere" not in text
    assert not s.call("build", ops=[PUT])[1]


def test_drafts_outlive_the_server(start, tmp_path):
    s = start(MCP_WORKERS=1, MCP_STORE=f"folder:{tmp_path}/kept")
    d = draft_id(s.call("build", ops=[PUT])[0])
    t = start(MCP_WORKERS=1, MCP_STORE=f"folder:{tmp_path}/kept")
    assert "2 parts" in t.call("build", draft=d, ops=[TOP])[0]


def test_every_call_is_metered(server):
    before = len(server.metered())
    server.call("build", ops=[PUT])
    server.call("build")
    new = server.metered()[before:]
    assert [m["tool"] for m in new] == ["build", "build"] and [m["outcome"] for m in new] == ["ok", "refused"]
    assert new[0]["cpu"] > 0 and new[0]["wall"] > 0 and "d_" not in json.dumps(new)


# ------------------------------------------------------------------ odd callers
I = "1 0 0 0 1 0 0 0 1"


def test_many_large_baseplates(server):
    """2.3 million studs: 1,000 took 9 s and 1.3 GB."""
    before = workers(server)
    t0 = time.monotonic()
    text, bad, _ = server.call("check_model", model=large(1000))
    assert not bad and "Check: not passed" in text and time.monotonic() - t0 < 8 and workers(server) == before
    text, bad, _ = server.call("check_model", model=large(2500))
    assert not bad and "connection points" in text


def test_parts_that_touch_without_a_known_joint_are_doubtful(server):
    text, bad, _ = server.call("check_model", model=f"1 4 0 0 0 {I} 30293.dat\n1 4 0 64 0 {I} 30294.dat\n")
    assert not bad and "Check: doubtful" in text and "no joint known" in text and "may still hold" in text
    assert "possible overlap" not in text and "0 " not in text.splitlines()[0]
    text, _, _ = server.call("check_model", model=f"1 4 0 0 0 {I} 3403.dat\n1 4 0 0 0 {I} 3404.dat\n")
    assert "Check: passed" in text                     # a turntable


def test_about_says_the_gaps_and_the_sources(server):
    text = server.call("about")[0]
    assert "no joint known" in text.lower() and "may still hold" in text
    assert "LDraw" in text and "CC BY 4.0" in text and "BrickWright" in text and "MIT" in text
    assert "left host" in text and "sooner" in text and "whoever has the id" in text    # attach_pair's list; how long a draft lives


def test_the_folder_for_the_container_is_whole(tmp_path):
    """What context.sh lays out starts by itself, with the kit in it and nothing else of the repository."""
    from conftest import ROOT
    from kit_path import KIT
    to = tmp_path / "context"
    subprocess.run(["bash", str(ROOT / "context.sh"), str(to)], check=True, capture_output=True, env={**os.environ, "KIT_DIR": str(KIT)})
    env = {k: v for k, v in os.environ.items() if k != "KIT_DIR"}
    code = "import kit_path; from server import jobs; jobs.warm_up(); from pictures.draw import renderer; renderer(); print(kit_path.KIT)"
    out = subprocess.run([sys.executable, "-c", code], cwd=to, env=env, capture_output=True, text=True)
    assert out.stdout.strip() == str((to / "kit").resolve()), out.stderr
    assert (to / "NOTICE").exists() and not list(to.rglob("tests"))
    again = subprocess.run(["bash", str(ROOT / "context.sh"), str(to)], capture_output=True, text=True)
    assert again.returncode and "not empty" in again.stdout


def test_notice_names_every_source():
    from conftest import ROOT
    text = (ROOT / "NOTICE").read_text()
    for word in ("LDraw.org Parts Library", "https://creativecommons.org/licenses/by/4.0/", "BrickWright Authors", "Peter Kulits",
                 "Permission is hereby granted", "Apache License 2.0", "Rebrickable"):
        assert word in text
    ignored = (ROOT / ".dockerignore").read_text().split()
    assert "NOTICE" not in ignored and "PACKAGES.md" not in ignored


@pytest.mark.parametrize("query, first", [
    ("brick 2 x 4", "3001"), ("Brick 2x4", "3001"), ("bricks 2 x 4", "3001"), ("tile round 1 x 1", "98138"), ("3001", "3001"), ("part 87087", "87087")])
def test_search_gives_the_plain_part_first(server, query, first):
    text, bad, _ = server.call("find_parts", query=query)
    assert not bad and text.splitlines()[1].startswith(first + " |"), text[:400]


@pytest.mark.parametrize("query, has", [("plate 1x2 with bar", "Bar"), ("bar handle plate 1 x 2", "2540 |"), ("plate handle", "2540 |")])
def test_search_finds_something_close(server, query, has):
    text, bad, _ = server.call("find_parts", query=query)
    assert not bad and has in text, text[:600]


def test_health_tells_a_starting_server_from_a_ready_one(server):
    from starlette.testclient import TestClient

    from server.app import make_app
    from server.settings import Settings
    assert server.health()["ok"] is True

    class NoWorkers:
        ready = 0

        async def start(self): ...
        async def stop(self): ...
    with TestClient(make_app(Settings(store="folder:" + str(server.folder / "none")), pool=NoWorkers()), base_url="http://localhost") as c:
        r = c.get("/health")
        assert r.status_code == 503 and r.json()["ok"] is False and r.json()["workers_ready"] == 0


def test_slow_senders_are_cut_off(start):
    import socket
    s = start(MCP_WORKERS=1, MCP_RECEIVE_SECONDS=2)
    head = b"POST /mcp HTTP/1.1\r\nhost: localhost\r\ncontent-type: application/json\r\naccept: application/json, text/event-stream\r\n"
    halves = [b"", b"POST /mcp HT", head, head + b"content-length: 500\r\n\r\n", head + b'content-length: 500\r\n\r\n{"jsonrpc"']
    socks = []
    for h in halves * 4:
        c = socket.create_connection(("127.0.0.1", s.port))
        c.sendall(h)
        socks.append(c)
    t0 = time.monotonic()
    dripping = socks[-1]
    while time.monotonic() - t0 < 5:                   # one that sends a byte now and then is cut off all the same
        try:
            dripping.sendall(b" ")
        except OSError:
            break
        time.sleep(0.3)
    assert time.monotonic() - t0 < 4.5
    for c in socks[:-1]:
        c.settimeout(3)
        try:
            while c.recv(1000):                        # an answer may still come; then the line is closed
                pass
        except ConnectionError:
            pass
        c.close()
    assert not s.call("build", ops=[PUT])[1]


def test_a_long_call_is_not_taken_for_a_slow_sender(start):
    s = start(MCP_WORKERS=1, MCP_RECEIVE_SECONDS=1)
    text, bad, _ = s.call("check_model", model=slow(8))
    assert not bad and "Check: not passed" in text and s.metered()[-1]["wall"] > 1.2


def test_a_step_that_searches_too_long(start):
    """A chain of eight links: it used to take the whole minute, and was told to come again."""
    s = start(MCP_WORKERS=1, MCP_OP_SECONDS=2)
    chain = {"op": "chain", "parts": [["11090", "red"], ["63965", "red"]] * 4, "on": "bar", "near": [2, 2, 12]}
    text, bad, _ = s.call("build", ops=[{"op": "put", "part": "87994", "at": [0, 0, 0], "name": "bar"}, chain, {**PUT, "at": [20, 0, 0]}])
    assert not bad and "op 1 (chain) refused" in text and "fewer" in text and "send it again" not in text
    assert "New steps carried out: 2 of 3" in text and s.metered()[-1]["wall"] < 12


def test_a_picture_has_its_own_limits(start):
    s = start(MCP_WORKERS=1, MCP_PICTURE_PARTS=3, MCP_PICTURE_KINDS=2)
    line = "1 4 {} 0 0 " + I + " {}.dat\n"
    text, bad, _ = s.call("picture", model="".join(line.format(100 * k, "3001") for k in range(4)))
    assert bad and "at most 3" in text
    text, bad, _ = s.call("picture", model="".join(line.format(100 * k, p) for k, p in enumerate(["3001", "3003", "3004"])))
    assert bad and "different parts" in text and "in portions" in text


def test_the_time_limits_belong_together():
    """The slowest honest check known has room on a slow processor, and the README names the longest call to whoever puts something in front."""
    from conftest import ROOT
    from server.settings import Settings
    s = Settings()
    assert s.call_seconds >= 1.25 * 10.3 * 4.3          # seconds on a laptop, and how much longer a cloud processor took at most
    store = s.store_seconds + 2
    longest = s.receive_seconds + store + s.wait_seconds + store + s.wait_seconds + s.call_seconds + store
    said = re.search(r"The longest call takes (\d+) s", (ROOT / "README.md").read_text())
    assert int(said[1]) == longest


def test_the_limit_for_different_parts(server):
    """131 different parts, none of them drawn: refused at once, with a way to go on."""
    ids = (line.split(" |")[0] for q in ("brick", "plate", "tile", "slope", "cone", "window", "wheel")
           for line in server.call("find_parts", query=q, limit=50)[0].splitlines()[1:])
    ids = list(dict.fromkeys(ids))[:131]
    assert len(ids) == 131
    text, bad, _ = server.call("picture", model="".join(f"1 4 {100 * k} 0 0 {I} {p}.dat\n" for k, p in enumerate(ids)))
    assert bad and "131 different parts" in text and "at most 130" in text and "in portions" in text
    assert server.metered()[-1]["wall"] < 5


def test_others_go_on_while_pictures_are_drawn(start, tmp_path):
    """Pictures of parts never drawn before, several at once: a build in between does not wait for them."""
    s = start(MCP_WORKERS=2, KIT_CACHE=tmp_path / "cache", MCP_WAIT_SECONDS=600, MCP_CALL_SECONDS=600, MCP_PICTURE_SECONDS=600)   # no end on a slow machine
    plates = ["3811", "385a", "10b", "3857"]
    ok = s.call("build", ops=[PUT])[1] is False

    async def go():
        pictures = [asyncio.create_task(s.acall("picture", {"model": f"1 2 0 0 0 {I} {p}.dat\n"})) for p in plates]
        await asyncio.sleep(0.5)
        waits, begun = [], time.monotonic()
        while not all(p.done() for p in pictures):
            t0 = time.monotonic()
            assert not (await s.acall("build", {"ops": [PUT]}))[1]
            waits.append(time.monotonic() - t0)
        return waits, time.monotonic() - begun, [p.result() for p in pictures]
    waits, drawing, pictures = asyncio.run(go())
    assert ok and not any(bad for _, bad, _ in pictures), pictures
    # whoever had to wait for a picture would wait for a quarter of the whole time, or longer, however slow the machine is
    assert len(waits) > 3 and max(waits) < drawing / 8, (drawing, sorted(waits)[-5:])


def test_checks_of_any_text_leave_a_worker_free(start):
    s = start(MCP_WORKERS=2, MCP_CALL_SECONDS=8, MCP_WORKER_MB=6000)

    async def go():
        checks = [asyncio.create_task(s.acall("check_model", {"model": slow(200)})) for _ in range(2)]
        await asyncio.sleep(1)
        t0 = time.monotonic()
        answer = await s.acall("build", {"ops": [PUT]})
        waited = time.monotonic() - t0
        await asyncio.gather(*checks)
        return answer, waited
    (_, bad, _), waited = asyncio.run(go())
    assert not bad and waited < 3
