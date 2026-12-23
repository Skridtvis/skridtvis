"""Where drafts live: on the shelf the settings name, a folder on this machine or a bucket that all containers share.
The interface is hands.store.DraftStore."""
from __future__ import annotations

import logging
import os
import threading
import time

from hands.store import ID, DraftConflict, DraftStore, DraftUnknown, new_id

from .shelf import BucketShelf, Changed, FolderShelf, Missing, Shelf, Unsure

log = logging.getLogger("server.drafts")
__all__ = ["DraftConflict", "DraftStore", "DraftUnknown", "Drafts", "Full", "open_shelf", "open_store"]


class Full(RuntimeError):
    """There is no room for another draft."""


class Drafts:
    """Drafts on a shelf, one thing each, with its revision.

    When the room is nearly used up (a twentieth is kept free), the ones saved longest ago go, but none that was saved within the
    last `safe` seconds. If those alone fill the room, no new draft is begun until some have aged: nobody can push out what others
    work on.

    What is there is known from the last look at the list and from what this container has written since, so a new draft that does
    not fit is refused at any moment, also before the first look and while a long sweep runs. A look comes at the start, every
    hour, and each time this container has written a twentieth of what is allowed; at a tenth a new draft waits for it. Two things
    can pass the limits: drafts that exist always go on and may grow; and what other containers have begun since this one's last
    look is not known here, so each container may go up to about a tenth too far.
    """

    HEAD = 40       # bytes the shelf adds to each, at most

    def __init__(self, shelf: Shelf, ttl: float, most: int, most_bytes: int, safe: float = 7200, clock=time.time):
        self.shelf, self.ttl, self.most, self.most_bytes, self.safe, self.clock = shelf, ttl, most, most_bytes, safe, clock
        self._listed: dict[str, int] | None = None   # the drafts of the last list, less those swept since: bytes. None: never looked
        self._size = 0                  # of those together
        self._new: dict[str, list] = {}  # begun by this container and not in that list: [bytes, whether the writing is over]
        self._grown = 0                 # bytes written to drafts that exist since then: at most so much have they grown
        self._looked = -1e9
        self._state = threading.Lock()      # around these figures, for a moment only
        self._looking = threading.Lock()    # one look at the list at a time
        self._tidying = threading.Lock()    # one sweep at a time

    def _name(self, draft_id):
        if not isinstance(draft_id, str) or not ID.fullmatch(draft_id):
            raise DraftUnknown(draft_id)
        return draft_id

    # ------------------------------------------------------------ the room
    def _there(self):
        """(drafts, bytes), as far as this container can know; rather too many than too few."""
        return len(self._listed) + len(self._new), self._size + self._written_since()

    def _written_since(self):
        return self._grown + sum(x[0] for x in self._new.values())

    def _wrote(self, share):
        """Whether this container has written more than this share of what is allowed since it last looked, or never did."""
        return self._listed is None or len(self._new) > self.most * share or self._written_since() > self.most_bytes * share

    def _look(self, only_if=lambda: True):
        """Reads the list anew; a sweep may be running beside."""
        with self._looking:
            with self._state:
                if not only_if():
                    return None         # somebody else has looked while we waited
                over, grown = {i for i, x in self._new.items() if x[1]}, self._grown     # these the list will show
            there = [x for x in self.shelf.list() if ID.fullmatch(x.name)]
            with self._state:
                self._listed, self._looked = {x.name: x.size for x in there}, time.monotonic()
                self._size = sum(self._listed.values())
                self._new = {i: x for i, x in self._new.items() if i not in over and i not in self._listed}
                self._grown -= grown
            return there

    def _take(self, draft_id, size):
        """Keep room for a new draft, or raise Full. Without an id: only ask."""
        much = lambda: self._wrote(0.1)  # noqa: E731
        with self._state:
            wait = much()
        if wait:
            self._look(much)
        with self._state:
            count, used = self._there()
            full = count >= self.most or used + size > self.most_bytes
            if draft_id and not full:
                self._new[draft_id] = [size, False]
            look = full and time.monotonic() - self._looked > 60
        if look:
            self._tidy_beside()         # a long list must not keep the caller waiting
        if full:
            raise Full

    def room(self):
        """Full when no new draft can be begun. Looks again once a minute."""
        self._take(None, 1)

    def create(self, data):
        draft_id = new_id()
        self._take(draft_id, len(data) + self.HEAD)
        try:
            revision = self.shelf.write(draft_id, data, 0)
        except Unsure:
            self._written(draft_id)     # it may be there, so it keeps its room until the next look
            raise
        except BaseException:
            with self._state:
                self._new.pop(draft_id, None)
            raise
        self._written(draft_id)
        return draft_id, revision

    def load(self, draft_id):
        try:
            kept = self.shelf.read(self._name(draft_id))
        except Missing:
            raise DraftUnknown(draft_id) from None
        if kept.saved + self.ttl <= self.clock():
            raise DraftUnknown(draft_id)
        return kept.data, kept.revision

    def save(self, draft_id, data, revision):
        try:
            now = self.shelf.write(self._name(draft_id), data, revision)
        except Changed:
            self.load(draft_id)         # DraftUnknown when it is gone, not changed
            raise DraftConflict(draft_id) from None
        self._written(None, len(data))
        return now

    def delete(self, draft_id):
        self.shelf.delete(self._name(draft_id))

    def _written(self, new, size=0):
        with self._state:
            if new in self._new:
                self._new[new][1] = True
            self._grown += size
            due = self._wrote(0.05)
        if due:
            self._tidy_beside()         # the caller does not wait for it

    def _tidy_beside(self):
        if not self._looking.locked():
            threading.Thread(target=self._tidy, daemon=True).start()

    def _tidy(self):
        try:
            if self._tidying.locked():
                self._look()            # a sweep is running: it learns from this what is there
            else:
                self.purge()
        except Exception:
            log.exception("making room for drafts failed")

    def purge(self):
        if not self._tidying.acquire(blocking=False):
            return 0
        try:
            now, gone = self.clock(), 0
            for x in sorted(self._look(), key=lambda x: x.saved):
                with self._state:
                    count, size = self._there()
                wanted = count > self.most * 0.95 or size > self.most_bytes * 0.95
                if x.saved + self.ttl > now and not (wanted and x.saved + self.safe <= now):
                    break
                if self.shelf.delete(x.name, x.revision):      # only as listed: a draft saved since then stays
                    with self._state:
                        self._size -= self._listed.pop(x.name, 0)      # 0: a later look did not find it any more
                    gone += 1
            return gone
        finally:
            self._tidying.release()


def open_store(s) -> Drafts:
    return Drafts(open_shelf(s.store, "drafts", s.store_seconds, s.google_key), s.draft_hours * 3600, s.drafts, s.drafts_mb << 20, s.draft_safe_hours * 3600)


def open_shelf(where: str, what: str, seconds: float = 8.0, key: str = "") -> Shelf:
    kind, _, rest = where.partition(":")
    if kind == "folder" and rest:
        return FolderShelf(os.path.join(rest, what))
    if kind == "gcs" and rest:
        return BucketShelf(rest, what + "/", seconds, key=key)
    raise SystemExit(f"MCP_STORE must be folder:/path or gcs:bucket, not {where!r}")
