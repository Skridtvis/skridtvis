"""Parts that hold each other although BrickWright's data has no joint between them: a turntable's two halves, a flower on
its stem, the glass in a window.

Two sources, both exact places and not guesses:
  - library_joints.json: ready-made assemblies of the LDraw parts library, chosen by hand;
  - SETS: places that at least 4 official sets by at least 2 authors share.
An entry only says that two parts are joined there. It never excuses an overlap. What has no entry and only touches is
reported as doubtful (meet.py), not as joined.
"""
from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from .known import name_of, plain

REACH = 0.6        # LDU a part may be off its place
STRAIGHT = 0.998   # cosine: within 3.6 degrees
NO_TURN = [1, 0, 0, 0, 1, 0, 0, 0, 1]


@dataclass(frozen=True, eq=False)
class Row:
    """Part b on part a: the point pb of b lies on the point pa of a, each in its part's own LDraw frame."""
    kind: str
    source: str
    a: str                          # part number without a print, or one of the CLASSES
    b: str
    pa: np.ndarray
    pb: np.ndarray
    turn: np.ndarray | None = None  # b's turn in a's frame, when nothing can move
    ua: np.ndarray | None = None    # else the axis it turns about, in a's frame and in b's; neither: a ball
    ub: np.ndarray | None = None
    either_way: bool = False        # b may also point the other way along the axis
    slide: tuple = (0.0, 0.0)       # how far b may stand along the axis from pa
    reach: float = REACH

    def holds(self, turn, shift) -> bool:
        """Whether b, at `turn` and `shift` in a's frame, is in this place."""
        off = turn @ self.pb + shift - self.pa
        if self.ua is not None:
            along = off @ self.ua
            off = off - min(max(along, self.slide[0]), self.slide[1]) * self.ua
            same = (turn @ self.ub) @ self.ua
            if (abs(same) if self.either_way else same) < STRAIGHT:
                return False
        if self.turn is not None and (np.trace(turn @ self.turn.T) - 1) / 2 < STRAIGHT:
            return False
        return bool(off @ off <= self.reach ** 2)


HEAD, HEADGEAR = "a minifigure head", "headgear"
_GEAR = ("Minifig Helmet", "Minifig Hat", "Minifig Cap", "Minifig Hair", "Minifig Headdress", "Minifig Hood", "Minifig Crown")


def _classes(part: str) -> Iterable[str]:
    name = name_of(part)
    if name.startswith(_GEAR):
        if "Visor" not in name and "Goggles" not in name:
            yield HEADGEAR
    elif name.startswith("Minifig Head "):
        yield HEAD


def _s(kind, source, a, b, pa, pb=(0, 0, 0), ua=None, ub=None, turn=None, **more):
    n = lambda v: None if v is None else np.array(v, float)  # noqa: E731
    return Row(kind, source, a, b, n(pa), n(pb), None if turn is None else n(turn).reshape(3, 3), n(ua), n(ub), **more)


_H = 0.70711
# The counts: official sets (of 665 files) with the two parts in this place, and the authors of those files.
SETS = [
    _s("hand in its arm", "189 sets, 32 authors", "3818", "3820", (-5.17, 11.49, -3.05), (0, 0, 10.28), (0, _H, -_H), (0, 0, -1), reach=1.0),
    _s("hand in its arm", "190 sets, 32 authors", "3819", "3820", (5.17, 11.49, -3.05), (0, 0, 10.28), (0, _H, -_H), (0, 0, -1), reach=1.0),
    # BrickWright knows the shoulder, but many files write it a little off
    _s("arm on torso", "177 sets, 29 authors", "973", "3818", (-15.5, 9, 0), (0, 0, 0), (0.985, 0.1736, 0), (1, 0, 0), reach=1.0),
    _s("arm on torso", "179 sets, 28 authors", "973", "3819", (15.5, 9, 0), (0, 0, 0), (0.985, -0.1736, 0), (1, 0, 0), reach=1.0),
    # 399 of 451 heads with headgear, 56 kinds of it: origin on origin, as LDraw draws all of them
    _s("headgear on a head", "164 sets, 29 authors", HEAD, HEADGEAR, (0, 0, 0), (0, 0, 0), (0, 1, 0), (0, 1, 0)),
    _s("visor on its helmet", "47 sets, 11 authors", "2446", "2447", (0, 6.5, 0), (0, 6.5, 0), (1, 0, 0), (1, 0, 0)),
    _s("worn around the neck", "8 sets, 4 authors", "973", "2610", (0, 0, 0), turn=NO_TURN),
    _s("worn around the neck", "4 sets, 3 authors", "973", "30133", (0, 0, 0), turn=NO_TURN),
    _s("figure, head on torso", "6 sets, 3 authors", "92241", "92198", (0, -33.2, 0), ua=(0, 1, 0), ub=(0, 1, 0)),
    _s("figure, torso on hips", "5 sets, 2 authors", "92241", "92248", (0, 29.4, -1.2), turn=NO_TURN),
    _s("glass in its frame", "13 sets, 5 authors", "2377", "4862", (0, 0, 0), turn=NO_TURN),
    _s("glass in its frame", "11 sets, 4 authors", "4863", "4862", (20, 0, 0), turn=NO_TURN),
    _s("glass in its frame", "11 sets, 4 authors", "4863", "4862", (-20, 0, 0), turn=NO_TURN),
    _s("glass in its frame", "6 sets, 2 authors", "2493b", "2494", (0, 0, 0), turn=NO_TURN),
    _s("tyre on its rim", "9 sets, 2 authors", "4624", "3139", (0, 0, 0), ua=(0, 0, 1), ub=(1, 0, 0), either_way=True),
    _s("piston on its rod", "11 sets, 5 authors", "2851", "2852", (0, 0, 0), (0, -40, 0), (0, 0, 1), (0, 0, 1)),
    _s("steering wheel on its stand", "12 sets, 4 authors", "3829a", "3828", (0, -21.64, -6.48), (0, 7.8, 0), (0, -0.6, 0.8), (0, -1, 0)),
    _s("hinge plates", "10 sets, 6 authors", "313", "3149e", (0, 0, 0), ua=(1, 0, 0), ub=(1, 0, 0), either_way=True),
    _s("hinge plates", "7 sets, 2 authors", "313", "314e", (0, 0, 0), ua=(1, 0, 0), ub=(1, 0, 0)),
    _s("hose reel in its holder", "9 sets, 5 authors", "2584", "2585", (0, -6, 0), turn=NO_TURN),
    _s("train coupling", "15 sets, 3 authors", "4022", "2920", (0, 16, -30), turn=NO_TURN),
    _s("end of a hose", "15 sets, 8 authors", "752", "755", (0, 0, 0), (0, 0, 0), (0, 1, 0), (0, -1, 0)),
    _s("arm holder, both halves", "4 sets, 3 authors", "792", "793", (0, 0, 0), turn=NO_TURN),
    _s("axle of a linear actuator", "5 sets, 2 authors", "92693c01", "92695", (0, 0, 30), turn=NO_TURN),
]


