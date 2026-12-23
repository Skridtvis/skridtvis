"""One small place for things that must outlive a container: named bytes with a revision, written only if nobody else
wrote in between. Two kinds: a folder for one machine, a Google Cloud Storage bucket for many containers.

The bucket is spoken to over its plain JSON interface with the HTTP library that is here anyway. On Google's
machines no key is kept: the machine itself hands out a short-lived token for the service account it runs under. Elsewhere a
key file of a service account is exchanged for such a token.
"""
from __future__ import annotations

import asyncio
import fcntl
import json
import logging
import os
import re
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from typing import NamedTuple, Protocol
from urllib.parse import quote

log = logging.getLogger("server.shelf")
NAME = re.compile(r"[a-z0-9][a-zA-Z0-9_.-]{0,99}")
LARGEST = 32 << 20  # bytes of one thing; a draft of 1,000 parts takes 0.13 MB


class Missing(KeyError):
    """Nothing of this name."""


class Changed(RuntimeError):
    """Somebody else wrote in the meantime; nothing was written."""


class Down(RuntimeError):
    """The place does not answer, or answers with a fault. Nothing was written."""


class Unsure(Down):
    """The place broke off during a write, which may have been kept or not."""


class Kept(NamedTuple):
    data: bytes
    revision: int
    saved: float        # when, in seconds since 1970


class Listed(NamedTuple):
    name: str
    revision: int
    saved: float
    size: int


class Shelf(Protocol):
    def read(self, name: str) -> Kept: ...                              # Missing, Down
    def write(self, name: str, data: bytes, revision: int) -> int: ...   # revision 0: must be new. Changed, Down, Unsure
    def delete(self, name: str, revision: int | None = None) -> bool: ...  # whether it is gone now: not when changed
    def list(self) -> list[Listed]: ...


def _split(raw: bytes) -> tuple[str, float, bytes]:
    """Every thing starts with a line of its own: the mark of the write, and its time."""
    head, _, data = raw.partition(b"\n")
    try:
        mark, saved = head.decode("ascii").split()
        return mark, float(saved), data
    except ValueError:
        raise Down("a kept file without its first line") from None


