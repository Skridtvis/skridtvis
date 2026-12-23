"""interlock.py: overlaps that are in fact a joint.

The SDK's collision test works on part meshes. Where a clip grips a bar or a pin sits in a hole, the two meshes can
touch by a fraction of a millimetre although the joint is a real one, and the SDK's connector data may not see the
joint at all (a handle split into grip segments with gaps between them; a pin connector 0.05 stud off the hole's
centre). The kit then reads a good joint as a collision and as two loose groups.

An overlap counts as an INTERLOCK, and so as a joint and not as a collision, when both hold:
  1. one part has a clip (or pin, or axle) and the other a bar (or hole) on the same line, the clip's centre within
     the bar's reach (all bar segments of the part on that line taken together);
  2. the meshes overlap by no more than MAX_DEPTH_LDU (measured); for a bent part held in holes, outside those holes (bent_depth(); inside, 4. and in_wall());
  3. a bar in a holder, or an axle in an axle hole or pin hole, does not go more than MAX_PAST_STUD into the holder's closed end. The measured depth does not tell:
     it is taken across the bar (11090: 1.7 LDU at most, however far the bar is pushed in; 98100, whose axle hole is closed under the stud: 1.7);
  4. for a bent part: an axle in an axle hole has its cross aligned with the hole's, within 6 degrees (turned(): the two sections by rays). The measured
     depth does not tell either: a 3705 in a 32064 turned 45 degrees reads 1.1 LDU. Straight pairs keep the older reading (see turned()).
A HINGE is the third kind: the round pin of one half turns in the round hole of the other (3830 in 3831), and both are drawn as
polygons, so their edges rub between the angles at which they fall together. It counts when the two halves are mated at one pivot, every
contact lies within HINGE_REACH_LDU of the pivot's axis, and the overlap is at most HINGE_DEPTH_LDU. Where the bodies of the halves hit
each other (past the end of the range) the contacts lie further out: a collision. Not for click hinges: between
two clicks their teeth really stand on each other.
A joint of a MINIFIGURE (hip, shoulder, wrist; figure_joints.py) is the fourth kind: the same test round its axis, up to FIGURE_DEPTH_LDU.
HEADGEAR on a head is the fifth: hair and hats are soft shells, and many files draw them a little smaller inside than the head is outside (3901, the
commonest hair, touches in all 109 places where recorded sets have it, always at the exact place). It counts when the stud of the head is in the stud hole of the
hair, hat, hood or helmet (a bandana that goes round the neck: when both stand on one neck), and nothing of it reaches into the head's CORE: the head made smaller round its own middle, about 2 LDU under the skin. Measured:
of 548 such parts on their heads 78 touch; 75 stay outside the core, 3 do not and are still collisions (2528ap3d, 93248, 93248pq0). Set 3 LDU too low, all 75 are collisions.
One more overlap is let pass, and it is no joint of its own: a KNOWN FAULT OF THE DRAWING, for the parts named in DRAWN and no others. In 30562
(46361, and its prints) the thin wall under the foot is drawn 5.23 to 5.28 LDU from the middle of the studs it stands on, whose radius is 6. It passes
where a stud of the other part sits in the foot of the named part, every contact lies low around such a stud, and the overlap is at most
DRAWN_DEPTH_LDU. Any other overlap of these parts counts. `check()` counts these places under "let_pass", the named checks as K-DRAWN.
Last, the list of KNOWN JOINTS (../known_joints), which the building tools' check reads too: places where the connector data or the drawings are known to be wrong
(a tyre on its rim, gears that mesh, a stud under a wedge), each with its own reach and depth. It is asked only when nothing above explains the overlap, and never for a
bent part. Such an overlap is let pass and named by K-KNOWN; whether the two hold each other is said by known_joints.holding(), not by the overlap. A place of
confirmed.py is let pass in a whole model only: it needs the parts round it.
Nothing else is excused. Every interlock is counted and reported by `check()` and the named checks.
"""
from __future__ import annotations
import math, re
import known_joints
from known_joints.known import NEAR as STICK_OFF_LDU, STICK_FLAT

