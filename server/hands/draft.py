"""A draft: a model in the making, kept as data between calls.

The state is plain JSON: every part with its name, id, colour and resolved pose (full precision), the counter the
automatic names come from, and a journal of the ops carried out (for undo). Nothing is searched again when a draft is
read back, so a call costs only its new ops. What else the hands use (used connectors, boxes, meshes) follows from the
parts and is worked out again; tests/hands/test_draft.py proves that going on from the state equals never stopping.
"""
from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass
from importlib.metadata import version

import bricklayer as bl
from bricklayer.ldraw.colors import LDrawColor
from bricklayer.modeling.names import NameRegistry
from bricklayer.parts.catalog import InvalidPartError

from .engine import Hands, OutOfTime, trim_caches
from .ops import reason, run_op

FORMAT = 1
KIT_VERSION = "build-with-bricks 0.3"
SDK_VERSION = version("bricklayer-sdk")


class StateError(ValueError):
    """The stored state cannot be read by this version."""


@dataclass(frozen=True)
class Limits:
    ops_per_call: int = 200
    ops: int = 6000            # carried-out ops a draft may hold
    parts: int = 3000
    seconds: float = 60.0      # of work on the new ops of one call
    op_seconds: float = 10.0   # of work on one op
    poses: int = 400_000       # poses one search may look at


# ---------------------------------------------------------------- parts as data
def _num(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise TypeError(f"a pose holds {type(v).__name__}, which the state cannot keep")
    return float(v) if isinstance(v, float) else int(v)


def _part_out(name, p):
    c, pose = p.content, p.pose
    col = c.color.name if isinstance(c.color, bl.Color) else [c.color.ldraw_id, c.color.rgb, c.color.display_name]
    # 1 = "no turn", the SDK's own identity matrix: it takes a short cut for that very object
    rot = 1 if pose.rotation is bl.Mat3.IDENTITY else [_num(v) for row in pose.rotation.entries for v in row]
    t = pose.translation
    return [name, c.ldraw_id, col, rot, [_num(t.x), _num(t.y), _num(t.z)]]


def _numbers(v, n):
    if not isinstance(v, list) or len(v) != n or any(
            isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) for x in v):
        raise StateError(f"expected {n} numbers")
    return v


def _part_in(row):
    if not isinstance(row, list) or len(row) != 5:
        raise StateError("a part is not [name, id, colour, turn, place]")
    name, pid, col, rot, t = row
    if not isinstance(name, str) or not name or not isinstance(pid, str):
        raise StateError("a part without a name or an id")
    if isinstance(col, str):
        if col not in bl.Color.__members__:
            raise StateError(f"unknown colour {col!r}")
        colour = bl.Color[col]
    elif (isinstance(col, list) and len(col) == 3 and type(col[0]) is int and isinstance(col[1], str) and isinstance(col[2], str)):
        colour = LDrawColor(*col)
    else:
        raise StateError("a part without a colour")
    r = bl.Mat3.IDENTITY if type(rot) is int and rot == 1 else bl.Mat3.from_flattened(_numbers(rot, 9))
    try:
        return name, bl.Element(pid, colour), bl.Pose(r, bl.Position(*_numbers(t, 3)))
    except (InvalidPartError, ValueError) as e:
        raise StateError(str(e)) from None


