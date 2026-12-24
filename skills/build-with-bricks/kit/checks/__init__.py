"""checks: named check rules for a whole model.

Each rule has an id, a severity (P0 = the model is wrong, P1 = it will fail in the hand, P2 = a builder will notice,
P3 = worth a look), and a one-line meaning. A run gives findings as rows.

    from checks import run, report
    rows, info = run("model.ldr")                      # or run(robot.m) for a model in memory
    print(report(rows, info))

A model that a person brings, never one built here, is run with brought=True: only a bad overlap fails then; a small one, a weak joint and a loose
part are places to look at (K-LOOK, K-WEAK, K-FLOAT and K-REST at P2). The limits stand in ../known_joints/brought.py and loose.py.

A project may WAIVE a finding it means to keep: a JSON file (default `checks-waivers.json` beside the model) with
    {"waivers": [{"rule": "K-SEE", "match": "front", "reason": "the window is meant", "date": "2026-12-15"}]}
`match` (optional) is a bit of text that must occur in the finding's `where` or `detail`. A waiver without a
reason or without a date (YYYY-MM-DD) is refused and reported as K-WAIVER. Waived rows stay in the report, marked.

Coordinates in rows are the kit's: x, y in studs, h in plates.
"""
from __future__ import annotations
import collections, datetime, itertools, json, math, os, re, sys

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if KIT not in sys.path:
    sys.path.insert(0, KIT)
import bricklayer as bl
from bricklayer.geometry.connections import connectors_mate
from bricklayer.geometry.spatial import Cuboid
from . import fronts, interlock, nearly
import kit_read, figure_joints, known_joints

STUDLIKE = {"stud", "open_stud", "antistud", "tube", "post"}
SEVERITY = ("P0", "P1", "P2", "P3")


class Rule:
    def __init__(self, rid, severity, meaning, fn):
        self.id, self.severity, self.meaning, self.fn = rid, severity, meaning, fn


RULES: "dict[str, Rule]" = {}


def rule(rid, severity, meaning):
    def deco(fn):
        RULES[rid] = Rule(rid, severity, meaning, fn)
        return fn
    return deco


# ---------------------------------------------------------------------------------------------------- the model
def _kit(p):
    return (round(float(p.x), 2), round(float(p.y), 2), round(float(p.z) * 3, 2))


def _s(p):
    v = p.to_stud_units()
    return (float(v.x), float(v.y), float(v.z))


class Model:
    """A whole model, read once, with everything the rules share: parts, joints (with their stud counts),
    interlocks, real collisions, resting contacts, the ground and the foot."""

    def __init__(self, m, ldr_path=None, title="model"):
        self.m, self.ldr_path, self.title = m, ldr_path, title
        self.P = list(m.flattened_placements)
        self.n = len(self.P)
        self._joints = None
        self.lost = {}  # {what: lines} the file held and the kit could not read
        self.notes, self._loose = [], None  # a model a person brings: what habits.py read as it is meant; its loose parts (loose.py)
        self.brought, self.places, self.settled = False, [], []  # a model a person brings: its overlaps, judged by known_joints/brought.py

    @classmethod
    def load(cls, path, brought=False):
        notes = []
        m, lost = kit_read.read(path, notes) if brought else kit_read.read(path)
        out = cls(m, os.path.abspath(os.path.expanduser(path)), os.path.splitext(os.path.basename(path))[0])
        out.lost, out.notes = lost, notes
        return out

    def bring(self):
        """Judge this model as one that a person brings (known_joints/brought.py). The joints stay as they are."""
        from bricklayer.geometry.collision import colliding_pairs
        from bricklayer.modeling.placement import Placement
        from known_joints import brought
        self.brought = True
        bodies = lambda ps: [p.collision_body for p in ps]
        cross = lambda ps, mine=None: sorted(tuple(sorted(e)) for e in colliding_pairs(bodies(ps)) if mine is None or mine.intersection(e))
        def move(k, shift, turn):
            from bricklayer.ldraw import partdata
            from bricklayer.ldraw.conversion import pose_from_type1
            p = self.P[k]; b = p.collision_body; t, r = b.translation + b.rotation @ shift, b.rotation @ turn
            return Placement(p.content, partdata.record(p.content.ldraw_id).element_pose(pose_from_type1([*t.tolist(), *r.reshape(-1).tolist()])))
        def held(ps):
            m = bl.LegoBuild()
            for p in ps: m.add_raw(p.content, p.pose)
            return m._mating.pairs
        ps, crossing, self.settled = brought.settle(self.P, cross(self.P), cross, move, held)
        if self.settled:
            m = bl.LegoBuild()
            for p in ps: m.add_raw(p.content, p.pose)
            self.m, self.P, self._joints, self.ldr_path = m, list(m.flattened_placements), None, None  # the views are drawn from what is read here
        bent = lambda i: "-bent-" in self.P[i].content.ldraw_id  # a bent part is the kit's own: judged as ever
        self.places, *_ = brought.places(self.P, [e for e in crossing if not bent(e[0]) and not bent(e[1])])
        self.joints()
        self.places += [brought.judge(self.P, i, j) for i, j in self.real if bent(i) or bent(j)]
        return self

    def lying(self):
        """The loose parts of a model that a person brings (known_joints/loose.py): the ones to ask about first."""
        if self._loose is None:
            from known_joints import loose
            self._loose = loose.loose(self.P, self.components(), not self.lost)[0]
        return self._loose

    # -- labels and boxes
    def label(self, i):
        p = self.P[i]
        return "%s at %s" % (p.content.ldraw_id, _kit(p.center))

    def box(self, i):
        lo, hi = self.P[i].bounding_box
        return _kit(lo), _kit(hi)

    def bottom(self, i):
        """Lowest point of the part's body (studs and tubes excluded), in plates."""
        p = self.P[i]
        try:
            lo, hi = p.content.alignment_box
            if p.pose.is_grid_preserving:
                z = min(float(p.pose.apply(lo).z), float(p.pose.apply(hi).z))
            else:
                z = float(Cuboid.spanning(lo, hi).transformed(p.pose).aabb[0].z)
        except Exception:
            z = float(p.bounding_box[0].z)
        return round(z * 3, 2)

    @property
    def ground(self):
        return min(self.bottom(i) for i in range(self.n)) if self.n else 0.0

    # -- joints
    def joints(self):
        """{(i, j): number of mated connector pairs}, interlocks counted as 1, and the kinds of each joint."""
        if self._joints is not None:
            return self._joints
        in_use = self.m._mating.connectors
        w, kinds, self.hinges = {}, {}, {}
        for a, b in self.m._mating.pairs:
            ca = [c for c in self.P[a].connectors if c in in_use]
            cb = [c for c in self.P[b].connectors if c in in_use]
            k, ks = 0, []
            for x in ca:
                px = _s(x.position); lx = float(getattr(x, "length", 0) or 0)
                for y in cb:
                    if math.dist(px, _s(y.position)) > lx + float(getattr(y, "length", 0) or 0) + 0.2:
                        continue
                    if connectors_mate(x, y) or figure_joints.holds(x, y):
                        k += 1; ks.append((x, y)); break
            h = next((t for t in ks if t[0].type.name.startswith("hinge_")), None)
            if h and interlock.hinge_of(self.P[a], self.P[b]):  # one hinge is one joint, whatever clips and bars its pin has beside it
                k, ks = 1, [h]; self.hinges[(a, b)] = h
            w[(a, b)] = max(k, 1); kinds[(a, b)] = ks
        self.real, self.inter, self.drawn, self.known = [], [], [], []
        idx = {id(p): i for i, p in enumerate(self.P)}
        for pa, pb in self.m.colliding_placements:
            i, j = sorted((idx[id(pa)], idx[id(pb)])); how = interlock.explained(pa, pb) or interlock.confirmed(self.P, pa, pb)
            if how == "drawn":
                self.drawn.append((i, j))  # its studs are counted already; K-DRAWN says it
            elif how.startswith(interlock.KNOWN):
                self.known.append((i, j, how[len(interlock.KNOWN):]))  # no joint by itself; K-KNOWN says it
            elif how:
                self.inter.append((i, j))
                if (i, j) in self.hinges or how == "worn":
                    continue  # the pin rubbing in its hole, the hair on its stud: the joint is counted
                w[(i, j)] = w.get((i, j), 0) + 1; kinds.setdefault((i, j), []).append(("interlock", None))
            else:
                self.real.append((i, j))
        for e in known_joints.holding(self.P):  # parts that hold each other although their connectors do not meet: one joint, its place not known
            if e not in w:
                w[e] = 1; kinds[e] = [("interlock", None)]
        self.kinds = kinds
        self._joints = w
        self.adj = collections.defaultdict(dict)
        for (a, b), k in w.items():
            self.adj[a][b] = k; self.adj[b][a] = k
        return w

    def components(self):
        self.joints()
        seen, out = set(), []
        for s in range(self.n):
            if s in seen:
                continue
            comp, st = [], [s]; seen.add(s)
            while st:
                u = st.pop(); comp.append(u)
                for v in self.adj[u]:
                    if v not in seen:
                        seen.add(v); st.append(v)
            out.append(sorted(comp))
        return sorted(out, key=len, reverse=True)

    def foot(self):
        g = self.ground
        return [i for i in range(self.n) if self.bottom(i) <= g + 0.5]

    def main(self):
        """The component that holds most of the foot (ties: the larger)."""
        f = set(self.foot())
        comps = self.components()
        return max(comps, key=lambda c: (len(f.intersection(c)), len(c))) if comps else []

    def support(self):
        """Directed resting contacts (supporter, supported) between parts that hold no joint."""
        try:
            return list(self.m._support_edges)
        except Exception:
            return []


