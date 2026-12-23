"""grid_cells.py: the grid cell of a part whose studs and stud holes do not lie evenly round its middle.

BrickWright sets a part's zero in the middle between its outermost studs and stud holes, and counts for the grid cell only those that then
stand on whole or half studs. In some parts none does: one stud hole was measured 1 LDU off (79393), a row of holes is missing at a slanted end (22385), a
bracket's leaf stands off the grid (2422). BrickWright then falls back on the part's outline, cut to whole studs, and put(), base(), stack(), turn() and pose()
set every stud and stud hole beside the grid. Here the same cell is worked out on the part's own studs instead: where most of them stand in the
middle of a cell, counted from there by BrickWright's own rule. The height is left alone. Nothing changes for a part with even one upright stud or stud hole on whole or half studs from its cell's
corner, and the zero of a part stays where it is, so a model that is read or kept lies as it did.
robot.py and kit_read.py import this before they read a part; nothing else has to call it."""
import functools, math
from bricklayer.geometry.spatial import Position
from bricklayer.geometry.base import alignment_box_of
from bricklayer.geometry.connections import Connector
from bricklayer.ldraw import partdata
from bricklayer.parts import element

HOLDS = ("stud", "open_stud", "antistud", "tube")
NEAR = .015  # studs, 0.3 LDU


def _upright(cs):
    return [c for c in cs if c.type.name in HOLDS and abs(float(c.axis.z)) > .99]


def _off(v, step):
    return abs((v + step / 2) % step - step / 2)


def _at(c):
    return float(c.position.x), float(c.position.y)


def misses(cs, lo):
    """True when a part has upright studs or stud holes and not one of them stands whole or half studs from the corner `lo` of its cell."""
    return bool(cs) and not any(all(_off(p - q, .5) <= NEAR for p, q in zip(_at(c), lo)) for c in cs)


def _lattice(cs):
    """(x, y) of a cell's corner on the grid most of the studs and stud holes stand on, each in the middle of a cell; of a part with tubes only, each on a corner.
    Of two grids with as many, the one nearest to the part's middle. None when no grid holds half of them: a curved track has no grid of its own."""
    own = [c for c in cs if c.type.name != "tube"]; half = .5 if own else 0.
    spots = {tuple(round(v, 4) for v in _at(c)) for c in own or cs}
    on = lambda s: sum(all(_off(a - b, 1.) <= NEAR for a, b in zip(s, t)) for t in spots)
    s = min(sorted(spots), key=lambda s: (-on(s), round(math.hypot(*s), 4)))
    return (s[0] - half, s[1] - half) if 2 * on(s) >= len(spots) else None


def _cell(rec, was):
    """The cell (low, high) on the part's own studs; `was` as BrickWright gives it. The height stays as it was: only x and y were wrong."""
    up = _upright(rec.connectors)
    grid = _lattice(up) if misses(up, (float(was[0].x), float(was[0].y))) else None
    if grid is None:
        return was
    go = lambda p, s: Position(p.x + s * grid[0], p.y + s * grid[1], p.z)
    lo, hi = alignment_box_of([Connector(c.type, go(c.position, -1), c.axis, c.side, c.length) for c in rec.connectors], tuple(go(p, -1) for p in rec.bounding_box))
    lo, hi = go(lo, 1), go(hi, 1); a, b = rec.bounding_box; ends = []
    for k in "xy":  # a tube at the edge asks for a row of cells beyond it: only where the part is, and no row with a stud or stud hole goes
        own = [float(getattr(c.position, k)) for c in up if c.type.name != "tube"]; low, high = float(getattr(lo, k)), float(getattr(hi, k))
        while high - low > 1.5 and float(getattr(a, k)) > low + .5 and not any(v < low + 1 for v in own): low += 1
        while high - low > 1.5 and float(getattr(b, k)) < high - .5 and not any(v > high - 1 for v in own): high -= 1
        ends.append((low, high))
    return Position(ends[0][0], ends[1][0], was[0].z), Position(ends[0][1], ends[1][1], was[1].z)


def _mend():
    old = element._alignment_box
    if getattr(old, "own_grid", False):
        return

    @functools.lru_cache(maxsize=None)
    def box(pid):
        return _cell(partdata.record(pid), old(pid))
    box.own_grid = True
    element._alignment_box = box


_mend()
