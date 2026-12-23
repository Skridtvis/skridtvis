"""The regional cold load: a draft read back builds its connectors, and works out which are in use, only for the
parts a query can reach (hands/engine.py, `Hands._ready`). Held here to the eager way, `Hands.LAZY = False`, which builds
every part at the cold load as before: the same results op by op, and after every op the same connectors in use on
every part whose use the lazy hands know. Each test names the fault it is there to catch."""
import random

import pytest
from conftest import BUILDS, full_run, ops_of
from test_engine import PARTS, START, random_ops

from hands import Draft, Limits

L = Limits(ops_per_call=1000, seconds=900, op_seconds=900, parts=2000)


def _known(h):
    """(the parts whose use the hands know, {(part, connector)} of the connectors in use among them), by index."""
    h._sync()
    known = [i for i in range(len(h._seen)) if i >= h._base or h._state[i] == 2]
    used = {(i, k) for i in known for k, c in enumerate(h._conns(h._seen[i])) if c in h._used}
    assert len(used) == len(h._used), "a connector of a part whose use is not known is counted as in use"
    return known, used


def _agree(lazy, eager):
    """The lazy hands know a part's use only as the eager ones know it; returns how many parts they know."""
    known, used = _known(lazy)
    everything, truth = _known(eager)
    assert len(everything) == len(eager._seen)
    keep = set(known)
    assert used == {(i, k) for i, k in truth if i in keep}
    return len(known)


def _side_by_side(calls, limits=L):
    """Each call read back from the stored draft twice, lazily and eagerly, its ops sent one by one: the same results,
    the same parts in use after every op (and after every refusal, undo and removal), the same stored draft.
    A call is a list of ops or {"undo": n, "ops": [...]}. Returns (stored draft, results)."""
    data, out = Draft(limits).dumps(), []
    for call in calls:
        undo, ops = (call.get("undo", 0), call["ops"]) if isinstance(call, dict) else (0, call)
        lazy, eager = Draft.loads(data, limits), Draft.loads(data, limits)
        eager.r.LAZY = False
        if undo:
            assert lazy.undo(undo) == eager.undo(undo)
            _agree(lazy.r, eager.r)
        for op in ops:
            a, b = lazy.run([op]), eager.run([op])
            assert a == b, op
            _agree(lazy.r, eager.r)
            out += a["results"]
        data = lazy.dumps()
        assert data == eager.dumps()
    return data, out


def _cut(ops, n):
    return [ops[round(len(ops) * k / n):round(len(ops) * (k + 1) / n)] for k in range(n)]


# ---------------------------------------------------------------- 5. the invariant, on the recorded builds
@pytest.mark.parametrize("calls", [20, "each op"])
@pytest.mark.parametrize("name", BUILDS)
def test_lazy_use_equals_eager_use_after_every_op(name, calls):
    """Every recorded build in 20 calls and one op a call. Catches any fault below that changes a part's use."""
    ops = ops_of(name)
    data, _ = _side_by_side(_cut(ops, 20) if calls == 20 else [[op] for op in ops])
    assert data == full_run(name)[0]


def _ball_ops(seed):
    """Ball joints (turned to any angle, not on the grid), as test_engine's ball searches."""
    rnd = random.Random(1000 + seed)
    ops = [{"op": "put", "part": "3036", "at": [0, 0, 0], "name": "floor"}]
    for i in range(4):
        ops.append({"op": "attach", "part": "22890", "on": "floor", "name": f"ball{i}", "near": [rnd.randrange(8), rnd.randrange(6), 2]})
        ops.append({"op": "attach", "part": "14419", "on": f"ball{i}", "src": ["towball_socket"], "host_types": ["towball"], "tries": 300,
                    "radius": 9, "near": [rnd.uniform(0, 8), rnd.uniform(0, 6), rnd.uniform(0, 9)], "swings": [-45, -10, 5, 80]})
        ops.append({"op": "attach", "part": rnd.choice(["3024", "4085c", "6141"]), "near": [rnd.uniform(0, 8), rnd.uniform(0, 6), rnd.uniform(2, 9)], "radius": 4})
    return ops


