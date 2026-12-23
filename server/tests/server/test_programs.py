"""What programs get: the answer of the check as data, a start in the cloud that nobody has thought through, and the kit's own client before a no."""
import http.server
import importlib.util
import json
import threading

import pytest

from check import check
from conftest import ROOT, Running
from fake_bucket import FakeBucket
from kit_path import KIT
from server.tools import _data
from test_elsewhere import ask


def line(x=0, y=0, z=0):
    return f"1 4 {x} {y} {z} 1 0 0 0 1 0 0 0 1 3001.dat\n"


# line 2 sunk 1 LDU, line 4 sunk 10, line 5 in clear air, line 6 by itself on the lowest level
MIXED = line() + line(0, -23) + line(400) + line(400, -14) + line(800, -200) + line(1200)


# ------------------------------------------------------------ the answer for programs
def structured(server, **args):
    r = json.loads(ask(server, "check_model", {"structured": True, **args})[2])["result"]
    return r["structuredContent"], r["content"][0]["text"]


def pairs(some):
    return [(x["code"], x["lines"]) for x in some]


def test_look_here_and_the_question_have_codes_and_lines(server):
    d, text = structured(server, model=MIXED, brought=True)
    assert text.startswith("Check: not passed, as a model that a person brings") and d["verdict"] == "failed" and d["brought"] is True
    assert [(r["code"], r["lines"], r["sure"]) for r in d["reasons"]] == [("overlap", [3, 4], True)] and d["overlaps"] == 1
    look, q = d["look_here"], d["questions"]
    assert ("small_overlap", [1, 2]) in pairs(look["list"]) and ("loose_part", [6]) in pairs(look["list"])
    assert look["small_overlaps"] == 1 and look["loose_parts"] == sum(x["code"] == "loose_part" for x in look["list"])
    assert q["question"] == "Nothing holds this. Is it meant to lie loose?" and q["count"] == 1 and pairs(q["list"]) == [("nothing_holds", [5])]
    assert all(x["detail"] in text for x in look["list"] + q["list"] + d["reasons"])
    assert not {"tight_joints", "timing_ms", "look", "loose"} & set(d)


def test_places_to_look_at_do_not_fail_it(server):
    d, _ = structured(server, model=line() + line(0, -23) + line(800, -200), brought=True)
    assert d["ok"] and d["verdict"] == "passed" and d["reasons"] == [] and d["questions"]["count"] == 1
    assert pairs(d["look_here"]["list"]) == [("small_overlap", [1, 2]), ("loose_part", [2])]


def test_strict_has_none_of_it_and_a_draft_cannot_ask(server):
    d, _ = structured(server, model=MIXED)
    assert d["overlaps"] == 2 and not {"brought", "look_here", "questions", "not_measured"} & set(d)
    for args in ({"structured": True}, {}):
        r = json.loads(ask(server, "check_model", {**args, "brought": True, "draft": "d_" + "0" * 32})[2])["result"]
        assert r["isError"] and "structuredContent" not in r
    r = json.loads(ask(server, "check_model", {"brought": True, "model": MIXED})[2])["result"]
    assert "structuredContent" not in r and "Look here" in r["content"][0]["text"]           # only when asked


def test_not_measured_is_a_reason_with_its_lines():
    d = _data(check(MIXED, {"seconds": 0}, True))
    left = [r for r in d["reasons"] if r["code"] == "not_measured"]
    assert d["verdict"] == "doubtful" and not d["ok"] and d["not_measured"] == 2
    assert len(left) == 1 and sorted(left[0]["lines"]) == [1, 2, 3, 4] and left[0]["sure"] is False


# ------------------------------------------------------------ the money, in the cloud
def test_in_the_cloud_it_does_not_start_without_both_stops_and_says_when_there_is_no_alarm(start, tmp_path):
    bucket = FakeBucket()
    cloud = {"K_SERVICE": "x", "MCP_STORE": "gcs:models", "STORAGE_EMULATOR_HOST": bucket.address, "MCP_WORKERS": 1}
    for n, stops in enumerate(({}, {"MCP_STOP_USD": 120}, {"MCP_STOP_DAY_USD": 12})):
        (folder := tmp_path / f"no{n}").mkdir()
        with pytest.raises(RuntimeError, match="Say MCP_STOP_USD and MCP_STOP_DAY_USD"):
            Running(folder, **cloud, **stops)
    both = {"MCP_STOP_USD": 120, "MCP_STOP_DAY_USD": 12}
    assert "MCP_ALERT_USD is empty" in start(**cloud, **both).text()
    assert "MCP_ALERT_USD" not in start(**cloud, **both, MCP_ALERT_USD="30,60,90").text()
    bucket.close()


