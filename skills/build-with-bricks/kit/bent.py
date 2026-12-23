"""bent.py: a bent hose, soft axle or cable as ONE part of the kit (library/knowledge/bent-hoses.md). bending.py finds the curve and places it.

The kit's parts are rigid shapes out of a catalogue. A bent part is made here as one more shape: the straight part's own mesh laid along a curve, with its
connectors along the same curve. It gets a number of its own, the real one first (76324-bent-3f2a1c), so it is one part for every check.

In the file it is what recorded sets do with such parts: a sub-file of its own, referenced once, in the colour of that line, its content many short pieces of the
part in colour 16. Any program that reads LDraw draws it. The header calls it an unofficial part, so a program that counts parts can count one. The curve stands in comment
lines (BENT PART, BENT KNOT), from which the kit reads the part back. 948 such sub-files in 1,821 recorded files also carry the editing lines of the program that made
them; those are left out here, because that program would then draw the hose anew from them.

The curve: knots (a place and a direction), a cubic between each two, whose handles are those of a circle. Lengths here are LDU (20 = 1 stud), frames LDraw's."""
from __future__ import annotations
import hashlib, math, re

LIMIT = 2.0    # LDU, 0.1 stud: so much the drawn curve may be longer or shorter than the part
TURN = 3.0     # degrees a drawn piece may turn at most
INFO: dict = {}  # bent id -> {part, kind, length, drawn, radius, knots, roll, at}
MARK = re.compile(r"^0\s+//\s+BENT PART\s+(\S+)(?:.*?\bROLL\s+(\S+))?", re.M)
KNOT = re.compile(r"^0\s+//\s+BENT KNOT\s+(.+)$", re.M)
TEN = "11.5L, 19L and 10L hoses with a bar at each end"
EDGE = 2.0     # LDU, 0.1 stud: a bent part's bars stop short of its tips by so much (a short bar at a tip by half of it, its middle kept). A clip whose middle is
# at the tip (tails 0) is half empty and holds nothing, whether the part is bent there or runs straight. In a hollow stud the
# clip lies 0.2 stud down. Measured in 85861 and 3062b: a Flex hose 71192 is held by that clip from tails 0.18, a soft axle 32202 from 0.05 (its bar starts
# nearer its tip). The tip's end itself holds where it stands in the stud's mouth (its post in the open stud): 3062b at tails 0, 85861 at 0.02, not 0.05; between
# that and the clip nothing holds. r.bend says so when a clip or hollow stud at an end does not hold it; at tails 0.2 or more every one of these holds

# The tightest bend of each kind, as a radius in studs, measured over 1 stud of hose: (tightest, usual, where from). Read from the curves that recorded sets draw
# (paths that turn 25 to 360 degrees). They are drawings by many hands after real sets, NOT measurements on parts: a warning, not a limit.
SETS = "the tightest and the lower quarter of %s bends drawn in %s recorded sets"
KINDS = {
    "flex": ("Flex-System hose (a stiff 3 mm tube)", 1.0, 2.2, SETS % (18, 7)),
    "axle": ("soft axle", 1.4, 3.8, SETS % (11, 3)),
    "ribbed": ("ribbed hose", 0.7, 1.0, SETS % (27, 13)),
    "ten": ("hose with a bar at each end", 0.85, 1.5, "the one bend drawn in a recorded set, and the tightest of the segments the LDraw library has for it"),
    "link": ("8.5L hose", 0.45, 0.75, SETS % (52, 28)),
    "cable": ("cable with a ring at each end", 0.8, 1.0, SETS % (4, 2)),
}
I3 = (1, 0, 0, 0, 1, 0, 0, 0, 1)