@pytest.mark.parametrize("seed", range(6))
def test_lazy_equals_eager_through_undo_remove_and_refusals(seed):
    """Random searches and ball searches, cut in calls, with call-level undo, removal of an old part (the reset path),
    removal of a new one (the rollback path) and refused ops on old and new parts."""
    rnd = random.Random(seed)
    ops = (random_ops(seed, 30) if seed % 2 == 0 else START + _ball_ops(seed))
    calls = [list(c) for c in _cut(ops, 4)]
    for c in calls[1:]:
        c.insert(rnd.randrange(len(c) + 1), {"op": "attach", "part": "3001", "on": "floor", "near": [50, 0, 0]})  # refused
        c.insert(rnd.randrange(len(c) + 1), {"op": "attach", "part": rnd.choice(PARTS), "near": [rnd.uniform(0, 8), rnd.uniform(0, 6), 2], "radius": 2})
    calls[2] = [{"op": "remove", "name": "post"}, *calls[2]]  # an old part goes: the reset path
    calls[3] = {"undo": 2, "ops": [*calls[3], {"op": "put", "part": "3001", "at": [9, 9, 0], "name": "late"}, {"op": "remove", "name": "late"}]}
    calls.append({"undo": 3, "ops": [{"op": "attach", "part": "3024", "on": "floor", "near": [1, 1, 2]}]})
    _side_by_side(calls)


# ---------------------------------------------------------------- 1. the region too small
AXLE = [{"op": "put", "part": "3700", "at": [0, 0, 0], "name": "brick"},
        {"op": "attach", "part": "3708", "on": "brick", "src": ["axle"], "host_types": ["pin_hole"], "slides": [5.5], "name": "axle"},
        {"op": "put", "part": "4085c", "at": [4, 3, 0], "name": "clip"},
        {"op": "attach", "part": "87994", "on": "clip", "src": ["bar"], "host_types": ["clip"], "slides": [1.25], "name": "bar"}]


def test_a_hole_held_by_the_far_end_of_a_long_axle_stays_in_use():
    """A 12-long axle through a Technic brick's hole, its point 5.5 studs away, and a 3-long bar held in a clip by its
    end. Read back, a search names the brick: its hole is in use, by a part whose box is far beyond the tolerance but
    within the axle's reach. Fault caught: the region of partners without the parts' reach (or without the pad)."""
    data, _ = _side_by_side([AXLE])
    lazy = Draft.loads(data, L)
    out = lazy.run([{"op": "attach", "part": "3673", "on": "brick", "host_types": ["pin_hole"], "near": [0, 0, 2]},
                    {"op": "attach", "part": "4085c", "on": "clip", "host_types": ["clip"], "near": [4.5, 3.5, 1]}])
    assert [r["ok"] for r in out["results"]] == [False, False]
    assert all("no free compatible connector" in r["error"] for r in out["results"])
    assert ("brick", "pin_hole") not in [(n, c.type.name) for n, c in lazy.r.free("brick")]
    _side_by_side([AXLE, [{"op": "attach", "part": "3673", "on": "brick", "host_types": ["pin_hole"], "near": [0, 0, 2]},
                          {"op": "attach", "part": "3673", "near": [1, 2, 2], "radius": 1}]])


# ---------------------------------------------------------------- 2. the use of a part left unknown
STACKED = [{"op": "put", "part": "3001", "at": [0, 0, 0], "name": "x"},
           {"op": "put", "part": "3001", "at": [0, 0, 3], "name": "w"},
           {"op": "put", "part": "3001", "at": [20, 0, 0], "name": "far"},
           {"op": "put", "part": "3001", "at": [0, 0, 6], "name": "v"}]


