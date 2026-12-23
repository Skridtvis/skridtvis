"""Kept drafts: going on from the stored state is the same as never stopping."""
import json
import os
import random
import subprocess
import sys
import time

import pytest
from conftest import BUILDS, FIX, ROOT, full_run, ops_of

from hands import Draft, Limits, StateError

ONE = {"op": "put", "part": "3001", "at": [0, 0, 0], "name": "a"}
REFUSED = [{"op": "attach", "part": "3001", "on": "nobody", "near": [0, 0, 0]},
           {"op": "attach", "part": "3001", "on": "a", "near": [50, 0, 0]},
           {"op": "stack", "part": "3001", "on": "a", "dx": 9},
           {"op": "standoff", "on": "a", "near": [0.5, 0.5, 4], "n": 3, "part": "3626b", "radius": 0.1},
           {"op": "attach", "part": "3001", "on": "a", "near": [2, 1, 5], "src_pick": 500},
           {"op": "reach", "part": "3001", "on": "a", "near": [2, 1, 5], "via": ["6141"], "src": ["towball"]},
           {"op": "reach", "part": "3001", "on": "a", "near": [2, 1, 5], "via": [["6141", "no such colour"]]},
           {"op": "reach", "part": "nonsense", "on": "a", "near": [2, 1, 5], "via": ["6141"]},
           {"op": "chain", "parts": ["6141", "towel"], "on": "a", "near": [2, 1, 5]},
           {"op": "chain", "parts": ["6141", "14419"], "on": "a", "near": [2, 1, 5], "must": {"up": [1, 1, 0]}},
           {"op": "attach_pair", "part": "3001", "on": ["a", "nobody"], "near": [2, 1, 5]},
           {"op": "put", "part": "3001", "at": [0, 0, 0], "name": "a"},
           {"op": "turn", "part": "3001", "at": [0, 0, 0], "up": "up", "front": "down"},
           {"op": "remove", "name": "nobody"}, {"op": "dance"}, 7, None]


@pytest.mark.parametrize("name", BUILDS)
def test_split_at_many_points(name, roomy):
    """Store, read back and go on at random points (20 calls, then a cut after every op)."""
    ops, (state, ldr, out) = ops_of(name), full_run(name)
    for seed in (1, 2):
        cuts = sorted({0, len(ops), *random.Random(seed).sample(range(1, len(ops)), 19)})
        if seed == 2:
            cuts = range(len(ops) + 1)
        data, oks, log = Draft(roomy).dumps(), [], []
        for a, b in zip(cuts, cuts[1:]):
            d = Draft.loads(data, roomy)
            got = d.run(ops[a:b])
            oks += [(r["ok"], r.get("names"), r.get("error")) for r in got["results"]]
            log += [x for x in got["log"] if ": refused: " not in x]
            data = d.dumps()
        assert data == state
        assert Draft.loads(data).ldr() == ldr
        assert oks == [(r["ok"], r.get("names"), r.get("error")) for r in out["results"]]
        assert log == [x for x in out["log"] if ": refused: " not in x]


STEP = """
import sys, json
sys.path.insert(0, {root!r})
from hands import Draft, Limits
L = Limits(ops_per_call=1000, seconds=900)
ops = json.load(open({fix!r}))["ops"][int(sys.argv[1]):int(sys.argv[2])]
data = sys.stdin.buffer.read()
d = Draft.loads(data, L) if data else Draft(L)
d.run(ops)
sys.stdout.buffer.write(d.dumps())
"""


