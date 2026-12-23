"""The milder answer for a model that a person brings (`brought`, kit/known_joints/brought.py): one source for both checks, off unless it is asked for,
out of reach for a build, and the same answer from both."""
import asyncio
import json
import re
import subprocess
import sys
import time
from types import SimpleNamespace

import numpy as np
import pytest

from check import check
from conftest import ROOT
from kit_path import KIT
import hands  # noqa: F401  (loads the kit)
import checks
from known_joints import brought

I = "1 0 0 0 1 0 0 0 1"


def line(part, x=0, y=0, z=0, turn=I):
    return f"1 4 {x} {y} {z} {turn} {part}.dat\n"


BASE = line("3001")
SUNK = {down: BASE + line("3001", 0, -24 + down) for down in (0, 1, 2, 3, 10)}      # a brick pushed down on another
BARS = {off: line("30374") + line("30374", 0, 0, off, "0 -1 0 1 0 0 0 0 1") for off in (0, 6)}   # two bars across each other, and further apart
HAIR = line("92198p04", 0, 0, 0) + line("93352", 0, 0, -3)                             # hair pushed 3 LDU back on a head: joined, and an overlap
TWICE = BASE + line("3001", 0, -24) + line("3001", 0, -24)


def kit(text, folder, milder=True):
    f = folder / "m.ldr"
    f.write_text(text)
    m = checks.Model.load(str(f))
    return m.bring() if milder else m


def both(text, folder):
    """The failing and the small overlaps of both checks, by line, and their groups."""
    k, h = kit(text, folder), check(text, {"reasons": None}, True)
    at = lambda s: tuple(sorted(int(n) for n in re.findall(r"at line (\d+)", s)))  # noqa: E731
    mine = tuple(sorted(tuple(sorted((p.i + 1, p.j + 1))) for p in k.places if p.fails is bad) for bad in (True, False))
    its = (sorted(at(r["detail"]) for r in h["reasons"] if r["code"] == "overlap"), sorted(at(x["detail"]) for x in h["look"]["list"]))
    return mine, its, k, h


def test_there_is_one_source():
    assert sys.modules["check"].bring is brought
    for f in [*(ROOT / "check").glob("*.py"), *(ROOT / "server").glob("*.py"), KIT / "checks" / "__init__.py"]:
        text = f.read_text()
        assert "2.5 LDU" not in text and not re.search(r"\b(DEEP|SHARE|STUDIO)\s*=", text), f.name
    assert (brought.DEEP, brought.SHARE, brought.LISTED) == (2.5, 0.2, 40)


@pytest.mark.parametrize("text, fails", [(SUNK[0], None), (SUNK[1], False), (SUNK[2], False), (SUNK[3], False), (SUNK[10], True), (BARS[6], False), (BARS[0], True), (HAIR, False)],
                         ids=["fits", "sunk 1", "sunk 2", "sunk 3", "sunk 10", "bars touch", "bars cross", "hair"])
def test_what_fails_and_what_is_a_place_to_look_at(text, fails, tmp_path):
    mine, its, k, h = both(text, tmp_path)
    assert mine == its == (([], []) if fails is None else ([(1, 2)], []) if fails else ([], [(1, 2)]))
    assert check(text)["ok"] is (fails is None)
    if fails is False:
        said = h["look"]["list"][0]["detail"]
        assert k.places[0].depth <= brought.DEEP and "deep" in said and "at line 1 overlaps" in said and "at line 2" in said


def test_the_limits_themselves_pass(tmp_path, monkeypatch):
    P = kit(SUNK[2], tmp_path).P
    for deep, part, fails in ((2.5, 0.2, False), (2.501, 0.0, True), (0.1, 0.2001, True)):
        monkeypatch.setattr(brought, "depth", lambda a, b, v=deep: v)
        monkeypatch.setattr(brought, "shared", lambda a, b, v=part: (v, True))
        assert brought.judge(P, 0, 1).fails is fails


