"""What a door in front of several servers relies on: the password, the mark "nothing was done", the key file."""
import hashlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from conftest import draft_id
from server.shelf import BucketShelf

WORD = "only-for-this-test"
BRICK = {"op": "put", "part": "3001", "colour": "red", "at": [0, 0, 0], "name": "core"}


def ask(server, tool, args, **headers):
    """(status, headers, text) of one plain web request."""
    import urllib.error
    import urllib.request
    body = json.dumps({"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": tool, "arguments": args}}).encode()
    h = {"content-type": "application/json", "accept": "application/json, text/event-stream", **{k.replace("_", "-"): v for k, v in headers.items()}}
    try:
        with urllib.request.urlopen(urllib.request.Request(server.url, data=body, headers=h), timeout=60) as r:
            return r.status, r.headers, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read().decode()


def test_password(start):
    s = start(MCP_WORKERS=1, MCP_PASSWORD_SHA256=hashlib.sha256(WORD.encode()).hexdigest())
    assert ask(s, "about", {})[0] == 401
    assert ask(s, "about", {}, authorization="Bearer wrong")[0] == 401
    assert ask(s, "about", {}, authorization=f"Basic {WORD}")[0] == 401
    status, _, text = ask(s, "about", {}, authorization=f"Bearer {WORD}")
    assert status == 200 and "Coordinates" in text
    assert s.health()["ok"]                                  # the door looks here without it


def test_busy_is_marked_and_quick(start):
    """The only worker is at work: who may go elsewhere is told so soon, and nothing was done; who may not waits as ever."""
    s = start(MCP_WORKERS=1, MCP_WAIT_ELSEWHERE_SECONDS=0.03)      # so short that a fast, idle machine is too busy as well
    rows = [{**BRICK, "name": f"b{i}", "at": [4 * (i % 14), 2 * (i // 14), 0]} for i in range(200)]
    draft = draft_id(ask(s, "build", {"ops": rows})[2])
    stop, marks, waits = time.time() + 12, [], []
    busy = [threading.Thread(target=lambda: [ask(s, "check_model", {"draft": draft}) for _ in iter(lambda: time.time() < stop, False)]) for _ in range(4)]
    for t in busy:
        t.start()
    time.sleep(0.3)
    while time.time() < stop and "busy" not in marks:
        t0 = time.time()
        _, h, text = ask(s, "build", {"ops": [BRICK]}, x_elsewhere="1")
        marks.append(h.get("x-not-done"))
        waits.append(time.time() - t0)
        if marks[-1]:
            assert "Nothing was done" in text and waits[-1] < 5
    _, h, text = ask(s, "find_parts", {"query": "brick"})
    assert h.get("x-not-done") is None and "brick" in text.lower()
    for t in busy:
        t.join()
    assert "busy" in marks


def test_no_mark_without_asking_nor_on_success(server):
    assert ask(server, "find_parts", {"query": "brick"}, x_elsewhere="1")[1].get("x-not-done") is None
    assert ask(server, "find_parts", {"query": "brick"})[1].get("x-not-done") is None


def test_key_file_is_exchanged_for_a_token(tmp_path):
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    seen = []

    class Token(BaseHTTPRequestHandler):
        log_message = lambda *a: None  # noqa: E731

        def do_POST(self):
            seen.append(parse_qs(self.rfile.read(int(self.headers["content-length"])).decode()))
            data = b'{"access_token": "short-lived", "expires_in": 3600}'
            self.send_response(200)
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
    http = HTTPServer(("127.0.0.1", 0), Token)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    uri = f"http://127.0.0.1:{http.server_address[1]}/token"
    pem = private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    (tmp_path / "key.json").write_text(json.dumps({"client_email": "a@b", "private_key": pem, "private_key_id": "k1", "token_uri": uri}))
    shelf = BucketShelf("models", key=str(tmp_path / "key.json"))
    assert shelf._bearer() == {"authorization": "Bearer short-lived"}
    assert shelf._bearer() and len(seen) == 1                # kept until shortly before its end
    said = jwt.decode(seen[0]["assertion"][0], private.public_key(), algorithms=["RS256"], audience=uri)
    assert said["iss"] == "a@b" and said["scope"].endswith("devstorage.read_write")
    http.shutdown()


def test_bad_key_file_is_said_at_the_start(tmp_path):
    (tmp_path / "key.json").write_text("{}")
    with pytest.raises(SystemExit, match="MCP_GOOGLE_KEY"):
        BucketShelf("models", key=str(tmp_path / "key.json"))


def test_a_door_with_one_server_gets_the_marks_too(start):
    s = start(MCP_WORKERS=1, MCP_STOP_DAY_USD=0.0001)
    _, h, text = ask(s, "about", {}, x_elsewhere="0")
    for _ in range(5):
        if h.get("x-not-done"):
            break
        _, h, text = ask(s, "about", {}, x_elsewhere="0")
    assert h.get("x-not-done") == "resting" and "for today" in text
    assert 0 < int(h["x-opens-at"]) - time.time() < 25 * 3600


def test_structured_answer_only_when_asked(server):
    model = "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n" * 2
    plain = json.loads(ask(server, "check_model", {"model": model})[2])["result"]
    assert "structuredContent" not in plain
    r = json.loads(ask(server, "check_model", {"model": model, "structured": True})[2])["result"]
    data = r["structuredContent"]
    assert data["verdict"] == "failed" and data["parts"] == 2 and r["content"][0]["text"].startswith("Check: not passed")
    assert data["reasons"][0] == {**data["reasons"][0], "code": "overlap", "lines": [1, 2], "sure": True} and data["reasons"][0]["detail"]
    assert not {"tight_joints", "timing_ms"} & set(data) and isinstance(data["groups"], int)


def test_structured_lines_are_not_cut_at_20(server):
    # two walls that do not touch: 60 bricks each, the smaller group is named with all its lines
    rows = [f"1 4 {x * 80} {-24 * h} {z} 1 0 0 0 1 0 0 0 1 3001.dat" for z, n in ((0, 61), (4000, 60)) for h in range(n) for x in (0,)]
    data = json.loads(ask(server, "check_model", {"model": "\n".join(rows), "structured": True})[2])["result"]["structuredContent"]
    assert [len(r["lines"]) for r in data["reasons"] if r["code"] == "separate_groups"] == [60]