def test_a_part_built_beside_a_search_is_not_taken_as_known():
    """x, w on it, v on w. A search on x builds w (w can hold x's studs) without working out w's own use, which needs v;
    the next search names w, whose studs and antistuds are all held. Fault caught: a part built for a neighbour's sake taken
    as known (state 1 read as 2)."""
    _, out = _side_by_side([STACKED, [{"op": "attach", "part": "3001", "on": "x", "near": [2, 1, -3]},
                                      {"op": "attach", "part": "3001", "on": "w", "near": [2, 1, 3]}]])
    assert out[4]["ok"] is True and out[5]["ok"] is False


# ---------------------------------------------------------------- 3. the scan before the region is known
def test_a_new_part_is_compared_only_with_parts_whose_use_is_known():
    """In the next call: z put where w is (put checks nothing), a search elsewhere (z is compared with x and w), a
    search on x, z removed again (its own connectors taken back), a refused op, and undo in the call after. x's studs
    held by w must stay in use. Fault caught: the new part compared before the region's use is worked out."""
    _side_by_side([STACKED,
                   [{"op": "put", "part": "3001", "at": [0, 0, 3], "name": "z"},
                    {"op": "attach", "part": "3001", "on": "far", "near": [22, 1, 3]},
                    {"op": "attach", "part": "3001", "on": "x", "near": [2, 1, -3]},
                    {"op": "remove", "name": "z"},
                    {"op": "attach", "part": "3001", "on": "x", "near": [2, 1, 3], "radius": 1},
                    {"op": "attach", "part": "3001", "on": "nobody", "near": [0, 0, 0]}],
                   {"undo": 2, "ops": [{"op": "attach", "part": "3001", "on": "x", "near": [2, 1, 3], "radius": 1}]}])


# ---------------------------------------------------------------- 4. the order of the hosts
def test_hosts_are_listed_in_the_models_order_not_in_the_order_they_were_built():
    """a and b mirror each other about the search point, so a brick that bridges them is found on both at the same
    score; the first host in the model's order, a, names the joint. b was built first (a refused search on it).
    Fault caught: the hosts walked in the order their use became known."""
    _, out = _side_by_side([[{"op": "put", "part": "3001", "at": [0, 0, 0], "name": "a"},
                             {"op": "put", "part": "3001", "at": [6, 0, 0], "name": "b"}],
                            [{"op": "attach", "part": "3001", "on": "b", "near": [8, 1, 30], "radius": 0.1},
                             {"op": "attach", "part": "3001", "near": [5, 1, 4.5], "name": "bridge"}]])
    assert out[2]["ok"] is False and out[3]["ok"] is True
    d = Draft.loads(_side_by_side([[{"op": "put", "part": "3001", "at": [0, 0, 0], "name": "a"},
                                    {"op": "put", "part": "3001", "at": [6, 0, 0], "name": "b"}]])[0], L)
    d.run([{"op": "attach", "part": "3001", "on": "b", "near": [8, 1, 30], "radius": 0.1}])
    log = d.run([{"op": "attach", "part": "3001", "near": [5, 1, 4.5], "name": "bridge"}])["log"]
    assert log[0].startswith("bridge: antistud on a's stud"), log


# ---------------------------------------------------------------- 6. the saving, counted
def test_a_cold_load_builds_only_what_the_search_reaches():
    """1,000 parts read back, one attach near a corner of the top: connectors are built for under a tenth of the parts
    (eagerly: all 1,000; the new part is built at the next look). Fails when that is undone."""
    ops, h, k = [], 0, 0
    while len(ops) < 1000:  # courses of 5 x 5 bricks 2 x 4, every other one shifted, every fourth plates (lane grown/1000)
        part, high = ("3020", 1) if k % 4 == 3 else ("3001", 3)
        ops += [{"op": "put", "part": part, "at": [4 * i + 2 * (k % 2), 2 * j, h]} for j in range(5) for i in range(5)][:1000 - len(ops)]
        h, k = h + high, k + 1
    d = Draft(L)
    d.run(ops)
    data = d.dumps()
    one = [{"op": "attach", "part": "3001", "near": [0, 0, h + 1.75], "aim": {"up": [0, 0, 1]}, "name": "corner"}]
    lazy, eager = Draft.loads(data, L), Draft.loads(data, L)
    eager.r.LAZY = False
    got = lazy.run(one)
    assert got == eager.run(one) and got["results"][0]["ok"]
    built = sum("connectors" in vars(p) for p in lazy.r.m._placements)
    assert 0 < built < 100, built
    assert sum("connectors" in vars(p) for p in eager.r.m._placements[:1000]) == 1000


