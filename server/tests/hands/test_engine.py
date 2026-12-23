"""The faster hands against the unchanged kit: same models, names, log lines and refusals.

Where the kit's place is an overlap for the check, the hands place
the part elsewhere or refuse. The recorded builds have no such place and must equal the kit to the last digit. The
random searches do have some, so they are held to the kit op by op, and a difference must have that reason."""
import json
import random

import pytest
from conftest import BUILDS, full_run, ops_of, recording

from check import check
from hands import Draft, Limits, listed
from hands.engine import Slice, fits


class PlainKit(Slice):
    """The kit as it is. Only a made-up name that is already taken is skipped, as the hands do."""
    def _name(self, name, part):
        n = super()._name(name, part)
        while not name and n in self.m.names:
            n = super()._name(name, part)
        return n


def on_kit(ops):
    d = Draft(Limits(ops_per_call=1000, seconds=900))
    d.r = PlainKit("model")
    out = d.run(ops)
    return d.dumps(), d.ldr(), out


@pytest.mark.parametrize("name", BUILDS)
def test_recorded_builds_equal_the_kit(name):
    state, ldr, out = full_run(name)
    kstate, kldr, kout = on_kit(ops_of(name))
    assert out["results"] == kout["results"]
    assert out["log"] == kout["log"]
    assert state == kstate  # every pose to the last digit


@pytest.mark.parametrize("name", [b for b in BUILDS if recording(b)["ldr"]])
def test_recorded_builds_equal_the_scripts_own_model(name):
    """rooster and crab: the model the skill's own script made, without the hands anywhere in it."""
    assert full_run(name)[1].splitlines() == recording(name)["ldr"]


START = [{"op": "put", "part": "3036", "at": [0, 0, 0], "name": "floor"},
         {"op": "put", "part": "3005", "at": [2, 2, 1], "name": "post"},
         {"op": "attach", "part": "14419", "on": "floor", "near": [5, 4, 2], "name": "link"},
         {"op": "attach", "part": "22890", "on": "floor", "near": [3.5, 1.5, 2], "name": "ball"},
         {"op": "attach", "part": "48729b", "on": "floor", "near": [6.5, 4.5, 2], "name": "clipbar"},
         {"op": "put", "part": "3705", "at": [0, -3, 0], "name": "axle"},
         {"op": "put", "part": "3700", "at": [5, -3, 0], "name": "technic"},
         {"op": "put", "part": "30374", "at": [0, -5, 0], "name": "bar"}]
PARTS = ["3001", "3024", "3023b", "6141", "14418", "14419", "14417", "22890", "61252", "4085c", "2780", "3713", "4274",
         "3700", "48729b", "3937", "3938", "2540", "15712", "87994", "32062", "99207", "3070b", "54200"]


def random_ops(seed, n):
    """Searches of every kind at random places: many are refused, and the reasons must agree as well."""
    rnd = random.Random(seed)
    ops = []
    vec = lambda: rnd.choice([[0, 0, 1], [0, -1, 0], [1, 0, 0], [0, 0, -1], [rnd.uniform(-1, 1) for _ in range(3)]])  # noqa: E731
    for i in range(n):
        near = [round(rnd.uniform(-1, 8), 1), round(rnd.uniform(-5, 6), 1), round(rnd.uniform(0, 8), 1)]
        kind = rnd.choice(["attach"] * 6 + ["attach_pair", "reach", "chain", "standoff", "stack"])
        op = {"op": kind, "part": rnd.choice(PARTS), "near": near, "name": rnd.choice([None, f"n{i}"])}
        if rnd.random() < .7:
            op["aim"] = {"up": vec(), "front": vec()} if rnd.random() < .5 else {"up": vec()}
        if kind in ("attach", "attach_pair"):
            if rnd.random() < .3:
                op["must"] = {"up": vec()}
                op["must_deg"] = rnd.choice([0, 10, 45, 90])
            for k, v in (("step", rnd.choice([15, 45, 90, 180])), ("slides", [-.5, -.25, 0, .25, .5, 3]), ("flips", [True, False]),
                         ("max_err", rnd.choice([.5, 1.5])), ("tries", rnd.choice([1, 5, 200])), ("radius", rnd.choice([1, 2, 6]))):
                if rnd.random() < .3:
                    op[k] = v
            if kind == "attach" and rnd.random() < .3:
                op["swings"] = [-60, -30, 0, 30, 60]
        if kind == "reach":
            op["via"] = rnd.sample(["61252", "4085c", "15712", "6141", "14418", ["14419", "red"]], 2)
            op["n_first"] = 5
        if kind == "chain":
            op.pop("part")
            op["parts"] = [rnd.choice(PARTS) for _ in range(2)]
            op["beam"], op["per"], op["step"] = 4, 8, 45
        if kind == "standoff":
            op.pop("part"), op.pop("aim", None)
            op["on"], op["n"] = rnd.choice(["floor", "post", "link", "nowhere"]), rnd.choice([1, 2, 3])
        if kind == "stack":
            op.pop("near"), op.pop("aim", None)
            op["on"], op["dx"], op["dh"] = "floor", rnd.randrange(8), rnd.choice([0, 0, 1])
        ops.append(op)
        if rnd.random() < .1:
            ops.append({"op": "remove", "name": rnd.choice([f"n{rnd.randrange(i + 1)}", "ball", "floor" if rnd.random() < .05 else "post"])})
    return START + ops