def _recipe(pid):
    """(kind, axis, raw place of the first end, length, stiff length at each end, rigid pieces [(file, raw place, matrix, middle)], stretched [(file, from, to, matrix of a length)]),
    as the part's own LDraw file lays them along its axis; None for a part that is not bent here. The self-test compares it with the LDraw library."""
    from bricklayer.ldraw import partdata
    t = partdata.taxonomy(pid)
    if t is None or len(pid) < 4: return None  # 75 and 78 are old general numbers that name no length
    n = re.sub(r"\s+", " ", t.name)
    m = re.fullmatch(r"Technic Flex-System Hose \d+L \((\d+)LDU\)", n)
    if m:
        L = float(m[1]); return "flex", "y", 0.0, L, 0.0, [("u9053.dat", 0, I3, .5), ("u9053.dat", L, (-1, 0, 0, 0, -1, 0, 0, 0, 1), L - .5)], [("77.dat", 1, L - 1, lambda d: (1, 0, 0, 0, d, 0, 0, 0, 1))]
    m = re.fullmatch(r"Technic Axle Flexible (\d+)", n)
    if m:
        c = 10.0 * int(m[1]); rigid = [("stud3a.dat", 20 - c, (0, 5, 0, -1, 0, 0, 0, 0, 1), 10 - c), ("stud3a.dat", c - 20, (0, -5, 0, 1, 0, 0, 0, 0, 1), c - 10)]
        for k in range(5):
            rigid += [("s\\faxle%d.dat" % (k + 1), 24 - c + 4 * k, (-1, 0, 0, 0, 1, 0, 0, 0, -1), 22 - c + 4 * k), ("s\\faxle%d.dat" % (k + 1), c - 24 - 4 * k, (1, 0, 0, 0, -1, 0, 0, 0, -1), c - 22 - 4 * k)]
        return "axle", "x", -c, 2 * c, 20.0, rigid, [("axlehol8.dat", 40 - c, c - 40, lambda d: (0, d, 0, -1, 0, 0, 0, 0, 1))]
    if re.fullmatch(r"Technic Ribbed Hose \d+L", n):
        lo, hi = partdata.record(pid).ldraw_bounds; ribs = round((hi.x - lo.x + .4) / 6.25); c = 3.125 * ribs; at = [3.125 - c + 6.25 * k for k in range(ribs)]
        mid, left = (0, 1, 0, 1, 0, 0, 0, 0, 1), (0, -1, 0, 1, 0, 0, 0, 0, 1)
        return "ribbed", "x", -c, 2 * c, min(20.0, c / 2), [("71944k01.dat" if k in (0, ribs - 1) else "71944k02.dat", a, mid if k else left, a) for k, a in enumerate(at)], []
    if pid in ("27328", "57539", "14301"):
        a, b, L, first, step, count, one, seg, two = {
            "27328": (0, 160, 200, 11.4, 5.72, 25, (0, -1, 0, 1, 0, 0, 0, 0, 1), (0, -1, 0, 1, 0, 0, 0, 0, 1), (0, 1, 0, 1, 0, 0, 0, 0, -1)),
            "57539": (0, 340, 380, 13.4, 5.8, 55, (0, -1, 0, 1, 0, 0, 0, 0, 1), (0, -1, 0, 1, 0, 0, 0, 0, 1), (0, 1, 0, -1, 0, 0, 0, 0, 1)),
            "14301": (20, 210, 230, 27.2903, 5.24440, 33, (0, 1, 0, 0, 0, 1, 1, 0, 0), (0, 1, 0, 0, 0, 1, 1, 0, 0), (0, -1, 0, 0, 0, 1, 1, 0, 0))}[pid]
        return "ten", "x", a - 20.0, float(L), 28.0, [(pid + "k01.dat", a, one, a - 10), (pid + "k01.dat", b, two, b + 10)] + [(pid + "k02.dat", first + step * k, seg, first + step * k) for k in range(count)], []
    if pid in ("73590a", "73590b"):
        end = "752.dat" if pid[-1] == "a" else "750.dat"; l, r = (0, -1, 0, 1, 0, 0, 0, 0, 1), (0, 1, 0, 1, 0, 0, 0, 0, 1)
        rigid = [(end, -70, l, -79), (end, 70, r, 79), ("755.dat", -70, r, -70), ("755.dat", 70, (0, -1, 0, 1, 0, 0, 0, 0, -1), 70), ("756.dat", 1, r, 1)]
        for k in range(25): rigid += [("754.dat", -3.56 - 2.56 * k, (0, -1, 0, 1, 0, 0, 0, 0, -1), -3.56 - 2.56 * k), ("754.dat", 3.56 + 2.56 * k, r, 3.56 + 2.56 * k)]
        return "link", "x", -88.0, 176.0, 24.0, rigid, []
    if pid == "27965":
        return "cable", "x", -210.0, 420.0, 30.0, [("27965k01.dat", -210, (0, 1, 0, 0, 0, 1, -1, 0, 0), -195), ("27965k01.dat", 210, (0, -1, 0, 0, 0, 1, -1, 0, 0), 195)], [("27965k02.dat", -180, 180, lambda d: (0, d, 0, 0, 0, 1, -1, 0, 0))]
    return None


