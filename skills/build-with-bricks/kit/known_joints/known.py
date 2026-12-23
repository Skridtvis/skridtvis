"""Places where BrickWright's data or the LDraw drawings are known to differ from the real parts.

Every entry is a place that several official sets by several authors share.

A `Zone` says: between these two parts, in this position, an overlap of at most `depth` inside `holds` is the joint
itself. Depths are between BrickWright's shapes, which are 0.5 LDU smaller together than the drawings.
"""
from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache

import bricklayer as bl
import numpy as np

ANY = float("inf")
NEAR = 0.3       # LDU a part may be off the place named here
STRAIGHT = 0.999  # cosine: within 2.6 degrees


@dataclass(frozen=True)
class Zone:
    kind: str
    depth: float
    holds: Callable | None = None   # points in the first part's frame -> which of them belong to the joint; None is all
    joined: bool = True             # whether the two hold each other


@lru_cache(maxsize=None)
def name_of(part: str) -> str:
    try:
        return " ".join(bl.Element(part, bl.Color.WHITE).spec.name.split())
    except Exception:
        return part


@lru_cache(maxsize=None)
def plain(part: str) -> str:
    """The part number without a print: 3816pq1 is 3816."""
    return re.sub(r"^(u?\d+[a-z]?)(p[a-z0-9]{2,3}|d\d\d)$", r"\1", part)


# The control stick stands in its base with both origins in one place; BrickWright's two points miss each other by 2 LDU
# there. Folded flat, 90 degrees from upright, its shaft dips 1.47 into the drawn rim: so drawn by 8 authors. Past flat it goes deeper, and
# from there on it is an overlap at any depth: the angle decides (STICK_FLAT, the cosine of the lean, half a degree to spare for a file's rounding).
STICK, STICK_DEPTH, STICK_FLAT = ("4592", "4593"), 1.55, -0.01

# One bendy hose, drawn as a row of short segments that run into each other. The LDraw tools make them; nobody places them.
HOSE = re.compile(r"Hose Flexible Segment|Technic Flex-System Hose Segment")
HOSE_STEP = (0.3, 7.0)   # along the hose, LDU from one segment's origin to the next
HOSE_OFF = 1.2           # sideways, in a bend

# A stud (or a pin) that the drawing leaves no room for, although the part sits on it in real sets:
# part: (kind, depth, [stud's foot in the part's own frame, pointing up the part])
NO_ROOM = {
    "3816": ("minifigure standing on a stud", 0.52, [(-10, 28, 0)]),
    "3817": ("minifigure standing on a stud", 0.52, [(10, 28, 0)]),
    "41747": ("stud under a wedge", 0.60, [(-20, 24, 10), (-20, 24, -10)]),
    "41748": ("stud under a wedge", 0.60, [(20, 24, 10), (20, 24, -10)]),
    "50967": ("stud under a curved slope", 1.30, [(0, 24, -130)]),
    "30360": ("stud under a cylinder", 1.55, [(x, 10, z) for x in (-20, 20) for z in (-10, 10)]),
}
STUD_RADIUS = 6.2

# A hand around a handle of radius 4: the palm is drawn 0.2 too narrow, for every one of some 25 tools.
HAND, HAND_DEPTH, HAND_RADIUS = ("3820", "983"), 0.28, 6.0
HAND_AXIS = (np.array([0, -0.82, -9.9]), np.array([0, 0.9683, 0.25]))

# Gears. The teeth of two gears at the right distance run into each other unless both are turned just so, which the
# authors of models do not trouble with. A gear's pitch radius is 1.25 LDU for each tooth; a worm's is 10.
PITCH, WORM = 1.25, 10.0
TOOTH = 5.2              # teeth reach this far in from the pitch circle, at most
# bevel gears at a right angle: how far each lies from the point where the axles meet, along its own axle
BEVEL = {("6589", "6589"): [(17, 17)], ("4143", "4143"): [(-17, -17), (-17, -18), (-18, -17)],
         ("32270", "6589"): [(20, 17), (-20, 17)], ("32198", "6589"): [(-17, 27)],
         ("6589", "87407"): [(27, -20)], ("32270", "32270"): [(a, b) for a in (-20, 20) for b in (-20, 20)]}


def zone(a: str, b: str, turn: np.ndarray, shift: np.ndarray) -> Zone | None:
    """The known place that part b takes, at `turn` and `shift` in part a's LDraw frame, if it is one."""
    for rule in _rules(a, b):
        found = rule(a, b, turn, shift)
        if found:
            return found
    return None


@lru_cache(maxsize=65536)
def _rules(a, b) -> tuple:
    out = []
    if {a, b} == set(STICK):
        out.append(_stick)
    if HOSE.match(name_of(a)) and HOSE.match(name_of(b)):
        out.append(_hose)
    if teeth(a) and teeth(b):
        out.append(_gears)
    if plain(a) in NO_ROOM or plain(b) in NO_ROOM:
        out.append(_stud)
    if a in HAND or b in HAND:
        out.append(_hand)
    return tuple(out)


def _stick(a, b, turn, shift):
    if np.linalg.norm(shift) <= NEAR and abs(turn[0, 0]) > STRAIGHT and turn[1, 1] >= STICK_FLAT:
        return Zone("control stick in its base", STICK_DEPTH, lambda p: np.linalg.norm(p, axis=1) <= 8.2)
    return None


