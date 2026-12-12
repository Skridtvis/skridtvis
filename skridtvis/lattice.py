# SPDX-License-Identifier: Apache-2.0
"""Lattice placement of LDraw parts.

The model lives on a grid: x and z in studs, y in plates, y = 0 the bottom of the
base. A Placed part knows its footprint, its vertical span, its top studs and its
bottom anti-studs as lattice cells, all derived from ldraw.lattice_info(), never typed.
"""
import math
from dataclasses import dataclass, field

from . import ldraw

# rotation r = r * 90 degrees about Y, as an LDraw matrix
ROT = {0: (1, 0, 0, 0, 1, 0, 0, 0, 1), 1: (0, 0, 1, 0, 1, 0, -1, 0, 0),
       2: (-1, 0, 0, 0, 1, 0, 0, 0, -1), 3: (0, 0, -1, 0, 1, 0, 1, 0, 0)}


def _rot(r, x, z):
    m = ROT[r]
    return m[0] * x + m[2] * z, m[6] * x + m[8] * z


@dataclass
class Placed:
    part: str
    color: str
    x: int
    z: int
    y: int
    rot: int = 0
    kind: str = "lattice"          # lattice | attached
    host: int = -1                 # for attached parts: index of the host
    offset: tuple = (0, 0, 0)      # for attached parts: LDU offset in host frame (any finite number)
    group: str = ""                # sub-build name
    # derived
    w: int = 0
    d: int = 0
    h: int = 0                     # plate levels the part reaches (its body's whole height)
    ldu: tuple = (0, 0, 0)
    studs: set = field(default_factory=set)      # (x, z) of the grid studs at the part's highest stud level
    offgrid: int = 0               # top studs that sit between lattice cells (never joints)
    claim: object = None           # frozenset of (i, j, k) cells the body fills; None = the whole box
    stud_cells: object = None      # set of (x, z, level) of every grid stud; None = studs at y + h
    align: str = ""                # how the outline was aligned: raw | snapped | outline
    span: float = 0.0              # the body's height in plates; h is its ceiling when not whole
    whole: bool = True             # False when span is not within 0.1 plate of a whole number
    # Sideways building: a part of kind "side" lives in a panel's own lattice. Its x, z, y, rot, w, d, h,
    # claim and studs are that panel lattice's; its `ldu` is the world position and `matrix` the world turn.
    id: str = ""                   # a name a panel can hang on (a part op's `id`)
    panel: str = ""                # side parts: the panel they belong to
    matrix: tuple = ()             # side parts: the world turn, 9 numbers (an LDraw matrix)
    panel_info: object = None      # side parts: the panel's record, one dict shared by its parts
    # a joined part is a side part (kind "side", world `ldu` and `matrix`) with no panel; `joint`
    # is its join's record, one dict shared by every part of a joined body
    joint: object = None

    def local_cells(self):
        """The cells the body fills in its own lattice: the world lattice for a lattice part, the panel's
        lattice for a side part."""
        if self.claim is not None:
            return {(self.x + i, self.z + j, self.y + k) for (i, j, k) in self.claim}
        return {(self.x + i, self.z + j, self.y + k)
                for i in range(self.w) for j in range(self.d) for k in range(self.h)}

    def cells(self):
        if self.kind == "side":
            return set()           # a side part fills no cell of the world lattice
        if self.claim is not None:
            return {(self.x + i, self.z + j, self.y + k) for (i, j, k) in self.claim}
        return {(self.x + i, self.z + j, self.y + k)
                for i in range(self.w) for j in range(self.d) for k in range(self.h)}

    def box_cells(self):
        """Every cell of the part's w x d x h box, claimed or not: what a part carves out of
        pending voxel fill (a window frame removes the wall behind its opening, as before S2)."""
        return {(self.x + i, self.z + j, self.y + k)
                for i in range(self.w) for j in range(self.d) for k in range(self.h)}

    def footprint(self):
        """The (x, z) cells of the part's bottom level: where its anti-studs are."""
        if self.claim is not None:
            return {(self.x + i, self.z + j) for (i, j, k) in self.claim if k == 0}
        return {(self.x + i, self.z + j) for i in range(self.w) for j in range(self.d)}

    def joints(self):
        """(x, z, level) of every stud that can join a part standing on it, the top
        level's first and in `studs`' own order, so a part with studs only at its top gives
        the edges in the order the checker always gave them."""
        if self.stud_cells is None:
            return [(sx, sz, self.y + self.h) for (sx, sz) in self.studs]
        top = max((c[2] for c in self.stud_cells), default=0)
        return [(sx, sz, top) for (sx, sz) in self.studs] + sorted(c for c in self.stud_cells if c[2] != top)


def _record(part, rot):
    """(lattice_info record, its record for this turn). Raises ValueError for a part that
    is not a plate tall."""
    rec = ldraw.lattice_info(part)
    if not rec["levels"]:
        raise ValueError(f"{rec['why']}, not a whole number of plates")
    rr = rec["rot"][str(rot)]
    if rr["off"]:
        rr = _studs_from_conn(part, rec, rr, rot)
    if rr["off"]:
        rr = _regrid(part, rec, rr, rot)
    return rec, rr


