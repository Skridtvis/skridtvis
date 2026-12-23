"""wayin.py: can a finished block be put in place? Every other check looks at the model as it stands; this one moves a block (a set of parts) out, up
first, then down, the four sides and the block's own axes, and says what it hits and from what lift; if no straight way is free, it tries one bend: from
every place it reached on a straight way, 0.1 stud apart, off along every other way. A way out is a way in. No second bend, no tilting, no turning, no
bending of parts, no fingers; a gap that leaves less than 0.1 stud of room at the bend can be missed. BLOCKED means "not by these moves", not "cannot be built"."""
import numpy as np, fcl
from . import interlock

STEP = 0.1     # studs between two looks; the thinnest wall of a part is 0.2
SNAP = 0.6     # studs: so far a clip, ball, hinge or pin may rub on what it holds while it lets go
DEEP = 2.0     # studs: a pin or axle rubs along its own axis until it is out
STUDLIKE = {"stud", "open_stud", "antistud", "tube", "post"}
SIDES = {"up": (0, 0, 1), "down": (0, 0, -1), "left": (-1, 0, 0), "right": (1, 0, 0), "front": (0, -1, 0), "back": (0, 1, 0)}


def _mesh(model, some):
    tri = [interlock._solid(model.P[i]) for i in some]
    own = np.repeat(some, [len(t) for t in tri]); V = np.concatenate(tri).reshape(-1, 3)
    b = fcl.BVHModel(); b.beginModel(len(V), len(own)); b.addSubModel(V, np.arange(len(V), dtype=np.int32).reshape(-1, 3)); b.endModel()
    return fcl.CollisionObject(b, fcl.Transform()), own


def _boxes(model, some):
    t = [interlock._solid(model.P[i]).reshape(-1, 3) for i in some]
    return np.array([v.min(0) for v in t]), np.array([v.max(0) for v in t])


def ways(model, block):
    """The six sides, then the block's own axes where they differ: {name: direction}."""
    out = dict(SIDES)
    for i in block:
        for k, n in ((2, "up"), (0, "side"), (1, "front")):
            for s in (1, -1):
                d = tuple(s * float(r[k]) for r in model.P[i].pose.rotation.entries)
                if all(sum(a * b for a, b in zip(d, e)) < 0.9999 for e in out.values()) and len(out) < 14:
                    out["its own %s%s (%.2f, %.2f, %.2f)" % ("" if s > 0 else "minus ", n, *d)] = d
    return out


