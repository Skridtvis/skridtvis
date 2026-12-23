"""Keeps the shapes the renderer leaves on disk within a limit. render.py only ever adds to them.

Drawing holds the folder's lock together with others, making and dropping files needs it alone: no shape goes while somebody
draws with it, and nobody else adds one while room is made for it. A shape's file time says when it was last used, to the hour.
"""
from __future__ import annotations

import contextlib
import fcntl
import os
import time

KEPT = "made-ahead.txt"   # shapes made when the server was put together: they are neither counted nor dropped, as
                          # taking them away would give no memory back in a container
HOUR = 3600


def _folder():
    return os.path.join(os.environ["KIT_CACHE"], "tricache-plain1")  # the renderer's TRI


@contextlib.contextmanager
def lock(alone: bool = False):
    with open(os.path.join(os.environ["KIT_CACHE"], ".in-use"), "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX if alone else fcntl.LOCK_SH)
        yield


def _kept() -> set[str]:
    try:
        with open(os.path.join(os.environ["KIT_CACHE"], KEPT)) as f:
            return set(f.read().split("\n"))
    except FileNotFoundError:
        return set()


def keep():
    """Mark the shapes that are here now as made ahead."""
    with open(os.path.join(os.environ["KIT_CACHE"], KEPT), "w") as f:
        f.write("\n".join(sorted(n for n in os.listdir(_folder()) if n.endswith(".tri"))))


def size_of(mod, part: str) -> int:
    """How many bytes the renderer's shape of this part will take, without making it: 40 for a triangle (its points and its colour). Goes the way of its walk()."""
    seen = _triangles.setdefault(mod, {})

    def count(name, depth=0):
        name = mod.plain(name)
        if not name:
            return 0        # lettering on a stud, which is never drawn
        name = name.lower().replace("/", "\\")
        if name not in seen:
            path, n = mod.find(name), 0
            for t in mod.lines(path) if path and depth < 15 else ():
                if t and t[0] in ("3", "4"):
                    n += int(t[0]) - 2
                elif len(t) >= 15 and t[0] == "1":
                    n += count(" ".join(t[14:]), depth + 1)
            seen[name] = n
        return seen[name]
    return 8 + 40 * count(part)


_triangles: dict = {}     # for each renderer (there is one): name of a file: its triangles


def _name(part):
    return part.lower().replace("\\", "_").replace("/", "_") + ".tri"


def _path(part):
    return os.path.join(_folder(), _name(part))


@contextlib.contextmanager
def ready(mod, parts, most_bytes: int, limit: int, seconds: float = 10.0):
    """With the shapes of these parts on disk, for as long as the body runs. `most_bytes`: what they may take together, `limit`: what
    the folder may hold (made-ahead ones not counted in this). It never holds more: room is made before a shape is."""
    end = time.monotonic() + seconds
    while True:
        _make(mod, parts, most_bytes, limit, end)
        with lock():
            if all(os.path.exists(_path(p)) for p in parts):      # or somebody else needed room in between
                yield
                return


def _make(mod, parts, most_bytes, limit, end):
    """The shapes of these parts, made where missing. ValueError when they are too large, or when making them goes on after `end`:
    those made so far stay, so the next try gets further. A part that was begun is finished; the slowest one alone takes a
    cloud processor about 20 seconds. While one is made nobody else draws or makes any: with two workers only one draws anyway."""
    total, now = 0, time.time()
    kept, mine = _kept(), {_name(p) for p in parts}
    made = False  # every call gets at least one further
    for k, part in enumerate(parts):
        f = _path(part)
        try:
            st = os.stat(f)
            size = st.st_size
            if _name(part) not in kept and st.st_mtime < now - HOUR:
                os.utime(f)
        except FileNotFoundError:
            st = None
            if made and time.monotonic() > end:
                raise ValueError(f"Many parts of this model are being drawn for the first time, which takes longer than one call may: "
                                 f"{k:,} of its {len(parts):,} different parts are ready. Send the same call again and it goes on from "
                                 "there, or draw a smaller part of the model.") from None
            size = size_of(mod, part)
        total += size
        if total > most_bytes:
            raise ValueError("The parts of this model have too much detail together for one picture. Draw a smaller part of the model.")
        if st is None:
            with lock(alone=True):
                _drop(limit - size, kept | mine)
                mod.ensure(part)
            made = True


def trim(most_bytes: int) -> int:
    """Drop the shapes used longest ago until the rest fits, with a tenth to spare. Returns how many went."""
    if sum(size for _, size, name in _there(_kept())) <= most_bytes:
        return 0
    with lock(alone=True):
        return _drop(most_bytes, _kept())


def _there(but):
    """(time, size, name) of every file of the folder that is not made ahead and not in `but`."""
    out = []
    for e in os.scandir(_folder()):
        if e.name not in but:
            with contextlib.suppress(FileNotFoundError):
                st = e.stat()
                out.append((st.st_mtime, st.st_size, e.name))
    return out


def _drop(most_bytes: int, but: set[str]) -> int:
    """As trim, for who holds the lock alone; files in `but` count, unless they were made ahead, and stay."""
    files = _there(_kept())
    total, gone = sum(f[1] for f in files), 0
    if total <= most_bytes:
        return 0
    # nobody draws now, so a half-written file belongs to a worker that was stopped
    for at, size, name in sorted(files, key=lambda f: (not f[2].endswith(".tmp"), f[0])):
        if total <= most_bytes * 0.9 and not name.endswith(".tmp"):
            break
        if name not in but:
            os.remove(os.path.join(_folder(), name))
            total -= size
            gone += 1
    return gone
