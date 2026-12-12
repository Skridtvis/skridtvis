# SPDX-License-Identifier: Apache-2.0
"""general joins. Any part, or a whole stud-up sub-build, attaches to any placed part by a pair of
real connectors (the LDCad snap data `conn` reads), at any angle the joint turns about.

The pose is built, never searched: the named connector of the joined part is put on the named connector
of the host, axes on one line, and the part is turned about that line by `angle`. Two things then judge
it, and nothing else does (no part lists, no hand boxes):

- `conn` must confirm the joint: its public graph over the two parts at their world poses has an edge at
  the joint point;
- the solid kernel (`skridtvis/solid.py`) must find no solid inside solid, here against the host (to choose
  which way along the axis the part goes) and in the checker against every part near it.

Connectors are named for a designer by `card(part)`: one numbered row per connector, with a role word
("stud", "antistud", "bar", "clip", "pin", "pinhole", "axle", "axlehole", "hinge", "ball", "socket", ...)
and the side of the part it faces. A selector is either that number, or words: a role, optionally a side,
optionally `#k` for the k-th match in card order. `"stud top #3"`, `"clip"`, `"pinhole +z #1"`, `7`.
"""
import math
import re

from . import ldraw
from . import mined
from .ldr_io import FlatPart

I3 = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)
SIDES = ("top", "bottom", "+x", "-x", "+z", "-z")
ROLES = ("stud", "antistud", "bar", "barhole", "clip", "pin", "pinhole", "axle", "axlehole", "hinge",
         "ball", "socket", "peg", "hole", "gen", "tube", "between", "turntable")
CONFIRM_TOL = 0.6          # LDU: a conn edge within this of the joint point confirms it


class JoinError(ValueError):
    """A join cannot be built or is not confirmed; the compiler wraps it in a DesignError."""


# ------------------------------------------------------------------------------------- vector maths

def _app(m, v):
    return (m[0] * v[0] + m[1] * v[1] + m[2] * v[2], m[3] * v[0] + m[4] * v[1] + m[5] * v[2],
            m[6] * v[0] + m[7] * v[1] + m[8] * v[2])


def _mul(a, b):
    return tuple(sum(a[3 * i + k] * b[3 * k + j] for k in range(3)) for i in range(3) for j in range(3))


def _tr(m):
    return (m[0], m[3], m[6], m[1], m[4], m[7], m[2], m[5], m[8])


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _unit(v):
    n = math.sqrt(_dot(v, v))
    return (v[0] / n, v[1] / n, v[2] / n) if n > 1e-12 else (0.0, 0.0, 0.0)


def _clean(v):
    """Round off float noise: within 1e-9 of a multiple of 1e-6 is that multiple; -0 is 0."""
    r = round(v, 6)
    if abs(v - r) < 1e-9:
        v = r
    return 0.0 if v == 0 else v


def clean_m(m):
    return tuple(_clean(x) for x in m)


def clean_v(v):
    return tuple(_clean(x) for x in v)


def axis_rot(t, deg):
    """The rotation by `deg` degrees about the unit axis t, right-handed (Rodrigues)."""
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    # exact quarter turns
    q = deg / 90.0
    if abs(q - round(q)) < 1e-12:
        c, s = [(1, 0), (0, 1), (-1, 0), (0, -1)][int(round(q)) % 4]
    x, y, z = t
    C = 1 - c
    return (c + x * x * C, x * y * C - z * s, x * z * C + y * s,
            y * x * C + z * s, c + y * y * C, y * z * C - x * s,
            z * x * C - y * s, z * y * C + x * s, c + z * z * C)


def _perp(v):
    """A unit vector perpendicular to v, chosen by a fixed rule."""
    for c in ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0)):
        p = _cross(v, c)
        if _dot(p, p) > 1e-6:
            return _unit(p)
    return (1.0, 0.0, 0.0)


def align(v, u, near, upright=False):
    """The rotation R with R.(near. v) = u that is closest to `near`: the smallest turn taking
    near.v onto u, applied after `near`. A half turn (near.v = -u) goes about a fixed perpendicular."""
    w = _unit(_app(near, v))
    u = _unit(u)
    d = max(-1.0, min(1.0, _dot(w, u)))
    if d > 1 - 1e-12:
        return tuple(near)
    if d < -1 + 1e-12:
        ax = _perp(u)
        # prefer a perpendicular that is one of near's own axes, so a flip of an aligned part stays aligned
        cols = [(near[0], near[3], near[6]), (near[1], near[4], near[7]), (near[2], near[5], near[8])]
        if upright:                     # a ball: a half turn about the part's own up keeps it upright
            cols = [cols[1], cols[0], cols[2]]
        for col in cols:
            if abs(_dot(col, u)) < 1e-9:
                ax = _unit(col)
                break
        return _mul(axis_rot(ax, 180.0), near)
    ax = _unit(_cross(w, u))
    ang = math.degrees(math.acos(d))
    return _mul(axis_rot(ax, ang), near)


# ------------------------------------------------------------------------------------- connectors

def _axis(c):
    return _unit(_app(c.R, (0.0, -1.0, 0.0)))


def _length(c):
    return sum(s[2] for s in c.secs if len(s) > 2)


def _radius(c):
    """The radius of the connector's longest section (a pin's collar or a hole's counterbore is short)."""
    best, ln = 0.0, -1.0
    for s in c.secs:
        if len(s) > 2 and isinstance(s[1], (int, float)) and s[2] > ln:
            best, ln = float(s[1]), s[2]
        elif len(s) == 2 and isinstance(s[1], (int, float)) and ln < 0:
            best = float(s[1])
    return best


def _variants(c):
    return {str(s[0]) for s in c.secs if s}


def role(c, bottom=None):
    """The designer's word for a connector. `bottom` is the part's lowest y (its body box's max y)."""
    if c.kind == "clip":
        return "clip"
    if c.kind == "finger":
        return "hinge"
    if c.kind == "sph":
        return "ball" if c.gender == "M" else "socket"
    if c.kind == "gen":
        if _is_ball(c):
            return "ball" if c.gender == "M" else "socket"
        return "gen"
    r, ln, var = _radius(c), _length(c), _variants(c)
    axle = "A" in var
    if c.gender == "M":
        if axle:
            return "axle"
        if abs(r - 6) <= 0.6 and ln <= 5.0:
            return "stud"
        if r <= 4.6:
            return "bar"
        if abs(r - 6) <= 0.6:
            return "pin"
        return "peg"
    if axle:
        return "axlehole"
    if c.source == "derived":
        return "tube"
    if r <= 4.6:
        return "barhole"
    if abs(r - 6) <= 0.6 and (ln <= 5.0 or (facing(c) == "bottom" and bottom is not None
                                             and abs(c.pos[1] - bottom) <= 1.0)):
        return "antistud"
    if abs(r - 6) <= 0.6:
        return "pinhole"
    if 7 <= r <= 9 and ln <= 5.0:
        return "antistud"
    return "hole"


def _is_ball(c):
    """a ball joint is a `gen` connector whose bounding shape is a sphere (the shadow library's ball
    joints, tow balls and their sockets)."""
    return c.kind in ("gen", "sph") and bool(c.secs) and str(c.secs[0][0]) == "sph"


def ball_out(c, centre):
    """The way a ball (or its socket) faces: from the part's body centre to the ball, on the nearest axis.
    A ball's own snap axis says nothing about where it sticks out."""
    d = tuple(c.pos[k] - centre[k] for k in range(3))
    k = max(range(3), key=lambda i: abs(d[i]))
    if abs(d[k]) < 1e-6:
        return outward(c)
    out = [0.0, 0.0, 0.0]
    out[k] = 1.0 if d[k] > 0 else -1.0
    return tuple(out)


def facing(c):
    """Which way the connector faces out of its part (a male points along its axis, a socket's mouth
    and a clip's opening against it): a side word, or 'angled'."""
    a = _axis(c)
    if c.gender == "F" and c.kind == "cyl":
        a = (-a[0], -a[1], -a[2])
    return side_word(a)


def outward(c):
    """The unit direction the connector faces, in its part's frame (see `facing`)."""
    a = _axis(c)
    if c.gender == "F" and c.kind == "cyl":
        a = (-a[0], -a[1], -a[2])
    return a


def side_word(a):
    best = None
    for name, d in (("top", (0, -1, 0)), ("bottom", (0, 1, 0)), ("+x", (1, 0, 0)), ("-x", (-1, 0, 0)),
                    ("+z", (0, 0, 1)), ("-z", (0, 0, -1))):
        if _dot(a, d) > 0.999:
            best = name
    return best or "angled"



# ------------------------------------------------------------------------------------- words for directions

_DIRS = (("up", (0.0, -1.0, 0.0)), ("down", (0.0, 1.0, 0.0)), ("+x", (1.0, 0.0, 0.0)), ("-x", (-1.0, 0.0, 0.0)),
         ("+z", (0.0, 0.0, 1.0)), ("-z", (0.0, 0.0, -1.0)))


def dir_words(v):
    """A direction in plain words: 'up', '+x', or 'mostly +x, 30 deg toward up'. y is down in LDraw, so
    world 'up' is -y."""
    v = _unit(v)
    if v == (0.0, 0.0, 0.0):
        return "nowhere"
    best = max(_DIRS, key=lambda d: _dot(v, d[1]))
    c = max(-1.0, min(1.0, _dot(v, best[1])))
    if c > 0.9995:
        return best[0]
    rest = tuple(v[k] - c * best[1][k] for k in range(3))
    second = max((d for d in _DIRS if abs(_dot(d[1], best[1])) < 0.5), key=lambda d: _dot(rest, d[1]))
    return f"{best[0]}, {math.degrees(math.acos(c)):.0f} deg toward {second[0]}"


def line_words(v):
    """A line (either way along it) in words: 'x (left-right)', 'up-down', 'z (front-back)', or angled."""
    v = _unit(v)
    names = (("x (left-right)", (1.0, 0.0, 0.0)), ("up-down", (0.0, 1.0, 0.0)), ("z (front-back)", (0.0, 0.0, 1.0)))
    best = max(names, key=lambda d: abs(_dot(v, d[1])))
    if abs(_dot(v, best[1])) > 0.9995:
        return best[0]
    if _dot(v, best[1]) < 0:
        v = tuple(-x for x in v)
    return "angled, " + dir_words(v)


def axis_words(r, R=None):
    """Which way a connector's axis runs, in words, in the part's frame (R None) or the world (R the part's world
    turn): which way a bar runs, which way a clip's jaw opens, which way a hinge pin runs, where a stud points."""
    R = R if R is not None else I3
    c = r.c
    ax = _app(R, _axis(c))
    out = _app(R, r.out)
    if r.role in ("stud", "pin", "axle", "peg"):
        return f"points {dir_words(out)}"
    if r.role in ("antistud", "pinhole", "axlehole", "hole", "tube", "barhole"):
        return f"mouth opens {dir_words(out)}, axis {line_words(ax)}"
    if r.role == "bar":
        return f"bar runs {line_words(ax)}"
    if r.role == "clip":
        jaw = ""
        if r.centre is not None:
            d = tuple(c.pos[k] - r.centre[k] for k in range(3))
            a0 = _axis(c)
            d = tuple(d[k] - _dot(d, a0) * a0[k] for k in range(3))
            if _dot(d, d) > 1e-6:
                jaw = f", jaw opens {dir_words(_app(R, d))}"
        return f"holds a bar running {line_words(ax)}{jaw}"
    if r.role == "hinge":
        return f"hinge pin runs {line_words(ax)}"
    if r.role in ("ball", "socket"):
        return f"sticks out {dir_words(out)}"
    return f"axis {line_words(ax)}"


def pose_words(R):
    """A body's world orientation in words: where its top and its front (LDraw -z) face."""
    return (f"its top faces {dir_words(_app(R, (0.0, -1.0, 0.0)))}, "
            f"its front (-z) faces {dir_words(_app(R, (0.0, 0.0, -1.0)))}")


MATES = {"stud": "antistud, clip (a stud is a short bar)", "antistud": "stud", "bar": "clip, barhole",
         "barhole": "bar, a stud-sized peg of radius 4", "clip": "bar", "pin": "pinhole",
         "pinhole": "pin, axle (free)", "axle": "axlehole, pinhole (spins)", "axlehole": "axle",
         "hinge": "hinge (interleaving fingers, or the other half's hinge pin or bar)", "ball": "socket", "socket": "ball", "peg": "hole",
         "hole": "peg", "gen": "gen of the same group",
         "between": "a stud-sized antistud (a 1 x 1 round plate, a round tile) gripped by the four studs around it",
         "turntable": "the other half of the turntable (it turns)",
         "tube": "a stud from below (conn derives it from the tube primitive; declared from its closed end, "
                 "so join through the antistuds instead)"}


