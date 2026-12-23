"""The op format: what is taken, what is refused, and how the refusal reads."""
import re

import pytest
from conftest import ROOT

from hands import OPS, Draft
from hands.ops import checked

A = {"op": "put", "part": "3001", "at": [0, 0, 0], "name": "a"}


def errors(*ops):
    return [r.get("error") for r in Draft().run([A, *ops])["results"][1:]]


def test_no_plot():
    """No ground plate and no bounds: the first part starts the model, anywhere."""
    d = Draft()
    out = d.run([{"op": "attach", "part": "3001", "near": [0, 0, 0]}, {"op": "remove", "name": "ground"},
                 {"op": "base", "part": "3001", "at": [500, -300, 900], "name": "ground"}, {"op": "stack", "part": "3001", "on": "ground"}])
    assert [r["ok"] for r in out["results"]] == [False, False, True, True]
    assert "the first part starts the model" in out["results"][0]["error"]
    assert len(d.ldr().splitlines()) == 2


def test_grid_ops_are_the_skills():
    """put, turn and pose place what the skill's slicekit places."""
    from hands.engine import Slice
    s = Slice("model")
    s.put("3001", "red", 1, 2, 3, 1, "a")
    s.put("3005", "red", 1.5, 2, 3, 2, "b")
    s.turn("3068b", "white", "front", "up", 4, -0.4, 2, "c")
    s.pose("3023b", 4, (1, 0, 1), "front", (3, 3, 9.5), "d")
    d = Draft()
    assert d.run([{"op": "put", "part": "3001", "colour": "red", "at": [1, 2, 3], "rot": 1, "name": "a"},
                  {"op": "put", "part": "3005", "colour": "red", "at": [1.5, 2, 3], "rot": 2, "name": "b"},
                  {"op": "turn", "part": "3068b", "colour": "white", "up": "front", "front": "up", "at": [4, -0.4, 2], "name": "c"},
                  {"op": "pose", "part": "3023b", "colour": 4, "up": [1, 0, 1], "front": "front", "centre": [3, 3, 9.5], "name": "d"}])["ok"]
    assert d.ldr().splitlines() == [l for l in s.ldraw().splitlines() if l.startswith("1 ")]


@pytest.mark.parametrize("op, says", [
    ({"op": "put", "part": "3001"}, "needs 'at'"),
    ({"op": "put", "part": "3001", "at": [0, 0]}, "three numbers"),
    ({"op": "put", "part": "3001", "at": [0, 0, float("nan")]}, "must be a number"),
    ({"op": "put", "part": "3001", "at": [0, 0, True]}, "must be a number"),
    ({"op": "put", "part": "3001x", "at": [0, 0, 9]}, "not a catalogued"),
    ({"op": "put", "part": "3001", "at": [0, 0, 9], "colour": "blurple"}, "blurple"),
    ({"op": "put", "part": "3001", "at": [0, 0, 9], "name": "_x"}, "must not begin with _"),
    ({"op": "put", "part": "3001", "at": [0, 0, 9], "size": 3}, "does not take size"),
    ({"op": "attach", "part": "3001", "aim": {"top": [0, 0, 1]}}, "does not know the side 'top'"),
    ({"op": "attach", "part": "3001", "must": {"up": [0, 0, 0]}}, "must not be [0, 0, 0]"),
    ({"op": "attach", "part": "3001", "src": "studs"}, "does not know the connector kind 'studs'"),
    ({"op": "attach", "part": "3001", "step": 0}, "from 1 to 360"),
    ({"op": "attach", "part": "3001", "step": 0.0001}, "from 1 to 360"),
    ({"op": "attach", "part": "3001", "swings": list(range(100))}, "list of 1 to 64"),
    ({"op": "attach", "part": "3001", "on": "b"}, "no part named 'b'"),
    ({"op": "attach", "part": "3001", "on": "a", "src": ["stud"], "host_types": ["stud"]}, "no free compatible connector"),
    ({"op": "attach", "part": "3001", "on": {"a": 1}}, "must be a list"),
    ({"op": "stack", "part": "3001", "on": "a", "dx": 0.5}, "grid"),
    ({"op": "reach", "part": "3001", "via": []}, "list of 1 to 12"),
    ({"op": "remove", "name": "b"}, "no part named 'b'"),
    ("put", "each op is an object"),
])
def test_reasons(op, says):
    assert says in errors(op)[0]


def test_ball_step_must_be_whole():
    d = Draft()
    base = [{"op": "put", "part": "22890", "at": [0, 0, 0], "name": "a"}]
    op = {"op": "attach", "part": "14419", "src": "towball_socket", "host_types": "towball", "radius": 9, "near": [0, -3, 1], "tries": 300}
    out = d.run([*base, {**op, "step": 22.5}, {**op, "step": 45.0}])
    assert "whole number of degrees" in out["results"][1]["error"] and out["results"][2]["ok"]


def test_every_op_keeps_its_arguments():
    """An op or an argument that goes would break what others have written."""
    kept = {"base": "part colour at rot name", "stack": "part on colour dx dy dh rot name center",
             "attach": "part colour on near aim src host_types step slides flips swings radius w_aim name tries max_err must must_deg src_pick",
             "attach_pair": "part colour on near aim axis_x name mirror_part src host_types step slides flips radius w_aim tries max_err must must_deg",
             "standoff": "on near n colour part name", "remove": "name",
             "reach": "part via colour on near aim via_colour n_first name radius src step slides host_types",
             "chain": "parts on near aim beam per radius name must slides step"}
    for op, args in kept.items():
        assert set(args.split()) <= {*OPS[op][0], *OPS[op][1]}


def test_numbers_are_kept_as_sent():
    assert checked({"op": "attach", "part": "3001", "near": [1.0, 2, 0.1], "tries": 5000})[1] == {"part": "3001", "near": (1.0, 2, 0.1), "tries": 900}


def test_ops_md_names_every_op_and_argument():
    text = (ROOT / "hands" / "OPS.md").read_text()
    for op, (need, may) in OPS.items():
        assert re.search(rf"^### `{op}`", text, re.M), op
        for a in (*need, *may):
            assert f'"{a}"' in text or f"`{a}`" in text, (op, a)


def test_ops_md_example_runs():
    import json
    text = (ROOT / "hands" / "OPS.md").read_text()
    ops = json.loads(re.search(r"## A complete small example\s+```json\n(.*?)```", text, re.S).group(1))["ops"]
    assert Draft().run(ops)["ok"]
