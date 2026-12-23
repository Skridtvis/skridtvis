"""Cuts off connections that do not send their request, or do not fetch their answer, in time. Uvicorn has a limit for a connection that rests between
two requests, but none for one that has begun a request, or never begins."""
from __future__ import annotations

import h11
from uvicorn.protocols.http.h11_impl import H11Protocol


def protocol(seconds: float):
    """The HTTP protocol for uvicorn, with a limit on the time one request may take to arrive, headers and body."""

    class InTime(H11Protocol):
        _limit = _unread = None

        def connection_made(self, transport):
            super().connection_made(transport)
            self._limit = self.loop.call_later(seconds, self._cut)

        def data_received(self, data):
            super().data_received(data)
            state = self.conn.their_state
            arriving = state is h11.SEND_BODY or state is h11.IDLE and bool(self.conn.trailing_data[0])
            if arriving and self._limit is None:
                self._limit = self.loop.call_later(seconds, self._cut)  # from its first bytes on, however slowly it drips
            elif not arriving:
                self._stop()

        def pause_writing(self):
            super().pause_writing()
            self._unread = self._unread or self.loop.call_later(seconds, self._cut)  # its answer fills the line

        def resume_writing(self):
            super().resume_writing()
            self._fetched()

        def _fetched(self):
            if self._unread is not None:
                self._unread.cancel()
                self._unread = None

        def connection_lost(self, exc):
            self._stop()
            self._fetched()
            super().connection_lost(exc)

        def _stop(self):
            if self._limit is not None:
                self._limit.cancel()
                self._limit = None

        def _cut(self):
            self._limit = None
            if not self.transport.is_closing():
                self.transport.abort()

    return InTime