def _library():
    data = json.loads((Path(__file__).parent / "library_joints.json").read_text())
    return [_s(r["kind"], f"LDraw {r['from']}.dat", r["a"], r["b"], r["pa"], r["pb"], r.get("ua"), r.get("ub"), r.get("turn"),
               either_way=r.get("either_way", False), slide=tuple(r.get("slide", (0.0, 0.0)))) for r in data["rows"]]


ROWS = [*SETS, *_library()]
_SIDES: dict[str, list[tuple[int, int]]] = {}
for _n, _row in enumerate(ROWS):
    _SIDES.setdefault(_row.a, []).append((_n, 0))
    _SIDES.setdefault(_row.b, []).append((_n, 1))


@lru_cache(maxsize=None)
def _sides(part: str) -> tuple[tuple[int, int], ...]:
    """(entry, side) for every entry this part has a place in."""
    return tuple(x for key in (plain(part), *_classes(part)) for x in _SIDES.get(key, ()))


def assembled(placements) -> set[tuple[int, int]]:
    """Index pairs of parts that stand in one of these places."""
    cells: dict = {}
    for n, p in enumerate(placements):
        for row, side in _sides(p.content.ldraw_id):
            r, body = ROWS[row], p.collision_body
            at = body.rotation @ (r.pb if side else r.pa) + body.translation
            size = 2 * (r.reach + max(map(abs, r.slide)))
            cells.setdefault((row, *np.floor(at / size).astype(int).tolist()), ([], []))[side].append(n)
    found = set()
    for (row, x, y, z), (first, _) in cells.items():
        if not first:
            continue
        for d in np.ndindex(3, 3, 3):
            for m in cells.get((row, x + d[0] - 1, y + d[1] - 1, z + d[2] - 1), ((), ()))[1]:
                for n in first:
                    two = (min(n, m), max(n, m))
                    if n == m or two in found:
                        continue
                    a, b = placements[n].collision_body, placements[m].collision_body
                    if ROWS[row].holds(a.rotation.T @ b.rotation, a.rotation.T @ (b.translation - a.translation)):
                        found.add(two)
    return found


def example(row: Row, off: float = 0.0) -> str | None:
    """Two lines of LDraw text with the parts in this place, or with the second one `off` LDU beside it and tilted by
    15 degrees. None when the entry is for a class of parts."""
    if HEAD in (row.a, row.b):
        return None
    turn = row.turn
    if turn is None:
        turn = np.eye(3) if row.ua is None else _onto(row.ub, row.ua)
    if off:
        side = np.array([0.6, 0.0, 0.8]) if row.ua is None else np.cross(row.ua, [0.6, 0.48, 0.64])
        side = side / np.linalg.norm(side)
        turn = _about(side, np.radians(15)) @ turn
    else:
        side = np.zeros(3)
    shift = row.pa - turn @ row.pb + off * side
    line = lambda p, t, r: "1 4 " + " ".join(f"{v:.6g}" for v in (*t, *r.reshape(-1))) + f" {p}.dat\n"  # noqa: E731
    return line(row.a, np.zeros(3), np.eye(3)) + line(row.b, shift, turn)


def _about(axis, angle):
    x, y, z = axis
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + np.sin(angle) * k + (1 - np.cos(angle)) * k @ k


def _onto(u, v):
    """The smallest turn that takes direction u to v."""
    w, c = np.cross(u, v), float(u @ v)
    if np.linalg.norm(w) < 1e-9:
        if c > 0:
            return np.eye(3)
        side = np.cross(u, np.eye(3)[int(np.argmin(np.abs(u)))])
        return _about(side / np.linalg.norm(side), np.pi)
    return _about(w / np.linalg.norm(w), np.arctan2(np.linalg.norm(w), c))
