"""The month's money: the estimate, the alerts, the stop, the turn of the month, and a place that cannot be read."""
import asyncio
import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from fake_bucket import FakeBucket
from server.settings import Settings
from server.shelf import BucketShelf, Down, FolderShelf, Missing, Unsure
from server.spend import Spend

HERE = ZoneInfo("America/Los_Angeles")
PLAIN = dict(container_cpus=1, container_gib=0, usd_cpu_second=1.0, usd_request=0.0, usd_store=0.0, usd_gib_sent=0.0, start_stop_seconds=0.0,
             spend_factor=1.0, book_usd=10.0, stop_usd=120.0, stop_day_usd=0.0,
             alert_usd="30,60,90")  # a dollar for a second, and no limit for a day


class World:
    def __init__(self, shelf, **k):
        self.now = datetime(2026, 12, 16, 12, tzinfo=HERE).timestamp()
        self.s, self.shelf, self.told = replace(Settings(), **{**PLAIN, **k}), shelf, []

    def container(self):
        return Spend(self.s, self.shelf, clock=lambda: self.now, ticks=lambda: self.now,
                     tell=lambda text, **f: self.told.append((f["month"], f.get("step"))))

    def figure(self, month="2026-12"):
        return json.loads(self.shelf.read(f"{month}.json").data)["usd"]

    async def work(self, c, seconds):
        """One request of so many seconds: what the caller is told, or None."""
        c.begin()
        why = await c.resting()
        if not why:
            self.now += seconds
        c.end(0)
        return why


@pytest.fixture
def world(tmp_path):
    return World(FolderShelf(str(tmp_path / "spend")))


def test_what_is_counted(tmp_path):
    w = World(FolderShelf(str(tmp_path)), container_cpus=2, container_gib=4, usd_cpu_second=0.000024, usd_gib_second=0.0000025,
              usd_request=0.00001, usd_gib_sent=0.12, start_stop_seconds=20, spend_factor=1.2)
    c = w.container()
    second = 1.2 * (2 * 0.000024 + 4 * 0.0000025)
    assert c.used == pytest.approx(20 * second)
    c.begin()
    w.now += 3
    c.begin()                                         # two at once are paid for once
    w.now += 4
    c.end(1 << 30)
    w.now += 1.01                                     # each stretch is rounded up to a tenth of a second
    c.end(0)
    w.now += 500                                      # nobody is there: not charged
    assert c._used() == pytest.approx(28.1 * second + 1.2 * (2 * 0.00001 + 0.12))


def test_without_a_word_nothing_is_counted_and_nothing_stops(tmp_path):
    s = Settings()
    assert s.stop_usd == 0 and s.stop_day_usd == 0 and s.alert_usd == "" and not World(FolderShelf(str(tmp_path)), stop_usd=0.0).container().on


def test_no_alert_steps_leave_only_the_stop(tmp_path):
    w = World(FolderShelf(str(tmp_path)), alert_usd="", stop_usd=30.0)

    async def go():
        c = w.container()
        while not await w.work(c, 3):
            await c.tick()
        assert [x for _, x in w.told] == [30]
    asyncio.run(go())


def test_the_start_in_the_cloud_says_when_there_is_no_alarm():
    cloud = {"K_SERVICE": "x", "MCP_STORE": "gcs:b", "MCP_STOP_USD": "120", "MCP_STOP_DAY_USD": "12"}
    said = lambda env: Settings.from_env(env).no_alarm(env)  # noqa: E731
    assert "MCP_ALERT_USD is empty" in said(cloud) and "MCP_ALERT_USD is empty" in said({**cloud, "MCP_ALERT_USD": " , "})
    assert said({**cloud, "MCP_ALERT_USD": "30,60"}) is None and said({}) is None
    assert "nothing is counted" in said({**cloud, "MCP_STOP_USD": "0", "MCP_STOP_DAY_USD": "0", "MCP_ALERT_USD": "30"})


def test_alerts_once_each_and_the_stop(world):
    async def go():
        a, b = world.container(), world.container()
        for _ in range(30):
            for c in (a, b):
                if not await world.work(c, 3):
                    await c.tick()
        assert "month" in await world.work(a, 3) and "month" in await world.work(b, 3)
        # a third container, started anew, knows it too and tells nothing again
        assert "used up" in await world.work(world.container(), 3)
        assert [x for _, x in world.told] == [30, 60, 90, 120]
        assert a.used + b.used == pytest.approx(120, abs=2 * 10 + 3)
        assert world.figure() >= a.used + b.used - 1e-6
    asyncio.run(go())


