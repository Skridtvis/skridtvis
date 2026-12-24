"""The kit: pose-first placing on BrickWright (the bricklayer-sdk package).

The designer says WHAT part, roughly WHERE and pointing WHICH WAY.
The robot finds the legal connection (stud, clip on bar, hinge, ball), the angle and
the slide, through a chain of small joint parts if asked, and refuses collisions.
A part is never placed anywhere but on a real connector of a part already placed.

Coordinates of the kit: x, y in studs (x = right, y = back, as seen by someone looking at the front), h in PLATES (up; 3 plates = 1 brick,
1 plate = 0.4 stud). Directions are plain geometric vectors (x, y, up).
"""
from __future__ import annotations
import math, os, re, subprocess, sys, warnings, itertools, json, collections
import bricklayer as bl
if os.path.dirname(os.path.abspath(__file__)) not in sys.path: sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import old_cells
import axle_tips, no_area, own_places, figure_joints, grid_cells  # a bevelled axle holds up to its tip; a face without area is no surface; a few connectors stand where the shape has them; a minifigure's joints hold; before the first part is read; a grid cell starts from the part's own studs
from bricklayer.geometry.connections import mating_rule, Connector, JointKind, Mounting, connectors_mate
from bricklayer.modeling.placement import connect_placement
from bricklayer.ldraw import partdata
from bricklayer.ldraw.conversion import format_ldu, pose_to_ldraw
from bricklayer.ldraw.colors import format_color_code

warnings.simplefilter("ignore")
HERE = os.path.dirname(os.path.abspath(__file__))
REND = os.path.join(HERE, "render", "render.py")
STUDLIKE = {"stud", "open_stud", "antistud", "tube", "post"}
PL = 0.4  # one plate in studs
OLD_MARK = "0 // kit: OLD CELL "  # + how the next part, one of old_cells.OLD, was set (base, cell, centre, point): written by ldraw(), read by include()


def _line(p):
    """The LDraw line of a placed part, as ldraw() writes it."""
    c = p.content; rot, tr = pose_to_ldraw(partdata.record(c.ldraw_id).ldraw_pose(p.pose))
    return "1 %s %s %s %s.dat" % (format_color_code(c.color.ldraw_id), " ".join(format_ldu(v) for v in tr.tolist()), " ".join(format_ldu(v) for v in rot.flatten().tolist()), c.ldraw_id)


def old_marks(path):
    """{part line: [how, ...]} of the parts an LDraw file written by ldraw() marks with OLD_MARK; {} for any other file."""
    out = {}; how = None
    for l in open(path, encoding="utf-8", errors="replace"):
        l = l.rstrip("\r\n")
        if l.startswith(OLD_MARK): how = l[len(OLD_MARK):].strip(); continue
        if how and l.startswith("1 "): out.setdefault(l.strip(), []).append(how)
        how = None if l.strip() else how
    return out
HINGE_FIRST = 0.35  # studs, the error in aim included; less than a plate (0.4), so a `near` that is exactly one plate from the hinge's place still means that place
PANE = {"pane_tab": "frame_slot", "frame_slot": "pane_tab"}  # a lattice (92589, 5032) has bars too, and they came first
REUSE = {"bar": 0.45, "axle": 0.45}  # a connector this long (half length, studs) may take a second part: two clips, two wheels


def _interlock():
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    from checks import interlock
    return interlock


def _kit_read():
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import kit_read
    return kit_read


def _pictures():
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import kit_pictures
    return kit_pictures


# Colours the SDK's colour list lacks or numbers wrongly, checked against LDConfig.ldr of the LDraw library:
# name -> (LDraw code, value, LDraw name). The SDK has PEARL_TITANIUM as 87, which LDConfig calls Metallic_Dark_Grey;
# it has no Flat Silver (LDraw 315; 179 is Pearl_Silver) and no Pearl Dark Grey (LDraw 148).
COLOUR_FIX = {
    "FLAT_SILVER": (315, "8C8C8C", "Flat_Silver"),
    "PEARL_DARK_GRAY": (148, "484D48", "Pearl_Dark_Grey"), "PEARL_DARK_GREY": (148, "484D48", "Pearl_Dark_Grey"),
    "PEARL_TITANIUM": (316, "3E3C39", "Titanium_Metallic"), "TITANIUM_METALLIC": (316, "3E3C39", "Titanium_Metallic"),
    "METALLIC_DARK_GRAY": (87, "3E3C39", "Metallic_Dark_Grey"), "METALLIC_DARK_GREY": (87, "3E3C39", "Metallic_Dark_Grey"),
}


def _ldconfig(which):
    """(code, value, name) of a colour NAME or number in the LDraw library's LDConfig.ldr, or None."""
    f = _kit_read().ldconfig()
    if not f:
        return None
    want = str(which).upper().replace(" ", "_").replace("GRAY", "GREY")
    for l in open(f, errors="replace"):
        t = l.split()
        if len(t) > 6 and t[1] == "!COLOUR" and want in (t[2].upper().replace("GRAY", "GREY"), t[t.index("CODE") + 1]):
            return int(t[t.index("CODE") + 1]), t[t.index("VALUE") + 1].lstrip("#"), t[2]
    return None


# Numbers often typed for another colour. A hint, printed once a run for each; nothing is changed and no check looks at it.
BARE = {"40": 'Trans-Brown, not dark glass. Write "trans_black" for dark glass, "trans_brown" if the brown is meant',
        "179": 'Pearl_Silver, not Flat Silver. Write "flat_silver" or "pearl_silver"'}
BARE_SAID = set()


def color(c, hint=True):
    """A colour by kit name ("dark_bluish_gray", "flat silver"), LDraw code (int) or SDK colour. hint=False: the number comes from a file."""
    from bricklayer.ldraw.colors import LDrawColor
    if hint and isinstance(c, (str, int)) and str(c) in BARE and str(c) not in BARE_SAID:
        BARE_SAID.add(str(c)); print(f"  COLOUR {c}: LDraw {c} is {BARE[str(c)]}")
    if isinstance(c, bl.Color) and c.name in COLOUR_FIX:
        c = c.name
    if not isinstance(c, (str, int)):
        return c
    if isinstance(c, int):
        for k in bl.Color:
            if k.ldraw_id == c and k.name not in COLOUR_FIX:
                return k
        for code, rgb, nm in COLOUR_FIX.values():
            if code == c:
                return LDrawColor(code, rgb, nm.replace("_", " "))
        hit = _ldconfig(c)
        return LDrawColor(c, hit[1], hit[2].replace("_", " ")) if hit else LDrawColor(c)
    key = c.upper().replace(" ", "_")
    if key in COLOUR_FIX:
        code, rgb, nm = COLOUR_FIX[key]
        return LDrawColor(code, rgb, nm.replace("_", " "))
    if key in bl.Color.__members__:
        return bl.Color[key]
    hit = _ldconfig(c)
    if hit:
        return LDrawColor(hit[0], hit[1], hit[2].replace("_", " "))
    raise KeyError(f"colour {c!r}: not a kit colour name and not in LDConfig.ldr (set LDRAW_DIR); give the LDraw code as a number")


def el(part, col="light_bluish_gray"):
    return part if not isinstance(part, str) else bl.Element(part, color(col))


INVERTED = re.compile(r"Tile\b(?!.*Pattern - ).*\bInverted\b")  # 11203, 3395, 35459, 3567, 83496, their prints and stickers


def _upturned(e):
    """True for an inverted tile. Its grid box has no height and lies at its TOP, where its studs stand: put() and base() count from its underside, one plate lower."""
    return isinstance(e, bl.Element) and bool(INVERTED.match(e.spec.name)) and float(e.alignment_box[1].z) - float(e.alignment_box[0].z) < .1


def _hinge(kind):
    """The other half of a hinge's half, else None: the data's own hinges, the pairs of ours that a door or a gate turns on, and the seat of a pane in its frame."""
    if kind in PANE:
        return PANE[kind]
    name, _, end = kind.rpartition("_")
    return name + ("_on" if end == "in" else "_in") if kind.startswith("hinge_") or name in own_places.HINGES else None


def _studs(p):  # bl Position -> uniform studs tuple
    v = p.to_stud_units()
    return (float(v.x), float(v.y), float(v.z))


def _kit(p):  # bl Position -> kit coords (x, y, plates)
    return (round(float(p.x), 2), round(float(p.y), 2), round(float(p.z) * 3, 2))


def _from_kit(t):  # kit (x, y, plates) -> uniform studs
    return (float(t[0]), float(t[1]), float(t[2]) * PL)


def _norm(v):
    n = math.sqrt(sum(a * a for a in v)) or 1.0
    return tuple(a / n for a in v)


