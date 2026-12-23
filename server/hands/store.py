"""Where drafts are kept between calls. One small interface; here only a version on a local folder.

A store keeps bytes under an id with a revision number. save() takes the revision the caller read: if someone else saved
in between, it raises DraftConflict and keeps what is there. That is the whole protection against two calls on one
draft, and any store that can write "only if still at revision n" can stand in for the folder.
"""
from __future__ import annotations

import fcntl
import os
import re
import secrets
import time
from contextlib import contextmanager
from typing import Protocol

ID = re.compile(r"d_[0-9a-f]{32}")
TMP = re.compile(ID.pattern + r"\.[0-9a-f]{8}\.tmp")


class DraftUnknown(KeyError):
    """No such draft, or it ran out."""

    def __str__(self):
        return "this draft is unknown, ran out, or went when the server started anew or needed the room; send the whole list of ops again without a draft"


class DraftConflict(RuntimeError):
    """Another call changed the draft in the meantime; nothing was saved."""

    def __str__(self):
        return "another call changed this draft at the same time, so nothing of this call was kept; send it again"


def new_id() -> str:
    return "d_" + secrets.token_hex(16)  # 128 random bits: whoever has the id has the draft


class DraftStore(Protocol):
    def create(self, data: bytes) -> tuple[str, int]: ...                 # (id, revision)
    def load(self, draft_id: str) -> tuple[bytes, int]: ...               # DraftUnknown
    def save(self, draft_id: str, data: bytes, revision: int) -> int: ...  # new revision; DraftConflict, DraftUnknown
    def delete(self, draft_id: str) -> None: ...
    def purge(self) -> int: ...                                           # drafts that ran out, removed


class FolderStore:
    """One file per draft: a first line "<revision> <time saved>", then the data. ttl = seconds after the last save."""

    def __init__(self, folder: str, ttl: float = 24 * 3600, clock=time.time, most: int = 20_000, most_bytes: int = 400 << 20):
        """`most` drafts and `most_bytes` in all: when there are more, the ones saved longest ago go first."""
        self.folder, self.ttl, self.clock, self.most, self.most_bytes = folder, ttl, clock, most, most_bytes
        os.makedirs(folder, mode=0o700, exist_ok=True)

    def _path(self, draft_id):
        if not isinstance(draft_id, str) or not ID.fullmatch(draft_id):
            raise DraftUnknown(draft_id)
        return os.path.join(self.folder, draft_id)

    @contextmanager
    def _lock(self):
        """One lock for the folder, held only while a file is swapped, never while ops run."""
        fd = os.open(os.path.join(self.folder, ".lock"), os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)

    def _read(self, path, head_only=False):
        try:
            with open(path, "rb") as f:
                rev, at = f.readline().split()
                if float(at) + self.ttl <= self.clock():
                    raise DraftUnknown(path)
                return (b"" if head_only else f.read()), int(rev)
        except FileNotFoundError:
            raise DraftUnknown(path) from None

    def _write(self, path, data, rev):
        tmp = f"{path}.{secrets.token_hex(4)}.tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with open(fd, "wb") as f:
            f.write(b"%d %.3f\n" % (rev, self.clock()))
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)

    def create(self, data):
        draft_id = new_id()
        with self._lock():
            self._write(self._path(draft_id), data, 1)
            self._make_room(draft_id)
        return draft_id, 1

    def _make_room(self, but):
        """Called with the lock held. The drafts are counted afresh each time, as another server may use the folder too;
        for 20,000 files that is some hundredths of a second."""
        files = []
        for e in os.scandir(self.folder):
            if ID.fullmatch(e.name):
                st = e.stat()
                files.append((e.name, st.st_size))
        size = sum(n for _, n in files)
        if len(files) <= self.most and size <= self.most_bytes:
            return

        def saved(name):
            with open(os.path.join(self.folder, name), "rb") as f:
                return float(f.readline().split()[1])

        count = len(files)
        for _, name, n in sorted((saved(name), name, n) for name, n in files):
            if count <= self.most * 0.95 and size <= self.most_bytes * 0.95:  # some to spare, so this stays rare
                break
            if name != but:
                os.remove(os.path.join(self.folder, name))
                count, size = count - 1, size - n

    def load(self, draft_id):
        return self._read(self._path(draft_id))

    def save(self, draft_id, data, revision):
        path = self._path(draft_id)
        with self._lock():
            if self._read(path, head_only=True)[1] != revision:
                raise DraftConflict(draft_id)
            self._write(path, data, revision + 1)
            self._make_room(draft_id)
        return revision + 1

    def delete(self, draft_id):
        with self._lock():
            try:
                os.remove(self._path(draft_id))
            except FileNotFoundError:
                pass

    def purge(self):
        n = 0
        with self._lock():
            for f in os.listdir(self.folder):
                if ID.fullmatch(f):
                    try:
                        self._read(os.path.join(self.folder, f), head_only=True)
                    except DraftUnknown:
                        os.remove(os.path.join(self.folder, f))
                        n += 1
                elif TMP.fullmatch(f):  # half-written, left by a process that was stopped
                    path = os.path.join(self.folder, f)
                    if os.stat(path).st_mtime < time.time() - 3600:
                        os.remove(path)
        return n