def length(pid):
    """(kind, length, stiff length at each end) in LDU. ValueError for a part that is not bent here, with what is."""
    r = _recipe(pid)
    if r is None:
        raise ValueError(f"bend: {pid} is not a part the kit can bend. It bends: Flex-System hoses (76324 9L, 71192 16L, 76270 17L, 71582 18L ...; find(\"flex-system hose\")), soft axles (32580, 32199 to 32202, 32235), "
                         f"ribbed hoses (71944 6L ... 22678 31L; find(\"ribbed hose\")), the {TEN} (14301, 57539, 27328), the 8.5L hoses 73590a and 73590b, the cable 27965. A slack chain: r.hang; a string is drawn straight")
    return r[0], r[3], r[4]


class Curve:
    """The curve through knots [(x, y, z, dx, dy, dz)], laid out so that the part's length L fits on it. at(s) gives places and frames, s in LDU of the part."""

    def __init__(self, knots, L, roll=0.0):
        import numpy as np
        K = np.array(knots, float); P = K[:, :3]; D = K[:, 3:] / np.linalg.norm(K[:, 3:], axis=1)[:, None]; X, T = [], []; u = np.linspace(0, 1, 25)[:, None]; self.at_knots = [0.0]; s = 0.0
        for p, q, a, b in zip(P, P[1:], D, D[1:]):
            c = np.linalg.norm(q - p); h = c / (3 * math.cos(math.acos(max(-1.0, min(1.0, float(a @ b)))) / 4) ** 2)
            p1, p2 = p + a * h, q - b * h; x = (1 - u) ** 3 * p + 3 * (1 - u) ** 2 * u * p1 + 3 * (1 - u) * u * u * p2 + u ** 3 * q
            t = (1 - u) ** 2 * (p1 - p) + 2 * (1 - u) * u * (p2 - p1) + u * u * (q - p2); t /= np.linalg.norm(t, axis=1)[:, None]
            g = np.linalg.norm(np.diff(x, axis=0), axis=1); w = 1 + (np.arccos(np.clip((t[1:] * t[:-1]).sum(1), -1, 1)) ** 2) / 24  # an arc is longer than its chord
            X.append(x if not X else x[1:]); T.append(t if not T else t[1:]); self.at_knots.append(self.at_knots[-1] + float((g * w).sum()))
        self.x, self.t = np.concatenate(X), np.concatenate(T)
        g = np.linalg.norm(np.diff(self.x, axis=0), axis=1); turn = np.arccos(np.clip((self.t[1:] * self.t[:-1]).sum(1), -1, 1))
        self.s = np.r_[0, np.cumsum(g * (1 + turn ** 2 / 24))]; self.drawn = float(self.s[-1]); self.s *= L / self.drawn; self.L = L
        self.at_knots = [v * L / self.drawn for v in self.at_knots]; self.turn = np.r_[0, np.cumsum(turn)]
        # the frame: a side vector carried along the curve without twist; it starts in the plane of the first bend
        k = int(np.argmax(turn > 1e-5)) if (turn > 1e-5).any() else None; t0 = self.t[0]
        n = self.t[k + 1] - t0 if k is not None else np.eye(3)[int(np.argmin(abs(t0)))]; n = n - t0 * (n @ t0); n /= np.linalg.norm(n); N = [n]
        for a, b in zip(self.t, self.t[1:]):
            ax = np.cross(a, b); n = N[-1] + np.cross(ax, N[-1]) + np.cross(ax, np.cross(ax, N[-1])) / (1 + a @ b); n = n - b * (n @ b); N.append(n / np.linalg.norm(n))
        N = np.array(N); B = np.cross(self.t, N); r = math.radians(roll); self.n = N * math.cos(r) + B * math.sin(r)

    def at(self, s):
        """(places, directions, side vectors, third vectors) at the lengths s; outside the part straight on."""
        import numpy as np
        s = np.atleast_1d(np.asarray(s, float)); c = np.clip(s, 0, self.L); f = lambda v: np.stack([np.interp(c, self.s, v[:, k]) for k in range(3)], 1)
        x, t, n = f(self.x), f(self.t), f(self.n); t /= np.linalg.norm(t, axis=1)[:, None]; n -= t * (n * t).sum(1)[:, None]; n /= np.linalg.norm(n, axis=1)[:, None]
        return x + t * (s - c)[:, None], t, n, np.cross(t, n)

    def turned(self, a, b):
        """Degrees the curve turns between the lengths a and b."""
        import numpy as np
        p, q = np.interp([a, b], self.s, self.turn); return math.degrees(float(q - p))

    def radius(self):
        """(radius, place): the tightest bend, in LDU, measured over 1 stud (20 LDU) of the curve as drawn (a file whose knots are scaled is measured as it is drawn,
        not stretched back to the part's length); the place along the part."""
        import numpy as np
        f = self.drawn / self.L; s = self.s * f; D = self.drawn
        if D <= 20: return (D / max(math.radians(self.turned(0, self.L)), 1e-9), self.L / 2)
        a = np.arange(0, D - 20 + 1e-9, 1.0); w = np.interp(a + 20, s, self.turn) - np.interp(a, s, self.turn); k = int(np.argmax(w)); return 20 / max(float(w[k]), 1e-9), (float(a[k]) + 10) / f


