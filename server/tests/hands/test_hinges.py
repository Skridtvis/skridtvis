"""Doors, gates and panes that had no joint in the part data (kit/own_places.py), and attach trying the hinge first."""
import numpy as np
import pytest

import hands  # noqa: F401  (loads the kit)
import robot as kit
from check import check
from hands.draft import Draft
from hands.engine import Hands

TILT = -41.424  # the roof window 60806 leans by this


def rot(deg, ax=1):
    c, s = np.cos(np.radians(deg)), np.sin(np.radians(deg))
    return np.array([[[1, 0, 0], [0, c, -s], [0, s, c]], [[c, 0, s], [0, 1, 0], [-s, 0, c]], [[c, -s, 0], [s, c, 0], [0, 0, 1]]][ax])


def model(frame, part, axis, own, R):
    """The frame at the zero point and the part turned by R, its own point `own` standing at `axis` (LDraw's frame and units)."""
    at = np.array(axis, float) - R @ np.array(own, float)
    line = lambda c, p, x, M: f"1 {c} " + " ".join(f"{v:.6f}" for v in [*x, *np.array(M).flatten()]) + f" {p}.dat"  # noqa: E731
    return "0 test\n" + line(1, frame, (0, 0, 0), np.eye(3)) + "\n" + line(4, part, at, R) + "\n"


def stands(*a):
    r = check(model(*a))
    return r["verdict"] == "passed" and r["groups"]["count"] == 1


# part, frame, a point of the part's axis, where it stands, the frame's lean, the turn that is shut, open to, past the stop (None: it turns all round),
# the way about (1: about the upright axis, 0: about the level one), and a step of 2 LDU beside the place that has to fail
SHUT = [
    *(("7930", "3579", (0, 42, 0), (x, 46, z), 0, 0 if x < 0 else 180, (1 if z < 0 else -1) * (1 if x < 0 else -1) * 90, 20, 1, (2, 0, 0))
      for x in (-24, 24) for z in (-6, -4, 4, 6)),
    *((g, b, (0, 22, 0), (0, 22, 0), 0, 0, 90, None, 1, (2, 0, 0)) for g in ("3186", "3358") for b in ("3187", "3359")),
    ("6155", "6154", (0, 0, 0), (0, 12.25, 7.25), 0, 180, 110, 15, 0, (0, 2, 0)),
    *((w, f, (0, 30, 0), (x, *yz), lean, 0 if x < 0 or w != "60614" else 180, 90 * turn, 20, 1, (2, 0, 0))
      for f, yz, lean in (("60598", (34, -15), 0), ("60806", (31, -30.85), TILT))
      for w, x, turn in (("60607", -32, -1), ("60607", 32, 1), ("60608", -32, -1), ("60608", 32, 1), ("60614", -32, 1), ("60614", 32, -1))),
    *(("40241", "40242", (0, 24.01, 0), (x, 95.87, 13), 0, 0 if x < 0 else 180, -90 if x < 0 else 90, None, 1, (2, 0, 0)) for x in (-49.95, 49.95)),
]
SWING = [s for s in SHUT if s[1] != "40242"]


def turned(s, deg):
    part, frame, own, at, lean, shut, _, _, ax, _ = s
    return frame, part, at, own, rot(lean, 0) @ rot(deg, ax) @ rot(shut)


@pytest.mark.parametrize("s", SWING, ids=lambda s: f"{s[0]}-in-{s[1]}-{s[3][0]:g}-{s[3][2]:g}")
def test_shut_half_open_and_open(s):
    for share in (0, .5, 1):
        assert stands(*turned(s, share * s[6])), share


@pytest.mark.parametrize("s", [s for s in SWING if s[7]], ids=lambda s: f"{s[0]}-in-{s[1]}-{s[3][0]:g}-{s[3][2]:g}")
def test_past_the_stop_it_fails(s):
    past = s[6] + s[7] * (1 if s[6] > 0 else -1)
    assert check(model(*turned(s, past)))["verdict"] == "failed"
    assert check(model(*turned(s, -s[7] * (1 if s[6] > 0 else -1))))["verdict"] == "failed"


@pytest.mark.parametrize("s", SWING, ids=lambda s: f"{s[0]}-in-{s[1]}-{s[3][0]:g}-{s[3][2]:g}")
def test_beside_its_place_it_fails(s):
    frame, part, at, own, R = turned(s, s[6] / 2)
    for sign in (1, -1):
        assert not stands(frame, part, np.array(at) + sign * np.array(s[9]), own, R)


def test_the_castle_door():
    """40241 in 40242: the tip of each peg is drawn .16 LDU into its dimple, which the check knows as the rub of a hinge. 64390 is drawn without the
    slots for the pegs, 7.6 LDU into them, so it has no joint."""
    for x, shut in ((-49.95, 0), (49.95, 180)):
        for d in (0, -45, -90) if x < 0 else (0, 45, 90):
            assert stands("40242", "40241", (x, 95.87, 13), (0, 24.01, 0), rot(d + shut)), (x, d)
        for d in (30, 90) if x < 0 else (-30, -90):
            assert check(model("40242", "40241", (x, 95.87, 13), (0, 24.01, 0), rot(d + shut)))["verdict"] == "failed"
        for by in ((2, 0, 0), (0, 2, 0), (0, 0, 2)):
            assert not stands("40242", "40241", np.array((x, 95.87, 13)) + by, (0, 24.01, 0), rot(shut))
    assert not any(c.type.name.startswith("hinge") for c in kit.el("64390").connectors)