MAX_DEPTH_LDU = 2.1  # 0.84 mm. Measured: a 61252 clip in line with a 2540 handle, half a stud off the handle's middle,
# overlaps the handle's end fillet by 2.0 LDU in the LDraw meshes; real parts may strain
# there. Deeper overlaps stay collisions.
MAX_PAST_STUD = 0.5  # recorded models that read well hold bars 0.1 to 0.33 stud past the floor of their holder (11090, 15573, 22885,
# 23443, 24855): too deep by that much, but the joint is there a little further out. Those still pass. Pushed right through 11090: 0.74 and more.
PAIRS = {("clip", "bar"), ("pin", "pin_hole"), ("axle", "axle_hole"), ("axle", "pin_hole")}
HOLDERS = {"bar": ("clip",), "axle": ("axle_hole", "pin_hole")}  # an axle in a pin hole too (3706 through the pin hole of 58176 runs on into its dome)
HINGE_REACH_LDU = 10.0  # measured on 3831 with 3830: the rub within 9.9, the bodies from 39 on
HINGE_DEPTH_LDU = 1.5  # measured: 1.33 at most
# STICK_OFF_LDU, STICK_FLAT (known_joints/known.py): the control stick 4593 in its base 4592, zero point on zero point as the recorded sets have it: from 75 degrees its shaft dips into the
# drawn rim. The one hinge fixes the pose but for the angle, so the angle decides, not the depth, which jumps from half degree to half degree (1.5 to 2.5 LDU before flat, 6 past
# it). Down to flat it is a joint (cosine of the lean, half a degree to spare for a file's rounding); past flat it stays a collision
FIGURE_DEPTH_LDU = 2.0  # measured on 589 such overlaps in recorded sets, contacts within 9.1 of the axis: the old hips on the old legs 1.3, arms 1.9, hands 0.7 at most
CORE = 0.85  # of the head's size
HEAD = re.compile(r"(Minifig|Figure Friends) (Male |Female |Boy |Girl )?Head\b")
WORN = re.compile(r"(Minifig|Figure \w+) (?!(\w+ )?Head\b).*\b(Hair|Hat|Cap|Helmet|Hood|Headdress|Shroud|Crown|Mask|Bandana|Wrap)\b")
DRAWN = re.compile(r"(30562|46361)([dp]\w+)?$")  # the quarter round panel 4x4x6 and its prints: its LDraw file says itself that the underside needs work
DRAWN_DEPTH_LDU = 0.8  # measured on 111 of them in 11 recorded models: 0.71 at most
DRAWN_REACH_LDU = 12.0  # sideways from the middle of the stud; measured: 11.1 at most
BENT_ALONG_LDU = 12.0  # a bent part: how far along it from the joint an overlap may lie (a clip is under 0.5 stud wide)
BENT_REACH = 0.5  # studs: every place of overlap of a bent part and a holder lies this near the gripping clip, pin or axle, or it is a collision. Not for other parts: in
# recorded sets 9,819 clip, pin and axle interlocks, of which 344 reach further (a pin's overlap runs along its beam), so the whole pair stays the measure there
BENT_OFF = 0.25 / 20  # studs: a clip on a bent part grips it only as exactly as r.bend makes it hold (bending.meet: under 0.25 LDU off and 0.6 degrees turned)
BENT_COS = math.cos(math.radians(0.6))
BENT_TURN = 20.0  # degrees a bent part may turn over that stretch, on each side of a grip on its own, where an overlap is excused (radius 1.72 studs and wider). Each side,
# not both summed: within 0.6 stud of the grip a part bent 20 degrees leaves the clip's line by 0.1 stud (2.1 LDU), the overlap MAX_DEPTH_LDU lets pass anyway; summed
# would ask radius 3.44 and half of that
_cache: dict = {}
_meshes: dict = {}
_cores: dict = {}


def _vec(c):
    p = c.position.to_stud_units()
    a = c.axis
    return (float(p.x), float(p.y), float(p.z)), (float(a.x), float(a.y), float(a.z)), float(getattr(c, "length", 0) or 0)


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _coaxial(inner, outer_list, join=True):
    """inner: (pos, axis, len) of the clip / pin / axle. outer_list: the bars / holes of the other part.
    True when the inner connector lies on the line of one group of collinear outer connectors, within its reach. join=False: within one of them only
    (a bent hose: two bars in line at its ends do not make its middle a bar), and as exactly as r.bend holds a clip: under 0.25 LDU off and 0.6 degrees
    turned; a clip further off it says "just misses", so it is no grip here either."""
    p, a, _ = inner
    if not join:
        for q, b, l in outer_list:
            d = tuple(pi - qi for pi, qi in zip(p, q)); along = _dot(d, b); perp = math.sqrt(max(0.0, _dot(d, d) - along * along))
            if abs(_dot(a, b)) >= BENT_COS and perp < BENT_OFF and abs(along) <= l + 0.06: return True
        return False
    for q, b, _ in outer_list:
        if abs(_dot(a, b)) < 0.996:
            continue
        d = tuple(pi - qi for pi, qi in zip(p, q))
        along = _dot(d, b)
        perp = math.sqrt(max(0.0, _dot(d, d) - along * along))
        if perp > 0.08:
            continue
        # reach: every outer connector on the same line, as one segment
        lo = hi = None
        for q2, b2, l2 in outer_list:
            if abs(_dot(b2, b)) < 0.996:
                continue
            d2 = tuple(x - y for x, y in zip(q2, q))
            t = _dot(d2, b)
            if math.sqrt(max(0.0, _dot(d2, d2) - t * t)) > 0.08:
                continue
            lo = t - l2 if lo is None else min(lo, t - l2)
            hi = t + l2 if hi is None else max(hi, t + l2)
        if lo is not None and lo - 0.06 <= along <= hi + 0.06:
            return True
    return False


def joints(pa, pb):
    """[(pos, axis, len)]: the clips, pins and axles of either part that lie on a bar or hole of the other (see coaxial), in studs."""
    ca = [(c.type.name, _vec(c)) for c in pa.connectors]
    cb = [(c.type.name, _vec(c)) for c in pb.connectors]
    bent = lambda p: "-bent-" in p.content.ldraw_id
    out = []
    for inner_t, outer_t in PAIRS:
        for x, y, j in ((ca, cb, not bent(pb)), (cb, ca, not bent(pa))):
            outer = [v for t, v in y if t == outer_t]
            if not outer:
                continue
            for t, v in x:
                if t == inner_t and _coaxial(v, outer, j):
                    out.append(v)
    return out


def coaxial(pa, pb):
    """Whether placed parts pa and pb hold a clip-on-bar, pin-in-hole or axle-in-hole on one line (either way round)."""
    return bool(joints(pa, pb))