def _dist(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


LOCAL = {"up": bl.Vec3(0, 0, 1), "down": bl.Vec3(0, 0, -1), "left": bl.Vec3(-1, 0, 0), "right": bl.Vec3(1, 0, 0),  # left and right as seen from the front, as slicekit.DIRS
         "back": bl.Vec3(0, 1, 0), "front": bl.Vec3(0, -1, 0)}


def _hollow(c, conns):
    """Whether c is the grip inside a hollow stud: the data gives every hollow stud a "clip" for a bar beside its "open_stud"."""
    return c.type.name == "clip" and any(o.type.name == "open_stud" and _dist(_studs(o.position), _studs(c.position)) < 0.32 for o in conns)


def _ordered(conns):
    """Connectors in a fixed order: by kind, position, direction."""
    def key(c):
        ax = getattr(c, "axis", None)
        return (c.type.name, tuple(round(float(v), 3) for v in _kit(c.position)),
                tuple(round(float(getattr(ax, k)), 3) for k in "xyz") if ax is not None else (), round(float(getattr(c, "length", 0) or 0), 3))
    return sorted(conns, key=key)

class Robot:
    def __init__(self, title="model"):
        self._tiles = []  # the inverted tiles set by base() and put(), for _old_height()
        self._how = {}  # name -> how a part of old_cells.OLD was placed ("cell", "centre", "point"), for _old_cells()
        self.m = bl.LegoBuild()
        self.title = title
        self.log = []  # one line per placement: how it is held
        self._n = 0
        self._lost = {}  # what an included file held and the kit could not read

    # ---------------------------------------------------------------- basics
    def _name(self, name, part):
        if name:
            return name
        self._n += 1
        pid = part.ldraw_id if isinstance(part, bl.Element) else "sub"
        return f"p{self._n}_{pid}"

    def base(self, part, col="light_bluish_gray", at=(0, 0, 0), rot=0, name=None):
        """First part (or any grid part): alignment-box front-left corner (smallest x and y) at (x, y, plates), quarter turns rot. An inverted tile too lies with its underside at the h given."""
        e = el(part, col); up1 = _upturned(e)
        name = self._name(name, e)
        self.m.add(e, (at[0], at[1], (at[2] + up1) / 3), bl.Rotation(rot % 4), name=name)
        if up1: self._tiles.append(name)
        self._mark(name, e, "base")
        self.log.append(f"{name}: base at {at}")
        return name

    def stack(self, part, col, on, dx=0, dy=0, dh=0, rot=0, name=None, center=False):
        """Grid stack on top of `on` (studs up). dx, dy in studs from on's front-left corner (smallest x and y), dh extra plates.
        center=True: from its middle, the new part's middle on it. Where that lies half a stud off the studs, as a 1 x 1 on a 2 x 2 plate does, the part goes
        half a stud towards that corner; where it fits as it is, as on the one stud of a cone or a jumper, it stays in the middle."""
        e = el(part, col)
        name = self._name(name, e)
        a = bl.Anchor.CENTER if center else bl.Anchor.FRONT_RIGHT
        if isinstance(on, str):
            self._placed(on)
        n0 = self._ncoll(); c0 = len(self.m.connected_components)
        p = self.m.stack(e, on, (dx, dy, dh / 3), bl.Rotation(rot % 4), a, a, name=name)
        fault = lambda: "collides" if self._ncoll() > n0 else ("touches no connector" if len(self.m.connected_components) > max(c0, 1) and not self._holds_known(self.m.named(name)) else None)
        off = self._half_off_middle(p, on, dx, dy) if center else (0, 0)
        if any(off):  # BrickWright rounds the middle of an even footprint to a whole stud: first the true one
            t = p.pose.translation; self.m.remove(name)
            self.m.add_raw(e, bl.Pose(rotation=p.pose.rotation, translation=bl.Position(float(t.x) + off[0], float(t.y) + off[1], t.z)), name=name)
            if fault() is None:
                off = (0, 0)
            else:
                self.m.remove(name); self.m.add_raw(e, p.pose, name=name)
        bad = fault()
        if bad:
            self.m.remove(name)
            raise ValueError(f"stack {name}: {bad}")
        self.log.append(f"{name}: stacked on {on}")
        return name

    def _half_off_middle(self, p, on, dx, dy):
        """(x, y) from the middle of the just stacked p to the middle of `on` moved by dx, dy: 0 or half a stud each."""
        host = self._placed(on) if isinstance(on, str) else on
        mid = lambda q: [(float(getattr(a, k)) + float(getattr(b, k))) / 2 for k in "xy" for a, b in [[q.pose.apply(v) for v in q.content.alignment_box]]]
        return tuple(round(2 * (h + d - m)) / 2 for h, d, m in zip(mid(host), (dx, dy), mid(p)))

    def _placed(self, name):
        """The placed part of this name. ValueError when there is none, as for every other refusal: a wrapper round attach() that
        catches ValueError then also catches the calls that build on a part refused before."""
        try:
            return self.m.named(name)
        except (KeyError, TypeError):  # TypeError: a list of hosts that holds None
            raise ValueError(f"no part named {name!r} is placed: the call that should have placed it was refused, it was removed, "
                             f"or the name is misspelt") from None

    def _belongs(self, leaf, placement):
        if isinstance(placement.content, bl.Element):
            return leaf.content is placement.content and leaf.pose == placement.pose
        lo, hi = placement.bounding_box
        c = leaf.center
        return lo.x - 1e-6 <= c.x <= hi.x + 1e-6 and lo.y - 1e-6 <= c.y <= hi.y + 1e-6 and lo.z - 1e-6 <= c.z <= hi.z + 1e-6

    def _ncoll(self):
        """Colliding pairs that are real: an overlap that is a clip on a bar or a pin in a hole (an interlock,
        see checks/interlock.py) does not count."""
        cols = self.m.colliding_placements
        if not cols:
            return 0
        il = _interlock()
        return sum(1 for a, b in cols if not il.explained(a, b))

    # ---------------------------------------------------------------- queries
    def free(self, hosts=None, types=None):
        """Free connectors [(host_name, connector)] of the named hosts (default: all)."""
        used = self.m._mating.connectors
        names = self.m.names
        out = []
        sel = names.items() if hosts is None else [(h, self._placed(h)) for h in ([hosts] if isinstance(hosts, str) else hosts)]
        for n, p in sel:
            for c in self._conns(p):
                if c in used and not float(c.length) >= REUSE.get(c.type.name, 1e9):
                    continue  # a long bar or axle can take a second part; the collision check keeps them apart
                if types and c.type.name not in types:
                    continue
                out.append((n, c))
        return out

    def _conns(self, p):
        # The SDK hands connectors out as a frozenset, whose order changes with the hash seed and with memory layout.
        # Equal-scoring poses are tried in this order, so it is fixed here: without it the same script gives
        # different models from run to run.
        if isinstance(p.content, bl.Element):
            return _ordered(p.connectors)
        # sub-model: world connectors of its leaves that belong to it
        return [c for leaf in self.m.flattened_placements if self._belongs(leaf, p) for c in _ordered(leaf.connectors)]

    def show_free(self, hosts=None, types=None):
        for n, c in self.free(hosts, types):
            ax = tuple(round(float(a), 2) for a in (c.axis.x, c.axis.y, c.axis.z))
            print(f"  {n:22s} {c.type.name:12s} at {_kit(c.position)} axis {ax} len {float(c.length):.2f}")

    def where(self, name):
        p = self._placed(name)
        lo, hi = p.bounding_box
        return {"center": _kit(p.center), "min": _kit(lo), "max": _kit(hi)}

    def describe(self):
        for n, p in self.m.names.items():
            c = p.content
            what = f"{c.ldraw_id} {c.spec.name} [{c.color.name if hasattr(c.color,'name') else c.color}]" if isinstance(c, bl.Element) else f"sub-assembly of {c.brick_count} parts"
            w = self.where(n)
            print(f"{n:24s} {what[:60]:60s} center {w['center']} box {w['min']}..{w['max']}")

    # ---------------------------------------------------------------- the core: pose-first attach
    def _mountings(self, joint, sc, hc, step, slides, flips, swings):
        both_stud = sc.type.name in STUDLIKE and hc.type.name in STUDLIKE
        if slides is None:  # automatic: every quarter stud the grip allows, 0 first
            lim = max(0.0, max(float(sc.length), 0.2) + max(float(hc.length), 0.2) - 0.2)
            n = min(int(lim / 0.25 + 1e-6), 8)
            slides = [0.0] + [sgn * 0.25 * k for k in range(1, n + 1) for sgn in (1, -1)]
            # the slide that centres the two connectors on each other, when the quarter steps miss it
            # (a pin's half is 0.45 long, a hole 0.5: without this a pin through two holes always collides)
            d = round(abs(float(hc.length) - float(sc.length)), 3)
            if d > 1e-3 and abs(d / 0.25 - round(d / 0.25)) > 1e-3 and d <= lim:
                slides += [d, -d]
        if joint is JointKind.FIXED:
            return [None]
        if joint is JointKind.PRISMATIC:
            return [Mounting(offset=o) for o in slides]
        if joint is JointKind.BALL:
            sw = swings if swings is not None else (-40, -20, 0, 20, 40)
            st = step or 45
            return [Mounting(swing_x=a, swing_y=b, angle=t) for a in sw for b in sw for t in range(0, 360, st)]
        st = step or (90 if both_stud else 22.5 if hc.type.name.startswith("hinge_2_") else 15)  # the click hinges' teeth: every 22.5
        angs = [a for a in _frange(0, 360, st)]
        if joint is JointKind.REVOLUTE:
            fl = (False,) if both_stud or flips is None else flips
            return [Mounting(angle=a, flip=f) for a in angs for f in fl]
        fl = flips if flips is not None else (False, True)
        return [Mounting(angle=a, flip=f, offset=o) for a in angs for f in fl for o in slides]

    def _candidates(self, content, hosts, near, radius, src, host_types, step, slides, flips, swings):
        hostc = self.free(hosts, host_types)
        if near is not None:
            hostc = [(n, c) for n, c in hostc if _dist(_studs(c.position), near) <= radius]
        srcc = [c for c in _ordered(content.connectors) if (not src or c.type.name in src)]
        if getattr(self, "_pick", None) is not None:
            allc = sorted(content.connectors, key=lambda c: (c.type.name, tuple(_kit(c.position))))
            want = [allc[i] for i in ([self._pick] if isinstance(self._pick, int) else self._pick)]
            srcc = [c for c in srcc if any(c is w for w in want)]
        for hn, hc in hostc:
            for sc in srcc:
                rule = mating_rule(sc.type, hc.type)
                if rule is None:
                    continue
                for mt in self._mountings(rule.joint, sc, hc, step, slides, flips, swings):
                    try:
                        pl = connect_placement(content, connector=sc, to=hc, mounting=mt)
                    except ValueError:
                        continue
                    if rule.joint in (JointKind.CYLINDRICAL, JointKind.PRISMATIC) and mt and mt.offset:
                        if not connectors_mate(sc.transformed(pl.pose), hc):
                            continue
                    yield pl, hn, hc, sc, rule.joint, mt

    @staticmethod
    def _cos(pl, k, v):
        d = pl.pose.rotation @ (LOCAL[k] if isinstance(k, str) else bl.Vec3(*k))
        t = _norm(v)
        return float(d.x) * t[0] + float(d.y) * t[1] + float(d.z) * t[2]

    @staticmethod
    def _score(pl, near, aim, w_aim):
        s = 0.0
        if near is not None:
            s += _dist(_studs(pl.center), near)
        if aim:
            R = pl.pose.rotation
            for k, v in aim.items():
                loc = LOCAL[k] if isinstance(k, str) else bl.Vec3(*k)
                d = R @ loc
                t = _norm(v)
                cosv = float(d.x) * t[0] + float(d.y) * t[1] + float(d.z) * t[2]
                s += w_aim * (1.0 - cosv)
        return s

    _deciding = False

    def _by_hinge(self, part, content, on, near, aim, how):
        """The hinges of the new part when attach is to use them, else None: the host has the other half free, a place on it is free of
        collisions, and it misses near and aim by no more than HINGE_FIRST more than the best place of any other joint. Without near and
        aim nothing speaks for another place, and the hinge is taken wherever it is free."""
        mine = {c.type.name for c in content.connectors if _hinge(c.type.name)}
        if self._deciding or not mine or not self.free(on, {_hinge(n) for n in mine}):
            return None
        rest = {c.type.name for c in content.connectors} - mine
        self._deciding = True  # the two searches below decide; neither asks again
        try:
            return self._nearest_kind(part, on, near, aim, how, mine, rest)
        finally:
            self._deciding = False

    def _nearest_kind(self, part, on, near, aim, how, mine, rest):
        try:
            by = self.attach(part, on=on, near=near, aim=aim, src=mine, dry=True, **how)[0]
        except ValueError:
            return None
        if rest and (near is not None or aim):
            try:
                if self.attach(part, on=on, near=near, aim=aim, src=rest, dry=True, **how)[0] < by - HINGE_FIRST:
                    return None
            except ValueError:
                pass
        return mine

    def attach(self, part, col="light_bluish_gray", on=None, near=None, aim=None, *, src=None, host_types=None,
               step=None, slides=None, flips=None, swings=None, radius=3.0, w_aim=2.0, name=None, tries=60,
               max_err=None, dry=False, must=None, must_deg=20.0, src_pick=None):
        """Place `part` on a free connector of `on` (name, list of names, or None = anything).

        near = (x, y, plates): where the part's CENTER should end up.
        aim  = {"up": (dx, dy, dz), "front": (...)}: where the part's own up / front / left / back / right / down
               should point in the world. Any direction, any angle. A part's left is at its smaller x at rot 0.
        src / host_types = connector kinds to use on the new part / on the host ("clip", "bar", "stud", "antistud", ...).
        step = angle step in degrees for turning joints (default 90 on studs, 22.5 on click hinges, 15 on clips, bars, other hinges).
               A hinge at any angle: swing().
        slides = slide positions along a bar, in studs, e.g. (-0.5, 0, 0.5).
        When the new part and the host both have a hinge (or are a pane and its frame) and no joint is named (src, host_types, src_pick; slides and swings
        name one too, a bar or a ball), the hinge is taken, unless another joint comes nearer to what near and aim ask by more
        than HINGE_FIRST. See _by_hinge.
        The best legal, collision-free pose is placed. Returns the name. Raises ValueError if none.
        """
        content = el(part, col)
        if not src and not host_types and src_pick is None and slides is None and swings is None:
            src = self._by_hinge(part, content, on, near, aim, dict(step=step, flips=flips, radius=radius, w_aim=w_aim,
                                                                   tries=tries, max_err=max_err, must=must, must_deg=must_deg))
        near_s = _from_kit(near) if near is not None else None
        cands = []
        cosmin = math.cos(math.radians(must_deg))
        skipped = 0
        for i in [] if src_pick is None else [src_pick] if isinstance(src_pick, int) else src_pick:
            if not 0 <= i < len(content.connectors):  # Python alone would take -1 as the last connector
                raise ValueError(f"attach {part}: the part has no connector number {i}: it has {len(content.connectors)}, "
                                 f"counted from 0; part(\"{content.ldraw_id if isinstance(content, bl.Element) else part}\") lists them")
        self._pick = src_pick  # number(s) of the new part's connector as part("id") lists them, from 0
        for pl, hn, hc, sc, joint, mt in self._candidates(content, on, near_s, radius, src, host_types, step, slides, flips, swings):
            if must and any(self._cos(pl, k, v) < cosmin for k, v in must.items()):
                skipped += 1
                continue  # must = like aim, but a hard condition (within must_deg degrees)
            cands.append((self._score(pl, near_s, aim, w_aim), len(cands), pl, hn, hc, sc, joint, mt))
        self._pick = None
        if not cands and skipped:
            raise ValueError(f"attach {part}: {skipped} poses on {on}, none meets must={must} within {must_deg:g} degrees")
        if not cands:
            raise ValueError(f"attach {part}: no free compatible connector on {on} within {radius} studs of {near} "
                             f"(radius is counted from `near` to the HOST's connector; the centre of a long part is far from its joint: raise radius, or check host_types)")
        cands.sort(key=lambda t: t[:2])
        name = self._name(name, content)
        if max_err is not None and cands[0][0] > max_err:
            raise ValueError(f"attach {part}: no pose near the asked place: the best of {len(cands)} poses on {on} is {cands[0][0]:.2f} off "
                             f"(studs, with the aim error), max_err allows {max_err:g}. Nothing was hit: move `near`, take another host or joint part, or raise max_err")
        n0 = self._ncoll(); raw0 = len(self.m.colliding_placements)
        seen = set()
        tried = 0
        hits = set()
        over = False
        for sc_, _, pl, hn, hc, sc, joint, mt in cands:
            key = _posekey(pl.pose)
            if key in seen:
                continue
            seen.add(key)
            if max_err is not None and sc_ > max_err:
                over = True; seen.discard(key)  # not tried: the search past max_err below begins with it
                break
            tried += 1
            if tried > tries:
                break
            self.m.add_raw(content, pl.pose, name=name)
            if self._ncoll() > n0:
                if tried <= 3:
                    hits.update(self._hit_names(name))
                self.m.remove(name)
                continue
            if mt and len(self.m.colliding_placements) > raw0 and (_hollow(hc, self._conns(self._placed(hn))) or _hollow(sc, content.connectors)):
                sc_, pl, mt = self._clear(content, name, raw0, (sc_, pl, hc, sc, mt), cands, max_err)  # a peg in a hollow stud, overlapping
            if dry:
                self.m.remove(name)
                return sc_, hn, sc.type.name, hc.type.name, mt
            how = f"{sc.type.name} on {hn}'s {hc.type.name} ({joint.name.lower()}"
            if mt:
                how += f", angle {mt.angle:g}" + (", flipped" if mt.flip else "") + (f", slide {mt.offset:g}" if mt.offset else "")
                if joint is JointKind.BALL:
                    how += f", swing {mt.swing_x:g}/{mt.swing_y:g}"
            how += f"), off target by {sc_:.2f}"
            self.log.append(f"{name}: {how}")
            self.last = {"name": name, "err": sc_, "host": hn, "joint": joint.name, "mount": mt}
            return name
        more = ""
        if over:  # stopped at max_err: name the nearest pose past it that hits nothing (an animal's flank: a 24309 thin end down on a 22885, 0.61 off, max_err 0.6)
            n = 0
            for sc_, _, pl, *_ in cands:
                key = _posekey(pl.pose)
                if sc_ <= max_err or key in seen:
                    continue
                seen.add(key); n += 1
                self.m.add_raw(content, pl.pose, name=name); clear = self._ncoll() <= n0; self.m.remove(name)
                if clear:
                    more = (f". Past max_err a pose hits nothing: {sc_:.2f} off, its centre at {_kit(pl.center)}: move `near` there (the centre of a part turned sideways is"
                            f" its box's, often a plate or two from where its studs meet), or raise max_err to {math.ceil(sc_ * 100) / 100:g}")
                    break
                if n >= tries:
                    break
        own = f" (its host {on} among them: those poses run into the host itself)" if isinstance(on, str) and on in hits else ""
        raise ValueError(f"attach {part}: {len(cands)} poses on {on}, every one of the best {tried} collides or is too far (best error {cands[0][0]:.2f}); the nearest poses hit: {sorted(hits) or 'parts the kit cannot name'}{own}{more}")

    def swing(self, part, col="light_bluish_gray", on=None, angle=0, toward=None, name=None):
        """The second half of a hinge on its first half `on`, opened by `angle` degrees, any angle (click hinges: only every 22.5). 0 = the two
        halves in line (or lid on base), as they lie on the grid. Most hinges open one way only: swing() takes the free way; when
        both are free, the one that brings the part nearer to the direction `toward` (x, y, up); a line says so when that side is closed. Refused when the halves hit, with the
        free range in words. The log names the pivot. r.swing("2430", "red", on="base", angle=45)"""
        if abs(angle) > 180:
            raise ValueError(f"swing {part}: {angle:g} degrees; 0 (in line) to 180")
        content = el(part, col); host = self._placed(on); ways = []
        hinged = lambda cs: [c for c in cs if c.type.name.startswith("hinge")]
        for sc in hinged(_ordered(content.connectors)):
            for hc in hinged(self._conns(host)):
                if mating_rule(sc.type, hc.type) is not None:
                    ways.append((sc, hc))
        if not ways:
            raise ValueError(f"swing {part}: it and {on} are no two halves of one hinge; part() lists the hinge kinds (hinge_39_in takes hinge_39_on)")
        ways = [w for w in ways if w[1] not in self.m._mating.connectors]
        if not ways:
            raise ValueError(f"swing {part}: the hinge of {on} holds a part already")
        sc, hc = ways[0]; pl = lambda a, f: connect_placement(content, connector=sc, to=hc, mounting=Mounting(angle=a % 360, flip=f))
        top = host.pose.rotation @ LOCAL["up"]; tops = lambda p: sum(float(getattr(top, k)) * float(getattr(p.pose.rotation @ LOCAL["up"], k)) for k in "xyz")
        # in line: tops alike, and of those the pose that reaches farthest from the host
        zero, flip = max(((a, f) for a in (0, 90, 180, 270) for f in (False, True)), key=lambda t: (round(tops(pl(*t)), 3), round(_dist(_studs(pl(*t).center), _studs(host.center)), 3)))
        most = FLUSH.get(frozenset((content.ldraw_id, getattr(host.content, "ldraw_id", None))), 180)
        def hits(a):
            from bricklayer.geometry.collision import colliding_pairs
            if abs(a) > most + 1e-6: return True
            p = pl(zero + a, flip)
            return any(colliding_pairs([leaf.collision_body, p.collision_body]) and not _interlock().explained(leaf, p) for leaf in self.m.flattened_placements if self._belongs(leaf, host))
        pivot = _kit(hc.position); click = _interlock().clicks(hc)
        if click:  # its teeth hold only there, though a little beside a click, and past the last one, nothing hits
            at = [i * 22.5 for i in range(9) if not (hits(i * 22.5) and hits(-i * 22.5))]
            if min((abs(abs(angle) - a) for a in at), default=1) > 0.01:
                near = sorted(sorted(at, key=lambda a: abs(abs(angle) - a))[:2])
                raise ValueError(f"swing {part} on {on}: {angle:g} degrees is no click of this hinge: it holds every 22.5 degrees, free from {at[0]:g} to {at[-1]:g}; nearest: {' and '.join(f'{a:g}' for a in near)}" if at
                                 else f"swing {part} on {on}: the halves hit each other at every click")
        both = [a for a in dict.fromkeys((angle, -angle)) if not hits(a)]
        if not both:
            st = 5
            free = [a for a in _frange(0, 181, st) if not (hits(a) and hits(-a))]
            raise ValueError(f"swing {part} on {on}: at {angle:g} degrees the halves hit each other; free, in steps of {st:g}: "
                             + (f"{free[0]:g} to {free[-1]:g}" if free and len(free) == round((free[-1] - free[0]) / st) + 1 else ", ".join(f"{a:g}" for a in free) or "none"))
        if toward is not None:
            to = lambda a: sum(x * y for x, y in zip(_norm(toward), (v - w for v, w in zip(_studs(pl(zero + a, flip).center), _studs(hc.position)))))
            both.sort(key=lambda a: -to(a))
            if len(both) == 1 and to(-both[0]) > to(both[0]) + 0.01:
                print(f"  SWING {part} on {on}: toward points to the closed side of this hinge; it opens to the other one")
        name = self._name(name, content); n0 = self._ncoll(); hit = set()
        for a in both:
            self.m.add_raw(content, pl(zero + a, flip).pose, name=name)
            if self._ncoll() <= n0:
                self.log.append(f"{name}: hinge on {on}, opened {abs(a):g} degrees about the pivot at {pivot}")
                self.last = {"name": name, "err": 0.0, "host": on, "joint": "REVOLUTE", "pivot": pivot}
                return name
            hit |= self._hit_names(name); self.m.remove(name)
        raise ValueError(f"swing {part} on {on}: at {angle:g} degrees it hits {sorted(hit)}")

    def _clear(self, content, name, raw0, won, cands, max_err):
        """The pose `won`, a peg in a hollow stud, is placed and overlaps as an interlock: often it only stands too deep. The same
        joint at the same angle up to a quarter stud along the peg, when nothing overlaps there and it holds to as many parts, is
        placed instead. Otherwise `won` stays. Not done for a clip on a handle: it would move recorded models (ball_arm_claw)."""
        sc_, pl, hc, sc, mt = won; held = len(self.m._mating.pairs)
        near = [c for c in cands if c[4] is hc and c[5] is sc and c[7] and (c[7].angle, c[7].flip) == (mt.angle, mt.flip)
                and 0 < abs(c[7].offset - mt.offset) <= 0.25 and (max_err is None or c[0] <= max_err)]
        for c in sorted(near, key=lambda c: (round(abs(c[7].offset - mt.offset), 6), c[0], c[1])):
            self.m.remove(name); self.m.add_raw(content, c[2].pose, name=name)
            if len(self.m.colliding_placements) <= raw0 and len(self.m._mating.pairs) >= held:
                return c[0], c[2], c[7]
        if near:
            self.m.remove(name); self.m.add_raw(content, pl.pose, name=name)
        return sc_, pl, mt

    def attach_pair(self, part, col="light_bluish_gray", on=None, near=None, aim=None, *, axis_x=0.0, name=None, mirror_part=None, **kw):
        """Left and right: attach at `near`/`aim` (the left one, NAME_L, smaller x), then mirrored across the plane x = axis_x (NAME_R). `on` may be (left, right)."""
        onl, onr = (on if isinstance(on, tuple) else (on, on))
        a = self.attach(part, col, onl, near, aim, name=(name + "_L") if name else None, **kw)
        # the right side copies the pose the left side actually got, mirrored (not the wish)
        pa = self._placed(a)
        c = _kit(pa.center)
        R = pa.pose.rotation
        u, f = R @ LOCAL["up"], R @ LOCAL["front"]
        near2 = (2 * axis_x - c[0], c[1], c[2])
        aim2 = {"up": (-float(u.x), float(u.y), float(u.z)), "front": (-float(f.x), float(f.y), float(f.z))}
        kw2 = dict(kw); kw2["w_aim"] = 4.0
        try:
            b = self.attach(mirror_part or part, col, onr, near2, aim2, name=(name + "_R") if name else None, **kw2)
        except ValueError:
            self.m.remove(a)  # no half pairs
            raise
        return a, b

    def local(self, name, offset=(0, 0, 0)):
        """A point given in a placed part's OWN frame (dx right, dy back, dh plates up, from its origin at the bottom
        centre), as world kit coordinates. For building on a tilted part: near=r.local("tail", (0, 1, 2))."""
        p = self._placed(name)
        return _kit(p.pose.apply(bl.Position(offset[0], offset[1], offset[2] / 3)))

    def axis(self, name, side="up"):
        """Where a placed part's own up / front / left ... points in the world, as a direction for aim or must."""
        d = self._placed(name).pose.rotation @ LOCAL[side]
        return (round(float(d.x), 4), round(float(d.y), 4), round(float(d.z), 4))

    def reach(self, part, col="light_bluish_gray", on=None, near=None, aim=None, *, via, via_col=None, n_first=25,
              name=None, radius=3.5, **kw):
        """Like attach, but through ONE extra joint part chosen from `via` (list of part ids, or (id, colour)).

        Tries every `via` part on the hosts, then `part` on it, and keeps the chain that gets `part` nearest to
        near / aim. This is how a part reaches a free angle or a spot no single connector offers.
        """
        near_s = _from_kit(near) if near is not None else None
        best = None
        n_found = n_clear = 0
        for v in via:
            vid, vcol = (v if isinstance(v, tuple) else (v, via_col or col))
            ve = el(vid, vcol)
            firsts = []
            for pl, hn, hc, sc, joint, mt in self._candidates(ve, on, near_s, radius, kw.get("via_src"), kw.get("host_types"), kw.get("via_step"), kw.get("slides"), None, None):
                d = _dist(_studs(pl.center), near_s) if near_s else 0.0
                firsts.append((d, len(firsts), pl))
            firsts.sort(key=lambda t: t[:2])
            n_found += len(firsts)
            n0 = self._ncoll()
            seen = set()
            used = 0
            for d, _, pl in firsts:
                k = _posekey(pl.pose)
                if k in seen:
                    continue
                seen.add(k)
                if used >= n_first:
                    break
                tmp = "_via_tmp"
                self.m.add_raw(ve, pl.pose, name=tmp)
                if self._ncoll() > n0:
                    self.m.remove(tmp)
                    continue
                used += 1; n_clear += 1
                try:
                    r = self.attach(part, col, tmp, near, aim, dry=True, src=kw.get("src"), step=kw.get("step"),
                                    slides=kw.get("slides"), radius=radius + 3, tries=8)
                    if best is None or r[0] < best[0]:
                        best = (r[0], vid, vcol, pl.pose)
                except ValueError:
                    pass
                self.m.remove(tmp)
        if best is None:
            raise ValueError(f"reach {part}: no chain through {via} on {on}: {n_found} poses found for the joint part, "
                             f"{n_clear} of them free of collision, none took {part} (it is tried with radius {radius + 3:g}). "
                             f"Build the chain by hand with two attach calls to see which step fails.")
        err, vid, vcol, pose = best
        vname = self._name(None, el(vid, vcol))
        self.m.add_raw(el(vid, vcol), pose, name=vname)
        self.log.append(f"{vname}: joint part for the next one")
        n = self.attach(part, col, vname, near, aim, name=name, src=kw.get("src"), step=kw.get("step"),
                        slides=kw.get("slides"), radius=radius + 3)
        return vname, n

    def chain(self, parts, on=None, near=None, aim=None, *, beam=24, per=60, radius=4.0, name=None, must=None, slides=None, step=None):
        """Place a CHAIN of parts, each on the one before: parts = [(id, colour), ..., (id, colour)].

        The LAST part is the one that should land at near / aim; the others are joint parts the robot may turn and
        slide as it likes (for example [("4085c", c), ("15712", c), ("87994", c)]: clip plate on a bar, clip tile
        turned on its stud, next bar in the clip = a bar at a free angle to the last). A beam search keeps the
        `beam` best partial chains at each link. Returns the list of names. Raises ValueError if no chain exists.
        """
        near_s = _from_kit(near) if near is not None else None
        n0 = len(self.m.colliding_placements)
        states = [(0.0, [])]  # (score, [(element, pose)])
        els = [el(*pc) if isinstance(pc, tuple) else el(pc) for pc in parts]
        diag = [math.dist(_studs(e.bounding_box[0]), _studs(e.bounding_box[1])) for e in els]
        rem = [0.8 * sum(diag[i + 1:]) for i in range(len(els))]
        for li, pc in enumerate(parts):
            e = el(*pc) if isinstance(pc, tuple) else el(pc)
            last = li == len(parts) - 1
            nxt = []
            for _, st in states:
                tmp = []
                for k, (pe, pp) in enumerate(st):
                    self.m.add_raw(pe, pp, name=f"_ch{k}"); tmp.append(f"_ch{k}")
                hosts = on if not st else tmp[-1]
                cands = []
                for pl, hn, hc, sc, joint, mt in self._candidates(e, hosts, near_s if not st else None, radius, None, None, step, slides, None, None):
                    if last and must and any(self._cos(pl, k, v) < math.cos(math.radians(20)) for k, v in must.items()):
                        continue
                    sc_ = self._score(pl, near_s, aim if last else None, 2.0)
                    cands.append((sc_, len(cands), pl))
                cands.sort(key=lambda t: t[:2])
                seen = set(); kept = 0
                base_n = self._ncoll()
                for sc_, _, pl in cands:
                    key = _posekey(pl.pose)
                    if key in seen:
                        continue
                    seen.add(key)
                    self.m.add_raw(e, pl.pose, name="_chx")
                    bad = self._ncoll() > base_n
                    self.m.remove("_chx")
                    if bad:
                        continue
                    nxt.append((sc_, st + [(e, pl.pose)])); kept += 1
                    if kept >= per:
                        break
                for t in reversed(tmp):
                    self.m.remove(t)
            if not nxt:
                raise ValueError(f"chain: link {li + 1} ({pc}) finds no legal pose")
            nxt.sort(key=lambda t: t[0])
            if last:
                states = nxt[:1]
            else:  # keep the beam varied: spread the picks over all partial chains that can still reach
                ok = [t for t in nxt if t[0] <= rem[li]] or nxt
                half = beam // 2
                stepk = max(1, len(ok) // half)
                states = nxt[:half] + ok[::stepk][:half]
        err, st = states[0]
        names = []
        for k, (pe, pp) in enumerate(st):
            nm = self._name(name if k == len(st) - 1 else None, pe)
            self.m.add_raw(pe, pp, name=nm); names.append(nm)
        self.log.append(f"{names[-1]}: end of a chain of {len(names)} ({', '.join(names[:-1])}), off target by {err:.2f}")
        self.last = {"name": names[-1], "err": err}
        return names

    def _hit_names(self, name, real=False):
        """Names of the placed parts the named placement collides with; real=True leaves the interlocks out."""
        tgt = self._placed(name)
        out = set()
        for a, b in self.m.colliding_placements:
            ia, ib = self._belongs(a, tgt), self._belongs(b, tgt)
            if ia == ib or real and _interlock().explained(a, b):
                continue
            other = b if ia else a
            for n, p in self.m.names.items():
                if n != name and self._belongs(other, p):
                    out.add(n)
                    break
        return out

    def keep(self, name, hold=False):
        """Try a part: place it with any call (put, turn, pose, base), then hand its name to keep(). When it is clear it stays and
        (name, []) comes back. When it collides it is taken off and (None, [names of the parts it hits]) comes back. An interlock is
        no collision. hold=True also takes off a part that holds to no other: (None, []).
            for front in ("front", "right", "back", "left"):
                name, hit = r.keep(r.turn("32607", "green", "up", front, x, y, h))
                if name: break"""
        me = self._placed(name); il = _interlock(); hits = False
        for a, b in self.m.colliding_placements:
            if self._belongs(a, me) != self._belongs(b, me) and not il.explained(a, b):
                hits = True; break
        if hits:
            names = sorted(self._hit_names(name, real=True))
        elif hold and not any(any(self._belongs(p, me) for p in c) and not all(self._belongs(p, me) for p in c) for c in self._state()[2]):
            names = []
        else:
            return name, []
        self.m.remove(name)
        return None, names

    def standoff(self, on, near, n=1, col="white", part="6141", name=None, **kw):
        """A stack of n small round plates on the stud nearest `near` (on a side stud it stands out sideways).
        A part on top of it clears the neighbouring studs and can turn freely. Returns the name of the last plate."""
        last = on
        for k in range(n):
            last = self.attach(part, col, last, near if k == 0 else None, src=["tube", "antistud"],
                               host_types=["stud", "open_stud"], name=(name if (name and k == n - 1) else None), **kw)
        return last

    def remove(self, name):
        self._placed(name)
        self.m.remove(name)
        self.log.append(f"{name}: removed")

    # ---------------------------------------------------------------- checks and output
    def _old_height(self, say=True):
        """A line for a script written for an older kit, when put() and base() set an inverted tile one plate below the h given and the page said to give h + 1. Known by what it
        does now: the tile lies INSIDE the part it should hang from, and one plate lower a stud of it meets that part's stud hole. That is never meant, so it is no false alarm."""
        names = [n for n in self._tiles if n in self.m.names]
        if not names: return []
        holes = {}
        for p in self.m.flattened_placements:
            for c in p.connectors:
                if c.type.name in ("antistud", "tube"): holes.setdefault(tuple(round(v) for v in _studs(c.position)), []).append(c)
        near = lambda q: [c for d in itertools.product((-1, 0, 1), repeat=3) for c in holes.get(tuple(round(v) + k for v, k in zip(_studs(q), d)), ())]
        def lower(c):
            q = c.position + bl.Position(0, 0, -1 / 3); m = Connector(c.type, q, c.axis, c.side, c.length); return any(connectors_mate(m, o) for o in near(q))
        old = [n for n in names if any(lower(c) for c in self.m.named(n).connectors)]
        if old and say:
            print(f"  OLD HEIGHT !! {len(old)} inverted tile{'s' if len(old) > 1 else ''} one plate too high, inside what they should hang from: {', '.join(old[:4])}{' ...' if len(old) > 4 else ''}. "
                  "put() and base() set an inverted tile at the h given, as any part. This script still adds the plate of an older kit's rule (h + 1): give h")
        return old

    def _mark(self, name, e, how):
        if getattr(e, "ldraw_id", None) in old_cells.OLD: self._how[name] = how

    def _was(self, p, how):
        """(dx, dy, dz) in studs: where an older kit would have set this placed part, at the same numbers, less where it is."""
        z0o, alo, ahi, blo, bhi = old_cells.OLD[p.content.ldraw_id]; e = p.content; rec = partdata.record(e.ldraw_id)
        from bricklayer.ldraw.conversion import LDrawVec
        z0 = _studs(rec.ldraw_to_element_pose.apply(LDrawVec(0, 0, 0).to_position()))
        R = [[float(v) for v in r] for r in p.pose.rotation.entries]; turn = lambda v: [sum(R[i][k] * v[k] for k in range(3)) for i in range(3)]
        low = lambda lo, hi: [sum(min(R[i][k] * lo[k], R[i][k] * hi[k]) for k in range(3)) for i in range(3)]
        a = e.alignment_box; cell = (_studs(a[0]), _studs(a[1]))
        body = (_studs(e.bounding_box[0]), _studs(e.bounding_box[1])) if float(a[1].z) - float(a[0].z) < .1 else cell  # as slicekit.body()
        if how == "base": d = [x - y for x, y in zip(low(*cell), low(alo, ahi))]  # put() and base(): the turned cell's low corner
        elif how == "cell": d = [x - y for x, y in zip(low(*body), low(blo, bhi))]  # turn(): the same of the body box
        elif how == "centre": d = turn([(l + h) / 2 - (lo + hi) / 2 for l, h, lo, hi in zip(*body, blo, bhi)])  # pose() by the centre of the body box
        else: d = [0, 0, 0]  # pose(point=(x, y, h)): only the part's own zero counts; a point given by number is not followed
        if how == "number": return [0, 0, 0]
        return [x + y for x, y in zip(d, turn([o - n for o, n in zip(z0o, z0)]))]

    def _old_cells(self, say=True):
        """Names of the parts of old_cells.OLD set by put(), base(), turn() or pose() that now hit something or hold to nothing, while where older kits set them
        they would hit nothing and hold: a script from before. A line for each, every time check() or report() runs; nothing where the new place is clean or the
        old one is no better, so a script written for the new cells hears nothing."""
        out = []
        for name, how in list(self._how.items()):
            if name not in self.m.names: continue
            p = self.m.named(name); d = self._was(p, how)
            if max(abs(v) for v in d) < .01: continue
            now, then = self._try_at(p, (0, 0, 0)), self._try_at(p, d)
            if (now[0] or not now[1]) and then[1] and not then[0]:
                h = [round(d[0], 2) + 0., round(d[1], 2) + 0., round(d[2] / .4, 2) + 0.]
                moved = ", ".join(f"{k} {-v:+g}" + (" plates" if k == "h" else " studs") for k, v in zip("xyh", h) if v)
                give = ", ".join(f"{k} {v:+g}" for k, v in zip("xyh", h) if v)
                out.append({"name": name, "part": p.content.ldraw_id, "moved": moved, "give": give})
                if say: print(f"  OLD CELL !! {name}: part {p.content.ldraw_id} lies {moved} off where older kits set it, as its grid cell has moved since. Here it "
                              + (f"hits {', '.join(now[0][:3])}" if now[0] else "holds to nothing") + f"; there it would hold and hit nothing. To place it as before add {give} to the numbers you gave")
        return out

    def _try_at(self, p, d):
        """(names it hits, whether it holds) for the placed part p moved by d (studs), among the parts round it; the model is not touched."""
        t = p.pose.translation; q = bl.Pose(rotation=p.pose.rotation, translation=bl.Position(float(t.x) + d[0], float(t.y) + d[1], float(t.z) + d[2] / 1.2))
        b = bl.LegoBuild(); b.add_raw(p.content, q, name="__me")
        lo, hi = (_studs(v) for v in p.bounding_box); r = max(abs(v) for v in d) + 1
        near = []
        for l in self.m.flattened_placements:
            a, c = (_studs(v) for v in l.bounding_box)
            if not self._belongs(l, p) and all(a[k] <= hi[k] + r and c[k] >= lo[k] - r for k in range(3)):
                b.add_raw(l.content, l.pose, name=f"__{len(near)}"); near.append(l)
        mine = b.named("__me"); il = _interlock(); back = {id(x): n for n, x in b.names.items()}
        hit = {back.get(id(c if self._belongs(a, mine) else a)) for a, c in b.colliding_placements if self._belongs(a, mine) != self._belongs(c, mine) and not il.explained(a, c)}
        hits = sorted({n for i in hit if i and i != "__me" for n, o in self.m.names.items() if self._belongs(near[int(i[2:])], o)})
        held = any(len(g) > 1 and any(self._belongs(x, mine) for x in g) for g in b.connected_components)
        if not held:
            import known_joints
            L = b.flattened_placements; held = any(self._belongs(L[a], mine) != self._belongs(L[c], mine) for a, c in known_joints.holding(L))
        return hits, held

    def check(self):
        """One connected whole and no collision? An interlock (a clip on a bar, a pin in a hole that the connector data does not
        see) counts as a joint, not as a collision, and is counted under "interlocks" when there is one. "let_pass" counts overlaps
        that are a known fault of a part's drawing (K-DRAWN), "known" those at a place that holds in real parts though the drawings overlap (K-KNOWN).
        For the named checks (weak cuts, parts that turn or only rest, build order, see-through gaps) use rules()."""
        tiles, cells = self._old_height(), self._old_cells(); real, inter, comps = self._state()
        sizes = [len(c) for c in comps]
        ok = len(sizes) == 1 and not real
        out = {"ok": ok, "parts": self.m.brick_count, "pieces": len(sizes), "piece_sizes": sizes[:6], "collisions": len(real)}
        if tiles: out["old_height"] = tiles  # the lines OLD HEIGHT and OLD CELL as findings, for a script that does not print
        if cells: out["old_cell"] = cells
        if inter:
            out["interlocks"] = len(inter)
        passed = _interlock().let_pass(self.m)
        if passed:
            out["let_pass"] = len(passed)
        known = _interlock().known(self.m)
        if known:
            out["known"] = known
        lost = sum(self.not_read().values())
        if lost:  # an included file was not read whole: what is here may fit, but it is not the model
            out.update(ok=False, not_read=lost)
        return out

    def not_read(self):
        """{what: lines} of the files brought in with include() or sub_from_file() that the kit could not read; empty when all was read."""
        out = dict(self._lost)
        for p in self.m.names.values():
            for k, n in getattr(p.content, "_not_read", {}).items():
                out[k] = out.get(k, 0) + n
        return out

    def _holds_known(self, placement):
        """Whether a placed part holds to another at a place of the list of known joints (known_joints), where no connectors meet."""
        import known_joints
        P = self.m.flattened_placements; mine = {k for k, p in enumerate(P) if self._belongs(p, placement)}
        return any((a in mine) != (b in mine) for a, b in known_joints.holding(P))

    def _state(self):
        """(real collisions, interlocks, connected groups, largest first), for check() and Slice.report()."""
        col = self.m.colliding_placements
        real, inter = (_interlock().split(self.m) if col else ([], []))
        comps = [list(c) for c in self.m.connected_components]
        import known_joints
        P = self.m.flattened_placements; inter_ = [*inter, *((P[a], P[b]) for a, b in known_joints.holding(P))] if len(comps) > 1 else inter
        if inter_:  # join the groups an interlock or a known joint holds together
            where = {}
            for k, c in enumerate(comps):
                for p in c:
                    where[id(p)] = k
            parent = list(range(len(comps)))
            def f(k):
                while parent[k] != k:
                    parent[k] = parent[parent[k]]; k = parent[k]
                return k
            for a, b in inter_:
                parent[f(where[id(a)])] = f(where[id(b)])
            merged = {}
            for k, c in enumerate(comps):
                merged.setdefault(f(k), []).extend(c)
            comps = list(merged.values())
        return real, inter, sorted(comps, key=len, reverse=True)

    def rules(self, waivers=None, only=None, show=True, full=False, **opt):
        """The named checks (kit/checks): rows with an id, a severity P0 to P3 and a rule id such as K-WEAK.
        Prints the report and returns (rows, info). full=True: the report lists each K-TURN row it would count in one line."""
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        import checks
        rows, info = checks.run(self, only=only, waivers=waivers, **opt)
        if show:
            print(checks.report(rows, info, full))
        return rows, info

    def ldraw(self):
        lines = [f"0 {self.title}", "0 Name: " + self.title + ".ldr", "0 Author: built with the build-with-bricks kit"]
        how = {id(self.m.named(n)): w for n, w in getattr(self, "_how", {}).items() if n in self.m.names}
        for p in self.m.flattened_placements:
            if id(p) in how: lines.append(OLD_MARK + how[id(p)])  # how a part of old_cells.OLD was set: include() of the file reads it, so OLD CELL still speaks
            lines.append(_line(p))
        import bent
        return bent.whole("\n".join(lines) + "\n", self.title)

    def save(self, outdir, views=((0, 8), (35, 18), (90, 8), (125, 18), (215, 18), (305, 18)), pps=30, sheet=True, light=None):
        """Write <title>.ldr, the log and the pictures (one per view, joined in a sheet). When the model is mostly dark
        (black, reddish brown, dark tones), the same views are also drawn with the dark colours lifted toward white,
        as <title>-light-az...png and <title>-light-sheet.png, so the shape can be judged. light=True forces the
        light views, light=False leaves them out. Studs are drawn plain."""
        os.makedirs(outdir, exist_ok=True)
        f = os.path.join(outdir, self.title + ".ldr")
        open(f, "w").write(self.ldraw())
        open(os.path.join(outdir, self.title + ".log.txt"), "w").write("\n".join(self.log) + "\n" + json.dumps(self.check()) + "\n")
        fr = os.path.join(outdir, self.title + ".render.ldr")  # the same model; kept for scripts and texts that name it
        open(fr, "w").write(self.ldraw())
        if light is None:
            light = _mostly_dark(fr)
        out = None
        for lt in ((False, True) if light else (False,)):
            tag = "-light" if lt else ""
            pngs = []
            seen_az = set()
            for az, elv in views:
                o = os.path.join(outdir, f"{self.title}{tag}-az{az}.png" if az not in seen_az else f"{self.title}{tag}-az{az}-el{elv}.png")
                seen_az.add(az)  # a second view from the same azimuth gets the elevation in its name
                if os.path.exists(o):
                    os.remove(o)  # never leave the picture of an earlier run standing in for this one
                res = subprocess.run([sys.executable, REND, fr, o, "--pps", str(pps), "--ss", "3", "--az", str(az), "--el", str(elv)] + (["--light"] if lt else []), capture_output=True, text=True)
                if not os.path.exists(o):  # say why, once, and go on without pictures: the model file is written
                    print("save: no picture written. The renderer said:", (res.stderr or res.stdout).strip()[-400:] or "(nothing)")
                    return f if out is None else out
                pngs.append(o)
            if lt:
                print(f"save: the model is mostly dark: the same views are also drawn light ({self.title}-light-*.png); judge the shape there")
            res_ = f
            if sheet and pngs:
                try:
                    res_ = _pictures().join(pngs, os.path.join(outdir, self.title + tag + "-sheet.png"))
                except ImportError as e:
                    print(f"save: no Pillow ({e}): the single views are written, the joined sheet is not")
                    res_ = pngs[0]
            if out is None:
                out = res_
        return out


def _mostly_dark(ldr):
    """Ask the renderer whether the model is mostly dark; False when it cannot say (no LDraw library)."""
    code = "import sys; sys.path.insert(0, %r); import render; print(render.mostly_dark(%r))" % (os.path.dirname(REND), ldr)
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    return r.stdout.strip().endswith("True")


def _frange(a, b, st):
    x = a
    while x < b - 1e-9:
        yield x
        x += st


def _posekey(pose):
    e = [round(float(v), 3) for row in pose.rotation.entries for v in row]
    t = pose.translation
    return tuple(e) + (round(float(t.x), 3), round(float(t.y), 3), round(float(t.z), 3))


def _mirror_key(k):
    return {"left": "right", "right": "left"}.get(k, k) if isinstance(k, str) else (-k[0], k[1], k[2])


def sub_from_file(path, recolor=None):
    """A sub-assembly read from an LDraw file, as content for attach() (pass it like a part).
    recolor = {"tan": "orange"} maps colour names."""
    m, lost = _kit_read().read(path)
    if lost:
        print("  " + _kit_read().said(lost, os.path.basename(path)))
    m._not_read = lost
    if not recolor:
        return m
    out = bl.LegoBuild(); out._not_read = lost
    rc = {color(k, hint=False).ldraw_id: color(v) for k, v in recolor.items()}  # by number: a colour read from a file is not the same object
    for p in m.flattened_placements:
        out.add_raw(bl.Element(p.content.ldraw_id, rc.get(p.content.color.ldraw_id, p.content.color)), p.pose)
    return out


def part(pid):
    """Print a part's name, size and connectors in its local frame (x right, y back, z up; kit plates for h). Of a part with a left and
    a right, the corner that is cut off comes first."""
    e = bl.Element(pid, bl.Color.WHITE)
    lo, hi = e.bounding_box
    print(f"{pid}: {e.spec.name}; box {_kit(lo)}..{_kit(hi)}")
    corners = _corner_lines(pid); handed = re.search(r"\b(Left|Right)\b", e.spec.name) or "rounded" in "".join(corners[:1])
    for l in (corners if handed else []) + _top_lines(e):  # what its numbers are counted from: a left or a right, a round corner, the side it falls to, before the long list
        print("   " + l)
    for i, c in enumerate(sorted(e.connectors, key=lambda c: (c.type.name, tuple(_kit(c.position))))):
        ax = tuple(round(float(a), 2) for a in (c.axis.x, c.axis.y, c.axis.z))
        print(f"   [{i}] {c.type.name:12s} at {_kit(c.position)} axis {ax} len {float(c.length):.2f}")
    for side, nums in _half_off(e).items():
        print(f"   half a stud off the part's own cells along {side}: stud{'s' if len(nums) > 1 else ''} {', '.join(f'[{i}]' for i in nums)}")
    for l in _next_lines(e) + _cell_lines(e) + _hinge_lines(e) + _step_lines(e) + _side_stud_lines(e) + _strip_lines(e) + _with_lines(e) + _long_edge_lines(e) + _wheel_lines(e) + _ring_lines(e) + _pin_lines(e) + _out_lines(e) + ([] if handed else corners):
        print("   " + l)


def _next_lines(e):
    """For part(): the height at which the next part sits on its top studs, counted from the h of put(), where the name does not say it:
    a plate 1, a brick 3, "x 2" at the end of a size two bricks. A dish, a cone, an arch with studs on two levels get a line."""
    h0 = _studs(e.alignment_box[0])[2] / PL - _upturned(e); at = {}  # what put() counts from: a baseplate lies with its top at h, an inverted tile with its underside
    for i, c in enumerate(sorted(e.connectors, key=lambda c: (c.type.name, tuple(_kit(c.position))))):
        if c.type.name in ("stud", "open_stud") and float(c.axis.z) > .99:
            at.setdefault(round(_studs(c.position)[2] / PL - h0, 2) + 0.0, []).append(i)
    name = e.spec.name; size = max(_sizes(name), key=len, default=())
    own = 3 * size[2] if len(size) > 2 else 1 if re.search(r"\bPlate\b", name) else 3 if re.search(r"\b(Brick|Slope)\b", name) else None
    if not at or own is not None and len(at) == 1 and abs(next(iter(at)) - own) < .05:
        return []
    num = lambda l: ", ".join(f"[{i}]" for i in l[:8]) + (f" and {len(l) - 8} more" if len(l) > 8 else "")
    return ["the next part sits at " + "; ".join(f"h{v:+g}" + (f" on {num(l)}" if len(at) > 1 else "") for v, l in sorted(at.items())) + ", for a part put at h"]


def _wheel_lines(e):
    """For part(): how far a wheel, a rim or a tyre reaches from the middle of its axle: so high the axle must lie over what is under it."""
    if not re.match(r"[~_=]*(Wheel|Tyre)\b", e.spec.name):
        return []
    lo, hi = e.bounding_box; lo, hi = _studs(lo), _studs(hi)
    for c in sorted(e.connectors, key=lambda c: (c.type.name not in ("axle_hole", "pin_hole"), c.type.name, tuple(_kit(c.position)))):
        ax = [abs(float(getattr(c.axis, k))) for k in "xyz"]; k = ax.index(max(ax)); at = _studs(c.position)
        out = [v for i in range(3) if i != k for v in (at[i] - lo[i], hi[i] - at[i])]
        if max(ax) > .999 and max(out) - min(out) < .06:                         # round about this hole
            r = max(out); return [f"radius {r / PL:.2f} plates ({r:.2f} studs): the middle of its axle at least that high over what lies under it" + (", and more with a tyre on it" if "Tyre" not in e.spec.name else "")]
    return []


ROUND = re.compile(r"\b(Round|Curved|Circle|Macaroni|Arch)\b", re.I)
GAP = 30.0  # degrees: vertices of a true arc follow each other at most so far apart (LDraw draws a circle in 16 or 48 pieces)


def ring(pid, tol=0.06):
    """(inner, outer, degrees, centre (x, y)) in studs, seen from above, of a part whose round edges are true arcs about one centre, measured from its shape: the outer
    edge at one radius all round, the inner too (0 for a solid one). None where they are not: 80015's outer edge is radius 4 with straight ends."""
    import numpy as np
    from bricklayer.ldraw.conversion import LDrawVec
    try:
        rec = partdata.record(pid); m = rec.collision_mesh
    except LookupError:
        return None
    if m is None or not len(m.vertices): return None
    at = lambda *v: np.array(_studs(rec.ldraw_to_element_pose.apply(LDrawVec(*v).to_position()))); o = at(0, 0, 0)
    V = (o + m.vertices @ np.array([at(1, 0, 0) - o, at(0, 1, 0) - o, at(0, 0, 1) - o]))[:, :2]; lo, hi = V.min(0), V.max(0); best = None
    def arc(t, full):  # the angles of the vertices on one circle: (span in degrees, whether they follow it without a gap over GAP)
        t = np.sort(t); g = np.diff(t)
        if full and len(t) and 360 - (t[-1] - t[0]) <= GAP: return 360.0, bool(len(g) == 0 or g.max() <= GAP)
        if len(g) and g.max() > 180: k = int(g.argmax()); t = np.sort(np.where(t <= t[k], t + 360, t)); g = np.diff(t)  # the arc runs across -180
        return (float(t[-1] - t[0]) if len(t) else 0.0), bool(len(g) and g.max() <= GAP)
    mid = (lo + hi) / 2
    for c in [np.array([a, b]) for a in (lo[0], mid[0], hi[0]) for b in (lo[1], mid[1], hi[1])]:  # a corner (a quarter), the middle of a side (a half), the middle
        d = V - c; r = np.hypot(d[:, 0], d[:, 1]); t = np.degrees(np.arctan2(d[:, 1], d[:, 0])); full = bool((abs(c - mid) < 1e-9).all())
        out_ = r.max(); span, ok = arc(t[r >= out_ - tol], full)
        if not ok or span < 80: continue
        solid = (r < .05).any() or r.min() < tol; inner = 0.0 if solid else float(r.min())
        if not solid:
            s2, ok2 = arc(t[r <= inner + tol], full)
            if not ok2 or abs(s2 - span) > GAP: continue
        e = .0125; to = lambda v: round(round(v * 20) / 20, 2)  # the collision mesh is drawn 0.25 LDU inside the part's faces; to 0.05 stud
        q = (to(inner - e) if inner else 0.0, to(float(out_) + e), int(round(span / 90.0)) * 90, (to(float(c[0])), to(float(c[1]))))
        if best is None or q[1] < best[1]: best = q
    return best


def _ring_lines(e):
    """For part(): the radii of a round part whose edges are true arcs (ring())."""
    if not ROUND.search(e.spec.name): return []
    q = ring(e.ldraw_id)
    if q is None: return []
    inner, outer, deg, c = q
    return [f"ring, seen from above: inner radius {inner:g}, outer {outer:g} studs, {deg} degrees, about ({c[0]:g}, {c[1]:g}); measured from the shape" if inner else
            f"round, seen from above: radius {outer:g} studs, {deg} degrees, solid, about ({c[0]:g}, {c[1]:g}); measured from the shape"]


def _pin_lines(e):
    """For part(): which way a pin or an axle points that is part of a part: its free end, where the mesh stops. A plain axle, free at both ends, has no line."""
    import numpy as np
    from bricklayer.ldraw.conversion import LDrawVec
    conns = sorted(e.connectors, key=lambda c: (c.type.name, tuple(_kit(c.position)))); pins = [(i, c) for i, c in enumerate(conns) if c.type.name in ("pin", "axle")]
    if not pins:
        return []
    rec = partdata.record(e.ldraw_id)
    try:
        mesh = rec.collision_mesh
    except LookupError:
        return []
    if mesh is None:
        return []
    at = lambda *p: np.array(_studs(rec.ldraw_to_element_pose.apply(LDrawVec(*p).to_position()))); o = at(0, 0, 0)
    v = o + mesh.vertices @ np.array([at(1, 0, 0) - o, at(0, 1, 0) - o, at(0, 0, 1) - o]); by = {}
    for i, c in pins:
        d = v - np.array(_studs(c.position)); a = np.array([float(getattr(c.axis, k)) for k in "xyz"]); t = d @ a; L = float(c.length)
        near = t[np.linalg.norm(d - np.outer(t, a), axis=1) < .5]
        free = [s for s in (1, -1) if not (near * s > L + .15).any()]
        if len(free) == 1:
            by.setdefault(tuple(round(float(x) * free[0], 2) + 0.0 for x in a), []).append((i, c.type.name))
    out, names = [], list(SIDES)
    for a, l in by.items():
        who = ", ".join(f"{k} [{i}]" for i, k in l) + (" points " if len(l) == 1 else " point ")
        s = "up" if a[2] > .99 else "down" if a[2] < -.99 else next((n for n, w in SIDES.items() if abs(a[2]) < .01 and _dist(a[:2], w) < .02), None)
        out.append(who + (f"{s}, at every rot" if s in ("up", "down") else f"{s} at rot 0; at rot 1, 2, 3: " + ", ".join(names[(names.index(s) + k) % 4] for k in (1, 2, 3)) if s else f"at a slant, along {a}"))
    return ["free ends, seen from above (x right, y back): " + "; ".join(out)] if out else []


WAYS = {"front": (0, -1, 0), "right": (1, 0, 0), "back": (0, 1, 0), "left": (-1, 0, 0), "up": (0, 0, 1), "down": (0, 0, -1)}
HELD_OUT = {"bar": "bar", "clip": "clip", "pin": "pin", "axle": "axle", "towball": "ball", "towball_socket": "socket", "pin_hole": "pin hole"}


def _out_lines(e):
    """For part(): which way a bar, a tooth, a clip or the like points that stands out of the part's grid cell to ONE side, upright at each
    rot and on a side stud at each front of turn(). Found by the mesh: it reaches 0.45 stud or more past the cell, nothing on the other side,
    and the part has a stud hole under it to sit by. What stands out upward follows the part's own up and has no line."""
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import slicekit
    (lo, hi), out = slicekit.body(e), slicekit._outlines(e.ldraw_id)
    conns = sorted(e.connectors, key=lambda c: (c.type.name, tuple(_kit(c.position))))
    if out is None or not any(c.type.name in ("antistud", "tube") and float(c.axis.z) > .99 for c in conns):
        return []
    reach = {"left": lo[0] - out[0][0][0], "right": out[0][1][0] - hi[0], "front": lo[1] - out[0][0][1], "back": out[0][1][1] - hi[1], "down": lo[2] - out[0][0][2], "up": out[0][1][2] - hi[2]}
    d = max(reach, key=reach.get); v = WAYS[d]; far = reach[d]; other = next(n for n, w in WAYS.items() if w == tuple(-a for a in v))
    beside = sorted(((r, n) for n, r in reach.items() if n not in (d, other)), reverse=True)
    if d == "up" or far < .45 or reach[other] > .1 or beside[0][0] > .6 * far:
        return []
    end = lambda c: sum(a * b for a, b in zip(_studs(c.position), v)) - max(sum(a * b for a, b in zip(p, v)) for p in ((x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])))
    held = [(i, c) for i, c in enumerate(conns) if c.type.name in HELD_OUT and end(c) > .05 and not _hollow(c, conns)]
    tooth = re.search(r"\b(Tooth|Teeth)\b", e.spec.name)
    what = "its " + tooth[1].lower() if tooth else "its %s [%d]" % (HELD_OUT[held[0][1].type.name], held[0][0]) if held else "what stands out of its cell"
    verb = ("point" if tooth and tooth[1] == "Teeth" else "points") if tooth or held and abs(sum(float(getattr(held[0][1].axis, k)) * a for k, a in zip("xyz", v))) > .9 else "lies"
    call = "on a side stud, turn(id, colour, up, F, ...): "
    if d == "down":
        edge = beside[0][1] if beside[0][0] > .15 and beside[0][0] - beside[1][0] > .1 else None
        return ["%s %s down (%.2f stud), at every rot" % (what, verb, far) + (", along the %s edge at rot 0" % edge if edge else ""),
                "  " + call + "then it reaches back past the stud, beside the part that carries it, never away from it"
                + ("; F names the side it stands on: that place must be free" if edge == "front" else "")
                + ". So it cannot point left, right, up or down on a stud that faces the front: to point left it needs a stud that faces right"]
    names = list(SIDES); first = "%s %s %s at rot 0 (%.2f stud); at rot 1, 2, 3: %s" % (what, verb, {"front": "to the front", "back": "to the back"}.get(d, d), far, ", ".join(names[(names.index(d) + k) % 4] for k in (1, 2, 3)))
    never = ". Never the way the stud faces, nor back against it: for that take a stud on another side"
    def to(U, F):  # where it points in the model: the part's own right, back and up, as turn() lays them
        R = slicekit.rot_from(U, F); w = [sum(R[i][k] * v[k] for k in range(3)) for i in range(3)]
        return max(WAYS, key=lambda n: sum(a * b for a, b in zip(WAYS[n], w)))
    if d in ("front", "back"):
        return [first, "  " + call + ("it points " if verb[:5] == "point" else "it lies ") + ("where F points" if d == "front" else "opposite to F") + never]
    return [first, "  " + call + "; ".join('up="%s": %s' % (U, ", ".join('F="%s" %s' % (F, to(U, F)) for F in ("up", "down") + (("front", "back") if U in ("left", "right") else ("left", "right")))) for U in names) + never]


def _corners(pid, whole=False):
    """{(x, y): "rounded" | "missing" | "cut off" | "partly missing"}: the corners of the part's grid cell, x and y each 1 or -1 in
    the part's own frame, where no material stands when it is seen from above. Measured on its mesh. Empty for a whole rectangle
    and where all four corners are the same (a quarter turn then changes nothing); also without a mesh, and above 16 studs.
    `whole`: of its whole box instead. Used by itself for a left or right wedge whose slant stands outside its cell (24299, 24307, 6564, 6565)."""
    import numpy as np
    from bricklayer.ldraw.conversion import LDrawVec
    rec = partdata.record(pid)
    try:
        mesh = rec.collision_mesh
    except LookupError:
        return {}
    e = bl.Element(pid, bl.Color.WHITE)
    lo, hi = (np.array(_studs(p))[:2] for p in (e.bounding_box if whole else e.alignment_box))
    if mesh is None or min(hi - lo) < 0.45 or max(hi - lo) > 16.1:
        return {}
    at = lambda *p: np.array(_studs(rec.ldraw_to_element_pose.apply(LDrawVec(*p).to_position())))
    o = at(0, 0, 0); v = (o + mesh.vertices @ np.array([at(1, 0, 0) - o, at(0, 1, 0) - o, at(0, 0, 1) - o]))[:, :2]
    st = 0.04 if max(hi - lo) < 4.1 else 0.05; n = [int(round(s / st)) for s in hi - lo]; full = np.zeros(n, bool)
    for t in v[mesh.faces]:  # the shadow of the mesh on a fine grid (not finer: the mesh is drawn in by 0.015, a seam would open at the edge)
        d = (t[1][0] - t[0][0]) * (t[2][1] - t[0][1]) - (t[1][1] - t[0][1]) * (t[2][0] - t[0][0])
        a = np.maximum(np.ceil((t.min(0) - lo) / st - 0.5), 0).astype(int); b = np.minimum(np.floor((t.max(0) - lo) / st - 0.5) + 1, n).astype(int)
        if abs(d) < 1e-6 or (a >= b).any():
            continue
        X, Y = np.meshgrid(*(lo[k] + (np.arange(a[k], b[k]) + 0.5) * st for k in (0, 1)), indexing="ij")
        full[a[0]:b[0], a[1]:b[1]] |= np.all([((q[0] - p[0]) * (Y - p[1]) - (q[1] - p[1]) * (X - p[0])) * np.sign(d) >= -1e-9 for p, q in zip(t, t[[1, 2, 0]])], axis=0)
    feet = [[int((f - l) / st) for f, l in zip((np.array(_studs(c.position)) - 0.1 * np.array([float(getattr(c.axis, k)) for k in "xyz"])), lo)]
            for c in rec.connectors if c.type.name in ("stud", "open_stud")]  # a stud stands on something: no empty field there
    out = {}
    for x, y in ((1, 1), (-1, 1), (-1, -1), (1, -1)):
        g = full[::-x, ::-y]; k = int(round(0.15 / st))
        if g[:k, :k].any():
            continue
        seen = np.zeros_like(g); seen[0, 0] = True; todo = [(0, 0)]
        for i, j in todo:  # the empty field that begins at this corner; grows while it is walked
            for c in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
                if 0 <= c[0] < g.shape[0] and 0 <= c[1] < g.shape[1] and not g[c] and not seen[c]:
                    seen[c] = True; todo.append(c)
        seen = seen[::-x, ::-y]
        if any(0 <= i < n[0] and 0 <= j < n[1] and seen[i, j] for i, j in feet):
            continue  # a hole in the mesh (67329), not in the part
        share = seen.sum() / (seen.any(1).sum() * seen.any(0).sum())  # of its own box: an arc leaves 0.21, a slant 0.5, a notch 1
        out[(x, y)] = "rounded" if share < 0.4 else "cut off" if 0.45 < share < 0.6 else "missing" if share > 0.95 else "partly missing"
    if not whole and "partly missing" in out.values() and "rounded" not in out.values() and max((np.array(_studs(e.bounding_box[1])) - np.array(_studs(e.bounding_box[0])))[:2] - (hi - lo)) > .3:  # its cell is smaller than the part (79393): an arc cut short
        wide = _corners(pid, whole=True)
        if sorted(set(wide.values())) in (["rounded"], ["partly missing", "rounded"]) and list(wide.values()).count("rounded") == 1: return wide
    if not out and not whole and re.match(r"(Wing|Wedge)\b.*\b(Left|Right)\b", e.spec.name):
        return _corners(pid, whole=True)
    return {} if len(out) == 4 and len(set(out.values())) == 1 else out


def _top_lines(e):
    """For part(): which side the top of a slope or a curved part falls to, at each quarter turn. Measured on the mesh: the height of the top
    near the middle of each side, studs left out. Nothing for a level top and for inverted slopes, whose slant is underneath."""
    import numpy as np
    from bricklayer.ldraw.conversion import LDrawVec
    if not re.search(r"\bSlope\b|Curved Top", e.spec.name) or "Inverted" in e.spec.name:
        return []
    try:
        rec = partdata.record(e.ldraw_id); mesh = rec.collision_mesh
    except LookupError:
        return []
    if mesh is None:
        return []
    at = lambda *p: np.array(_studs(rec.ldraw_to_element_pose.apply(LDrawVec(*p).to_position()))); o = at(0, 0, 0); lo, hi = (np.array(_studs(p)) for p in e.alignment_box)
    a, b, c = np.moveaxis((o + mesh.vertices @ np.array([at(1, 0, 0) - o, at(0, 1, 0) - o, at(0, 0, 1) - o]))[mesh.faces], 1, 0)
    d = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0]); k = abs(d) > 1e-9; a, b, c, d = a[k], b[k], c[k], d[k]
    feet = np.array([_studs(s.position)[:2] for s in e.connectors if s.type.name in ("stud", "open_stud") and float(s.axis.z) > .99] or [(1e9, 1e9)])
    def height(x, y):
        u = ((x - a[:, 0]) * (c[:, 1] - a[:, 1]) - (y - a[:, 1]) * (c[:, 0] - a[:, 0])) / d; v = ((b[:, 0] - a[:, 0]) * (y - a[:, 1]) - (b[:, 1] - a[:, 1]) * (x - a[:, 0])) / d
        hit = (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6)
        return float((a[:, 2] + u * (b[:, 2] - a[:, 2]) + v * (c[:, 2] - a[:, 2]))[hit].max()) / PL if hit.any() else None
    side = {}
    for n, (x, y) in SIDES.items():
        i = 0 if x else 1; p = [0.0, 0.0]; got = []
        for f in np.linspace(.12, .88, 9):
            p[i] = hi[i] - .1 if x + y > 0 else lo[i] + .1; p[1 - i] = lo[1 - i] + f * (hi - lo)[1 - i]
            z = height(*p) if np.hypot(*(feet - p).T).min() > .33 else None
            if z is not None: got.append(z)
        if len(got) < 3: return []
        side[n] = sum(got) / len(got)
    names = list(SIDES); pair = ("front", "back"), ("left", "right")
    low = [n for q in pair for n, m in (q, q[::-1]) if side[n] < side[m] - .3]; how = "falls to"
    if not low:  # a hump: the same on both sides, lower than the other two
        low = [n for q, r in (pair, pair[::-1]) for n in q if max(side[m] for m in q) < min(side[m] for m in r) - .3]; how = "is a hump, low at"
    turn = lambda k: " and ".join(names[(names.index(n) + k) % 4] for n in low)
    return [f"the top {how} the {turn(0)} at rot 0" + (f"; at rot 1, 2, 3: {', '.join(map(turn, (1, 2, 3)))}" if len(low) == 1 or how == "falls to" else f"; at rot 1 and 3: {turn(1)}")] if low else []