def way_in(model, block, standing=None, first=True, bend=True):
    """[{"way", "free", "hits": [(lift from, lift to in studs, block part, standing part)]}] for the parts `block` (numbers in model.P) while the parts
    `standing` stand (default: all others). first=True stops at the first free way; else every straight way is tried. bend=False: straight ways only."""
    block = sorted(set(block)); standing = sorted(set(range(model.n) if standing is None else standing) - set(block))
    if not block or not standing: return [{"way": "up", "free": True, "hits": []}]
    model.joints(); lo, hi = _boxes(model, block); lo, hi = lo.min(0), hi.max(0); slo, shi = _boxes(model, standing)
    grip, slide = set(), {}  # pairs that let go with a rub: anything but stud in stud hole; and the axes of pins and axles
    for a in block:
        for b in model.adj[a]:
            for x, y in model.kinds.get((min(a, b), max(a, b)), []) or [("interlock", None)]:
                names = {"interlock"} if isinstance(x, str) else {x.type.name, y.type.name}
                if not names <= STUDLIKE: grip.add((a, b))
                if names & {"pin", "axle"}: slide.setdefault((a, b), []).append([float(getattr(x.axis, k)) for k in "xyz"])
    was = {(a, b) for i, j in model.real + model.inter + model.drawn for a, b in ((i, j), (j, i))}  # they overlap as built: not the way's fault
    body, own = _mesh(model, block)

    def far(d, p0):
        """How far along d until the block is clear of everything that stands."""
        l, h = lo + p0, hi + p0
        return max(min(((shi.max(0)[k] - l[k]) if d[k] > 0 else (h[k] - slo.min(0)[k])) / abs(d[k]) for k in range(3) if abs(d[k]) > 1e-6), 0) + STEP

    def go(d):
        """{(block part, standing part): [first lift, last lift]} along d."""
        d = np.array(d, float); seen = {}; f = far(d, 0); a, b = np.minimum(lo, lo + d * f), np.maximum(hi, hi + d * f)
        near = [s for s, p, q in zip(standing, slo, shi) if (p < b).all() and (q > a).all()]
        if not near: return seen
        rest, its = _mesh(model, near)
        for t in np.arange(STEP / 2, f, STEP):
            body.setTransform(fcl.Transform(np.eye(3), d * t)); r = fcl.CollisionResult()
            if not fcl.collide(body, rest, fcl.CollisionRequest(num_max_contacts=4000, enable_contact=True), r): continue
            for p in {(int(own[c.b1]), int(its[c.b2])) for c in r.contacts}:
                if t <= SNAP and (p in grip or p in was) or t <= DEEP and any(abs(np.dot(d, v)) > .999 for v in slide.get(p, ())): continue
                seen.setdefault(p, [float(t), float(t)])[1] = float(t)
        return seen

    out, W = [], ways(model, block)
    for name, d in W.items():
        seen = go(d); out.append({"way": name, "free": not seen, "hits": sorted((round(v[0], 2), round(v[1], 2)) + p for p, v in seen.items())})
        if first and not seen: return out
    if bend and not any(r["free"] for r in out):
        rest = _mesh(model, standing)[0]; ask = fcl.CollisionRequest(num_max_contacts=1, enable_contact=False)
        def clear(p0, d): return not any(body.setTransform(fcl.Transform(np.eye(3), p0 + d * t)) or fcl.collide(body, rest, ask, fcl.CollisionResult()) for t in np.arange(0, far(d, p0), STEP))
        for r in sorted(out, key=lambda r: -r["hits"][0][0]):  # the way that goes furthest first
            e = np.array(W[r["way"]], float)
            for t in np.arange(STEP / 2, r["hits"][0][0] - STEP / 2, STEP)[::-1]:  # every place reached, the furthest first: what catches changes on the way, as studs leave a hollow underside
                for name, d in W.items():
                    if abs(np.dot(d, e)) < .9 and clear(e * t, np.array(d, float)):
                        return out + [{"way": "%s %.1f stud%s, then %s" % (r["way"], t, "" if t < 1.05 else "s", name), "free": True, "hits": []}]
    return out


FROM = {"up": "from above", "down": "from below", "left": "from the left", "right": "from the right", "front": "from the front", "back": "from the back"}
BACK = {"up": "down", "down": "up", "left": "right", "right": "left", "front": "back", "back": "front"}


def inward(way):
    """A way out, as ways() or way_in() names it, turned round: how the block goes in. "up 1.0 stud, then left": "from the left, then down 1.0 stud"."""
    if ", then " not in way: return FROM.get(way, "the opposite way")
    first, last = way.split(", then "); name, n, unit = first.rsplit(" ", 2)
    return "%s, then %s %s" % (FROM.get(last, "against " + last), BACK[name] if name in BACK else "against " + name, n + " " + unit)


def text(model, rows, limit=4):
    """The result in words: the way out, and the way in that follows from it."""
    free = [r["way"] for r in rows if r["free"]]
    if free: return "free: " + "; ".join("comes out %s, so it goes in %s" % (w, inward(w)) for w in free)
    out = ["BLOCKED for a straight way and for one bend (two bends or a tilt are not looked for):"]
    for r in sorted(rows, key=lambda r: (r["way"] != "up", len({h[3] for h in r["hits"]})))[:limit]:  # up, then the least blocked
        meet = {}
        for h in r["hits"]: meet.setdefault(h[3], h)
        out.append("  %s: %d part%s in the way: %s" % (r["way"], len(meet), "s" * (len(meet) > 1), "; ".join("%s, met by %s after %.1f stud%s" % (
            model.label(h[3]), model.P[h[2]].content.ldraw_id, h[0], " (%.1f plates)" % (h[0] * 2.5) if r["way"] in ("up", "down") else "") for h in list(meet.values())[:limit])))
    return "\n".join(out)