def test_the_measure_tells_the_depth(tmp_path):
    # bars of radius 4, drawn 0.25 smaller all round, side by side with their axes 6 apart: 7.5 - 6
    side = kit(line("30374") + line("30374", 6), tmp_path)
    assert brought.depth(*(p.collision_body for p in side.P)) == pytest.approx(1.5, abs=0.15)


def test_the_same_part_twice_fails(tmp_path):
    mine, its, _, h = both(TWICE, tmp_path)
    assert mine == its and (2, 3) in mine[0]
    assert any("same part twice" in r["detail"] for r in h["reasons"])


def test_more_than_a_fifth_of_the_smaller_part_fails(tmp_path):
    text = BASE + line("3070b", 0, -1)          # a tile 1 x 1 inside the top of a brick
    m = kit(text, tmp_path)
    by = [p for p in m.places if p.depth <= brought.DEEP]
    assert all(p.fails == (p.share > brought.SHARE) for p in by)
    a, b = (p.collision_body for p in m.P)
    # the share is the shared volume: a bar pushed half its length (80) along another reads as half
    half = kit(line("30374") + line("30374", 0, 40, 0), tmp_path)
    assert brought.shared(*(p.collision_body for p in half.P))[0] == pytest.approx(0.5, abs=0.03)
    assert brought.shared(a, b) == brought.shared(b, a)


def test_a_very_large_part_is_measured_on_a_scatter_of_the_grid(tmp_path):
    P = kit(line("23997") + line("23998", 2, -4), tmp_path, milder=False).P                                      # two halves of a fuselage: 1.9 million points
    start = time.time()
    assert brought.shared(*(p.collision_body for p in P))[0] <= brought.SHARE and time.time() - start < 60
    points = np.zeros((90_000, 3))
    assert len(brought._some(points, P[1].collision_body.collider)) < 12_000
    assert brought._some(points, kit(BASE, tmp_path).P[0].collision_body.collider) is points                      # every usual part: all of them


def test_without_the_switch_the_answer_has_nothing_new():
    for text in (*SUNK.values(), TWICE):
        a, b = check(text), check(text, None, False)
        for r in (a, b):
            r.pop("timing_ms")
        assert a == b and not {"brought", "look"} & set(a)


def lying(text, folder):
    """What both checks say of the loose parts: the lines asked about and those to look at, each checks its own."""
    k, h = kit(text, folder), check(text, None, True)
    mine = tuple(sorted(tuple(i + 1 for i in b.parts) for b in k.lying() if b.ask is ask) for ask in (True, False))
    its = tuple(sorted(tuple(x["lines"]) for x in h["loose"][key]) for key in ("ask_list", "look_list"))
    assert mine == its
    return mine, h


AIR = BASE + line("3001", 0, -200)                                                       # a brick high in the air
TOWER = "".join(line("3001", 0, -24 * k) for k in range(7))
SIX = TOWER + "".join(line("3001", 400, -200 - 24 * k) for k in range(6))                # six in the air, joined to each other


@pytest.mark.parametrize("text, ask, look", [
    (BASE + line("3001", 0, -24), [], []),
    (AIR, [(2,)], []),
    (BASE + line("3001", 400), [], [(2,)]),                                              # on the ground beside it
    (BASE + line("3001", 0, 0, 40), [], [(2,)]),                                         # side by side: they touch
    (SUNK[2], [], [(2,)]),
    (SIX, [], [(8, 9, 10, 11, 12, 13)]),
    (AIR + line("nosuchpart"), [], [(2,)]),
], ids=["held", "in the air", "on the ground", "beside", "sunk", "six", "not all read"])
def test_the_three_answers_for_loose_parts(text, ask, look, tmp_path):
    mine, h = lying(text, tmp_path)
    assert mine == (ask, look)
    assert h["ok"] is ("nosuchpart" not in text)                                         # a loose part never fails it, a part that was not read does
    assert check(text)["ok"] is (not ask and not look and "nosuchpart" not in text)      # strict, as ever