def _corner_lines(pid):
    """For part(): which corners are not there, seen from above and facing the viewer, at each quarter turn."""
    cs = _corners(pid)
    if not cs:
        return []
    def say(pts, hor, ver):  # points (x, y) as words; hor, ver = the words for (-, +)
        pts = sorted(pts, key=lambda p: (p[1], -p[0]))
        one = lambda p: f"{ver[p[1] > 0]} {hor[p[0] > 0]}"
        if len(pts) == 2:
            for k, w in ((1, ver), (0, hor)):
                if pts[0][k] == pts[1][k]:
                    return w[pts[0][k] > 0] + " end"
        return "all but " + one(*({(a, b) for a in (1, -1) for b in (1, -1)} - set(pts))) if len(pts) == 3 else " and ".join(map(one, pts))
    groups = [(w, [p for p in cs if cs[p] == w]) for w in ("rounded", "missing", "cut off", "partly missing") if w in cs.values()]
    plan = lambda pts: say(pts, ("left", "right"), ("front", "back"))
    main, turned = groups[0][1], []
    for k in (1, 2, 3):
        turned.append(plan([[(-y, x), (-x, -y), (y, -x)][k - 1] for x, y in main]))
    face = FACING  # facing the viewer: with the part's own front to F, its own +x and +y point (right, up) to these
    look = [f'"{f}" ' + say([(x * a[0] + y * b[0], x * a[1] + y * b[1]) for x, y in main], ("left", "right"), ("bottom", "top")) for f, (a, b) in face.items()]
    return ["corners, seen from above at rot 0 (x right, y back): " + ", ".join(f"{plan(p)} {w}" for w, p in groups)
            + f"; the {groups[0][0]} one{'s' if len(main) > 1 else ''} at rot 1, 2, 3: " + ", ".join(turned),
            f'  and facing the viewer, turn(id, colour, "front", F, ...) with F = ' + ", ".join(look)] + _other_faces(main)