class Row:
    __slots__ = ("n", "c", "role", "side", "pos", "out", "centre", "word")

    def __init__(self, n, c, bottom=None, centre=None):
        self.n, self.c = n, c
        self.centre = centre
        self.role = role(c, bottom)
        self.word = self.role      # the card's word; `role` stays the engine's own reading (see `words_for`)
        self.out = ball_out(c, centre) if (_is_ball(c) and centre is not None) else outward(c)
        self.side = side_word(self.out)
        self.pos = tuple(round(v, 2) for v in c.pos)

    def words(self):
        return f"{self.word} {self.side}"

    def line(self, k=None):
        c = self.c
        g = {"M": "male", "F": "female"}.get(c.gender, "-")
        k = "" if k is None else f" #{k}"
        free = "slides" if c.slide else ""
        return (f"{self.n:3d}  {self.word:9s} {self.side:6s}{k:4s} {c.kind:6s} {g:6s} at "
                f"({self.pos[0]:g}, {self.pos[1]:g}, {self.pos[2]:g})  r={_radius(c):g} len={_length(c):g}"
                f" {free}".rstrip() + "  | " + axis_words(self))


_rows_cache = {}


def rows(part):
    """The card's rows: every connector of the part, numbered in a fixed order (role, side, then
    position top to bottom, x, z)."""
    canon = ldraw.canonical(part)
    got = _rows_cache.get(canon)
    if got is not None:
        return got
    from . import conn
    cs = [c for c in conn.points(canon) if c.gender in ("M", "F") or c.kind in ("finger", "gen")]
    # a tyre seat row (rules.md 1.10) is for checking a tyre on its rim, not a row a design picks: the card keeps
    # the part's older tyre rows, so its row numbers and selectors are what they were
    cs = [c for c in cs if c.group not in conn.SEATED_GROUPS]      # a wheel mount row (rules.md 1.11) likewise
    order = {r: i for i, r in enumerate(ROLES)}
    try:
        inf = ldraw.info(canon)
        bottom = inf["max"][1]
        centre = tuple((inf["min"][k] + inf["max"][k]) / 2.0 for k in range(3))
    except ValueError:
        bottom = centre = None
    tmp = [Row(0, c, bottom, centre) for c in cs]
    for r, w in zip(tmp, words_for(canon, cs, bottom)):
        r.word = w
    tmp.sort(key=lambda r: (order.get(r.role, 99), SIDES.index(r.side) if r.side in SIDES else 9,
                            r.pos[1], r.pos[0], r.pos[2], r.c.kind, r.c.gender or ""))
    out = []
    for n, r in enumerate(tmp):
        r.n = n
        out.append(r)
    _rows_cache[canon] = out
    return out


_between_cache = {}


def between_rows(part):
    """the places between four top studs of a part (the centre of every 20 LDU square of its studs), as rows
    with the role `between`, numbered after the card's own rows. Not connectors in the data: a guest's antistud set
    there is gripped by the four studs, and conn's graph reads that as a joint of kind `four`."""
    canon = ldraw.canonical(part)
    got = _between_cache.get(canon)
    if got is not None:
        return got
    import dataclasses
    from . import conn
    rs = rows(canon)
    cs = [r.c for r in rs if r.role == "stud"]
    out = []
    for mid, R in sorted(conn.four_stud_centres(cs), key=lambda t: (round(t[0][1], 2), round(t[0][0], 2),
                                                                    round(t[0][2], 2))):
        corner = next(c for c in cs if c.R == R)
        c = dataclasses.replace(corner, pos=tuple(float(v) for v in mid), source="between")
        r = Row(len(rs) + len(out), c)
        r.role = "between"
        out.append(r)
    _between_cache[canon] = out
    return out


def words_for(canon, cs, bottom=None):
    """the card's word for each connector in `cs` (a part's connectors), aligned with `cs`. It starts from
    `role` and renames only where the role word names something a person would not: read from what built models
    do with these rows (tools/omr_pairs.py, joined pairs by their role words).

    - a stud whose own section is stud-sized but sits on a wider collar inside the part (6141's stud, 4073's) reads
      `pin` by length; it is a `stud`.
    - a stud-sized female that lies inside the part's own bottom antistud, on its axis (3062b's hollow, from the
      hollow stud down) is where a stud from below goes (3062b on 3062b in 146 sets): an `antistud`.
    - in a part titled Hinge, a bar, barhole, pin or pinhole at least 12 LDU from every stud and antistud (outside
      the stud grid: the knuckle, not a tile's underside bar) is the `hinge`
      (2429 with 2430 in 236 sets; 3830 with 3831).
    - in a part titled Turntable, the bar, antistud or pinhole at its centre is the `turntable` (3679 on 3680, 141
      sets).
    The engine's own `role` is unchanged, and a selector may still use it."""
    from . import conn
    base = [role(c, bottom) for c in cs]
    title = (ldraw.title(canon) or "")
    studs = [c for c, b in zip(cs, base) if b == "stud"]
    anti = [c for c, b in zip(cs, base) if b == "antistud" and facing(c) == "bottom"]
    out = []
    for c, b in zip(cs, base):
        w = b
        if c.kind == "cyl" and c.gender == "M" and b == "pin" and _collared_stud(c):
            w = "stud"
        elif c.kind == "cyl" and c.gender == "F" and b == "pinhole" and any(_inside(c, a) for a in anti):
            w = "antistud"
        if "Hinge" in title and c.kind == "cyl" and b in ("bar", "barhole", "pin", "pinhole") and studs + anti \
                and all(math.hypot(c.pos[0] - s.pos[0], c.pos[2] - s.pos[2]) >= 12.0 for s in studs + anti):
            w = "hinge"
        if "Turntable" in title and c.kind == "cyl" and b in ("bar", "barhole", "antistud", "pinhole") \
                and abs(c.pos[0]) < 0.5 and abs(c.pos[2]) < 0.5 and _radius(c) <= 6.6:
            w = "turntable"
        out.append(w)
    return out


def _collared_stud(c):
    six = [s for s in c.secs if len(s) > 2 and isinstance(s[1], (int, float)) and abs(float(s[1]) - 6.0) <= 0.6]
    rest = [s for s in c.secs if len(s) > 2 and s not in six]
    return bool(six) and sum(s[2] for s in six) <= 5.0 + 1e-6 and bool(rest) and \
        all(isinstance(s[1], (int, float)) and float(s[1]) > 6.6 for s in rest)


def _row_span(c):
    a = _axis(c)
    ln = _length(c)
    return a, c.pos, tuple(c.pos[k] + ln * a[k] for k in range(3))


def _inside(f, a):
    """f lies on a's axis line and their spans overlap."""
    ax, p0, p1 = _row_span(a)
    fx, q0, q1 = _row_span(f)
    if abs(_dot(ax, fx)) < 0.99:
        return False
    d = tuple(q0[k] - p0[k] for k in range(3))
    al = _dot(d, ax)
    if math.sqrt(max(0.0, _dot(d, d) - al * al)) > 0.5:
        return False
    lo1, hi1 = sorted((0.0, _dot(tuple(p1[k] - p0[k] for k in range(3)), ax)))
    lo2, hi2 = sorted((al, _dot(tuple(q1[k] - p0[k] for k in range(3)), ax)))
    return min(hi1, hi2) - max(lo1, lo2) > 0.5


def _one_place(got):
    """several rows a selector names are one place when every one lies on the first's axis line with spans that
    overlap (6141's derived stud and its collared stud; 3062b's antistud and its hollow): the first is meant."""
    return all(_inside(r.c, got[0].c) for r in got[1:])


def _ordinal(rs, r):
    same = [q for q in rs if q.word == r.word and q.side == r.side]
    return same.index(r)


_SHAPE_TITLES = ("slope", "wedge", "wing", "round", "curved", "macaroni")


