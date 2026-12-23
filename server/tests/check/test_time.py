"""A brought model's answer comes within the time given, however slow the machine is: the measuring stops at once when its time is over, what comes
after it has its share kept free, and when even that is not enough the answer is "not finished", with what is known."""
import threading
import time

import pytest

import check as checker
from check import check
from known_joints import brought, joints, overlap

line = lambda part, x=0, y=0, z=0: f"1 4 {x} {y} {z} 1 0 0 0 1 0 0 0 1 {part}.dat\n"  # noqa: E731
SUNK = "".join(line("3001", 200 * k) + line("3001", 200 * k, -23) for k in range(40))      # 40 pairs, each 1 LDU too low
TOWER = "".join(line("3001", 0, -24 * k) for k in range(6))


@pytest.fixture(autouse=True)
def nothing_kept():
    brought._seen.clear()
    joints._measured.cache_clear()
    yield
    brought._seen.clear()


def took(text, **limits):
    t = time.monotonic()
    v = check(text, limits, True)
    return v, time.monotonic() - t


def test_once_the_time_is_over_no_pair_is_looked_at_any_more(monkeypatch):
    """The fault of 2026-12-23: every pair left over still cost its first steps, thousands of them more than the time that was kept for the rest."""
    whole = brought.examine
    looked = []
    monkeypatch.setattr(brought, "examine", lambda *a: (looked.append(1), time.sleep(.2), overlap._tick(), whole(*a))[-1])
    v, s = took(SUNK, seconds=.5, answer_seconds=30)
    assert len(looked) <= 4 and s < 5 and v["unmeasured"] >= 36 and v["verdict"] == "doubtful"


def test_the_rest_gets_its_share_by_the_first_steps_of_this_very_check(monkeypatch):
    """The first steps take .6 s here, so as much is kept free before the end, and the measuring stops then, not at its own later limit."""
    until = []
    whole = brought.places
    monkeypatch.setattr(checker.bring, "places", lambda a, b, c, u: (until.append(u), whole(a, b, c, u))[-1])
    read = checker.read
    monkeypatch.setattr(checker, "read", lambda *a: (time.sleep(.6), read(*a))[-1])
    t = time.monotonic()
    check(SUNK, {"seconds": 50, "answer_seconds": 60}, True)
    assert 49 < until[0] - t < 51
    t = time.monotonic()
    check(SUNK, {"seconds": 50, "answer_seconds": 40}, True)
    assert 30 < until[1] - t < 39.45


@pytest.mark.parametrize("step", ["read", "_crossing", "joined", "holding"])
def test_when_a_step_takes_for_ever_the_answer_still_comes(monkeypatch, step):
    def stuck(*a, **k):
        while True:
            time.sleep(.01)
    monkeypatch.setattr(checker, step, stuck)
    v, s = took(SUNK, seconds=.5, answer_seconds=1)
    assert s < 3 and not v["ok"] and v["verdict"] == "doubtful"
    last = v["reasons"][-1]
    assert last["code"] == "not_finished" and "not a pass" in last["detail"] and not last["sure"]
    assert v["parts"] == (0 if step == "read" else 80)
    monkeypatch.undo()
    assert check(TOWER, {"seconds": 30, "answer_seconds": 50}, True)["verdict"] == "passed"      # and the next check is a whole one


def test_bad_overlaps_that_were_found_are_still_said(monkeypatch):
    monkeypatch.setattr(checker, "joined", lambda *a: time.sleep(30))
    v, s = took(line("3001") + line("3001", 10, 8), seconds=20, answer_seconds=4)
    assert s < 8 and v["verdict"] == "failed" and v["overlaps"] == 1 and [r["code"] for r in v["reasons"]] == ["overlap", "not_finished"]


def test_the_last_stop_leaves_no_alarm_behind_and_needs_none():
    before = checker.signal.getsignal(checker.signal.SIGALRM)
    assert check(TOWER, {"seconds": 30, "answer_seconds": 50}, True)["ok"]
    assert checker.signal.getitimer(checker.signal.ITIMER_REAL)[0] == 0 and checker.signal.getsignal(checker.signal.SIGALRM) is before
    out = []
    t = threading.Thread(target=lambda: out.append(check(TOWER, {"seconds": 30, "answer_seconds": 50}, True)["ok"]))      # outside the main thread there is no alarm
    t.start()
    t.join()
    assert out == [True]


def test_enough_time_gives_the_same_answer_as_no_limit():
    for text in (TOWER, SUNK, line("3001") + line("3001", 10, 8), line("30374") + line("30374", 0, 40)):
        free, held = check(text, None, True), check(text, {"seconds": 60, "answer_seconds": 100}, True)
        assert {k: v for k, v in free.items() if k != "timing_ms"} == {k: v for k, v in held.items() if k != "timing_ms"}


def test_the_strict_check_knows_no_such_limit():
    assert check(TOWER, {"seconds": 0, "answer_seconds": 0})["ok"]
