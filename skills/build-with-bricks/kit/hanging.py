"""hanging.py: the curve of a limp chain between two fixed ends, for Slice.hang() (library/knowledge/lines.md).

The rule: equal links, all in one upright plane. Along the chain the sideways pull H is the same everywhere, the upward pull grows from link to
link by one link's weight w, and each link points along the pull at its middle. So the tangent of the slope grows by the same amount each time:
    tan(slope of link i) = k * (i - c),   k = w / H.
Exact for equal links that hang by their joints. The two unknowns k and c come from the two ends. They are found by halving, not from a first guess:
at a given k the height between the ends only grows with -k * c, and on the curves of the right height the distance only shrinks as k grows.

An end link held by a bar at its middle (3249) would turn half a step away from the rule: the drawn curve differs by about 0.02 stud, by 0.1 where an end
hangs steeply (worked out for eight curves).
Nothing here knows friction, the play in the joints or how freely a link turns in its clip. Hang a short piece in real parts first."""
from __future__ import annotations
import math
import numpy as np

SAME = 0.01   # studs: two pitches this near are one
K = 1e7       # the steepest growth tried: the strands hang straight down


def joints(e):
    """(place where the link before joins, place where the next one joins), in studs, in the part's own frame, and the kind. None: the kit's data
    knows no such joints (a ready chain drawn as one shape, or a loose link of one)."""
    from slicekit import _studs
    by = {}
    for c in e.connectors:
        by.setdefault(c.type.name, []).append(_studs(c.position))
    for kind in sorted(by):
        if kind.startswith("hinge_") and kind.endswith("_on") and len(by[kind]) == 1 and len(by.get(kind[:-3] + "_in", ())) == 1:
            return by[kind][0], by[kind[:-3] + "_in"][0], kind[:-3]
    if len(by.get("bar", ())) == 1 and "clip" in by and "Chain" in e.spec.name:  # wide treads: a bar, and the clips of the next link's bar
        far = tuple(sum(p[k] for p in by["clip"]) / len(by["clip"]) for k in range(3)); bar = by["bar"][0]
        if abs(far[0] - bar[0]) < SAME and abs(far[2] - bar[2]) < SAME:
            return bar, far, "bar and clip"
    return None


class Link:
    """A chain link part: its two joints, its length from joint to joint, and where it is held when it is an end."""

    def __init__(self, pid, grip=None, last=False):
        from slicekit import el, _studs, _kit
        self.pid = pid; e = el(pid); got = joints(e)
        if got is None:
            raise ValueError(f"hang: {pid} ({e.spec.name}) has no joint to a next link in the kit's data" + (
                ": it is one shape and is not bent here; place it whole, or take links 14696 with 3249 at the ends" if "Span" in e.spec.name else "; links that join: 14696, 3711, 3249, 273, 3873, 57518"))
        self.start, self.end, self.kind = got
        self.pitch = math.dist(self.start, self.end); self.way = 1 if self.end[1] > self.start[1] else -1  # the joints lie along the part's own y
        cs = sorted(e.connectors, key=lambda c: (c.type.name, tuple(_kit(c.position))))
        if grip is None:  # a bar that is no joint (3249), else the free joint itself
            bars = [c for c in cs if c.type.name == "bar"]
            held = _studs(bars[0].position) if bars and self.kind != "bar and clip" else self.end if last else self.start
        elif isinstance(grip, int) and 0 <= grip < len(cs):
            held = _studs(cs[grip].position)
        else:
            raise ValueError(f"hang: {pid} has no connector number {grip}: it has {len(cs)}, counted from 0; part({pid!r}) lists them")
        if abs(held[2] - self.start[2]) > 0.02:
            raise ValueError(f"hang: connector {grip} of {pid} lies off the line through its two joints: not worked out. Take a bar or a joint on that line")
        self.aside = held[0] - self.start[0]                    # how far beside the chain the grip is, along the part's own x
        self.along = (held[1] - self.start[1]) * self.way       # how far along the link, from its first joint
        self.held = held; self.below = [abs(v - self.start[2]) for v in (_studs(e.bounding_box[0])[2], _studs(e.bounding_box[1])[2])]