# ---------------------------------------------------------------------------------------------------- flow
def _maxflow(adj, src, dst, cap):
    """Joint count of the weakest cut between the part sets src and dst, up to cap; and the largest set on src's
    side of that cut (the cut nearest the foot)."""
    S, T = "_s", "_t"
    res = {u: dict(v) for u, v in adj.items()}
    res[S] = {u: 10 ** 6 for u in src}
    for u in dst:
        res.setdefault(u, {})[T] = 10 ** 6
    f = 0
    while f < cap:
        prev = {S: None}; q = collections.deque([S])
        while q and T not in prev:
            u = q.popleft()
            for v, c in res.get(u, {}).items():
                if c > 0 and v not in prev:
                    prev[v] = u; q.append(v)
        if T not in prev:
            break
        path, v = [], T
        while prev[v] is not None:
            path.append((prev[v], v)); v = prev[v]
        m = min(res[a][b] for a, b in path)
        for a, b in path:
            res[a][b] -= m
            res.setdefault(b, {}); res[b][a] = res[b].get(a, 0) + m
        f += m
    if f >= cap:
        return f, None
    # nodes that can still reach T in the residual graph; the rest is the largest source side
    radj = collections.defaultdict(list)
    for u, vs in res.items():
        for v, c in vs.items():
            if c > 0:
                radj[v].append(u)
    reach, st = {T}, [T]
    while st:
        u = st.pop()
        for v in radj[u]:
            if v not in reach:
                reach.add(v); st.append(v)
    side = {u for u in adj if u not in reach}
    return f, side


def weakest(model, threshold=2, min_parts=None, cap=12):
    """The weakest cuts of the model's main connected group: (value, parts above, cut edges, how found) rows, weakest first.
    Two sweeps: every height (everything above it against the foot) and every part (that part against the foot)."""
    model.joints()
    main = set(model.main())
    foot = [i for i in model.foot() if i in main]
    if not foot or len(main) < 3:
        return []
    model.weak_measured = cap
    adj = {u: {v: k for v, k in model.adj[u].items() if v in main} for u in main}
    if min_parts is None:
        min_parts = max(6, int(0.02 * len(main)))
    found = {}
    heights = sorted({model.bottom(i) for i in main})
    g = model.ground
    for h in heights:
        if h <= g + 0.5:
            continue
        src = [i for i in main if model.bottom(i) >= h - 1e-6]
        if len(src) < min_parts:
            break
        f, side = _maxflow(adj, src, foot, cap)
        if side is None or len(side) < min_parts:
            continue
        key = frozenset(side)
        if key not in found or found[key][0] > f:
            found[key] = (f, sorted(side), "above h %g" % h)
    for i in sorted(main):
        if i in foot:
            continue
        f, side = _maxflow(adj, [i], foot, threshold + 1)
        if side is None or len(side) < min_parts:
            continue
        key = frozenset(side)
        if key not in found or found[key][0] > f:
            found[key] = (f, sorted(side), "from %s" % model.label(i))
    rows = []
    for key, (f, side, how) in found.items():
        cut = [(a, b) for a in side for b in adj.get(a, {}) if b not in key]
        rows.append((f, side, cut, how))
    rows.sort(key=lambda r: (r[0], -len(r[1])))
    # keep a cut once: drop a row whose cut edges equal a weaker-or-equal row already kept
    out, seen = [], []
    for r in rows:
        ce = frozenset(frozenset(e) for e in r[2])
        if ce in seen:
            continue
        seen.append(ce); out.append(r)
    return out


# ---------------------------------------------------------------------------------------------------- rules
def _row(rid, where, detail, parts=()):
    r = RULES[rid]
    return {"rule": rid, "severity": r.severity, "meaning": r.meaning, "where": where, "detail": detail, "parts": list(parts)}


@rule("K-READ", "P0", "the file holds parts the kit cannot read: every other row is about the rest only; or it holds none at all")
def k_read(model, opt):
    empty = [] if model.n else [_row("K-READ", "the model", "holds no part the kit can read: nothing was checked, and this is no pass")]
    return empty + ([_row("K-READ", "%d line%s" % (sum(model.lost.values()), "" if sum(model.lost.values()) == 1 else "s"),
                 "left out of every check: " + "; ".join("%s (x%d)" % kv for kv in sorted(model.lost.items())))] if model.lost else [])


@rule("K-COLLIDE", "P0", "two parts take the same space")
def k_collide(model, opt):
    model.joints()
    rows = []
    if model.brought:
        from known_joints import brought
        bad = [p for p in model.places if p.fails]
        rows = [_row("K-COLLIDE", model.label(p.i), "overlaps %s: %s" % (model.label(p.j), p.says()), (p.i, p.j)) for p in bad[:brought.LISTED]]
        return rows + ([_row("K-COLLIDE", "%d more pairs" % (len(bad) - brought.LISTED), "not listed: %d in all" % len(bad))] if len(bad) > brought.LISTED else [])
    for i, j in model.real[:40]:
        rows.append(_row("K-COLLIDE", model.label(i), "overlaps " + model.label(j), (i, j)))
    if len(model.real) > 40:
        rows.append(_row("K-COLLIDE", "%d more pairs" % (len(model.real) - 40), "not listed"))
    return rows


@rule("K-LOOK", "P2", "a small overlap in a model that a person brings (--brought): a place to look at, no fault")
def k_look(model, opt):
    from known_joints import brought
    small = [p for p in model.places if not p.fails]
    rows = [_row("K-LOOK", model.label(p.i), "overlaps %s: %s" % (model.label(p.j), p.says()), (p.i, p.j)) for p in small[:brought.LISTED]]
    return rows + ([_row("K-LOOK", "%d more pairs" % (len(small) - brought.LISTED), "not listed: %d in all" % len(small))] if len(small) > brought.LISTED else [])


@rule("K-DRAWN", "P3", "an overlap let pass, because the part is drawn wrong in the library")
def k_drawn(model, opt):
    model.joints(); n = len(model.drawn)
    if not n:
        return []
    named = [next(k for k in e if interlock.DRAWN.match(model.P[k].content.ldraw_id)) for e in model.drawn]
    ids = collections.Counter(model.P[i].content.ldraw_id for i in set(named))
    return [_row("K-DRAWN", model.label(named[0]), "%d place%s let pass, not counted as collisions: the foot of %s is drawn into the studs it stands on; let pass up to %.1f LDU "
                 "(a mould drawn otherwise than it is). Try the place in real parts" % (n, "" if n == 1 else "s", ", ".join("%s x%d" % kv for kv in ids.most_common()), interlock.DRAWN_DEPTH_LDU),
                 sorted({k for e in model.drawn for k in e}))]


@rule("K-KNOWN", "P3", "an overlap let pass, because the place is known to hold in real parts though the drawings overlap there")
def k_known(model, opt):
    model.joints(); n = len(model.known)
    if not n:
        return []
    what = collections.Counter(k for _, _, k in model.known)
    return [_row("K-KNOWN", model.label(model.known[0][0]), "%d place%s let pass, not counted as collisions nor as joints: %s" % (n, "" if n == 1 else "s", ", ".join("%s x%d" % kv for kv in what.most_common())),
                 sorted({k for e in model.known for k in e[:2]}))]


@rule("K-AXLE", "P3", "an axle drawn turned in its axle hole, read as a joint: a real build sets the cross straight, so what it carries (a liftarm, axle pin, joiner, motor, gear) sits at another angle")
def k_axle(model, opt):
    """Straight pairs only: interlock.turned() makes no collision of them (recorded sets draw 27 such in 18 sets); this row only says it. Most
    carry an axle pin, liftarm, joiner or motor, not a gear: the row names the carried part's angle first."""
    model.joints(); rows = []
    for i, j in model.inter:
        pa, pb = model.P[i], model.P[j]
        if any("-bent-" in p.content.ldraw_id for p in (pa, pb)):
            continue
        w = interlock.cross_past(pa, pb)
        if w is not None and w > interlock.CROSS_SPARE_LDU:
            rows.append(_row("K-AXLE", model.label(i), "with %s: the cross reaches %.1f LDU past the hole's (more than 6 degrees turned). Built, it stands straight: "
                             "check the angle of the part it carries (a liftarm, axle pin, joiner or motor) and a gear's teeth against its mate" % (model.label(j), w), (i, j)))
    return rows