def test_the_next_month_starts_at_nothing(world):
    async def go():
        c = world.container()
        for _ in range(40):
            await world.work(c, 5)
        assert world.told[-1] == ("2026-12", 120)
        world.now = datetime(2027, 1, 1, 0, 0, 5, tzinfo=HERE).timestamp() - 10     # five seconds before, in California
        assert "used up" in await world.work(c, 1)
        world.now += 10
        assert await world.work(c, 30) is None
        await c.tick()
        assert 30 <= world.figure("2027-01") <= 45 and world.figure() >= 120
        assert world.told[-1] == ("2027-01", 30)
    asyncio.run(go())


def test_work_across_the_turn_of_the_month_is_not_lost(world):
    async def go():
        c = world.container()
        world.now = datetime(2026, 12, 31, 23, 59, 50, tzinfo=HERE).timestamp()
        c.begin()
        assert await c.resting() is None
        world.now += 60
        await c.tick()
        c.end(0)
        await c.close()
        assert world.figure("2026-12") + world.figure("2027-01") == pytest.approx(60)
    asyncio.run(go())


def test_a_container_that_dies_has_paid_and_one_that_ends_gets_its_rest_back(world):
    async def go():
        dies, ends = world.container(), world.container()
        await world.work(dies, 4)
        await world.work(ends, 4)
        assert world.figure() == 20                   # 10 booked ahead by each
        await ends.close()
        assert world.figure() == 14
    asyncio.run(go())


def test_a_long_call_is_counted_while_it_runs(world):
    async def go():
        c = world.container()
        c.begin()
        assert await c.resting() is None
        for _ in range(20):
            world.now += 2
            await c.tick()
            assert world.figure() >= c._used()
    asyncio.run(go())


# ------------------------------------------------------------------ the day
@pytest.fixture
def daily(tmp_path):
    """Twelve dollars a day, a dollar for a second, one booked ahead. It is noon in California."""
    return World(FolderShelf(str(tmp_path / "spend")), stop_day_usd=12.0, book_usd=1.0)


def test_the_day_stops_all_containers_and_the_next_one_begins_at_midnight(daily):
    async def go():
        a, b = daily.container(), daily.container()
        for _ in range(8):
            for c in (a, b):
                await daily.work(c, 1)
        assert 12 - 2 * 1 <= a.used + b.used <= 15     # what is booked ahead counts
        for c in (a, b, daily.container()):           # a third one, started anew, knows it too
            why = await daily.work(c, 1)
            assert why == c.stopped() and "for today" in why and "2026-12-17 08:00 UTC (midnight, America/Los_Angeles)" in why
        assert daily.told == [("2026-12", 12)]        # one line in the log, by one container
        used = a.used + b.used
        daily.now = datetime(2026, 12, 16, 23, 59, 59, tzinfo=HERE).timestamp()
        assert "for today" in await daily.work(a, 1)
        daily.now += 1
        assert a.stopped() is None                    # at midnight, without looking anything up
        assert await daily.work(a, 3) is None and await daily.work(b, 3) is None
        await a.tick(), await b.tick()
        kept = json.loads(daily.shelf.read("2026-12.json").data)
        assert kept["day"] == "2026-12-17" and 6 <= kept["day_usd"] <= 9 and kept["day_told"] == []
        assert kept["usd"] >= used + 6 - 1e-6         # the month goes on
    asyncio.run(go())


def test_days_add_up_to_the_month_and_the_month_still_stops(daily):
    async def go():
        daily.s = replace(daily.s, stop_usd=42.0, alert_usd="30")
        c = daily.container()
        worked, why = [], ""
        for _ in range(5):
            n = 0
            while not (why := await daily.work(c, 1)):
                n += 1
            worked.append(n)
            daily.now += 86400
        assert worked == [11, 11, 11, 8, 0]          # one is always booked ahead
        assert "for this month" in why                # the later end is the one that is told
        assert [x for _, x in daily.told] == [12, 12, 30, 12, 42]
    asyncio.run(go())


