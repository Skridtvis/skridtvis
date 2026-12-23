"""Every limit and every place, in one spot. Each can be set by an environment variable: MCP_ and the name in capitals,
except HOST (MCP_HOST) and PORT, LDRAW_DIR and KIT_CACHE, which carry the names others already use."""
from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass, fields


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 8080
    password_sha256: str = ""          # of the one password everybody sends as "Authorization: Bearer ..."; empty: open to all. /health is always open
    allowed_hosts: str = ""            # Host headers let in, comma separated; empty: localhost only, "*": any

    # workers
    workers: int = 2                   # engine processes; each does one call at a time
    waiting: int = 8                   # calls that may wait for a free worker, half of them for pictures; the next one is told "busy"
    wait_seconds: float = 20.0         # how long a call may wait
    wait_elsewhere_seconds: float = 2.0  # the same when the door in front can take the call to another server (elsewhere.py)
    call_seconds: float = 60.0         # then the worker is stopped, whatever it is doing. The slowest honest check known takes 10.3 s on a
                                       # laptop; a cloud processor needed up to 4.3 times as long: 44.3 s, and a third on top. A time limit
                                       # in front of the server must be raised with it (README)
    start_seconds: float = 120.0       # a worker that is not ready by then is started again. Only time with an open request counts
    worker_mb: int = 1500              # a worker that grows beyond this during a call is stopped
    workers_mb: int = 2600             # all workers together: beyond this the largest one at work is stopped. A container of 4,096 has to hold
                                       # besides: the server (up to 300), new shapes (400), and what grows between two looks (some 250)
    renew_mb: int = 900                # a worker larger than this after a call is replaced by a fresh one

    # one call
    receive_seconds: float = 10.0      # a request that has not arrived whole by then is cut off, and one whose answer is not fetched
    receive_small_seconds: float = 3.0 # the same for one of at most 64 KB
    request_bytes: int = 2_500_000
    request_items: int = 50_000        # commas in it; 200 steps have a few thousand
    answer_chars: int = 140_000        # the Claude app takes 150,000
    model_bytes: int = 2_000_000       # a model sent as text
    model_parts: int = 20_000
    reasons: int = 20                  # problems written out per check
    portion_chars: int = 100_000       # the most model text in one answer
    ops_per_call: int = 200
    op_seconds: float = 10.0           # of search for one op
    build_seconds: float = 30.0        # for the new ops of one call, kept tidily; call_seconds is the hard stop
    picture_parts: int = 3000
    picture_kinds: int = 130           # different parts in one picture: this many never drawn before take a cloud processor about 15 s
    picture_make_seconds: float = 10.0 # for shapes that are missing; then the caller is asked to come again for the rest
    picture_seconds: float = 40.0      # then the worker is stopped

    # the shapes of drawn parts on disk, which in a container may be memory; those made ahead do not count. One picture
    # may use half of it.
    picture_cache_mb: int = 400

    # drafts
    draft_ops: int = 6000
    draft_parts: int = 3000
    draft_hours: float = 24.0
    draft_bytes: int = 3_000_000       # of one; 1,000 parts take 130,000
    drafts: int = 100_000              # in all; then the ones saved longest ago go, but none saved within the safe hours:
    drafts_mb: int = 10_000            # when those fill the room, no new draft is begun
    draft_safe_hours: float = 2.0

    # everybody together, in one container (traffic.py)
    requests_per_second: float = 300.0
    requests_at_once: int = 40         # whole ones. Set the cloud's own limit higher, to 80: it also counts those still arriving
    large_bytes: int = 20_000_000      # of requests above 64 KB, together: what has arrived of them and is not answered yet

    # money, only for a server that is paid by use (spend.py). The prices are Google's of 2026-12-16; cpus and gib must be those of the container
    stop_usd: float = 0.0              # then no new work until the next month; 0: no such stop
    stop_day_usd: float = 0.0          # then no new work until the next day; 0: no such stop. With both 0 nothing is counted
    alert_usd: str = ""                # sums of the month at which a line with "alert": true goes to the log, "20,40,60"; empty: only at a stop
    container_cpus: float = 2.0
    container_gib: float = 4.0
    usd_cpu_second: float = 0.000024
    usd_gib_second: float = 0.0000025
    usd_request: float = 0.0000004
    usd_store: float = 0.00001         # for each reading or writing of a draft: up to two writes and some readings
    usd_gib_sent: float = 0.12
    start_stop_seconds: float = 20.0   # counted for every container's start and end
    spend_factor: float = 1.2          # on top of all of it
    book_usd: float = 0.005            # booked ahead by each container; about a minute of its time
    keep_up_seconds: float = 2.0
    look_again_seconds: float = 60.0   # while stopped
    month_zone: str = "America/Los_Angeles"  # Google's months begin at midnight there, and our days

    # places
    store: str = ""                    # "folder:/path" or "gcs:bucket"; empty: a folder in the system's temporary place
    google_key: str = ""               # a service account's key file, for a bucket used from outside Google; empty: the machine is asked
    store_seconds: float = 8.0         # for one reading or writing, tries included
    meter: str = "log"                 # "log" (a line on standard output) or "file:/path"
    ldraw_dir: str = ""                # the LDraw parts library; empty: no pictures
    kit_cache: str = ""                # the renderer's program and shapes

    @classmethod
    def from_env(cls, env=os.environ) -> Settings:
        names = {"port": "PORT", "ldraw_dir": "LDRAW_DIR", "kit_cache": "KIT_CACHE"}
        given = {}
        for f in fields(cls):
            v = env.get(names.get(f.name, "MCP_" + f.name.upper()))
            if v is None or v == "":
                continue
            kind = {"int": int, "float": float, "str": str}[f.type]
            try:
                given[f.name] = kind(v)
            except ValueError:
                raise SystemExit(f"MCP_{f.name.upper()} must be a number, not {v!r}") from None
            if kind is not str and given[f.name] < 0:
                raise SystemExit(f"MCP_{f.name.upper()} must not be below 0")
        here = os.path.join(tempfile.gettempdir(), "building-mcp")
        given.setdefault("store", f"folder:{here}/drafts")
        given.setdefault("kit_cache", f"{here}/pictures")
        s = cls(**given)
        if s.password_sha256 and not re.fullmatch(r"[0-9a-f]{64}", s.password_sha256):
            raise SystemExit("MCP_PASSWORD_SHA256 must be 64 small hexadecimal digits")
        if s.workers < 1:
            raise SystemExit("MCP_WORKERS must be at least 1")
        if env.get("K_SERVICE") and not s.store.startswith("gcs:"):  # set by Google Cloud Run in every container
            raise SystemExit("MCP_STORE must be gcs:bucket in the cloud: in a folder, drafts and the month's cost end with the container")
        if env.get("K_SERVICE") and not (env.get("MCP_STOP_USD") and env.get("MCP_STOP_DAY_USD")):
            raise SystemExit("Say MCP_STOP_USD and MCP_STOP_DAY_USD in the cloud, where every call costs money; 0 means no stop")
        return s

    def no_alarm(self, env=os.environ) -> str | None:
        """What to say at the start in the cloud, where every call costs money, when nobody would be told of the cost."""
        steps = any(x.strip() for x in self.alert_usd.split(","))
        if not env.get("K_SERVICE") or steps and (self.stop_usd or self.stop_day_usd):
            return None
        if not (self.stop_usd or self.stop_day_usd):
            return "No money stop is set (MCP_STOP_USD, MCP_STOP_DAY_USD are 0): nothing is counted, nothing stops, and there is no alarm, whatever MCP_ALERT_USD says."
        return "MCP_ALERT_USD is empty: there is no alarm while the cost grows, only one line in the log when a money stop is reached."