def test_both_giant_baseplates_are_made_with_the_image():
    parts = [w for x in (ROOT / "pictures" / "warm_parts.txt").read_text().splitlines() if not x.startswith("#") for w in x.split()]
    assert {"782", "4186"} <= set(parts)


# ------------------------------------------------------------ the kit's client before a no
def kits_client():
    spec = importlib.util.spec_from_file_location("hands_client_here", KIT / "hands" / "hands_client.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture
def says():
    """A stand-in that gives the answers it is told, and the client before it; `slept`: how long it waited each time."""
    answers = []

    class No(http.server.BaseHTTPRequestHandler):
        log_message = lambda *a: None  # noqa: E731

        def do_POST(self):
            self.rfile.read(int(self.headers["content-length"]))
            status, m = answers.pop(0) if len(answers) > 1 else answers[0]
            data = json.dumps({"jsonrpc": "2.0", "id": 1, **m}).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
    web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), No)
    threading.Thread(target=web.serve_forever, daemon=True).start()

    def go(*given):
        answers[:] = given
        m, slept = kits_client(), []
        m.time = type("Clock", (), {"time": staticmethod(m.time.time), "sleep": staticmethod(slept.append)})
        return m, m.Hands(f"http://127.0.0.1:{web.server_address[1]}/mcp"), slept
    yield go
    web.shutdown()
    web.server_close()


def tool(text, bad=True, **facts):
    return 200, {"result": {"content": [{"type": "text", "text": text}], "isError": bad, **({"structuredContent": facts} if facts else {})}}


FINE = tool("fine", False)


def test_it_waits_as_long_as_it_is_told_whatever_the_words(says):
    _, h, slept = says(tool("Come later.", refused="busy", retry_after_seconds=37), FINE)
    assert h.look("about", {})[1] == "fine" and slept == [37]
    _, h, slept = says((429, {"error": {"code": -32000, "message": "Come later.", "data": {"refused": "busy", "retry_after_seconds": 12}}}), FINE)
    assert h.look("about", {})[1] == "fine" and slept == [12]
    _, h, slept = says(tool("Come later.", refused="busy", retry_after_seconds=9), tool("Draft: d_" + "a" * 32 + "\nThe model has 1 part from 1 step.", False))
    h.build([{}])
    assert slept == [9] and h.steps == 1


def test_it_does_not_wait_for_ever(says):
    m, h, slept = says(tool("Come later.", refused="busy", retry_after_seconds=60))
    with pytest.raises(m.HandsError, match="Come later"):
        h.look("about", {})
    assert slept == [60, 60, 60]


@pytest.mark.parametrize("kind, words", [("caller_day", "your calls for the day"), ("total", "for everybody")])
def test_it_stops_at_once_for_the_day_and_the_total(says, kind, words):
    for call in (lambda h: h.look("about", {}), lambda h: h.build([{}])):
        m, h, slept = says(tool("No more, the service is busy.", refused=kind, opens_at="2026-12-24T00:00:00.000Z"))
        with pytest.raises(m.HandsError, match=f"{words}.*2026-12-24T00:00:00.000Z"):
            call(h)
        assert slept == [] and len(h.calls) == 1


def test_a_server_without_the_data_is_read_by_its_words(says):
    _, h, slept = says(tool("The server is busy, with other models."), tool("The server is starting up."), (429, {"error": {"message": "The server gets too many requests at the moment."}}), FINE)
    assert h.look("about", {})[1] == "fine" and slept == [1, 2, 3]
    _, h, slept = says(tool("There is no such part."))
    assert h.look("about", {})[0] == "said" and slept == []
    _, h, _ = says(tool("fine", False, refused="busy"))            # data of a good answer is no refusal
    assert h.raw("about", {})[0] == "ok"