def _other_faces(main):
    """For part(): where the corners `main` (x, y in the part's own frame) lie when its top faces back, left, right or down: turn(id, colour, U, F, ...), in the
    model's words (x left to right as seen from the front, y front to back, h bottom to top). From slicekit.rot_from, as turn() places it."""
    import slicekit
    words = (("left", "right"), ("front", "back"), ("bottom", "top")); out = []
    for up, fronts in (("back", ("up", "right", "down", "left")), ("left", ("up", "front", "down", "back")), ("right", ("up", "back", "down", "front")),
                       ("down", ("front", "right", "back", "left"))):
        said = []
        for f in fronts:
            R = slicekit.rot_from(up, f); ws = []
            for x, y in main:
                v = [R[i][0] * x + R[i][1] * y for i in range(3)]; ks = [k for k in (2, 1, 0) if abs(v[k]) > .5]
                ws.append(" ".join(words[k][v[k] > 0] for k in ks))
            said.append(f'"{f}" ' + " and ".join(ws))
        out.append(f'  its own top {"down" if up == "down" else "to the " + up}, turn(id, colour, "{up}", F, ...) with F = ' + ", ".join(said))
    return [out[0] + " (left and right as seen from the front)"] + out[1:]


# (first halves, second halves, how they move). Measured on the meshes, every half degree. The kind in the connector list says
# which halves go together (hinge_39_on takes hinge_39_in).
_FLAT = "it turns flat, on the grid's plane, any angle from 0 (in line) to 180 (folded side by side), one way only: it folds to the side where the pin is"
_PIN = ", the corner where the two halves touch"
FLUSH = {frozenset(("3640", "3639")): 90}  # as drawn, at 90 the side of the one lies flat on the end of the other; the meshes, drawn in a little, meet only at 91
HINGES = [(("2429", "19952"), ("2430", "19953"), _PIN, _FLAT + "; bought as one part, 73983"),
          (("3831",), ("3830",), _PIN, _FLAT),
          (("3640",), ("3639",), ", 1 stud past its end, on its middle line", "it turns flat, on the grid's plane, any angle, up to 90 either way"),
          (("54672", "30540"), ("30541",), ", half a stud past its end, on its middle line", "it turns flat, on the grid's plane, and clicks every 22.5 degrees, up to 90 either way"),
          (("3937",), ("3938", "6134"), "", "the top half tips up, any angle, 0 to 90, one way")]