@pytest.mark.parametrize("name", ["rooster", "crab"])
def test_every_call_in_another_process(name):
    """Another process each time, with another hash seed, so another order of every set."""
    n, data = len(ops_of(name)), b""
    cuts = [0, n // 5, n // 2, n - 7, n]
    code = STEP.format(root=str(ROOT), fix=str(FIX / f"{name}.json"))
    for k, (a, b) in enumerate(zip(cuts, cuts[1:])):
        p = subprocess.run([sys.executable, "-c", code, str(a), str(b)], input=data, capture_output=True,
                           env={**os.environ, "PYTHONHASHSEED": str(k * 77 + 1)})
        assert p.returncode == 0, p.stderr.decode()
        data = p.stdout
    assert data == full_run(name)[0]


@pytest.mark.parametrize("name", BUILDS)
def test_undo_at_many_points(name, roomy):
    """Undo of n ops = never having sent them, also when the draft was stored in between, and going on is the same."""
    ops, (state, _, _) = ops_of(name), full_run(name)
    rnd = random.Random(5)
    for cut in sorted(rnd.sample(range(5, len(ops)), 3)):
        d = Draft(roomy)
        d.run(ops[:cut])
        data = d.dumps()
        extra = ops[cut:cut + 6]
        ok = sum(r["ok"] for r in d.run(extra)["results"])
        d = Draft.loads(d.dumps(), roomy)
        assert d.undo(ok) == ok
        assert d.dumps() == data
        d.run(ops[cut:])
        assert d.dumps() == state
    d = Draft.loads(state, roomy)
    for _ in range(len(d.journal)):
        assert d.undo(1) == 1
    assert d.dumps() == Draft().dumps()


def test_undo_of_remove_puts_the_part_back_in_its_place(roomy):
    ops = [ONE, {"op": "put", "part": "3001", "at": [0, 2, 0], "name": "b"}, {"op": "put", "part": "3001", "at": [0, 4, 0], "name": "c"}]
    d = Draft(roomy)
    d.run(ops)
    before = d.dumps()
    for name in "abc":
        assert d.run([{"op": "remove", "name": name}, {"op": "put", "part": "3001", "at": [9, 0, 0], "name": name}])["ok"]
        d = Draft.loads(d.dumps(), roomy)
        assert d.undo(2) == 2
        assert d.dumps() == before
    assert d.undo(99) == 3 and d.parts == 0


def test_remove_frees_the_connectors(roomy):
    d = Draft(roomy)
    on = {"op": "attach", "part": "3001", "on": "a", "near": [2, 1, 4.75], "aim": {"up": [0, 0, 1]}, "max_err": 0.1}
    assert d.run([ONE, {**on, "name": "b"}])["ok"]
    d = Draft.loads(d.dumps(), roomy)
    assert not d.run([{**on, "name": "c"}])["ok"]
    assert d.run([{"op": "remove", "name": "b"}, {**on, "name": "c"}])["ok"]


@pytest.mark.parametrize("bad", REFUSED, ids=lambda b: str(b)[:60])
def test_a_refused_op_leaves_no_trace(bad, roomy):
    after = [{"op": "attach", "part": "3003", "on": "a", "near": [1, 1, 4.75]}, {"op": "put", "part": "3005", "at": [9, 9, 0]}]
    clean, d = Draft(roomy), Draft(roomy)
    clean.run([ONE, *after])
    out = d.run([ONE, bad, *after])
    assert [r["ok"] for r in out["results"]] == [True, False, True, True]  # the run goes on
    assert len(out["results"][1]["error"]) > 15 and "Traceback" not in out["results"][1]["error"]
    assert d.dumps() == clean.dumps()


def test_partly_done_ops_are_taken_back_whole(roomy):
    """reach places its joint part first, standoff its lower plates first: neither stays when the rest is refused."""
    d = Draft(roomy)
    out = d.run([{"op": "put", "part": "3024", "at": [0, 0, 0], "name": "a"}, {"op": "put", "part": "3001", "at": [0, 0, 3], "name": "lid"},
                 {"op": "standoff", "on": "a", "near": [0.5, 0.5, 1], "n": 4}])
    assert not out["results"][2]["ok"] and d.parts == 2 and d.r._n == 0


def test_the_clock(roomy):
    """Out of time, also in the middle of an op: that op and the rest are not done, all before it is kept."""
    ops, midway = ops_of("crab")[:40], 0
    for seconds in (0.05, 0.08, 0.11, 0.14, 0.17):
        ticks = iter(range(10**9))
        d = Draft(Limits(seconds=seconds))
        with pytest.MonkeyPatch.context() as m:
            m.setattr("time.monotonic", lambda: next(ticks) / 1000)  # a clock that moves at every look
            res = d.run(ops)["results"]
        done = sum(r["ok"] for r in res)
        assert 0 < done < 39
        assert [r["ok"] for r in res] == [True] * done + [False] * (40 - done)
        midway += res[done]["error"].startswith("stopped: ")
        assert res[done + 1]["error"].startswith("not run: ")
        clean = Draft(roomy)
        clean.run(ops[:done])
        assert d.dumps() == clean.dumps()
    assert midway


def test_one_op_has_a_limit_of_its_own():
    """A search that is too large is stopped early, is not asked for again, and the ops after it still run."""
    d = Draft(Limits(op_seconds=0.5))
    chain = {"op": "chain", "parts": [["11090", "red"], ["63965", "red"]] * 4, "on": "bar", "near": [2, 2, 12]}
    t = time.monotonic()
    out = d.run([{"op": "put", "part": "87994", "at": [0, 0, 0], "name": "bar"}, chain, {**ONE, "name": "after", "at": [30, 0, 0]}])
    assert time.monotonic() - t < 5
    assert [r["ok"] for r in out["results"]] == [True, False, True]
    why = out["results"][1]["error"]
    assert why.startswith("stopped: ") and "fewer" in why and "again" not in why.replace("again would end the same way", "")
    # the same when the whole call is no longer than the op
    out = Draft(Limits(seconds=0.5))
    out.run([{"op": "put", "part": "87994", "at": [0, 0, 0], "name": "bar"}])
    assert "fewer" in out.run([chain])["results"][0]["error"]


def test_the_first_part_names_the_ops_the_server_explains():
    why = Draft().run([{"op": "stack", "part": "3001", "on": "a"}])["results"][0]["error"]
    assert "put, turn or pose" in why


def test_limits():
    d = Draft(Limits(ops_per_call=3, ops=4, parts=3, poses=500))
    with pytest.raises(ValueError, match="too many ops in one call"):
        d.run([ONE] * 4)
    with pytest.raises(ValueError, match="must be a list"):
        d.run({"op": "put"})
    put = lambda i: {"op": "put", "part": "3005", "at": [i, 0, 0], "name": f"p{i}"}  # noqa: E731
    assert d.run([put(0), put(1), put(2)])["ok"]
    out = d.run([put(3), {"op": "remove", "name": "p0"}, put(0)])
    assert "at most 3 parts" in out["results"][0]["error"]
    assert "the draft is full" in out["results"][2]["error"]
    d = Draft(Limits(poses=500))
    out = d.run([{"op": "put", "part": "14419", "at": [0, 0, 0], "name": "a"},
                 {"op": "attach", "part": "14418", "near": [0, 0, 0], "src": "towball_socket", "host_types": "towball",
                  "swings": list(range(-60, 61, 10))}])
    assert "more than 500 poses" in out["results"][1]["error"] and d.parts == 1
    t = time.process_time()  # a ball search past the cap is refused before its list is made
    out = Draft().run([{"op": "put", "part": "14419", "at": [0, 0, 0], "name": "a"},
                       {"op": "attach", "part": "14418", "src": "towball_socket", "host_types": "towball", "step": 1,
                        "swings": list(range(64))}])
    assert "more than 400000 poses" in out["results"][1]["error"] and time.process_time() - t < 1


def test_names(roomy):
    """A made-up name never runs into one the caller chose."""
    d = Draft(roomy)
    out = d.run([{"op": "put", "part": "3005", "at": [0, 0, 0], "name": "p1_3005"}, {"op": "put", "part": "3005", "at": [2, 0, 0]},
                 {"op": "put", "part": "3005", "at": [4, 0, 0]}])
    assert [r["names"] for r in out["results"]] == [["p1_3005"], ["p2_3005"], ["p3_3005"]]


def test_state_is_data():
    d = Draft()
    d.run([ONE, {"op": "pose", "part": "3005", "up": [1, 2, 3], "front": "front", "centre": [9.1, 2, 3], "colour": 315}])
    s = json.loads(d.dumps())
    assert s["format"] == 1 and [p[0] for p in s["parts"]] == ["a", "p1_3005"]
    assert Draft.loads(json.dumps(s).encode()).dumps() == d.dumps()


@pytest.mark.parametrize("change", [
    lambda s: s.update(format=2), lambda s: s.update(sdk="9.9"), lambda s: s.pop("parts"), lambda s: s.update(n="1"),
    lambda s: s["parts"][0].__setitem__(1, "../../etc/passwd"), lambda s: s["parts"][0].__setitem__(3, [1] * 9),
    lambda s: s["parts"][0].__setitem__(3, [1] * 8), lambda s: s["parts"][0].__setitem__(4, [0, 0, 1e999]),
    lambda s: s["parts"][0].__setitem__(2, "__class__"), lambda s: s["parts"].append(s["parts"][0]),
    lambda s: s["journal"].pop(), lambda s: s["journal"][0].pop("add"), lambda s: s["journal"].append(5),
])
def test_damaged_state_is_refused(change):
    d = Draft()
    d.run([ONE])
    s = json.loads(d.dumps())
    change(s)
    with pytest.raises(StateError):
        Draft.loads(json.dumps(s).encode())
    with pytest.raises(StateError):
        Draft.loads(b"\x80\x04nonsense")


# ---------------------------------------------------------------- the model's own scan for mated connectors
def _spy_scan(monkeypatch, most=1000):
    """What BrickWright's mated() is handed, one entry per scan: [(owner, connector)]. With `most`, that many or more are
    recorded and not swept, so a scan that has gone back to the whole model fails the test instead of filling the memory."""
    from bricklayer.geometry import connections
    real, seen = connections._coincident_candidates, []

    def spy(entries):
        seen.append(list(entries))
        return real(entries) if most is None or len(entries) < most else set()
    monkeypatch.setattr(connections, "_coincident_candidates", spy)
    return seen


def test_the_hands_model_scans_through_the_lean_build(monkeypatch):
    """The hands' model overrides `_mating`, a private name of BrickWright. If an upgrade renames it, or the model's own
    queries stop reading it, the override is silently passed by and the sweep over every connector comes back."""
    import inspect
    from functools import cached_property

    import bricklayer as bl
    from hands.engine import Hands, LeanBuild
    assert type(Hands().m) is LeanBuild and issubclass(LeanBuild, bl.LegoBuild)
    assert isinstance(vars(bl.LegoBuild).get("_mating"), cached_property)  # the name BrickWright has, overridden
    assert isinstance(vars(LeanBuild).get("_mating"), cached_property) and "_mating" in LeanBuild._CACHED  # _invalidate drops it
    for query in ("connectors", "_component_roots"):  # what connected_components, the kit's stack and free read
        assert "self._mating" in inspect.getsource(vars(bl.LegoBuild)[query].func)
    d = Draft()
    d.run([{"op": "put", "part": "4186", "at": [0, 0, 0]} for _ in range(3)])
    seen = _spy_scan(monkeypatch)
    d.r.m._invalidate()
    d.r.m.connected_components, d.r.m.connectors
    assert [len(s) for s in seen] == [0]  # one scan, and stud meets no stud it can mate with


def test_a_search_after_many_baseplates_stays_small(roomy, monkeypatch):
    """110 baseplates 4186 in one place, then in the next call an attach (a cold load: the whole model is scanned) and a
    stack (the kit asks for the connected parts before and after). BrickWright is handed only what can mate: today the
    0 studs of the plates, then the 888 and 904 connectors where the bricks sit, never the 253,440 studs of the plates."""
    d = Draft(roomy)
    d.run([{"op": "put", "part": "4186", "at": [0, 0, 0]} for _ in range(110)])
    data = d.dumps()
    seen = _spy_scan(monkeypatch)
    out = Draft.loads(data, roomy).run([{"op": "attach", "part": "3001", "on": "p1_4186", "near": [2, 2, 1]},
                                        {"op": "stack", "part": "3001", "on": "p111_3001"}])
    assert seen and len(seen[0]) == 0 and max(len(s) for s in seen) < 1000, [len(s) for s in seen]
    assert [(r["ok"], r.get("names")) for r in out["results"]] == [(True, ["p111_3001"]), (True, ["p112_3001"])]


@pytest.mark.parametrize("name", BUILDS)
def test_the_lean_scan_finds_what_brickwright_finds(name, monkeypatch):
    """On every recorded build, read back from its state (the cold load): the same pairs and the very same connectors in
    use as BrickWright's own scan of the whole model, and nothing handed to it without a connector of another part
    close by (one cell, 8 LDU, on every axis) that its type can mate with. Sliding types are handed whole."""
    import bricklayer as bl
    import numpy as np
    from bricklayer.geometry.connections import _active_sliding_types, mating_rule
    m = Draft.loads(full_run(name)[0]).r.m
    seen = _spy_scan(monkeypatch, most=None)
    got = m._mating
    handed = seen[0]
    monkeypatch.undo()
    full = bl.LegoBuild._mating.func(m)  # BrickWright's own, unfiltered, on the same model
    assert got.pairs == full.pairs and got.connectors == full.connectors and got.pairs
    every = [(n, c) for n, leaf in enumerate(m.flattened_placements) for c in leaf.connectors]
    assert len(handed) < len(every)
    at = lambda c: np.array([float(v) for v in c.position.to_stud_units()]) * 20.0  # noqa: E731
    sliding = _active_sliding_types({c.type for _, c in every})
    where = np.array([at(c) for _, c in every])
    owner = np.array([n for n, _ in every])
    types = [c.type for _, c in every]
    for n, c in handed:
        if c.type in sliding:
            continue
        near = np.flatnonzero((np.abs(where - at(c)) <= 8.0 + 1e-6).all(axis=1) & (owner != n))
        assert any(mating_rule(c.type, types[i]) is not None for i in near), (name, n, c.type.name)
