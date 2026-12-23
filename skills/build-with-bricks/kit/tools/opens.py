"""opens.py MODEL.ldr WHICH PARTS MOVE, WHICH WAY : does a lid, roof, door or wing open without catching? Moves the named parts in small
steps, counts the collisions at every step and names the parts that meet. Closed and open can both be clean while the way between is not.
  Which parts move, one of:
    --parts 58-118,140      part lines of the file, counted from 1 (the lines that begin with 1)
    --submodel NAME         a sub-model of the file; if it is used more than once, every copy moves
    --box x0,x1,y0,y1,h0,h1 every part that lies wholly inside; x, y in studs, h in plates, as checks.py prints places
    --open OTHER.ldr        the same model saved without them: what is missing there moves
  Which way, one of:
    --lift up               or down, left, right, front, back, or a direction x,y,z; --far STUDS (default: until it is clear of the rest)
    --turn 90               degrees, minus for the other way, about the one pin, hinge or stud line that joins the parts to the rest;
                            or about --axis x|y|h --at x,y,h
  --steps N                 default: no point moves more than 0.2 stud a step in a lift, 0.5 stud in a turn
Not seen: whether a hand can grip it or how hard it pulls, parts that bend, a tilt on the way. way_in() in a build script looks for
ANY straight way out; this tool tests YOUR way, and turns.
Exit code 1 when something catches or the file holds parts the kit cannot read, 2 when the question is not clear, else 0."""
import argparse, collections, itertools, math, os, sys
KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, KIT)
import numpy as np
import bricklayer as bl
import checks
from checks import interlock, wayin
from bricklayer.geometry.collision import colliding_pairs
from bricklayer.geometry.linalg import Mat3, rotation_about

_n = lambda n, w: "%d %s%s" % (n, w, "" if n == 1 else "s")


class Unclear(Exception):
    """The question cannot be answered as asked; the text says why."""


def add_which(ap):
    """The options that name parts of a model; seams.py has them too."""
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--parts"); g.add_argument("--submodel"); g.add_argument("--box"); g.add_argument("--open")


def numbers(text, n, what):
    try: v = [float(q) for q in text.split(",")]
    except ValueError: v = []
    if len(v) != n or not all(map(math.isfinite, v)): raise Unclear("%s needs %d numbers with commas between them, not %r" % (what, n, text))
    return v


def boxes(model):
    """The body of every part without its studs, along x, y and z, in studs: two arrays (lowest, highest corner)."""
    out = []
    for p in model.P:
        b = checks.Cuboid.spanning(*p.content.alignment_box).transformed(p.pose).aabb; out.append([checks._s(b[0]), checks._s(b[1])])
    out = np.array(out); return out[:, 0], out[:, 1]


def _sub(build, name):
    """For every part of the build, in order: does it stand in a sub-model of this name?"""
    out = []; named = [p.content for k, p in build.names.items() if k.lower().removesuffix(".ldr") == name]
    for p in build.placements:
        if not hasattr(p.content, "placements"): out.append(False)
        elif any(p.content is c for c in named): out += [True] * len(p.content.flattened_placements)
        else: out += _sub(p.content, name)
    return out


def which(model, a):
    """The numbers in model.P of the parts the options name; None when no option is given."""
    if a.parts:
        try: got = {i - 1 for q in a.parts.split(",") for i in range(int(q.split("-")[0]), int(q.split("-")[-1]) + 1)}
        except ValueError: raise Unclear("--parts is a list such as 58-118,140, not %r" % a.parts)
        if model.lost: raise Unclear("the kit cannot read every part of this file, so its part lines cannot be counted")
        if got and (min(got) < 0 or max(got) >= model.n): raise Unclear("--parts names a line that is not there: the file has %d parts" % model.n)
    elif a.submodel:
        got = {i for i, s in enumerate(_sub(model.m, a.submodel.lower().removesuffix(".ldr"))) if s}
    elif a.box:
        b = numbers(a.box, 6, "--box"); lo, hi = boxes(model); e = 0.02
        got = {i for i in range(model.n) if all(lo[i][k] >= b[2 * k] / u - e and hi[i][k] <= b[2 * k + 1] / u + e for k, u in enumerate((1, 1, 2.5)))}
    elif a.open:
        key = lambda p: (p.content.ldraw_id, tuple(round(v, 1) for v in checks._kit(p.center)))
        other = checks.Model.load(a.open); there = collections.Counter(key(p) for p in other.P); got = set()
        for i, p in enumerate(model.P):
            if there[key(p)]: there[key(p)] -= 1
            else: got.add(i)
        over = sum(there.values())
        if over: raise Unclear("%s of --open %s not in the model at the same place: save both files from one build" % (_n(over, "part"), "is" if over == 1 else "are"))
    else: return None
    if not got: raise Unclear("no part is named by that")
    return sorted(got)