def test_work_across_midnight_is_not_lost(daily):
    async def go():
        c = daily.container()
        daily.now = datetime(2026, 12, 16, 23, 59, 58, tzinfo=HERE).timestamp()
        c.begin()
        assert await c.resting() is None
        daily.now += 6
        await c.tick()
        c.end(0)
        await c.close()
        kept = json.loads(daily.shelf.read("2026-12.json").data)
        assert kept["usd"] == pytest.approx(6) and kept["day"] == "2026-12-17" and kept["day_usd"] == pytest.approx(5)  # 1 was booked before
    asyncio.run(go())


def test_a_clock_that_is_behind_does_not_bring_the_old_day_back(daily):
    """One container is past midnight, the other's clock is not: both add to the new day."""
    async def go():
        ahead, behind = daily.container(), daily.container()
        daily.now = datetime(2026, 12, 16, 23, 59, 50, tzinfo=HERE).timestamp()
        assert await daily.work(behind, 1) is None
        ahead.clock = lambda: daily.now + 30
        for _ in range(4):
            assert await daily.work(ahead, 1) is None
            assert await daily.work(behind, 1) is None
        kept = json.loads(daily.shelf.read("2026-12.json").data)
        assert kept["day"] == "2026-12-17" and kept["day_usd"] >= 7
        assert kept["usd"] >= 9 - 1e-6
    asyncio.run(go())


def test_a_clock_far_ahead_is_not_followed(daily):
    """One container's clock is nine days ahead: the others tell of a damaged figure and go on once the day can be true."""
    async def go():
        wrong, right = daily.container(), daily.container()
        assert await daily.work(right, 1) is None
        now = daily.now
        wrong.clock = lambda: daily.now + 9 * 86400
        assert await daily.work(wrong, 1) is None
        daily.now += 2
        assert "cannot look up" in await daily.work(right, 1) and right.day == "2026-12-16"
        assert daily.told == [("2026-12", None)]
        daily.now = now + 8 * 86400                   # one day ahead may be a clock that is a little early
        assert await daily.work(right, 1) is None and right.day == "2026-12-25"
    asyncio.run(go())


def test_the_day_alone(daily):
    async def go():
        daily.s = replace(daily.s, stop_usd=0.0)
        c = daily.container()
        for _ in range(12):
            await daily.work(c, 1)
        assert "for today" in await daily.work(c, 1)
    asyncio.run(go())


class Broken:
    def __init__(self, shelf):
        self.shelf, self.reading, self.writing, self.asked = shelf, None, None, 0

    def read(self, name):
        self.asked += 1
        if self.reading:
            raise self.reading
        return self.shelf.read(name)

    def write(self, *a):
        if self.writing:
            raise self.writing
        return self.shelf.write(*a)


@pytest.mark.parametrize("limit", ["month", "day"])
@pytest.mark.parametrize("side, fault", [("reading", Down("x")), ("writing", Down("x")), ("writing", Unsure("x"))])
def test_when_the_figure_cannot_be_kept(world, side, fault, limit):
    """What is booked ahead may still be used; then no work, soon answered; and it goes on once the place is back."""
    async def go():
        if limit == "day":
            world.s = replace(world.s, stop_usd=0.0, stop_day_usd=120.0)
        world.shelf = shelf = Broken(world.shelf)
        c = world.container()
        assert await world.work(c, 6) is None
        setattr(shelf, side, fault)
        assert await world.work(c, 6) is None         # 4 of the 10 were left
        assert "cannot look up" in await world.work(c, 6)
        n = shelf.asked
        assert "cannot look up" in await world.work(c, 6) and shelf.asked == n     # not every call goes and looks
        assert "cannot look up" in await world.work(world.container(), 6)          # a new one starts with nothing
        setattr(shelf, side, None)
        world.now += 6
        assert await world.work(c, 6) is None
        assert world.figure() >= c.used
    asyncio.run(go())


@pytest.mark.parametrize("data", [b"", b"{", b"{}", b'{"usd": -5, "told": []}', b'{"usd": NaN, "told": []}', b'{"usd": "x", "told": []}',
                                  b'{"usd": 1, "told": [], "day": "2026-12-16"}', b'{"usd": 1, "told": [], "day_usd": 1, "day_told": []}',
                                  b'{"usd": 1, "told": [], "day": "2026-12-16", "day_usd": NaN, "day_told": []}',
                                  b'{"usd": 1, "told": [], "day": "9999", "day_usd": 1, "day_told": []}',
                                  b'{"usd": 1, "told": [], "day": "2027-12-16", "day_usd": 1, "day_told": []}'])
