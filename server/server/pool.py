"""Warm worker processes. Each does one job at a time; a job that runs away, crashes or eats the memory costs its worker,
never the server, and a fresh worker takes the place.

Parent and worker speak length-prefixed JSON over the worker's standard input and output. Nothing is pickled.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import signal
import sys
import tempfile
import time
from collections import Counter, deque
from dataclasses import dataclass

import psutil

from . import elsewhere

log = logging.getLogger("server.pool")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASSED_ON = ("PATH", "HOME", "LANG", "LC_ALL", "LC_CTYPE", "PYTHONPATH", "PYTHONDONTWRITEBYTECODE", "CC")  # nothing else
MAX_REPLY = 64 << 20


class PoolError(Exception):
    cpu = 0.0
    waited = 0.0


class Busy(PoolError):
    """All workers are at work and the queue is full, or the wait was too long."""


class OutOfTime(PoolError):
    pass


class TooMuchMemory(PoolError):
    """`together`: the worker was the largest when all of them had too much, not too large by itself."""
    together = False


class Crashed(PoolError):
    """The worker died, or our own code failed in it."""


class Said(PoolError):
    """The job declined, with a sentence for the caller."""


@dataclass
class Done:
    result: object
    cpu: float
    waited: float


class OpenTime:
    """A clock that goes only while at least one request is open. Google gives a container no processor time between requests, while
    every other clock goes on, so what a worker had no time to do must not be held against it."""

    def __init__(self, ticks=time.monotonic):
        self.ticks, self.open, self.before, self.since = ticks, 0, 0.0, 0.0

    def begin(self):
        if not self.open:
            self.since = self.ticks()
        self.open += 1

    def end(self):
        self.open -= 1
        if not self.open:
            self.before += self.ticks() - self.since

    def __call__(self) -> float:
        return self.before + (self.ticks() - self.since if self.open else 0.0)


class Worker:
    def __init__(self, proc, folder):
        self.proc, self.folder = proc, folder
        self.ps = psutil.Process(proc.pid)
        self.dead, self.seen_cpu = False, 0.0
        self.size = 0              # in bytes, with the renderer, as last seen during a call; 0: not at work

    def rss(self, children=False):
        """Memory in use; with children, also that of the programs it has started (the renderer)."""
        total = 0
        try:
            for p in [self.ps, *(self.ps.children(recursive=True) if children else ())]:
                try:
                    total += p.memory_info().rss
                except psutil.Error:
                    pass
        except psutil.Error:
            pass
        return total

    def cpu(self):
        """Compute seconds so far, finished children included; what was seen last, once the worker is gone."""
        try:
            self.seen_cpu = max(self.seen_cpu, sum(self.ps.cpu_times()[:4]))
        except psutil.Error:
            pass
        return self.seen_cpu

    async def send(self, message):
        data = json.dumps(message).encode()
        self.proc.stdin.write(len(data).to_bytes(4, "big") + data)
        await self.proc.stdin.drain()

    async def receive(self):
        n = int.from_bytes(await self.proc.stdout.readexactly(4), "big")
        if n > MAX_REPLY:
            raise EOFError("a reply beyond all measure")
        return json.loads(await self.proc.stdout.readexactly(n))

    async def kill(self):
        """Stop the worker and everything it started."""
        self.dead = True
        try:
            os.killpg(self.proc.pid, signal.SIGKILL)  # it leads a group of its own
        except ProcessLookupError, PermissionError:
            pass
        await self.proc.wait()
        await asyncio.to_thread(shutil.rmtree, self.folder, True)


def half(n) -> int:
    return max(1, n // 2)


class Pool:
    def __init__(self, settings, jobs="server.jobs", on_start=None, clock=time.monotonic):
        """`clock`: what the time for a start is measured with; an OpenTime where the processor rests between requests."""
        self.s, self.jobs, self.clock = settings, jobs, clock
        self.on_start = on_start or (lambda cpu, wall: None)
        self.workers: set[Worker] = set()
        self.alive: set[Worker] = set()                      # these and those still starting
        self.idle: deque[Worker] = deque()
        self.waiters: list[tuple[bool, asyncio.Future, str]] = []  # (heavy, worker to come, who), in the order they came
        self.at_work: Counter[str] = Counter()               # who: how many workers they have now
        self.heavy = 0                                       # workers with a heavy job now
        self.tasks: set[asyncio.Task] = set()
        self.closing = False

    @property
    def ready(self):
        return len(self.workers)

    def _task(self, coro):
        t = asyncio.create_task(coro)
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)
        return t

    async def start(self):
        for _ in range(self.s.workers):
            self._task(self._hire())

    async def stop(self):
        self.closing = True
        for t in list(self.tasks):
            t.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        await asyncio.gather(*(w.kill() for w in list(self.workers)))
        self.workers.clear()

    # ---------------------------------------------------------------- workers
    async def _hire(self):
        """Start one worker and put it to use; try again, more and more slowly, when it does not come up."""
        pause = 0.5
        while not self.closing:
            t0 = time.monotonic()
            w = None
            try:
                w = await self._spawn()
                hello = await self._greeting(w)
                if hello != {"ready": True}:
                    raise EOFError("no greeting")
            except asyncio.CancelledError:
                if w:
                    await asyncio.shield(w.kill())
                raise
            except Exception as e:
                log.error("a worker did not start (%s); trying again in %.1f s", type(e).__name__, pause)
                if w:
                    await w.kill()
                await asyncio.sleep(pause)
                pause = min(30, pause * 2)
                continue
            self.on_start(w.cpu(), time.monotonic() - t0)
            self.workers.add(w)
            self._task(self._watch(w))
            self._give(w)
            return

    async def _greeting(self, w):
        """What a new worker says first. TimeoutError once `start_seconds` have gone by on the pool's clock, which may rest."""
        begun, hello = self.clock(), asyncio.create_task(w.receive())
        try:
            while not hello.done():
                left = self.s.start_seconds - (self.clock() - begun)
                if left <= 0:
                    raise TimeoutError
                await asyncio.wait({hello}, timeout=max(left, 0.2))     # the clock can only be behind: then look again
            return hello.result()
        finally:
            hello.cancel()

    async def _spawn(self):
        folder = tempfile.mkdtemp(prefix="worker-")
        env = {k: os.environ[k] for k in PASSED_ON if k in os.environ}
        env.update(TMPDIR=folder, LDRAW_DIR=self.s.ldraw_dir, KIT_CACHE=self.s.kit_cache,
                   OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", VECLIB_MAXIMUM_THREADS="1")
        try:
            proc = await asyncio.create_subprocess_exec(
                sys.executable, "-m", "server.worker", self.jobs, cwd=ROOT, env=env, start_new_session=True,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
        except BaseException:
            shutil.rmtree(folder, True)
            raise
        w = Worker(proc, folder)
        self.alive = {x for x in self.alive if not x.dead} | {w}
        return w

    async def _watch(self, w):
        """Replace a worker that ends by itself while it has nothing to do."""
        await w.proc.wait()
        if not w.dead and w in self.idle:
            self.idle.remove(w)
            log.warning("an idle worker ended (%s)", w.proc.returncode)
            await self._replace(w)

    async def _replace(self, w):
        self.workers.discard(w)
        await w.kill()
        if not self.closing:
            self._task(self._hire())

    def _give(self, w):
        self.idle.append(w)
        self._hand_out()

    def _hand_out(self):
        """Give idle workers to those who wait; heavy jobs have at most half the workers. First comes who has the fewest
        workers now, then who came first: whoever sends many calls at once gets one turn like everybody else. Without a door that
        says who calls (elsewhere.py), all are one, and it is first come first served."""
        while self.idle:
            next_one = min((x for x in self.waiters if not x[1].done() and self._free(x[0])), key=lambda x: self.at_work[x[2]], default=None)
            if next_one is None:
                return
            self.waiters.remove(next_one)
            self.heavy += next_one[0]
            self.at_work[next_one[2]] += 1
            next_one[1].set_result(self.idle.popleft())

    def _free(self, heavy):
        return not (heavy and self.heavy >= half(self.s.workers))

    def _done(self, heavy, who=""):
        self.heavy -= heavy
        self.at_work[who] -= 1
        if self.at_work[who] <= 0:
            del self.at_work[who]
        self._hand_out()

    def _make_room(self, who, among):
        """The line is full: the last call of whoever has the most in it gives way, if that is at least two more than the
        newcomer has. So one caller cannot fill the line against the others."""
        inside = Counter(x[2] for x in among)
        most = max(inside, key=inside.get, default=who)
        if inside[most] < inside[who] + 2:
            return False
        last = next(x for x in reversed(among) if x[2] == most)
        self.waiters.remove(last)
        last[1].set_exception(Busy("busy"))
        return True

    async def _take(self, heavy, who=""):
        if self.idle and self._free(heavy):
            self.heavy += heavy
            self.at_work[who] += 1
            return self.idle.popleft()
        line = [x for x in self.waiters if not x[1].done()]
        full = [x for x in line if x[0]] if heavy and sum(x[0] for x in line) >= half(self.s.waiting) else line if len(line) >= self.s.waiting else None
        if full is not None and not self._make_room(who, full):
            raise Busy("busy" if self.workers else "starting")
        f = asyncio.get_running_loop().create_future()
        me = (heavy, f, who)
        self.waiters.append(me)
        try:
            return await asyncio.wait_for(f, self.s.wait_elsewhere_seconds if elsewhere.possible() else self.s.wait_seconds)
        except BaseException as e:
            if me in self.waiters:
                self.waiters.remove(me)
            elif f.done() and not f.cancelled() and f.exception() is None:
                self.idle.append(f.result())  # it came at the very moment we left
                self._done(heavy, who)
            if isinstance(e, TimeoutError):
                raise Busy("busy" if self.workers else "starting") from None
            raise

    # ---------------------------------------------------------------- work
    async def run(self, job: str, args: dict, heavy: bool = False, seconds: float | None = None) -> Done:
        """`heavy`: a picture or a check of any text; `seconds`: when to stop it, if sooner than any call."""
        t0 = time.monotonic()
        who = elsewhere.caller()
        w = await self._take(heavy, who)
        waited = time.monotonic() - t0
        # The job has a task of its own: a caller who hangs up must not leave a half-read answer in the line.
        t = self._task(self._work(w, job, args, min(seconds or self.s.call_seconds, self.s.call_seconds)))
        t.add_done_callback(lambda t: (t.cancelled() or t.exception(), self._done(heavy, who)))
        try:
            result, cpu = await asyncio.shield(t)
            return Done(result, cpu, waited)
        except PoolError as e:
            e.waited = waited
            raise

    async def _work(self, w, job, args, seconds):
        before = w.cpu()
        guard = asyncio.create_task(self._guard(w))
        talk = asyncio.create_task(self._talk(w, job, args))
        try:
            await asyncio.wait({guard, talk}, timeout=seconds, return_when=asyncio.FIRST_COMPLETED)
            w.size = 0                # before somebody else gets this worker
            if talk.done():
                error = None if talk.exception() is None else Crashed("the worker ended")
            elif guard.done():
                error = TooMuchMemory("too much memory")
                error.together = guard.result()
            else:
                error = OutOfTime("out of time")
            if error is None:
                reply = talk.result()
                if w.rss() > self.s.renew_mb << 20:
                    self._task(self._replace(w))
                else:
                    self._give(w)
            else:
                error.cpu = w.cpu() - before
                log.warning("%s: %s; its worker is replaced", job, error)
                await self._replace(w)
                raise error
        finally:
            for t in (guard, talk):
                t.cancel()
            await asyncio.gather(guard, talk, return_exceptions=True)
        if "said" in reply:
            error = Said(reply["said"])
        elif "fault" in reply:
            error = Crashed("a fault in the job")
        else:
            return reply["result"], reply["cpu"]
        error.cpu = reply["cpu"]
        raise error

    async def _talk(self, w, job, args):
        await w.send({"job": job, "args": args})
        return await w.receive()

    async def _guard(self, w):
        """Ends when the worker has grown too large (False), or is the largest at work while all together are (True)."""
        while True:
            w.cpu()
            w.size = w.rss(children=True)
            if w.size > self.s.worker_mb << 20:
                return False
            alive = [x for x in self.alive if not x.dead]
            if w.size >= max((x.size for x in alive), default=0) and sum(x.size or x.rss() for x in alive) > self.s.workers_mb << 20:
                return True
            await asyncio.sleep(0.2)