def _side_words(v):
    """a level direction as side words: '+x', '-z', or '+x -z' for a diagonal (within 22.5 degrees of one)."""
    x, z = v[0], v[2]
    n = math.hypot(x, z)
    if n < 1e-9:
        return None
    x, z = x / n, z / n
    a = math.degrees(math.atan2(z, x)) % 360.0
    k = int(((a + 22.5) % 360.0) // 45.0)
    return ("+x", "+x +z", "+z", "-x +z", "-x", "-x -z", "-z", "+x -z")[k]


def shape(part):
    """the shape of a slope, curved slope, wedge or round-cornered part, read from its true mesh (the voxel solid
    the clearance test uses): which way its top falls, which way its underside rises, and which corner of its footprint
    is cut away. Returns (words, facts) with the directions as unit vectors in the part's frame, or None when the part
    is not one of those (by its title) or shows none of it."""
    from . import solid as _solid
    canon = ldraw.canonical(part)
    title = (ldraw.title(canon) or "").lower()
    if title.startswith("~moved to ") and title.split():
        title = (ldraw.title(title.split()[-1]) or "").lower()     # a moved part's stub: the shape is the target's
    if not any(w in title for w in _SHAPE_TITLES) or "round with" in title and "corner" not in title:
        return None
    s = _solid.solid(canon)
    nx, ny, nz = s.n
    p = s.pitch
    studs = [r.pos for r in rows(canon) if r.c.kind == "cyl" and r.c.gender == "M" and r.out[1] < -0.9
             and abs(_radius(r.c) - 6) <= 0.6]
    top, bot = {}, {}
    for k in range(nz):
        for i in range(nx):
            x, z = s.origin[0] + (i + 0.5) * p, s.origin[2] + (k + 0.5) * p
            above = [q[1] for q in studs if math.hypot(x - q[0], z - q[2]) <= 6.5]
            t = b = None
            for j in range(ny):
                if s.deep[i + nx * (j + ny * k)]:
                    y = s.origin[1] + (j + 0.5) * p
                    if any(y < sy for sy in above):     # a stud above the body's top is not the body
                        continue
                    t = y if t is None else t
                    b = y
            if t is not None:
                top[(i, k)], bot[(i, k)] = t, b
    if not top:
        return None
    xs = [s.origin[0] + (i + 0.5) * p for (i, _k) in top]
    zs = [s.origin[2] + (k + 0.5) * p for (_i, k) in top]
    x0, x1, z0, z1 = min(xs), max(xs), min(zs), max(zs)
    wx, wz = max(x1 - x0, p), max(z1 - z0, p)

    def strip(which, h):
        out = []
        for (i, k), v in h.items():
            x, z = s.origin[0] + (i + 0.5) * p, s.origin[2] + (k + 0.5) * p
            if ((which == "-x" and x <= x0 + wx / 4) or (which == "+x" and x >= x1 - wx / 4)
                    or (which == "-z" and z <= z0 + wz / 4) or (which == "+z" and z >= z1 - wz / 4)):
                out.append(v)
        return sum(out) / len(out) if out else None
    vec = {"-x": (-1.0, 0.0, 0.0), "+x": (1.0, 0.0, 0.0), "-z": (0.0, 0.0, -1.0), "+z": (0.0, 0.0, 1.0)}
    opp = {"-x": "+x", "+x": "-x", "-z": "+z", "+z": "-z"}
    words, facts = [], {}
    # the underside is read only on an inverted part: a hollow slope's shell would read as a rising underside
    for h, name in ((top, "top"), (bot, "under")) if "inverted" in title else ((top, "top"),):
        m = {w: strip(w, h) for w in vec}
        low = []
        for w in vec:
            a, b = m[w], m[opp[w]]
            if a is None or b is None:
                continue
            # the top falls toward w when its height there is lower (y down: larger); the underside rises toward w
            # when its bottom there is higher (smaller)
            d = (a - b) if name == "top" else (b - a)
            if d > 4.0:
                low.append((w, d))
        if not low and name == "top":
            # a ridge or a peak: the sides fall from the middle (3688, 93273, 6091)
            mid = [v for (i, k), v in h.items() if abs(s.origin[0] + (i + 0.5) * p - (x0 + x1) / 2) <= wx / 4
                   and abs(s.origin[2] + (k + 0.5) * p - (z0 + z1) / 2) <= wz / 4]
            mc = sum(mid) / len(mid) if mid else None
            falls = [w for w in vec if mc is not None and m[w] is not None and m[w] - mc > 4.0]
            if falls:
                words.append(f"the top falls from the middle toward {' and '.join(falls)}")
            continue
        if not low:
            continue
        v = _unit(tuple(sum(vec[w][c] for w, _d in low) for c in range(3)))
        drop = max(d for _w, d in low)
        if name == "top":
            if v == (0.0, 0.0, 0.0):
                words.append(f"the top falls on {'all four' if len(low) == 4 else 'opposite'} sides from the middle")
            else:
                words.append(f"the low side is toward {_side_words(v)} (the top falls about {drop:.0f} LDU)")
                facts["falls"] = v
        else:
            if v != (0.0, 0.0, 0.0):
                words.append(f"the underside rises toward {_side_words(v)} (about {drop:.0f} LDU; an inverted slope)")
                facts["rises"] = v
    # a cut or round corner: a corner of the footprint's box with little under it, while the quarter it ends is mostly
    # there; a quarter with almost nothing in it is a corner piece's open quarter (2357, 3063b), said as such
    mx, mz = (x0 + x1) / 2.0, (z0 + z1) / 2.0

    def fill(sx, sz, c):
        cx, cz = (x1 if sx > 0 else x0), (z1 if sz > 0 else z0)
        tot = full = 0
        for i in range(nx):
            x = s.origin[0] + (i + 0.5) * p
            if not 0.0 <= sx * (cx - x) <= c:       # inside the footprint's box, within c of the corner
                continue
            for k in range(nz):
                z = s.origin[2] + (k + 0.5) * p
                if not 0.0 <= sz * (cz - z) <= c:
                    continue
                tot += 1
                full += (i, k) in top
        return full / tot if tot else 1.0
    kind = "round" if "round" in title or "macaroni" in title else "cut"
    cw, cf = [], {}
    for sx in (-1, 1):
        for sz in (-1, 1):
            v = _unit((float(sx), 0.0, float(sz)))
            quarter = fill(sx, sz, min(wx, wz) / 2.0 - p)
            if quarter < 0.15 and "corner" in title:
                cw.append(f"a corner piece: its open quarter is at {_side_words(v)}")
                cf.setdefault("open", []).append(v)
            elif fill(sx, sz, min(6.0, wx / 4, wz / 4)) < 0.4:
                cw.append(f"the {kind} corner is at {_side_words(v)}")
                cf.setdefault("corner", []).append(v)
    if len(cf.get("corner", [])) < 4:          # four round corners is a round part, said by its title already
        words += cw
        facts.update(cf)
    return (words, facts) if words else None


_curved_cache = {}
_curved_prof = {}


def curved(part):
    """which face of a round part is its curved outer side. {"top": "dome" | "flat" | "hollow", "bottom": ...}
    for a part whose outline is round and one of whose two faces (up, down in its own frame) is a dome: read from the
    true solid, along 16 rays at three distances from the middle, how deep the first solid lies below the face; a
    dome is shallowest in the middle and deeper toward the edge all round (studs on the face are stepped over; the
    first face of the LDraw mesh along each ray, so a thin shell counts). None
    for any other part."""
    canon = ldraw.canonical(part)
    if canon in _curved_cache:
        return _curved_cache[canon]
    out = None
    try:
        from .mesh import part_mesh
        inf = ldraw.info(canon)
        lo, hi = inf["min"], inf["max"]
        wx, wz = hi[0] - lo[0], hi[2] - lo[2]
        if abs(wx - wz) <= 2.0 and min(wx, wz) >= 30.0:
            mesh = part_mesh(canon)

            def hits(x, z):
                ts = []
                for tri, tlo, thi in mesh:
                    if x < tlo[0] or x > thi[0] or z < tlo[2] or z > thi[2]:
                        continue
                    a, b, c = tri
                    d = (b[0] - a[0]) * (c[2] - a[2]) - (c[0] - a[0]) * (b[2] - a[2])
                    if abs(d) < 1e-9:
                        continue
                    w1 = ((x - a[0]) * (c[2] - a[2]) - (c[0] - a[0]) * (z - a[2])) / d
                    w2 = ((b[0] - a[0]) * (z - a[2]) - (x - a[0]) * (b[2] - a[2])) / d
                    w0 = 1.0 - w1 - w2
                    if min(w0, w1, w2) >= 0:
                        ts.append(w0 * a[1] + w1 * b[1] + w2 * c[1])
                return ts
            cx, cz = (lo[0] + hi[0]) / 2.0, (lo[2] + hi[2]) / 2.0
            rad = min(wx, wz) / 2.0
            rs = rows(canon)
            studs = {"top": [r.c.pos for r in rs if r.role == "stud" and r.side == "top"],
                     "bottom": [r.c.pos for r in rs if r.role == "stud" and r.side == "bottom"]}
            prof = {}
            for face, y0, dy in (("top", lo[1], 1.0), ("bottom", hi[1], -1.0)):
                rows_ = []
                for a in range(16):
                    ang = a * math.pi / 8.0
                    ds = []
                    for f in (0.2, 0.55, 0.9):
                        x, z = cx + f * rad * math.cos(ang), cz + f * rad * math.sin(ang)
                        if any(math.hypot(x - q[0], z - q[2]) < 7.0 for q in studs[face]):
                            ds.append(None)
                            continue
                        ts = hits(x, z)
                        ds.append((min(ts) - y0) if ts and dy > 0 else (y0 - max(ts)) if ts else None)
                    rows_.append(ds)
                prof[face] = rows_
            _curved_prof[canon] = prof
            words = {}
            for face, rows_ in prof.items():
                dome = hollow = flat = 0
                n = 0
                for d0, dm, de in rows_:
                    if de is None or (d0 is None and dm is None):
                        continue
                    n += 1
                    near = d0 if d0 is not None else dm
                    if de - near > 0.12 * rad and (dm is None or near - 1.0 <= dm <= de + 1.0):
                        dome += 1
                    elif max(d0 or 0.0, dm or 0.0) - de > 0.15 * rad:
                        hollow += 1
                    elif abs(de - (dm if dm is not None else d0)) <= 4.0 and de <= 4.0:
                        flat += 1         # a hole or a stud in the very middle is stepped over
                if n >= 8 and dome >= 0.85 * n:
                    words[face] = "dome"
                elif n >= 8 and hollow >= 0.85 * n:
                    words[face] = "hollow"
                elif n >= 8 and flat >= 0.85 * n:
                    words[face] = "flat"
                else:
                    words[face] = ""
            if "dome" in words.values():
                out = words
    except Exception:
        out = None
    _curved_cache[canon] = out
    return out


def curved_line(part, R=None):
    """the card's line for a dome or dish: which side is the curved outer side and which way it points, in the
    part's frame, or in the world when R (the placed part's turn) is given."""
    c = curved(part)
    if not c:
        return None
    say = {"dome": "the curved outer side (a dome)", "hollow": "hollow (the inside of the dome)",
           "flat": "flat", "": "not one plain face (studs, a rim or a hole)"}
    parts_ = []
    for face, v in (("top", (0.0, -1.0, 0.0)), ("bottom", (0.0, 1.0, 0.0))):
        where = (f"its {face}" if R is None else f"its {face}, facing world {dir_words(_app(R, v))},")
        parts_.append(f"{where} is {say[c[face]]}")
    head = "curved (its own frame): " if R is None else "curved (in the world, as placed): "
    tip = ""
    if R is None and c["bottom"] == "dome":
        tip = "; stood as it is, it is a bowl turned over: the dome points down (a chin or a hull)"
    elif R is None and c["top"] == "dome":
        tip = "; stood as it is, the dome points up (a cap); turned over (flip, or a studs-down join) it hangs as a chin"
    return head + "; ".join(parts_) + tip


def shape_line(part, R=None):
    """the card's shape line, in the part's frame, or in the world when R (the placed part's turn) is given."""
    sh = shape(part)
    if sh is None and (R is None or not curved(part)):
        return None
    if R is None:
        return "shape (its own frame): " + "; ".join(sh[0])
    _w, f = sh if sh is not None else ([], {})
    out = []
    c = curved(part)
    if c:
        # which way the dome of a dome or dish points, as placed
        face = "top" if c["top"] == "dome" else "bottom"
        v = _app(R, (0.0, -1.0, 0.0) if face == "top" else (0.0, 1.0, 0.0))
        out.append(f"its dome (the curved outer side, its {face}) faces world {dir_words(v)}")
    if "falls" in f:
        out.append(f"the low side is toward world {_side_words(_app(R, f['falls']))}")
    if "rises" in f:
        out.append(f"the underside rises toward world {_side_words(_app(R, f['rises']))}")
    kind = "round" if any("round corner" in w for w in _w) else "cut"
    for v in f.get("corner", []):
        out.append(f"the {kind} corner is at world {_side_words(_app(R, v))}")
    for v in f.get("open", []):
        out.append(f"the open quarter is at world {_side_words(_app(R, v))}")
    up = _app(R, (0.0, -1.0, 0.0))
    if up[1] > -0.99:
        out.append(f"(the part is not upright: its top faces {dir_words(up)})")
    return "shape (in the world, as placed): " + "; ".join(out) if out else None


def stud_heights_line(part):
    """a part whose top studs stand at two heights (the inverted curved slopes 24201, 32803, 13547: the real
    parts' tops step down a plate, as their LDraw files draw them and as the sets use them): what lies over them grips
    only the high ones, and the sets bring the low ones level with a plate, or None."""
    rs = [r for r in rows(part) if r.word == "stud" and r.side == "top"]
    hs = sorted({round(r.pos[1]) for r in rs})
    if len(hs) < 2:
        return None
    lo = [r for r in rs if round(r.pos[1]) != hs[0]]
    step = hs[-1] - hs[0]
    plates = step / 8.0
    return (f"top studs at {len(hs)} heights: {', '.join(f'stud top #{_ordinal(rs, r)}' for r in lo)} stand{'s' if len(lo) == 1 else ''} {step:g} LDU "
            f"({plates:g} plate{'s' if plates != 1 else ''}) below the rest, so a part laid over the whole top grips only "
            f"the high ones; the sets put a plate on the low ones (a 1 x 1 or 1 x 2, the size of the low row) and the top is "
            f"then level, which is how an inverted slope sits flush under a panel")


def card(part):
    """The lines of `python3 -m skridtvis card PART`."""
    canon = ldraw.canonical(part)
    rs = rows(canon)
    inf = ldraw.info(canon)
    from . import conn
    ob = ldraw.obsolete(canon)
    lines = [f"{canon}  {ldraw.title(canon)}" + (f"  ({ob})" if ob else ""),
             f"  body box x {inf['min'][0]:g}..{inf['max'][0]:g}, y {inf['min'][1]:g}..{inf['max'][1]:g}, "
             f"z {inf['min'][2]:g}..{inf['max'][2]:g} LDU (y down: top is -y); coverage {conn.coverage(canon)}",
             f"  {len(rs)} connector(s). Select one by its number or by words: role, side, #k, or by its place: "
             f"role at [i, j], the footprint cell counted in studs from the low corner (the corner a lattice `at` "
             f"names; on a part turned about the vertical, counted as it lies)",
             "    n  role      side   #k   kind   gender position              size   | which way it runs | cell"]
    for r in rs:
        i, j = cell_of(canon, r)
        lines.append("  " + r.line(_ordinal(rs, r)) + f" | at [{i}, {j}]")
    seen = []
    for r in rs:
        if r.word not in seen:
            seen.append(r.word)
    lines.append("  mates: " + "; ".join(f"{x} with {MATES.get(x, '?')}" for x in seen))
    sl = shape_line(canon)
    if sl:
        lines.append("  " + sl)
    cl = curved_line(canon)
    if cl:
        lines.append("  " + cl)
    hl = stud_heights_line(canon)
    if hl:
        lines.append("  " + hl)
    bw = between_rows(canon)
    if bw:
        lines.append(f"  between: {len(bw)} place(s) between four top studs, 'between #k' from 0 (a stud-sized "
                     f"antistud there is gripped by the four, kind four): "
                     + "; ".join(f"#{k} at ({r.pos[0]:g}, {r.pos[1]:g}, {r.pos[2]:g})" for k, r in enumerate(bw[:6]))
                     + (" ..." if len(bw) > 6 else ""))
    return lines


def _turn_of(R):
    """the quarter turn about the vertical a pose R is (0 to 3), or None when R is not one (a part lying on
    its side, or upside down): its cells are then counted in its own frame."""
    if R is None:
        return 0
    from .lattice import ROT
    for k, m in ROT.items():
        if all(abs(float(R[i]) - m[i]) < 1e-6 for i in range(9)):
            return k
    return None


_cell_frame_cache = {}


def _cell_frame(canon, turn):
    """(matrix, minx, minz, w, d): the part turned `turn` quarters and the low corner of its footprint, the same
    corner a lattice `at` names (the lattice record when the part is a whole number of plates tall, else its body
    box)."""
    key = (canon, turn)
    got = _cell_frame_cache.get(key)
    if got is not None:
        return got
    from . import lattice
    m = lattice.ROT[turn]
    try:
        _rec, rr = lattice._record(canon, turn)
        out = (m, float(rr["minx"]), float(rr["minz"]), int(rr["w"]), int(rr["d"]))
    except (ValueError, KeyError):
        inf = ldraw.info(canon)
        lo, hi = inf["min"], inf["max"]
        cs = [(m[0] * x + m[2] * z, m[6] * x + m[8] * z) for x in (lo[0], hi[0]) for z in (lo[2], hi[2])]
        x0, z0 = min(c[0] for c in cs), min(c[1] for c in cs)
        x1, z1 = max(c[0] for c in cs), max(c[1] for c in cs)
        out = (m, x0, z0, max(1, math.ceil((x1 - x0 - 1.0) / 20.0)), max(1, math.ceil((z1 - z0 - 1.0) / 20.0)))
    _cell_frame_cache[key] = out
    return out


def cell_of(part, r, R=None):
    """the footprint cell [i, j] a connector row lies in, counted in studs from the footprint's low corner
    (the corner a lattice `at` names), with the part turned as R turns it about the vertical; a connector on the
    footprint's edge (a side stud) counts in the cell it faces out of. R not a quarter turn about the vertical:
    the part's own frame, the card's cell."""
    canon = ldraw.canonical(part)
    turn = _turn_of(R)
    m, minx, minz, w, d = _cell_frame(canon, 0 if turn is None else turn)
    x, z = r.c.pos[0], r.c.pos[2]
    tx, tz = m[0] * x + m[2] * z, m[6] * x + m[8] * z
    i = min(max(math.floor((tx - minx) / 20.0 + 1e-6), 0), w - 1)
    j = min(max(math.floor((tz - minz) / 20.0 + 1e-6), 0), d - 1)
    return [int(i), int(j)]


_AT_CELL = re.compile(r"\bat\s*\[?\s*(-?\d+)\s*[, ]\s*(-?\d+)\s*\]?")


def world_side(r, R):
    """The side word a row faces in the world, its part turned by R."""
    return side_word(_app(R, r.out)) if R is not None else r.side


def select(part, sel, what="connector", R=None):
    """The Row a selector names. A number (or 'c<number>'), or words: role [side] [#k]. `facing SIDE`
    names the side in the world frame of the placed part (R its world turn): "stud facing +x" on a host
    turned by `rot` is the stud that points to world +x, whatever its card says."""
    canon = ldraw.canonical(part)
    rs = rows(canon)
    if not rs:
        raise JoinError(f"part {canon} has no connectors in the connection data, so it cannot be joined")
    if isinstance(sel, bool):
        raise JoinError(f"{what}: a selector is a number or words, got {sel!r}")
    if isinstance(sel, int):
        if 0 <= sel < len(rs):
            return rs[sel]
        raise JoinError(f"{what}: {canon} has connectors 0 to {len(rs) - 1}, not {sel}")
    if not isinstance(sel, str) or not sel.strip():
        raise JoinError(f"{what}: a selector is a number or words, got {sel!r}")
    want_cell = None
    low = sel.lower()
    mc = _AT_CELL.search(low)
    if mc:
        want_cell = [int(mc.group(1)), int(mc.group(2))]
        low = low[:mc.start()] + " " + low[mc.end():]
    toks = low.replace(",", " ").split()
    if want_cell is None and len(toks) == 1 and toks[0].startswith("c") and toks[0][1:].isdigit():
        return select(canon, int(toks[0][1:]), what)
    if want_cell is None and len(toks) == 1 and toks[0].isdigit():
        return select(canon, int(toks[0]), what)
    want_role = want_side = want_world = None
    k = None
    world = False
    for t in toks:
        if t in ("facing", "world", "pointing"):
            world = True
            continue
        side = {"up": "top", "down": "bottom", "under": "bottom", "-y": "top", "+y": "bottom"}.get(t, t)
        if t in ROLES or t in ("finger", "fingers"):
            want_role = "hinge" if t.startswith("finger") else t
        elif side in SIDES or side == "angled":
            if world:
                want_world = side
                world = False
            else:
                want_side = side
        elif t.startswith("#") and t[1:].isdigit():
            k = int(t[1:])
        else:
            raise JoinError(f"{what}: {sel!r}: the word {t!r} is not a role ({', '.join(ROLES)}), a side "
                            f"({', '.join(SIDES)}, angled), 'facing SIDE' (world frame), 'at [i, j]' (the "
                            f"footprint cell) or #k")
    if want_role == "between":
        rs = rs + between_rows(canon)
    # a row answers to its card word and to the engine's own role (an older design's "pin" on 6141 still works)
    got = [r for r in rs if (want_role is None or r.word == want_role or r.role == want_role)
           and (want_side is None or r.side == want_side) and (want_world is None or world_side(r, R) == want_world)
           and (want_cell is None or cell_of(canon, r, R) == want_cell)]
    turned = "" if _turn_of(R) in (0, None) else f", cells counted as the part lies (turned {_turn_of(R)})"
    if not got:
        if want_cell is not None:
            near = [r for r in rs if (want_role is None or r.word == want_role or r.role == want_role)
                    and (want_side is None or r.side == want_side)]
            raise JoinError(f"{what}: {sel!r} matches no connector of {canon} in cell {want_cell}{turned}; "
                            + ("the ones the other words name are in: " + "; ".join(
                                f"{r.n} {r.words()} #{_ordinal(rs, r)} at {cell_of(canon, r, R)}" for r in near[:40])
                               if near else "it has: " + "; ".join(f"{r.n} {r.words()} at {cell_of(canon, r, R)}"
                                                                     for r in rs[:40])))
        raise JoinError(f"{what}: {sel!r} matches no connector of {canon}; it has: "
                        + "; ".join(f"{r.n} {r.words()}" + (f" (facing {world_side(r, R)})" if R is not None
                                                             and world_side(r, R) != r.side else "")
                                    for r in rs[:40]))
    if k is None:
        if len(got) == 1 or _one_place(got):
            return got[0]
        raise JoinError(f"{what}: {sel!r} matches {len(got)} connectors of {canon}{turned}: "
                        + "; ".join(f"{r.n} = {r.words()} #{_ordinal(rs, r)} at cell {cell_of(canon, r, R)}"
                                    for r in got[:16])
                        + ("; and more" if len(got) > 16 else "")
                        + "; add a side, 'at [i, j]' or #k, or give the number")
    if k >= len(got):
        raise JoinError(f"{what}: {sel!r}: only {len(got)} match ({', '.join(str(r.n) for r in got)}), "
                        f"#k counts from 0")
    return got[k]


def candidates(part, limit=24):
    rs = rows(part)
    out = "; ".join(f"{r.n}={r.role} {r.side}#{_ordinal(rs, r)}" for r in rs[:limit])
    if len(rs) > limit:
        out += f"; and {len(rs) - limit} more (python3 -m skridtvis card {ldraw.canonical(part)})"
    return out


# ------------------------------------------------------------------------------------- the pose

def _flat(n, part, pos, R):
    return FlatPart(n, ldraw.canonical(part) + ".dat", "16", tuple(float(v) for v in R),
                    tuple(float(v) for v in pos), "")


def _off_line(c, point):
    """how far a joint point is from a world connector: across its line for a cylinder or a clip (a part slid
    along a bar or an axle is joined anywhere along it), within its length; the plain distance otherwise."""
    d = math.dist(c.pos, point)
    if c.kind not in ("cyl", "clip"):
        return d
    ax = _axis(c)
    v = tuple(point[k] - c.pos[k] for k in range(3))
    al = _dot(v, ax)
    ln = _length(c)
    if not (-ln - 1.0 <= al <= ln + 1.0):
        return d
    return math.sqrt(max(0.0, _dot(v, v) - al * al))


_TRUST = [False]        # set by a join with "trust": true while it is posed
TRUST_FINE = 32.0       # LDU^3 at the fine pitch: a trusted pose may bear on its host this far (the checker's own pass
                        # reading zero); 3644 in 30179 reads 8 to 28 over slides -8 to 8, a real pin in a clip
TRUST_PUSH = 2.0        # LDU: a trusted pose must touch its host: pushed this far, the meshes meet (read in 0.5 LDU
                        # steps; the fine pass's 0.5 LDU samples first read the dome 86500 on 87081 at 2)
_PLACE_DIRS = {"up": (0.0, -1.0, 0.0), "down": (0.0, 1.0, 0.0), "+x": (1.0, 0.0, 0.0), "-x": (-1.0, 0.0, 0.0),
         "+z": (0.0, 0.0, 1.0), "-z": (0.0, 0.0, -1.0)}


class _PointConn:
    """the host side of a trusted join named by a place, not a connector: a point and the way it faces."""
    kind = "point"
    gender = None
    secs = ()
    seq = None
    center = False
    slide = False
    caps = None
    group = None

    def __init__(self, pos, out):
        self.pos, self.out = pos, out
        up = (0.0, -1.0, 0.0)           # a connector's own axis is its -y: turn it onto `out`
        d = _dot(up, out)
        if d > 0.9999:
            self.R = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)
        elif d < -0.9999:
            self.R = tuple(axis_rot((1.0, 0.0, 0.0), 180.0))
        else:
            self.R = tuple(axis_rot(_unit(_cross(up, out)), math.degrees(math.acos(max(-1.0, min(1.0, d))))))