def contacts(pa, pb, most=4096):
    """The places where the meshes of two placed parts overlap, in studs (x, y, z up), as fcl gives them (one per pair of triangles); None if not measurable.
    fcl gives some places where the two cannot meet (206 of 568 for a soft axle in a 32064, one 1.2 stud from the hole): a place outside the box where
    both meshes are, or further than MAX_DEPTH_LDU from either mesh, is left out. fcl puts a true place on one of the two surfaces, off its true spot by up to the
    overlap (0.1 to 1.7 LDU outside the box), so the box is taken MAX_DEPTH_LDU wider all round. When fcl gives places and none is kept, the overlap is not
    measured: None, never an empty list that would read as "nothing far"."""
    try:
        import fcl, numpy as np
        from bricklayer.geometry.collision import relative_pose, pose_resting
        A, B = pa.collision_body, pb.collision_body
        pose_resting(B.collider, relative_pose(A, B)); res = fcl.CollisionResult()
        fcl.collide(A.collider.static, B.collider.resting, fcl.CollisionRequest(num_max_contacts=most, enable_contact=True), res)
        m = MAX_DEPTH_LDU / 20; SA, SB = _solid(pa).reshape(-1, 3), _solid(pb).reshape(-1, 3); lo = np.maximum(SA.min(0), SB.min(0)) - m; hi = np.minimum(SA.max(0), SB.max(0)) + m; out = []
        for c in res.contacts:
            v = np.asarray(A.rotation) @ np.asarray(c.pos, float) + np.asarray(A.translation, float)  # A's frame to the mesh world (LDraw's axes, LDU)
            q = np.array([float(v[0]), float(v[2]), -float(v[1])]) / 20
            if (q < lo).any() or (q > hi).any(): continue
            s = fcl.CollisionObject(fcl.Sphere(1e-3), fcl.Transform(np.asarray(c.pos, float)))
            if max(fcl.distance(o, s, fcl.DistanceRequest(), fcl.DistanceResult()) for o in (A.collider.static, B.collider.resting)) > MAX_DEPTH_LDU: continue
            out.append(tuple(float(x) for x in q))
        return out if out or not res.contacts else None
    except Exception:
        return None


def _along(p, q):
    """For a placed bent part p: how far along it (LDU) the point q (studs) lies, by the nearest point of its curve."""
    import numpy as np, bricklayer as bl, bent
    from bricklayer.ldraw import partdata
    from bricklayer.ldraw.conversion import LDrawVec
    c = bent.INFO[p.content.ldraw_id]["curve"]; v = LDrawVec.from_position(partdata.record(p.content.ldraw_id).ldraw_pose(p.pose).inverse.apply(bl.Position(q[0], q[1], q[2] / 1.2)))
    return float(c.s[np.linalg.norm(c.x - np.array([float(v.x), float(v.y), float(v.z)]), axis=1).argmin()])


def straight_at(c, s):
    """Whether the curve c of a bent part runs straight enough through a grip at s (LDU along it) to excuse an overlap there: it turns BENT_TURN degrees or less
    within BENT_ALONG_LDU on each side, each side on its own."""
    return max(c.turned(max(s - BENT_ALONG_LDU, 0), s), c.turned(s, min(s + BENT_ALONG_LDU, c.L))) <= BENT_TURN


def _hole_of(other, p, a):
    """(middle, axis, half length in studs, type) of the longest pin hole or axle hole of `other` that the joint (p, a) sits in; None when none (a clip)."""
    best = None
    for c in other.connectors:
        if c.type.name not in ("pin_hole", "axle_hole"): continue
        q, b, l = _vec(c); d = tuple(x - y for x, y in zip(p, q)); t = _dot(d, b)
        if abs(_dot(a, b)) >= 0.996 and math.sqrt(max(0.0, _dot(d, d) - t * t)) <= 0.08 and abs(t) <= l + 0.06 and (best is None or l > best[2]): best = (q, b, l, c.type.name)
    return best


def _holder_half(other, js):
    """For each joint (pos, axis, half) on a bent part: half the length, in studs, of the pin hole or axle hole of the other part it sits in (0 when none; clips are
    left as they were). A hole 1 stud deep (32064, 3700) grips the bent part over all its depth and is overlapped up to its mouths, 10 LDU each side of its middle; a place
    there, on the inside of the bend and off by the overlap, maps up to 13 LDU along the bent part (a 32064 at the crown of a soft axle, radius 1.72 to 3.5).
    So away() takes such a place within the hole's whole length along the part (at least BENT_ALONG_LDU) from the hole's middle, and measures from the hole's ends, not
    from the joint (a 4265c slid 5 LDU along a soft axle has its far mouth 10 LDU from the joint)."""
    return [h[2] if h else 0.0 for h in (_hole_of(other, p, a) for p, a, _ in js)]


SECTION_RAYS = 180  # rays round a hole's axis (2 degrees apart) to measure its section and the section of what sits in it
CROSS_SPARE_LDU = 0.25  # an axle's section may reach this far past the section of its axle hole, for the drawing


def _rays(T, o, D):
    """From the point o (studs) along each unit direction of D (k, 3): the distance in studs to the nearest triangle of T (n, 3, 3) ahead; inf where none."""
    import numpy as np
    e1 = T[:, 1] - T[:, 0]; e2 = T[:, 2] - T[:, 0]; s = o - T[:, 0]; k = np.cross(s, e1); out = np.full(len(D), math.inf)
    for i, d in enumerate(D):
        n = np.cross(d, e2); det = (e1 * n).sum(1); ok = abs(det) > 1e-12; det = np.where(ok, det, 1.0)
        u = (s * n).sum(1) / det; v = (k @ d) / det; t = (e2 * k).sum(1) / det
        h = ok & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t > 1e-9)
        if h.any(): out[i] = float(t[h].min())
    return out


def _near(T, o, b, r, lo, hi):
    """The triangles of T with a corner within r studs of the line through o along b that reach between lo and hi along it (studs)."""
    import numpy as np
    V = T - o; t = V @ b; d = np.linalg.norm(V - t[..., None] * b, axis=2)
    return T[(d <= r).any(1) & (t.max(1) >= lo) & (t.min(1) <= hi)]


