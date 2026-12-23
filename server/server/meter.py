"""What every call took, one line each. The money is counted in spend.py."""
from __future__ import annotations

import json
import sys
import time
from dataclasses import asdict, dataclass
from typing import Protocol


@dataclass(frozen=True)
class Call:
    tool: str               # a tool's name, or "worker_start"
    outcome: str            # ok, refused, busy, out_of_time, memory, crashed, resting, store, full
    cpu: float = 0.0        # seconds of compute, the renderer included
    wall: float = 0.0       # seconds from the call to its answer
    waited: float = 0.0     # of these, waiting for a free worker
    bytes_in: int = 0
    bytes_out: int = 0


class Meter(Protocol):
    def record(self, call: Call) -> None: ...


class LineMeter:
    """One JSON line per call. Nothing about the caller, the draft or the model is written."""

    def _line(self, call):
        row = {k: round(v, 4) if isinstance(v, float) else v for k, v in asdict(call).items()}
        return json.dumps({"at": round(time.time(), 3), **row})

    def record(self, call):
        print(self._line(call), file=sys.stdout, flush=True)


class FileMeter(LineMeter):
    def __init__(self, path):
        self.path = path

    def record(self, call):
        with open(self.path, "a") as f:
            f.write(self._line(call) + "\n")


def read_totals(path) -> dict:
    with open(path) as f:
        rows = [json.loads(line) for line in f]
    return {"calls": len(rows), "cpu": sum(r["cpu"] for r in rows), "wall": sum(r["wall"] for r in rows)}


def open_meter(where: str) -> Meter:
    if where == "log":
        return LineMeter()
    if where.startswith("file:"):
        return FileMeter(where[5:])
    raise SystemExit(f"MCP_METER must be log or file:/path, not {where!r}")