def _hinge_lines(e):
    """For part(): the pin of a hinge half, the half it takes, how far it moves, and the call."""
    cs = sorted(e.connectors, key=lambda c: (c.type.name, tuple(_kit(c.position)))); pins = [(i, c) for i, c in enumerate(cs) if c.type.name.startswith("hinge_")]
    if "Hinge" not in e.spec.name or not pins:
        return []
    i, c = pins[0]; pin = f"hinge: the pin [{i}] is at {_kit(c.position)[:2]}" + "{}, its axis " + ("upright" if abs(float(c.axis.z)) > .99 else "level")
    for firsts, seconds, where, how in HINGES:
        for mine, its in ((firsts, seconds), (seconds, firsts)):
            if e.ldraw_id in mine:
                return [f"{pin.format(where)}; takes {' or '.join(its)}; {how}", f'  the other half at an angle: r.swing("{its[0]}", colour, on=<this one>, angle=45)']
    if "Locking" not in e.spec.name:
        return [pin.format("")]
    return [pin.format("") + "; a click hinge: every 22.5 degrees. r.swing(half, colour, on=<this one>, angle=45)"]


def _step_lines(e):
    """For part(): stud holes that lie higher than the part's lowest ones (the thick end of most curved slopes)."""
    holes = [(i, _kit(c.position)) for i, c in enumerate(sorted(e.connectors, key=lambda c: (c.type.name, tuple(_kit(c.position))))) if c.type.name == "antistud" and float(c.axis.z) > .99]
    low = min((p[2] for _, p in holes), default=0); by = {}
    for i, p in holes:
        if p[2] - low > .9:
            by.setdefault(round(p[2] - low, 1), []).append(f"[{i}]")
    return ["a step underneath: stud holes " + "; ".join(f"{', '.join(v)} lie {k:g} plate{'s' * (k != 1)} higher than the lowest: they want {k:g} plate{'s' * (k != 1)} more under them" for k, v in sorted(by.items()))
            + ". Without that they hold nothing and a gap shows"] if by else []