class PointRow:
    """a card row for `its: {"at": [x, y, z], "facing": "up"}`, in the host's own frame (LDU, y down)."""

    def __init__(self, at, facing):
        self.n = -1
        self.c = _PointConn(tuple(float(v) for v in at), facing)
        self.role = self.word = "point"
        self.out = facing
        self.side = side_word(facing)
        self.pos = tuple(round(v, 2) for v in self.c.pos)
        self.centre = None

    def words(self):
        return f"point ({', '.join(f'{v:g}' for v in self.pos)}) facing {self.side}"


def point_row(sel):
    """a PointRow from a selector dict, or a JoinError saying what it takes."""
    at = sel.get("at")
    if not (isinstance(at, (list, tuple)) and len(at) == 3 and all(isinstance(v, (int, float)) for v in at)):
        raise JoinError(f"its {sel!r}: a place on the host is {{\"at\": [x, y, z], \"facing\": \"up\"}}, in the "
                        f"host's own LDU (y down)")
    f = sel.get("facing", "up")
    if isinstance(f, str) and f in _PLACE_DIRS:
        out = _PLACE_DIRS[f]
    elif isinstance(f, (list, tuple)) and len(f) == 3:
        out = _unit(tuple(float(v) for v in f))
    else:
        raise JoinError(f"its facing {f!r}: one of {', '.join(_PLACE_DIRS)}, or [x, y, z]")
    return PointRow(at, out)


def trust_reading(host_part, host_pos, host_R, body, P, Rb, t):
    """whether a trusted pose stands: (ok, words, measure). Solid in solid with the host must be zero on the
    true meshes (the checker's pass reads 0 LDU^3, the fine pass under its floor), and the body must touch the host:
    pushed TRUST_PUSH LDU toward it along the joint's axis (or, failing that, along one of the six world axes) the
    meshes meet."""
    from . import solid
    vol = fine = 0.0
    posed = []
    for (bp, bpos, bR) in body:
        wp, wr = tuple(P[k] + _app(Rb, bpos)[k] for k in range(3)), _mul(Rb, bR)
        posed.append((bp, wp, wr))
        vol += solid.overlap(host_part, host_pos, host_R, bp, wp, wr)
        fine += solid.fine_overlap(host_part, host_pos, host_R, bp, wp, wr)
    if vol > 0.0 or fine > TRUST_FINE:
        return False, f"solid in solid with its host, {vol:g} LDU^3 ({fine:g} at the fine pitch)", None
    if fine > 0.0:
        # the meshes meet where the parts bear on each other (a pin in a door frame's clips reads 8 to 28 LDU^3 at
        # the fine pitch, 0 at the checker's): that is the contact, measured
        return True, (f"touches its host where it bears on it ({fine:g} LDU^3 at the fine pitch, none at the "
                      f"checker's solid pass)"), {"push": None, "by": 0.0, "met": round(fine, 2)}
    tried = [(-t[0], -t[1], -t[2])] + [d for d in _PLACE_DIRS.values() if abs(_dot(d, t)) < 0.99]
    for d in tried:
        step = 0.5
        while step <= TRUST_PUSH + 1e-9:
            got = 0.0
            for (bp, wp, wr) in posed:
                q = tuple(wp[k] + step * d[k] for k in range(3))
                got += solid.fine_overlap(host_part, host_pos, host_R, bp, q, wr)
            if got > 0.0:
                return True, (f"touches its host (pushed {step:g} LDU {dir_words(d)}, the meshes meet, "
                              f"{got:g} LDU^3), no solid in solid"), {"push": dir_words(d), "by": step,
                                                                      "met": round(got, 2)}
            step += 0.5
    return False, f"does not touch its host: pushed {TRUST_PUSH:g} LDU any way, the meshes still do not meet", None


def confirmed(host_part, host_pos, host_R, part, pos, R, point, hc=None, mc=None):
    """The conn edges between the two parts at these poses that lie at `point` (the joint): a list of
    (kind, freedom dict). With the named connectors `hc` (host) and `mc` (part), an edge counts only when
    its two ends are of their kinds and genders and lie where they do (conn may keep a twin of the named
    pair, such as a stud read against a round brick's bore instead of its bottom, never a different kind of
    joint at the same spot)."""
    from . import conn
    g = conn.graph(None, parts=[_flat(1, host_part, host_pos, host_R), _flat(2, part, pos, R)])
    out = []
    for (a, b, kind, ca, cb) in g.edges:
        if {a, b} != {0, 1}:
            continue
        near = min(_off_line(ca, point), _off_line(cb, point))
        if near > CONFIRM_TOL:
            continue
        if hc is not None:
            h, m = (ca, cb) if a == 0 else (cb, ca)
            if (h.kind, h.gender, m.kind, m.gender) != (hc.kind, hc.gender, mc.kind, mc.gender):
                continue
        out.append((kind, freedom(ca, cb)))
    return out