def curve(weights, across, up):
    """The slopes (radians) of the links between two ends `across` apart sideways and `up` apart in height. weights = the length that counts of each link
    (the first and the last from the grip on). None: no hanging curve, the ends are nearer to each other than these links can hang."""
    w = np.array(weights, float); i = np.arange(len(w)) - (len(w) - 1) / 2
    def at(k):  # the curve of growth k whose ends have the right height
        lo, hi = -45.0, 45.0
        for _ in range(90):
            m = (lo + hi) / 2; t = k * i + math.sinh(m)
            lo, hi = (m, hi) if float((w * t / np.hypot(1, t)).sum()) < up else (lo, m)
        return k * i + math.sinh((lo + hi) / 2)
    reach = lambda t: float((w / np.hypot(1, t)).sum())
    if reach(at(K)) > across:
        return None
    lo, hi = -18.0, math.log(K)
    for _ in range(80):
        m = (lo + hi) / 2
        lo, hi = (m, hi) if reach(at(math.exp(m))) > across else (lo, m)
    return np.arctan(at(math.exp((lo + hi) / 2)))


def _weights(first, mid, last, n):
    return [first.pitch - first.along] + [mid.pitch] * (n - 2) + [last.along]


def _sag(ang, weights, across, up):
    """The deepest place under the straight line between the ends, in studs."""
    x = z = deep = 0.0
    for t, v in zip(ang, weights):
        x += v * math.cos(t); z += v * math.sin(t); deep = max(deep, up * x / across - z)
    return deep


def advice(n, a, b, part, ends, grips, flip):
    """What helps when two of the n links lie in each other. One link fewer and one more are tried, the chain alone, and only what is clean is named: between
    level ends every second number is; between ends of different height close together often none."""
    import contextlib, io
    from slicekit import Slice
    def clean(m):
        with contextlib.redirect_stdout(io.StringIO()):
            s = Slice("try")
            try:
                got = plan(a, b, links=m, part=part, ends=ends, grips=grips, flip=flip, advise=False)
            except ValueError:  # too short, or no curve
                return False
            for q in got["poses"]:
                s.pose(col="black", **q)
            return not s.check()["collisions"]
    good = [str(m) for m in (n - 1, n + 1) if m > 1 and clean(m)]
    return f"Take {' or '.join(good)} links, or move the ends apart" if good else "Move the ends apart: one link more or fewer does not help (both tried)"