def _resting_groups(model):
    """Groups outside the main connected group: (group, supported by contact?, supporters)."""
    main = set(model.main())
    comps = [c for c in model.components() if not main.intersection(c)]
    comp_of = {}
    for k, c in enumerate(comps):
        for i in c:
            comp_of[i] = k
    g = model.ground
    supported = {k for k, c in enumerate(comps) if any(model.bottom(i) <= g + 0.5 for i in c)}
    by = collections.defaultdict(set)
    sup = model.support()
    changed = True
    held = set(main)
    while changed:
        changed = False
        for a, b in sup:
            kb = comp_of.get(b)
            if kb is None:
                continue
            if a in held or comp_of.get(a) in supported:
                by[kb].add(a)
                if kb not in supported:
                    supported.add(kb); changed = True
    return [(c, k in supported, sorted(by[k])) for k, c in enumerate(comps)]


def _lying_rows(model, rid, some):
    """Loose parts of a model that a person brings: a question or a place to look at, never a fault (P2)."""
    from known_joints import loose
    rows = []
    for b in some[:loose.LISTED]:
        ids = collections.Counter(model.P[i].content.ldraw_id for i in b.parts)
        what = "%d part%s (%s): " % (len(b.parts), "" if len(b.parts) == 1 else "s", ", ".join("%s x%d" % kv for kv in ids.most_common(4)))
        say = loose.ASK if b.ask else b.says() + (" %s, but no joint is known there" % model.label(b.touch[1]) if b.touch else "")
        rows.append(dict(_row(rid, model.label(b.touch[0] if b.touch else b.parts[0]), what + say, b.parts), severity="P2"))
    if len(some) > loose.LISTED:
        rows.append(dict(_row(rid, "%d more places" % (len(some) - loose.LISTED), "not listed: %d in all" % len(some)), severity="P2"))
    return rows


@rule("K-FLOAT", "P0", "a part or group holds to nothing and rests on nothing")
def k_float(model, opt):
    if model.brought:
        return _lying_rows(model, "K-FLOAT", [b for b in model.lying() if not b.touch and not b.ground])
    rows = []
    for c, sup, _ in _resting_groups(model):
        if not sup:
            ids = collections.Counter(model.P[i].content.ldraw_id for i in c)
            rows.append(_row("K-FLOAT", model.label(c[0]), "%d parts (%s) are held by nothing" % (len(c), ", ".join("%s x%d" % kv for kv in ids.most_common(4))), c))
    return rows


@rule("K-REST", "P1", "a part or group only rests on another: it touches, but no stud, clip or pin holds it")
def k_rest(model, opt):
    if model.brought:
        return _lying_rows(model, "K-REST", [b for b in model.lying() if b.touch or b.ground])
    rows = []
    for c, sup, by in _resting_groups(model):
        if sup:
            ids = collections.Counter(model.P[i].content.ldraw_id for i in c)
            on = ", ".join(model.label(i) for i in by[:3]) or "the ground"
            rows.append(_row("K-REST", model.label(c[0]), "%d parts (%s) rest on %s without a joint" % (len(c), ", ".join("%s x%d" % kv for kv in ids.most_common(4)), on), c))
    return rows


GRIPS = {"clip": "clip on a bar", "bar": "clip on a bar", "towball": "ball joint", "towball_socket": "ball joint", "pin": "pin", "pin_hole": "pin", "axle": "axle", "axle_hole": "axle", "turntable_ring_in": "turntable ring", "turntable_ring_on": "turntable ring"}
BIG = 30  # parts: a group this large on a cut of K-WEAK is P1 whatever its share. A choice, set on the recorded models, not a law


def _cut_joints(model, cut):
    """The single joints of a cut: [(place in studs, the way out of the group (a direction) or None, what it is)]. A stud opens
    only along its axis; for a clip, ball, pin or interlock the way is not known: None."""
    out = []
    for a, b in cut:
        ks = model.kinds.get((min(a, b), max(a, b)), [])
        for x, y in ks or [("?", None)]:
            if isinstance(x, str):  # an interlock, or a joint whose connectors were not found
                p, q = (_s(model.P[k].center) for k in (a, b))
                out.append((tuple((u + v) / 2 for u, v in zip(p, q)), None, x if x == "interlock" else "joint"))
                continue
            mine, its = (x, y) if a < b else (y, x)
            names = {mine.type.name, its.type.name}
            if names & {"stud", "open_stud"} and names & {"antistud", "tube", "post"}:
                s, sign = (mine, 1) if mine.type.name in ("stud", "open_stud") else (its, -1)
                out.append((_s(s.position), tuple(sign * float(getattr(s.axis, k)) for k in "xyz"), "stud"))
            else:
                out.append((_s(mine.position), None, "hinge" if all(n.startswith("hinge_") for n in names) else next((GRIPS[n] for n in sorted(names) if n in GRIPS), " on ".join(sorted(names)).replace("_", " "))))
    return out


def _volume(model, i):
    """Volume of the part's own box, in cubic studs: good enough for a share."""
    lo, hi = (_s(v) for v in model.P[i].content.bounding_box)
    return max((hi[0] - lo[0]) * (hi[1] - lo[1]) * (hi[2] - lo[2]), 0.0)


def _weak_grade(model, f, side, cut):
    """(severity, why) of a cut of K-WEAK, by what happens when it opens, not by what the group is. Strength is not known to the kit.
    P1: one joint holds the group, or most of the model (or BIG parts) is on the cut. P3: the group is tied at two ends, at least 2
    studs apart, and no one straight pull opens both, as a leg between body and base. P2: all the rest."""
    js = _cut_joints(model, cut)
    what = sorted({j[2] for j in js if j[2] != "stud"})
    unknown = "; what a %s holds is not known" % " or ".join(what) if what else ""
    if f == 1:
        return "P1", "if this one %s opens, all %d parts come off%s" % (js[0][2], len(side), unknown)
    foot = set(model.foot())
    rest = [i for i in model.main() if i not in foot]
    share = max(len(side) / max(len(rest), 1), sum(_volume(model, i) for i in side) / (sum(_volume(model, i) for i in rest) or 1.0))
    if share >= 0.5 or len(side) >= BIG:
        return "P1", "%d of the %d parts above the foot (%.0f%% by parts or volume) hang on these joints%s" % (len(side), len(rest), 100 * min(share, 1), unknown)
    far = max(math.dist(p[0], q[0]) for p in js for q in js)
    one_pull = any(all(p[1] is None or q[1] is None or _dot(p[1], q[1]) > 0.7 for q in js) for p in js)
    if far >= 2 and not one_pull and not what:
        return "P3", "tied at two ends, %.1f studs apart: if one opens, the other still holds; is the group meant as a leg or a strut?" % far
    mid = [sum(_volume(model, i) * _s(model.P[i].center)[k] for i in side) / (sum(_volume(model, i) for i in side) or 1.0) for k in range(3)]
    out = min(math.dist(mid[:2], p[0][:2]) for p in js)
    return "P2", "%s; the group's middle is %.1f studs out to the side; whether they hold it is not known: try it by hand%s" % (
        "one pull can open them together" if one_pull else "the joints are close together", out, unknown)


def _on_legs(model, legs, thr):
    """Bodies that two or more of the P3 groups `legs` carry: [(joints, body, number of legs, joints elsewhere, cut)]. What carries a body
    beside its legs is counted in when it holds by at most `thr` joints (a thin post); when it holds by more (a pillar, a broad leg)
    the body does not depend on its legs and there is no row. Joints are counted at the weakest level between the body and what the
    legs stand on. What is weaker below that has a row of its own."""
    main = set(model.main())
    adj = {u: {v: k for v, k in model.adj[u].items() if v in main} for u in main}
    groups = []  # legs that share a part are one leg: the same one, found at two heights
    for leg in legs:
        leg = set(leg) & main
        for g in [g for g in groups if g & leg]:
            groups.remove(g); leg |= g
        groups.append(leg)

    def reach(start, allowed):
        seen = {i for i in start if i in allowed}; st = list(seen)
        while st:
            for v in adj[st.pop()]:
                if v not in seen and v in allowed:
                    seen.add(v); st.append(v)
        return seen

    def high(edges):  # the mean height of the joints between these parts, in studs; None without a joint
        js = _cut_joints(model, edges)
        return sum(j[0][2] for j in js) / len(js) if js else None

    foot = {i for i in model.foot() if i in main}
    free = main - set().union(*groups) if groups else set()
    ends = []  # (height, part) for both ends of every leg
    for g in groups:
        e = sorted((high([(a, b)]), b) for a in g for b in adj[a] if b in free)
        if e:
            ends.append((e[0], e[-1]))
    bare = {u: {v: k for v, k in adj[u].items() if v in free} for u in free}  # the model without its legs
    out, done = [], []
    for _, (h, top) in ends:
        lower = {low for (z, low), _ in ends if z < h} | (foot & free)
        if top in lower:
            continue
        rest, side = _maxflow(bare, [top], sorted(lower), thr + 1)
        if side is None:
            continue  # it stands firmly on something else
        body = reach([top], side)
        below, carry = reach(foot, main - body), []
        for g in groups:
            up = high([(a, b) for a in sorted(g) for b in sorted(adj[a]) if b in body])
            down = high([(a, b) for a in sorted(g) for b in sorted(adj[a]) if b not in body and b not in g and b in below])
            if up is not None and down is not None and up > down:
                carry.append(g)
        if len(carry) < 2 or carry in done:
            continue
        done.append(carry)
        other = high([(a, b) for a in sorted(body) for b in sorted(bare[a]) if b not in body])
        if other is not None and other > sum(_s(model.P[i].center)[2] for i in body) / len(body):
            continue  # it hangs on something above: a hip plate, no body on legs
        f, side = _maxflow(adj, sorted(body), sorted(below - set().union(*carry)), 10 ** 4)
        if side:
            out.append((f, sorted(body), len(carry), rest, [(a, b) for a in sorted(side) for b in sorted(adj[a]) if b not in side]))
    return out