AXES = {"x": ((1, 0, 0), (0, 1, 0), (0, 0, 1)), "y": ((0, 1, 0), (0, 0, 1), (1, 0, 0))}  # raw place -> (along, side, third)


def pieces(pid, curve):
    """The drawn pieces: [(file, place, matrix of 9)], in the order of the part's own length."""
    import numpy as np
    kind, axis, a0, L, stiff, rigid, long = _recipe(pid); Q = np.array(AXES[axis], float); out = []
    for f, a, M, mid in rigid:
        x, t, n, b = (v[0] for v in curve.at(mid - a0)); R = np.stack([t, n, b], 1); out.append((mid - a0, f, x + t * (a - mid), R @ Q @ np.array(M, float).reshape(3, 3)))
    for f, a, e, M in long:
        cut = [a - a0]
        while cut[-1] < e - a0 - 1e-6:  # on as far as the curve turns by TURN; a straight stretch is one piece
            s, lo, hi = cut[-1], 0.5, e - a0 - cut[-1]
            if curve.turned(s, s + hi) > TURN:
                for _ in range(30): m = (lo + hi) / 2; lo, hi = (m, hi) if curve.turned(s, s + m) <= TURN else (lo, m)
                hi = lo
            rest = e - a0 - s; cut.append(e - a0 if rest - hi < .5 else s + hi)
        x, _, _, _ = curve.at(cut)
        for s, q, p, r in zip(cut, cut[1:], x, x[1:]):
            _, _, n, _ = (v[0] for v in curve.at((s + q) / 2)); d = float(np.linalg.norm(r - p)); t = (r - p) / d
            e = 6 * math.tan(math.radians(min(curve.turned(s, q), TURN)) / 2); p = p - t * e; d += 2 * e; n  # a little longer at both ends: no open wedge on the outside of the bend
            n = n - t * (n @ t); n /= np.linalg.norm(n)
            out.append(((s + q) / 2, f, p, np.stack([t, n, np.cross(t, n)], 1) @ Q @ np.array(M(d), float).reshape(3, 3)))
    return [(f, p, M) for _, f, p, M in sorted(out, key=lambda v: v[0])]


def _mesh(pid, curve):
    """The straight part's collision mesh laid along the curve. Long faces are cut first, so that they can follow it."""
    import numpy as np
    from bricklayer.ldraw import partdata
    from bricklayer.ldraw.meshes import Mesh
    _, axis, a0, L, _, _, _ = _recipe(pid); m = partdata.record(pid).collision_mesh; V = m.vertices @ np.array(AXES[axis], float).T; T = V[m.faces]; T[:, :, 0] -= a0; done = []
    while len(T):
        a = T[:, :, 0]; span = a.max(1) - a.min(1); mid = (a.max(1) + a.min(1)) / 2; turn = np.interp(a.max(1), curve.s, curve.turn) - np.interp(a.min(1), curve.s, curve.turn)
        ok = (span <= 2.5) | (turn <= math.radians(TURN)); done.append(T[ok]); T = T[~ok]
        if not len(T): break
        e = abs(T[:, :, 0] - np.roll(T[:, :, 0], -1, 1)); k = e.argmax(1); i = np.arange(len(T)); p, q, r = T[i, k], T[i, (k + 1) % 3], T[i, (k + 2) % 3]; h = (p + q) / 2
        T = np.concatenate([np.stack([p, h, r], 1), np.stack([h, q, r], 1)])
    F = np.concatenate(done).reshape(-1, 3); x, t, n, b = curve.at(F[:, 0]); F = x + n * F[:, 1:2] + b * F[:, 2:3]
    U, inv = np.unique(np.round(F, 5), axis=0, return_inverse=True); return Mesh(U, np.asarray(inv).reshape(-1, 3).astype(np.int32))