def plan(a, b, links=None, sag=None, part="14696", ends="3249", grips=(None, None), flip=False, advise=True):
    """See Slice.hang(). Returns a dict: poses (a list of arguments for r.pose()), links, sag and low in plates, bend in degrees, says."""
    if (links is None) == (sag is None):
        raise ValueError("hang: give either links=<how many> or sag=<plates under the straight line between the ends>")
    pair = (ends, ends) if isinstance(ends, str) or ends is None else tuple(ends); pair = [p or part for p in pair]
    first, mid, last = Link(pair[0], grips[0]), Link(part), Link(pair[1], grips[1], last=True)
    for l in (first, last):
        if l.kind != mid.kind or abs(l.pitch - mid.pitch) > SAME or l.way != mid.way:
            raise ValueError(f"hang: {l.pid} and {part} are no links of one chain: from joint to joint {l.pitch:g} and {mid.pitch:g} studs ({l.kind}, {mid.kind})")
    A, B = ((float(p[0]), float(p[1]), float(p[2]) * .4) for p in (a, b)); roll = -1 if flip else 1
    dx, dy, up = (q - p for p, q in zip(A, B)); flat = math.hypot(dx, dy)
    beside = [-l.aside * mid.way * roll for l in (first, last)]  # from the grip to the chain's plane, to the right seen from a to b
    off = beside[0] - beside[1]
    if flat <= abs(off) + 1e-6:
        raise ValueError(f"hang: on the plan the ends are {flat:.2f} studs apart: one above the other there is no upright plane to hang in. Move one sideways, or hang a straight chain from one end")
    across = math.sqrt(flat ** 2 - off ** 2)
    t = ((across * dx - off * dy) / flat ** 2, (across * dy + off * dx) / flat ** 2); right = (t[1], -t[0])
    straight = math.hypot(across, up)
    reach = lambda n: sum(_weights(first, mid, last, n)); least = 2
    while reach(least) <= straight + 1e-9:
        least += 1
    def solve(n):
        ws = _weights(first, mid, last, n); ang = curve(ws, across, up)
        return None if ang is None else (ang, ws, _sag(ang, ws, across, up))
    near = []
    if links is None:
        if sag <= 0:
            raise ValueError(f"hang: sag={sag:g}: plates under the straight line between the ends, more than 0. A straight line: a ready string (lugs())")
        memo = {}
        def deep(n):  # with the ends close together every second number of links may have no curve
            if n not in memo: memo[n] = solve(n)
            return memo[n]
        hi = least
        while deep(hi) is None or deep(hi)[2] < sag * .4:
            if hi > 4000: raise ValueError(f"hang: more than 4000 links for a sag of {sag:g} plates")
            lo = hi; hi = hi + 1 if deep(hi) is None else hi * 2
        lo = least
        while hi - lo > 4:
            m = (lo + hi) // 2; m += deep(m) is None
            lo, hi = (m, hi) if deep(m) is not None and deep(m)[2] < sag * .4 else (lo, m)
        near = [n for n in range(max(least, lo - 2), hi + 3) if deep(n) is not None]
        n = min(near, key=lambda n: abs(deep(n)[2] - sag * .4)); got = deep(n)
        near = [f"{m}: {memo[m][2] / .4:.1f}" for m in near if 0 < abs(m - n) <= 2]
    else:
        n = int(links)
        if n != links or n < 2:
            raise ValueError(f"hang: links={links}: a whole number, 2 or more")
        if n < least:
            raise ValueError(f"hang: the chain is too short: {n} links reach {reach(n):.2f} studs from grip to grip, the ends are {straight:.2f} apart. At least {least} links, and more for a sag")
        got = solve(n)
    if got is None:
        raise ValueError(f"hang: the ends are {across:.2f} studs apart on the plan, nearer than {n} links can hang: the lowest link lies across between the two strands. "
                         + (advice(n, a, b, part, ends, grips, flip) if advise else ""))
    ang, ws, deep_ = got; poses = []; p = [A[0] + beside[0] * right[0], A[1] + beside[0] * right[1], A[2]]; low = tuple(p)
    for i, (l, s) in enumerate(zip([first] + [mid] * (n - 2) + [last], ang)):
        d = (math.cos(s) * t[0], math.cos(s) * t[1], math.sin(s)); rise = (-math.sin(s) * t[0], -math.sin(s) * t[1], math.cos(s))
        back = l.along if i == 0 else 0.0  # p is the first joint of every link, for the first one its grip
        j = [p[k] - back * d[k] for k in range(3)]
        poses.append(dict(p=l.pid, up=tuple(roll * v for v in rise), front=tuple(-l.way * v for v in d), centre=(j[0], j[1], j[2] / .4), point=(l.start[0], l.start[1], l.start[2] / .4)))
        p = [p[k] + ws[i] * d[k] for k in range(3)]
        if p[2] < low[2]: low = tuple(p)
    want = [B[0] + beside[1] * right[0], B[1] + beside[1] * right[1], B[2]]
    if math.dist(p, want) > 1e-5:
        raise ValueError(f"hang: the curve misses its end by {math.dist(p, want):.5f} stud: not placed")
    bend = max(abs(math.degrees(q - s)) for q, s in zip(ang, ang[1:])); low = (low[0], low[1], low[2] / .4); under = min(a[2], b[2]) - low[2]
    says = (f"{n} links of {mid.pitch:g} studs; {deep_ / .4:.1f} plates of sag under the straight line between the ends; lowest joint at ({low[0]:.2f}, {low[1]:.2f}, {low[2]:.2f})"
            + (f", {under:.1f} plates under the lower end" if under > .05 else ": the lower end itself") + f"; the links reach {mid.below[1 if flip else 0] / .4:.1f} plates lower; sharpest bend between two links {bend:.0f} degrees"
            + (f"; the chain hangs {abs(beside[0]):.2f} stud to the {'right' if beside[0] > 0 else 'left'} of its ends, seen from a to b" if abs(beside[0]) > .01 else "")
            + ("; nearly taut: it pulls hard on both ends" if reach(n) < straight * 1.005 else "") + ("; fewer links do not reach" if links is None and n == least and deep_ / .4 > sag + .05 else "") + (f". Sag with other numbers of links: {', '.join(near)}" if near else ""))
    return {"poses": poses, "links": n, "sag": deep_ / .4, "low": low, "bend": bend, "says": says}
