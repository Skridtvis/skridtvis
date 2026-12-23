"""A model that is not one group: every group beside the largest is named by its first line and its number of parts."""
import json

from check import check
from conftest import draft_id


def line(x, y=0, part="3024"):
    return f"1 4 {x} {y} 0 1 0 0 0 1 0 0 0 1 {part}.dat"


MODEL = "\n".join([line(0), line(0, -8), line(0, -16), line(200), line(400), line(400, -8), line(600)])


def test_the_check_names_them_all():
    v = check(MODEL)
    assert v["verdict"] == "failed" and v["groups"]["count"] == 4
    assert v["groups"]["beside"] == {"count": 3, "list": [{"line": 4, "parts": 1, "touches": False}, {"line": 5, "parts": 2, "touches": False}, {"line": 7, "parts": 1, "touches": False}]}
    assert "beside" not in check(line(0) + "\n" + line(0, -8))["groups"]


def test_text_and_data(server):
    text, bad, _ = server.call("check_model", model=MODEL)
    assert not bad and "The groups beside the largest, each by its first line: line 4, 1 part; line 5, 2 parts; line 7, 1 part." in text
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "check_model", "arguments": {"model": MODEL, "structured": True}}}
    answer = server.raw(json.dumps(body).encode(), {"mcp-protocol-version": "2025-11-25"})[1]
    data = json.loads(answer[answer.index("{"):answer.rindex("}") + 1])["result"]["structuredContent"]
    assert data["groups"] == 4 and [g["line"] for g in data["groups_beside_the_largest"]["list"]] == [4, 5, 7] and data["verdict"] == "failed"


def test_a_draft_names_the_parts_too(server):
    text = server.call("build", ops=[{"op": "put", "part": "3001", "at": [10 * k, 0, 0], "name": n} for k, n in enumerate(("core", "far", "farther"))])[0]
    assert "line 2 (far), 1 part; line 3 (farther), 1 part." in text and draft_id(text)


def test_groups_that_touch_without_a_known_joint_say_so():
    v = check("1 0 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n1 0 80 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n1 0 900 0 0 1 0 0 0 1 0 0 0 1 3001.dat")
    assert v["groups"]["beside"]["count"] == 2


def test_very_many_groups_are_cut_and_counted(server):
    many = "\n".join(line(100 * k) for k in range(500))
    v = check(many)
    assert v["groups"]["beside"]["count"] == 499 and len(v["groups"]["beside"]["list"]) == 200
    text = server.call("check_model", model=many)[0]
    assert "; and 459 more groups." in text and len(text) < 4000


def test_one_group_says_nothing_of_it(server):
    assert "beside the largest" not in server.call("check_model", model=line(0) + "\n" + line(0, -8))[0]
