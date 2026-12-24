"""slicekit: one slice of a large model built by several designers, on top of robot.py.
See library/large-builds.md for use.

Frame (GLOBAL for the whole model): x in studs, 0 = the viewer's left edge; y in studs, negative = toward the viewer,
positive = away; h in PLATES, up. 3 plates = 1 brick, 1 plate = 0.4 stud, 5 plates = 2 studs.

The workspace is the folder that holds GRID.json: the nearest one at or above the current folder, or the folder
named in the environment variable BUILD_WORKSPACE.
"""
import sys, os, functools, json, math, random, re, shutil, subprocess, time
import numpy as np
KIT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, KIT)


def workspace(start=None):
    """The folder that holds GRID.json: BUILD_WORKSPACE if set, else the nearest one at or above `start` (default: here)."""
    w = os.environ.get("BUILD_WORKSPACE")
    if w:
        return os.path.abspath(os.path.expanduser(w))
    d = os.path.abspath(start or os.getcwd())
    while True:
        if os.path.isfile(os.path.join(d, "GRID.json")):
            return d
        up = os.path.dirname(d)
        if up == d:
            raise FileNotFoundError("no GRID.json at or above %s (set BUILD_WORKSPACE)" % os.path.abspath(start or os.getcwd()))
        d = up

import bricklayer as bl
from robot import Robot, part, find, el, color, sub_from_file, partdata, STUDLIKE, _kit, _kit_read, _studs, _upturned, _line, old_marks
import old_cells
from bricklayer.ldraw.conversion import LDrawVec
REND = os.path.join(KIT, "render", "render.py")
DIRS = {"up": (0, 0, 1), "down": (0, 0, -1), "front": (0, -1, 0), "back": (0, 1, 0), "left": (-1, 0, 0), "right": (1, 0, 0)}


def vec(d):
    d = DIRS[d] if isinstance(d, str) else d
    n = math.sqrt(sum(c * c for c in d))
    if not n: raise ValueError(f"the direction {d} has no length: it points nowhere")
    return tuple(c / n for c in d)


def _cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def rot_from(up, front):
    """Rotation that sends the part's own up to `up` and its own front to `front` (made square to up)."""
    u, f = vec(up), vec(front)
    d = sum(a*b for a, b in zip(u, f))
    if abs(d) > 1 - 1e-12:  # about 0.0001 degrees
        raise ValueError(f"up={up} and front={front} lie on one line, so they do not say how the part is turned: its front must point across its up. "
                         'A part that faces the viewer: up="front", front="up" (or "left", "right", "down")')
    f = vec(tuple(a - d*b for a, b in zip(f, u)))
    b = tuple(-c for c in f)
    l = _cross(b, u)
    return [[l[i], b[i], u[i]] for i in range(3)]


def body(e):
    """Body box of a part in its own frame, WITHOUT studs, in studs on all three axes: (lo, hi)."""
    lo, hi = e.alignment_box
    if float(hi.z) - float(lo.z) < 0.1:
        lo, hi = e.bounding_box
    return _studs(lo), _studs(hi)


@functools.cache
def _outlines(pid):
    """(the real outline, the same without the holders that stand out of the grid cell), or None for a part without a mesh."""
    rec = partdata.record(pid); lo, hi = np.array([_studs(p) for p in rec.bounding_box])
    try:
        v = rec.collision_mesh.vertices
    except LookupError:
        return None
    at = lambda *p: np.array(_studs(rec.ldraw_to_element_pose.apply(LDrawVec(*p).to_position())))
    o = at(0, 0, 0); v = o + v @ np.array([at(1, 0, 0) - o, at(0, 1, 0) - o, at(0, 0, 1) - o])
    cell = np.array(body(el(pid))); out = ((v < cell[0] - .05) | (v > cell[1] + .05)).any(1)
    keep = np.ones(len(v), bool); hold = ~keep
    for c in rec.connectors:
        d = v - np.array(_studs(c.position)); h = d @ np.array([float(c.axis.x), float(c.axis.y), float(c.axis.z)]); r2 = (d * d).sum(1) - h * h
        if c.type.name in ("stud", "open_stud"):  # what stands on a stud's base: up to 4 LDU high, 6 round
            keep &= ~((h > .02) & (h < .23) & (r2 < .33 ** 2))
        elif c.type.name not in STUDLIKE and float(c.length) != .1:  # clip, bar, pin, ball; length 0.1 = the hollow of a stud or tube
            hold |= out & (r2 + np.maximum(abs(h) - float(c.length), 0) ** 2 < .25)
    if not (keep & ~hold).any():
        return None
    a, b = v[keep].min(0), v[keep].max(0)  # the mesh is drawn in by about 0.3 LDU: take the measured box where it agrees
    a, b = np.where(a - lo < .03, lo, a - .0125), np.where(hi - b < .03, hi, b + .0125)
    w = v[keep & ~hold]; p, q = w.min(0), w.max(0)
    return (a, b), (np.where(p - a < .03, a, p - .0125), np.where(b - q < .03, b, q + .0125))


def outline(e):
    """Real outline of a part in its own frame, WITHOUT studs, in studs on all three axes: (lo, hi); lips, overhangs, clips
    and handles included, to about 0.02 stud. None for a sub-assembly or a part without a mesh."""
    o = _outlines(e.ldraw_id) if isinstance(e, bl.Element) else None
    return o and tuple(tuple(float(v) for v in p) for p in o[0])


def _corner(R, box):
    """Smallest x, y, z of a box (lo, hi) turned by R."""
    return [sum(min(R[i][k] * box[0][k], R[i][k] * box[1][k]) for k in range(3)) for i in range(3)]


def _off(e, R):
    """How far (x, y, z; studs) the real outline of a turned part starts from the corner turn() places by; 0 where that is
    meant: the part is only smaller than its grid cell, or what stands out is a clip, bar, pin, ball or the like."""
    out = _outlines(e.ldraw_id) if isinstance(e, bl.Element) else None
    if out is None:
        return [0, 0, 0]
    flat = float(e.alignment_box[1].z) - float(e.alignment_box[0].z) < 0.1  # body() took the box that counts the studs
    at = _corner(R, body(e))
    if not any(b - a < -.05 or flat and b - a > .05 for a, b in zip(at, _corner(R, out[1]))):
        return [0, 0, 0]
    off = [float(b - a) for a, b in zip(at, _corner(R, out[0]))]  # the whole outline: just what by="outline" makes up for
    return [o if abs(o) > .05 else 0 for o in off]