def test_a_spoiled_figure_is_not_taken_for_nothing(world, data):
    world.shelf.write("2026-12.json", data, 0)
    async def go():
        c = world.container()
        assert "cannot look up" in await world.work(c, 1)
        world.now += 10
        assert "cannot look up" in await world.work(c, 1)
    asyncio.run(go())
    assert [x for _, x in world.told] == [None]      # told once
    assert world.shelf.read("2026-12.json").data == data


def test_a_figure_that_is_gone_is_not_taken_for_nothing(world):
    async def go():
        c = world.container()
        assert await world.work(c, 30) is None
        world.shelf.delete("2026-12.json")
        assert "cannot look up" in await world.work(c, 1)
        with pytest.raises(Missing):
            world.figure()
    asyncio.run(go())


def test_a_flood_of_empty_requests_costs_no_more_than_the_time_it_takes(tmp_path):
    """12,000 a second for 20 seconds, default prices: Google would charge 20 seconds and 240,000 requests."""
    w = World(FolderShelf(str(tmp_path)))
    w.s = Settings(stop_usd=120.0, stop_day_usd=12.0)
    c = w.container()
    before = c.used
    for _ in range(240_000):
        c.begin()
        w.now += 1 / 24_000
        c.end(0)
        w.now += 1 / 24_000
    google = 20 * (2 * 0.000024 + 4 * 0.0000025) + 240_000 * 0.4e-6
    assert google <= c.used - before <= 1.25 * google


def test_an_alert_that_fails_stops_nothing(world):
    async def go():
        c = world.container()
        c.tell = lambda *a, **k: 1 / 0
        for _ in range(5):
            assert await world.work(c, 10) is None
    asyncio.run(go())


def test_no_count_and_no_stop_when_switched_off(world):
    async def go():
        world.s = replace(world.s, stop_usd=0.0)
        c = world.container()
        for _ in range(50):
            assert await world.work(c, 10) is None
        await c.tick(), await c.close()
        with pytest.raises(Missing):
            world.figure()
    asyncio.run(go())


def test_the_default_alert_is_one_line_in_the_log(capsys):
    from server.alerts import tell
    tell("hello", step=30)
    line = capsys.readouterr().err
    assert line.count("\n") == 1 and json.loads(line)["alert"] is True and json.loads(line)["step"] == 30


# ------------------------------------------------------------------ whole servers
ABOUT = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "find_parts", "arguments": {"query": "cone"}}}).encode()


def ask(server):
    r = json.loads(server.raw(ABOUT, {"mcp-protocol-version": "2025-11-25"})[1])
    if "error" in r:                          # the gate's own answer once the stop is known
        assert r["id"] == 1
        return r["error"]["message"], True
    r = r["result"]
    return r["content"][0]["text"], bool(r.get("isError"))


@pytest.mark.parametrize("place", ["folder", "bucket"])
def test_two_containers_reach_the_stop_together(start, tmp_path, place):
    """Half a dollar for each request, the questions after the server's health included: 120 are reached by both together, not by each."""
    bucket = FakeBucket() if place == "bucket" else None
    where = {"MCP_STORE": "gcs:models", "STORAGE_EMULATOR_HOST": bucket.address} if bucket else {"MCP_STORE": f"folder:{tmp_path}/both"}
    env = dict(MCP_WORKERS=1, MCP_STOP_USD=120, MCP_STOP_DAY_USD=0, MCP_ALERT_USD="30,60,90", MCP_USD_REQUEST=0.5, MCP_USD_STORE=0, MCP_SPEND_FACTOR=1, MCP_START_STOP_SECONDS=0, MCP_KEEP_UP_SECONDS=0.2, **where)
    servers = [start(look_every=0.5, **env) for _ in "ab"]       # a slow start must not use the money up

    def use(s):
        n = 0
        while n < 1000:
            text, bad = ask(s)
            if bad:
                return n, text
            n += 1
    with ThreadPoolExecutor(2) as pool:
        (n, told), (m, told2) = pool.map(use, servers)
    asked = n + m + sum(s.looks for s in servers)
    assert n and m and 225 <= asked <= 255 and "used up" in told and "used up" in told2, (n, m, asked)
    late = start(**env)                               # a container started afterwards
    assert "used up" in ask(late)[0]
    for method, data in (("POST", b'{"jsonrpc":"2.0","id":7,"method":"tools/list"}'), ("POST", b"{"), ("GET", None), ("DELETE", None)):
        status, text = late.raw(data, method=method)      # everything gets the same short refusal
        assert "used up" in text and len(text) < 400 and (status == 200) is (method == "POST")
    assert json.loads(late.raw(b'{"jsonrpc":"2.0","id":7,"method":"tools/list"}')[1])["id"] == 7
    assert late.health()["ok"]                            # but for the health check
    alerts = [json.loads(line) for s in (*servers, late) for line in s.text().splitlines() if '"alert"' in line]
    assert sorted(a["step"] for a in alerts) == [30, 60, 90, 120]
    if bucket:
        bucket.close()