@rule("K-WEAK", "P1", "a group hangs on few joints (P1: one joint, or most of the model on them; P2: a smaller group on two, or a body on its legs; P3: tied at two ends, as a leg)")
def k_weak(model, opt):
    thr = opt.get("weak_threshold", 2)
    rows = []
    ws = weakest(model, thr, opt.get("weak_min_parts"))
    model.weakest_rows = ws
    legs = []
    for f, side, cut, how in ws:
        if f > thr:
            continue
        grade, why = _weak_grade(model, f, side, cut)
        hs = [model.bottom(i) for i in side]
        edges = "; ".join("%s / %s" % (model.label(a), model.label(b)) for a, b in cut[:4])
        rows.append(_row("K-WEAK", "%d parts (h %g to %g), %s" % (len(side), min(hs), max(hs), how),
                         "held by %d joint%s: %s; %s%s" % (f, "" if f == 1 else "s", edges, why, "; a hinge counts as one joint" if any((min(e), max(e)) in model.hinges for e in cut) else ""), [a for a, _ in cut]))
        rows[-1]["severity"] = "P2" if model.brought and grade == "P1" else grade  # in a brought model a weak joint is a place to look at
        if grade == "P3":
            legs.append(side)
    for f, body, n, rest, cut in _on_legs(model, legs, thr):
        if any(q <= f and set(body) <= set(side) for q, side, _, _ in ws if q <= thr):
            continue  # a row above already says that the body hangs on as few joints or fewer
        hs = [model.bottom(i) for i in body]
        rows.append(_row("K-WEAK", "%d parts (h %g to %g), a body on %d legs" % (len(body), min(hs), max(hs), n),
                         "the body above stands on %d joints in all, through %d legs%s; whether they hold it is not known: try it by hand" % (
                             f, n, " and at %d joint%s elsewhere" % (rest, "" if rest == 1 else "s") if rest else ""), [a for a, _ in cut]))
        rows[-1]["severity"] = "P2"
    rows.sort(key=lambda r: r["severity"])  # every P1 and P2 is listed (the note needs them all); P3 up to ten rows in all
    return rows[:max(10, sum(r["severity"] < "P3" for r in rows))]


def _turn_free(model, i, conn, deg, with_=()):
    """Whether part i, turned by deg degrees about the axis of its connector conn with the parts `with_` on it, is free of every neighbour."""
    from bricklayer.geometry.linalg import rotation_about
    from bricklayer.geometry.collision import colliding_pairs
    p = model.P[i]
    ax = conn.axis
    c = conn.position.to_stud_units()
    R = rotation_about(bl.Vec3(float(ax.x), float(ax.y), float(ax.z)), deg)
    rc = R @ c
    t = bl.Position.from_stud_units(bl.Vec3(float(c.x - rc.x), float(c.y - rc.y), float(c.z - rc.z)))
    group = {i, *with_}
    moved = [model.P[k].transformed(bl.Pose(R, t)) for k in sorted(group)]
    boxes = [[_s(v) for v in m.bounding_box] for m in moved]
    near = []
    for k, q in enumerate(model.P):
        if k in group:
            continue
        a, b = q.bounding_box
        a, b = _s(a), _s(b)
        if any(all(a[d] <= hi[d] + 0.3 and lo[d] <= b[d] + 0.3 for d in range(3)) for lo, hi in boxes):
            near.append(q)
    n = len(moved)
    pairs = colliding_pairs([m.collision_body for m in moved] + [q.collision_body for q in near])
    return not any(min(pr) < n <= max(pr) for pr in pairs)


def _off_axis(model, k, conn):
    """How far the middle of part k lies from the axis of the connector conn, in studs."""
    u = [float(getattr(conn.axis, c)) for c in "xyz"]
    d = [a - b for a, b in zip(_s(model.P[k].center), _s(conn.position))]; along = _dot(d, u)
    return math.sqrt(sum((a - along * b) ** 2 for a, b in zip(d, u)))


def _carried(model, i, j, foot, most=4):
    """The parts that hang on part i alone when its joint to part j is cut; None when they are more than `most`, or reach j or the foot."""
    seen = {i}; st = [i]
    while st:
        u = st.pop()
        for v in model.adj[u]:
            if u == i and v == j or v in seen:
                continue
            if v == j or v in foot or len(seen) > most:
                return None
            seen.add(v); st.append(v)
    return sorted(seen - {i})


# The round 1x1 parts that look the same at every turn: no handle, leaf, fin or print. Only these are put into one line by report().
UNSEEN = re.compile(r"(Brick|Plate|Tile)\s+1 x\s+1( x\s+[\d.]+)? Round( with (Open|Hollow|Solid) Stud| with Groove| without Groove)?( \(Obsolete\))?$")


SLIM = re.compile(r"\bRound\b|^Cone|^Bar +\d|^Dish|Flame|Pillar")  # names of parts that look much the same at every turn about their own axis


@rule("K-TURN", "P2", "a part held by one stud only can be turned by hand")
def k_turn(model, opt):
    """Each part on one stud; and each part on one stud that carries up to four others which hang on it alone: they turn with it."""
    model.joints()
    name = lambda k: getattr(getattr(model.P[k].content, "spec", None), "name", "")
    rows, groups = [], []; foot = set(model.foot())
    for i, j in [(i, j) for i in range(model.n) for j, n in model.adj[i].items() if n == 1]:
        on = _carried(model, i, j, foot) if len(model.adj[i]) > 1 else []
        if on is None or on and i in foot:
            continue
        ks = model.kinds.get(tuple(sorted((i, j))), [])
        if len(ks) != 1 or ks[0][0] == "interlock":
            continue
        x, y = ks[0]
        mine = x if any(x is c for c in model.P[i].connectors) else y
        if mine.type.name not in STUDLIKE or y.type.name not in STUDLIKE and x.type.name not in STUDLIKE:
            continue
        if on and all(SLIM.search(name(k)) and _off_axis(model, k, mine) < 0.1 for k in [i] + on):
            continue  # a post, a candle, a stack of round parts: it turns on its own axis
        try:
            free = _turn_free(model, i, mine, 15, on) or _turn_free(model, i, mine, -15, on)
        except Exception as e:
            free = True
        if not free:
            continue
        if on:
            groups.append(_row("K-TURN", model.label(i), "one stud on %s, nothing stops it turning, together with what it carries: %s" % (model.label(j), ", ".join(model.label(k) for k in on)), (i, *on)))
            groups[-1]["alike"] = " with ".join([model.P[i].content.ldraw_id, " + ".join(sorted(model.P[k].content.ldraw_id for k in on))])
            continue
        round_ = "Round" in name(i) and ("1 x  1" in name(i) or "1 x 1" in name(i))
        r = _row("K-TURN", model.label(i), ("one stud on %s; round, so a turn does not show" if round_ else "one stud on %s, nothing stops it turning") % model.label(j), (i,))
        if round_:
            r["severity"] = "P3"
            if UNSEEN.match(name(i)):
                r["unseen"] = True
        rows.append(r)
    # a chain of such joints is one row, at the joint nearest the model
    return rows + [g for g in groups if not any(set(g["parts"]) < set(h["parts"]) for h in groups)]


SWING = 3  # degrees: the step in which K-SWING turns a group; what is thinner than this step sweeps at its end could be missed
SOFT = 100  # degrees: further than this it does not look
CLICK_OFF = 0.25  # degrees a click hinge may stand off its click (rounding in a file)