def test_how_near_and_how_low(tmp_path):
    # beside the top of a tower, faces 80 apart: 1.0 LDU of air reads 1.5; the lowest level reaches 4 LDU up
    for off, ask in ((80.9, False), (81.1, True)):
        assert bool(lying(TOWER + line("3001", off, -144), tmp_path)[0][0]) is ask, off
    for up, ask in ((4, False), (5, True)):
        assert bool(lying(BASE + line("3001", 400, -up), tmp_path)[0][0]) is ask, up


def test_the_kit_lists_loose_parts_and_strict_stays_strict(tmp_path):
    f = tmp_path / "m.ldr"
    f.write_text(AIR + line("3001", 400))
    rows, info = checks.run(str(f), brought=True, skip={"K-SEE", "K-GAP"})
    mine = [r for r in rows if r["rule"] in ("K-FLOAT", "K-REST")]
    assert [(r["rule"], r["severity"]) for r in mine] == [("K-FLOAT", "P2"), ("K-REST", "P2")] and "Is it meant to lie loose?" in mine[0]["detail"]
    said = checks.report(rows, info)
    assert (info["loose"], info["ask"]) == (2, 1) and "ASK      the person, about 1 place" in said and "excused" not in said
    plain, _ = checks.run(str(f), skip={"K-SEE", "K-GAP"})
    assert {(r["rule"], r["severity"]) for r in plain if r["rule"] in ("K-FLOAT", "K-REST")} == {("K-FLOAT", "P0"), ("K-REST", "P1")}


# ---------------------------------------------------------------- two habits of files
LIB = __import__("os").environ.get("LDRAW_DIR", "")


def carried(part, drawing, before="0 FILE m.ldr\n" + BASE):
    return before + f"1 4 0 -24 0 {I} 42044 - {part}.dat\n0 NOFILE\n0 FILE 42044 - {part}.dat\n{drawing}0 NOFILE\n"


@pytest.mark.skipif(not LIB, reason="needs the LDraw parts library")
def test_a_set_number_before_a_known_part(tmp_path):
    drawing = open(f"{LIB}/parts/3003.dat", errors="replace").read().rstrip() + "\n"
    text = carried("3003", drawing)
    assert not check(text)["ok"] and check(text)["parts"] == 1                            # strict: a part it does not know
    h, k = check(text, None, True), kit_brought(text, tmp_path)
    assert h["ok"] and h["parts"] == k.n == 2 and not k.lost and "is read as 3003.dat" in h["notes"][0] and h["notes"] == k.notes
    # the drawing is another part's: it stays unread, and that is said
    for wrong in (carried("3004", drawing), carried("3003", "3 16 0 0 0 20 0 0 0 20 0\n"), text.split("0 NOFILE")[0]):
        h, k = check(wrong, None, True), kit_brought(wrong, tmp_path)
        assert not h["ok"] and h["parts"] == k.n == 1 and k.lost and "was not read as" in h["notes"][0]


def kit_brought(text, folder):
    f = folder / "b.ldr"
    f.write_text(text)
    return checks.Model.load(str(f), True)


def test_a_name_cannot_lead_out_of_the_library(tmp_path):
    from known_joints import habits
    for name in ("../../etc/passwd", "s/../../x.dat", "/etc/hosts.dat", "..\\x.dat", "..dat", "s/..dat"):
        assert habits._file(str(tmp_path), habits._low(name)) is None
    loop = carried("3003", f"1 16 0 0 0 {I} 42044 - 3003.dat\n3 16 0 0 0 1 0 0 0 1 0\n")
    start = time.time()
    assert not check(loop, None, True)["ok"] and time.time() - start < 5
    many = carried("3003", f"1 16 0 0 0 {I} a.dat\n" * 40 + "3 16 0 0 0 1 0 0 0 1 0\n") + "".join(
        f"0 FILE {a}.dat\n" + f"1 16 0 0 0 {I} {b}.dat\n" * 40 for a, b in zip("abcdefg", "bcdefgh"))
    assert not check(many, None, True)["ok"] and time.time() - start < 20