def test_two_containers_reach_the_day_s_limit_together(start, tmp_path):
    env = dict(MCP_WORKERS=1, MCP_STOP_USD=120, MCP_STOP_DAY_USD=12, MCP_STORE=f"folder:{tmp_path}/both", MCP_USD_REQUEST=0.5, MCP_USD_STORE=0, MCP_SPEND_FACTOR=1, MCP_START_STOP_SECONDS=0)
    servers = [start(**env), start(**env)]
    n = 0
    while not (said := ask(servers[n % 2]))[1]:
        n += 1
        assert n < 40
    for s in (*servers, start(**env)):
        text, bad = ask(s)
        assert bad and "for today" in text and " UTC (midnight, America/Los_Angeles)" in text
        status, text = s.raw(b'{"jsonrpc":"2.0","id":7,"method":"tools/list"}')
        assert status == 200 and "for today" in text and len(text) < 400
        assert s.health()["ok"]
    alerts = [json.loads(line) for s in servers for line in s.text().splitlines() if '"alert"' in line]
    assert [(a["step"], a["stopped"], len(a["day"])) for a in alerts] == [(12, True, 10)]


def test_without_the_store_no_new_work(start):
    bucket = FakeBucket()
    bucket.fail("hang")
    s = start(MCP_WORKERS=1, MCP_STOP_DAY_USD=12, MCP_STORE="gcs:models", STORAGE_EMULATOR_HOST=bucket.address, MCP_STORE_SECONDS=1)
    t0 = time.monotonic()
    text, bad = ask(s)
    assert bad and "cannot look up" in text and time.monotonic() - t0 < 8
    bucket.heal()
    for _ in range(60):
        if not ask(s)[1]:
            break
        time.sleep(0.5)
    assert not ask(s)[1]
    bucket.close()


def test_work_goes_on_being_counted_when_the_caller_hangs_up(start, tmp_path):
    import http.client

    from test_http import slow
    s = start(MCP_WORKERS=1, MCP_STOP_DAY_USD=12, MCP_STORE=f"folder:{tmp_path}/one", MCP_CALL_SECONDS=4, MCP_WORKER_MB=6000, MCP_START_STOP_SECONDS=0,
              MCP_USD_REQUEST=0, MCP_CONTAINER_CPUS=1, MCP_CONTAINER_GIB=0, MCP_USD_CPU_SECOND=1, MCP_SPEND_FACTOR=1, MCP_BOOK_USD=0.1)
    c = http.client.HTTPConnection("127.0.0.1", s.port, timeout=10)
    c.request("POST", "/mcp", json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
        "name": "check_model", "arguments": {"model": slow(200)}}}),
        {"content-type": "application/json", "accept": "application/json, text/event-stream", "mcp-protocol-version": "2025-11-25"})
    time.sleep(0.5)
    c.close()
    time.sleep(6)
    s.stop()
    shelf = FolderShelf(f"{tmp_path}/one/spend")
    assert json.loads(shelf.read(shelf.list()[0].name).data)["usd"] >= 4


def test_what_is_left_is_given_back_when_the_server_ends(start, tmp_path):
    s = start(MCP_WORKERS=1, MCP_STOP_USD=120, MCP_STOP_DAY_USD=12, MCP_STORE=f"folder:{tmp_path}/one", MCP_BOOK_USD=5, MCP_START_STOP_SECONDS=0)
    assert not ask(s)[1]
    shelf = FolderShelf(f"{tmp_path}/one/spend")
    name = shelf.list()[0].name
    assert json.loads(shelf.read(name).data)["usd"] >= 5
    s.stop()
    assert 0 < json.loads(shelf.read(name).data)["usd"] < 0.1