class KitWithTheCheck(PlainKit):
    """The kit's own slow search, with the check's verdict in its collision test."""
    def _ncoll(self):
        return sum(not fits(a, b) for a, b in self.m.colliding_placements)


def one_op(d, op, robot):
    """What `op` gives on another robot that starts from the same model."""
    k = Draft(d.limits)
    k.r = robot("model")
    k._reset(list(d.r.m.names.items()), d.r._n)
    out = k.run([op])
    return out, k.state()["parts"], k


@pytest.mark.parametrize("seed", range(12))
def test_random_searches_equal_the_kit(seed):
    d = Draft(Limits(ops_per_call=1000, seconds=900))
    d.run(START)
    same = 0
    for op in random_ops(seed, 25)[len(START):]:
        old, old_parts, k = one_op(d, op, PlainKit)
        checked = one_op(d, op, KitWithTheCheck)[:2] if op["op"] in ("reach", "chain") else None
        before = check(d.ldr())["overlaps"]
        out = d.run([op])
        got = out, d.state()["parts"]
        if got == (old, old_parts):
            same += 1
        elif got != checked:  # reach and chain also weigh places on the way that the kit took and the check does not
            if d.ldr() == k.ldr():  # the same model: the kit slid there itself (its `_clear`), and the hands say why they moved
                assert "moved, because" in json.dumps(out), out
                assert check(d.ldr())["overlaps"] <= before
                continue
            assert check(k.ldr())["overlaps"] > before, op  # the kit's place was wrong
            text = json.dumps(out)
            assert "moved, because" in text or "Try " in text or op["op"] in ("reach", "chain", "attach_pair"), text
        assert check(d.ldr())["overlaps"] <= before
    assert same >= 15


@pytest.mark.parametrize("seed", range(6))
def test_ball_searches_equal_the_kit(seed):
    """Balls: many poses of equal or nearly equal score, where the order of ties decides."""
    rnd = random.Random(1000 + seed)
    ops = [{"op": "put", "part": "3036", "at": [0, 0, 0], "name": "floor"}]
    for i in range(6):
        ops.append({"op": "attach", "part": "22890", "on": "floor", "name": f"ball{i}", "near": [rnd.randrange(8), rnd.randrange(6), 2],
                    "aim": {"front": rnd.choice([[1, 0, 0], [0, 1, 0], [-1, 0, 0], [0, -1, 0]])}})
        free = [rnd.uniform(-1, 1) for _ in range(3)]
        op = {"op": "attach", "part": "14419", "on": f"ball{i}", "src": ["towball_socket"], "host_types": ["towball"], "tries": 300, "radius": 9,
              "near": [rnd.uniform(0, 8), rnd.uniform(0, 6), rnd.uniform(0, 9)], "aim": rnd.choice([{"up": [0, 0, 1]}, {"left": free}, {"left": free, "up": [0, 0, 1]}])}
        op.update(rnd.choice([{}, {"swings": [-60, -45, -10, 0, 5, 80]}, {"swings": list(range(-40, 41, 10)), "step": 15}, {"step": 30, "must": {"up": [0, 0, 1]}, "must_deg": 40}]))
        ops.append(op)
    state, _, out = on_kit(ops)
    d = Draft(Limits(ops_per_call=1000, seconds=900))
    got = d.run(ops)
    assert got["log"] == out["log"] and got["results"] == out["results"]
    assert d.dumps() == state
    assert any("(ball" in x for x in got["log"]) or seed == 1  # with seed 1 the plates now sit so that no ball fits: the kit lets a touch at a joint pass, as the check does


def test_kept_fields_equal_a_fresh_look():
    """The used connectors and collisions that are kept part by part are those of the whole model: of every part whose
    use the hands know (an old part's use is worked out only when a search reaches it), and of all once free() is asked
    for every part."""
    d = Draft(Limits(ops_per_call=1000, seconds=900))
    for op in random_ops(99, 40):
        d.run([op])
        d.r._sync()
        known = {c for i, p in enumerate(d.r._seen) if i >= d.r._base or d.r._state[i] == 2 for c in d.r._conns(p)}
        assert d.r._used == set(d.r.m._mating.connectors) & known
    d.r.free()
    assert d.r._used == set(d.r.m._mating.connectors)


def test_listed_connectors_have_one_order():
    """2,666 parts have connectors at one spot with different directions; the kit's own list left their order open."""
    from hands.engine import _exact
    conns = listed("10677")
    assert [_exact(c) for c in conns] == [_exact(c) for c in listed("10677")]
    keys = [(c.type.name, _exact(c)) for c in conns]
    assert len(set(keys)) == len(keys)