_thick: dict = {}


def thickness(pid):
    """How thick the part is between its stiff ends (LDU), from its own collision mesh: twice the farthest point from its line."""
    if pid not in _thick:
        import numpy as np
        from bricklayer.ldraw import partdata
        _, axis, a0, L, stiff, _, _ = _recipe(pid); V = partdata.record(pid).collision_mesh.vertices @ np.array(AXES[axis], float).T; s = V[:, 0] - a0
        mid = (s > stiff) & (s < L - stiff); V = V[mid] if mid.sum() > 8 else V; _thick[pid] = 2 * float(np.hypot(V[:, 1], V[:, 2]).max())
    return _thick[pid]


def crossing(pid, curve):
    """(how near in LDU, place a, place b along it) where the part comes back on itself closer than its thickness, at places more than twice that apart along it; else None."""
    import numpy as np
    t = thickness(pid); x, s = curve.x, curve.s; f = curve.drawn / curve.L; d = np.linalg.norm(x[:, None, :] - x[None, :, :], axis=2); far = abs(s[:, None] - s[None, :]) * f > 2 * t + 1e-6
    d = np.where(far, d, np.inf); i, j = np.unravel_index(int(np.argmin(d)), d.shape)  # along it as drawn: a file with scaled knots is judged as drawn
    return (float(d[i, j]), float(s[i]), float(s[j])) if d[i, j] < t else None


def grips(pid, curve):
    """What holds the bent part, as [(connector type, place along it, half its length)] in LDU; -1 or 1 in place of a half length: an end that points along or against the
    curve. Flex-System hose: a bar all along but the last of it at each tip (EDGE), its ends as any bar's. Soft axle, the hoses with bars: a bar at each end; a soft axle is also an axle between them (recorded
    sets lead it through pin holes and axle holes). Ribbed hose: a hole at each end that takes a pin or an axle, 1 stud deep and straight so far (in recorded sets 92 of 98 ends sit on one).
    8.5L hose: a stud hole at each end. Cable: a bar beside each ring; its rings are not used."""
    kind, _, _, L, stiff, _, _ = _recipe(pid); out = []
    def along(type_, a, b, tips=0.0):  # every knot of a bend a short one; a straight stretch one long one. tips: so much shorter where it reaches a tip
        k = [s for s in curve.at_knots if a - 1e-6 <= s <= b + 1e-6]; k = sorted({round(v, 6) for v in [a, *k, b]}); bend = [curve.turned(p, q) > .05 for p, q in zip(k, k[1:])]
        for i, s in enumerate(k):  # a short one keeps its middle, where its knot is: a clip there lies on its line
            if (i and bend[i - 1]) or (i < len(bend) and bend[i]): m = min(max(s, a + 4), b - 4); out.append((type_, m, 4.0 - (tips / 2 if m - 4 <= a + 1e-6 or m + 4 >= b - 1e-6 else 0)))
        i = 0
        while i < len(bend):
            if bend[i]: i += 1; continue
            j = i
            while j < len(bend) and not bend[j]: j += 1
            p, q = k[i] + (4 if i else tips), k[j] - (4 if j < len(bend) else tips); i = j
            if q - p >= 4: out.append((type_, (p + q) / 2, (q - p) / 2))
    if kind == "flex": along("bar", 0, L, EDGE)
    if kind == "axle": along("axle", 40, L - 40)
    if kind in ("axle", "ten"): out += [("bar", 10, 10.0 - EDGE / 2), ("bar", L - 10, 10.0 - EDGE / 2)]
    if kind in ("flex", "axle", "ten"): out += [("post", 0, 1), ("post", L, -1)]
    if kind == "ribbed": h = stiff / 2; out += [("pin_hole", h, h), ("pin_hole", L - h, h)]
    if kind == "link": out += [("antistud", 0, 1), ("antistud", L, -1)]
    if kind == "cable": out += [("bar", 18, 12.0), ("bar", L - 18, 12.0)]
    return out