# ---------------------------------------------------------------- 7. borders
def test_connector_boxes_hold_every_connector():
    """Every connector the SDK places lies inside its part's box as worked out without placing it, on every recorded
    build and on parts turned off the grid; the pad is what holds the last digits (numpy and the SDK round apart by
    about 4e-15 studs). Fault caught: the pad left out."""
    import numpy as np
    import robot as kit
    from hands.engine import _connector_boxes
    drafts = [full_run(name)[0] for name in BUILDS]
    drafts.append(_side_by_side([[{"op": "turn", "part": p, "up": u, "front": f, "at": [1, 2, 1]} for p, u, f in
                                  (("3700", [1, 1, 0.3], [0, 0.3, -1]), ("87994", [0.2, 1, 0.1], "up"), ("22890", [1, -0.4, 0.7], [0, 1, 0.5]),
                                   ("3708", [0.3, 0.1, 1], [1, 0, -0.3]), ("4085c", [-1, 0.2, 0.2], [0.2, 1, 0]))]])[0])
    for data in drafts:
        placed = Draft.loads(data, L).r.m._placements
        lo, hi, reach = _connector_boxes(placed)
        for i, p in enumerate(placed):
            at = np.array([kit._studs(c.position) for c in p.connectors]).reshape(-1, 3)
            assert (at >= lo[i]).all() and (at <= hi[i]).all(), (i, p.content.ldraw_id)
            assert all(max(float(c.length), 0.2) <= reach[i] for c in p.connectors)


@pytest.mark.parametrize("off", [0.0, 1e-9, -1e-9, 5e-5, -5e-5])
def test_a_host_connector_at_the_edge_of_the_radius(off):
    """A stud of x lies 3 studs from `near` (radius 3), plus or minus a little; the region's pad must not decide."""
    _side_by_side([[{"op": "put", "part": "3001", "at": [0, 0, 0], "name": "x"},
                    {"op": "put", "part": "3001", "at": [-8, 0, 0], "name": "y"}],
                   [{"op": "attach", "part": "3024", "near": [3.5 + 3 + off, 0.5, 3], "radius": 3},
                    {"op": "attach", "part": "3024", "near": [0.5 - 3 - off, 1.5, 3], "radius": 3}]])


@pytest.mark.parametrize("gap", [0.4199, 0.42, 0.4202, 0.4203, 0.42031])
def test_parts_at_the_edge_of_the_partner_bound(gap):
    """Two bricks whose nearest studs lie at the bound of the partner search apart (reach 0.2 + 0.2 + 0.02, plus the pad
    once in the bound and once on each box: 0.4203), just inside and just outside, and a clip with a long bar on one."""
    _side_by_side([[{"op": "put", "part": "3001", "at": [0, 0, 0], "name": "x"},
                    {"op": "turn", "part": "3001", "up": "up", "front": "front", "at": [3 + gap, 0, 0], "name": "y"},
                    {"op": "attach", "part": "4085c", "on": "x", "near": [3.5, 0.5, 3], "name": "clip"},
                    {"op": "attach", "part": "87994", "on": "clip", "src": ["bar"], "host_types": ["clip"], "name": "bar"}],
                   [{"op": "attach", "part": "3024", "on": "y", "near": [4.5, 0.5, 3]},
                    {"op": "attach", "part": "4085c", "near": [4, 1, 4], "radius": 2}]])