_regrid_cache = {}


def _regrid(part, rec, rr, rot):
    """a part whose body outline is off the grid (a clip ring, a handle, a hinge knuckle sticking out past the
    studs) is placed by its own studs and antistuds instead: the outline is moved onto the grid line the studs'
    cell centres give, the part's bottom is its antistuds' plane (a clip ring hanging below it no longer lifts it),
    and it claims the cells its true solid fills. Only when every stud and antistud lands on one grid; otherwise the
    record is left as it was."""
    key = (part, rot)
    if key in _regrid_cache:
        return _regrid_cache[key]
    out = rr
    try:
        from . import joint, solid
        rs = joint.rows(part)
        m = ROT[rot]
        studs = [r for r in rs if r.role == "stud" and r.side == "top"]
        anti = [r for r in rs if r.role == "antistud" and r.side == "bottom"]
        pts = [(m[0] * r.c.pos[0] + m[2] * r.c.pos[2], m[6] * r.c.pos[0] + m[8] * r.c.pos[2]) for r in studs + anti]
        if pts:
            px, pz = (pts[0][0] - 10.0) % 20.0, (pts[0][1] - 10.0) % 20.0

            def on(v, ph):
                d = (v - 10.0 - ph) % 20.0
                return min(d, 20.0 - d) < 0.05
            if all(on(x, px) and on(z, pz) for x, z in pts):
                lo, hi = rec["min"], rec["max"]
                cs = [(m[0] * x + m[2] * z, m[6] * x + m[8] * z) for x in (lo[0], hi[0]) for z in (lo[2], hi[2])]
                bx0, bx1 = min(c[0] for c in cs), max(c[0] for c in cs)
                bz0, bz1 = min(c[1] for c in cs), max(c[1] for c in cs)
                minx = px + 20.0 * math.floor((bx0 - px + 1.0) / 20.0)
                minz = pz + 20.0 * math.floor((bz0 - pz + 1.0) / 20.0)
                w = max(1, math.ceil((bx1 - minx - 1.0) / 20.0))
                d = max(1, math.ceil((bz1 - minz - 1.0) / 20.0))
                ybot = max(r.c.pos[1] for r in anti) if anti else rec["ybot"]
                if not anti or not studs or abs(ybot - rec["ybot"]) > 4.5:
                    # only a part held by its own studs and antistuds, whose body hangs at most half a plate
                    # thickness below them (a bracket reaching a plate down is not this, and stays as it was)
                    raise ValueError("not a stud-grid part")
                levels = max(1, math.ceil((ybot - lo[1] - 1.0) / 8.0))
                s = solid.solid(part)
                claim = []
                for i in range(w):
                    for j in range(d):
                        for k in range(levels):
                            y0, y1 = ybot - 8 * k - 1.0, ybot - 8 * (k + 1) + 1.0
                            hit = False
                            for ox in (3.0, 10.0, 17.0):
                                for oz in (3.0, 10.0, 17.0):
                                    if k > 0 and (ox, oz) == (10.0, 10.0):
                                        continue          # a stud standing in the cell is not the body
                                    xr, zr = minx + 20 * i + ox, minz + 20 * j + oz
                                    xp, zp = m[0] * xr + m[6] * zr, m[2] * xr + m[8] * zr
                                    y = y1
                                    while y <= y0 and not hit:
                                        if _deep(s, (xp, y, zp)):
                                            hit = True
                                        y += 1.0
                            if hit:
                                claim.append([i, j, k])
                st = []
                for r in studs:
                    x, y, z = r.c.pos
                    xr, zr = m[0] * x + m[2] * z, m[6] * x + m[8] * z
                    lev = (ybot - y) / 8.0
                    if abs(lev - round(lev)) * 8 > 0.6:
                        continue
                    st.append([round((xr - minx - 10) / 20), round((zr - minz - 10) / 20), int(round(lev))])
                if claim and (st or not studs):
                    out = dict(rr, minx=minx, minz=minz, w=w, d=d, claim=claim, studs=st, off=len(studs) - len(st),
                               align="studs", ybot=ybot, levels=levels)
    except Exception:
        out = rr
    _regrid_cache[key] = out
    return out


def _deep(s, p):
    from .trueshape import _deep_at
    return _deep_at(s, p)


_conn_studs = {}


