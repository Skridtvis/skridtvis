"""The gate in front of everything: what it costs to turn a request away must stay small, in memory and in time.

Nobody signs in, and the address a call comes from is not a person: the users of one AI app all come from that app's few
addresses. So the limits are for everybody together, and nothing about who calls is looked at or kept. What little
fairness there is without knowing that, is in pool.py.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time

from . import elsewhere

PATH, HEALTH = "/mcp", "/health"
LARGE = "server.large"     # how many bytes a large request holds
SMALL = 64 << 10      # bytes; a call that adds steps to a draft has a few thousand


class Gate:
    """Around the application. A request is taken whole before anything looks into it, or refused in a word:
      - at most `requests_per_second` (twice that in a burst) and `requests_at_once`, whatever they are for;
      - those above 64 KB at most `large_bytes` together, so that they cannot fill the memory. Only bytes that have arrived count:
        announcing many and sending none takes nothing away from others;
      - with too many items in it: a list of a million empty lists takes 2 MB on the way and 65 once it is read;
      - that does not arrive in time, a small one in 3 seconds, a large one in 10.
    `stopped` gives the sentence for the caller when the money of the day or the month is used up, else None.
    Then everything but /health gets this same short refusal, and nothing large is read."""

    def __init__(self, app, s, stopped=lambda: None, clock=time.monotonic, opens=lambda: None):
        self.app, self.s, self.stopped, self.clock, self.opens = app, s, stopped, clock, opens
        self.inside = self.large = 0
        self.left, self.at = 2.0 * s.requests_per_second, clock()

    def _known(self, headers):
        """Whether the caller has sent the one password. Only its hash is kept here."""
        if not self.s.password_sha256:
            return True
        kind, _, word = next((v for k, v in headers if k == b"authorization"), b"").partition(b" ")
        return kind.lower() == b"bearer" and hmac.compare_digest(hashlib.sha256(word.strip()).hexdigest(), self.s.password_sha256)

    def _another(self):
        now = self.clock()
        self.left = min(2.0 * self.s.requests_per_second, self.left + (now - self.at) * self.s.requests_per_second)
        self.at = now
        if self.left < 1:
            return False
        self.left -= 1
        return True

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        if scope["path"] == HEALTH and scope["method"] == "GET":
            return await self.app(scope, receive, send)       # whoever runs the container must get an answer in a flood too
        if not self._known(scope["headers"]):
            return await _no(send, 401, "This server is closed: it takes calls only with its password, as Authorization: Bearer.")
        if not self._another():
            elsewhere.not_done("busy")
            return await _no(send, 429, "The server gets too many requests at the moment. Try again in a few seconds.")
        post = scope["method"] == "POST" and scope["path"].rstrip("/") == PATH
        if not post:
            if why := self.stopped():
                return await _no(send, 503, why)
            return await (_no(send, 404, "There is nothing here.") if scope["method"] == "POST" else self.app(scope, receive, send))
        counted = False
        try:
            body = await self._whole(scope, receive, send)
            if body is None:
                return
            if why := self.stopped():
                elsewhere.not_done("resting", self.opens())
                return await _no(send, 200, why, _id(body))
            if body.count(b",") > self.s.request_items:
                return await _no(send, 400, "The request has too many items in it. Send fewer steps at once.")
            if self.inside >= self.s.requests_at_once:        # only whole requests count: half-sent ones must not shut others out
                elsewhere.not_done("busy")
                return await _no(send, 503, "The server is busy. Try again in a few seconds.")
            counted = True
            self.inside += 1
            whole = [{"type": "http.request", "body": bytes(body), "more_body": False}]
            del body

            async def again():
                return whole.pop() if whole else await receive()
            await self.app(scope, again, send)
        finally:
            self.inside -= counted
            self.large -= scope.pop(LARGE, 0)

    async def _whole(self, scope, receive, send) -> bytearray | None:
        """The body, or None when the request was refused or its sender has gone. Small ones that are arriving are not counted: no
        more than a few seconds' worth of `requests_per_second` can be there, 64 KB each."""
        length = next((v for k, v in scope["headers"] if k == b"content-length"), b"0")
        size, body, more = int(length) if length.isdigit() else 0, bytearray(), True
        begun = asyncio.get_running_loop().time()
        try:
            async with asyncio.timeout(1.0 if self.stopped() else min(self.s.receive_small_seconds, self.s.receive_seconds)) as limit:
                while more or size > self.s.request_bytes:
                    if size > self.s.request_bytes:
                        return await _no(send, 413, f"The request is too large: at most {self.s.request_bytes:,} bytes.")
                    if size > SMALL and LARGE not in scope:
                        if why := self.stopped():
                            elsewhere.not_done("resting", self.opens())
                            return await _no(send, 503, why)
                        scope[LARGE] = len(body)
                        self.large += len(body)
                        limit.reschedule(begun + self.s.receive_seconds)
                    if LARGE in scope and self.large + size - len(body) > self.s.large_bytes:     # no room for the rest of it
                        elsewhere.not_done("busy")
                        return await _no(send, 503, "The server is busy with other large models. Try again in a few seconds.")
                    message = await receive()
                    if message["type"] != "http.request":
                        return None
                    new = message.get("body", b"")
                    body += new
                    if LARGE in scope:
                        scope[LARGE] += len(new)
                        self.large += len(new)
                    more, size = message.get("more_body", False), max(size, len(body))
        except TimeoutError:
            return await _no(send, 408, "The request did not arrive in time.")
        return body


def _id(body):
    """The number of the question, so that the app can tell its user what the answer says."""
    try:
        found = json.loads(body)["id"]
        return found if isinstance(found, (int, str)) and len(str(found)) < 100 else None
    except (ValueError, KeyError, TypeError, RecursionError):
        return None


async def _no(send, status, why, number=None):
    """An answer without having read the request; the connection ends with it."""
    data = json.dumps({"jsonrpc": "2.0", "id": number, "error": {"code": -32000, "message": why}}).encode()
    await send({"type": "http.response.start", "status": status, "headers": [
        (b"content-type", b"application/json"), (b"content-length", b"%d" % len(data)), (b"connection", b"close"), (b"retry-after", b"5")]})
    await send({"type": "http.response.body", "body": data})