def _off_studs(e):
    """True when NOT ONE stud, tube or stud hole of an upright part falls in the middle of a 1x1 cell counted from its grid
    cell's corner: put() at whole studs then lands it half a stud (or an odd bit) off every stud below and above."""
    if not isinstance(e, bl.Element): return False
    c0 = _studs(e.alignment_box[0])  # what put() places by
    at = [_studs(c.position) for c in e.connectors if c.type.name in STUDLIKE and c.type.name != "post" and abs(float(c.axis.z)) > .99]
    return bool(at) and not any(all(abs((p[k] - c0[k]) % 1 - .5) < .06 for k in (0, 1)) for p in at)


def _pose_off(e):
    """True when NOT ONE stud, tube or stud hole of a part stands whole or half studs from the centre pose() places by: upright,
    with that centre on the grid or between two studs, it then misses every stud. Not _off_studs(): that counts from a corner."""
    if not isinstance(e, bl.Element): return False
    lo, hi = body(e)
    at = [_studs(c.position) for c in e.connectors if c.type.name in STUDLIKE and c.type.name != "post" and abs(float(c.axis.z)) > .99]
    return bool(at) and not any(all(abs((2 * p[k] - lo[k] - hi[k] + .5) % 1 - .5) < .02 for k in (0, 1)) for p in at)


def info(pid):
    lo, hi = body(el(pid, "white")); out = outline(el(pid, "white"))
    print(f"{pid} body box used by turn(): {tuple(round(v, 2) for v in lo)} .. {tuple(round(v, 2) for v in hi)} (studs, all axes)")
    if out and max(abs(a - b) for p, q in zip((lo, hi), out) for a, b in zip(p, q)) >= .05:
        print(f"{pid} real outline, by=\"outline\":  {tuple(round(v, 2) for v in out[0])} .. {tuple(round(v, 2) for v in out[1])}")
    part(pid)


@functools.cache
def _asker():
    """ask(part, LDraw colour) of kit/modes/partcolours.py, or None without its data. The names it imports (check, common ...) are given back: a script may have its own."""
    d = os.path.join(KIT, "modes"); names = [f[:-3] for f in os.listdir(d) if f.endswith(".py")]; path = list(sys.path); mine = {n: sys.modules.pop(n) for n in names if n in sys.modules}
    try:
        sys.path.insert(0, d); import partcolours, check; ctx = check.Context()
        return ctx.index and (lambda pid, code: partcolours.ask(ctx, pid, [code]))
    except Exception: return None  # no data, or damaged: every size stays
    finally:
        sys.path[:] = path
        for n in names: sys.modules.pop(n, None)
        sys.modules.update(mine)


@functools.cache
def _unchecked(): print("  SIZES not checked: no produced index (or it cannot be read); parts may be laid in colours they were never made in. Once: ~/.build-with-bricks/python kit/modes/produced.py build")


@functools.cache
def _never(pid, code):
    """True when the data says that this part was in no set in this colour, or only printed. Not known: False."""
    try: r = _asker()(pid, code); return bool(r and (r["no"] or r["printed_only"]))
    except Exception: _unchecked(); return False  # no data, or damaged: said once in a run


def made(pid, colour):
    """Was this part in a set in this colour? True: plain, in its own mould. False: no, or only printed, or only in a mould with another number. None: not known
    (no produced index, the source has no such number, or no one knows the colour name). Of sets, not of shops. All colours of a part: kit/modes/partcolours.py.
    A printed number (92198p01) is answered for the print itself where the set data has it; else for its plain part, made in this colour printed or not."""
    try: code = color(colour).ldraw_id
    except (KeyError, ValueError): return None  # a colour name no one knows
    try: r = _asker()(str(pid), code)
    except TypeError: return None  # no data here
    if not r["known"] or r["not_known"]: return None
    if r.get("is_print"):
        return code in r["print_colours"] if r.get("print_numbers") else bool(r["plain"] or r["printed_only"])
    return bool(r["plain"])