def freedom(ca, cb):
    """conn.freedom, with one reading added: an axle hole that is round over part of its depth and cross
    over the rest (4032a's [R 6 4, A 6 4]) reads by its round section, the first of two equal overlaps, so an axle
    in it read free; where any cross section of the hole holds the axle's cross by the minimum insertion, the axle
    turns only in quarter turns. conn.freedom itself is left as its release vectors pin it."""
    from . import conn
    fr = conn.freedom(ca, cb)
    if fr.get("rotate") != "free" or ca.kind != "cyl" or cb.kind != "cyl" or ca.gender == cb.gender:
        return fr
    fem, male = (ca, cb) if ca.gender == "F" else (cb, ca)
    axis = conn._axis(fem.R)
    try:
        fi = conn._project_intervals(fem, fem.pos, axis)
        mi = conn._project_intervals(male, fem.pos, axis)
    except Exception:
        return fr
    for (fv, _fr, flo, fhi) in fi:
        if conn._shape_family(fv) != "A":
            continue
        for (mv, _mr, mlo, mhi) in mi:
            if conn._shape_family(mv) == "A" and min(fhi, mhi) - max(flo, mlo) >= conn._OVERLAP_MIN - conn._EPS_LEN:
                return dict(fr, rotate="step90")
    return fr


def mount(host, host_part, host_row, member_part, member_pos, member_R, member_row, angle, slide=0.0,
          flip=None):
    """Poses for a joined body. `host` is (pos, R) of the host in the world; the member is the body's
    part that carries the joint, at (member_pos, member_R) in the body's own frame. Returns a list of
    candidate mounts (flip, R_body, pos_body, point, axis): R_body and pos_body take the body's frame to
    the world. The member's connector goes on the host's, its outward direction against the host's
    (flip False) or along it (flip True); then the body turns by `angle` about the host connector's
    outward axis and slides `slide` LDU along it. Angle 0 is the turn nearest the host's own."""
    hp, hR = host
    ci, cm = host_row.c, member_row.c
    point = tuple(hp[k] + _app(hR, ci.pos)[k] for k in range(3))
    t = _unit(_app(hR, host_row.out))
    q = tuple(member_pos[k] + _app(member_R, cm.pos)[k] for k in range(3))
    a = _unit(_app(member_R, member_row.out))
    out = []
    flips = (False, True) if flip is None else (flip,)
    for f in flips:
        u = t if f else (-t[0], -t[1], -t[2])
        R0 = align(a, u, hR, upright=_is_ball(ci) and _is_ball(cm))
        Rb = clean_m(_mul(axis_rot(t, angle), R0))
        dq = _app(Rb, q)
        pt = tuple(point[k] + slide * t[k] for k in range(3))
        pos = clean_v(tuple(pt[k] - dq[k] for k in range(3)))
        out.append((f, Rb, pos, pt, t))
    return out


def _span(c, pos, R, t):
    """(lo, hi) of a connector's sections along the world axis t, the part at (pos, R)."""
    from . import conn
    wp = tuple(pos[k] + _app(R, c.pos)[k] for k in range(3))
    a = _unit(_app(R, _axis(c)))
    sign = 1.0 if _dot(a, t) >= 0 else -1.0
    s0 = _dot(wp, t)
    if c.kind == "finger":
        widths = c.seq if c.seq else tuple(x[2] for x in c.secs)
        tot = sum(widths)
        return s0 - tot / 2.0, s0 + tot / 2.0
    if c.kind not in ("cyl", "clip"):
        return s0, s0           # a gen's secs are bounding shapes (4 numbers), not sections along an axis
    secs = [x for x in c.secs if len(x) == 3]
    if not secs:
        return s0, s0
    iv = conn._secs_intervals(secs, c.center)
    lo, hi = min(x[2] for x in iv), max(x[3] for x in iv)
    p1, p2 = s0 + sign * lo, s0 + sign * hi
    return min(p1, p2), max(p1, p2)


def ball_axes(t):
    """the two axes a ball joint leans about, both perpendicular to the joint axis t: `tilt` turns about
    the first, which is level (perpendicular to world up too) unless t is vertical, then world x; `swing`
    about the second, t x first."""
    u1 = _cross(t, (0.0, -1.0, 0.0))
    if _dot(u1, u1) < 1e-9:
        u1 = (1.0, 0.0, 0.0)
    u1 = _unit(u1)
    return u1, _unit(_cross(t, u1))


def _others_thin(body, Rb, P, others):
    """the checker's thin crossing over a free stud (LDU^3) of a posed body against its neighbours."""
    from . import solid
    tot = 0.0
    for (bp, bpos, bR) in body:
        wp, wr = tuple(P[k] + _app(Rb, bpos)[k] for k in range(3)), _mul(Rb, bR)
        try:
            lo, hi = solid.world_box(bp, wp, wr)
        except (ValueError, OSError):
            continue
        for (op_, opos, oR) in others:
            try:
                a, b = solid.world_box(op_, opos, oR)
            except (ValueError, OSError):
                continue
            if all(a[k] < hi[k] and b[k] > lo[k] for k in range(3)):
                tot += solid.stud_crossings(op_, opos, oR, bp, wp, wr)[0]
    return tot


def _open_stud_seat(host_part, host_pose, host_sel, body, member, mine_sel, angle, flip, hrow, mrow, others):
    """the seat of a bar in an open stud, walked out of the mouth from the hole's inner end; None if none."""
    from . import solid
    mpart, mpos, mR = body[member]
    hp, hR = host_pose
    best = None
    for (f, Rb, pos, point, t) in mount(host_pose, host_part, hrow, mpart, mpos, mR, mrow, angle, 0.0, flip):
        mouth = _dot(_app(hR, hrow.out), t)
        if abs(mouth) < 0.5:
            continue
        wpos = tuple(pos[k] + _app(Rb, mpos)[k] for k in range(3))
        flo, fhi = _span(hrow.c, hp, hR, t)
        mlo, mhi = _span(mrow.c, wpos, _mul(Rb, mR), t)
        s0, step = (flo - mlo, 1.0) if mouth > 0 else (fhi - mhi, -1.0)
        for k in range(int(fhi - flo) + 1):
            s = round(s0 + step * k, 3)
            try:
                r = resolve(host_part, host_pose, host_sel, body, member, mine_sel, angle, s, f)
            except JoinError:
                break
            if r["host_overlap"] >= solid.HIT_VOLUME or r["member_overlap"] >= solid.HIT_VOLUME:
                continue
            r["others_overlap"] = _others_overlap(body, r["R"], r["pos"], others)
            if r["others_overlap"] < solid.HIT_VOLUME and _others_thin(body, r["R"], r["pos"], others) < solid.FINE_HIT:
                r["open_stud_seat"] = True
                if best is None or (r["up_y"] > 0.5, abs(s)) < (best["up_y"] > 0.5, abs(best["slide"])):
                    best = r
                break
    return best


def _held_slides(host_part, host_pose, hrow, mpart, mpos, mR, mrow, angle, flip):
    """when a given slide is refused, the slides at which conn does confirm the joint, in words: a hole slid
    past the end of an axle (a wheel at the through axle's slide on a 3705 stub) reads as a range to write instead."""
    try:
        reach = 0.0
        for c in (hrow.c, mrow.c):
            secs = [x for x in c.secs if len(x) > 2]
            reach += sum(float(x[2]) for x in secs) if secs else 0.0
        reach = min(400.0, max(40.0, reach + 20.0))
        out = []
        for (f, Rb, pos, point, t) in mount(host_pose, host_part, hrow, mpart, mpos, mR, mrow, angle, 0.0, flip):
            ok = []
            s = -reach
            while s <= reach + 1e-9:
                P = clean_v(tuple(pos[k] + s * t[k] for k in range(3)))
                wpos = clean_v(tuple(P[k] + _app(Rb, mpos)[k] for k in range(3)))
                pt = tuple(point[k] + s * t[k] for k in range(3))
                if confirmed(host_part, host_pose[0], host_pose[1], mpart, wpos, clean_m(_mul(Rb, mR)), pt, hrow.c,
                             mrow.c):
                    ok.append(round(s, 3))
                s += 2.0
            if ok:
                runs, lo, prev = [], ok[0], ok[0]
                for v in ok[1:] + [None]:
                    if v is None or v - prev > 2.0 + 1e-6:
                        runs.append((lo, prev))
                        lo = v
                    prev = v if v is not None else prev
                out.append((f, runs))
        if not out:
            return "No slide holds it either (tried every 2 LDU along the axis). "
        words = "; ".join(f"flip {str(f).lower()}: " + ", ".join(f"{a:g} to {b:g}" for a, b in runs)
                          for f, runs in out)
        return f"conn confirms it at these slides (every 2 LDU tried, both ways along the axis): {words}. "
    except Exception:       # words only; never stops the refusal
        return ""