class FolderShelf:
    """Files in one folder; the revision is the mark in the first line. For one machine: the lock does not reach further."""

    def __init__(self, folder: str, clock=time.time):
        self.folder, self.clock = folder, clock
        os.makedirs(folder, mode=0o700, exist_ok=True)

    def _path(self, name):
        if not NAME.fullmatch(name):
            raise Missing(name)
        return os.path.join(self.folder, name)

    def _get(self, path):
        try:
            with open(path, "rb") as f:
                mark, saved, data = _split(f.read())
            return Kept(data, int(mark), saved)
        except FileNotFoundError:
            raise Missing(path) from None
        except (OSError, ValueError) as e:
            raise Down(str(e)) from None

    def read(self, name):
        return self._get(self._path(name))

    def write(self, name, data, revision):
        path = self._path(name)
        try:
            lock = os.open(os.path.join(self.folder, ".lock"), os.O_RDWR | os.O_CREAT, 0o600)
        except OSError as e:
            raise Down(str(e)) from None
        tmp = f"{path}.{secrets.token_hex(4)}.tmp"
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                now = self._get(path).revision
            except Missing:
                now = 0
            if now != revision:
                raise Changed(name)
            with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                f.write(b"%d %.3f\n" % (now + 1, self.clock()) + data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
            return now + 1
        except OSError as e:      # before the file is put in its place, so nothing was written
            raise Down(str(e)) from None
        finally:
            os.close(lock)

    def delete(self, name, revision=None):
        try:
            if revision is not None and self.read(name).revision != revision:
                return False
            os.remove(self._path(name))
        except (Missing, FileNotFoundError):
            pass
        return True

    def list(self):
        out = []
        for e in os.scandir(self.folder):
            try:
                if e.name.endswith(".tmp"):       # half-written, left by a process that was stopped
                    if e.stat().st_mtime < time.time() - 3600:
                        os.remove(e.path)
                elif NAME.fullmatch(e.name) and e.is_file():
                    with open(e.path, "rb") as f:
                        mark, saved, _ = _split(f.readline())
                    out.append(Listed(e.name, int(mark), saved, e.stat().st_size))
            except FileNotFoundError:
                pass
        return out


class BucketShelf:
    """Objects in a Google Cloud Storage bucket. The revision is the object's generation, and every write carries the
    condition "only if still at this generation", which Google checks in one step with the write.

    A write that breaks off is tried again with the same condition. If the first try did go through, the second is told
    "changed", and the mark in the first line shows that it was our own.
    """

    def __init__(self, bucket: str, prefix: str = "", seconds: float = 8.0, clock=time.time, address: str | None = None,
                 key: str = ""):
        import httpx2
        self.http = httpx2
        self.bucket, self.prefix, self.seconds, self.clock = bucket, prefix, seconds, clock
        # STORAGE_EMULATOR_HOST is the name Google's own libraries use; a stand-in is never sent a token
        stand_in = address or os.environ.get("STORAGE_EMULATOR_HOST", "")
        if stand_in and "://" not in stand_in:
            stand_in = "http://" + stand_in
        self.address, self.with_token = (stand_in or "https://storage.googleapis.com").rstrip("/"), not stand_in
        self.client = httpx2.Client(timeout=httpx2.Timeout(min(3.0, seconds), connect=min(2.0, seconds)), trust_env=False,
                                    limits=httpx2.Limits(max_connections=32, keepalive_expiry=60))
        self._token = ("", 0.0)
        self.key = None
        if key:
            try:
                with open(key, encoding="utf-8") as f:
                    found = json.load(f)
                self.key = {k: found[k] for k in ("client_email", "private_key", "private_key_id", "token_uri")}
            except (OSError, ValueError, KeyError, TypeError) as e:
                raise SystemExit(f"MCP_GOOGLE_KEY is not a readable key file of a service account ({type(e).__name__})") from None

    # ------------------------------------------------------------ one request
    def _bearer(self):
        token, until = self._token
        if time.time() > until - 60:
            r = self._exchange() if self.key else self.client.get(
                "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token",
                headers={"Metadata-Flavor": "Google"})
            r.raise_for_status()
            got = r.json()
            token = got["access_token"]
            self._token = (token, time.time() + float(got["expires_in"]))
        return {"authorization": "Bearer " + token}

    def _exchange(self):
        """A token for an hour, for the key: a statement signed with it, as Google describes for servers of one's own."""
        import jwt
        now = int(time.time())
        signed = jwt.encode({"iss": self.key["client_email"], "aud": self.key["token_uri"], "iat": now, "exp": now + 3600,
                             "scope": "https://www.googleapis.com/auth/devstorage.read_write"},
                            self.key["private_key"], algorithm="RS256", headers={"kid": self.key["private_key_id"]})
        return self.client.post(self.key["token_uri"],
                                data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": signed})

    def _once(self, method, url, end, params, body):
        """(status, body). Reads in pieces, so that a trickling answer ends at the time limit as well."""
        headers = self._bearer() if self.with_token else {}
        if body is not None:
            headers["content-type"] = "application/octet-stream"
        with self.client.stream(method, self.address + url, params=params, content=body, headers=headers) as r:
            got = bytearray()
            for piece in r.iter_bytes():
                got += piece
                if time.monotonic() > end or len(got) > LARGEST:
                    raise self.http.ReadTimeout("too slow or too long an answer")
            return r.status_code, bytes(got)

    def _ask(self, method, url, params=None, body=None, end=None):
        """Until there is an answer that settles it, or the time is up: (status, body, whether an earlier try broke off)."""
        end = end or time.monotonic() + self.seconds
        pause, broke_off, why = 0.1, False, ""
        while True:
            try:
                status, got = self._once(method, url, end, params, body)
                if status < 400 or status in (404, 412):
                    return status, got, broke_off
                why = f"status {status}"
                if status == 401:
                    self._token = ("", 0.0)
                elif status == 429:        # too many: surely not carried out. One object takes about one write a second
                    pause = max(pause, 0.4)
                elif status < 500 and status != 408:
                    break                  # no right to it, or a fault of ours: trying again does not help
                else:
                    broke_off = True
            except self.http.ConnectError, self.http.ConnectTimeout, self.http.PoolTimeout:
                why = "no connection"      # it never got there
            except (self.http.HTTPError, self.http.StreamError) as e:
                why, broke_off = type(e).__name__, True
            except (ValueError, KeyError) as e:
                why = f"no token: {type(e).__name__}"
            wait = pause * (0.5 + secrets.randbelow(1000) / 1000)
            if time.monotonic() + wait >= end:
                break
            time.sleep(wait)
            pause = min(pause * 2, 2.0)
        log.error("the bucket did not do it: %s %s", method, why)
        raise (Unsure if broke_off and method != "GET" else Down)(why)

    # ------------------------------------------------------------ the shelf
    def _object(self, name):
        if not NAME.fullmatch(name):
            raise Missing(name)
        return f"/storage/v1/b/{quote(self.bucket, safe='')}/o/{quote(self.prefix + name, safe='')}"

    def _read(self, name, end=None):
        """First which generation is there, then exactly that one. Google documents no header for the generation in this kind of
        download, so it takes two questions."""
        end = end or time.monotonic() + self.seconds
        while time.monotonic() < end:
            status, raw, _ = self._ask("GET", self._object(name), {"fields": "generation"}, end=end)
            if status != 200:
                raise Missing(name)
            try:
                generation = int(json.loads(raw)["generation"])
            except (ValueError, KeyError, TypeError):
                raise Down("an answer without a generation") from None
            status, raw, _ = self._ask("GET", self._object(name), {"alt": "media", "generation": str(generation)}, end=end)
            if status == 200:
                mark, saved, data = _split(raw)
                return mark, Kept(data, generation, saved)
            # somebody has written in between: that generation is gone
        raise Down("changed all the time")

    def read(self, name):
        return self._read(name)[1]

    def write(self, name, data, revision):
        if not NAME.fullmatch(name):
            raise Missing(name)
        end, mark = time.monotonic() + self.seconds, secrets.token_hex(8)
        status, raw, broke_off = self._ask(
            "POST", f"/upload/storage/v1/b/{quote(self.bucket, safe='')}/o",
            {"uploadType": "media", "name": self.prefix + name, "ifGenerationMatch": str(revision)},
            b"%s %.3f\n" % (mark.encode(), self.clock()) + data, end)
        if status == 404:
            log.error("there is no such bucket")
            raise Down("no bucket")
        if status == 412:
            if not broke_off:
                raise Changed(name)
            try:
                found, kept = self._read(name, end)
            except (Missing, Down):
                raise Unsure("a write broke off") from None
            if found == mark:
                return kept.revision       # our own first try had gone through
            raise Unsure("a write broke off, and another followed")  # ours may lie beneath it
        try:
            return int(json.loads(raw)["generation"])
        except (ValueError, KeyError, TypeError):
            raise Unsure("an answer without a generation") from None

    def delete(self, name, revision=None):
        return self._ask("DELETE", self._object(name), {"ifGenerationMatch": str(revision)} if revision else None)[0] != 412

    def list(self):
        from datetime import datetime
        out, page, end = [], None, time.monotonic() + 300
        while True:
            params = {"prefix": self.prefix, "maxResults": "1000", "fields": "nextPageToken,items(name,generation,timeCreated,size)"}
            if page:
                params["pageToken"] = page
            status, raw, _ = self._ask("GET", f"/storage/v1/b/{quote(self.bucket, safe='')}/o", params,
                                          end=min(end, time.monotonic() + self.seconds))
            if status != 200:
                raise Down("no bucket")
            try:
                got = json.loads(raw)
                out += [Listed(o["name"][len(self.prefix):], int(o["generation"]), datetime.fromisoformat(o["timeCreated"]).timestamp(),
                               int(o["size"])) for o in got.get("items", [])]
            except (ValueError, KeyError, TypeError):
                raise Down("a list that cannot be read") from None
            page = got.get("nextPageToken")
            if not page:
                return out


# A place that hangs must not hang a call: the work goes on in threads of its own, and whoever waits stops waiting.
_threads = ThreadPoolExecutor(32, "shelf")


async def within(seconds: float, fn, *args):
    """TimeoutError when it takes longer; what was begun may then still come to its end."""
    return await asyncio.wait_for(asyncio.get_running_loop().run_in_executor(_threads, fn, *args), seconds)