def test_turned_parts_off_the_grid():
    """Parts turned to vectors off the grid, read back: their connector boxes are worked out from the turn."""
    _side_by_side([[{"op": "put", "part": "3036", "at": [0, 0, 0], "name": "floor"},
                    {"op": "turn", "part": "3700", "up": [1, 1, 0.3], "front": [0, 0.3, -1], "at": [2, 2, 1], "name": "t1"},
                    {"op": "turn", "part": "87994", "up": [0.2, 1, 0.1], "front": "up", "at": [4, 3, 2], "name": "t2"},
                    {"op": "turn", "part": "22890", "up": [1, -0.4, 0.7], "front": [0, 1, 0.5], "at": [1, 4, 1], "name": "t3"}],
                   [{"op": "attach", "part": "3673", "near": [3, 3, 3], "radius": 4},
                    {"op": "attach", "part": "4085c", "near": [4, 3, 4], "radius": 4},
                    {"op": "attach", "part": "14419", "on": "t3", "src": ["towball_socket"], "host_types": ["towball"], "near": [1, 4, 4], "radius": 9}]])


def test_an_old_part_removed_then_a_search():
    """An old part goes (every kept field starts again from the model), then searches by host and by place."""
    _side_by_side([STACKED, [{"op": "remove", "name": "x"},
                             {"op": "attach", "part": "3001", "on": "w", "near": [2, 1, 3]},
                             {"op": "attach", "part": "3001", "near": [1, 1, 0], "radius": 3}],
                   [{"op": "remove", "name": "far"}, {"op": "attach", "part": "3024", "near": [1, 1, 6]}]])


# ---------------------------------------------------------------- 6. answer-level cases (the tester's planted faults)
def _answers(calls):
    """Like _side_by_side but compares only what a caller sees: every op's answer, lazy against eager, one op at a time."""
    data, out = Draft(L).dumps(), []
    for ops in calls:
        lazy, eager = Draft.loads(data, L), Draft.loads(data, L)
        eager.r.LAZY = False
        for op in ops:
            a, b = lazy.run([op]), eager.run([op])
            assert a == b, op
            out.append(a["results"][0])
        data = eager.dumps()
    return out


_ROW = [{"op": "put", "part": "3001", "at": [10 * k, 0, 0], "name": n} for k, n in enumerate("ABCD")]


def test_the_pools_do_not_survive_a_reset_in_an_answer():
    """Fault: `_reset_tracking` keeps `_pools`. An old part removed mid-call shifts every base index; a region tuple seen
    before then names other parts, and a stud of C is taken as covered by the part built on B: the answer to an attach on
    C's studs changes from the plain refusal to a collision."""
    h = Draft(L)
    h.run(_ROW)
    data = h.dumps()
    lazy, eager = Draft.loads(data, L), Draft.loads(data, L)
    eager.r.LAZY = False
    for op in [{"op": "attach", "part": "3001", "on": "B", "near": [11, 1, 3], "name": "b2"},
               {"op": "attach", "part": "3024", "on": "D", "near": [30.5, 0.5, 3]},
               {"op": "remove", "name": "A"},
               {"op": "attach", "part": "3001", "on": "C", "near": [21, 1, 3], "name": "c2"}]:
        assert lazy.run([op]) == eager.run([op]), op
    answers = []
    for x in (20.5, 21.5, 20.5, 21.5):
        for y in (0.5, 1.5):
            op = {"op": "attach", "part": "3024", "on": "C", "near": [x, y, 3], "radius": 0.3}
            a, b = lazy.run([op]), eager.run([op])
            assert a == b, op
            answers.append(a["results"][0].get("error", "ok"))
    assert any("no free compatible connector" in e for e in answers), answers  # the hidden studs refuse plainly
    assert not any("collides" in e for e in answers), answers


