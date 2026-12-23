"""The pool: warm workers, a timeout that stops the work, crashes answered, no pile-up."""
import asyncio
import os
import time
from dataclasses import replace

import psutil
import pytest

from conftest import ROOT

from server.pool import Busy, Crashed, OpenTime, OutOfTime, Pool, Said, TooMuchMemory
from server.settings import Settings

FAKE = "tests.server.fake_jobs"  # jobs that sleep, crash and eat memory, loaded instead of the real ones
os.environ["PYTHONPATH"] = str(ROOT)


def children():
    return {p.pid for p in psutil.Process().children(recursive=True) if p.status() != psutil.STATUS_ZOMBIE}


def run(test, **settings):
    before = children()

    async def go():
        s = replace(Settings(), **{"workers": 1, "waiting": 2, "wait_seconds": 5.0, "call_seconds": 5.0, **settings})
        pool = Pool(s, jobs=FAKE)
        await pool.start()
        try:
            await asyncio.wait_for(test(pool), 60)
        finally:
            await pool.stop()
        assert not children() - before
    asyncio.run(go())


def test_answers_and_counts_cpu():
    async def t(pool):
        r = await pool.run("echo", {"x": [1, "é"]})
        assert r.result == {"x": [1, "é"]}
        assert (await pool.run("burn", {"seconds": 0.3})).cpu >= 0.25
    run(t)


def test_the_worker_stays_warm():
    async def t(pool):
        assert len({(await pool.run("pid", {})).result for _ in range(5)}) == 1
    run(t)


@pytest.mark.parametrize("job", ["sleep", "burn"])
def test_a_runaway_is_stopped_and_the_worker_replaced(job):
    async def t(pool):
        pid = (await pool.run("pid", {})).result
        t0 = time.monotonic()
        with pytest.raises(OutOfTime) as e:
            await pool.run(job, {"seconds": 60})
        assert time.monotonic() - t0 < 4
        assert e.value.cpu > 0.5 if job == "burn" else e.value.cpu >= 0
        assert not psutil.pid_exists(pid)
        assert (await pool.run("pid", {})).result != pid
    run(t, call_seconds=1.0)


def test_children_of_a_runaway_are_stopped_too():
    async def t(pool):
        with pytest.raises(OutOfTime):
            await pool.run("child", {})
        assert not [p for p in psutil.process_iter(["cmdline"]) if p.info["cmdline"] == ["sleep", "61.7"]]
    run(t, call_seconds=1.0)


def test_a_crash_is_answered_and_the_worker_replaced():
    async def t(pool):
        for _ in range(3):
            with pytest.raises(Crashed):
                await pool.run("crash", {})
        assert (await pool.run("echo", {"a": 1})).result == {"a": 1}
    run(t)


def test_an_idle_worker_that_dies_is_replaced():
    async def t(pool):
        os.kill((await pool.run("pid", {})).result, 9)
        await asyncio.sleep(0.2)
        assert (await pool.run("echo", {"a": 1})).result == {"a": 1}
    run(t)


def test_too_much_memory_stops_the_call():
    async def t(pool):
        with pytest.raises(TooMuchMemory):
            await pool.run("eat", {"mb": 3000})
        assert (await pool.run("echo", {})).result == {}
    run(t, worker_mb=400, call_seconds=30.0)


def test_all_workers_together_stop_the_largest():
    """Each is within its own limit of 900 MB; together they are above 1,000, so the larger one ends and the other goes on."""
    async def t(pool):
        while pool.ready < 2:
            await asyncio.sleep(0.05)
        small = asyncio.create_task(pool.run("hungry_child", {"mb": 400, "seconds": 8}))
        await asyncio.sleep(2)
        with pytest.raises(TooMuchMemory) as e:
            await pool.run("eat", {"mb": 850})
        assert e.value.together
        assert (await small).result is None
        assert (await pool.run("eat", {"mb": 750})).result is None       # alone it may
    run(t, workers=2, worker_mb=900, workers_mb=1000, renew_mb=3000, call_seconds=30.0)


