"""figure_joints.py: the joints of a minifigure hold where LDraw files put them.

Three things in the data kept them apart. Each was measured on 1,279 recorded sets.
  1. LEGS of the older moulds (3816, 3816b, 3817, 3817b, 20460, 20461 and their prints). Their connectors are copied from 3816c and 3817c and lie
     0.25 LDU too far out, the hole for the hip 0.25 or 1.25 too far back as well. So none of 1,530 legs held its hips. The hole lies on the part's
     own zero line, 2 LDU from its zero point, as in 3816c. In every leg, 3816c too, the lower of the two stud holes in the back lies 0.25 LDU behind
     the upper: on a seat, which is flat, only one of them would hold. Both lie in the plane of the upper one.
  2. HEADGEAR copied from a newer mould (4485, 2528, 30171, 90510 and prints): the stud hole lies up to 2.4 LDU off the part's zero point,
     where the mould it was copied from has it, and where every file has the head's stud. (The helmet 2446, with its visor: own_places.py.)
  3. ARMS AND HANDS are put in by two habits each: exactly, or 0.46 LDU (hand) and 0.9 LDU (arm) beside it. Both are the same joint. So a peg of
     an arm or a hand holds in its socket up to LOOSE apart and ASKEW degrees off. No other parts have such pegs.
The first two are mended when the part's data is first read, the third where the kit looks for joints. robot.py and kit_read.py import this before
they read a part; nothing else has to call it."""
import math, re
from functools import cached_property
from bricklayer.geometry import connections
from bricklayer.geometry.connections import Connector, Matings
from bricklayer.geometry.spatial import Position
from bricklayer.ldraw import partdata
from bricklayer.ldraw.partdata import PartRecord
from bricklayer.modeling import build

LOOSE, ASKEW = 1.0, 3.0  # LDU, degrees
PEGS = {"shoulder_peg": "shoulder_socket", "wrist_peg": "wrist_socket"}
SOCKETS = {s: p for p, s in PEGS.items()}
HIP = {"narrow_pin": "narrow_hole"}
HEADGEAR = re.compile(r"Minifig (Helmet|Hat|Cap|Headdress|Hair)\b")


def _at(c):
    p = c.position.to_stud_units()
    return tuple(20 * float(getattr(p, k)) for k in "xyz")


def _moved(c, x, y, z):
    """The connector moved by x, y, z LDU."""
    return Connector(c.type, Position.from_stud_units([round((v + d) / 20, 9) for v, d in zip(_at(c), (x, y, z))]), c.axis, c.side, c.length)


def _hip(cs):
    """A leg: the hole for the hip on the zero line, everything in sideways by as much as it lies out, the stud holes in the back in one plane."""
    hole = [c for c in cs if c.type.name == "narrow_hole"]
    if len(hole) != 1:
        return cs
    x, y, z = _at(hole[0]); out = x - math.copysign(2, x)
    if abs(out) > .3 or max(abs(y), abs(z)) > 1.3:
        return cs
    back = [c for c in cs if c.type.name == "antistud" and float(c.axis.y) < -.99]; plane = min((_at(c)[1] for c in back), default=0)
    by = {id(c): (-out, plane - _at(c)[1] if c in back and _at(c)[1] - plane < .3 else 0, 0) for c in cs}; by[id(hole[0])] = (-out, -y, -z)
    return tuple(_moved(c, *by[id(c)]) if max(map(abs, by[id(c)])) > .01 else c for c in cs)


def _hole(cs):
    """The one stud hole of a piece of headgear."""
    holes = [c for c in cs if c.type.name in ("antistud", "tube")]
    return _at(holes[0]) if len(holes) == 1 else None


def _headgear(pid, cs):
    """Headgear copied from a mould that has its stud hole at the zero point: the same there. What else the part has (the stud in front of 90462, the
    hole for a plume in 2528) stays: it lies right already, as its own shape is another."""
    source = partdata._parts("part_connectivity.json").get(pid, {}).get("_source"); at = _hole(cs)
    if not source or at is None or not .01 < math.dist(at, (0, 0, 0)) < 2.5 or not HEADGEAR.match(getattr(partdata.taxonomy(pid), "name", "")):
        return cs
    other = _hole(partdata.record(source)._connectors_raw_frame)
    return tuple(_moved(c, *(-v for v in at)) if c.type.name in ("antistud", "tube") else c for c in cs) if other is not None and math.dist(other, (0, 0, 0)) < .01 else cs


def holds(a, b):
    """Whether an arm's or a hand's peg sits in its socket (either way round), as files put them."""
    if PEGS.get(a.type.name) != b.type.name and PEGS.get(b.type.name) != a.type.name:
        return False
    turn = abs(sum(float(getattr(a.axis, k)) * float(getattr(b.axis, k)) for k in "xyz"))
    return turn > math.cos(math.radians(ASKEW)) and math.dist(_at(a), _at(b)) <= LOOSE


def joint(pa, pb):
    """(connector of pa, connector of pb) of the figure's joint the two placed parts make: hip, shoulder or wrist. Else None."""
    for x in pa.connectors:
        for y in pb.connectors if x.type.name in PEGS or x.type.name in SOCKETS or x.type.name in ("narrow_pin", "narrow_hole") else ():
            if holds(x, y) or HIP.get(x.type.name) == y.type.name and connections.connectors_mate(x, y) or HIP.get(y.type.name) == x.type.name and connections.connectors_mate(x, y):
                return x, y
    return None


def _mend():
    old = PartRecord.__dict__["_connectors_raw_frame"]
    if getattr(old, "figures", False):
        return

    def connectors(self):
        return _headgear(self.part_id, _hip(old.func(self)))
    new = cached_property(connectors); new.figures = new.to_the_tip = True
    new.__set_name__(PartRecord, "_connectors_raw_frame"); PartRecord._connectors_raw_frame = new
    plain = build.mated

    def mated(groups):
        found = plain(groups); pegs, sockets = [], {}
        for n, g in enumerate(groups):
            for c in g:
                if c.type.name in PEGS: pegs.append((n, c))
                elif c.type.name in SOCKETS: sockets.setdefault(tuple(math.floor(v / LOOSE) for v in _at(c)), []).append((n, c))
        if not pegs or not sockets:
            return found
        pairs, used = set(found.pairs), set(found.connectors)
        for n, c in pegs:
            k = [math.floor(v / LOOSE) for v in _at(c)]
            for m, d in (e for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1) for e in sockets.get((k[0] + x, k[1] + y, k[2] + z), ())):
                if m != n and holds(c, d):
                    pairs.add((min(m, n), max(m, n))); used |= {c, d}
        return Matings(tuple(sorted(pairs)), frozenset(used))
    build.mated = mated


import own_places  # first: it sets the helmets' connectors; before it axle_tips, which looks at them as the data has them
_mend()