def _around(b, n=SECTION_RAYS):
    """n unit directions across the axis b, evenly round it, from one fixed start: two sections measured with them compare direction by direction."""
    import numpy as np
    b = np.asarray(b, float); x = np.cross(b, (0.0, 0.0, 1.0))
    if np.linalg.norm(x) < 1e-6: x = np.cross(b, (1.0, 0.0, 0.0))
    x /= np.linalg.norm(x); y = np.cross(b, x); a = np.arange(n) * 2 * math.pi / n
    return np.cos(a)[:, None] * x + np.sin(a)[:, None] * y


def _to_world(p, V):
    """Points V (n, 3) in a placed part's own LDraw frame (LDU) in the world, uniform studs (as _solid)."""
    import numpy as np
    from bricklayer.ldraw import partdata
    from bricklayer.ldraw.conversion import LDrawVec
    rec = partdata.record(p.content.ldraw_id)
    at = lambda *v: np.array([float(getattr(rec.ldraw_to_element_pose.apply(LDrawVec(*v).to_position()).to_stud_units(), k)) for k in "xyz"])
    o = at(0, 0, 0); M = np.array([at(1, 0, 0) - o, at(0, 1, 0) - o, at(0, 0, 1) - o]); t = p.pose.translation.to_stud_units()
    R = np.array([[float(v) for v in row] for row in p.pose.rotation.entries])
    return (o + np.asarray(V, float) @ M) @ R.T + np.array([float(t.x), float(t.y), float(t.z)])


BENT_HOLE_OFF_LDU = 0.08 * 20 + BENT_OFF * 20  # 1.85: 0.08 stud, as far as joints() lets a pin or axle stand off a hole's axis, and 0.25 LDU, as far as a grip r.bend
# makes may be off. A bent part in a straight hole is held only where its bend's sagitta over the hole stays within this drawing allowance, plus the room the two
# shapes leave between the part and the wall (in_wall). It is no play of a real hole: axle and hole are both drawn at radius 6 (LDraw's axle.dat and
# axl5hol8.dat), a real part has about 0.1 LDU; it is the kit's own off-axis allowance, so a soft axle that straightens in a real hole is not refused.
# Left so on purpose: a hole further along counts as a second joint only where the part passes within 0.08 stud = 1.6 LDU of its axis (joints(), as for
# every pin and axle), not 1.85: the 0.25 LDU of a grip belongs to the wall's allowance only. Aligning them would move every joint of the kit, not only bent
# ones; saying so is the smaller act. Seen in s8: a 32524 on a U-bent axle overlaps its far pin hole 1.13 LDU, a collision at radius 2.958, a joint from 2.960.


def in_wall(bp, other, hole, s0):
    """How far, in LDU, the bent part bp reaches past the wall of `other`'s straight hole (middle, axis, half, type) where its bend carries it off the hole's axis.
    In sections across the hole, 1 LDU apart and at its two ends, where the centre line stands 0.5 LDU or more off the axis: the part's section by rays from
    its centre line, set where the bend puts it, against the hole's section by the same rays from the hole's axis; the deepest it reaches past, all round (the arm
    off the line too, not only the arm the bend pushes on). So the bend's sagitta over the hole, the centre line's offset, may be as large as the room the two
    shapes leave that way plus BENT_HOLE_OFF_LDU, the drawing allowance. s0: the joint, LDU along bp. Measured, a soft axle at the crown: in a 32064 (1 stud deep) 1.5 at
    radius 1.72, 0.9 at 2.5; in a 3700 0.4 at 1.72; in a 59443 (2 studs deep) 2.7 at radius 4 (its centre line 2.4 to 2.5 LDU off the axis at the mouths), 3.0 at
    3.5, 7.3 at 1.72; a 32064 slid 5 LDU off the knot 2.0 at radius 3, 1.8 at 3.5."""
    import numpy as np, bent
    c = bent.INFO[bp.content.ldraw_id]["curve"]; q, b, l = np.array(hole[0]), np.array(hole[1]), hole[2]; L = 20 * l
    s = np.arange(max(s0 - 2 * L - 20, 0.0), min(s0 + 2 * L + 20, c.L), 0.25); X = _to_world(bp, c.at(s)[0]); t = (X - q) @ b
    o = np.linalg.norm(X - q - t[:, None] * b, axis=1); use = np.where((abs(t) <= l) & (o * 20 >= 0.5) & (o <= 1.0))[0]
    if not len(use): return 0.0
    pick = sorted(set(use[::4].tolist()) | {int(use[np.argmin(t[use])]), int(use[np.argmax(t[use])])})
    TH = _near(_solid(other), q, b, 1.0, -l - 0.5, l + 0.5); TB = _near(_solid(bp), q, b, 1.5, -l - 0.5, l + 0.5); D = _around(b); worst = 0.0
    for i in pick:  # the part's surface, ray by ray from its centre line; then the hole's wall on the ray from the hole's axis through each such point
        m = q + b * t[i]; own = _rays(_near(TB, m, b, 1.5, -0.05, 0.05), X[i], D); ok = own < math.inf
        v = X[i] + own[ok, None] * D[ok] - m; v -= np.outer(v @ b, b); r = np.linalg.norm(v, axis=1); f = _rays(_near(TH, m, b, 1.0, -0.05, 0.05), m, v / r[:, None])
        if (f < math.inf).any(): worst = max(worst, float((r - f)[f < math.inf].max()) * 20)
    return worst