class Slice(Robot):
    """One slice (module) of a large model."""
    made_only = True  # fill, cover, course and wall leave out sizes that were in no set in the colour; False: every size (building mode "free")

    # ---- exact placement ------------------------------------------------------------------------------------
    def put(self, p, col, x, y, h, rot=0, name=None):
        """Upright grid part: (x, y, h) = the corner of its GRID CELL (its studs and stud holes) with the smallest x and y, and its underside.
        rot = quarter turns (0: the part's length as listed, usually along x; 1: along y). Nothing is checked here. What reaches out of the cell
        by half a stud or more only after a turn (5091, 5092 after a half turn) gets a line "PUT ...", once per part and turn.
        Inverted tiles too lie with their underside at h (older kits set them one plate lower on whole studs); see _old_height().
        A part with studs but no stud hole below (a baseplate, 15092) has a cell without height: h is the foot of its studs, on whole and on half studs."""
        e0 = el(p, col); up1 = _upturned(e0); key = ("cell", p, rot % 4)
        if key not in self.__dict__.setdefault("_said", set()):
            self._said.add(key); off, flat = (_off(e0, rot_from("up", ("front", "right", "back", "left")[q])) for q in (rot % 4, 0))
            if min(off[:2]) < -.45 and not any(flat[:2]):  # right unturned, off after a turn: what sticks out either way is known from part()
                print(f"  PUT {p}, rot {rot % 4}: you gave the corner of its grid cell; the part itself starts at " + ", ".join(f"{n} {o:+.2f}" for n, o in zip("xy", off) if o)
                      + " from there. Its studs are on the grid. Not moved")
        if any(abs(v - round(v)) > 1e-6 for v in (x, y, h)):  # half-stud places (over jumpers) go through turn()
            lo, hi = e0.alignment_box
            if float(hi.z) - float(lo.z) < .1:  # a cell without height: turn() counts from the real underside, whole studs and part() from the foot of the studs; here the same
                low = float(lo.z - e0.bounding_box[0].z) * 3; h += up1 - low  # of an inverted tile the tile counts, not a sticker under it
                if low > .02 and not up1 and ("foot", p) not in self._said:
                    self._said.add(("foot", p)); print(f"  PUT {p}: its cell has no height and lies {low:g} plate{'' if low == 1 else 's'} over its underside; h is the cell's. The same on whole and half studs; in older kits, on half studs, its underside lay at h")
            self._quiet = True  # put() promises the footprint, so no warning; a flag, as scripts override turn() without `by`
            try: return self.turn(p, col, "up", ("front", "right", "back", "left")[rot % 4], x, y, h, name)
            finally: self._quiet = False
        e = el(p, col); name = self._name(name, e)
        if ("put", p) not in self.__dict__.setdefault("_said", set()) and _off_studs(e):
            self._said.add(("put", p))
            print(f'  PUT {p}: stands off the stud grid here: at whole studs none of its studs or stud holes meets a stud. '
                  f'Not moved. Use attach(), or turn(..., by="outline") and check with report()')
        self.m.add(e, (x, y, (h + up1) / 3), bl.Rotation(rot % 4), name=name)
        if up1: self._tiles.append(name)
        self._mark(name, e, "base")
        return name

    def turn(self, p, col, up, front, x, y, h, name=None, by=None):
        """Part turned any way (sideways building): up / front = where its own up and its own front point ("front" = to
        the viewer, "back", "left", "right", "up", "down", or any vector). (x, y, h) = smallest x, y, h of its body box
        (studs not counted) after turning. A tile with up="front" at y lies with its back at y+0.4 and its face at y.
        The body box is the part's GRID CELL, from its studs and tubes: lips, overhangs and slanted tops can stand out of
        it. Where the real outline starts elsewhere, a line "TURN ..." says by how much, once per part and direction.
        by="outline" puts the real outline at (x, y, h), so its studs may leave the stud grid; by="cell" keeps the place by the cell. Either way a short line "TURN ..." still says what lies where.
        Neither looks for a joint. A joint that holds without `by` holds with "cell"; "outline" moves the part off it."""
        if by not in (None, "cell", "outline"): raise ValueError(f'turn {p}: by={by!r}; it takes "cell" or "outline"')
        e = el(p, col); R = rot_from(up, front); box = body(e)
        if by == "outline":
            box = outline(e)
            if box is None: raise ValueError(f"turn {p}: no mesh to measure its outline by; place it by its cell")
        self._say_off(e, R, up, front, (x, y, h), by)
        mn = _corner(R, box)
        name = self._raw(e, R, (x - mn[0], y - mn[1], h * 0.4 - mn[2]), name)
        if by != "outline": self._mark(name, e, "cell")
        return name

    def _say_off(self, e, R, up, front, corner, by=None):
        """The warning of turn(): printed, never raised, and the part is not moved. With `by` the choice is made: what is left to say, in short."""
        if getattr(self, "_quiet", False): return
        said = self.__dict__.setdefault("_said", set()); key = (getattr(e, "ldraw_id", None), str(up), str(front), by)
        if key in said: return
        said.add(key); off = _off(e, R) if by != "outline" else [float(b - a) for a, b in zip(_corner(R, body(e)), _corner(R, outline(e)))]
        off = [o if abs(o) > .05 else 0 for o in off]
        if not any(off): return
        at = lambda way: ", ".join(f"{n}{way * o / u:+.2f}" for n, o, u in zip(("x ", "y ", "h "), off, (1, 1, .4)) if o) + " from the corner you gave (studs; h in plates)"
        if by == "outline":  # 29119: cut off at its thin end, so shorter than its cell, and its stud holes land 0.375 plate lower
            print(f'  TURN {e.ldraw_id}, by="outline", up={up} front={front}: its cell, so its studs and stud holes, starts at {at(-1)}' + self._underside(e, R, off, corner, True))
        elif by == "cell":
            print(f'  TURN {e.ldraw_id}, by="cell", up={up} front={front}: its real outline starts at {at(1)}' + self._underside(e, R, off, corner))
        else:
            print(f"  TURN {e.ldraw_id}: nothing was moved, and a part that holds needs nothing. With up={up} front={front} its real outline starts at {at(1)}" + self._underside(e, R, off, corner)
                  + '. Only if the outline shall start at your corner, choose by="outline": its studs may leave the grid and a joint can break, so check with report(). by="cell" keeps it as it is')

    @staticmethod
    def _underside(e, R, off, corner, real=False):
        """For TURN: where the underside lies, when the part's top points to the side the corner is counted from (the viewer, the left
        or down) and is not where the cell ends: there the corner depends on the CELL's height, not the part's. Else nothing."""
        k = next((k for k in range(3) if R[k][2] < -.999), None)
        if k is None or not off[k]: return ""
        u = .4 if k == 2 else 1; cell = float(body(e)[1][2] - body(e)[0][2]); high = cell - off[k]
        if real: return f". Its underside is at {'xyh'[k]}={round(corner[k] + high / u, 2) + 0.0:g}: the corner plus the part's real height (plates: {round(high / .4, 2):g})"
        return (f". Its underside is at {'xyh'[k]}={round(corner[k] + cell / u, 2) + 0.0:g}: the corner plus the CELL's height (plates: {round(cell / .4, 2):g}, "
                f"not the part's {round(high / .4, 2):g})")

    def pose(self, p, col, up, front, centre, name=None, point=None):
        """Part at any free angle with the CENTRE of its body box (the grid cell of turn()) at centre = (x, y, h). It must still
        mate with something. For a part whose studs do not fit that centre, a line "POSE ..." says so, once; it is not moved.
        point = a place on the part instead of its centre: the number of a connector as part(id) lists them, or (x, y, h) in the part's
        own frame (the frame part() prints). THAT place then lies exactly at `centre`. It joins nothing by itself: with `point` a line
        "POSE ..." says each time what the part hits or that it holds to nothing placed so far, and check() counts it as always."""
        e = el(p, col)
        if point is not None:
            if isinstance(point, int):
                cs = sorted(e.connectors, key=lambda c: (c.type.name, tuple(_kit(c.position))))
                if not 0 <= point < len(cs): raise ValueError(f"pose {p}: no connector number {point}: it has {len(cs)}, counted from 0; part(id) lists them")
                q = _studs(cs[point].position)
            else: q = (point[0], point[1], point[2] * .4)
            R = rot_from(up, front); q = [sum(R[i][k] * q[k] for k in range(3)) for i in range(3)]; n0 = self._ncoll()
            name = self._raw(e, R, (centre[0] - q[0], centre[1] - q[1], centre[2] * .4 - q[2]), name)
            self._mark(name, e, "point" if not isinstance(point, int) else "number")
            hits = sorted(self._hit_names(name)) if self._ncoll() > n0 else []
            own = [[self._belongs(l, self.m.named(name)) for l in c] for c in self._state()[2]]
            alone = len(own) > 1 and not any(any(c) and not all(c) for c in own)  # the first part of a model is no news
            if hits or alone:
                print(f"  POSE {name}: " + (f"it hits {', '.join(hits)}" if hits else "it holds to no part placed so far") + ". Not moved; report() at the end must be ok")
            return name
        if ("pose", p) not in self.__dict__.setdefault("_said", set()) and _pose_off(e):
            self._said.add(("pose", p))
            print(f"  POSE {p}: its studs do not fit the centre it is placed by: with that centre at whole or half studs none of them meets a stud. "
                  "Not moved. Count from a stud (slicekit.info(id)) or use attach(), and check with report()")
        R = rot_from(up, front); lo, hi = body(e)
        c = [(a + b) / 2 for a, b in zip(lo, hi)]; c = [sum(R[i][k] * c[k] for k in range(3)) for i in range(3)]
        name = self._raw(e, R, (centre[0] - c[0], centre[1] - c[1], centre[2] * 0.4 - c[2]), name)
        self._mark(name, e, "centre"); return name

    def hang(self, a, b, col, links=None, sag=None, part="14696", ends="3249", grips=(None, None), flip=False, name="chain", place=True):
        """A limp chain between two fixed ends, on its true hanging curve (kit/hanging.py; library/knowledge/lines.md). a, b = (x, y, h) of what holds the
        end links: the middle of the clip round the bar of 3249; the two may lie any way to each other. links = how many, or sag = plates under
        the straight line between a and b: the number that comes nearest is taken and said. ends = the part of the end links, or a pair; None: as the rest.
        grips = the connector each end link is held by, numbered as part(id) lists them. flip=True: every link rolled over, so
        the chain hangs on the other side of its ends. place=False places nothing. Returns a dict: poses (each one goes into pose(col=..., **q)), links,
        sag, low, bend, says, and names when placed. Prints one line, and what it hits or that an end holds to nothing. ValueError when the chain is too short."""
        import hanging
        out = hanging.plan(a, b, links, sag, part, ends, grips, flip); print("  HANG " + out["says"])
        if not place: return out
        new = []
        for i, q in enumerate(out["poses"]):
            e = el(q["p"], col); R = rot_from(q["up"], q["front"]); s = (q["point"][0], q["point"][1], q["point"][2] * .4); c = q["centre"]
            s = [sum(R[j][k] * s[k] for k in range(3)) for j in range(3)]
            new.append(self._raw(e, R, (c[0] - s[0], c[1] - s[1], c[2] * .4 - s[2]), f"{name}{i}" if f"{name}{i}" not in self.m.names else None))
        out["names"] = new; hits = sorted({h for n in new for h in self._hit_names(n, real=True)}); mine = [self._placed(n) for n in new]
        rest = [p for p in self.m.flattened_placements if not any(self._belongs(p, m) for m in mine)]
        if hits: print(f"  HANG {name}: it hits {', '.join(hits[:12])}. Not moved; report() at the end must be ok"
                       + (". Two links cannot fold so far: the real chain makes a wider turn. " + hanging.advice(out["links"], a, b, part, ends, grips, flip) if set(hits) & set(new) else ""))  # a link named here is hit by another link
        for n, what in ((0, "a"), (-1, "b")):  # does the end link touch a part that is no link of this chain?
            cs = [c for c in self._conns(mine[n]) if c in self.m._mating.connectors]
            if not any(self._mates(c, o) for c in cs for o in rest):
                print(f"  HANG {name}: its end at {what} ({new[n]}) holds to no part placed so far")
        return out

    def bend(self, part, col, path=None, centre=None, radius=None, degrees=180, face="front", middle="up", tails=None, bow="down", roll=0, name=None):
        """One bent hose, soft axle or cable (kit/bending.py; library/knowledge/bent-hoses.md). Either an arc: centre=(x, y, h), radius= in studs, degrees=, seen from face=,
        middle= the way from the centre to its middle; the rest of the part goes straight on at both ends. Or path=[...], from holder to holder: "name" of a placed part
        (its clip, pin or stud), ("name", connector number as part(id) lists them[, direction]), (x, y, h) or (x, y, h, direction). tails= studs beyond the first and last
        holder, (a, b): the curve between takes the rest of the length, bowing toward bow= where nothing else decides; tails=(None, None): the short way, the rest sticks out.
        Prints one line BEND and what is wrong with it; returns a dict. ValueError when the part is too short, or would bend tighter than its kind is known to."""
        import bending
        return bending.place(self, part, col, path, centre, radius, degrees, face, middle, tails, bow, roll, name)

    @staticmethod
    def _mates(c, other):
        from bricklayer.geometry.connections import connectors_mate
        return any(connectors_mate(c, o) or connectors_mate(o, c) for o in other.connectors)

    def _raw(self, e, R, t, name):
        name = self._name(name, e)
        self.m.add_raw(e, bl.Pose(rotation=bl.Mat3.from_array(np.array([[round(v, 12) for v in r] for r in R], dtype=float)),
                                  translation=bl.Position(t[0], t[1], t[2] / 1.2)), name=name)
        return name

    def include(self, other, dx=0, dy=0, dh=0, half_turn=False, hinge=None):
        """Copy every part of another Slice (or of an .ldr file path) into this one, moved by (dx, dy, dh).
        hinge = ((x, y, h), axis, degrees): first turn it about that line, e.g. ((0, 0, 0), (0, 1, 0), -16.7).
        A half turn seen from above is hinge = ((x, y, 0), (0, 0, 1), 180), about the upright line through (x, y); half_turn=True never did anything and is refused."""
        if half_turn: raise ValueError("include: half_turn=True does not say about which line to turn, and never turned anything. Give the line: hinge=((x, y, 0), (0, 0, 1), 180) makes the half turn about the upright line through (x, y)")
        if isinstance(other, Robot): m, lost = other.m, other.not_read()
        else:
            m, lost = _kit_read().read(other)
            if lost: print("  " + _kit_read().said(lost, os.path.basename(other)))
        for k, n in lost.items(): self._lost[k] = self._lost.get(k, 0) + n
        old = {}  # what the other build knows of its inverted tiles and moved cells goes with the parts
        if isinstance(other, Robot):
            for n, how in [(n, "tile") for n in other._tiles] + list(getattr(other, "_how", {}).items()):
                if n in other.m.names: old.setdefault(id(other.m.named(n)), []).append(how)
        else:  # a file ldraw() wrote marks how each part of old_cells.OLD was set: OLD CELL goes with it, as OLD HEIGHT does
            marks = old_marks(os.path.expanduser(other))
            for p in m.flattened_placements if marks else ():
                if p.content.ldraw_id in old_cells.OLD and marks.get(_line(p)): old.setdefault(id(p), []).append(marks[_line(p)].pop(0))
        for p in m.flattened_placements:
            pose = p.pose
            R = [[float(v) for v in r] for r in pose.rotation.entries]; t = _pos(pose.translation)
            if hinge:
                (cx, cy, ch), ax, deg = hinge; Q = axis_rot(ax, deg); c = (cx, cy, ch * .4)
                R = [[sum(Q[i][k]*R[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
                t = tuple(sum(Q[i][k]*(t[k]-c[k]) for k in range(3)) + c[i] for i in range(3))
            new = self._raw(p.content, R, (t[0] + dx, t[1] + dy, t[2] + dh * .4), None)
            for how in old.get(id(p), ()):
                if how != "tile": self._how[new] = how
            if _upturned(p.content): self._tiles.append(new)  # from a file too: OLD HEIGHT asks the shape, not how the tile was set

    # ---- fills ----------------------------------------------------------------------------------------------
    PLATES = [(w, d, i) for w, d, i in ((16, 8, "92438"), (16, 6, "3027"), (16, 4, "91988") if False else (12, 6, "3028"),
              (12, 4, "3029"), (10, 6, "3033"), (8, 8, "41539"), (8, 6, "3036"), (10, 4, "3030"), (6, 6, "3958"), (8, 4, "3035"), (6, 4, "3032"),
              (4, 4, "3031"), (12, 2, "2445"), (10, 2, "3832"), (8, 2, "3034"), (6, 2, "3795"), (4, 2, "3020"), (3, 2, "3021"), (2, 2, "3022"),
              (10, 1, "4477"), (8, 1, "3460"), (6, 1, "3666"), (4, 1, "3710"), (3, 1, "3623"), (2, 1, "3023b"), (1, 1, "3024"))]
    TILES = [(6, 2, "69729"), (4, 2, "87079"), (3, 2, "26603"), (2, 2, "3068b"), (8, 1, "4162"), (6, 1, "6636"), (4, 1, "2431"), (3, 1, "63864"), (2, 1, "3069b"), (1, 1, "3070b")]
    BRICKS1 = [(8, "3008"), (6, "3009"), (4, "3010"), (3, "3622"), (2, "3004"), (1, "3005")]
    BRICKS2 = [(8, "3007"), (6, "2456"), (4, "3001"), (3, "3002"), (2, "3003")]

    def _sizes(self, table, col, keep=()):
        """The rows of a size table that were made in this colour; the parts in `keep` (the smallest: without them cells stay open) always stay. Said once per colour."""
        if not self.made_only: return table
        try: code = color(col).ldraw_id
        except Exception: return table
        no = [r[-1] for r in table if _never(r[-1], code)]; said = self.__dict__.setdefault("_said", set()); new = [p for p in no if (p, code) not in said]
        if new:
            said.update((p, code) for p in new); out, kept = [p for p in new if p not in keep], [p for p in new if p in keep]
            print(f"  SIZES in {col}: " + "; ".join(t for t in (out and "left out, in no set in this colour: " + ", ".join(out), kept and "used though in no set in this colour, nothing smaller fits: " + ", ".join(kept)) if t))
        return [r for r in table if r[-1] not in no or r[-1] in keep]

    def fill(self, kind, col, x, y, h, w, d, skip=(), shift=0):
        """Cover the rectangle x..x+w, y..y+d at height h with the largest plates ("plates") or tiles ("tiles") that fit,
        largest first. skip = set of (x, y) cells to leave open. shift moves the joints (use another value in the next layer)."""
        table = self._sizes(self.PLATES if kind == "plates" else self.TILES, col, ("3024", "3070b"))
        free = {(x + i, y + j) for i in range(w) for j in range(d)} - set(skip)
        opts = sorted({(a, b, i, r) for w_, d_, i in table for a, b, r in ((w_, d_, 0), (d_, w_, 1))}, key=lambda t: (-t[0]*t[1], t[3]))
        order = sorted(free, key=lambda c: (c[1], (c[0] - x - shift) % max(w, 1)))
        for c in order:
            if c not in free:
                continue
            for a, b, i, r in opts:
                cells = {(c[0] + u, c[1] + v) for u in range(a) for v in range(b)}
                if cells <= free:
                    self.put(i, col, c[0], c[1], h, r if a != b else 0); free -= cells
                    break

    def cover(self, kind, col, cells, h):
        """Cover ANY set of cells (x, y) at height h with plates ("plates") or tiles ("tiles"): a round, a star, a ring, a patch. Its joints
        are laid across the joints of the layer below, parts that do not hold each other yet are tied first, and a cell with
        nothing under it goes to a part that also has a stud below. Every cell is covered once. Returns the names.
        What lies below is read from the studs that end at h, so lay the layers from the bottom up. A line "COVER ..." says when
        a part found no stud below it. Like fill() it checks nothing else: report()."""
        if kind not in ("plates", "tiles"): raise ValueError(f'cover: kind {kind!r}; it takes "plates" or "tiles"')
        cells = set(cells); odd = [c for c in cells if any(v != round(v) for v in c)]
        if odd: raise ValueError(f"cover: cell {odd[0]}: cells are whole studs, each named by its corner with the smallest x and y")
        if not cells: return []
        cells = {(int(x), int(y)) for x, y in cells}
        x0, y0 = (min(c[k] for c in cells) for k in (0, 1)); W, D = (max(c[k] for c in cells) + 1 - o for k, o in ((0, x0), (1, y0)))
        own = np.full((W, D), -1); free = np.zeros((W, D), bool)
        for x, y in cells: free[x - x0, y - y0] = True
        for i, p in enumerate(self.m.flattened_placements):
            lo, hi = p.bounding_box
            if not float(lo.z) * 3 - .1 < h < float(hi.z) * 3 + .1: continue
            for c in p.connectors:
                x, y = float(c.position.x) - x0, float(c.position.y) - y0
                if c.type.name in ("stud", "open_stud") and float(c.axis.z) > .99 and abs(float(c.position.z) * 3 - h) < .02 and abs(x % 1 - .5) < .02 and abs(y % 1 - .5) < .02 and 0 <= x < W and 0 <= y < D:
                    own[int(x), int(y)] = i
        own[~free] = -1; seen = {id(p): k for k, c in enumerate(self.m.connected_components) for p in c}
        group = np.array([seen[id(p)] for p in self.m.flattened_placements] + [-1])[own]  # -1 stays -1: the last entry
        table = self._sizes(self.PLATES if kind == "plates" else self.TILES, col, ("3024", "3070b"))
        opts = sorted({(a, b, i, r) for w_, d_, i in table for a, b, r in ((w_, d_, 0), (d_, w_, 1)) if a <= W and b <= D}, key=lambda t: (-t[0] * t[1], t[3], t[2]))
        opts = [o for k, o in enumerate(opts) if (o[0], o[1]) not in {(p[0], p[1]) for p in opts[:k]}]
        def windows(v, a, b):  # the sum of v over every a x b window
            s = np.zeros((v.shape[0] + 1, v.shape[1] + 1)); s[1:, 1:] = v.cumsum(0).cumsum(1)
            return s[a:, b:] - s[:-a, b:] - s[a:, :-b] + s[:-a, :-b]
        names, loose = [], []
        while free.any():
            held = own >= 0; sx = np.zeros((W + 1, D)); sy = np.zeros((W, D + 1))  # seams below, by the line they lie on
            for s, u, v, gu, gv in ((sx[1:-1], own[:-1], own[1:], group[:-1], group[1:]), (sy[:, 1:-1], own[:, :-1], own[:, 1:], group[:, :-1], group[:, 1:])):
                s[(u != v) & (u >= 0) & (v >= 0)] = 2; s[(gu != gv) & (gu >= 0) & (gv >= 0)] = 6
            best = None
            for a, b, i, r in opts:
                fits = windows(free, a, b) == a * b
                if not fits.any(): continue
                on = windows(held, a, b); score = np.full(fits.shape, float(a * b))
                if a > 1: score += windows(sx[1:-1], a - 1, b)[:W - a + 1]
                if b > 1: score += windows(sy[:, 1:-1], a, b - 1)[:, :D - b + 1]
                ex, ey = windows(sx, 1, b), windows(sy, a, 1)
                score -= ex[:W - a + 1] + ex[a:] + ey[:, :D - b + 1] + ey[:, b:]  # its own edges on a seam below: a joint over a joint
                score += np.where(on > 0, 2 * (a * b - on), -1000.0); score[~fits] = -np.inf
                k = np.unravel_index(np.argmax(score.T), score.T.shape); k = (k[1], k[0])  # the first of the best, row by row
                if best is None or score[k] > best[0] + 1e-9: best = (score[k], k, a, b, i, r, on[k])
            _, (x, y), a, b, i, r, on = best; x, y = int(x), int(y)
            names.append(self.put(i, col, x0 + x, y0 + y, h, r if a != b else 0))
            if not on: loose.append(f"{names[-1]} at ({x0 + x}, {y0 + y})")
            part_, g = (slice(x, x + a), slice(y, y + b)), group[x:x + a, y:y + b]; tied = set(g[g >= 0].tolist())
            free[part_] = False
            if len(tied) > 1: group[np.isin(group, list(tied))] = min(tied)
        if loose and (own >= 0).any():
            print(f"  COVER: {len(loose)} of {len(names)} parts have no stud below them: " + ", ".join(loose[:6]) + (" ..." if len(loose) > 6 else ""))
        return names

    def course(self, h, rects, turn=0, skip=()):
        """One course of bricks at height h from coloured rectangles: the way from a mass form to a body.
        rects = [(x0, x1, y0, y1, colour), ...] covers the cells x0..x1-1, y0..y1-1; where two overlap the later one wins.
        Largest bricks first, one colour per brick. turn = 0, 1, 2, 3: the corner the laying starts from. Give each course
        another value (its number), so the joints do not line up and the courses hold each other. skip = cells left open
        for special parts. Returns the names of the bricks. Nothing is checked here: run report() or check().
        A brick never spans two colours: a colour border that stands at the same place in every course cuts the body
        in two. Step the border by a stud from course to course, or lay a plate across it."""
        cell = {}
        for x0, x1, y0, y1, col in rects:
            for i in range(x0, x1):
                for j in range(y0, y1):
                    cell[(i, j)] = col
        free = set(cell) - set(skip)
        xs = 1 if (turn // 2) % 2 == 0 else -1; ys = 1 if turn % 2 == 0 else -1
        opts = {k: sorted({(a, b, i, r) for d_, tab in ((1, self.BRICKS1), (2, self.BRICKS2)) for n, i in self._sizes(tab, k, ("3005",))
                           for a, b, r in ((n, d_, 0), (d_, n, 1))}, key=lambda t: (-t[0] * t[1], t[3], t[2])) for k in {cell[c] for c in free}}
        names = []
        for c in sorted(free, key=lambda c: (c[1] * ys, c[0] * xs)):
            if c not in free:
                continue
            for a, b, i, r in opts[cell[c]]:
                x0 = c[0] if xs > 0 else c[0] - a + 1; y0 = c[1] if ys > 0 else c[1] - b + 1
                cells = {(x0 + u, y0 + v) for u in range(a) for v in range(b)}
                if cells <= free and len({cell[k] for k in cells}) == 1:
                    names.append(self.put(i, cell[c], x0, y0, h, r if a != b else 0)); free -= cells
                    break
        return names

    def wall(self, col, x, y, h, w, courses, depth=1, along="x", shift=0):
        """Plain wall of bricks in running bond, `courses` bricks high, 1 or 2 studs deep."""
        tab = self._sizes(self.BRICKS1 if depth == 1 else self.BRICKS2, col, ("3005", "3003") + (("3002",) if w % 2 else ()))
        for c in range(courses):
            pos = 0; off = (2 * (c + shift)) % 4
            while pos < w:
                want = off if (pos == 0 and off) else 8
                n, i = next(((n, i) for n, i in tab if n <= min(want, w - pos) and w - pos - n != (1 if depth == 2 else -1)), tab[-1])
                if n > w - pos: raise ValueError("wall: width cannot be filled at this depth")
                if along == "x": self.put(i, col, x + pos, y, h + 3 * c, 0)
                else: self.put(i, col, x, y + pos, h + 3 * c, 1)
                pos += n

    def ashlar(self, x, y, h, w, rows, col="white", tone="white", every=6, seed=1, joint=6, face="front", skip=(), boss=0):
        """A dressed stone skin: smooth blocks 6 studs long and 5 plates (2 studs) high, staggered, with an occasional block in a
        second tone (marble). Backing = one stud deep bricks with side studs at y..y+1, tiles on their front: the stone face
        stands at y - 0.4. w studs wide, `rows` blocks high (5 plates each). skip = set of (column, row) cells left open
        (column counted in studs from x, row from the bottom).
        boss = n: about one block in n stands one plate (0.4 stud) proud of the others, a relief stone (same colour)."""
        rnd = random.Random(seed); skip = set(skip)
        for r in range(rows):
            hh = h + 5 * r; c = 0
            if r % 2 and (0, r) not in skip:
                self.put("32952", col, x, y, hh); c = 1
            while c < w:
                if (c, r) in skip: c += 1; continue
                if c + 1 < w and (c + 1, r) not in skip: self.put("22885", col, x + c, y, hh); c += 2
                else: self.put("32952", col, x + c, y, hh); c += 1
            c = 0; first = (joint // 2) if r % 2 else joint
            while c < w:
                if (c, r) in skip: c += 1; first = joint; continue
                run = 0
                while c + run < w and (c + run, r) not in skip and run < first: run += 1
                first = joint; k = tone if rnd.randrange(every) == 0 else col
                up = bool(boss) and run > 1 and rnd.randrange(boss) == 0
                while run:
                    n, i = next((n, i) for n, i in ((6, "69729"), (4, "87079"), (3, "26603"), (2, "3068b"), (1, "3069b")) if n <= run)
                    if up and n > 1:
                        self.turn({6: "3795", 4: "3020", 3: "3021", 2: "3022"}[n], k, "front", "up", x + c, y - .4, hh)
                        self.turn(i, k, "front", "up", x + c, y - .8, hh); c += n; run -= n; continue
                    if n == 1: self.turn(i, k, "front", "left", x + c, y - .4, hh)
                    else: self.turn(i, k, "front", "up", x + c, y - .4, hh)
                    c += n; run -= n

    # ---- looking and checking ---------------------------------------------------------------------------------
    def report(self, limit=12):
        """What is wrong, by name and place: colliding pairs, loose groups, studs that nearly meet their hole (checks/nearly.py). Counts as check() does: an interlock (a peg in a
        hollow stud, a clip on a bar) is named apart and is a joint, not a collision."""
        names = {}
        for n, p in self.m.names.items():
            names.setdefault((p.content.ldraw_id, tuple(round(float(v), 2) for v in _studs(p.center))), n)
        def nm(p):
            c = tuple(round(float(v), 2) for v in _studs(p.center))
            return f"{names.get((p.content.ldraw_id, c), '?')} {p.content.ldraw_id} at {_kit(p.center)}"
        col, inter, comps = self._state(); lost = self.not_read(); tiles, cells = self._old_height(), self._old_cells()
        if lost: print("  " + _kit_read().said(lost, "the files brought in"))
        for a, b in col[:limit]: print("  COLLIDES:", nm(a), "|", nm(b))
        for a, b in inter[:limit]: print("  INTERLOCK (a joint, allowed):", nm(a), "|", nm(b))
        for c in comps[1:limit + 1]: print(f"  LOOSE group of {len(c)}:", nm(c[0]))
        from checks import nearly
        for f, n in nearly.alike(nearly.find(self.m, comps))[:limit]: print("  NEARLY:", nearly.say(f, nm) + (f". {n} places like this" if n > 1 else ""))
        res = {"ok": len(comps) == 1 and not col, "parts": self.m.brick_count, "pieces": len(comps), "collisions": len(col)}
        if inter: res["interlocks"] = len(inter)
        from checks import interlock; passed = interlock.let_pass(self.m)
        if passed: res["let_pass"] = len(passed); print(f"  LET PASS: {len(passed)} overlaps, a known fault of the drawing (K-DRAWN), not counted. First:", nm(passed[0][0]), "|", nm(passed[0][1]))
        known = interlock.known(self.m)
        if known: res["known"] = known; print("  KNOWN PLACES (the drawings overlap, real parts hold; K-KNOWN), not counted:", ", ".join(f"{k} x{n}" for k, n in known.items()))
        if lost: res.update(ok=False, not_read=sum(lost.values()))
        if tiles: res["old_height"] = tiles
        if cells: res["old_cell"] = cells
        lo, hi = self.m.bounding_box
        res["box"] = [_kit(lo), _kit(hi)]; res["bare_studs"] = self.bare()
        print(res); return res

    def way_in(self, names, before=None, first=True):
        """Can this block be put in place? names = its parts; before = the names of what stands when it goes in (default: all the rest).
        Prints the free way out, or what is in the way and after how much lift; returns the rows of checks.wayin.way_in()."""
        import checks; from checks import wayin
        m = checks.Model(self.m); at = {id(p): i for i, p in enumerate(m.P)}; no = lambda ns: [at[id(self._placed(n))] for n in ns]
        rows = wayin.way_in(m, no(names), None if before is None else no(before), first); print("  WAY IN " + wayin.text(m, rows)); return rows

    def bare(self, below=None):
        """Number of studs that show (free, pointing up or to the viewer). Studs in the top bed plane are not counted."""
        top = max(float(p.alignment_box[1].z) * 3 if hasattr(p, "alignment_box") else 0 for p in self.m.flattened_placements)
        n = 0
        used = self.m._mating.connectors
        for p in self.m.flattened_placements:
            for c in p.connectors:
                if c.type.name in ("stud", "open_stud") and c not in used:
                    if float(c.axis.z) > .7 and float(c.position.z) * 3 < top - .5 or float(c.axis.y) < -.7: n += 1
        return n

    def look(self, out="look.png", az=0, el=8, pps=16, crop=None, eyes=False):
        f = out.rsplit(".", 1)[0] + ".view.ldr"; open(f, "w").write(self.ldraw())
        cmd = [sys.executable, REND, f, out, "--pps", str(pps), "--ss", "2", "--az", str(az), "--el", str(el)]
        if crop: cmd += ["--crop", ",".join(map(str, crop))]
        subprocess.run(cmd, capture_output=True); return out

    def publish(self, change):
        """Check the slice against its box in GRID.json and, if clean, hand it to the assembly. `change` = one short line."""
        W = workspace()
        g = json.load(open(os.path.join(W, "GRID.json")))["slices"][self.title]
        res = self.report(); (x0, y0, h0), (x1, y1, h1) = res["box"]; b = g["box"]; over = []
        for k, v, w_, s in (("x", x0, b[0], -1), ("x", x1, b[1], 1), ("y", y0, b[2], -1), ("y", y1, b[3], 1), ("h", h0, b[4], -1), ("h", h1, b[5] + .6, 1)):
            if (v - w_) * s > 0.06: over.append(f"{k} reaches {v}, limit {w_}")
        if over: print("  OUT OF THE BOX:", "; ".join(over))
        if not res["ok"] or over:
            print("NOT PUBLISHED"); return False
        d = os.path.join(W, "published"); os.makedirs(d, exist_ok=True)
        n = 1 + max([int(re.search(r"-v(\d+)\.ldr$", f).group(1)) for f in os.listdir(d) if re.match(re.escape(self.title) + r"-v\d+\.ldr$", f)] or [0])
        f = os.path.join(d, f"{self.title}-v{n:03d}.ldr"); open(f, "w").write(self.ldraw())
        tmp = os.path.join(d, f".{self.title}.tmp"); open(tmp, "w").write(self.ldraw()); os.replace(tmp, os.path.join(d, f"{self.title}.ldr"))
        os.makedirs(os.path.join(W, "state"), exist_ok=True)
        with open(os.path.join(W, "state", "CHANGES.txt"), "a") as fh:
            fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} | {self.title} v{n} | {res['parts']} parts | bare {res['bare_studs']} | {change}\n")
        print(f"PUBLISHED {self.title} v{n}, {res['parts']} parts"); return True


def lugs(length, tol=0.01):
    """[(dx, dh, degrees), ...]: where the second lug of a ready line may stand, dx studs across (in halves) and dh plates up from the
    first. `length` in studs between the line's END STUDS (string 75924, "21L": 20). Within `tol` both ends hold; over it one may be lost."""
    out = []
    for k in range(int(2 * length) + 1):
        dh = round(math.sqrt(length ** 2 - (k / 2) ** 2) / .4)
        if abs(math.hypot(k / 2, dh * .4) - length) <= tol:
            out.append((k / 2, dh, round(math.degrees(math.atan2(dh * .4, k / 2)), 1)))
    return out


def slants(angle, length=12, count=5):
    """[(degrees, across, up, along, miss), ...], nearest to `angle` first: two side studs of a wall, `across` studs apart on the level and `up` plates in height, for a bar whose
    stud holes lie `along` studs apart (halves: a jumper), not longer than `length`. miss in LDU: up to 0.2 both studs hold; up to 0.4 only a bar placed by its middle."""
    out = []
    for a in range(1, int(2 * length) + 1):
        for h in range(1, int(length / .4) + 1):
            far = math.hypot(a / 2, h * .4); n = round(2 * far) / 2
            if n <= length and abs(far - n) * 20 <= .4: out.append((round(math.degrees(math.atan2(h * .4, a / 2)), 2), a / 2, h, n, round((far - n) * 20, 2)))
    return sorted(out, key=lambda r: (abs(r[0] - angle), r[3]))[:count]


def _pos(t):
    return _studs(t) if hasattr(t, "to_stud_units") else (float(t.x), float(t.y), float(t.z))


def axis_rot(ax, deg):
    x, y, z = vec(ax); a = math.radians(deg); c, s = math.cos(a), math.sin(a); t = 1 - c
    return [[t*x*x+c, t*x*y-s*z, t*x*z+s*y], [t*x*y+s*z, t*y*y+c, t*y*z-s*x], [t*x*z-s*y, t*y*z+s*x, t*z*z+c]]