def resolve(host_part, host_pose, host_sel, body, member, mine_sel, angle=0.0, slide=None, flip=None, tilt=0.0,
            swing=0.0, others=None):
    """Mount `body` on the host. `body` is [(part, pos, R)] in the body's own frame and `member` the index
    of the body part whose connector `mine_sel` joins the host's connector `host_sel`. Tries both ways
    along the joint axis and, unless `slide` is given, the slides that seat the connectors' sections end
    to end; keeps the poses conn confirms, and of those the one with no solid against the host, the
    deepest seat, the smallest slide. Returns a dict (R, pos: the body frame in the world; point, axis,
    kind, freedom, slide, flip, host_overlap, host_row, mine_row), or raises JoinError naming the
    candidates on both sides."""
    from . import solid
    if isinstance(host_sel, dict):
        if not _TRUST[0]:
            raise JoinError(f"its {host_sel!r}: a place on the host, not a connector, is for a join with "
                            f"\"trust\": true")
        hrow = point_row(host_sel)
    else:
        hrow = select(host_part, host_sel, "its (the host's connector)", host_pose[1])
    mpart, mpos, mR = body[member]
    mrow = select(mpart, mine_sel, "mine (the joined part's connector)", mR)
    if not isinstance(angle, (int, float)) or isinstance(angle, bool) or not math.isfinite(angle):
        raise JoinError(f"angle must be a number of degrees, got {angle!r}")
    tried = []
    tried_trust = []
    found = []
    lean = bool(tilt) or bool(swing)
    grid = set()
    short = []
    hub_rule = _hub_rule(host_part, hrow, mpart, mrow)
    scan = (slide is None and others is not None and not lean and hrow.c.kind == "cyl" and mrow.c.kind == "cyl"
            and bool(hrow.c.slide or mrow.c.slide))
    if lean and not (_is_ball(hrow.c) and _is_ball(mrow.c)):
        raise JoinError(f"tilt and swing are for a ball in a socket; {hrow.words()} to {mrow.words()} is not one "
                        f"(it turns about one axis: use angle)")
    for (f, Rb, pos, point, t) in mount(host_pose, host_part, hrow, mpart, mpos, mR, mrow, angle, 0.0, flip):
        if lean:
            u1, u2 = ball_axes(t)
            Rx = _mul(axis_rot(u2, float(swing)), axis_rot(u1, float(tilt)))
            Rb = clean_m(_mul(Rx, Rb))
            d = _app(Rx, tuple(pos[k] - point[k] for k in range(3)))
            pos = clean_v(tuple(point[k] + d[k] for k in range(3)))
        if slide is None:
            wpos = tuple(pos[k] + _app(Rb, mpos)[k] for k in range(3))
            wR = _mul(Rb, mR)
            hp, hR = host_pose
            flo, fhi = _span(hrow.c, hp, hR, t)
            mlo, mhi = _span(mrow.c, wpos, wR, t)
            slides = [0.0]
            if hrow.c.kind == "cyl" and mrow.c.kind == "cyl":
                for s in (flo - mlo, fhi - mhi, (flo + fhi - mlo - mhi) / 2.0):
                    s = round(s, 6)
                    if all(abs(s - q) > 1e-6 for q in slides):
                        slides.append(s)
                # on a bar, the member's other holes on the same line (a cone's axle hole runs past its
                # antistud) seat end to end with the bar too, so the part can sit at the bar's end
                if hrow.c.gender == "M" and _radius(hrow.c) <= 4.6 and mrow.c.gender == "F":
                    from . import conn as _conn
                    for c2 in _conn.points(mpart):
                        if c2 is mrow.c or c2.kind != "cyl" or c2.gender != "F" or not _inside(c2, mrow.c):
                            continue
                        lo2, hi2 = _span(c2, wpos, wR, t)
                        for s in (flo - lo2, fhi - hi2):
                            s = round(s, 6)
                            if all(abs(s - q) > 1e-6 for q in slides):
                                slides.append(s)
                if scan:
                    # the seat picker's own candidates, after the old few: every SEAT_STEP LDU the sections
                    # overlap (marked, so a clear seat of the old few still stands first), an axle centred on the
                    # bearings it runs through, a wheel's body flush with each end of its axle
                    gs, rule = _seat_candidates(hrow, host_pose, mpart, wpos, wR, mrow, t, flo, fhi, mlo, mhi, others)
                    for s in rule + gs:
                        s = round(s, 6)
                        if all(abs(s - q) > 1e-6 for q in slides):
                            slides.append(s)
                            if s not in [round(x, 6) for x in rule]:
                                grid.add((f, s))
        else:
            slides = [float(slide)]
        for s in slides:
            P = clean_v(tuple(pos[k] + s * t[k] for k in range(3)))
            wpos = clean_v(tuple(P[k] + _app(Rb, mpos)[k] for k in range(3)))
            wR = clean_m(_mul(Rb, mR))
            pt = tuple(point[k] + s * t[k] for k in range(3))
            edges = [] if hrow.c.kind == "point" else confirmed(host_part, host_pose[0], host_pose[1], mpart, wpos,
                                                                  wR, pt, hrow.c, mrow.c)
            trust = None
            if not edges and _TRUST[0]:
                # the designer's word for a joint conn does not read, taken only on measured contact and no
                # solid in solid with the host
                ok, words, meas = trust_reading(host_part, host_pose[0], host_pose[1], body, P, Rb, t)
                trust = {"ok": ok, "words": words, "measure": meas}
                if ok:
                    edges = [("trust", {"rotate": "locked", "slide": None})]
                else:
                    tried_trust.append(f"flip {str(f).lower()} slide {s:g}: {words}")
            tried.append((f, s, bool(edges)))
            if not edges:
                continue
            if hub_rule is not None:
                # a wheel's hub holds its axle along at least the share the sets show
                hlo_, hhi_ = _span(hrow.c, host_pose[0], host_pose[1], t)
                mlo_, mhi_ = _span(mrow.c, wpos, wR, t)
                got_ = min(hhi_, mhi_) - max(hlo_, mlo_)
                hub_len = (mhi_ - mlo_) if hub_rule[0] == "member" else (hhi_ - hlo_)
                need_ = hub_rule[2] * hub_len
                if got_ < need_ - HUB_TOL:
                    # the slide that reaches it: shift the member the way the overlap grows
                    grow = 1.0 if (min(hhi_, mhi_ + 1) - max(hlo_, mlo_ + 1)) > got_ else -1.0
                    short.append((f, s, got_, need_, hub_len, round(s + grow * (need_ - got_), 3)))
                    continue
            ov = 0.0
            thin = 0.0
            mov = None
            skip = (pt,)
            if edges[0][0] == "four":
                skip += tuple(solid.four_studs(host_part, host_pose[0], host_pose[1], pt))
            for bi, (bp, bpos, bR) in enumerate(body):
                wp, wr = tuple(P[k] + _app(Rb, bpos)[k] for k in range(3)), _mul(Rb, bR)
                one = solid.overlap(host_part, host_pose[0], host_pose[1], bp, wp, wr)
                ov += one
                if bi == member:
                    mov = one
                if ov < solid.HIT_VOLUME:
                    # a thin crossing over a free stud, read at the fine pitch
                    thin += solid.stud_crossings(host_part, host_pose[0], host_pose[1], bp, wp, wr, skip=skip)[0]
            if thin >= solid.FINE_HIT and ov < solid.HIT_VOLUME:
                ov = solid.HIT_VOLUME + thin
            hp, hR = host_pose
            flo, fhi = _span(hrow.c, hp, hR, t)
            mlo, mhi = _span(mrow.c, wpos, wR, t)
            seat = max(0.0, min(fhi, mhi) - max(flo, mlo)) / max(1e-6, min(fhi - flo, mhi - mlo) or 1.0)
            up_y = _app(wR, (0.0, -1.0, 0.0))[1]      # the member's own up, in the world (-1: right way up)
            found.append({"trust": trust if edges[0][0] == "trust" else None,
                          "up_y": up_y, "R": Rb, "pos": P, "point": clean_v(pt), "axis": clean_v(t), "kind": edges[0][0],
                          "freedom": edges[0][1], "slide": s, "flip": f, "host_overlap": ov, "host_thin": thin,
                          "host_row": hrow, "mine_row": mrow, "seat": seat, "member_overlap": mov or 0.0})
    if not found:
        q = angle / 90.0
        if abs(q - round(q)) > 1e-6:
            try:
                r = resolve(host_part, host_pose, host_sel, body, member, mine_sel, 90.0 * round(q), slide, flip,
                            tilt, swing)
            except JoinError:
                r = None
            if r is not None:
                raise JoinError(f"the joint ({r['kind']}, {hrow.words()} to {mrow.words()}) holds at quarter turns "
                                f"only (an axle in an axle hole, a square socket): conn confirms it at "
                                f"{90 * round(q):g} degrees, not at {angle:g}; angle must be a multiple of 90")
        if short:
            f_, s_, got_, need_, hub_len, fix = short[0]
            raise JoinError(f"the hub of {hub_rule[1]} holds its axle along {got_:g} LDU of its {hub_len:g}; the sets "
                            f"hold a {hub_rule[1]} along at least {need_:g} ({hub_rule[3]}): slide {fix:g} reaches it")
        if _TRUST[0]:
            raise JoinError(f"trust: no pose of {ldraw.canonical(mpart)} {mrow.words()} on {ldraw.canonical(host_part)} "
                            f"{hrow.words()} at angle {angle:g} stands on the meshes: "
                            + "; ".join(tried_trust[:4]))
        held = _held_slides(host_part, host_pose, hrow, mpart, mpos, mR, mrow, angle, flip) if slide is not None \
            else ""
        raise JoinError(
            f"conn does not confirm {ldraw.canonical(mpart)} connector {mrow.n} ({mrow.words()}) on "
            f"{ldraw.canonical(host_part)} connector {hrow.n} ({hrow.words()}) at angle {angle:g}"
            f" (tried {len(tried)} pose(s): both ways along the axis"
            f"{'' if slide is not None else ' and the seating slides'}). {held}"
            f"Host {ldraw.canonical(host_part)} has: {candidates(host_part)}. "
            f"Joined part {ldraw.canonical(mpart)} has: {candidates(mpart)}")
    # the seat (which way along the axis, how deep) is chosen by the member that carries the joint, as if it were
    # joined alone; the rest of a sub-build running into the host is the build's error to report, not a reason to
    # seat the member somewhere else (a 3830 carrying a wall used to drop a whole brick deeper)
    if others and len(found) > 1:
        # the seat is chosen for clearance from the neighbouring parts too (`others`: [(part, pos, R)] of the
        # placed parts near the joint), not only from the host
        for d in found:
            d["others_overlap"] = _others_overlap(body, d["R"], d["pos"], others)
    if (slide is None and others and found and not lean and hrow.c.kind == "cyl" and hrow.c.gender == "F"
            and mrow.c.kind == "cyl" and mrow.c.gender == "M" and _radius(mrow.c) <= 4.6
            and all(d.get("others_overlap", 0.0) >= solid.HIT_VOLUME or d["host_overlap"] >= solid.HIT_VOLUME
                    for d in found if (d["flip"], d["slide"]) not in grid)):
        # a bar in an open stud (a hollow round brick's top) whose every seat runs into what the stud stands
        # on takes the seated depth: from the seat at the hole's inner end, out toward its mouth a LDU at a time, the
        # first slide clear of the host and its neighbours (the stud of the plate below fills the hole's foot)
        got = _open_stud_seat(host_part, host_pose, host_sel, body, member, mine_sel, angle, flip, hrow, mrow, others)
        if got is not None:
            found.append(got)
    if scan and found:
        _seat_rank(found, grid, body, member, mrow, others, host_part, host_pose, hrow)
    # a part slid onto an upright bar lands the right way up and
    # at the bar's top end, as the sets put a cone on a mast; `"upside_down": true` on the join turns it over
    on_bar = (slide is None and (hrow.word == "bar" or hrow.role == "bar") and mrow.c.gender == "F"
              and mrow.c.kind == "cyl" and abs(found[0]["axis"][1]) > 0.99) if found else False
    # a pair the sets turn further than LDraw's meshes clear (3937/3938) has an allowance within the sets' angles
    allow = _pair_allowance(host_part, mpart, hrow.c.kind, angle)
    if allow:
        for d in found:
            if d["host_overlap"] <= allow:
                d["allowed"] = d["host_overlap"]
                d["allowance"] = allow
                d["host_overlap"] = 0.0
                d["member_overlap"] = 0.0
    # when the seats that hold differ only in which way up the body lands, the one with the body's own up along the
    # world's up (or along its host's) is taken before one with it upside down, and the build says so (a door on its
    # frame's hinge, 60623 on 60596, landed top down at every angle)
    hu = _app(host_pose[1], (0.0, -1.0, 0.0))

    def _way(d):
        bu = _app(d["R"], (0.0, -1.0, 0.0))
        if bu[1] < -0.99 or _dot(bu, hu) > 0.99:
            return 1
        if (bu[1] > 0.99 and _dot(bu, hu) < 0.5) or _dot(bu, hu) < -0.99:
            return -1           # upside down in the world while not near its host's own up (a drum's bottom facet is not)
        return 0
    for d in found:
        d["way"] = _way(d)
    upr = (flip is None and not lean and not on_bar and not _NO_UPRIGHT[0]
           and any(d["way"] == 1 and d["member_overlap"] < solid.HIT_VOLUME and d["host_overlap"] < solid.HIT_VOLUME
                   for d in found)
           and any(d["way"] == -1 for d in found))
    if scan:
        # the grid's slides come after any clear seat of the old candidates (read after the allowances)
        oc = any(_clear_seat(d) and (d["flip"], d["slide"]) not in grid for d in found)
        for d in found:
            d["grid_late"] = oc and (d["flip"], d["slide"]) in grid
            d["clear"] = _clear_seat(d)
    key0 = lambda d: (d["member_overlap"] >= solid.HIT_VOLUME, d["host_overlap"] >= solid.HIT_VOLUME,
                      d.get("others_overlap", 0.0) >= solid.HIT_VOLUME, d.get("grid_late", False),
                      (d["up_y"] > -0.5, round(d["point"][1], 3)) if on_bar else (False, 0.0),
                      -round(d["seat"], 3), d.get("rank_extra", ()), abs(d["slide"]),
                      d["flip"], d["host_overlap"])
    plain = min(found, key=key0)
    found.sort(key=lambda d: key0(d)[:5] + ((upr and d["way"] == -1),) + key0(d)[5:])
    best = found[0]
    if upr and best is not plain and plain["way"] == -1 and best["way"] == 1:
        best["upright_default"] = {"flip": plain["flip"], "pose": pose_words(plain["R"])}
    if slide is None and flip is None and not lean and best.get("others_overlap", 0.0) < solid.HIT_VOLUME \
            and any(d.get("others_overlap", 0.0) >= solid.HIT_VOLUME for d in found):
        pass        # the seat that clears the neighbours stands
    elif slide is None and flip is None and not lean:
        # a hinge that turns one way only (3830/3831, 2429/2430) must not be re-seated a brick deeper or upside
        # down when asked to turn the wrong way: the deepest seat stands if its member clears the host at some
        # quarter turn, and the build then says the angle runs into the host and which angles clear
        deep = sorted(found, key=lambda d: ((upr and d["way"] == -1), -round(d["seat"], 3), abs(d["slide"]),
                                            d["flip"]))[0]
        if deep is not best and deep["member_overlap"] >= solid.HIT_VOLUME:
            for a in (0.0, 90.0, 180.0, 270.0):
                try:
                    r2 = resolve(host_part, host_pose, host_sel, [body[member]], 0, mine_sel, a, deep["slide"],
                                 deep["flip"])
                except JoinError:
                    continue
                if r2["host_overlap"] < solid.HIT_VOLUME:
                    best = deep
                    break
    if scan and found:
        best["open"] = _open_slides(found)
        if (best["member_overlap"] >= solid.HIT_VOLUME or best["host_overlap"] >= solid.HIT_VOLUME
                or best.get("others_overlap", 0.0) >= solid.HIT_VOLUME) and not best.get("allowed"):
            hub = (f"; {len(short)} seats left out, their hub on the axle under the {short[0][3]:g} LDU the sets "
                   f"hold a {hub_rule[1]} by" if short else "")
            raise JoinError(f"no seat along the axis clears: {_blocked_words(found, body, others, host_part, host_pose)}"
                            f"{hub} (every {SEAT_STEP:g} LDU tried, both ways along the axis; give a slide to take one "
                            f"of them anyway)")
    fr = best["freedom"] or {}
    if fr.get("rotate") == "step90":
        q = angle / 90.0
        if abs(q - round(q)) > 1e-6:
            raise JoinError(f"the joint ({best['kind']}, {hrow.words()} to {mrow.words()}) turns only in "
                            f"quarter turns (an axle), so angle must be a multiple of 90, got {angle:g}")
    return best


SEAT_STEP = 2.0      # LDU between the slides the seat picker reads

# how much of a wheel rim's hub (its axle hole's length) an axle covers: data a user builds with the mining tools,
# skridtvis/data/hub-sets.json (CC BY-SA 4.0), read by skridtvis/mined.py; absent, there is no hub rule. (share, placements, sets)
HUB_SETS = mined.hub_sets()
HUB_SHARE, _HUB_EVIDENCE = mined.hub_default()
HUB_TOL = 0.5        # LDU