def cross_past(pa, pb):
    """How far, in LDU, an axle of one part reaches past the section of an axle hole of the other it lies in; None when no axle lies in an axle hole of
    the other. Measured by rays round the hole's axis, 2 degrees apart: from the hole's axis to its wall and from the axle's axis to its surface, in four sections
    across the stretch where the two lie together (0.15, 0.38, 0.62, 0.85 of it); per section the largest reach past, and the least of the sections, so a ring drawn
    in one place (59443 has one at its middle) does not count, a turned cross (turned all along) does. The largest over the pairs of axle and hole."""
    import numpy as np
    out = None
    for X, Y in ((pa, pb), (pb, pa)):
        hs = [_vec(c) for c in Y.connectors if c.type.name == "axle_hole"]; xs = [_vec(c) for c in X.connectors if c.type.name == "axle"]
        if not hs or not xs: continue
        TX = TY = None
        for p, a, la in xs:
            for q, b, l in hs:
                d = tuple(x - y for x, y in zip(p, q)); t = _dot(d, b)
                if abs(_dot(a, b)) < 0.996 or math.sqrt(max(0.0, _dot(d, d) - t * t)) > 0.08: continue
                lo, hi = max(-l, t - la), min(l, t + la)
                if hi - lo < 0.05: continue
                if TX is None: TX, TY = _solid(X), _solid(Y)
                q_, b_, p_, a_ = (np.array(v, float) for v in (q, b, p, a)); D = _around(b_); least = None
                for f in (0.15, 0.38, 0.62, 0.85):
                    m = q_ + b_ * (lo + (hi - lo) * f); cx = p_ + a_ * float((m - p_) @ a_)
                    free = _rays(_near(TY, m, b_, 1.0, -0.1, 0.1), m, D); own = _rays(_near(TX, cx, b_, 1.0, -0.1, 0.1), cx, D); ok = (own < math.inf) & (free < math.inf)
                    if ok.any(): w = float((own - free)[ok].max()) * 20; least = w if least is None else min(least, w)
                if least is not None: out = least if out is None else max(out, least)
    return out


def turned(pa, pb):
    """Whether an axle of one part sits in an axle hole of the other with its cross turned more than 6 degrees: it reaches more than CROSS_SPARE_LDU past
    the hole's section (cross_past). Measured, a 3705 in the axle hole of 32064, 3713, 6536, 32039, 3648, 59443, 32184, 56145, 3482 or 4265c: aligned 0.5 LDU to
    spare, turned 5 degrees 0.1, 6 degrees 0.13 past, 7 degrees 0.34 past, 45 degrees 1.9 past (which depth() reads as 1.1). So the drawn spare is 6 degrees: a spare of the drawing (cross and hole both drawn), no play of a real hole.
    explained() asks it only for a bent part. Straight pairs are left as they were: recorded sets draw 27 axles turned 7 to 45 degrees in their holes (gears turned
    for their teeth, liftarms on axle pins at 14.5 or 36.9 degrees) in 18 sets that read as joints; the rule would make them collisions."""
    w = cross_past(pa, pb)
    return w is not None and w > CROSS_SPARE_LDU


def away(pa, pb):
    """How far the overlap of pa and pb reaches from the joint they make, in studs: for each place of overlap the distance to the nearest clip, pin or axle that is on a
    bar or hole of the other part (beyond its own length, along its line); the largest of these. None if not measurable, and None when no place of overlap is
    measured: the caller asks because the two overlap, so an empty list is never read as "nothing far"."""
    import numpy as np
    js, cs = joints(pa, pb), contacts(pa, pb)
    if not js or not cs: return None
    bp = next((p for p in (pa, pb) if "-bent-" in p.content.ldraw_id), None)  # a bent part: the overlap must also lie at the joint's place ALONG it, not where it comes round again
    sj = [_along(bp, p) for p, _, _ in js] if bp is not None else None
    if bp is not None:  # a grip on a bent part is a grip where it runs straight through the clip; where it bends there, its overlap with the holder is no grip
        import bent
        c = bent.INFO[bp.content.ldraw_id]["curve"]; other = pb if bp is pa else pa; hole = [_hole_of(other, p, a) for p, a, _ in js]
        keep = [k for k, s in enumerate(sj) if straight_at(c, s) and (hole[k] is None or in_wall(bp, other, hole[k], s) <= BENT_HOLE_OFF_LDU)]  # the bend's sagitta within the drawing allowance
        js, sj, hole = [js[k] for k in keep], [sj[k] for k in keep], [hole[k] for k in keep]
        sh = [s if h is None else _along(bp, h[0]) for s, h in zip(sj, hole)]; reach = [BENT_ALONG_LDU if h is None else max(BENT_ALONG_LDU, 40 * h[2]) for h in hole]
    out = 0.0
    for q in cs:
        best = math.inf; sq = _along(bp, q) if bp is not None else None
        for k, (p, a, half) in enumerate(js):
            if bp is not None and abs(sq - sh[k]) > reach[k]: continue
            if bp is not None and hole[k] is not None: p, a, half = hole[k][:3]  # in a hole: from the hole's middle and ends, not from the joint
            d = np.array(q) - np.array(p); a = np.array(a); t = float(d @ a); r = float(np.linalg.norm(d - a * t)); e = max(abs(t) - half, 0.0)
            best = min(best, math.hypot(r, e))
        out = max(out, best)
    return out


def _solid(p):
    """The triangles of a placed part's mesh in the world, uniform studs, as an array (n, 3, 3)."""
    import numpy as np
    from bricklayer.ldraw import partdata
    from bricklayer.ldraw.conversion import LDrawVec
    pid = p.content.ldraw_id
    if pid not in _meshes:
        rec = partdata.record(pid)
        at = lambda *v: np.array([float(getattr(rec.ldraw_to_element_pose.apply(LDrawVec(*v).to_position()).to_stud_units(), k)) for k in "xyz"])
        o = at(0, 0, 0); m = rec.collision_mesh
        _meshes[pid] = (o + m.vertices @ np.array([at(1, 0, 0) - o, at(0, 1, 0) - o, at(0, 0, 1) - o]))[m.faces]
    t = p.pose.translation.to_stud_units()
    R = np.array([[float(v) for v in row] for row in p.pose.rotation.entries])
    return _meshes[pid] @ R.T + np.array([float(t.x), float(t.y), float(t.z)])