def line_of(model, move):
    """(point, direction) of the one line about which the moving parts can turn: that of the pins, hinges, clips between them and the rest, or of studs."""
    model.joints(); move = set(move)
    ks = [k for e, v in model.kinds.items() if len(move & set(e)) == 1 for k in v if k[1] is not None]
    ks = [k for k in ks if not {k[0].type.name, k[1].type.name} <= checks.STUDLIKE] or ks
    lines = []
    for x, _ in ks:
        p = np.array(checks._s(x.position)); u = np.array([float(getattr(x.axis, k)) for k in "xyz"])
        if not any(abs(u @ v) > .9999 and np.linalg.norm((p - q) - ((p - q) @ v) * v) < .02 for q, v in lines): lines.append((p, u))
    if len(lines) != 1: raise Unclear("the moving parts are joined to the rest on %s, so the line they turn about is not clear: give --axis and --at" % _n(len(lines), "line"))
    return lines[0]


def lift(model, move, way="up", far=None, steps=None):
    """The motion, as a list of (what to call the step, rotation, shift in studs)."""
    d = np.array(direction(way)); lo, hi = wayin._boxes(model, move); rest = sorted(set(range(model.n)) - set(move))
    if far is None:
        slo, shi = wayin._boxes(model, rest); lo, hi, slo, shi = lo.min(0), hi.max(0), slo.min(0), shi.max(0)
        far = max(min(((shi[k] - lo[k]) if d[k] > 0 else (hi[k] - slo[k])) / abs(d[k]) for k in range(3) if abs(d[k]) > 1e-6), 0) + .2
    if far <= 0: raise Unclear("--far must be more than 0")
    n = steps or max(1, math.ceil(far / .2 - 1e-9)); up = abs(d[2]) > .9999
    return [("%.1f studs%s" % (t, " (%.1f plates)" % (t * 2.5) if up else ""), np.eye(3), d * t) for t in (far * i / n for i in range(n + 1))]


def direction(way):
    d = wayin.SIDES.get(way) or numbers(way, 3, "--lift, if it is not up, down, left, right, front or back,"); s = math.sqrt(sum(v * v for v in d))
    if not s: raise Unclear("a direction 0,0,0 points nowhere")
    return [v / s for v in d]


def turn(model, move, degrees, line, steps=None):
    if not degrees or not math.isfinite(degrees): raise Unclear("--turn needs an angle that is not 0")
    c, u = line; lo, hi = wayin._boxes(model, move); lo, hi = lo.min(0), hi.max(0)
    r = max(np.linalg.norm(np.cross(np.array([x, y, z]) - c, u)) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2]))
    n = steps or max(1, math.ceil(abs(degrees) / min(checks.SWING, math.degrees(.5 / max(r, .1)))))
    out = []
    for i in range(n + 1):
        t = degrees * i / n; R = np.array([[float(v) for v in row] for row in rotation_about(bl.Vec3(*map(float, u)), t).entries]); out.append(("%.1f degrees" % t, R, c - R @ c))
    return out


def pinned(model, line):
    """The pairs a round pin or axle in a round hole on this line joins: they turn in each other, and the slots of a drawn pin rub at some angles. An axle in an axle hole is not one."""
    c, u = line; out = set()
    for e, ks in model.kinds.items():
        for x, y in ks:
            if y is None or "pin_hole" not in {x.type.name, y.type.name}: continue
            d = np.array(checks._s(x.position)) - c
            if abs(u @ [float(getattr(x.axis, k)) for k in "xyz"]) > .9999 and np.linalg.norm(d - (d @ u) * u) < .02: out.add(e)
    return out


def follow(model, move, motion, line=None):
    """[{(moving part, standing part), ...}] : what collides at each step. A clip, ball or pin that lets go in the first wayin.SNAP studs of a lift is
    no collision (it rubs, as in checks/wayin.py); what the kit's check calls an interlock is none either, nor a pin that turns in its own hole on `line`."""
    move = sorted(move); rest = np.array(sorted(set(range(model.n)) - set(move))); model.joints()
    b = np.array([[checks._s(v) for v in p.bounding_box] for p in model.P]); mid, half = b.mean(1), (b[:, 1] - b[:, 0]) / 2
    grips = {e for e, ks in model.kinds.items() if any(k[1] is None or not {k[0].type.name, k[1].type.name} <= checks.STUDLIKE for k in ks)}
    rub = pinned(model, line) if line else set(); out = []
    for _, R, t in motion:
        pose = bl.Pose(Mat3(tuple(tuple(float(v) for v in row) for row in R)), bl.Position.from_stud_units(bl.Vec3(*map(float, t)))); hits = set()
        m = mid[move] @ R.T + t; h = half[move] @ abs(R).T; let = rub if line else grips if np.linalg.norm(t) <= wayin.SNAP else ()
        x, y = np.nonzero((abs(m[:, None] - mid[rest][None]) < h[:, None] + half[rest][None]).all(2)); P = {}
        for i, j in zip(x.tolist(), y.tolist()):
            p, q = move[i], int(rest[j]); P[p] = P.get(p) or model.P[p].transformed(pose)
            if not colliding_pairs([P[p].collision_body, model.P[q].collision_body]) or t.any() and (min(p, q), max(p, q)) in let: continue
            if not interlock.explained(P[p], model.P[q]): hits.add((p, q))
        out.append(hits)
    return out


