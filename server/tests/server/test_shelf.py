"""Drafts outside the server: the shelf, the drafts on it, and real servers that share one."""
import asyncio
import threading
import time

import pytest

from conftest import draft_id
from fake_bucket import FakeBucket
from hands.store import new_id
from server.drafts import DraftConflict, Drafts, DraftUnknown, Full
from server.shelf import BucketShelf, Changed, Down, FolderShelf, Missing, Unsure, within

PUT = {"op": "put", "part": "3001", "colour": "red", "at": [0, 0, 0], "name": "core"}


def put(k):
    return {"op": "put", "part": "3001", "at": [0, 0, 3 * k]}


@pytest.fixture
def bucket():
    b = FakeBucket()
    yield b
    b.close()


@pytest.fixture(params=["folder", "bucket"])
def shelf(request, tmp_path, bucket):
    return FolderShelf(str(tmp_path / "s")) if request.param == "folder" else BucketShelf("models", "x/", 3, address=bucket.address)


def quick(bucket, seconds=2.0, **k):
    return BucketShelf("models", "drafts/", seconds, address=bucket.address, **k)


# ------------------------------------------------------------------ the shelf
def test_written_only_if_nobody_else_wrote(shelf):
    with pytest.raises(Missing):
        shelf.read("a.json")
    one = shelf.write("a.json", b"one\ntwo", 0)
    assert shelf.read("a.json")[:2] == (b"one\ntwo", one) and abs(shelf.read("a.json").saved - time.time()) < 5
    with pytest.raises(Changed):
        shelf.write("a.json", b"x", 0)
    two = shelf.write("a.json", b"three", one)
    with pytest.raises(Changed):
        shelf.write("a.json", b"x", one)
    assert shelf.read("a.json")[:2] == (b"three", two)
    assert [(x.name, x.revision) for x in shelf.list()] == [("a.json", two)]
    shelf.delete("a.json", one)                      # not at that revision any more: it stays
    assert shelf.read("a.json").data == b"three"
    shelf.delete("a.json", two), shelf.delete("a.json")
    assert shelf.list() == []
    for bad in ("../x", "", ".lock", "a/b"):
        with pytest.raises(Missing):
            shelf.read(bad)


def test_many_writers_lose_nothing(shelf):
    shelf.write("n", b"0", 0)

    def add():
        for _ in range(10):
            while True:
                k = shelf.read("n")
                try:
                    shelf.write("n", b"%d" % (int(k.data) + 1), k.revision)
                    break
                except Changed:
                    pass
    ts = [threading.Thread(target=add) for _ in range(4)]
    [t.start() for t in ts], [t.join() for t in ts]
    assert shelf.read("n").data == b"40"


def test_a_write_that_broke_off_but_went_through_is_known_as_ours(bucket):
    s = quick(bucket)
    bucket.fail("break off", "POST", 1)
    rev = s.write("a", b"one", 0)
    assert s.read("a")[:2] == (b"one", rev)
    bucket.fail(503, "POST", 1), bucket.fail(429, "POST", 1)
    assert s.read("a").revision < s.write("a", b"two", rev)


def test_a_write_that_broke_off_and_was_overtaken_is_not_called_lost(bucket):
    """Ours went in unheard, and another container built on it before our second try: neither "kept" nor "not kept" is true."""
    s = quick(bucket)
    rev = s.write("a", b"one", 0)
    bucket.then = lambda: bucket.things.update({"drafts/a": (b"another 1.0\nthree", bucket.generation + 5, time.time())})
    bucket.fail("break off", "POST", 1)
    with pytest.raises(Unsure):
        s.write("a", b"two", rev)
    assert s.read("a").data == b"three"


@pytest.mark.parametrize("fault, kind", [(503, Unsure), ("hang", Unsure), ("trickle", Unsure), (429, Down), (403, Down)])
def test_a_failing_bucket_is_told_in_time(bucket, fault, kind):
    s = quick(bucket, 1.0)
    rev = s.write("a", b"one", 0)
    bucket.fail(fault)
    for act in (lambda: s.read("a"), lambda: s.write("a", b"two", rev)):
        t0 = time.monotonic()
        with pytest.raises(Down) as e:
            act()
        assert time.monotonic() - t0 < 3.5
    assert type(e.value) is kind