def test_busy_instead_of_a_pile_up():
    async def t(pool):
        await pool.run("echo", {})
        jobs = [asyncio.create_task(pool.run("sleep", {"seconds": 1})) for _ in range(6)]
        done = await asyncio.gather(*jobs, return_exceptions=True)
        assert sum(isinstance(d, Busy) for d in done) == 3  # one at work, two waiting, three sent away
        assert sum(not isinstance(d, Exception) for d in done) == 3
    run(t)


def test_waiting_ends():
    async def t(pool):
        await pool.run("echo", {})
        a = asyncio.create_task(pool.run("sleep", {"seconds": 6}))
        await asyncio.sleep(0.1)
        t0 = time.monotonic()
        with pytest.raises(Busy):
            await pool.run("echo", {})
        assert 2.9 < time.monotonic() - t0 < 5
        await a
    run(t, wait_seconds=3.0, call_seconds=30.0)


def test_a_caller_that_goes_away_does_not_mix_up_answers():
    async def t(pool):
        a = asyncio.create_task(pool.run("sleep", {"seconds": 0.5}))
        await asyncio.sleep(0.1)
        a.cancel()
        with pytest.raises(asyncio.CancelledError):
            await a
        assert (await pool.run("echo", {"mine": 1})).result == {"mine": 1}
    run(t)


def test_a_sentence_for_the_caller_and_a_fault_of_ours_are_told_apart():
    async def t(pool):
        with pytest.raises(Said, match="not like this"):
            await pool.run("refuse", {})
        with pytest.raises(Crashed):
            await pool.run("fault", {})
        assert (await pool.run("echo", {})).result == {}
    run(t)


def test_two_workers_work_side_by_side():
    async def t(pool):
        while pool.ready < 2:
            await asyncio.sleep(0.05)
        t0 = time.monotonic()
        await asyncio.gather(*(pool.run("sleep", {"seconds": 1}) for _ in "ab"))
        assert time.monotonic() - t0 < 1.8
    run(t, workers=2)


def test_a_job_that_prints_does_not_break_the_line():
    async def t(pool):
        assert (await pool.run("noisy", {})).result == "ok"
    run(t)


def test_a_worker_that_has_grown_is_replaced():
    async def t(pool):
        pid = (await pool.run("pid", {})).result
        assert (await pool.run("pid", {})).result == pid
        await pool.run("grow", {"mb": 300})         # ends well, but leaves the worker large
        assert (await pool.run("pid", {})).result != pid
    run(t, renew_mb=200, worker_mb=1500, call_seconds=30.0)


def test_the_memory_of_children_counts():
    async def t(pool):
        with pytest.raises(TooMuchMemory):
            await pool.run("hungry_child", {"mb": 600})
        assert (await pool.run("echo", {})).result == {}
    run(t, worker_mb=400, call_seconds=30.0)


async def ready(pool, n):
    while pool.ready < n:
        await asyncio.sleep(0.05)


def test_pictures_leave_a_worker_free():
    """However many pictures are asked for, with two workers one stays for the rest."""
    async def t(pool):
        await ready(pool, 2)
        pictures = [asyncio.create_task(pool.run("sleep", {"seconds": 1}, heavy=True)) for _ in range(3)]
        await asyncio.sleep(0.1)
        t0 = time.monotonic()
        for _ in range(5):
            await pool.run("echo", {})
        assert time.monotonic() - t0 < 0.5
        await asyncio.gather(*pictures)             # all get done, one after the other
        assert time.monotonic() - t0 > 2.5
    run(t, workers=2, waiting=8)


def test_pictures_take_at_most_half_the_queue():
    async def t(pool):
        await ready(pool, 1)
        pictures = [asyncio.create_task(pool.run("sleep", {"seconds": 0.5}, heavy=True)) for _ in range(6)]
        await asyncio.sleep(0.1)
        assert (await pool.run("echo", {"a": 1})).result == {"a": 1}
        done = await asyncio.gather(*pictures, return_exceptions=True)
        assert sum(isinstance(d, Busy) for d in done) == 3     # one at work, two in the queue of four
    run(t, waiting=4)