class Draft:
    def __init__(self, limits: Limits = Limits()):
        self.limits = limits
        self.r = Hands("model", max_poses=limits.poses)
        self.journal = []  # per op carried out: {"op", "n": name counter before, "add": parts added} or {.., "cut": [index, part]}

    # ---------------------------------------------------------------- state
    def state(self) -> dict:
        return {"format": FORMAT, "sdk": SDK_VERSION, "kit": KIT_VERSION, "n": self.r._n,
                "parts": [_part_out(n, p) for n, p in self.r.m.names.items()], "journal": self.journal}

    def dumps(self) -> bytes:
        return json.dumps(self.state(), separators=(",", ":"), allow_nan=False).encode()

    @classmethod
    def from_state(cls, s: dict, limits: Limits = Limits()) -> Draft:
        if not isinstance(s, dict) or s.get("format") != FORMAT:
            raise StateError("this draft was kept in another format")
        if s.get("sdk") != SDK_VERSION:  # poses are in the SDK's own frame of each part, which its data define
            raise StateError(f"this draft was made with part data {s.get('sdk')}, this server has {SDK_VERSION}")
        if type(s.get("n")) is not int or s["n"] < 0 or not isinstance(s.get("parts"), list) or not isinstance(s.get("journal"), list):
            raise StateError("this draft is damaged")
        d = cls(limits)
        try:
            for row in s["parts"]:
                name, e, pose = _part_in(row)
                d.r.m.add_raw(e, pose, name=name)
            total = 0
            for j in s["journal"]:
                if not isinstance(j["op"], dict) or type(j["n"]) is not int:
                    raise StateError("this draft is damaged")
                if "cut" in j:
                    i, row = j["cut"]
                    if type(i) is not int or not 0 <= i < total:
                        raise StateError("this draft is damaged")
                    _part_in(row)
                    total -= 1
                elif type(j["add"]) is int and j["add"] >= 0:
                    total += j["add"]
                else:
                    raise StateError("this draft is damaged")
        except StateError:
            raise
        except (KeyError, TypeError, ValueError) as e:
            raise StateError(f"this draft is damaged: {e}") from None
        if total != len(s["parts"]):
            raise StateError("this draft is damaged: its journal does not add up to its parts")
        d.r._n = s["n"]
        d.journal = list(s["journal"])
        return d

    @classmethod
    def loads(cls, data: bytes, limits: Limits = Limits()) -> Draft:
        try:
            s = json.loads(data)
        except ValueError:
            raise StateError("this draft is damaged") from None
        return cls.from_state(s, limits)

    # ---------------------------------------------------------------- work
    @property
    def parts(self) -> int:
        return len(self.r.m._placements)

    def ldr(self) -> str:
        """The model as LDraw part lines, the text the check takes. Nothing here says the model is sound."""
        lines = [l for l in self.r.ldraw().splitlines() if l.startswith("1 ")]
        return "".join(l + "\n" for l in lines)

    def _reset(self, placed, n):
        """Put the model back to `placed` = [(name, placement)], with the name counter at n."""
        m = self.r.m
        m._placements[:] = [p for _, p in placed]
        m._names = NameRegistry(dict(placed))
        m._invalidate()
        self.r._n = n

    def run(self, ops: list) -> dict:
        """Carry out new ops, one after the other. A refused op gets a reason, leaves nothing behind, and the run
        goes on. Returns {"ok", "results", "log"}."""
        if not isinstance(ops, list):
            raise ValueError("ops must be a list")
        if len(ops) > self.limits.ops_per_call:
            raise ValueError(f"too many ops in one call: {len(ops)}, the limit is {self.limits.ops_per_call}; send them in several calls")
        r, log, results, spent = self.r, [], [], False
        trim_caches()
        end = time.monotonic() + self.limits.seconds
        try:
            for i, op in enumerate(ops):
                placed, n = list(r.m.names.items()), r._n
                r.log = []
                try:
                    now = time.monotonic()
                    if spent or now > end:
                        raise OutOfTime
                    own = now + self.limits.op_seconds
                    r.deadline = min(own, end)
                    # more time will not come: the op has its full share, or (almost) the whole call
                    alone = own <= end or now < end - 0.9 * self.limits.seconds
                    if len(self.journal) >= self.limits.ops:
                        raise ValueError(f"the draft is full: it holds {len(self.journal)} ops, the limit is {self.limits.ops}")
                    names = run_op(r, op)
                    if self.parts > max(self.limits.parts, len(placed)):
                        raise ValueError(f"the draft may hold at most {self.limits.parts} parts")
                    self.journal.append(self._entry(op, n, placed))
                except Exception as e:  # ValueError from the robot, KeyError for an unknown name, ...
                    self._reset(placed, n)
                    if isinstance(e, OutOfTime) and e.args and alone:
                        why = (f"stopped: the search took more than the {min(self.limits.op_seconds, self.limits.seconds):g} seconds one op may take, and sending it "
                               "again would end the same way; make it smaller: fewer links in a chain, fewer parts in via, "
                               "fewer angles (step, swings), a smaller radius, or name the host with on")
                    elif isinstance(e, OutOfTime):
                        why = (f"not run: the {self.limits.seconds:g} seconds for one call are spent" if spent or not e.args else
                               f"stopped: the {self.limits.seconds:g} seconds for one call are spent") + "; send it again in the next call"
                        spent = True
                    else:
                        why = reason(e)
                    results.append({"i": i, "ok": False, "error": why})
                    kind = op.get("op") if isinstance(op, dict) else "?"
                    part = f" {op['part']}" if isinstance(op, dict) and isinstance(op.get("part"), str) else ""
                    log.append(f"op {i} ({str(kind)[:20]}{part[:40]}): refused: {why}")
                else:
                    results.append({"i": i, "ok": True, "names": names})
                    log += r.log
        finally:
            r.deadline = None
            r.log = []
        return {"ok": all(x["ok"] for x in results), "results": results, "log": log}

    def _entry(self, op, n, placed):
        now = self.r.m._placements
        op = {k: v for k, v in op.items() if v is not None}
        if len(now) < len(placed):  # remove
            i = next((i for i, p in enumerate(now) if p is not placed[i][1]), len(now))
            return {"op": op, "n": n, "cut": [i, _part_out(*placed[i])]}
        return {"op": op, "n": n, "add": len(now) - len(placed)}

    def undo(self, n: int) -> int:
        """Take back the last n ops that were carried out (refused ones do not count). Returns how many it took back."""
        if isinstance(n, bool) or not isinstance(n, int) or n < 0:
            raise ValueError("undo is the number of ops to take back, 0 or more")
        n = min(n, len(self.journal))
        if not n:
            return 0
        placed, count = list(self.r.m.names.items()), self.r._n
        for _ in range(n):
            j = self.journal.pop()
            count = j["n"]
            if "cut" in j:
                i, row = j["cut"]
                name, e, pose = _part_in(row)
                placed.insert(i, (name, bl.Placement(e, pose)))
            elif j["add"]:
                del placed[-j["add"]:]
        self._reset(placed, count)
        return n