PANES = [("57895", "60596"), ("92589", "60596"), ("5032", "60596"), ("60601", "61345")]


@pytest.mark.parametrize("part, frame", PANES)
def test_a_pane_sits_and_beside_its_place_it_does_not(part, frame):
    names = ("A", "B") if frame == "61345" else ("A",)
    d = Draft()
    out = d.run([{"op": "put", "part": frame, "at": [0, 0, 0], "name": "F"}, *({"op": "attach", "part": part, "on": "F", "name": n} for n in names)])
    assert out["ok"], out["log"]
    lines = d.ldr().splitlines()
    got = check("\n".join(lines))
    assert got["verdict"] == "passed" and got["groups"]["count"] == 1
    k = next(i for i, l in enumerate(lines) if l.startswith("1 ") and l.endswith(f"{part}.dat"))
    for i, by in ((2, 2), (2, -2), (4, 2), (4, -2)):
        w = lines[k].split()
        w[i] = str(float(w[i]) + by)
        got = check("\n".join([*lines[:k], " ".join(w), *lines[k + 1:]]))
        assert got["verdict"] != "passed" or got["groups"]["count"] > 1, (i, by)


def test_a_pane_in_61345_no_longer_stands_in_front_of_the_middle():
    assert [round(20 * float(c.position.to_stud_units().x)) for c in kit.el("61345").connectors if c.type.name == "frame_slot"] in ([-20, 20], [20, -20])


# ---------------------------------------------------------------- the hinge first
# part/frame: the pairs of 2026-12-23, and every other pair that a trial of 179 found to hang by its hinge
HANG = [tuple(p.split("/")) for p in """
    7930/3579 3186/3187 3186/3359 3358/3187 3358/3359 6155/6154 40241/40242 60607/60598 60607/60806 60608/60598 60608/60806 60614/60598 60614/60806
    57895/60596 92589/60596 5032/60596 60601/61345 60616b/60596 60616b/30179 60616b/60599 60616b/28327 60616b/35103 60616a/60596 60616a/30179
    60616a/60599 60616a/28327 60616a/35103 60621/60596 60621/30179 60621/60599 60621/28327 60621/35103 60623/60596 60623/30179 60623/60599 60623/28327
    60623/35103 60797c01/60596 60797c01/30179 60797c01/60599 60797c01/28327 60797c01/35103 30178c01/60596 30178c01/30179 30178c01/60599 30178c01/28327
    30178c01/35103 79730/60596 79730/30179 79730/60599 79730/28327 79730/35103 60614/60594 60614/15627 6546/6556 6546/3853 80683/80400a 80683/42205
    2554/3581 6105/3581 33216/33227 2400/3581 30223/3581 3644/3581 102/22 6078/3581 24054/15626 4131/4130 671/670 u9371/u9370 30102/30101 30102/40253
    40249/40253 722/721 3854/3853 3854/6556 2529/3853 146/3853 60607/60594 60608/60594 60608/15627 30045/30044 30046/30044 4133/4132 3855b/3853
    3855b/4033 3855b/6556 3855b/2443 4034/4033 86210/60594 86210/60598 86210/60806 86210/15627 4448/4447 4448/4741 295/294 2348b/2349a 2348b/2349b
    3762/3761 7757/6798 42509/42205 3856/3853 3856/6556 3582/3581 94161/30044 791/3761 30042/30041 4346/4345a 4346/4345b 4533/4532 4533/92410
    4533/79730 4535/4534 2043/2042 6196/6197 2657/2656 838/837 838/839 4218b/4218b 4219b/4218b
""".split()]


@pytest.mark.parametrize("part, frame", HANG)
@pytest.mark.parametrize("make", (Hands, kit.Robot), ids=("hands", "kit"))
def test_attach_takes_the_hinge(part, frame, make):
    r = make("t")
    r.base(frame, "white", name="F")
    r.attach(part, "red", on="F", name="D")
    assert kit._hinge(r.log[-1].split(": ")[1].split(" on ")[0]), r.log[-1]


def two(make, **how):
    r = make("t")
    r.base("60596", "white", name="F")
    r.attach("60616a", "red", on="F", name="D", **how)
    return r.log[-1].split(": ")[1].split(" on ")[0]


@pytest.mark.parametrize("make", (Hands, kit.Robot), ids=("hands", "kit"))
def test_a_named_joint_wins_and_a_near_that_means_another_place(make):
    r = make("t")
    r.base("60596", "white", name="F")
    r.attach("60616a", "red", on="F", name="D", src=["open_stud"])
    at = r.where("D")["center"]
    assert "hinge" not in r.log[-1] and "hinge" in two(make)
    assert "hinge" not in two(make, host_types=["antistud"]) and "hinge" not in two(make, near=at)
    assert "hinge" in two(make, near=[2, .5, 9])       # the middle of the frame


@pytest.mark.parametrize("make", (Hands, kit.Robot), ids=("hands", "kit"))
def test_the_decision_never_asks_itself_again(make, monkeypatch):
    """The words of a refusal search without a named joint: such a search inside the decision must not start the decision anew."""
    asked = []

    def again(self, part, on, near, aim, how, mine, rest):
        asked.append(1)
        assert len(asked) < 3
        self.attach(part, on=on, dry=True)
    monkeypatch.setattr(make, "_nearest_kind", again)
    two(make)
    assert len(asked) == 1