def test_a_heavy_job_has_a_time_of_its_own():
    async def t(pool):
        t0 = time.monotonic()
        with pytest.raises(OutOfTime):
            await pool.run("sleep", {"seconds": 60}, heavy=True, seconds=1.0)
        assert time.monotonic() - t0 < 4
    run(t, call_seconds=30.0)


def test_first_come_first_served_():
    async def t(pool):
        await ready(pool, 1)
        order = []

        async def one(k):
            await pool.run("sleep", {"seconds": 0.1})
            order.append(k)
        jobs = []
        for k in range(6):
            jobs.append(asyncio.create_task(one(k)))
            await asyncio.sleep(0.01)
        await asyncio.gather(*jobs)
        assert order == list(range(6))
    run(t, waiting=8)


# ------------------------------------------------------------------ starts, where the processor rests between requests
def test_the_clock_of_open_requests():
    now = [100.0]
    clock = OpenTime(lambda: now[0])

    def wait(seconds):
        now[0] += seconds
        return clock()
    assert wait(5) == 0
    clock.begin()
    assert wait(2) == 2
    clock.begin(), clock.end()                      # one within another counts once
    assert wait(3) == 5
    clock.end()
    assert wait(1000) == 5
    clock.begin()
    assert wait(1) == 6


def test_a_start_is_given_up_after_open_time_only():
    """A worker that never gets ready: kept as long as no request is open, replaced once its seconds have gone by with one open."""
    async def go():
        clock = OpenTime()
        pool = Pool(replace(Settings(), workers=1, start_seconds=0.5), jobs="tests.server.stuck_jobs", clock=clock)
        await pool.start()
        try:
            async with asyncio.timeout(30):
                while not pool.alive:
                    await asyncio.sleep(0.02)
            first = next(iter(pool.alive))
            await asyncio.sleep(1.5)
            assert not first.dead
            clock.begin()
            t0 = time.monotonic()
            while not first.dead and time.monotonic() - t0 < 30:
                await asyncio.sleep(0.02)
            assert first.dead and time.monotonic() - t0 > 0.4
        finally:
            await pool.stop()
    asyncio.run(go())


# ---------------------------------------------------------------- taking turns, when a door says who calls
def as_caller(who, coro_fn):
    """Run a call as this caller: what elsewhere.Marked does with the door's header."""
    from server import elsewhere

    async def go():
        elsewhere._now.set({"asked": False, "why": None, "opens": None, "caller": who})
        return await coro_fn()
    return asyncio.create_task(go())


def test_one_caller_with_many_calls_gets_one_turn_like_everybody():
    async def t(pool):
        await pool.run("echo", {})          # until a worker is there, everybody waits
        order = []

        async def call(who):
            await pool.run("sleep", {"seconds": 0.1})
            order.append(who)
        many = [as_caller("a", lambda: call("a")) for _ in range(6)]
        await asyncio.sleep(0.05)
        one = as_caller("b", lambda: call("b"))
        await asyncio.gather(*many, one)
        assert order.index("b") <= 2, order
        assert not pool.at_work and not pool.heavy
    run(t, workers=2, waiting=8)


def test_a_line_filled_by_one_caller_gives_way_to_another():
    async def t(pool):
        await pool.run("echo", {})          # until a worker is there, everybody waits
        many = [as_caller("a", lambda: pool.run("sleep", {"seconds": 0.2})) for _ in range(5)]     # one at work, four in line
        await asyncio.sleep(0.05)
        assert (await as_caller("b", lambda: pool.run("echo", {"x": 1}))).result == {"x": 1}
        ends = await asyncio.gather(*many, return_exceptions=True)
        assert [type(e) for e in ends].count(Busy) == 1 and isinstance(ends[-1], Busy)            # the last one that came
        assert not pool.at_work and not pool.waiters
    run(t, waiting=4)


def test_a_full_line_without_names_refuses_the_newest():
    async def t(pool):
        await pool.run("echo", {})          # until a worker is there, everybody waits
        many = [asyncio.create_task(pool.run("sleep", {"seconds": 0.2})) for _ in range(5)]
        await asyncio.sleep(0.05)
        with pytest.raises(Busy):
            await pool.run("echo", {})
        await asyncio.gather(*many)
    run(t, waiting=4)