def _cell_lines(e):
    """For part(): a part that reaches half a stud or more out of its grid cell sideways (7975, 5092, dishes): put() and base() count from the CELL's
    corner, and where the part itself then starts differs with the quarter turn. What stands out only as a clip, bar or pin is not counted."""
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import slicekit
    (lo, hi), out = slicekit.body(e), slicekit._outlines(e.ldraw_id)
    if out is None or max(max(lo[k] - out[1][0][k], out[1][1][k] - hi[k]) for k in (0, 1)) < .45:
        return []
    real = out[0]; reach = [(n, v) for n, v in zip(("left", "right", "front", "back"), (lo[0] - real[0][0], real[1][0] - hi[0], lo[1] - real[0][1], real[1][1] - hi[1])) if v > .05]
    def start(q):
        R = slicekit.rot_from("up", ("front", "right", "back", "left")[q]); a, b = slicekit._corner(R, (lo, hi)), slicekit._corner(R, real)
        return "(%s)" % ", ".join(n + ("%+.2f" % (b[k] - a[k]) if abs(b[k] - a[k]) > .05 else "") for k, n in enumerate("xy"))
    at = [start(q) for q in range(4)]
    return ["grid cell %g x %g studs, smaller than the part: at rot 0 it reaches out %s. put(id, colour, x, y, h, rot) takes the CELL's corner; the part itself then starts at %s" % (
        round(hi[0] - lo[0], 2), round(hi[1] - lo[1], 2), ", ".join("%.2f %s" % (v, n) for n, v in reach), at[0] + " at every rot" if len(set(at)) == 1 else ", ".join(at) + " at rot 0, 1, 2, 3")]