def through(pa, pb):
    """Whether a bar (or axle) of one part, held by a clip or tube (or axle hole or pin hole) of the other, has material of its holder on its middle line more than
    MAX_PAST_STUD behind the bar's end. A real grip leaves that line free."""
    import numpy as np
    for holder, other in ((pa, pb), (pb, pa)):
        held = [_vec(b) for b in other.connectors if b.type.name in HOLDERS
                and any(c.type.name in HOLDERS[b.type.name] and _coaxial(_vec(c), [_vec(b)]) for c in holder.connectors)]
        if not held:
            continue
        T = _solid(holder); e1 = T[:, 1] - T[:, 0]; e2 = T[:, 2] - T[:, 0]
        for q, d, half in held:
            q, d = np.array(q), np.array(d); n = np.cross(d, e2); det = (e1 * n).sum(1); ok = abs(det) > 1e-9; det = np.where(ok, det, 1.0)
            s = q - T[:, 0]; u = (s * n).sum(1) / det; k = np.cross(s, e1); v = (k @ d) / det; t = (e2 * k).sum(1) / det
            if (ok & (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6) & (abs(t) < half - MAX_PAST_STUD)).any():
                return True
    return False


BORE_LDU = 10.0  # from a hole's axis: its bore (radius 6, the pin hole's mouth 8) and the wall round it
RIM_LDU = 3.0  # past a hole's ends: its rim, where fcl puts a place off its true spot by up to the overlap (a 32064's mouth: 2.7 out, 2.9 deep)


def _in_hole(q, hole):
    """Whether the point q (studs) lies in the bore of `hole` (middle, axis, half, type) or at its rim."""
    d = tuple(x - y for x, y in zip(q, hole[0])); t = _dot(d, hole[1]); r = math.sqrt(max(0.0, _dot(d, d) - t * t))
    return abs(t) * 20 <= hole[2] * 20 + RIM_LDU and r * 20 <= BORE_LDU


def bent_depth(pa, pb):
    """depth() for a pair with a bent part whose every joint sits in a pin hole or axle hole of the other part: the deepest overlap OUTSIDE those holes (their
    bore, wall and rim), from up to 4096 places, those where the two cannot meet left out as in contacts(); 0 when none. Inside a hole fcl's depth does not measure the shapes: of 64 places it keeps a different few each pose
    (a 32064 with a soft axle at radius 3.5: 1.5 LDU turned 0 degrees, 2.9 turned 4 and 5, 1.4 turned 5.5; with 4096 places 2.9 every time, at the mouth); a 59443
    reads 3.3 at its middle ring. There the shapes are measured by rays instead: in_wall() against the wall, cross_past() for the cross. None when a
    joint is on a clip, or not measurable: then depth() as before."""
    bp = next((p for p in (pa, pb) if "-bent-" in p.content.ldraw_id), None)
    if bp is None: return None
    other = pb if bp is pa else pa; hs = [_hole_of(other, p, a) for p, a, _ in joints(pa, pb)]
    if not hs or None in hs: return None
    try:
        import fcl, numpy as np
        from bricklayer.geometry.collision import relative_pose, pose_resting
        A, B = pa.collision_body, pb.collision_body
        pose_resting(B.collider, relative_pose(A, B)); res = fcl.CollisionResult()
        fcl.collide(A.collider.static, B.collider.resting, fcl.CollisionRequest(num_max_contacts=4096, enable_contact=True), res)
        m = MAX_DEPTH_LDU / 20; SA, SB = _solid(pa).reshape(-1, 3), _solid(pb).reshape(-1, 3); lo = np.maximum(SA.min(0), SB.min(0)) - m; hi = np.minimum(SA.max(0), SB.max(0)) + m
        out = 0.0
        for c in res.contacts:
            v = np.asarray(A.rotation) @ np.asarray(c.pos, float) + np.asarray(A.translation, float)  # A's frame to the mesh world (LDraw's axes, LDU), as contacts()
            q = (float(v[0]) / 20, float(v[2]) / 20, -float(v[1]) / 20)
            if any(_in_hole(q, h) for h in hs) or float(c.penetration_depth) <= out: continue
            if (np.array(q) < lo).any() or (np.array(q) > hi).any(): continue  # a place where the two cannot meet, as contacts() leaves out
            s = fcl.CollisionObject(fcl.Sphere(1e-3), fcl.Transform(np.asarray(c.pos, float)))
            if max(fcl.distance(o, s, fcl.DistanceRequest(), fcl.DistanceResult()) for o in (A.collider.static, B.collider.resting)) > MAX_DEPTH_LDU: continue
            out = float(c.penetration_depth)
        return out
    except Exception:
        return None


def depth(pa, pb):
    """Deepest mesh overlap between two placed parts, in LDU (0 when they do not overlap, None if not measurable)."""
    try:
        import fcl
        from bricklayer.geometry.collision import relative_pose, pose_resting
        A, B = pa.collision_body, pb.collision_body
        pose_resting(B.collider, relative_pose(A, B))
        res = fcl.CollisionResult()
        fcl.collide(A.collider.static, B.collider.resting, fcl.CollisionRequest(num_max_contacts=64, enable_contact=True), res)
        return max((float(c.penetration_depth) for c in res.contacts), default=0.0)
    except Exception:
        return None


def hinge_of(pa, pb):
    """(connector of pa, connector of pb): the hinge the two placed parts make, both halves at one pivot on one axis. Else None.
    Only parts the catalogue calls a hinge: not a door in its frame, not a figure's arm."""
    from bricklayer.geometry.connections import connectors_mate
    if not all("Hinge" in p.content.spec.name for p in (pa, pb)):
        return None
    for x in pa.connectors:
        if x.type.name.startswith("hinge_"):
            for y in pb.connectors:
                if y.type.name.startswith("hinge_") and connectors_mate(x, y):
                    return x, y
    return None