def make(pid, knots, roll=0.0):
    """Makes the bent part known to the kit and returns its id. knots: [(x, y, z, dx, dy, dz)] in LDU, LDraw's axes, the first at the part's first end."""
    import numpy as np
    from bricklayer.ldraw import partdata
    from bricklayer.ldraw.meshes import default_store
    from bricklayer.parts import catalog
    from bricklayer.io import reader
    kind, L, _ = length(pid); knots = [tuple(round(float(v), 4 if k < 3 else 7) + 0.0 for k, v in enumerate(q)) for q in knots]; roll = round(float(roll), 2)
    bid = "%s-bent-%s" % (pid, hashlib.sha1(repr((pid, knots, roll)).encode()).hexdigest()[:6])
    if bid in INFO: return bid
    known = partdata.part_ids()  # asked before the new row is in: what find() searches stays the catalogue
    if not getattr(catalog.part_exists, "bent", False):
        def exists(part_id): return part_id in INFO or part_id in known
        exists.bent = True; catalog.part_exists = reader.part_exists = exists
    c = Curve(knots, L, roll); m = _mesh(pid, c); lo, hi = m.bounds; rows = []
    turn = lambda v: (float(v[0]), float(v[2]), float(-v[1]))  # LDraw's axes to the kit's
    for type_, s, half in grips(pid, c):
        x, t, n, _ = (v[0] for v in c.at(s)); end = type_ in ("post", "antistud"); t = t * half if end else t
        rows.append({"type": type_, "pos": [float(v) for v in x], "axis": turn(t), "side": turn(n), "length": 0.0 if end else float(half)})
    partdata._parts("part_geometry.json")[bid] = {"bbox": [[float(v) - .25 for v in lo], [float(v) + .25 for v in hi]]}
    partdata._parts("part_connectivity_overrides.json")[bid] = {"connectors": rows}
    partdata._parts("part_taxonomy.json")[bid] = partdata._parts("part_taxonomy.json")[pid] + ", bent"
    store = default_store(); store._index[bid] = store.category(pid); store._cache[bid] = m
    r, at = c.radius(); INFO[bid] = {"part": pid, "kind": kind, "length": L, "drawn": c.drawn, "radius": r, "radius_at": at, "knots": knots, "roll": roll, "curve": c, "cross": crossing(pid, c)}
    return bid


def number(bid):
    """The real part number of a bent part's id (or of a file name); anything else as it is."""
    return re.sub(r"-bent-[0-9a-f]{6}(?=$|\.)", "", bid)


# ------------------------------------------------------------------------------------------------ the file
def _num(v): return ("%.5f" % (float(v) + 0.0)).rstrip("0").rstrip(".").replace("-0", "0") if abs(v) < 5e-6 else ("%.5f" % v).rstrip("0").rstrip(".")


def block(bid):
    """The sub-file of a bent part."""
    from bricklayer.ldraw import partdata
    q = INFO[bid]; out = [f"0 FILE {bid}.dat", "0 " + partdata._parts("part_taxonomy.json")[bid], f"0 Name: {bid}.dat", "0 Author: built with the build-with-bricks kit", "0 !LDRAW_ORG Unofficial_Part", "0 BFC CERTIFY CCW",
                          f"0 // BENT PART {q['part']} LENGTH {q['length']:g} ROLL {q['roll']:g} (LDU). One real part, bent; the kit reads its curve from the BENT KNOT lines: keep them"]
    out += ["0 // BENT KNOT " + " ".join(f"{v:g}" if k < 3 and v == int(v) else repr(v) for k, v in enumerate(k6)) for k6 in q["knots"]]
    return out + ["1 16 %s %s %s" % (" ".join(_num(v) for v in p), " ".join(_num(v) for v in M.flatten()), f) for f, p, M in pieces(q["part"], q["curve"])]


def whole(text, title="model"):
    """An LDraw text with the sub-files of the bent parts it names; the same text when it names none."""
    ids = [b for b in dict.fromkeys(l.split()[-1][:-4] for l in text.splitlines() if l.startswith("1 ") and "-bent-" in l) if b in INFO]
    return text if not ids else join(text, ["\n".join(block(b)) for b in ids], title)