@pytest.mark.parametrize("nine, read", [("1 0 0 0 1 0 0 0 1", True), ("0.71 0 0.71 0 1 0 -0.71 0 0.71", True), ("0.7 0 0.69 0 1 0 -0.7 0 0.72", True),
                                        ("0.7 0 0.7 0 1 0 -0.7 0 0.7", True), ("1 0 0 0 1.1 0 0 0 1", False), ("1 0 0 0 2 0 0 0 1", False), ("-1 0 0 0 1 0 0 0 1", False)])
def test_a_rounded_turn_is_read_as_the_turn_it_means(nine, read, tmp_path):
    text = BASE + line("3062b", 0, -24, 0, nine)
    h, k = check(text, None, True), kit_brought(text, tmp_path)
    assert (h["parts"], k.n, not k.lost) == ((2, 2, True) if read else (1, 1, False))
    assert h["notes"] == k.notes


# ---------------------------------------------------------------- time
def test_when_the_time_is_over_the_pairs_are_named_and_it_is_no_pass(tmp_path):
    text = SUNK[2] + line("3001", 400) + line("3001", 400, -22)
    brought._seen.clear()
    h = check(text, {"seconds": 0}, True)
    assert h["verdict"] == "doubtful" and not h["ok"] and h["unmeasured"] == 2 and h["overlaps"] == 0
    assert "3001.dat at line 1 and 3001.dat at line 2" in h["reasons"][0]["detail"] and "not a pass" in h["reasons"][0]["detail"]
    assert not h["loose"]["complete"] and not h["loose"]["ask"]
    full = check(text + line("nosuchpart") * 5, {"seconds": 0, "reasons": 3}, True)           # they are named however long the list before them is
    assert sum("could not be measured" in r["detail"] for r in full["reasons"]) == 1 and full["unmeasured"] == 2
    assert check(text, {"seconds": 60}, True)["ok"] and check(text, {"seconds": 0})["overlaps"] == 2      # the strict check knows no such limit


def test_stopping_early_does_not_change_an_answer(tmp_path, monkeypatch):
    for text in (SUNK[2], HAIR, BARS[6], line("4493c01") + line("3817", 0, 10), line("30374") + line("30374", 0, 40)):
        P = [p.collision_body for p in kit(text, tmp_path, milder=False).P]
        early, exact = brought.shared(*P)
        with monkeypatch.context() as m:
            brought._seen.clear(); brought._filled.clear()
            m.setattr(brought, "SHARE", 99.0); m.setattr(brought, "SLOW", float("inf"))
            m.setattr(brought, "_volume", lambda a: 0.0)
            true = whole(*P)
        brought._seen.clear(); brought._filled.clear()
        assert (early > brought.SHARE) == (true > brought.SHARE) and (not exact or early == pytest.approx(true, abs=1e-3)), text


def whole(p, q):
    """The share counted to the end, point by point."""
    from bricklayer.geometry.collision import relative_pose
    from known_joints.overlap import inside, surface
    if np.prod(p.collider.hi - p.collider.lo) >= np.prod(q.collider.hi - q.collider.lo):
        p, q = q, p
    v, a = np.frombuffer(relative_pose(p, q)), p.collider
    points, unsure = brought._fill(a)
    points = np.concatenate([points, unsure[inside(unsure[:, :3], surface(a).tris, surface(a).closed)]])[:, :3]
    return float(inside(points, surface(q.collider).tris @ v[:9].reshape(3, 3).T + v[9:], surface(q.collider).closed).mean())


def placed(part, turn, shift, at=(0, 0, 0)):
    """The line of a part whose true place is `at`, as a file from Studio has it."""
    t, s = brought._quarter(turn), np.array(shift, float)
    r = t.T
    p = np.array(at, float) - r @ s
    return line(part, *(f"{v:g}" for v in p), " ".join(f"{v + 0:g}" for v in r.reshape(-1)))


