import asyncio
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT))
BUILDS = ROOT / "tests" / "hands" / "fixtures"
LDRAW = os.environ.get("LDRAW_DIR") or sys.exit("The tests of the server need LDRAW_DIR, the LDraw parts library")
CACHE = os.environ.get("KIT_CACHE") or os.path.join(tempfile.gettempdir(), "building-mcp", "pictures")


def recorded(name):
    return json.loads((BUILDS / f"{name}.json").read_text())["ops"]


class Running:
    """A real server in its own process, on localhost."""

    def __init__(self, folder, look_every=0.1, **env):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.folder = folder
        self.url = f"http://127.0.0.1:{self.port}/mcp"
        self.log = open(folder / "log.txt", "w+")
        env = {**os.environ, "PORT": str(self.port), "MCP_HOST": "127.0.0.1", "MCP_STORE": f"folder:{folder}/drafts",
               "MCP_METER": f"file:{folder}/meter.jsonl", "LDRAW_DIR": LDRAW, "KIT_CACHE": CACHE,
               "PYTHONDONTWRITEBYTECODE": "1", "MCP_REQUESTS_PER_SECOND": "100000",
               **{k: str(v) for k, v in env.items()}}
        self.started, self.looks = time.time(), 0     # looks: requests after its health that it has answered here
        self.proc = subprocess.Popen([sys.executable, "-m", "server"], cwd=ROOT, env=env, stdout=self.log, stderr=self.log)
        while time.time() < self.started + 120:
            if self.proc.poll() is not None:
                raise RuntimeError(self.text())
            try:
                if self.health()["workers_ready"] == int(env.get("MCP_WORKERS", 2)):
                    break
            except OSError:
                pass
            time.sleep(look_every)
        else:
            raise RuntimeError("the server did not come up: " + self.text())

    def health(self):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=5) as r:
                self.looks += 1
                return json.loads(r.read())
        except urllib.error.HTTPError:          # 503: no worker is ready yet
            self.looks += 1
            raise

    def text(self):
        self.log.flush()
        return (self.folder / "log.txt").read_text()

    def metered(self):
        f = self.folder / "meter.jsonl"
        return [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []

    def call(self, tool, **args):
        """One tool call through the official MCP client, over HTTP: (text, is_error, images)."""
        return asyncio.run(self.acall(tool, args))

    async def acall(self, tool, args):
        from mcp import Client
        async with Client(self.url, read_timeout_seconds=240) as c:
            return unpack(await c.call_tool(tool, args))

    def raw(self, body, headers=None, method="POST"):
        """A bare HTTP request: (status, body)."""
        h = {"content-type": "application/json", "accept": "application/json, text/event-stream", **(headers or {})}
        req = urllib.request.Request(self.url, data=body, headers=h, method=method)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    def stop(self):
        self.proc.terminate()
        try:
            self.proc.wait(20)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            raise


def unpack(r):
    text = "\n".join(c.text for c in r.content if c.type == "text")
    return text, bool(r.is_error), [c for c in r.content if c.type == "image"]


def draft_id(text):
    return re.search(r"d_[0-9a-f]{32}", text).group()


@pytest.fixture(scope="session")
def server(tmp_path_factory):
    s = Running(tmp_path_factory.mktemp("server"), MCP_WORKERS=2)
    yield s
    s.stop()


@pytest.fixture
def start(tmp_path):
    """Start a server with settings of its own."""
    up = []

    def go(**env):
        folder = tmp_path / str(len(up))
        folder.mkdir()
        up.append(Running(folder, **env))
        return up[-1]
    yield go
    for s in up:
        s.stop()
