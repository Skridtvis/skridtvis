"""For a door in front that knows several servers. It asks with the header `x-elsewhere: 1`: then a call waits only a moment for a
free worker, and an answer that says "busy" carries `x-not-done: busy`, so the door can take the same call to another server.

A door with only one server behind it sends `x-elsewhere: 0`: the marks, without the short wait. `x-caller` is its word for who calls,
a number that means nothing and is new every day; it is used for taking turns (pool.py) and never written down. Both are believed
because a server behind a door is closed to everybody else by its password.

The mark is set only where surely nothing was done. Not when an earlier call for the same draft is still at work here: on another
server the two would run into each other. Without the header nothing changes. `x-not-done: resting` says that the money is used up,
and `x-opens-at` when the next day or month begins (seconds since 1970).
"""
from __future__ import annotations

from contextvars import ContextVar

ASKS, SAYS, OPENS, CALLER = b"x-elsewhere", b"x-not-done", b"x-opens-at", b"x-caller"
_now: ContextVar[dict | None] = ContextVar("elsewhere", default=None)     # of this request; the same dict in all its tasks


def possible() -> bool:
    now = _now.get()
    return bool(now and now["asked"])


def not_done(why: str, opens: float | None = None):
    now = _now.get()
    if now is not None:
        now["why"], now["opens"] = why, opens


def caller() -> str:
    """Who calls, as the door says; empty when nobody says it: then all are one."""
    now = _now.get()
    return now["caller"] if now else ""


class Marked:
    """Around the gate: opens the note for a request, and writes what is in it into the answer's head."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        said = {k: v for k, v in scope["headers"] if k in (ASKS, CALLER)}
        note = {"asked": said.get(ASKS) == b"1", "why": None, "opens": None, "caller": said.get(CALLER, b"")[:64].decode("latin-1")}

        async def marked(message):
            if message["type"] == "http.response.start" and note["why"] and ASKS in said:
                more = [(SAYS, note["why"].encode())] + ([(OPENS, b"%d" % note["opens"])] if note["opens"] else [])
                message = {**message, "headers": [*message.get("headers", ()), *more]}
            await send(message)
        before = _now.set(note)
        try:
            await self.app(scope, receive, marked)
        finally:
            _now.reset(before)