@pytest.mark.parametrize("part", sorted(brought.STUDIO))
def test_a_part_that_studio_counts_from_elsewhere_is_read_where_it_is_meant(part, tmp_path):
    turn, shift, _ = brought.STUDIO[part]
    at = (0, -8, 0) if part == "79491" else (0, -24, 0)
    # the last is a brick in front of the curved slope: one stud off, the slope runs into it
    beside = line("3031", 10, 0, 10) + line("3024", -20, -8, -20) if part != "70681" else line("3031", 10, 0, -30) + line("3005", 0, -24, -60)
    text, true = beside + placed(part, turn, shift, at), beside + line(part, *at)
    assert check(true)["ok"], check(true)["reasons"]
    assert check(text)["overlaps"] and not check(text)["notes"]          # strict: as the LDraw library draws it
    mine, its, k, h = both(text, tmp_path)
    assert h["ok"] and mine == its == ([], []) and [s[0] for s in k.settled] == [part]
    assert part in h["notes"][0]


def test_a_wrong_place_is_not_explained_away(tmp_path):
    # the slope simply pushed into the plate: moved as Studio would have it, it holds to nothing
    text = line("3031") + line("28192", 0, -12, 0)
    mine, its, k, h = both(text, tmp_path)
    assert mine == its and mine[0] and not k.settled and not h["notes"]


def test_a_long_list_is_cut_and_counted(tmp_path):
    text = "".join(line("3001", 100 * k) + line("3001", 100 * k, -22) for k in range(45))
    h = check(text, {"reasons": 20}, True)
    assert h["look"]["count"] == 45 and len(h["look"]["list"]) == 40 and h["overlaps"] == 0
    (tmp_path / "m.ldr").write_text(text)
    rows, info = checks.run(str(tmp_path / "m.ldr"), brought=True, only={"K-LOOK", "K-COLLIDE"})
    assert info["look"] == 45 and len(rows) == 41 and "45 in all" in rows[-1]["detail"] + rows[0]["detail"] + "".join(r["detail"] for r in rows)
    text = "".join(line("3001", 100 * k) + line("3001", 100 * k, -14) for k in range(45))
    h = check(text, {"reasons": 20}, True)
    assert h["overlaps"] == 45 and sum(r["code"] == "overlap" for r in h["reasons"]) == 40 and any("45 overlaps" in r["detail"] for r in h["reasons"])


def test_a_weak_joint_is_a_place_to_look_at(tmp_path):
    tower = "".join(line("3001", 0, -24 * k) for k in range(3)) + line("3005", 10, -72, 10) + "".join(line("3001", 0, -96 - 24 * k) for k in range(8))
    f = tmp_path / "m.ldr"
    f.write_text(tower)
    grade = lambda **o: {r["severity"] for r in checks.run(str(f), only={"K-WEAK"}, **o)[0]}  # noqa: E731
    assert "P1" in grade() and "P1" not in grade(brought=True) and "P2" in grade(brought=True)
    run = lambda *o: subprocess.run([sys.executable, str(KIT / "tools/checks.py"), str(f), "--skip", "K-SEE,K-GAP", *o], capture_output=True, text=True)  # noqa: E731
    assert run().returncode == 1
    milder = run("--brought")
    assert milder.returncode == 0 and "BROUGHT" in milder.stdout


def test_a_model_in_memory_is_refused():
    import robot
    r = robot.Robot("x")
    r.base("3001")
    for ask in (lambda: checks.run(r, brought=True), lambda: r.rules(brought=True, show=False)):
        with pytest.raises(ValueError, match="built here"):
            ask()


# ---------------------------------------------------------------- the tools
@pytest.fixture
def tools():
    from server import jobs
    from server.settings import Settings
    from server.tools import Tools
    asked = []

    class Pool:
        async def run(self, job, args, *_):
            asked.append((job, args))
            return SimpleNamespace(result=jobs.JOBS[job](**args), cpu=0.0, waited=0.0)
    kept = {}

    class Store:
        def room(self): pass
        def create(self, data): kept["d_x"] = data; return "d_x", 1
        def load(self, d): return kept[d], 1
        def save(self, d, data, rev): kept[d] = data

    class Spend:
        def begin(self): pass
        def end(self): pass
        def store(self): pass
        async def resting(self): return None
    t = Tools(Settings(), Pool(), Store(), SimpleNamespace(record=lambda c: None), Spend())
    return SimpleNamespace(asked=asked, ask=lambda name, **a: (lambda r: ("\n".join(b.text for b in r.content), r.is_error))(asyncio.run(t.call(name, a))), tools=t.tools)