def _hub_rule(host_part, hrow, mpart, mrow):
    """("member" or "host", the rim, the share, the evidence in words) when one side is a wheel's axle hole
    and the other an axle, else None."""
    for side, part, row, other in (("member", mpart, mrow, hrow), ("host", host_part, hrow, mrow)):
        if row.role == "axlehole" and other.role == "axle" and _wheel(part):
            c = ldraw.canonical(part)
            if c in HUB_SETS:
                sh, n, k = HUB_SETS[c]
                return side, c, sh, (f"{'all' if sh >= 1 else 'half'} of its hub, {n} placements in {k} sets")
            if HUB_SHARE is None:       # no hub table: no hub rule
                return None
            return side, c, HUB_SHARE, _HUB_EVIDENCE
    return None


def _coaxial(others, point, t, gender):
    """the sections of the neighbours' cylinders of `gender` on the joint's own line: [(lo, hi)] along t."""
    from . import conn
    out = []
    for (op_, opos, oR) in others or ():
        try:
            rs = rows(op_)
        except Exception:
            continue
        for r in rs:
            c = r.c
            if c.kind != "cyl" or c.gender != gender:
                continue
            a = _unit(_app(oR, _axis(c)))
            if abs(abs(_dot(a, t)) - 1.0) > 1e-3:
                continue
            wp = tuple(opos[k] + _app(oR, c.pos)[k] for k in range(3))
            d = tuple(wp[k] - point[k] for k in range(3))
            al = _dot(d, t)
            if _dot(d, d) - al * al > 0.25:
                continue
            out.append(_span(c, opos, oR, t))
    return out


def _wheel(part):
    """a part that carries a tyre (a wheel rim): its seat on an axle stands flush with the axle's end."""
    try:
        return any(r.c.kind == "gen" and r.c.group == "tyre" and r.c.gender == "M" for r in rows(part))
    except Exception:
        return False


def _along_box(part, pos, R, t):
    from . import solid
    lo, hi = solid.world_box(part, pos, R)
    ends = [sum((hi[k] if (t[k] >= 0) == up else lo[k]) * t[k] for k in range(3)) for up in (False, True)]
    return min(ends), max(ends)


def _seat_candidates(hrow, host_pose, mpart, wpos, wR, mrow, t, flo, fhi, mlo, mhi, others):
    """([the grid's slides], [the rules' slides])."""
    out, rule = [], []
    a, b = flo - mhi + _OVERLAP_SEAT, fhi - mlo - _OVERLAP_SEAT
    k = math.ceil(a / SEAT_STEP)
    while k * SEAT_STEP <= b + 1e-9:
        out.append(k * SEAT_STEP)
        k += 1
    point = tuple(wpos[k_] + _app(wR, mrow.c.pos)[k_] for k_ in range(3))
    if mrow.role == "axle":
        # an axle through bearings: centred on the host's hole and every hole on its line it can reach at once
        spans = [(flo, fhi)] + [sp for sp in _coaxial(others, point, t, "F")
                                if max(sp[1], fhi) - min(sp[0], flo) <= mhi - mlo + 1e-6]
        lo_u, hi_u = min(x[0] for x in spans), max(x[1] for x in spans)
        rule.append((lo_u + hi_u) / 2.0 - (mlo + mhi) / 2.0)
    elif _wheel(mpart):
        try:
            blo, bhi = _along_box(mpart, wpos, wR, t)
        except (ValueError, OSError):
            return out, rule
        rule += [fhi - bhi, flo - blo]
    return out, rule


_OVERLAP_SEAT = 1.0


def _seat_rank(found, grid, body, member, mrow, others, host_part, host_pose, hrow):
    """the seat picker's order past depth: an axle by the length of bearing it runs through (most first),
    then how far it stands from their middle; a wheel by how far its body stands from its axle's nearer end. The
    grid's own slides come after a clear seat of the old candidates."""
    from . import solid
    # this package carries no gear table: no part is read as toothed, so no seat gets the gears' finer reading
    toothed = lambda p_: False
    if toothed(body[member][0]) and others:
        # a gear beside another gear in its plane is the `mesh` op's to set in phase, not a seat that does not clear
        others = [o for o in others if not toothed(o[0])]
        for d in found:
            d["others_overlap"] = _others_overlap(body, d["R"], d["pos"], others)
    for d in found:
        if d.get("others_overlap") is None:
            d["others_overlap"] = _others_overlap(body, d["R"], d["pos"], others) if others else 0.0
    # where a gear is in it (the body or a neighbour), a seat clear at the collision bar is read at the fine
    # pitch too, the last check's own reading of teeth: a liftarm beside a 24 tooth gear took slide 6, clear by the
    # bar, and crossed the teeth by 137 LDU^3 at 0.5 LDU (SHALLOW_CROSSING)
    body_toothed = any(toothed(bp) for bp, _p, _r in body)
    fine_to = others if body_toothed else [o for o in others if toothed(o[0])]
    if fine_to:
        for d in found:
            if d["others_overlap"] >= solid.HIT_VOLUME or d["member_overlap"] >= solid.HIT_VOLUME:
                continue
            f = _others_fine(body, d["R"], d["pos"], fine_to)
            if f >= solid.FINE_HIT:
                d["fine_hit"] = f
                d["others_overlap"] = max(d["others_overlap"], solid.HIT_VOLUME)
    clear = lambda d: (d["member_overlap"] < solid.HIT_VOLUME and d["host_overlap"] < solid.HIT_VOLUME
                       and d["others_overlap"] < solid.HIT_VOLUME)
    old_clear = any(clear(d) and (d["flip"], d["slide"]) not in grid for d in found)
    mpart = body[member][0]
    wheel = mrow.c.gender == "F" and _wheel(mpart)
    for d in found:
        d["grid_late"] = old_clear and (d["flip"], d["slide"]) in grid
        t = tuple(d["axis"])
        mp, mR = body[member][1], body[member][2]
        wpos = tuple(d["pos"][k] + _app(d["R"], mp)[k] for k in range(3))
        wR = _mul(d["R"], mR)
        mlo, mhi = _span(mrow.c, wpos, wR, t)
        flo, fhi = _span(hrow.c, host_pose[0], host_pose[1], t)
        if mrow.role == "axle":
            spans = [(flo, fhi)] + _coaxial(others, tuple(d["point"]), t, "F")
            got = [(max(lo, mlo), min(hi, mhi)) for lo, hi in spans if min(hi, mhi) - max(lo, mlo) >= _OVERLAP_SEAT]
            bear = sum(hi - lo for lo, hi in got)
            mid = (min(x[0] for x in got) + max(x[1] for x in got)) / 2.0 if got else (mlo + mhi) / 2.0
            # centred only between two holes or more: in one hole the middle is no reason to move it (the mined
            # 2 long axles in a brick's hole went to its middle, 10 LDU short for the joiner the sets put on them)
            d["rank_extra"] = (len(got) < 2, -round(bear, 1),
                               round(abs((mlo + mhi) / 2.0 - mid), 1) if len(got) >= 2 else 0.0)
        elif wheel:
            try:
                blo, bhi = _along_box(mpart, wpos, wR, t)
                # then face out: the hole's mouth toward the axle's middle, as the sets put a rim (56145's
                # axle "lands toward -z", its mouth's side, in 24 sets)
                mouth = _dot(_app(wR, outward(mrow.c)), t)
                inward = ((flo + fhi) / 2.0 - (blo + bhi) / 2.0) * mouth < 0
                d["rank_extra"] = (round(min(abs(bhi - fhi), abs(blo - flo)), 1), inward)
            except (ValueError, OSError):
                d["rank_extra"] = (0.0, False)
        else:
            d["rank_extra"] = ()
        d["clear"] = clear(d)


def _clear_seat(d):
    from . import solid
    return (d["member_overlap"] < solid.HIT_VOLUME and d["host_overlap"] < solid.HIT_VOLUME
            and d.get("others_overlap", 0.0) < solid.HIT_VOLUME)


def _open_slides(found):
    """per flip, the runs of slides read that clear the host and the neighbours: {flip: [(lo, hi)]}."""
    out = {}
    for f in sorted({d["flip"] for d in found}, key=str):
        ss = sorted({round(d["slide"], 3) for d in found if d["flip"] == f and d.get("clear")})
        runs = []
        for s_ in ss:
            if runs and s_ - runs[-1][1] <= SEAT_STEP + 1e-6:
                runs[-1][1] = s_
            else:
                runs.append([s_, s_])
        out[f] = [tuple(r) for r in runs]
    return out


def open_words(op_):
    """the open slides in words: "flip false: -20 to 40; flip true: none"."""
    return "; ".join(f"flip {str(f).lower()}: " + (", ".join(f"{a:g}" if a == b else f"{a:g} to {b:g}" for a, b in r)
                                                    or "none") for f, r in op_.items())


def _blocked_words(found, body, others, host_part, host_pose):
    from . import solid
    by = {}
    for d in found:
        if d["host_overlap"] >= solid.HIT_VOLUME or d["member_overlap"] >= solid.HIT_VOLUME:
            by.setdefault(f"the host {ldraw.canonical(host_part)}", []).append(d["slide"])
            continue
        for (op_, opos, oR) in others or ():
            v = _others_overlap(body, d["R"], d["pos"], [(op_, opos, oR)])
            if v >= solid.HIT_VOLUME:
                by.setdefault(f"{ldraw.canonical(op_)} at ({opos[0]:g}, {opos[1]:g}, {opos[2]:g})", []).append(
                    d["slide"])
                break
    parts = [f"{who} at slides {min(ss):g} to {max(ss):g}" for who, ss in sorted(by.items(), key=lambda x: min(x[1]))]
    return "open slides: " + open_words(_open_slides(found)) + "; blocked by " + "; ".join(parts[:6])


_ALLOW = []
_NO_UPRIGHT = [False]     # set by a design while it compiles a join that a span or aim turns (the solve picks)


def _pair_allowance(host_part, member_part, kind, angle):
    """the solid-in-solid volume (LDU^3, coarse) the sets allow between these two parts on this kind of joint at
    this angle (conn_overrides/pair-allowance.json), or 0."""
    if not _ALLOW:
        import json, os
        path = os.path.join(os.path.dirname(__file__), "conn_overrides", "pair-allowance.json")
        try:
            with open(path) as f:
                _ALLOW.extend(json.load(f).get("pairs", []))
        except (OSError, ValueError):
            _ALLOW.append({})
    h, m = ldraw.canonical(host_part), ldraw.canonical(member_part)
    a = (float(angle) + 180.0) % 360.0 - 180.0
    for e in _ALLOW:
        if not e or e.get("joint") != kind or "angles" not in e:   # a tyre seat's allowance: seat_allowance
            continue
        if {h, m} == {e["host"], e["member"]} and e["angles"][0] - 1e-6 <= a <= e["angles"][1] + 1e-6:
            return float(e["volume"])
    return 0.0


def seat_allowance(part_a, pos_a, R_a, part_b, pos_b, R_b):
    """the solid-in-solid volume (LDU^3, coarse) allowed between two parts at these poses because they sit on a
    tyre seat (rules.md 1.10) or a wheel mount (1.11), or 0. An entry in conn_overrides/pair-allowance.json with
    joint `gen` and group `tyreseat` (or `wheelmount`) names the rim and the tyre (or the carrier); it applies only while the two are joined by their tyre seat rows at
    these very poses, never to the two parts anywhere else and never to any other pair."""
    _pair_allowance(part_a, part_b, "none", 0.0)          # loads the table
    a, b = ldraw.canonical(part_a), ldraw.canonical(part_b)
    by_group = {}
    for e in _ALLOW:
        if e and e.get("joint") == "gen" and {a, b} == {e["host"], e["member"]}:
            grp = e.get("group") or "tyreseat"
            by_group[grp] = max(by_group.get(grp, 0.0), float(e["volume"]))
    if not by_group:
        return 0.0
    from . import conn, mesh
    g = conn.graph(None, parts=[mesh.flat_part(0, part_a, pos_a, R_a), mesh.flat_part(1, part_b, pos_b, R_b)],
                   tol=0.5)
    # each entry holds only while the pair is joined by rows of its own group (a tyre seat, or a wheel mount,
    # rules.md 1.11)
    best = 0.0
    for grp, vol in by_group.items():
        if any(e[3].group == grp and e[4].group == grp for e in g.edges):
            best = max(best, vol)
    return best


def _others_fine(body, Rb, P, others):
    """the fine pitch's overlap (LDU^3) of a posed body against the neighbours whose boxes it meets."""
    from . import solid
    tot = 0.0
    for (bp, bpos, bR) in body:
        wp, wr = tuple(P[k] + _app(Rb, bpos)[k] for k in range(3)), _mul(Rb, bR)
        try:
            lo, hi = solid.world_box(bp, wp, wr)
        except (ValueError, OSError):
            continue
        for (op_, opos, oR) in others:
            try:
                a, b = solid.world_box(op_, opos, oR)
            except (ValueError, OSError):
                continue
            if all(a[k] < hi[k] and b[k] > lo[k] for k in range(3)):
                tot += solid.fine_overlap(bp, wp, wr, op_, opos, oR)
                if tot >= solid.FINE_HIT:
                    return tot
    return tot