SIDES = {"front": (0, -1), "right": (1, 0), "back": (0, 1), "left": (-1, 0)}  # seen from above with x to the right and y to the back
FACING = {"up": ((-1, 0), (0, -1)), "right": ((0, 1), (-1, 0)), "down": ((1, 0), (0, 1)), "left": ((0, -1), (1, 0))}  # see _corner_lines


def _side_stud_lines(e):
    """For part(): which way the studs on a part's sides point, at each quarter turn, in turn() upright, and facing the viewer.
    Read from the stud connectors part() lists; studs that stand at a slant are named as such and not turned."""
    conns = sorted(e.connectors, key=lambda c: (c.type.name, tuple(_kit(c.position)))); by, slant = {}, []
    for i, c in enumerate(conns):
        if c.type.name not in ("stud", "open_stud") or abs(float(c.axis.z)) > 0.99:
            continue
        d = (float(c.axis.x), float(c.axis.y)); s = next((n for n, v in SIDES.items() if _dist(d, v) < 0.02), None)
        by.setdefault(s, []).append(i) if s else slant.append(i)
    num = lambda l: ", ".join(f"[{i}]" for i in l)
    out = [f"studs at a slant: {num(slant)}: their axis is in the list above"] if slant else []
    if not by:
        return out
    if len(by) == 4:
        return out + ["side studs on all four sides: " + "; ".join(f"{num(by[s])} {s}" for s in SIDES if s in by) + " at rot 0"]
    names = list(SIDES); sides = [s for s in names if s in by]; word = {v: n for n, v in SIDES.items()}
    turned = lambda k: " and ".join(names[(names.index(s) + k) % 4] for s in sides)
    up = {(1, 0): "right", (-1, 0): "left", (0, 1): "up", (0, -1): "down"}
    look = lambda F: " and ".join(up[tuple(SIDES[s][0] * FACING[F][0][k] + SIDES[s][1] * FACING[F][1][k] for k in (0, 1))] for s in sides)
    return out + ["side studs, seen from above at rot 0 (x right, y back; front = to the viewer): " + "; ".join(f"{num(by[s])} point {s}" for s in sides)
                  + "; at rot 1, 2, 3: " + ", ".join(turned(k) for k in (1, 2, 3)) + '. turn(id, colour, "up", F, ...) with F = "front", "right", "back", "left" is rot 0, 1, 2, 3',
                  '  and lying with its top to the viewer, turn(id, colour, "front", F, ...) with F = ' + ", ".join(f'"{F}" they point {look(F)}' for F in FACING)]


def _strip_lines(e):
    """For part(): where a strip of plates on edge starts that lies on the side studs of such bricks in a wall."""
    hs = {round(_kit(c.position)[2], 2) for c in e.connectors if c.type.name in ("stud", "open_stud") and abs(float(c.axis.z)) < .01}
    if not re.match(r"Brick\s+1 x\s+\d+ with Studs? on (1|One) Side", e.spec.name) or len(hs) != 1:
        return []
    return [f"a strip of plates on edge on it starts at h{next(iter(hs)) - 1.25:+g}, half a stud under the stud; the next one it can hold on sits 5 plates higher (2 studs): 2 plates between such bricks"]


GLASS = {"60592": "60601", "60593": "60602", "51239": "51266", "57894": "57895", "60596": "57895"}  # the pane of the frame's own size; each tried: joined, no overlap