def test_check_model_takes_it_with_a_text_only(tools):
    text, bad = tools.ask("check_model", model=HAIR, brought=True)
    assert not bad and text.startswith("Check: passed, as a model that a person brings. 2 parts, no bad overlap, 1 small overlap to look at, all joined in one group.")
    air, bad = tools.ask("check_model", model=AIR + line("3001", 400), brought=True)
    assert not bad and air.startswith("Check: passed, as a model that a person brings. 3 parts, no bad overlap, 2 places with loose parts.")
    assert "Nothing holds this. Is it meant to lie loose? (1):\n- 3001.dat at line 2.\nLoose parts, look here (1):\n- 3001.dat at line 3 stands by itself" in air
    part, bad = tools.ask("check_model", model=AIR + line("nosuchpart"), brought=True)
    assert part.startswith("Check: not passed") and "nosuchpart.dat at line 3" in part and "Some parts were not read" in part and "lie loose?" not in part
    assert "Look here (1):" in text and "at line 1 overlaps" in text
    assert tools.ask("check_model", model=SUNK[2])[0].startswith("Check: not passed")
    assert tools.ask("check_model", model=SUNK[2], brought=False) == tools.ask("check_model", model=SUNK[2])
    assert "too bad to pass" in tools.ask("check_model", model=SUNK[10], brought=True)[0]
    assert tools.ask("check_model", model=SUNK[2], brought="yes")[1]


def test_a_build_cannot_reach_it(tools):
    ops = [{"op": "put", "part": "3001", "at": [0, 0, 0]}, {"op": "put", "part": "3001", "at": [0, 0, 2.75]}]
    text, bad = tools.ask("build", ops=ops, brought=True)
    assert bad and "does not take brought" in text and not tools.asked
    text, bad = tools.ask("build", ops=[{**o, "brought": True} for o in ops])
    assert "as a model that a person brings" not in text
    text, _ = tools.ask("build", ops=ops)
    assert "Check: not passed" in text
    text, bad = tools.ask("check_model", draft="d_x", brought=True)
    assert bad and "checked strictly" in text
    assert tools.ask("check_model", draft="d_x")[0].startswith("Check: not passed")
    assert all("brought" not in a for _, a in tools.asked)
    takes = {t.name: set(t.input_schema["properties"]) for t in tools.tools}
    assert [n for n, p in takes.items() if "brought" in p] == ["check_model"]
    json.dumps([t.input_schema for t in tools.tools])


# ---------------------------------------------------------------- both checks beside every joint of the list
def test_both_give_the_same_answer_where_their_strict_rules_differ(tmp_path):
    """The kit's own rule for a bar in a clip on one line is wider (2.1 LDU) than the server's (0.4). With the switch both use one rule: same pairs,
    same depth. What is left is what is held: the kit counts the torch in a hand and the legs pushed 2 or 4 off their hips as held, the server
    does not. Loose parts are judged as they were."""
    from test_one_list import KIT_ALONE, PAIRS, moved
    text, left = dict(PAIRS), set()
    for name, by, axis in KIT_ALONE:
        t = moved(text[name], "xyz".index(axis), by) if by else text[name]
        mine, its, k, h = both(t, tmp_path)
        assert mine == its, name
        if len(k.components()) != h["groups"]["count"]:
            left.add((name, by, axis))
    assert left == {("torch in a hand", 0, ""), ("figure 6260/6266", 2, "x"), ("figure 6260/6266", 4, "x")}


@pytest.mark.parametrize("off", [2, 4, 8])
def test_both_agree_beside_the_joints(off, tmp_path):
    from test_one_list import PAIRS, moved
    seen = 0
    for name, t in [p for p in PAIRS if not p[0].startswith("two halves")][off // 4::6]:   # every sixth, another set for each distance; halves are huge
        for axis in range(3):
            mine, its, *_ = both(moved(t, axis, off), tmp_path)
            assert mine == its, (name, axis)
            seen += bool(mine[0] or mine[1])
    assert seen > 10