def _others_overlap(body, Rb, P, others):
    """solid in solid (LDU^3) of a posed body against the neighbouring parts [(part, pos, R)]."""
    from . import solid
    tot = 0.0
    for (bp, bpos, bR) in body:
        wp, wr = tuple(P[k] + _app(Rb, bpos)[k] for k in range(3)), _mul(Rb, bR)
        try:
            lo, hi = solid.world_box(bp, wp, wr)
        except (ValueError, OSError):
            continue
        for (op_, opos, oR) in others:
            try:
                a, b = solid.world_box(op_, opos, oR)
            except (ValueError, OSError):
                continue
            if all(a[k] < hi[k] and b[k] > lo[k] for k in range(3)):
                tot += solid.overlap(bp, wp, wr, op_, opos, oR, stop=4)
                if tot >= solid.HIT_VOLUME:
                    return tot
    return tot


# ------------------------------------------------------------------------------------- fit

def _may_mate(a, b):
    """A cheap first look, before conn is asked: can these two kinds of connector meet at all."""
    ka, kb = a.c.kind, b.c.kind
    if ka == "cyl" and kb == "cyl":
        return a.c.gender != b.c.gender and a.role != "tube" and b.role != "tube"
    if {ka, kb} == {"clip", "cyl"}:
        cyl = a.c if ka == "cyl" else b.c
        return cyl.gender == "M"
    if ka == kb and ka in ("finger", "gen"):
        return True
    if ka == kb == "sph":
        return a.c.gender != b.c.gender
    return False


def sel_words(rs, r):
    """The full words selector of a row, `role side #k`, always unambiguous."""
    return f"{r.role} {r.side} #{_ordinal(rs, r)}"


def _runs(ok, step=15):
    if not ok:
        return ""
    runs, start, prev = [], ok[0], ok[0]
    for a in ok[1:] + [None]:
        if a is not None and a == prev + step:
            prev = a
            continue
        runs.append(f"{start}" if start == prev else f"{start} to {prev}")
        if a is not None:
            start = prev = a
    return ", ".join(runs)


def fit(host, guest, host_R=I3, step=15, its=None, mine=None, show_blocked=False):
    """Every connector pair of `host` (placed at the origin, turned by host_R) and `guest` (a single part)
    that conn confirms and the shapes clear, with the angles that clear in `step` degree steps. Returns a
    list of dicts: its (row), mine (row), kind, rotate, clear (angles), blocked (bool), seat."""
    from . import solid
    hrs, grs = rows(host), rows(guest)
    hsel = [select(host, its, "its", host_R)] if its is not None else hrs
    gsel = [select(guest, mine, "mine")] if mine is not None else grs
    out = []
    body = [(ldraw.canonical(guest), (0.0, 0.0, 0.0), I3)]
    for hr in hsel:
        for gr in gsel:
            if not _may_mate(hr, gr):
                continue
            first = None
            for a0 in (0, 90):
                try:
                    first = resolve(host, ((0.0, 0.0, 0.0), host_R), hr.n, body, 0, gr.n, a0)
                    break
                except JoinError:
                    continue
            if first is None:
                continue
            fr = first["freedom"] or {}
            rot = fr.get("rotate")
            angles = range(0, 360, 90 if rot == "step90" else step)
            clear = []
            for a in angles:
                try:
                    # the seat found first (way along the axis, slide) holds at every angle of a turning joint
                    r = resolve(host, ((0.0, 0.0, 0.0), host_R), hr.n, body, 0, gr.n, a, first["slide"],
                                first["flip"])
                except JoinError:
                    try:
                        r = resolve(host, ((0.0, 0.0, 0.0), host_R), hr.n, body, 0, gr.n, a)
                    except JoinError:
                        continue
                if r["host_overlap"] < solid.HIT_VOLUME:
                    clear.append(a)
            if not clear and not show_blocked:
                continue
            out.append({"its": hr, "mine": gr, "its_words": sel_words(hrs, hr), "mine_words": sel_words(grs, gr),
                        "kind": first["kind"], "rotate": rot, "clear": clear, "blocked": not clear,
                        "step": 90 if rot == "step90" else step})
    return out


def fit_lines(host, guest, host_R=I3, step=15, its=None, mine=None, show_blocked=False):
    """The lines of `python3 -m skridtvis fit HOST GUEST`."""
    host, guest = ldraw.canonical(host), ldraw.canonical(guest)
    got = fit(host, guest, host_R, step, its, mine, show_blocked)
    lines = [f"fit {guest} ({ldraw.title(guest)}) on {host} ({ldraw.title(host)})",
             f"  {sum(1 for g in got if not g['blocked'])} connector pair(s) conn confirms and the shapes clear"
             f" (angles in {step} degree steps; an axle in quarter turns)"]
    for g in got:
        turn = {"free": "turns freely", "step90": "quarter turns", "locked": "locked"}.get(g["rotate"], g["rotate"] or "?")
        if g["its"].c.kind == "finger":
            turn = "a hinge, turns on its pin"
        elif g["its"].c.kind == "sph":
            turn = "a ball, turns every way (angle, tilt, swing)"
        a0 = g["clear"][0] if g["clear"] else 0
        clear = _runs(g["clear"], g["step"]) or "no angle clears the host"
        lines.append(f"  its {g['its'].n:>2} {g['its_words']:<20} mine {g['mine'].n:>2} {g['mine_words']:<20}"
                     f" {g['kind']}, {turn}; clears: {clear}")
        lines.append(f'      "its": "{g["its_words"]}", "mine": "{g["mine_words"]}", "angle": {a0}')
    if not got:
        lines.append("  none. Host connectors: " + candidates(host) + ". Guest connectors: " + candidates(guest))
    return lines


# ------------------------------------------------------------------------------------- aim

def _signed_angle(u, v, t):
    """The angle in degrees turning u onto v about the unit axis t (both taken perpendicular to t)."""
    pu = tuple(u[k] - _dot(u, t) * t[k] for k in range(3))
    pv = tuple(v[k] - _dot(v, t) * t[k] for k in range(3))
    if _dot(pu, pu) < 1e-12 or _dot(pv, pv) < 1e-12:
        return 0.0
    return math.degrees(math.atan2(_dot(_cross(pu, pv), t), _dot(pu, pv)))


# ------------------------------------------------------------------------------------- facing a world side

_OWN_SIDES = {"top": (0.0, -1.0, 0.0), "up": (0.0, -1.0, 0.0), "bottom": (0.0, 1.0, 0.0), "down": (0.0, 1.0, 0.0),
              "+x": (1.0, 0.0, 0.0), "-x": (-1.0, 0.0, 0.0), "+z": (0.0, 0.0, 1.0), "-z": (0.0, 0.0, -1.0),
              "front": (0.0, 0.0, -1.0), "back": (0.0, 0.0, 1.0)}
_WORLD_SIDES = {"up": (0.0, -1.0, 0.0), "top": (0.0, -1.0, 0.0), "down": (0.0, 1.0, 0.0), "bottom": (0.0, 1.0, 0.0),
                "+x": (1.0, 0.0, 0.0), "-x": (-1.0, 0.0, 0.0), "+z": (0.0, 0.0, 1.0), "-z": (0.0, 0.0, -1.0)}


def row_faces(r):
    """the way a connector faces out of its part, in the part's frame: a clip's jaw (from the part's middle out
    to the clip, across the bar's line), a hinge's knuckle likewise, a stud's point, a socket's mouth."""
    if r.c.kind in ("clip", "finger") and r.centre is not None:
        a0 = _axis(r.c)
        d = tuple(r.c.pos[k] - r.centre[k] for k in range(3))
        d = tuple(d[k] - _dot(d, a0) * a0[k] for k in range(3))
        if _dot(d, d) > 1e-6:
            return _unit(d)
    return _unit(r.out)


def parse_face(part, face, what="face"):
    """`face` is 'WHAT [toward] SIDE': SIDE a world side (up, down, +x, -x, +z, -z); WHAT the part's own side
    (top, bottom, front, back, +x, -x, +z, -z) or a connector of the part in card words ('clip', 'stud top #1'),
    which faces the way its jaw opens or its stud points. Returns (direction in the part's frame, its words, the world
    direction)."""
    if not isinstance(face, str) or not face.strip():
        raise JoinError(f"{what} must be words: 'WHAT toward SIDE', such as \"clip toward +z\" or \"front toward -x\"")
    toks = [t for t in face.lower().replace(",", " ").split() if t not in ("toward", "towards", "to", "faces", "facing")]
    if len(toks) < 2 or toks[-1] not in _WORLD_SIDES:
        raise JoinError(f"{what} {face!r}: the last word is the world side it faces ({', '.join(sorted(set(_WORLD_SIDES) - {'top', 'bottom'}))}), "
                        f"and the words before it name the part's own side or one of its connectors, such as "
                        f"\"clip toward +z\" or \"front toward -x\"")
    want = _WORLD_SIDES[toks[-1]]
    rest = toks[:-1]
    if len(rest) == 1 and rest[0] in _OWN_SIDES:
        return _OWN_SIDES[rest[0]], f"its {rest[0]}", want
    r = select(part, " ".join(rest), what)
    return row_faces(r), f"its {r.words()} (connector {r.n})", want


def face_angles(host_part, host_pose, host_sel, body, member, mine_sel, face, flip=None):
    """the join angle, for each way along the joint axis, that turns the member's named side or connector toward
    a world side. A world direction rather than one counted from the host's own turn, so two mirrored hosts take the
    same words. Returns [(flip, angle)]; raises JoinError when the named side lies along the joint's axis (turning
    cannot point it) or the world side does."""
    if isinstance(host_sel, dict):
        if not _TRUST[0]:
            raise JoinError(f"its {host_sel!r}: a place on the host, not a connector, is for a join with "
                            f"\"trust\": true")
        hrow = point_row(host_sel)
    else:
        hrow = select(host_part, host_sel, "its (the host's connector)", host_pose[1])
    mpart, mpos, mR = body[member]
    mrow = select(mpart, mine_sel, "mine (the joined part's connector)", mR)
    local, words, want = parse_face(mpart, face)
    local = _app(mR, local)
    out = []
    for (f, Rb, _pos, _pt, t) in mount(host_pose, host_part, hrow, mpart, mpos, mR, mrow, 0.0, 0.0, flip):
        v = _app(Rb, local)
        if abs(_dot(v, t)) > 0.985:
            raise JoinError(f"face {face!r}: {words} lies along the joint's axis ({line_words(t)}), so turning the "
                            f"joint cannot point it; name a side across the axis")
        if abs(_dot(want, t)) > 0.985:
            raise JoinError(f"face {face!r}: the world side lies along the joint's axis ({line_words(t)}), so no turn "
                            f"points anything toward it; name a side across the axis")
        a = _signed_angle(v, want, t) % 360.0
        if abs(a - round(a)) < 0.01:
            a = float(round(a)) % 360.0
        out.append((f, round(a, 3)))
    return out


def aim(host_part, host_pose, host_sel, body, member, mine_sel, aim_member, aim_local, target, slide=None,
        flip=None):
    """Solve the join's angle so the body's point `aim_local` (in the body frame; a connector of body part
    `aim_member`) comes nearest to the world point `target`. Both ways along the joint are tried; the pose
    that clears the host and lands nearest wins. Returns (resolve result, angle, gap across the joint axis,
    offset along it), in LDU: the turn closes only the gap across; the offset along is the two connectors'
    own places on their lines (a pin's middle against a hole's end), which conn judges with their lengths."""
    from . import solid
    best = None
    errs = []
    flips = (False, True) if flip is None else (flip,)
    for f in flips:
        r0 = None
        for a0 in (0.0, 90.0, 180.0, 270.0):
            try:
                r0 = resolve(host_part, host_pose, host_sel, body, member, mine_sel, a0, slide, f)
                break
            except JoinError as e:
                errs.append(str(e))
        if r0 is None:
            continue
        c, t = r0["point"], r0["axis"]
        A0 = tuple(r0["pos"][k] + _app(r0["R"], aim_local)[k] for k in range(3))
        u = tuple(A0[k] - c[k] for k in range(3))
        v = tuple(target[k] - c[k] for k in range(3))
        ang = round((a0 + _signed_angle(u, v, t)) % 360.0, 3)
        try:
            r = resolve(host_part, host_pose, host_sel, body, member, mine_sel, ang, slide, f)
        except JoinError as e:
            errs.append(str(e))
            continue
        A = tuple(r["pos"][k] + _app(r["R"], aim_local)[k] for k in range(3))
        d = tuple(A[k] - target[k] for k in range(3))
        along = _dot(d, r["axis"])
        across = math.sqrt(max(0.0, _dot(d, d) - along * along))
        key = (r["host_overlap"] >= solid.HIT_VOLUME, round(across, 3), round(abs(along), 3), r["flip"])
        if best is None or key < best[0]:
            best = (key, r, ang, across, along)
    if best is None:
        raise JoinError(errs[0] if errs else "aim: no pose of the join confirms")
    return best[1], best[2], best[3], best[4]