def _hits(model, node, turns):
    """(i, j): two parts that meet when the parts of each node stand where its turn puts them; None when all is free. node: {part: node};
    turns: {node: (R, t)}, studs, for the nodes that move."""
    import numpy as np
    from bricklayer.geometry.collision import colliding_pairs
    from bricklayer.geometry.linalg import Mat3
    if not hasattr(model, "_boxes"):
        b = np.array([[_s(v) for v in p.bounding_box] for p in model.P]); model._boxes = (b.mean(1), (b[:, 1] - b[:, 0]) / 2)
    ids = np.array([node.get(k, -1) for k in range(model.n)]); mid, half = (v.copy() for v in model._boxes)
    for n, (R, t) in turns.items():  # a box round the turned box: never too small
        m = ids == n; mid[m] = mid[m] @ R.T + t; half[m] = half[m] @ abs(R).T
    lo, hi = mid - half, mid + half; near = set()
    for n in turns:
        mine = np.flatnonzero(ids == n); other = np.flatnonzero((ids != n) & (ids >= 0))
        other = other[((lo[other] <= hi[mine].max(0)) & (lo[mine].min(0) <= hi[other])).all(1)]
        if len(other):
            mine = mine[((lo[mine] <= hi[other].max(0)) & (lo[other].min(0) <= hi[mine])).all(1)]
        if len(other) and len(mine):
            x, y = np.nonzero(((lo[mine][:, None] <= hi[other][None]) & (lo[other][None] <= hi[mine][:, None])).all(2))
            near.update(mine[x].tolist()); near.update(other[y].tolist())
    poses = {n: bl.Pose(Mat3(tuple(tuple(float(v) for v in row) for row in R)), bl.Position.from_stud_units(bl.Vec3(*(float(v) for v in t)))) for n, (R, t) in turns.items()}
    near = sorted(near); P = [model.P[k].transformed(poses[node[k]]) if node[k] in poses else model.P[k] for k in near]; was = {tuple(sorted(p)) for p in model.real}
    for x, y in sorted(tuple(sorted(p)) for p in colliding_pairs([p.collision_body for p in P])):
        if ids[near[x]] != ids[near[y]] and (near[x], near[y]) not in was and not interlock.explained(P[x], P[y]):
            return near[x], near[y]
    return None