def test_no_bucket_and_no_connection(bucket):
    with pytest.raises(Down):
        BucketShelf("other", "", 1, address=bucket.address).write("a", b"x", 0)
    gone = BucketShelf("models", "", 1, address="http://127.0.0.1:9")
    for act in (lambda: gone.read("a"), lambda: gone.write("a", b"x", 0), gone.list):
        with pytest.raises(Down):
            act()


def test_a_stand_in_gets_no_token(bucket):
    quick(bucket).write("a", b"x", 0)
    assert all("authorization" not in {k.lower() for k in h} for *_, h in bucket.seen)


def test_waiting_ends_whatever_the_place_does():
    async def go():
        t0 = time.monotonic()
        with pytest.raises(TimeoutError):
            await within(0.2, time.sleep, 1.5)
        assert time.monotonic() - t0 < 1
    asyncio.run(go())


# ------------------------------------------------------------------ drafts on it
def test_drafts_in_a_bucket(bucket):
    now = [time.time()]
    s = Drafts(quick(bucket, clock=lambda: now[0]), 60, 100, 1 << 20, clock=lambda: now[0])
    d, rev = s.create(b"a\nb")
    assert s.load(d) == (b"a\nb", rev)
    rev2 = s.save(d, b"c", rev)
    with pytest.raises(DraftConflict, match="send it again"):
        s.save(d, b"d", rev)
    assert s.load(d) == (b"c", rev2)
    now[0] += 59
    rev3 = s.save(d, b"e", rev2)                     # a save starts the time again
    now[0] += 59
    assert s.load(d) == (b"e", rev3)
    now[0] += 2
    with pytest.raises(DraftUnknown):
        s.load(d)
    assert s.purge() == 1 and not bucket.things
    with pytest.raises(DraftUnknown):
        s.save(d, b"f", rev3)
    for bad in ("../x", "d_x", None, "spend/2026-12.json"):
        with pytest.raises(DraftUnknown):
            s.load(bad)


def test_old_drafts_make_room_and_recent_ones_never(shelf, bucket):
    bucket.page = 7                                   # the list comes in pages
    ago = [5 * 3600]
    shelf.clock = bucket.now = lambda: time.time() - ago[0]
    s = Drafts(shelf, 24 * 3600, 20, 1 << 20)
    old = [s.create(b"old")[0] for _ in range(8)]
    ago[0] = 3600                                     # an hour ago: within the two that are safe
    mine = [s.create(b"mine")[0] for _ in range(6)]
    ago[0] = 0
    made = refused = 0
    while refused < 3 and made < 60:                  # somebody who wants all the room
        try:
            s.create(b"x")
            made += 1
            refused = 0
        except Full:
            with s._tidying:                          # a sweep that runs beside is over
                pass
            refused += not s.purge()                  # refused, though a whole sweep found nothing that may go
        assert len(shelf.list()) <= 20
    assert made == 14 and len(shelf.list()) == 20     # 20, less the six
    assert all(s.load(d)[0] == b"mine" for d in mine)
    for d in old:
        with pytest.raises(DraftUnknown):
            s.load(d)
    d, rev = mine[0], s.load(mine[0])[1]
    assert s.save(d, b"on", rev)                      # drafts that exist go on
    # room again when they have aged
    s.clock = lambda: time.time() + 3 * 3600
    s.purge()
    assert s.create(b"new")


def test_the_room_holds_while_a_long_sweep_runs(shelf, bucket):
    """A sweep of old drafts that takes long, and somebody who begins new ones all the while, several at once."""
    age = [5 * 3600]
    shelf.clock = bucket.now = lambda: time.time() - age[0]
    s = Drafts(shelf, 24 * 3600, 40, 1 << 20)
    for _ in range(40):
        shelf.write(new_id(), b"old", 0)
    age[0] = 0
    go_on, begun, delete, most = threading.Event(), threading.Event(), shelf.delete, []

    def slow(*a):
        begun.set()
        assert go_on.wait(60)
        return delete(*a)
    shelf.delete = slow
    sweep = threading.Thread(target=s.purge)
    sweep.start()
    assert begun.wait(60)

    def many(n):
        for _ in range(n):
            try:
                s.create(b"x")
            except Full:
                pass
            most.append(len(shelf.list()))
    for n in (8, 60):                                  # while it stands still, and while it goes on
        ts = [threading.Thread(target=many, args=(n,)) for _ in range(4)]
        [t.start() for t in ts], [t.join() for t in ts]
        if n == 8:
            assert set(most) == {40}
            go_on.set()
    sweep.join()
    assert max(most) <= 40 and any(x.saved > time.time() - 3600 for x in shelf.list())