def text(model, move, motion, found, limit=12):
    """The result in words. Places are those of the model as it was saved."""
    names = [m[0] for m in motion]; move = set(move); seen, groups = set(), 0
    for s in sorted(move):
        if s in seen: continue
        groups += 1; st = [s]; seen.add(s)
        while st:
            for v in model.adj[st.pop()]:
                if v in move and v not in seen: seen.add(v); st.append(v)
    held = sum(n for (a, b), n in model.joints().items() if (a in move) != (b in move))
    out = ["opens: %s of %d move %s in %s; they are %s, joined to the rest by %s" % (_n(len(move), "part"), model.n, names[-1], _n(len(motion) - 1, "step"), _n(groups, "group"), _n(held, "joint"))]
    if model.lost: out.insert(0, checks.kit_read.said(model.lost, "the model"))
    if found[0]: out.append("  Before anything moves, %s already: put that right first (K-COLLIDE in checks.py)." % ("%s of parts overlap" % _n(len(found[0]), "pair") if len(found[0]) > 1 else "1 pair of parts overlaps"))
    if not any(found): return "\n".join(out + ["  FREE: nothing catches at any step."])
    runs = [(n, len(list(g))) for n, g in itertools.groupby(len(f) for f in found)]
    out.append("  CATCHES at %d of %d places looked at. Collisions at each, from the start: %s" % (sum(map(bool, found)), len(found), ", ".join("%d (x%d)" % r if r[1] > 1 else "%d" % r[0] for r in runs)))
    pairs = {}
    for k, f in enumerate(found):
        for e in sorted(f): pairs.setdefault(e, []).append(k)
    for (p, q), at in list(pairs.items())[:limit]:
        ends = [k for k in at if k - 1 not in at], [k for k in at if k + 1 not in at]  # it may catch, come free and catch again
        out.append("  moving %s meets %s %s" % (model.label(p), model.label(q), ", again ".join("at " + names[k] if k == e else "from %s to %s" % (names[k], names[e]) for k, e in zip(*ends))))
    if len(pairs) > limit: out.append("  and %d more pairs" % (len(pairs) - limit))
    return "\n".join(out)


def main():
    if "--help" in sys.argv or "-h" in sys.argv: print(__doc__); return 0
    ap = argparse.ArgumentParser(usage=__doc__, add_help=False); ap.add_argument("model"); add_which(ap)
    g = ap.add_mutually_exclusive_group(required=True); g.add_argument("--lift"); g.add_argument("--turn", type=float)
    ap.add_argument("--far", type=float); ap.add_argument("--axis", choices=("x", "y", "h")); ap.add_argument("--at"); ap.add_argument("--steps", type=int); a = ap.parse_args()
    try:
        if a.steps is not None and a.steps < 1: raise Unclear("--steps must be 1 or more")
        if a.lift and (a.axis or a.at) or a.lift is None and a.far is not None: raise Unclear("--far goes with --lift; --axis and --at go with --turn")
        if bool(a.axis) != bool(a.at): raise Unclear("--axis and --at go together: a direction and a point on the line")
        model = checks.Model.load(a.model); move = which(model, a)
        if move is None: raise Unclear("say which parts move: --parts, --submodel, --box or --open")
        if len(move) == model.n: raise Unclear("every part of the model would move, so nothing is left to catch on")
        line = None
        if a.lift: motion = lift(model, move, a.lift, a.far, a.steps)
        else:
            x, y, h = numbers(a.at, 3, "--at") if a.at else (0, 0, 0)
            line = (np.array([x, y, h / 2.5]), np.eye(3)["xyh".index(a.axis)]) if a.axis else line_of(model, move); motion = turn(model, move, a.turn, line, a.steps)
    except (Unclear, OSError) as e:
        print("opens: %s" % ("cannot open %s: %s" % (e.filename, (e.strerror or str(e)).lower()) if isinstance(e, OSError) else e), file=sys.stderr); return 2
    found = follow(model, move, motion, line); print(text(model, move, motion, found))
    return 1 if model.lost or any(found) else 0


if __name__ == "__main__":
    sys.exit(main())