CLICK = 22.5  # degrees from click to click. Measured: of all 95 parts with these fingers, every one is free only around the multiples of it, from its own grid

CLICK_FREE = 4.5  # degrees: so far beside a click the teeth, as drawn, do not touch yet


def clicks(conn):
    """Whether this hinge connector has teeth: all of one family in the data, whether the part's name says "Locking" or "Click Hinge"."""
    return conn.type.name.startswith("hinge_2_")


def click_off(pa, x, pb):
    """Degrees by which part pb on the click hinge x of part pa stands off the nearest click, -11.25 to 11.25. Both parts' own axes lie on clicks."""
    u = [float(getattr(x.axis, k)) for k in "xyz"]; out = []
    for p in (pa, pb):
        cols = list(zip(*[[float(v) for v in row] for row in p.pose.rotation.entries]))
        out.append(min(cols, key=lambda v: abs(_dot(v, u))))  # one of the part's own axes across the hinge
    a, b = out; n = (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
    d = math.degrees(math.atan2(_dot(n, u), _dot(a, b)))
    return (d + CLICK / 2) % CLICK - CLICK / 2


def hinge_rub(pa, pb):
    """True when all that overlaps of two hinge halves is the pin in its hole (see the module text)."""
    pair = hinge_of(pa, pb)
    if not pair or clicks(pair[0]):
        return False
    return _round(pa, pb, pair[0], HINGE_DEPTH_LDU) or pair[0].type.name.startswith("hinge_38_") and _stick_seated(pa, pb)


def _stick_seated(pa, pb):
    """Whether the control stick (no other parts have this hinge) stands in its base with zero point on zero point, leaning no further than flat."""
    import numpy as np
    from bricklayer.geometry.collision import relative_pose
    v = np.frombuffer(relative_pose(pa.collision_body, pb.collision_body))  # the turn (9), the shift (3), in LDraw's axes
    return bool(np.linalg.norm(v[9:]) <= STICK_OFF_LDU and v[4] >= STICK_FLAT)


def figure_rub(pa, pb):
    """True when all that overlaps of two parts of a minifigure is the peg in its socket."""
    import figure_joints
    pair = figure_joints.joint(pa, pb)
    return bool(pair) and _round(pa, pb, pair[0], FIGURE_DEPTH_LDU)


def headgear(name):
    """Whether a part of this name is hair, a hat or the like. What comes after "with" is a print or an extra and does not count: a vest or a shield with a crown, a head with
    black hair are none."""
    return bool(WORN.match(re.split(r" w(?:ith\b|/)", name)[0]))


def worn(pa, pb):
    """True when all that overlaps is the skin of a head under the headgear on its stud (see the module text)."""
    from bricklayer.geometry.connections import connectors_mate
    for head, gear in ((pa, pb), (pb, pa)):
        if not HEAD.match(head.content.spec.name) or not headgear(gear.content.spec.name):
            continue
        if not any(connectors_mate(s, h) for s in head.connectors if s.type.name in ("open_stud", "stud") for h in gear.connectors if h.type.name in ("tube", "antistud")) and not _on_one_neck(head, gear):
            continue
        try:
            import fcl
            from bricklayer.geometry.collision import build_collider, relative_pose, pose_resting
            from bricklayer.ldraw import partdata
            pid = head.content.ldraw_id
            if pid not in _cores:
                m = partdata.record(pid).collision_mesh; mid = (m.vertices.min(0) + m.vertices.max(0)) / 2
                _cores[pid] = build_collider(type(m)(vertices=mid + (m.vertices - mid) * CORE, faces=m.faces))
            B = gear.collision_body; pose_resting(B.collider, relative_pose(head.collision_body, B))
            return not fcl.collide(_cores[pid].static, B.collider.resting, fcl.CollisionRequest(), fcl.CollisionResult())
        except (ImportError, LookupError):
            return False
    return False


def _on_one_neck(head, gear):
    """Whether a bandana that goes round the neck (30133, 15619) and the head stand on the same neck: its loop at the stud hole under the head, upright as the head is."""
    if "Bandana" not in gear.content.spec.name:
        return False
    up = [[float(r[2]) for r in p.pose.rotation.entries] for p in (head, gear)]
    loops = [_vec(c)[0] for c in gear.connectors if c.type.name == "neck_loop"]
    return _dot(*up) > .999 and any(math.dist(_vec(c)[0], q) < .02 for c in head.connectors if c.type.name in ("antistud", "tube") for q in loops)


def _round(pa, pb, mine, deep):
    """Whether every contact of the two parts lies within HINGE_REACH_LDU of the axis of pa's connector `mine`, and none is deeper than `deep`."""
    try:
        import fcl, numpy as np
        from bricklayer.geometry.collision import relative_pose, pose_resting
        from bricklayer.ldraw import partdata
        A, B = pa.collision_body, pb.collision_body
        pose_resting(B.collider, relative_pose(A, B))
        res = fcl.CollisionResult()
        fcl.collide(A.collider.static, B.collider.resting, fcl.CollisionRequest(num_max_contacts=100000, enable_contact=True), res)
        if not res.contacts or max(c.penetration_depth for c in res.contacts) > deep:
            return False
        back = partdata.record(pa.content.ldraw_id).ldraw_to_element_pose.inverse  # world to the part's frame to LDraw's
        q = back.apply(pa.pose.inverse.apply(mine.position)).to_stud_units()
        d = back.rotation @ (pa.pose.inverse.rotation @ mine.axis)
        q, d = (np.array([float(getattr(v, k)) for k in "xyz"]) for v in (q, d))
        P = np.array([(c.pos[0], c.pos[2], -c.pos[1]) for c in res.contacts]) - q * 20  # LDraw's y points down, its z back
        return bool((np.linalg.norm(P - np.outer(P @ d, d), axis=1) < HINGE_REACH_LDU).all())
    except (ImportError, LookupError):  # no collision library, or a part without a mesh: not measurable
        return False


def drawn_wrong(pa, pb):
    """True when all that overlaps is the foot of a part named in DRAWN around the studs it stands on (see the module text)."""
    if not any(DRAWN.match(p.content.ldraw_id) for p in (pa, pb)):
        return False
    try:
        import fcl, numpy as np
        from bricklayer.geometry.collision import relative_pose, pose_resting
        from bricklayer.geometry.connections import connectors_mate
        from bricklayer.ldraw import partdata
        for top, low in ((pa, pb), (pb, pa)):
            if not DRAWN.match(top.content.ldraw_id):
                continue
            studs = [c for c in low.connectors if c.type.name in ("stud", "open_stud")]
            feet = [c for c in top.connectors if c.type.name == "antistud" and any(connectors_mate(c, s) for s in studs)]
            if not feet:
                continue
            A, B = top.collision_body, low.collision_body
            pose_resting(B.collider, relative_pose(A, B))
            res = fcl.CollisionResult()
            fcl.collide(A.collider.static, B.collider.resting, fcl.CollisionRequest(num_max_contacts=100000, enable_contact=True), res)
            if not res.contacts or max(c.penetration_depth for c in res.contacts) > DRAWN_DEPTH_LDU:
                continue
            back = partdata.record(top.content.ldraw_id).ldraw_to_element_pose.inverse  # as in hinge_rub
            F = [back.apply(top.pose.inverse.apply(c.position)).to_stud_units() for c in feet]
            F = np.array([[float(getattr(v, k)) for k in "xyz"] for v in F]) * 20
            P = np.array([(c.pos[0], c.pos[2], -c.pos[1]) for c in res.contacts])  # LDraw's y points down, its z back
            D = P[:, None, :] - F[None, :, :]  # a stud is 4 LDU high: nothing above it, nothing under the seam
            if ((np.hypot(D[:, :, 0], D[:, :, 1]) < DRAWN_REACH_LDU) & (D[:, :, 2] > -1) & (D[:, :, 2] < 5)).any(axis=1).all():
                return True
    except (ImportError, LookupError):
        pass
    return False


KNOWN = "known: "


def _known(pa, pb):
    """KNOWN and what accounts for the overlap, when the list of known joints does; else ""."""
    if any("-bent-" in p.content.ldraw_id for p in (pa, pb)):  # their grips are measured above, along the curve
        return ""
    try:
        what = known_joints.kind(pa, pb)
    except (ImportError, LookupError):  # no collision library, or a part without a mesh: not measurable
        return ""
    return KNOWN + what if what else ""


def explained(pa, pb):
    """Truthy when the overlap of pa and pb is no collision (see the module text): "joint" for an interlock, "worn" for headgear on its head, "drawn" for a known fault of
    the drawing, KNOWN and what it is for a place in the list of known joints. Cached by relative pose."""
    try:
        from bricklayer.geometry.collision import relative_pose
        key = (pa.content.ldraw_id, pb.content.ldraw_id, relative_pose(pa.collision_body, pb.collision_body))
    except Exception:
        key = None
    if key is not None and key in _cache:
        return _cache[key]
    ok = coaxial(pa, pb)
    if ok:
        d = bent_depth(pa, pb)  # a bent part in holes: the overlap outside them
        d = depth(pa, pb) if d is None else d
        ok = d is not None and d <= MAX_DEPTH_LDU and not through(pa, pb)
        if ok and any("-bent-" in p.content.ldraw_id for p in (pa, pb)):  # a bent part carries bars and axles along its curve: the overlap must lie at a straight grip
            a = None if turned(pa, pb) else away(pa, pb); ok = a is not None and a <= BENT_REACH
    ok = "joint" if ok or hinge_rub(pa, pb) or figure_rub(pa, pb) else "worn" if worn(pa, pb) else "drawn" if drawn_wrong(pa, pb) else _known(pa, pb)
    if key is not None:
        _cache[key] = ok
    return ok


def split(model):
    """(real collisions, interlocks): the model's colliding pairs, sorted. Those let pass for the drawing or as a known place are in neither: see let_pass(), known()."""
    to = {"": [], "joint": [], "worn": []}
    for a, b in model.colliding_placements:
        to.setdefault(explained(a, b), []).append((a, b))
    return [(a, b) for a, b in to[""] if not confirmed(model.flattened_placements, a, b)], to["joint"] + to["worn"]


def confirmed(placements, a, b):
    """KNOWN and "holds in real parts" when the overlap of the placed parts a and b is such a place among these parts; else ""."""
    ids = {id(p): k for k, p in enumerate(placements)}
    what = known_joints.confirmed(placements, ids[id(a)], ids[id(b)])
    return KNOWN + what if what else ""


def known(model):
    """{what it is: how many}: the overlaps let pass because the place is in the list of known joints, or in confirmed.py."""
    out = {}
    for a, b in model.colliding_placements:
        how = explained(a, b) or confirmed(model.flattened_placements, a, b)
        if how.startswith(KNOWN): out[how[len(KNOWN):]] = out.get(how[len(KNOWN):], 0) + 1
    return out


def let_pass(model):
    """The pairs that overlap only because a part is drawn wrong (DRAWN)."""
    if not any(DRAWN.match(p.content.ldraw_id) for p in model.flattened_placements):
        return []
    return [(a, b) for a, b in model.colliding_placements if explained(a, b) == "drawn"]