def _swing_stop(model, node, conn, sign):
    """(degrees, (i, j)): how far the parts of node 1 turn about the axis of `conn`, in steps of SWING, and the parts that then meet. (SOFT, None): nothing in the way."""
    import numpy as np
    from bricklayer.geometry.linalg import rotation_about
    c = np.array(_s(conn.position)); axis = bl.Vec3(*(float(getattr(conn.axis, k)) for k in "xyz"))
    for step in range(1, SOFT // SWING + 2):
        R = np.array([[float(v) for v in row] for row in rotation_about(axis, sign * step * SWING).entries])
        hit = _hits(model, node, {1: (R, c - R @ c)})
        if hit:
            return (step - 1) * SWING, hit
    return SOFT, None


def _on_line(model, edges, line):
    """Which connectors of `edges` ([(edge, connector)] as arrays) lie on the line of connector `line`, along it."""
    import numpy as np
    at, along = edges; p = np.array(_s(line.position)); u = np.array([float(getattr(line.axis, k)) for k in "xyz"])
    d = at - p; d = d - np.outer(d @ u, u)
    return (abs(along @ u) > 0.9999) & (np.linalg.norm(d, axis=1) < 0.02)


def _hinged(model):
    """(bodies, the one that stands still, joints) of the main group: bodies = lists of parts that hold together by more than free hinges; joints =
    {(body, body): [[connector, [edges], is there a hinge]]}, one entry for a line however many hinges and single studs stand on it."""
    import numpy as np
    main, foot = set(model.main()), set(model.foot())
    free = {e: h[0] for e, h in model.hinges.items() if e[0] in main and not interlock.clicks(h[0])}
    if not free or not foot & main:
        return [], None, {}
    E = [(e, k[0]) for e, ks in model.kinds.items() if e[0] in main and ks and all(k[0] != "interlock" for k in ks) for k in ks]
    arr = (np.array([_s(c.position) for _, c in E]), np.array([[float(getattr(c.axis, k)) for k in "xyz"] for _, c in E]))
    lines, left = [], dict(free)
    while left:
        c = next(iter(left.values())); m = {E[i][0] for i in np.flatnonzero(_on_line(model, arr, c))}; lines.append((c, m))
        left = {e: h for e, h in left.items() if e not in m and h is not c}
    turning = {}
    for n, (c, _) in enumerate(lines):
        mask = _on_line(model, arr, c); all_ = collections.defaultdict(list)
        for i in np.flatnonzero(mask):
            all_[E[i][0]].append(i)
        for e, got in all_.items():
            if len(got) == len(model.kinds[e]):
                turning[e] = n
    body, bodies = {}, []
    for s in sorted(main):
        if s in body:
            continue
        body[s] = len(bodies); st, mine = [s], [s]
        while st:
            u = st.pop()
            for v in model.adj[u]:
                if v not in body and (min(u, v), max(u, v)) not in turning:
                    body[v] = body[s]; st.append(v); mine.append(v)
        bodies.append(sorted(mine))
    still = max((b for b in range(len(bodies)) if foot.intersection(bodies[b])), key=lambda b: (len(bodies[b]), -b))  # the ground holds no angle: a leaf that stands on it swings
    joints = collections.defaultdict(dict)
    for e, n in sorted(turning.items()):
        a, b = body[e[0]], body[e[1]]
        if a != b:
            j = joints[min(a, b), max(a, b)].setdefault(n, [lines[n][0], [], False]); j[1].append(e); j[2] = j[2] or e in free
    return bodies, still, {k: list(v.values()) for k, v in joints.items()}


@rule("K-CLICK", "P1", "a click hinge stands between two clicks: its teeth hold only every 22.5 degrees (P2: so near a click that the teeth do not touch yet)")
def k_click(model, opt):
    """More than three of one grade are one row with their count: models drawn by eye have them by the dozen."""
    model.joints()
    found = {"P1": [], "P2": []}
    for (i, j), (x, y) in sorted(model.hinges.items()):
        off = abs(interlock.click_off(model.P[i], x, model.P[j])) if interlock.clicks(x) else 0
        if off > CLICK_OFF:
            found["P1" if off > interlock.CLICK_FREE else "P2"].append((off, i, j))
    rows = []
    for grade, got in found.items():
        for n, (off, i, j) in enumerate(got[:1] if len(got) > 3 else got):
            more = "; %d click hinges of this model stand so, by %.1f to %.1f degrees" % (len(got), min(got)[0], max(got)[0]) if len(got) > 3 else ""
            rows.append(_row("K-CLICK", "%s on %s" % (model.label(j), model.label(i)), "between two clicks, %.1f degrees from the one and %.1f from the other: a real one jumps to a click, and what hangs on it goes along%s" % (
                off, interlock.CLICK - off, more), sorted({p for _, *e in got for p in e}) if more else (i, j)))
            rows[-1]["severity"] = grade
    return rows


@rule("K-SWING", "P2", "what only hinges hold can swing: a leaf on one line, or a frame of bodies on several. Single studs are not counted: K-TURN and K-WEAK speak of them")
def k_swing(model, opt):
    """Click hinges are left out: their teeth hold the angle. A part on one single stud turns too; counting those would flood the list. How a frame is worked out: linkage.py."""
    from . import linkage
    model.joints()
    bodies, still, joints = _hinged(model); rows = []
    if not joints:
        return rows
    near = collections.defaultdict(set)
    for a, b in joints:
        near[a].add(b); near[b].add(a)
    order = [still]
    for b in order:
        order += [c for c in sorted(near[b]) if c not in order]
    for ring in linkage.blocks(order, sorted(joints)):
        inside = sorted({b for p in ring for b in p}, key=order.index); ring = set(ring)
        carried = {}  # what hangs on each body of the ring goes along with it
        for k, b in enumerate(inside):
            mine, st = {b}, [b]
            while st:
                u = st.pop()
                for v in near[u]:
                    if v not in mine and (min(u, v), max(u, v)) not in ring:
                        mine.add(v); st.append(v)
            carried[k] = sorted(p for c in mine for p in bodies[c])
        node = {p: k for k, ps in carried.items() for p in ps}
        js = [(a, b, *j) for a, b in sorted(ring) for j in joints[a, b]]; hinges = sum(len([e for e in j[3] if e in model.hinges]) for j in js)
        row = (_leaf if len(js) == 1 else _frame)(model, linkage, inside, carried, node, js, hinges) if hinges else None
        if row:
            rows.append(row)
    return rows


_many = lambda n, word: "%d %s%s" % (n, word, "s" * (n != 1))
_meet = lambda model, hit, moving: model.label(hit[1] if hit[0] in moving and hit[1] not in moving else hit[0])


def _leaf(model, linkage, inside, carried, node, js, hinges):
    """The row for a group on hinges of one line."""
    _, _, line, edges, _ = js[0]; group = set(carried[1])
    ways = [_swing_stop(model, node, line, s) for s in (1, -1)]
    what = "%s on %s on one line, " % (_many(len(group), "part"), _many(hinges, "hinge"))
    e = next(e for e in edges if e in model.hinges); where = model.label(e[0] if e[0] in group else e[1])
    say = lambda w: "%s degrees, then %s stops it" % ("%d" % w[0] if w[0] else "under %d" % SWING, _meet(model, w[1], group)) if w[1] else "%d degrees and more" % SOFT
    if max(w[0] for w in ways):
        return _row("K-SWING", where, what + "can swing: one way %s; the other way %s. A second hinge on the same line does not stop it. What does: a stud off the line into the part it hangs on, a hinge there on another line, or a part it leans on at both sides" % tuple(map(say, ways)), sorted(group))
    r = _row("K-SWING", where, what + "held in its angle only by what it leans on: %s" % " and ".join(dict.fromkeys(_meet(model, w[1], group) for w in ways)), sorted(group))
    r["severity"] = "P3"
    return r


def _frame(model, linkage, inside, carried, node, js, hinges):
    """The row for bodies whose hinge lines close a ring; None when the frame stands."""
    at = {b: k for k, b in enumerate(inside)}; vec = lambda a: [float(getattr(a, k)) for k in "xyz"]
    if len(inside) == 2:
        return None  # two lines between the same two bodies hold
    what = "%s, %s on %d lines" % (_many(len(inside), "body").replace("bodys", "bodies"), _many(hinges, "hinge"), len(js))
    if len(inside) > linkage.MOST:
        return _row("K-SWING", model.label(carried[1][0]), "a ring of %s: may move, too many to work out. Check it by hand" % what, sorted(p for k in carried if k for p in carried[k]))
    f = linkage.Frame(range(len(inside)), [(at[a], at[b], _s(c.position), vec(c.axis)) for a, b, c, _, _ in js])
    moves = [(k, d) for k, d in f.movements() if js[k][4]]
    if not moves:
        return None
    moves.sort(key=lambda m: inside[0] not in js[m[0]][:2])  # a hinge on the body that stands still, if one turns
    best, going = None, set()
    for k, d in moves:  # the first that goes free is told; the others add the bodies they move
        ways = []
        for sign in (1, -1):
            deg, hit = 0, None
            for deg2, s in f.walk(k, d, sign, SOFT if best is None else SWING - 1):
                go = f.moving(s); going.update(go)
                if best is not None:
                    break
                hit = _hits(model, node, {b: f.pose(s, b) for b in go})
                if hit:
                    break
                deg = int(deg2)
            ways.append((min(deg, SOFT), hit))
        if best is None and max(w[0] for w in ways) or k == moves[-1][0] and best is None:
            best = (k, ways)
    k, ways = best; moving = {p for b in going for p in carried[b]}; e = next(e for e in js[k][3] if e in model.hinges)
    first = e[0] if e[0] in moving else e[1]
    say = lambda w: "%s degrees, then %s" % ("%d" % w[0] if w[0] else "under %d" % SWING, "%s and %s meet" % tuple(model.label(p) for p in w[1]) if w[1] else "the hinges let it no further") if w[0] < SOFT else "%d degrees and more" % SOFT
    text = "%s in %s move as a frame (%s). " % (_many(len(moving), "part"), _many(len(going), "body").replace("bodys", "bodies"), what)
    names = ", ".join(model.label(min(carried[b], key=lambda p: (p not in {q for j in js for x in j[3] for q in x}, p))) for b in sorted(going)[:4]) + (", ..." if len(going) > 4 else "")
    if max(w[0] for w in ways):
        return _row("K-SWING", model.label(first), text + "The hinge here turns one way %s; the other way %s. Moving, by one part of each body: %s. What stops it: a stud or a brace that ties two of these bodies, or one of them and what stands still, off the hinge lines" % (*map(say, ways), names), sorted(moving))
    r = _row("K-SWING", model.label(first), text.replace(" move as", " would move as") + "Held only by what it leans on: %s" % " and ".join(dict.fromkeys("%s at %s" % tuple(model.P[p].content.ldraw_id for p in w[1]) if w[1] else "its own hinges" for w in ways)), sorted(moving))
    r["severity"] = "P3"
    return r


@rule("K-NEAR", "P2", "a stud lies just beside its stud hole: nearly joined, so not joined")
def k_near(model, opt):
    at = {id(p): i for i, p in enumerate(model.P)}; name = lambda p: model.label(at[id(p)]); rows = []
    for f, n in nearly.alike(nearly.find(model.m, [[model.P[i] for i in c] for c in model.components()])):
        rows.append(_row("K-NEAR", name(f["move"]), nearly.say(f, name).split(": ", 1)[1] + (". %d places like this" % n if n > 1 else ""), (at[id(f["move"])], at[id(f["to"])])))
        if not f["loose"]:
            rows[-1]["severity"] = "P3"  # both are held elsewhere
    return rows


@rule("K-FRONT", "P3", "hair or a hat sits back to front: meant?")
def k_front(model, opt):
    return [_row("K-FRONT", model.label(i), "its back is where %s: turned %d degrees. Turn it half round on the stud, or leave it if that is meant" % (
        " and ".join(t for t in (face and "the face of %s is" % model.label(h), torso is not None and "the front of %s is" % model.label(torso)) if t), round(abs(deg))), (i, h))
            for i, h, torso, face, deg in fronts.find(model)]


LINES = re.compile(r"(String Braided|Minifig Chain|Cable Flexible)\b")  # ready lines with a place to hold at both ends. Hoses, whips, bars: not
END = 2.0  # studs from the tip: the end stud of a string or chain, the ring and the grip beside it of a cable


@rule("K-END", "P3", "a string, chain or cable is held at one end only: meant to hang free?")
def k_end(model, opt):
    model.joints()
    rows = []
    for i in range(model.n):
        p = model.P[i]
        if not model.adj[i] or not LINES.match(p.content.spec.name):
            continue
        lo, hi = p.content.bounding_box; lo, hi = _s(lo), _s(hi)
        d = max(range(3), key=lambda k: hi[k] - lo[k])  # the line's long way, in its own frame
        conns = list(p.content.connectors); at = [_s(c.position)[d] for c in conns]
        ends = [[c for c, v in zip(conns, at) if v < lo[d] + END], [c for c, v in zip(conns, at) if v > hi[d] - END]]
        if hi[d] - lo[d] < 2 * END or not all(ends):
            continue  # a single end or link
        world = [[_s(p.pose.apply(c.position)) for c in e] for e in ends]; held, sure = [False, False], True
        for j in model.adj[i]:
            ks = model.kinds.get(tuple(sorted((i, j))), [])
            sure &= bool(ks) and all(k[0] != "interlock" for k in ks)  # a joint without its place: which end it is cannot be told
            for k in ks if sure else []:
                mine = _s((k[0] if i < j else k[1]).position)
                for e in (0, 1):
                    held[e] |= any(math.dist(mine, w) < 0.02 for w in world[e])
        if sure and sum(held) == 1:
            free = world[held.index(False)]; mid = [sum(w[k] for w in free) / len(free) for k in range(3)]
            rows.append(_row("K-END", model.label(i), "the end at (%.1f, %.1f, %.1f) holds to nothing. Meant to reach a lug: a ready line never changes its length, so move the lug" % (
                mid[0], mid[1], mid[2] * 2.5), (i,)))
    return rows


# K-ORDER builds each SUB-ASSEMBLY along its own up. A sub-assembly is a connected group of parts whose own up (the way
# their studs point) is the same: a panel raised on its edge, one face of a sideways skin, a tilted limb. A part that hangs
# under another by a stud has the same up as that one, so it is always in the same sub-assembly and is still found.
def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def subassemblies(model):
    """[{"parts", "up"}], the one that stands on the ground first, then the largest. Sets model.up (each part's own up)."""
    model.joints()
    up = model.up = []
    for p in model.P:
        d = p.pose.rotation @ bl.Vec3(0, 0, 1)
        up.append((float(d.x), float(d.y), float(d.z)))
    seen, units, foot = set(), [], set(model.foot())
    for s in range(model.n):
        if s in seen:
            continue
        seen.add(s); grp = [s]
        for u in grp:  # grows while it is walked
            for v in model.adj[u]:
                if v not in seen and _dot(up[s], up[v]) > 0.99996:  # within half a degree
                    seen.add(v); grp.append(v)
        units.append({"parts": sorted(grp), "up": up[s]})
    return sorted(units, key=lambda u: (-len(foot.intersection(u["parts"])), -len(u["parts"])))


def _laid_on(model, i, j):
    """True: part i is pressed down (along its own up) onto a stud of part j. None: they hold by a clip, bar, pin, axle, ball
    or interlock, which has no under and over. False: neither."""
    out = False
    for x, y in model.kinds.get((min(i, j), max(i, j)), []) or [("interlock", None)]:
        if x != "interlock" and {x.type.name, y.type.name} & {"stud", "open_stud"} and {x.type.name, y.type.name} & {"antistud", "tube"}:
            its = y if i < j else x
            if its.type.name in ("stud", "open_stud") and _dot([float(getattr(its.axis, k)) for k in "xyz"], model.up[i]) > 0.999:
                return True
        else:
            out = None
    return out


def _hanging(model, unit):
    """Walks a sub-assembly layer by layer along its own up. Returns the parts that hold to nothing when their layer is laid,
    and each part's layer in plates. A part is held by an earlier part of the sub-assembly, or by a part of another one
    that it is laid on, clipped or pinned to."""
    parts, up = unit["parts"], unit["up"]; mine = set(parts)
    L = {i: _dot(_s(model.P[i].pose.apply(model.P[i].content.alignment_box[0])), up) * 2.5 for i in parts}
    g = min(L.values()); L = {i: round(v - g, 2) for i, v in L.items()}
    placed = {i for i in parts if L[i] <= 0.5 or any(j not in mine and _laid_on(model, i, j) is not False for j in model.adj[i])}
    hanging = []
    for h in sorted(set(L.values())):
        new = [i for i in parts if L[i] <= h + 1e-6 and i not in placed]
        ch = True
        while ch:
            ch = False
            for i in list(new):
                if placed.intersection(model.adj[i]):
                    placed.add(i); new.remove(i); ch = True
        hanging += [i for i in new if abs(L[i] - h) < 1e-6]
    return hanging, L


def _locked(model):
    """Parts in a closed ring of "this one is laid on that one": no order lets every one of them go on from above."""
    on = {i: {j for j in model.adj[i] if _laid_on(model, i, j)} for i in range(model.n)}
    under = {i: {j for j in on if i in on[j]} for i in on}
    left = set(on); ch = True
    while ch:  # take away what has nothing under it, or nothing on it, until only rings (and what joins two rings) are left
        out = {i for i in left if not on[i] & left or not under[i] & left}
        left -= out; ch = bool(out)
    return left


def _facing(v):
    names = {"right": (1, 0, 0), "left": (-1, 0, 0), "back": (0, 1, 0), "front": (0, -1, 0), "up": (0, 0, 1), "down": (0, 0, -1)}
    return next((n for n, d in names.items() if _dot(v, d) > 0.999), "(%.2f, %.2f, %.2f)" % v)


def _groups(model, some):
    """The parts in `some`, in groups that hold each other."""
    some, seen = list(some), set(); inside = set(some)
    for s in some:
        if s not in seen:
            seen.add(s); grp = [s]
            for u in grp:
                for v in model.adj[u]:
                    if v in inside and v not in seen:
                        seen.add(v); grp.append(v)
            yield grp


@rule("K-ORDER", "P2", "built layer by layer, each sub-assembly along its own up, a part has nothing under it when its layer is laid")
def k_order(model, opt):
    rows = []
    model.units = subassemblies(model)
    for u in model.units:
        hanging, L = _hanging(model, u); face = _facing(u["up"])
        whole = [g for g in _groups(model, hanging) if len(g) > 1]
        alone = collections.defaultdict(list)  # single parts of one height in one sub-assembly: the same step, so one row
        for g in _groups(model, hanging):
            if len(g) == 1:
                alone[round(L[g[0]], 1)].append(g[0])
        for grp in whole + list(alone.values()):
            many, each = len(grp) > 1, grp not in whole
            hold = sorted({v for x in grp for v in model.adj[x]} - set(hanging), key=lambda v: L.get(v, 0))
            hs = sorted({model.bottom(i) for i in grp})
            kinds = {model.P[i].content.spec.category for i in grp}
            noun = kinds.pop().lower() if kinds <= {"Plate"} or kinds <= {"Brick"} or kinds <= {"Tile"} else "part"
            where = "%d %s%s %s h %g" % (len(grp), noun, "s" if many else "", "at" if len(hs) == 1 else "from", hs[0])
            if many:
                ids = collections.Counter(model.P[i].content.ldraw_id for i in grp)
                where += " (%s)" % ", ".join("%s x%d" % kv for kv in ids.most_common(6)) + ", e.g. " + model.label(grp[0])
            else:
                where += ", " + model.label(grp[0])
            if face != "up":
                where += ", in a sub-assembly of %d built with its studs to %s" % (len(u["parts"]), face)
            it = "them" if many and not each else "it"
            r = _row("K-ORDER", where, "%sheld only from above, by %s: lay %s together with what holds %s, or press %s on from below" % (
                "each " if many and each else "", ", ".join(model.label(v) for v in hold[:3]) + (" ..." if len(hold) > 3 else ""), it, it, it), grp)
            if not many:
                r["severity"] = "P3"  # one part alone: easily done by hand, but the building order must say so
            rows.append(r)
    for grp in _groups(model, sorted(_locked(model))):
        rows.append(_row("K-ORDER", "%d parts, e.g. %s" % (len(grp), model.label(grp[0])),
                         "each is laid on another of them, in a ring: none can be the last: %s" % ", ".join(model.label(i) for i in grp[:6]), grp))
    rows.sort(key=lambda r: -len(r["parts"]))
    return rows


# K-SEE: a gap that begins at most 5 plates over the model's lowest point, with at most 3 studs of material on either side of it, is
# what stands between legs on a base (a figure without a base has no such hole: the gap is open below). One P3 row for all of them in a view.
LEGS = (5, 3)
VIEWS = (("front", 0, 0), ("side", 90, 0), ("top", 0, 90))


def _views(model, opt):
    """Holes and slits of the three axis views, computed once per model (K-SEE and K-GAP share them)."""
    if getattr(model, "_gaps", None) is not None:
        return model._gaps
    if os.path.join(KIT, "render") not in sys.path:
        sys.path.insert(0, os.path.join(KIT, "render"))
    try:
        import render as R
    except SystemExit as e:
        model._gaps = str(e)[:160]
        return model._gaps
    path, tmp = model.ldr_path, None
    if path is None:
        import tempfile
        tmp = tempfile.mkdtemp(prefix="checks-")
        path = os.path.join(tmp, "model.ldr")
        open(path, "w").write(ldraw_text(model.m, model.title))
    out = {}
    for view, az, el in VIEWS:
        out[view] = R.gaps(path, az, el, pps=opt.get("see_pps", 10), min_area=opt.get("see_min_area", 0.3),
                           slit=opt.get("slit_width", 1.0), deep=opt.get("slit_deep", 1.5), slit_area=opt.get("slit_min_area", 0.6))
    if tmp:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    model._gaps = out
    return out


@rule("K-SEE", "P2", "a gap a viewer sees through, along one of three axes (front, side, top)")
def k_see(model, opt):
    g = _views(model, opt)
    if isinstance(g, str):
        return [dict(_row("K-SEE", "not run", g), severity="P3")]
    rows = []
    for v, _, _ in VIEWS:
        legs = []
        for h in g[v]["holes"]:
            if h.get("foot", 99) <= LEGS[0] and h["beside"] <= LEGS[1]:
                legs.append(h)
            else:
                rows.append(_row("K-SEE", "%s view, around %s" % (v, h["at"]), "a hole of %.2f square studs, %.2f wide" % (h["area"], h["width"])))
        if legs:  # never dropped: a part left out between two narrow pillars looks the same. A row for each view, so that a waiver for one view leaves the others
            r = _row("K-SEE", "%s view, around %s" % (v, "; ".join(str(h["at"]) for h in legs)), "%s low over the base, between narrow supports (legs, an arch): %s. Is it meant?" % (
                "a hole" if len(legs) == 1 else "%d holes" % len(legs), ", ".join("%.2f square studs, %.2f wide, %g plates high" % (h["area"], h["width"], h["high"]) for h in legs)))
            r["severity"] = "P3"
            rows.append(r)
    return rows


@rule("K-GAP", "P3", "a narrow gap cuts into the outline, or shows a part far behind it (worth a look beside the photo)")
def k_gap(model, opt):
    g = _views(model, opt)
    if isinstance(g, str):
        return []
    return [_row("K-GAP", "%s view, around %s" % (v, h["at"]), "a slit of %.2f square studs, %.2f wide" % (h["area"], h["width"]))
            for v, _, _ in VIEWS for h in g[v]["slits"][:8]]


def ldraw_text(m, title="model"):
    from bricklayer.ldraw import partdata
    from bricklayer.ldraw.conversion import format_ldu, pose_to_ldraw
    from bricklayer.ldraw.colors import format_color_code
    lines = ["0 " + title]
    for p in m.flattened_placements:
        c = p.content
        rot, tr = pose_to_ldraw(partdata.record(c.ldraw_id).ldraw_pose(p.pose))
        lines.append("1 %s %s %s %s.dat" % (format_color_code(c.color.ldraw_id), " ".join(format_ldu(v) for v in tr.tolist()),
                                            " ".join(format_ldu(v) for v in rot.flatten().tolist()), c.ldraw_id))
    import bent
    return bent.whole("\n".join(lines) + "\n", title)


@rule("K-BEND", "P2", "a bent hose or soft axle: too tight, not its real length, or held where it would spring straight")
def k_bend(model, opt):
    import bent
    rows = []
    for i, p in enumerate(model.P):
        for sev, text in bent.faults(p, model.P[:i] + model.P[i + 1:]) if p.content.ldraw_id in bent.INFO else ():
            rows.append(dict(_row("K-BEND", model.label(i), text, (i,)), severity=sev))
    return rows


# ---------------------------------------------------------------------------------------------------- waivers and run
def load_waivers(path):
    """(valid waivers, refused rows)."""
    if not path or not os.path.exists(path):
        return [], []
    data = json.load(open(path))
    ok, bad = [], []
    for w in data.get("waivers", data if isinstance(data, list) else []):
        why = []
        if w.get("rule") not in RULES:
            why.append("unknown rule %r" % w.get("rule"))
        if not str(w.get("reason", "")).strip():
            why.append("no reason")
        try:
            datetime.date.fromisoformat(str(w.get("date", "")))
        except ValueError:
            why.append("no date (YYYY-MM-DD)")
        if why:
            bad.append({"rule": "K-WAIVER", "severity": "P3", "meaning": "a waiver is refused", "where": path,
                        "detail": "%s: %s" % (json.dumps(w), ", ".join(why)), "parts": []})
        else:
            ok.append(w)
    return ok, bad


def run(target, only=None, skip=None, waivers=None, brought=False, **opt):
    """Run the rules on a model (an .ldr path, a bricklayer model, or a Robot). Returns (rows, info). brought=True: the milder answer for a file
    that a person brings; a model in memory was built here, so it is refused."""
    if brought and not isinstance(target, str):
        raise ValueError("brought is for a file that a person brings. A model built here is checked strictly")
    if isinstance(target, str):
        model = Model.load(target, brought)
        if waivers is None:
            waivers = os.path.join(os.path.dirname(model.ldr_path), "checks-waivers.json")
    else:
        m = getattr(target, "m", target)
        model = Model(m, title=getattr(target, "title", "model"))
        model.lost = target.not_read() if hasattr(target, "not_read") else {}
    if brought and model.n:
        model.bring()
    rows = []
    for rid, r in RULES.items():
        if rid != "K-READ" and (not model.n or only and rid not in only or skip and rid in skip):
            continue  # K-READ always runs: a check of half a model must not read as passed
        rows += r.fn(model, opt)
    ok, bad = load_waivers(waivers)
    for row in rows:
        for w in ok:
            if w["rule"] == row["rule"] and (not w.get("match") or w["match"] in row["where"] or w["match"] in row["detail"]):
                row["waived"] = "%s (%s)" % (w["reason"], w["date"])
                break
    rows += bad
    rows.sort(key=lambda r: (r["severity"], "waived" in r, r["rule"], r.get("unseen", False), r.get("alike", "")))
    for k, row in enumerate(rows, 1):
        row["id"] = "F%d" % k
    ws = getattr(model, "weakest_rows", None)
    if not ws and getattr(model, "weak_measured", None):
        ws = [("%d or more" % model.weak_measured, [], [], "")]
    info = {"parts": model.n, "pieces": len(model.components()), "collisions": len(model.real), "interlocks": len(model.inter),
            "weakest_cut": (ws[0][0] if ws else None), "weakest_cut_parts": (len(ws[0][1]) if ws and ws[0][1] else None)}
    if brought:
        import known_joints.brought as limits
        loose = model.lying() if model.n else []
        info.update(brought=True, collisions=sum(p.fails for p in model.places), look=sum(not p.fails for p in model.places), loose=len(loose), ask=sum(b.ask for b in loose),
                    settled=model.notes + [limits.told(*s) for s in model.settled])
    if model.lost:
        info["not_read"] = model.lost
    if getattr(model, "units", None):
        info["subassemblies"] = [{"parts": len(u["parts"]), "studs_to": _facing(u["up"]), "first": model.label(u["parts"][0])} for u in model.units]
    return rows, info


def failing(rows):
    """The findings that fail a model: open (not waived), P0 or P1."""
    return [r for r in rows if r["severity"] in ("P0", "P1") and "waived" not in r]


def verdict(rows, info, some=False):
    """(whether the model passes, that in one line). some: not every rule was run."""
    if not info["parts"]:
        return False, "FAIL: no part was read. Nothing was checked."
    bad = failing(rows); notes = sum("waived" not in r for r in rows) - len(bad); let = sum("waived" in r and r["severity"] in ("P0", "P1") for r in rows)
    more = "" if not notes else "%d more to look at" % notes if bad else "%d to look at, which fail%s nothing" % (notes, "s" if notes == 1 else "")
    if bad:
        said = "FAIL: %d to put right: %s%s." % (len(bad), ", ".join(r["id"] for r in bad[:12]), " and %d more" % (len(bad) - 12) if len(bad) > 12 else "")
    else:
        said = "PASS: nothing to put right."
    return not bad, " ".join([said] + ([more + "."] if more else []) + (["Waived: %d that would fail." % let] if let else [])
                             + (["This run took only some of the rules."] if some else []))


def report(rows, info, full=False):
    """The rows as text. Round 1x1 parts that can turn without its being seen (K-TURN, P3) are one line with their count; full=True
    lists each. So are four or more turning groups of the same parts (K-TURN, P2). Nothing else is left out, and `rows` always holds them all."""
    open_ = [r for r in rows if "waived" not in r]
    head = "checks: %d parts, %d connected group%s, %d collisions, %d interlocks; weakest cut %s; %d to put right, %d to look at, %d waived" % (
        info["parts"], info["pieces"], "" if info["pieces"] == 1 else "s", info["collisions"], info["interlocks"],
        ("%s joints under %s parts" % (info["weakest_cut"], info["weakest_cut_parts"]) if info["weakest_cut_parts"] else "%s joints" % info["weakest_cut"]) if info["weakest_cut"] is not None else "not measured (K-WEAK not run, or no foot)",
        len(failing(rows)), len(open_) - len(failing(rows)), len(rows) - len(open_))
    out = ([kit_read.said(info["not_read"], "the model")] if info.get("not_read") else []) + [head]
    if info.get("brought"):
        from known_joints import brought, loose
        out.append("  BROUGHT  the milder answer, for a model that a person brings: %d overlap%s fail%s (%s), %d small one%s to look at (K-LOOK), weak joints too (K-WEAK). %s" % (
            info["collisions"], "" if info["collisions"] == 1 else "s", "s" if info["collisions"] == 1 else "", brought.SAID, info["look"], "" if info["look"] == 1 else "s",
            "%d place%s with loose parts, listed and no fault (K-FLOAT, K-REST)" % (info["loose"], "" if info["loose"] == 1 else "s") if info["loose"] else "No part is loose"))
        if info["ask"]:
            out.append("  ASK      the person, %s: %s" % ("about 1 place" if info["ask"] == 1 else "about %d places" % info["ask"], loose.ASK))
        if info["loose"] and info.get("not_read"):
            out.append("  NOTE     Some parts were not read (above). One of them may be what holds a loose part.")
        out += ["  NOTE     " + t for t in info["settled"]]
    if len(info.get("subassemblies", ())) > 1:
        c = collections.Counter(u["studs_to"] for u in info["subassemblies"])
        out.append("  K-ORDER built %d sub-assemblies, each along its own up (studs to %s); the list is in --json" % (sum(c.values()), ", ".join("%s: %d" % kv for kv in c.most_common(6)) + (", ..." if len(c) > 6 else "")))
    for k, r in enumerate(rows):
        if r.get("unseen") and not full:
            same = lambda q: q.get("unseen") and q.get("waived") == r.get("waived")
            if k and same(rows[k - 1]):
                continue  # counted in the line above
            run_ = list(itertools.takewhile(same, rows[k:]))
            if len(run_) > 1:
                ids = collections.Counter(q["where"].split(" at ")[0] for q in run_)
                out.append("  %s to %s P3  K-TURN    %d round 1x1 parts on one stud each (%s): a turn does not show. Each one: checks.py --full, or rules(full=True)%s" % (
                    r["id"], run_[-1]["id"], len(run_), ", ".join("%s x%d" % kv for kv in ids.most_common(6)) + (", ..." if len(ids) > 6 else ""),
                    ("   [waived: %s]" % r["waived"]) if "waived" in r else ""))
                continue
        if r.get("alike") and not full:
            same = lambda q: q.get("alike") == r["alike"] and q.get("waived") == r.get("waived")
            run_ = list(itertools.takewhile(same, rows[k:])); before = len(list(itertools.takewhile(same, reversed(rows[:k]))))
            if len(run_) + before > 3:
                if not before:
                    out.append("  %s to %s P2  K-TURN    %d times %s on one stud: each group turns as one, nothing stops it. First: %s. Each one: checks.py --full, or rules(full=True)%s" % (
                        r["id"], run_[-1]["id"], len(run_), r["alike"], r["where"], ("   [waived: %s]" % r["waived"]) if "waived" in r else ""))
                continue
        out.append("  %-4s %s  %-9s %s: %s%s" % (r["id"], r["severity"], r["rule"], r["where"], r["detail"],
                                                 ("   [waived: %s]" % r["waived"]) if "waived" in r else ""))
    weak = [r for r in rows if r["rule"] == "K-WEAK"]
    if weak:
        p2 = [r["id"] for r in weak if r["severity"] == "P2" or r["severity"] == "P1" and "waived" in r]  # an open P1 is put right, not noted
        out.append("  K-WEAK   %sA group people will lift the model by (a handle, a head, a ring) counts as P1, whatever its row says: the kit cannot know which one that is." % (
            "FOR THE NOTE, weak points, one line each, waived or not: %s. " % ", ".join(p2) if p2 else ""))
    return "\n".join(out)


def rules_table():
    return "\n".join("%-9s %s  %s" % (r.id, r.severity, r.meaning) for r in RULES.values())
