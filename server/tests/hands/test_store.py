import multiprocessing
import os
import threading

import pytest

from hands import DraftConflict, DraftUnknown, FolderStore, Limits, build, model

PUT = lambda i, name=None: {"op": "put", "part": "3005", "at": [2 * i, 0, 0], **({"name": name} if name else {})}  # noqa: E731


def test_round_trip_and_ids(tmp_path):
    s = FolderStore(str(tmp_path / "d"))
    ids = {s.create(b"x\ny")[0] for _ in range(50)}
    assert len(ids) == 50 and all(len(i) == 34 for i in ids)
    i = ids.pop()
    assert s.load(i) == (b"x\ny", 1)
    assert s.save(i, b"z", 1) == 2 and s.load(i) == (b"z", 2)
    with pytest.raises(DraftConflict):
        s.save(i, b"w", 1)
    assert s.load(i) == (b"z", 2)
    s.delete(i)
    for bad in (i, "d_x", "../x", "d_" + "0" * 32, "", None, 5):
        with pytest.raises(DraftUnknown):
            s.load(bad)
    assert os.stat(tmp_path / "d").st_mode & 0o077 == 0


def test_expiry(tmp_path):
    now = [1000.0]
    s = FolderStore(str(tmp_path), ttl=60, clock=lambda: now[0])
    a, _ = s.create(b"a")
    now[0] += 59
    s.save(a, b"b", 1)  # a save starts the time again
    b, _ = s.create(b"c")
    now[0] += 59
    assert s.load(a)[0] == b"b"
    now[0] += 1
    with pytest.raises(DraftUnknown):
        s.load(a)
    with pytest.raises(DraftUnknown):
        s.save(a, b"z", 2)
    assert s.purge() == 2 and not [f for f in os.listdir(tmp_path) if f.startswith("d_")]


def test_the_oldest_drafts_make_room(tmp_path):
    now = [1000.0]
    s = FolderStore(str(tmp_path), clock=lambda: now[0], most=10, most_bytes=10_000)
    ids = []
    for _ in range(10):
        now[0] += 1
        ids.append(s.create(b"x")[0])
    now[0] += 1
    s.save(ids[0], b"y", 1)                       # the oldest by its start, but just worked on
    now[0] += 1
    last, _ = s.create(b"x")
    assert s.load(ids[0])[0] == b"y" and s.load(last)[0] == b"x"
    with pytest.raises(DraftUnknown):
        s.load(ids[1])
    kept = [f for f in os.listdir(tmp_path) if f.startswith("d_")]
    assert len(kept) <= 10
    now[0] += 1
    big, _ = s.create(b"z" * 9000)                # by size as well
    now[0] += 1
    new, _ = s.create(b"z" * 5000)
    assert s.load(new)[0] == b"z" * 5000
    with pytest.raises(DraftUnknown):
        s.load(big)


def test_the_limit_holds_for_two_servers_on_one_folder(tmp_path):
    a, b = (FolderStore(str(tmp_path), most=20) for _ in range(2))
    for _ in range(40):
        a.create(b"a"), b.create(b"b")
    assert a.purge() == 0 and len([f for f in os.listdir(tmp_path) if f.startswith("d_")]) <= 20


def test_files_left_by_a_crash_are_swept(tmp_path):
    s = FolderStore(str(tmp_path))
    i, _ = s.create(b"x")
    old, new, other = tmp_path / f"{i}.0011aabb.tmp", tmp_path / f"{i}.0011aabc.tmp", tmp_path / "notes.tmp"
    for f in (old, new, other):
        f.write_bytes(b"half")
    os.utime(old, (1, 1))
    os.utime(other, (1, 1))
    s.purge()
    assert not old.exists() and new.exists() and other.exists() and s.load(i)[0] == b"x"


def test_build_calls(tmp_path):
    s = FolderStore(str(tmp_path))
    one = build(s, [PUT(0, "a"), PUT(1, "b"), {"op": "attach", "part": "3005", "on": "nobody"}])
    assert one["draft"] and not one["ok"] and one["parts"] == 2 and one["ops"] == 2
    two = build(s, [PUT(2, "c")], draft=one["draft"], undo=1)
    assert two["undone"] == 1 and two["parts"] == 2 and two["ok"] and two["draft"] == one["draft"]
    assert model(s, one["draft"])["ldr"] == two["ldr"] != one["ldr"]
    assert build(s, [], draft=one["draft"], undo=1)["parts"] == 1
    with pytest.raises(ValueError, match="only with a draft"):
        build(s, [], undo=1)
    with pytest.raises(DraftUnknown):
        build(s, [], draft="d_" + "0" * 32)
    assert build(s, [{"op": "dance"}])["draft"] is None  # nothing placed, nothing kept


def test_a_call_that_makes_no_sense_changes_nothing(tmp_path):
    s = FolderStore(str(tmp_path))
    i = build(s, [PUT(0), PUT(1)])["draft"]
    before = s.load(i)
    with pytest.raises(ValueError, match="too many ops"):
        build(s, [PUT(k) for k in range(5)], draft=i, undo=1, limits=Limits(ops_per_call=3))
    assert s.load(i) == before
    build(s, [{"op": "dance"}], draft=i)  # only refused ops: no new revision either
    assert s.load(i) == before


def test_threads_wait_for_each_other(tmp_path):
    s = FolderStore(str(tmp_path))
    i = build(s, [PUT(0, "a")])["draft"]
    ts = [threading.Thread(target=build, args=(s, [PUT(k + 1, f"t{k}")], i)) for k in range(8)]
    [t.start() for t in ts], [t.join() for t in ts]
    assert model(s, i)["parts"] == 9


def _racer(folder, draft, k, gate, out):
    class Slow(FolderStore):
        def load(self, d):
            got = super().load(d)
            gate.wait()  # both have read the draft before either goes on
            return got
    try:
        build(Slow(folder), [PUT(k + 1, f"t{k}")], draft)
        out.put((k, "kept"))
    except DraftConflict as e:
        out.put((k, str(e)))


def test_two_processes_on_one_draft(tmp_path):
    """One is kept, the other is told; neither is mixed into the other or lost without a word."""
    s = FolderStore(str(tmp_path))
    i = build(s, [PUT(0, "a")])["draft"]
    ctx = multiprocessing.get_context("spawn")
    gate, out = ctx.Barrier(2), ctx.Queue()
    ps = [ctx.Process(target=_racer, args=(str(tmp_path), i, k, gate, out)) for k in range(2)]
    [p.start() for p in ps]
    got = dict(out.get(timeout=60) for _ in ps)
    [p.join() for p in ps]
    winner = [k for k, v in got.items() if v == "kept"]
    assert len(winner) == 1 and "send it again" in got[1 - winner[0]]
    assert model(s, i)["parts"] == 2 and s.load(i)[1] == 2
    assert not [f for f in os.listdir(tmp_path) if f.endswith(".tmp")]