def test_a_region_keeps_the_reach_of_the_old_part_in_an_answer():
    """Fault: the incremental region is the new part's reach only, without the old parts' own reach. A bush slid onto the
    far end of an old 12-long axle (its one connector is at the middle): the refusal for what goes into the bush changes
    from 'no free compatible connector' to 'collides'."""
    out = _answers([[{"op": "put", "part": "3036", "at": [0, 0, 0], "name": "floor"},
                     {"op": "turn", "part": "3708", "up": "up", "front": "front", "at": [0, 3, 2], "name": "axle"}],
                    [{"op": "attach", "part": "3713", "on": "axle", "src": ["axle_hole"], "host_types": ["axle"], "slides": [5.0], "name": "bush"},
                     {"op": "attach", "part": "32062", "on": "bush", "host_types": ["axle_hole"], "name": "probe"},
                     {"op": "attach", "part": "3713", "on": "axle", "src": ["axle_hole"], "host_types": ["axle"], "slides": [5.0], "name": "bush2"}]])
    assert out[2]["ok"] and out[2]["names"] == ["bush"]
    assert not out[3]["ok"] and "no free compatible connector on bush" in out[3]["error"], out[3]
    assert not out[4]["ok"] and "collides or is" in out[4]["error"], out[4]


# A stud exactly `radius` from `near` (to within 1e-14), on a turned part read back cold: the host search must keep it.
_EDGE = [
    ('{"format":1,"sdk":"0.1.0","kit":"model-skills 0.2.0","n":0,"parts":[["x","3024","LIGHT_BLUISH_GRAY",[0.016515471499,0.659616460045,0.751420897259,-0.9998636103,0.010895362861,0.012411763249,0.0,-0.751523397311,0.659706437209],[29.515665216471948,47.97442684355947,19.778179889740645]]],"journal":[{"op":{"op":"turn","part":"3024","up":[0.934420547218725,0.015434501022632219,0.8203701178775067],"front":"up","at":[29.17759925069973,47.469047356979004,58.395135422583714],"name":"x"},"n":0,"add":1}]}',
     [30.31623357537555, 47.97939154885907, 59.99424610643093], 0.5),
    ('{"format":1,"sdk":"0.1.0","kit":"model-skills 0.2.0","n":0,"parts":[["x","3666","LIGHT_BLUISH_GRAY",[0.406155690624,0.137572300462,0.903388851558,-0.913803893061,0.061146350031,0.401526548194,-0.0,-0.988602541987,0.150549041766],[6.100400072709835,37.14531110730222,7.034666765082589]]],"journal":[{"op":{"op":"turn","part":"3666","up":[0.6091389690280709,0.2707421806039103,0.10151253021450146],"front":"up","at":[4.8131468506063015,34.37332625310343,19.868247117763815],"name":"x"},"n":0,"add":1}]}',
     [7.977144839893035, 35.02141199392732, 21.254549337013763], 0.5),
    ('{"format":1,"sdk":"0.1.0","kit":"model-skills 0.2.0","n":0,"parts":[["x","3034","LIGHT_BLUISH_GRAY",[0.789277116067,-0.008539646325,0.613977775244,-0.614037160156,-0.010976774471,0.789200783305,0.0,-0.999903287755,-0.013907377077],[-11.57062710669253,-38.83936794119568,9.372946168895114]]],"journal":[{"op":{"op":"turn","part":"3034","up":[0.43919534620270295,0.5645372279306236,-0.009948332881384303],"front":"up","at":[-14.73627521728644,-41.30649335629158,25.605172910221818],"name":"x"},"n":0,"add":1}]}',
     [-8.05829626719793, -40.66732930118418, 29.35481023930209], 0.5),
]


@pytest.mark.parametrize("state, near, radius", _EDGE)
def test_a_stud_exactly_radius_from_near_is_placed_not_refused(state, near, radius):
    """Fault: PAD = 0. The box test then leaves out the part whose stud lies at the radius border up to float drift, and
    a placement the eager hands make turns into a refusal."""
    lazy, eager = Draft.loads(state.encode(), L), Draft.loads(state.encode(), L)
    eager.r.LAZY = False
    op = {"op": "attach", "part": "3024", "near": near, "radius": radius, "name": "probe"}
    a, b = lazy.run([op]), eager.run([op])
    assert a == b
    assert a["results"][0]["ok"], a["results"][0]
    assert lazy.dumps() == eager.dumps()