def join(text, blocks, title="model"):
    """Main lines and sub-files as one file."""
    return text if not blocks else f"0 FILE {title}.ldr\n" + text.rstrip("\n") + "\n" + "\n".join(b.rstrip("\n") for b in dict.fromkeys(blocks)) + "\n"


def split(text):
    """(the text without the sub-files of bent parts, [those sub-files]). Nothing else is touched."""
    if "BENT PART" not in text: return text, []
    parts = re.split(r"(?m)^(?=0\s+FILE\s)", text); return "".join(p for p in parts if not MARK.search(p)), [p for p in parts if MARK.search(p)]


def absorb(text):
    """For the reader: every bent part's sub-file becomes one part line. A sub-file whose curve cannot be read stays as it is."""
    main, subs = split(text); name = {}
    for b in subs:
        m = MARK.search(b)
        try: name[re.match(r"0\s+FILE\s+(.+)", b)[1].strip().lower()] = make(m[1], [tuple(map(float, k.split())) for k in KNOT.findall(b)], float(m[2] or 0))
        except (ValueError, IndexError): main += "\n" + b
    out = []
    for l in main.splitlines():
        q = l.split(None, 14)
        if len(q) == 15 and q[0] == "1" and q[14].strip().lower() in name: l = " ".join(q[:14] + [name[q[14].strip().lower()] + ".dat"])
        out.append(l)
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------------------------------------ the check K-BEND
def holds(p, others):
    """[(place along the bent part in LDU, the other part, its connector, mine)]: what holds the placed bent part p, in order."""
    from bricklayer.geometry.connections import connectors_mate
    from bricklayer.ldraw.conversion import LDrawVec
    from bricklayer.ldraw import partdata
    import numpy as np
    q = INFO[p.content.ldraw_id]; c = q["curve"]; out = []; inv = partdata.record(p.content.ldraw_id).ldraw_pose(p.pose).inverse
    for o in others:
        for d in o.connectors:
            for e in p.connectors:
                if connectors_mate(d, e):
                    v = LDrawVec.from_position(inv.apply(d.position if d.type.name in ("clip", "axle_hole", "pin_hole") else e.position)); v = np.array([v.x, v.y, v.z], float)
                    out.append((float(c.s[np.linalg.norm(c.x - v, axis=1).argmin()]), o, d, e)); break
    return sorted(out, key=lambda h: h[0])


def faults(p, others):
    """[(severity, text)] for a placed bent part, for K-BEND and r.bend()."""
    q = INFO[p.content.ldraw_id]; c = q["curve"]; what, least, usual, src = KINDS[q["kind"]]; out = []; off = (q["drawn"] - q["length"]) / 20; r = q["radius"] / 20
    if abs(off) > LIMIT / 20 + 1e-6: out.append(("P1", f"drawn {q['drawn'] / 20:.2f} studs long, the part has {q['length'] / 20:.2f}"))
    if q.get("cross"): d, a, b = q["cross"]; out.append(("P1", f"it passes through itself: {a / 20:.1f} and {b / 20:.1f} studs along it lie {d / 20:.2f} stud apart, under its thickness ({thickness(q['part']) / 20:.2f})"))
    if r < usual - .005:
        out.append(("P1" if r < least - .005 else "P2", f"bent to a radius of {r:.2f} studs at {q['radius_at'] / 20:.1f} studs along it; {what}: {'never under' if r < least - .005 else 'seldom under'} {least if r < least - .005 else usual:g} ({src}). Read from drawings: try it in real parts first"))
    h = holds(p, others); at = [v[0] for v in h]; whole_ = c.turned(0, c.L)
    if whole_ < 5: return out
    if not h or at[-1] - at[0] < 20:
        out.append(("P2", "bent, but " + ("nothing holds it" if not h else f"held in one place only ({at[0] / 20:.1f} studs along it)") + ": it springs straight"))
    else:
        for a, b, e in ((0, at[0], "first"), (at[-1], c.L, "last")):
            if c.turned(a, b) > 10: out.append(("P2", f"it bends {c.turned(a, b):.0f} degrees beyond the {e} place that holds it ({(at[0] if e == 'first' else at[-1]) / 20:.1f} studs along it): a free end is straight"))
    return out