def _with_lines(e):
    """For part(): the part made to go into this one, with the call."""
    if e.ldraw_id in GLASS:
        return [f'its glass is {GLASS[e.ldraw_id]}: r.attach("{GLASS[e.ldraw_id]}", colour, on=NAME, src=["pane_tab"], host_types=["frame_slot"])']
    if e.ldraw_id == "3700":
        return ['a side stud on the middle line of its 2 studs: half pin 4274 in the hole, put at (x, y, h), rot 0: r.pose("4274", colour, "up", "left", (x+1, y, h+1.75), point=(0, 0, 0)), stud to the front']
    return []


def _long_edge_lines(e):
    """For part(): which edge of a tile with one end cut at a slant is the long one; left and right in its name do not tell."""
    if not re.match(r"Tile .* Cut (Left|Right)\b", e.spec.name):
        return []
    from bricklayer.ldraw.conversion import LDrawVec
    rec = partdata.record(e.ldraw_id); v = [_studs(rec.ldraw_to_element_pose.apply(LDrawVec(*map(float, p)).to_position())) for p in rec.collision_mesh.vertices]
    ys = [p[1] for p in v]; long = lambda y: max(p[0] for p in v if abs(p[1] - y) < .03) - min(p[0] for p in v if abs(p[1] - y) < .03)
    front = long(min(ys)) > long(max(ys)); s = -1 if front else 1; names = list(SIDES); k = names.index("front" if front else "back")
    up = {(1, 0): "right", (-1, 0): "left", (0, 1): "top", (0, -1): "bottom"}
    return [f"its long edge lies {names[k]} at rot 0; at rot 1, 2, 3: " + ", ".join(names[(k + i) % 4] for i in (1, 2, 3)) + '; facing the viewer, turn(id, colour, "front", F, ...) with F = '
            + ", ".join(f'"{F}" {up[s * b[0], s * b[1]]}' for F, (a, b) in FACING.items())]


def _half_off(e):
    """{"x": [numbers], "y": [numbers]}: top studs (numbered as part() lists them) that stand half a stud off the 1x1 cells
    of the part's footprint (34103, jumper plates). Says nothing where the footprint is no whole number of studs, or where
    the part's two boxes disagree about it (lips, hooks, angled plates): there the cells are not known."""
    (lo, hi), (blo, bhi) = e.alignment_box, e.bounding_box
    conns = sorted(e.connectors, key=lambda c: (c.type.name, tuple(_kit(c.position))))
    out = {}
    for k in "xy":
        a, b = float(getattr(lo, k)), float(getattr(hi, k))
        if b - a < 0.9 or abs(b - a - round(b - a)) > 0.01 or max(abs(a - float(getattr(blo, k))), abs(b - float(getattr(bhi, k)))) > 0.02:
            continue
        nums = [i for i, c in enumerate(conns) if c.type.name in ("stud", "open_stud") and float(c.axis.z) > 0.99
                and abs((float(getattr(c.position, k)) - a + 0.5) % 1 - 0.5) < 0.02]  # on a cell's edge, not its middle
        if nums:
            out[k] = nums
    return out


def _sizes(text):
    """The sizes in a name or a question, as numbers: "Bracket 1 x 2 - 2 x 2" gives [(1, 2), (2, 2)]."""
    return [tuple(float(v) for v in re.split(r"\s*x\s*", m)) for m in re.findall(r"(?<![\w./])\d+(?:\.\d+)?(?:\s*x\s*\d+(?:\.\d+)?)+(?![\w./])", text.lower())]


def _fits(want, name):
    """0: the name's sizes begin with the wanted ones (2 x 4 is 4 x 2); 1: the same, with a height not asked for; 2: another size."""
    flat = lambda s: tuple(sorted(s[:2])) + s[2:]
    pairs = list(zip(want, _sizes(name)))
    if len(pairs) < len(want) or any(flat(w) != flat(s)[:len(w)] for w, s in pairs):
        return 2
    return int(any(len(w) != len(s) for w, s in pairs))


def _plain(spec, word, size):
    """Whether a part is the plain plate, tile or brick of w x d studs: its name says nothing else (the data of the 3 x 6 tile has no
    stud holes), or it has a stud hole under every stud, so that nothing is cut away."""
    if re.sub(r"[\d.]+(\s*x\s*[\d.]+)+", " ", spec.name.lower()).split() == [word]:
        return True
    e = bl.Element(spec.ldraw_id, bl.Color.WHITE); lo = e.alignment_box[0]
    at = {(float(c.position.x - lo.x), float(c.position.y - lo.y)) for c in e.connectors if c.type.name == "antistud" and abs(float(c.axis.z)) > 0.99}
    return sum(all(abs(v % 1 - 0.5) < 0.02 for v in p) for p in at) >= size[0] * size[1]


# words of the catalogue whose plural is not made with -s or -es; "hoves" is the catalogue's own spelling
_IRREGULAR = {"tooth": ["teeth"], "foot": ["feet"], "leaf": ["leaves"], "loaf": ["loaves"], "knife": ["knives"], "shelf": ["shelves"], "elf": ["elves"],
              "half": ["halves"], "wolf": ["wolves"], "scarf": ["scarves"], "hoof": ["hooves", "hoves"], "life": ["lives"], "staff": ["staves"],
              "mouse": ["mice"], "child": ["children"], "axis": ["axes"], "die": ["dice"], "cactus": ["cacti"], "antenna": ["antennae"]}


def _plurals(w):
    out = list(_IRREGULAR.get(w, [])) + [w + "s"]
    if re.search(r"(s|x|z|ch|sh|o)$", w):
        out.append(w + "es")
    if re.search(r"[^aeiou]y$", w):
        out.append(w[:-1] + "ies")
    if w.endswith("man"):  # man, woman, fireman
        out.append(w[:-3] + "men")
    return out


def _other_forms(w):
    """The singular and the plural forms a word may have in the catalogue, the word itself left out. Short words and sizes have none."""
    if len(w) < 3 or not w.isalpha():
        return []
    ones = [k for k, v in _IRREGULAR.items() if w in v]
    if not w.endswith("ss"):  # glass, cross
        ones += [c for c in (w[:-1], w[:-2], w[:-3] + "y", w[:-3] + "man") if len(c) > 2 and w in _plurals(c)]
    return [f for f in dict.fromkeys(ones + _plurals(w)) if f != w]


def _as_one(tokens):
    """The same words with two neighbours written as one, where the catalogue has that word: "lamp post" gives ["lamppost"]."""
    return [tokens[:i] + [a + b] + tokens[i + 2:] for i, (a, b) in enumerate(zip(tokens, tokens[1:]))
            if a.isalpha() and b.isalpha() and any(bl.search_parts(f, limit=1) for f in [a + b] + _other_forms(a + b))]


def _by_shape(tokens):
    """The catalogue's own names for a slanted tile (cut, triangular) and a wedge plate (wing), which "wedge" does not find."""
    odd = {"wedge", "slanted", "diagonal", "triangle", "angled"} & set(tokens); rest = [w for w in tokens if w not in odd]
    if not odd: return []
    if "tile" in rest or "tiles" in rest: return [rest + [w] for w in ("cut", "triangular", "angled") if w not in odd]
    return [["wing"] + [w for w in rest if w not in ("plate", "plates")]] if {"plate", "plates"} & set(rest) else []


def _search(text, want):
    """[(0, 1 or 2 as _fits() says, part)] for the words of `text` as they are written, the asked size first; 0 for all without a size."""
    hits = [(_fits(want, s.name) if want else 0, s) for s in bl.search_parts(text, limit=10 ** 6)]
    return sorted(hits, key=lambda t: t[0])  # sorted() keeps the search's order within a size


def _plain_first(hits, ids):
    """The same hits, within a size the printed and stickered copies (98100ps1, 3068bd01) last, when the plain part (98100, 3068b) is
    among `ids`, the numbers found. A print found by its own words ("telephone") stays where the search put it."""
    def copy(pid):
        m = re.fullmatch(r"(\d+[a-z]?)(?:p|d)[0-9a-z]{2,4}(?:c\d+)?", pid)
        return bool(m) and m[1] in ids
    return sorted(hits, key=lambda t: (t[0], copy(t[1].ldraw_id)))


def studs(e):
    """The studs of a part in words: "8 up", "1 up, 4 to the sides", "none"."""
    z = [float(c.axis.z) for c in e.connectors if c.type.name in ("stud", "open_stud")]
    n = (sum(v > .99 for v in z), sum(abs(v) < .01 for v in z), sum(v < -.99 for v in z)); n += (len(z) - sum(n),)
    return ", ".join(f"{k} {w}" for k, w in zip(n, ("up", "to the sides", "down", "at a slant")) if k) or "none"


def line_of(pid, with_studs=False):
    """One catalogue line: number, name, box (studs, height in plates, top studs counted) and, when asked, its studs."""
    e = bl.Element(pid, bl.Color.WHITE); lo, hi = (_kit(p) for p in e.bounding_box)
    return "%s; box %s" % (e.spec, " x ".join("%g" % round(b - a, 1) for a, b in zip(lo, hi))) + ("; studs: " + studs(e) if with_studs else "")


def find(*terms, limit=12, with_studs=False):
    """Print catalogue parts whose words hold ALL the terms, best first, each with its box: x by y in studs, height in plates,
    top studs counted (the box part() prints); a part comes before its printed and
    stickered copies: add "pattern" or "sticker" to find those. It searches names, not numbers. With a size among the terms ("plate", "5 x 5"; 5x5 and 4 x 2 will do) the parts
    of that size come first, and a line says so when there is none, or none that is a plain rectangle.
    The words as you wrote them come first. Then, under a line of their own, parts that hold the singular or plural of a word
    ("tooth": teeth), or two of your words as one ("lamp post": lamppost): as many as `limit` leaves, and the first four in any case.
    Returns how many parts it found; no part at all is said."""
    text = " ".join(terms).lower()
    want = _sizes(text)
    if want:
        text = re.sub(r"(?<=\d)\s*x\s*(?=\d)", " x ", text)
    tokens = re.findall(r"[a-z0-9]+", text)
    hits = _search(text, want)
    if {"hinge", "hinges", "hinged", "swivel", "pivot", "angle", "joint"} & set(tokens):
        print("  hinges that turn flat, for a wall at an angle: 2429 + 2430 (1 plate high), 3831 + 3830 (1 brick)")
    if {"pointer", "pointers", "dial", "dials", "clock", "clocks", "needle", "gauge"} & set(tokens):
        print("  a thin pointer, a clock hand, a needle on a dial: library/knowledge/dial.md")
    seen = {s.ldraw_id for _, s in hits}; more = []; used = []
    asked = set(tokens)
    for said in [tokens] + _by_shape(tokens) + _as_one(tokens):  # the words as asked; the catalogue's name for the shape; two words as one
        ways = [[w] + [f for f in _other_forms(w) if bl.search_parts(f, limit=1)] for w in said]
        changed = lambda way: sum(a != b for a, b in zip(way, said))
        for way in sorted((w for w in itertools.product(*ways) if (said is not tokens or changed(w)) and changed(w) < 4), key=changed):  # fewest changed words first
            new = [(k, s) for k, s in _search(" ".join(way), want) if s.ldraw_id not in seen and (k < 2 or not hits)]
            if new:
                seen |= {s.ldraw_id for _, s in new}; more += new
                used += [b for b in way if b not in asked and b not in used]
    hits, more = _plain_first(hits, seen), _plain_first(more, seen)
    if want:
        exact = [s for k, s in hits + more if k < 2]
        asked = " - ".join(" x ".join("%g" % v for v in w) for w in want)
        words = re.sub(r"[\d.]+( x [\d.]+)+", " ", text).split()
        plain = next((p for p in ("plate", "tile", "brick") if words in ([p], [p + "s"])), None)
        if not exact:
            print(f"  NO part of size {asked} in the catalogue holds these words" + (": the parts below only hold the numbers" if hits or more else ""))
        elif len(want) == 1 and plain and not any(_plain(s, plain, want[0]) for s in exact):
            print(f"  NO plain {plain} {asked} in the catalogue: each part of that size below is cut, round or another special shape")
    def show(found):
        for s in found:
            print("  " + line_of(s.ldraw_id, with_studs))
    show([s for _, s in hits[:limit]])
    if more:
        n = max(limit - len(hits), min(4, limit))
        print(f"  with {', '.join(used)} instead: {len(more)} other part{'s' * (len(more) > 1)}" + (f", the first {n}" if len(more) > n else ""))
        show([s for _, s in more[:n]])
    if not hits and not more and not (want and not exact):
        none = [w for w in dict.fromkeys(tokens) if not re.fullmatch(r"[\d.]+|x", w) and not any(bl.search_parts(f, limit=1) for f in [w] + _other_forms(w))]
        print("  NO part in the catalogue holds " + ("the word" + "s" * (len(none) > 1) + " " + ", ".join(none) if none else "all of these words: " + " ".join(tokens)))
    return len(hits) + len(more)