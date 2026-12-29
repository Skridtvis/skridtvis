"""The public door (door/door.js with door/limits.js) before a real server: the limits, the three refusals, the money stop."""
import hashlib
import json
import os
import shutil
import socket
import subprocess
import time

import pytest

from conftest import ROOT
from test_elsewhere import BRICK, WORD, ask

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="the door needs node")
SHA = hashlib.sha256(WORD.encode()).hexdigest()
KEY = "a-products-key"
RULES = {"address": {"minute": 6, "day": 9}, "products": {"shop": {"key_sha256": hashlib.sha256(KEY.encode()).hexdigest(), "minute": 2, "day": 5}}}


class Door:
    def __init__(self, server, rules=RULES):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}/mcp"
        self.proc = subprocess.Popen(["node", "local.js"], cwd=ROOT / "door", env={**os.environ, "PORT": str(port), "OPEN": "yes", "SERVER_WORD": WORD,
                                     "GOOGLE": server.url.removesuffix("/mcp"), "LINUX": "[]", "RULES": json.dumps(rules)})
        for _ in range(200):
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", port)) == 0:
                    return
            time.sleep(0.05)
        raise RuntimeError("the door did not open")


@pytest.fixture
def door(start):
    doors = []

    def go(**env):
        doors.append(Door(start(MCP_PASSWORD_SHA256=SHA, **env)))
        return doors[-1]
    yield go
    for d in doors:
        d.proc.kill()


def result(answer):
    return json.loads(answer[2])["result"]


def test_keyless_build_then_the_limits(door):
    d = door(MCP_MODEL_PARTS=3)
    first = result(ask(d, "build", {"ops": [BRICK]}))
    assert not first["isError"] and "Draft: d_" in first["content"][0]["text"]
    big = result(ask(d, "check_model", {"model": "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n" * 4}))
    assert "3" in big["content"][0]["text"] and "limit" in big["content"][0]["text"].lower()
    kinds = [result(ask(d, "about", {})).get("structuredContent", {}).get("refused", "ok") for _ in range(6)]
    assert kinds == ["ok"] * 4 + ["busy"] * 2
    assert "refused" not in str(result(ask(d, "about", {}, x_test_address="192.0.2.7")).get("structuredContent"))      # others go on


def test_a_products_visitor_gets_the_structured_answer(door):
    d = door()
    r = result(ask(d, "check_model", {"model": "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat", "structured": True}, x_hands_key=KEY, x_hands_visitor="visitor-0001"))
    assert r["structuredContent"]["verdict"] == "passed"


def test_the_money_stop_reaches_the_caller(door):
    d = door(MCP_STOP_DAY_USD=0.0001)
    answers = [result(ask(d, "find_parts", {"query": "brick"}, x_test_address=f"192.0.2.{i}")) for i in range(6)]
    last = answers[-1]
    assert last["isError"] and last["structuredContent"]["refused"] == "total" and "money for today" in last["content"][0]["text"]
    assert last["structuredContent"]["opens_at"] > time.strftime("%Y-%m-%dT%H:%M", time.gmtime())
