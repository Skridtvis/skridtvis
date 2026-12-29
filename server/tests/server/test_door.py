"""The whole arrangement on one machine: two real servers on one bucket, the door before them, and one of them killed in mid-build."""
import hashlib
import json
import os
import shutil
import signal
import socket
import subprocess
import threading
import time
from types import SimpleNamespace

import pytest

from conftest import ROOT, draft_id, recorded
from fake_bucket import FakeBucket
from test_elsewhere import BRICK, WORD, ask

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="the door needs Node")
AUTH = {"authorization": f"Bearer {WORD}"}


@pytest.fixture
def both(start):
    bucket = FakeBucket()
    word = hashlib.sha256(WORD.encode()).hexdigest()
    common = {"MCP_STORE": "gcs:models", "STORAGE_EMULATOR_HOST": bucket.address, "MCP_PASSWORD_SHA256": word, "MCP_WAIT_ELSEWHERE_SECONDS": 0.03}
    linux = start(MCP_WORKERS=1, MCP_STOP_USD=0, MCP_STOP_DAY_USD=0, **common)
    # Google books by itself every MCP_KEEP_UP_SECONDS. Far off here: a spend file then only comes from a call that a server took
    google = start(MCP_WORKERS=2, MCP_STOP_USD=120, MCP_STOP_DAY_USD=12, MCP_KEEP_UP_SECONDS=3600, **common)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    at = lambda x: f"http://127.0.0.1:{x.port}"  # noqa: E731
    door = subprocess.Popen(["node", "local.js"], cwd=ROOT / "door", env={**os.environ, "PORT": str(port), "LINUX": json.dumps([at(linux)]),
                            "GOOGLE": at(google), "PASSWORD_SHA256": word, "LOOK_EVERY_MS": "500"})
    while True:
        try:
            socket.create_connection(("127.0.0.1", port), 1).close()
            break
        except OSError:
            time.sleep(0.05)
    yield SimpleNamespace(url=f"http://127.0.0.1:{port}/mcp", linux=linux, google=google, bucket=bucket)
    door.kill()
    door.wait()
    bucket.close()


def test_a_build_goes_on_when_linux_is_switched_off(both):
    ops = recorded("crab")
    third = len(ops) // 3
    _, h, text = ask(both, "build", {"ops": ops[:third]}, **AUTH)
    assert h["x-served-by"] == "linux"
    draft = draft_id(text)
    assert "spend/" not in "".join(both.bucket.things)           # Linux took a call and counts no money
    got = {}
    t = threading.Thread(target=lambda: got.update(zip("shx", ask(both, "build", {"draft": draft, "ops": ops[third:2 * third]}, **AUTH))))
    t.start()
    time.sleep(0.15)
    os.kill(both.linux.proc.pid, signal.SIGKILL)
    t.join()
    _, h, text = ask(both, "build", {"draft": draft}, **AUTH)    # what the answer says to do
    assert h["x-served-by"] == "google"
    steps = int(text.split(" step")[0].split()[-1])
    if "not certain" in got["x"]:
        assert steps in (third, 2 * third)                       # all of the call or nothing of it, never twice
    else:
        assert steps == 2 * third
    _, h, text = ask(both, "build", {"draft": draft, "ops": ops[steps:]}, **AUTH)
    assert h["x-served-by"] == "google" and f"from {len(ops)} steps" in text
    assert any(n.startswith("spend/") for n in both.bucket.things)   # Google took calls and counts


def test_more_than_linux_can_take_goes_to_google(both):
    rows = [{**BRICK, "name": f"b{i}", "at": [4 * (i % 14), 2 * (i // 14), 0]} for i in range(200)]
    by, bad = [], []

    def one():
        _, h, text = ask(both, "build", {"ops": rows}, **AUTH)
        draft = draft_id(text)
        for _ in range(5):
            _, h, text = ask(both, "check_model", {"draft": draft}, **AUTH)
            by.append(h["x-served-by"])
            if '"isError":true' in text.replace(" ", ""):
                bad.append(text)
    many = [threading.Thread(target=one) for _ in range(6)]
    for t in many:
        t.start()
    for t in many:
        t.join()
    assert not bad and {"linux", "google"} <= set(by)