def _studs_from_conn(part, rec, rr, rot):
    """a part whose geometry walk found studs off the grid (a stud primitive the walk does not know, or
    drawn at a scale it does not read: 4871's top studs read halfway down, obsolete 3660a's two of four)
    takes its top studs from the connection data as well: every stud conn has that points up and stands on a
    cell centre at a plate line is added. The walk's own studs stay. Parts with no off-grid stud never come
    here, so their record is unchanged."""
    key = (part, rot)
    got = _conn_studs.get(key)
    if got is not None:
        return got
    out = rr
    try:
        from . import joint
        rs = joint.rows(part)
    except Exception:
        rs = []
    ybot, nlev = rec["ybot"], rec["levels"]
    m = ROT[rot]
    have = [tuple(s) for s in rr["studs"]]
    found = 0
    on = 0
    for r in rs:
        if r.role != "stud" or r.side != "top":
            continue
        found += 1
        x, y, z = r.c.pos
        xr, zr = m[0] * x + m[2] * z, m[6] * x + m[8] * z
        lev = (ybot - y) / 8
        fx, fz = (xr - rr["minx"] - 10) / 20, (zr - rr["minz"] - 10) / 20
        if (abs(lev - round(lev)) * 8 > ldraw.STUD_LEVEL_TOL or not 0 <= round(lev) <= nlev
                or abs(fx - round(fx)) > 0.05 or abs(fz - round(fz)) > 0.05):
            continue
        on += 1
        c = (round(fx), round(fz), round(lev))
        if c not in have:
            have.append(c)
    if found and on:
        out = dict(rr)
        out["studs"] = [list(c) for c in have]
        out["off"] = max(0, found - on)
    _conn_studs[key] = out
    return out


_raised_cache = {}


def raised_antistuds(part, rot=0):
    """[(i, j, k)] the part's downward antistuds that stand k >= 1 plates above its bottom, each on a cell
    centre and a plate line, as cells of its own footprint frame at this turn. A curved slope 11477 has its high end's
    antistud a plate up, over a recess the sets fill with a 1 x 1 plate (124 sets put a stud there); its bottom cells
    give only the low end's antistud, so that stud was never a joint. Read from the connection rows, cached."""
    key = (part, rot)
    if key in _raised_cache:
        return _raised_cache[key]
    out = []
    try:
        from . import joint
        rec, rr = _record(part, rot)
        m = ROT[rot]
        ybot = rr.get("ybot", rec["ybot"])
        for r in joint.rows(part):
            if r.role != "antistud" or r.side != "bottom":
                continue
            x, y, z = r.c.pos
            lev = (ybot - y) / 8.0
            if lev < 0.9 or abs(lev - round(lev)) * 8 > 0.6:
                continue
            xr, zr = m[0] * x + m[2] * z, m[6] * x + m[8] * z
            fi, fj = (xr - rr["minx"] - 10.0) / 20.0, (zr - rr["minz"] - 10.0) / 20.0
            if abs(fi - round(fi)) * 20 > 0.6 or abs(fj - round(fj)) * 20 > 0.6:
                continue
            out.append((int(round(fi)), int(round(fj)), int(round(lev))))
    except (ValueError, KeyError, OSError):
        out = []
    _raised_cache[key] = out
    return out


def offgrid(part, rot=0):
    """How many top studs of the part sit between lattice cells (they can never be joints)."""
    _, rr = _record(part, rot)
    return rr["off"]


def shape(part, rot):
    """(w, d, h, minx, minz, stud offsets) of a part at a rotation, in lattice terms.

    Read from `ldraw.lattice_info`: w and d from the claimed outline (snapped to
    the grid when the body is not on it), h the plate levels the body reaches, and the
    stud offsets those at the highest stud level. A top stud counts only if it sits on a cell centre
    (10 + 20k LDU from the outline's edge) and on a plate line. A stud between cells, like the
    single centre stud of dish 3960, cannot join the lattice, so it is left out (see
    `offgrid()`) and never rounded into a neighbouring cell.
    """
    rec, rr = _record(part, rot)
    h = rr.get("levels", rec["levels"])
    top = max((k for _, _, k in rr["studs"]), default=0)
    studs = [(i, j) for (i, j, k) in rr["studs"] if k == top]
    return rr["w"], rr["d"], h, rr["minx"], rr["minz"], studs


def place(p: Placed) -> Placed:
    if p.kind == "attached":
        return p
    rec, rr = _record(p.part, p.rot)
    h = rr.get("levels", rec["levels"])
    p.w, p.d, p.h = rr["w"], rr["d"], h
    p.offgrid = rr["off"]
    p.align = rr["align"]
    p.span, p.whole = rec["span"], rec["whole"]
    # the part's lowest point sits on its lattice level (for a part whose body ends at
    # its origin's plate line this is the value before S2: -(y + h) * 8)
    p.ldu = (p.x * 20 - rr["minx"], -(p.y * 8) - rr.get("ybot", rec["ybot"]), p.z * 20 - rr["minz"])
    if rr.get("align") == "studs":
        p.span, p.whole = float(h), True
    p.claim = frozenset((i, j, k) for i, j, k in rr["claim"])
    p.stud_cells = {(p.x + i, p.z + j, p.y + k) for i, j, k in rr["studs"]}
    top = max((k for _, _, k in rr["studs"]), default=0)
    p.studs = {(p.x + i, p.z + j) for i, j, k in rr["studs"] if k == top}
    return p