def test_what_is_there_is_known_before_the_first_draft(shelf):
    """A container that has just started does not let one in on the ground that it has not looked yet."""
    for _ in range(5):
        shelf.write(new_id(), b"x", 0)
    with pytest.raises(Full):
        Drafts(shelf, 24 * 3600, 5, 1 << 20).create(b"x")
    assert Drafts(shelf, 24 * 3600, 6, 1 << 20).create(b"x") and len(shelf.list()) == 6


def test_what_another_container_begins_is_seen_after_a_tenth(shelf):
    """Also when the looks that run beside come late: here they never come."""
    a, b = (Drafts(shelf, 24 * 3600, 60, 1 << 20) for _ in "ab")
    a._tidy_beside = b._tidy_beside = lambda: None
    a.room()
    for _ in range(50):
        b.create(b"x")
    with pytest.raises(Full):
        for _ in range(30):
            a.create(b"x")
    assert 60 <= len(shelf.list()) <= 66


def test_a_failed_beginning_gives_its_room_back(bucket):
    s = Drafts(quick(bucket, 0.5), 24 * 3600, 3, 1 << 20)
    s.room()
    bucket.fail(403, "POST")
    for _ in range(5):
        with pytest.raises(Down):
            s.create(b"x")
    bucket.heal()
    for _ in range(3):
        s.create(b"x")
    with pytest.raises(Full):
        s.create(b"x")


def test_the_room_in_bytes(shelf):
    s = Drafts(shelf, 24 * 3600, 1000, 5000)
    with pytest.raises(Full):
        for _ in range(10):
            s.create(b"z" * 1000)
            s.purge()
    assert sum(x.size for x in shelf.list()) <= 5000


def test_half_written_files_are_swept(tmp_path):
    import os
    s = FolderShelf(str(tmp_path))
    s.write("a", b"x", 0)
    old, new = tmp_path / "a.0011aabb.tmp", tmp_path / "a.0011aabc.tmp"
    for x in (old, new):
        x.write_bytes(b"half")
    os.utime(old, (1, 1))
    assert [x.name for x in s.list()] == ["a"] and not old.exists() and new.exists()


def test_reading_while_others_write(bucket):
    """The generation and the bytes come in two answers; they must belong together. Here somebody writes between the two, once or
    several times in every reading."""
    s, other = quick(bucket, 60), quick(bucket, 60)
    wrote, between = {s.write("a", b"0", 0): b"0"}, [0]

    def write():
        if between[0]:
            between[0] -= 1
            data = b"%d" % len(wrote)
            wrote[other.write("a", data, max(wrote))] = data
    bucket.asked = write
    for k in range(12):
        between[0] = k % 4
        got = s.read("a")
        assert not between[0] and got.revision == max(wrote) and got.data == wrote[got.revision]
    assert len(wrote) == 1 + 18


# ------------------------------------------------------------------ whole servers
def cloud(bucket, **k):
    return {"MCP_WORKERS": 1, "MCP_STORE": "gcs:models", "STORAGE_EMULATOR_HOST": bucket.address, "MCP_STORE_SECONDS": 2, **k}


def test_a_draft_goes_on_in_another_container(start, bucket):
    a = start(**cloud(bucket))
    d = draft_id(a.call("build", ops=[PUT])[0])
    a.proc.kill()                                    # no chance to put anything away
    a.proc.wait()
    b = start(**cloud(bucket))
    text, bad, _ = b.call("build", draft=d, ops=[put(1)])
    assert not bad and "2 parts" in text and "Check: passed" in text