def _hose(a, b, turn, shift):
    along, off = abs(shift[1]), math.hypot(shift[0], shift[2])
    if HOSE_STEP[0] <= along <= HOSE_STEP[1] and off <= HOSE_OFF and abs(turn[1, 1]) > 0.8:
        return Zone("segments of one hose", ANY)
    return None


@lru_cache(maxsize=None)
def teeth(part: str) -> int:
    """Number of teeth; -1 for a worm, 0 for anything else. The axle of all of these runs along z."""
    name = name_of(part)
    if name.startswith("Technic Worm Gear"):
        return -1
    m = re.match(r"Technic Gear (\d+) Tooth", name)
    return int(m.group(1)) if m else 0


def _gears(a, b, turn, shift):
    n, m = teeth(a), teeth(b)
    axis = turn[:, 2]
    if n < 0 and m < 0:
        return None
    if n > 0 and m > 0 and abs(axis[2]) > STRAIGHT:
        good = abs(math.hypot(shift[0], shift[1]) - PITCH * (n + m)) <= NEAR
    elif abs(axis[2]) < 0.045:
        if min(n, m) < 0:
            gap = abs(shift @ np.cross([0, 0, 1], axis))
            good = abs(gap - WORM - PITCH * max(n, m)) <= NEAR
        else:
            meet = abs(shift @ np.cross([0, 0, 1], axis))
            place = (float(shift[2]), float(-shift @ axis))
            key = (a, b) if a <= b else (b, a)
            place = place if a <= b else place[::-1]
            good = meet <= NEAR and any(abs(place[0] - x) <= NEAR and abs(place[1] - y) <= NEAR for x, y in BEVEL.get(key, ()))
    else:
        good = False
    if not good:
        return None

    def in_teeth(p):
        q = (p - shift) @ turn
        return ((np.hypot(p[:, 0], p[:, 1]) >= _root(n)) & (np.hypot(q[:, 0], q[:, 1]) >= _root(m)))

    return Zone("gears that mesh", ANY, in_teeth, joined=False)


def _root(n):
    return (WORM if n < 0 else PITCH * n) - TOOTH


@lru_cache(maxsize=None)
def _studs(part: str):
    """Foot and direction of every stud, in the part's LDraw frame."""
    from bricklayer.ldraw.conversion import pose_from_type1
    from bricklayer.ldraw.partdata import record
    from bricklayer.modeling.placement import Placement
    still = Placement(bl.Element(part, bl.Color.WHITE), record(part).element_pose(pose_from_type1([0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1])))
    feet, ups = [], []
    for c in still.connectors:
        if c.type.name in ("stud", "open_stud"):
            p, u = c.position, c.axis
            feet.append((float(p.x) * 20, -float(p.z) * 24, float(p.y) * 20))
            ups.append((float(u.x), -float(u.z), float(u.y)))
    return np.array(feet).reshape(-1, 3), np.array(ups).reshape(-1, 3)


def _stud(a, b, turn, shift):
    for first in (True, False):
        tight, other = (a, b) if first else (b, a)
        if plain(tight) not in NO_ROOM:
            continue
        kind, depth, places = NO_ROOM[plain(tight)]
        feet, ups = _studs(other)
        if not len(feet):
            continue
        # into the frame of the part that has no room
        r, t = (turn, shift) if first else (turn.T, -turn.T @ shift)
        feet, ups = feet @ r.T + t, ups @ r.T
        found = [at for at in np.array(places, float) if np.any((np.linalg.norm(feet - at, axis=1) <= NEAR) & (ups[:, 1] < -STRAIGHT))]
        if not found:
            continue

        def in_stud(p, found=found, first=first):
            q = p if first else (p - shift) @ turn
            ok = np.zeros(len(q), bool)
            for at in found:
                v = q - at
                ok |= (np.hypot(v[:, 0], v[:, 2]) <= STUD_RADIUS) & (v[:, 1] <= 0.1) & (v[:, 1] >= -4.1)
            return ok

        return Zone(kind, depth, in_stud)
    return None


def _hand(a, b, turn, shift):
    if a in HAND and b in HAND or any(name_of(p).startswith("Minifig Arm ") for p in (a, b)):
        return None
    first = a in HAND

    def in_palm(p):
        q = (p if first else (p - shift) @ turn) - HAND_AXIS[0]
        return np.linalg.norm(q - np.outer(q @ HAND_AXIS[1], HAND_AXIS[1]), axis=1) <= HAND_RADIUS

    return Zone("handle in a hand", HAND_DEPTH, in_palm, joined=False)


# Parts by name or number whose known places also hold them together where the shapes do not cross.
def holds(part: str) -> bool:
    return part in STICK or bool(HOSE.match(name_of(part)))


# LDraw renamed these two in 2022 and 2023 and left the old name pointing to the new file turned by 90 degrees. Models
# drawn before show them the other way. The old way has no overlap.
TURNED = {"32531": 2022, "32532": 2023}
BACK = np.array([[0.0, 0, 1], [0, 1, 0], [-1, 0, 0]])
