"""Counts what the server costs, and stops it when the money of the day or of the month is used up.

Google's own figures come hours late, so the server estimates them from what Google charges for: the time in which at
least one request is open in this container, its start and end, the requests, the bytes sent. Everything is taken a
little too high (`spend_factor`, and no free allowance). What is left out is listed in the README.

All containers add to the same two figures, the month's and the day's, in one file per month on the shelf they share. A container books a small sum ahead and works it
off, so most calls need no look at the shelf, and a container that dies has already paid. What is left is given back when
it ends in good order. The order when the shelf does not answer: the sum booked ahead may still be used up, then no
new work until the figure can be read again. A figure that is there but cannot be read is never taken for nothing.

The month is Google's: it begins at midnight in California, and so does our day.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import random
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import alerts
from .shelf import Changed, Down, Missing, Unsure, within

log = logging.getLogger("server.spend")
USED_UP = ("The server has used up its money for this month, so it takes no new work until the next month begins. "
           "Nothing is wrong with your call, and nothing of it was done. Please come back then.")
USED_UP_TODAY = ("The server has used up its money for today, so it takes no new work until the next day begins, at {end}. "
                 "Nothing is wrong with your call, and nothing of it was done. Please come back then.")
UNKNOWN = ("The server cannot look up how much money it has left, so it takes no new work for the moment. "
           "Nothing was done; try again in a minute.")
GIB = 1 << 30


class Sum:
    """One of the two figures, the month's or the day's, as this container knows it."""

    def __init__(self, limit, steps=()):
        self.limit = limit or math.inf
        self.steps = [*steps, self.limit]   # each is told of once
        self.before = 0.0                   # what this container used in earlier months or days
        self.booked = 0.0                   # what it has added to the shared figure, used or not
        self.total = None                   # the shared figure when last seen

    @property
    def reached(self):
        return self.total is not None and self.total >= self.limit

    def left(self, used):
        """Of what this container booked."""
        return self.booked - (used - self.before)

    def turn(self, used):
        """A new one begins: what was booked stays in the old one, what was used beyond it goes into the new one."""
        self.before, self.booked, self.total = min(used, self.before + self.booked), 0.0, None


class Spend:
    def __init__(self, s, shelf, clock=time.time, ticks=time.monotonic, tell=None):
        self.s, self.shelf, self.clock, self.ticks = s, shelf, clock, ticks
        self.tell = tell or alerts.tell
        self.zone = ZoneInfo(s.month_zone)
        self.this_month = Sum(s.stop_usd, sorted(float(x) for x in s.alert_usd.split(",") if x.strip()))
        self.today = Sum(s.stop_day_usd)
        self.sums = (self.this_month, self.today)
        self.on = bool(s.stop_usd or s.stop_day_usd)
        self.rate = s.spend_factor * (s.container_cpus * s.usd_cpu_second + s.container_gib * s.usd_gib_second)  # a second
        self.day = self._day()                         # 2026-12-16; it only ever goes forward
        self.used = s.start_stop_seconds * self.rate   # by this container since its start, estimated
        self.spoiled = ""                              # the month whose damaged figure was told of
        self.seen = self.failed = -1e9
        self.open = 0
        self.since = self.paid = -1e9                  # when this stretch began; until when the time is charged already
        self.lock = asyncio.Lock()

    @property
    def month(self):
        return self.day[:7]

    def _day(self):
        return datetime.fromtimestamp(self.clock(), self.zone).strftime("%Y-%m-%d")

    def opens(self) -> float | None:
        """When work goes on after a stop, in seconds since 1970: the end of the month or of the day. None: there is no stop."""
        why = self.stopped()
        if why is None:
            return None
        day = datetime.strptime(self.day, "%Y-%m-%d")
        end = (day.replace(day=1) + timedelta(days=32)).replace(day=1) if why == USED_UP else day + timedelta(days=1)
        return end.replace(tzinfo=self.zone).timestamp()

    def _day_ends(self):
        """2026-12-17 08:00 UTC (midnight, America/Los_Angeles)"""
        end = datetime.strptime(self.day, "%Y-%m-%d").replace(tzinfo=self.zone) + timedelta(days=1)
        return f"{end.astimezone(timezone.utc):%Y-%m-%d %H:%M} UTC (midnight, {self.s.month_zone})"

    # ------------------------------------------------------------ counting
    def begin(self):
        if not self.open:
            self.since = self.ticks()
        self.open += 1

    def store(self):
        """A draft is read or written."""
        self.used += self.s.spend_factor * self.s.usd_store

    def stopped(self) -> str | None:
        """The sentence for the caller when the money is used up, as last seen; nothing is looked up."""
        if not any(x.reached for x in self.sums):
            return None
        day = self._day()
        if self.this_month.reached and day[:7] <= self.month:
            return USED_UP
        if self.today.reached and day <= self.day:
            return USED_UP_TODAY.format(end=self._day_ends())
        return None

    def end(self, sent: int | None = None):
        """`sent`: the bytes of a request's answer; None: it was the work behind a request, which has no price of its own."""
        self.open -= 1
        if sent is not None:
            self.used += self.s.spend_factor * (self.s.usd_request + sent / GIB * self.s.usd_gib_sent)
        if not self.open:
            # rounded up to a tenth of a second, as Google does, but the same tenth is not charged twice
            begun = max(self.since, self.paid)
            tenths = max(0, math.ceil((self.ticks() - begun) * 10)) / 10
            self.used, self.paid = self.used + tenths * self.rate, begun + tenths

    def _used(self):
        """With the stretch that is running."""
        return self.used + (max(0.0, self.ticks() - max(self.since, self.paid)) * self.rate if self.open else 0.0)

    def _turn(self, day=None):
        """To the day it is now, or to a later one that another container's clock has reached already."""
        day = max(day or "", self._day())
        if day > self.day:
            used = self._used()
            self.today.turn(used)
            if day[:7] > self.month:
                self.this_month.turn(used)
            self.day = day

    # ------------------------------------------------------------ the shared figures
    def _read(self, data):
        """((month's sum, steps told of), (day's sum, steps told of)). The file holds one day, the last one worked on."""
        was = json.loads(data)
        out = [(float(was["usd"]), [float(x) for x in was["told"]])]
        if "day" in was or "day_usd" in was:
            day, amount, told = was["day"], float(was["day_usd"]), [float(x) for x in was["day_told"]]
            if datetime.strptime(day, "%Y-%m-%d").strftime("%Y-%m-%d") != day or day[:7] != self.month:
                raise ValueError("not a day of this month")
            if datetime.strptime(day, "%Y-%m-%d") - datetime.strptime(self._day(), "%Y-%m-%d") > timedelta(days=1):
                raise ValueError("a day that is still to come")     # some clock is wrong: following it would close the server for days
            self._turn(day)
            out.append((amount, told) if day == self.day else (0.0, []))
        else:
            out.append((0.0, []))             # a file written by hand, with the month only
        if not all(math.isfinite(x) and x >= 0 for x, _ in out):
            raise ValueError("not an amount")
        return out

    async def _add(self, ahead: float):
        """Bring the shared figures up to what this container has used, and `ahead` more while there is money."""
        end = self.ticks() + self.s.store_seconds + 2
        while True:
            name = f"{self.month}.json"
            try:
                kept = await within(end - self.ticks(), self.shelf.read, name)
                was, revision = self._read(kept.data), kept.revision
            except Missing:
                if self.this_month.total is not None:
                    raise Down(f"the figure of {self.month} was there and is gone") from None
                was, revision = [(0.0, []), (0.0, [])], 0
            except (ValueError, KeyError, TypeError) as e:
                if self.spoiled != self.month:
                    self.spoiled = self.month
                    self._say(f"The figure of the building server's cost for {self.month} is damaged. It takes no work until somebody mends it.", month=self.month)
                raise Down(f"the figure of {self.month} is there but cannot be read: {e!r}") from None
            if name != f"{self.month}.json":
                continue                      # the month turned while the figure was read
            used = self._used()
            room = all(total - x.booked + used - x.before < x.limit for x, (total, _) in zip(self.sums, was))
            goals, now, due = [], [], []
            for x, (total, told) in zip(self.sums, was):
                mine = used - x.before
                goals.append(mine + ahead if room else max(mine, x.booked))
                now.append(max(0.0, total - x.booked + goals[-1]))
                due.append([step for step in x.steps if step <= now[-1] and step not in told])
            if revision and not any(due) and all(abs(n - total) < 1e-12 for n, (total, _) in zip(now, was)):
                for x, n in zip(self.sums, now):
                    x.total = n
                return
            data = json.dumps({"usd": now[0], "told": was[0][1] + due[0],
                               "day": self.day, "day_usd": now[1], "day_told": was[1][1] + due[1]}).encode()
            try:
                self.store()
                await within(end - self.ticks(), self.shelf.write, name, data, revision)
            except Changed:
                await asyncio.sleep(random.uniform(0.02, 0.5))   # one object takes about one write a second
                continue
            except (Unsure, TimeoutError):
                self._tell(due, now)       # rather twice than never; and this sum may be counted twice, not lost
                raise
            for x, goal, n in zip(self.sums, goals, now):
                x.booked, x.total = goal, n
            self._tell(due, now)
            return

    def _tell(self, due, now):
        for x in due[0]:
            if x >= self.this_month.limit:
                self._say(f"The building server has stopped taking work: its estimated cost for {self.month} has reached {x:g} USD.",
                          month=self.month, step=x, usd=round(now[0], 2), stopped=True)
            else:
                self._say(f"The building server's estimated cost for {self.month} has passed {x:g} USD."
                          + (f" It stops at {self.s.stop_usd:g}." if self.s.stop_usd else ""),
                          month=self.month, step=x, usd=round(now[0], 2), stopped=False)
        for x in due[1]:
            self._say(f"The building server has stopped taking work for today: its estimated cost for {self.day} has reached {x:g} USD. "
                      f"It goes on at {self._day_ends()}.", month=self.month, day=self.day, step=x, usd=round(now[1], 2), stopped=True)

    def _say(self, text, **facts):
        try:
            self.tell(text, **facts)
        except Exception:
            log.exception("an alert could not be sent")

    async def _book(self, ahead):
        try:
            await self._add(ahead)
            self.seen = self.ticks()
            return True
        except (Down, TimeoutError, OSError) as e:
            self.failed = self.ticks()
            log.error("the figures of the cost could not be kept: %s", str(e) or type(e).__name__)
            return False

    def _covered(self):
        used = self._used()
        return self._day() <= self.day and all(x.total is not None and not x.reached and x.left(used) > 0 for x in self.sums)

    async def resting(self) -> str | None:
        """A sentence for the caller when there is to be no more work."""
        if not self.on:
            return None
        if self._covered():
            return None
        async with self.lock:
            self._turn()
            if self._covered():
                return None
            # while stopped, or after a failure, not every call goes and looks
            if (why := self.stopped()) and self.ticks() - self.seen < self.s.look_again_seconds:
                return why
            if self.ticks() - self.failed < min(5.0, self.s.look_again_seconds) or not await self._book(self.s.book_usd):
                return UNKNOWN
            return self.stopped()

    async def keep_up(self):
        """Runs beside the calls: books again before the sum booked ahead is used up, so that long calls are counted too."""
        while True:
            await asyncio.sleep(self.s.keep_up_seconds)
            try:
                await self.tick()
            except Exception:
                log.exception("counting the cost failed")

    async def tick(self):
        if self.on:
            async with self.lock:
                self._turn()
                due = (self.ticks() - self.seen > self.s.look_again_seconds if self.stopped() else
                       min(x.left(self._used()) for x in self.sums) < self.s.book_usd / 2)
                if due and self.ticks() - self.failed > 5:
                    await self._book(self.s.book_usd)

    async def close(self):
        """Give back what was booked and not used."""
        if self.on and self.this_month.booked:
            async with self.lock:
                self._turn()
                await self._book(0.0)


class Counted:
    """Around the whole application: every request counts, whatever it is for and however it ends."""

    def __init__(self, app, spend: Spend, awake):
        self.app, self.spend, self.awake = app, spend, awake      # awake: the clock for the workers' starts (pool.OpenTime)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        sent = 0

        async def counted(message):
            nonlocal sent
            sent += len(message.get("body", b""))
            await send(message)
        self.spend.begin()
        self.awake.begin()
        try:
            await self.app(scope, receive, counted)
        finally:
            self.awake.end()
            self.spend.end(sent)