def test_two_containers_on_one_draft(start, bucket):
    """Every step is either in the draft or was refused in so many words."""
    a, b = start(**cloud(bucket)), start(**cloud(bucket))
    d = draft_id(a.call("build", ops=[PUT])[0])

    async def both(k):
        return await asyncio.gather(*(s.acall("build", {"draft": d, "ops": [put(2 * k + i + 1)]}) for i, s in enumerate((a, b))))
    kept = clashes = 0
    for k in range(8):
        for text, bad, _ in asyncio.run(both(k)):
            kept += not bad
            clashes += bad
            assert not bad or "same time" in text and "send it again" in text
    assert clashes, "they never met"
    assert f"{1 + kept} parts" in a.call("build", draft=d)[0]


def test_the_store_fails(start, bucket):
    s = start(**cloud(bucket, MCP_BOOK_USD=1))       # enough booked ahead, so that it is the draft that meets the fault
    d = draft_id(s.call("build", ops=[PUT])[0])
    for fault in (503, "hang"):
        bucket.fail(fault)
        t0 = time.monotonic()
        text, bad, _ = s.call("build", draft=d, ops=[put(1)])
        assert bad and "was not changed" in text and "Try again" in text
        text, bad, _ = s.call("build", ops=[PUT])
        assert bad and "has no draft" in text and "d_" not in text
        assert time.monotonic() - t0 < 12
        bucket.heal()
    bucket.fail(503, "POST")                         # it reads, but does not write
    text, bad, _ = s.call("build", draft=d, ops=[put(1)])
    assert bad and "not certain" in text
    assert not s.call("check_model", draft=d)[1]
    bucket.heal()
    text, bad, _ = s.call("build", draft=d, ops=[put(1)])
    assert not bad and "2 parts" in text


def test_calls_for_one_draft_wait_for_each_other(start, bucket):
    """Four at once in one container: all four are kept, none works on an old version."""
    s = start(**cloud(bucket, MCP_WORKERS=2))
    d = draft_id(s.call("build", ops=[PUT])[0])

    async def four():
        return await asyncio.gather(*(s.acall("build", {"draft": d, "ops": [put(k + 1)]}) for k in range(4)))
    answers = asyncio.run(four())
    assert not any(bad for _, bad, _ in answers), answers
    assert "5 parts" in s.call("build", draft=d)[0]


def test_a_draft_cannot_swell(start, bucket):
    s = start(**cloud(bucket, MCP_DRAFT_BYTES=1_000_000))
    long = chr(0x1F600) * 64                         # kept, each of its characters takes twelve
    first = {**PUT, "name": long}
    ops = [first, *({"op": "attach", "part": "3005", "on": [long] * 200, "near": [k % 4 + 0.5, k // 4 + 0.5, 4.75]} for k in range(8))]
    text, bad, _ = s.call("build", ops=ops)
    assert bad and "too large to keep" in text and not [n for n in bucket.things if n.startswith("drafts/")]
    d = draft_id(s.call("build", ops=[first])[0])
    assert s.call("build", draft=d, ops=ops[1:])[1] and "1 part " in s.call("build", draft=d)[0]


def test_no_room_for_new_drafts(start, bucket):
    s = start(**cloud(bucket, MCP_DRAFTS=3))
    first = draft_id(s.call("build", ops=[PUT])[0])
    for _ in range(8):
        text, bad, _ = s.call("build", ops=[PUT])
        time.sleep(0.2)
    assert bad and "no room for new drafts" in text
    assert "2 parts" in s.call("build", draft=first, ops=[put(1)])[0]


def test_the_cloud_needs_the_shared_store():
    from server.settings import Settings
    for env in ({}, {"MCP_STORE": "folder:/data/drafts"}):
        Settings.from_env(env)
        with pytest.raises(SystemExit, match="gcs:bucket"):
            Settings.from_env({**env, "K_SERVICE": "x"})
    cloud = {"MCP_STORE": "gcs:b", "K_SERVICE": "x"}
    for env in (cloud, {**cloud, "MCP_STOP_USD": "120"}, {**cloud, "MCP_STOP_DAY_USD": "12"}):        # no default where it costs money
        with pytest.raises(SystemExit, match="MCP_STOP_DAY_USD"):
            Settings.from_env(env)
    assert Settings.from_env({**cloud, "MCP_STOP_USD": "0", "MCP_STOP_DAY_USD": "0"}).store == "gcs:b"
