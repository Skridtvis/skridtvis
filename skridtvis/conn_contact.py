# SPDX-License-Identifier: Apache-2.0
"""What a contact between two parts that no connector joins means: beside, rests, or unproven.

    from skridtvis import conn_contact
    cls, why = conn_contact.classify("3023.dat", (0, 0, 0), I3, "3023.dat", (20, 0, 0), I3)   # ('beside', {...})

The connection graph says which part pairs a connector joins. A contact reading (the verdict's, or the meshes
touching) says which part pairs touch. A pair that touches and is not joined is not always a missing joint: two
plates lying side by side on a common base touch along an edge, and nothing should join them. This module reads each
such contact once more and puts it in one of three classes.

## The rule

Two readings of the pair, both from data the engine already has:

1. **The sides it touches on** (the probe reading): the directions, in the first part's frame, in which moving the
   second part by `NUDGE` LDU makes the solid test read overlap (coarse pitch first, then the fine pitch for thin
   parts). A plate beside another reads one horizontal side; a plate lying on a tile reads the vertical.
2. **The connectors on the touching faces**: every connector of one part (studs, anti-studs, pins, holes, bars,
   clips, hinge fingers, balls, `gen` rows; not the derived tubes under a brick) whose point, the far end of its
   length or (for a long one) its middle lies within `REACH` LDU of the other part's box. A part with no connector
   rows at all is read as unknown: it may carry a connector anywhere.

Then, in this order:

- **unproven**: the two faces carry connectors that could mate (`joint._may_mate`: a male and a female cylinder, a
  clip and a bar, two hinge fingers, two `gen` rows, a ball and a socket; two cylinders only when their sizes fit,
  `may_hold`), or one face carries a connector and the
  other part has no rows at all, or neither has rows. The geometry says one could hold the other there, and the data
  has no joint: a misplaced part, or a gap in the data.
- **beside**: no such pair, and every touching side is square to both parts' stud axes (horizontal to both), or
  neither face carries any connector. Neither part can hold the other there: neighbours, not a missing joint.
- **rests**: no such pair, a touching side runs along one part's stud axis, and at least one of the two faces carries
  a connector (a plate's anti-studs on a tile's smooth top). One sits on the other's face with no connector meeting:
  held by nothing between the two, by weight or by third parts only.

A pair that touches but whose sides the nudge cannot read (an edge or a point contact) is `beside` unless the
connector reading says `unproven`.

## Limits

The face reading is by boxes, not by faces: a connector anywhere inside the other part's box counts, so a large
part's box can take in a connector its faces do not reach (a tile under the overhang of a slope). That errs toward
`unproven`, never toward `beside`. The connectors are the live library's (the LDCad shadow library plus the engine's
patch rows), also when the joints come from a release folder.
"""
NUDGE = 2.0          # LDU: the probe step that tells the touching sides (the learner's own)
REACH = 1.0          # LDU: a connector this near the other part's box sits on the touching face
SQUARE = 0.3         # |cos| under this: a touching side is square to a stud axis (about 72 degrees or more)
CLASSES = ("unproven", "rests", "beside")

I3 = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)
_AXES = {"+x": (1.0, 0.0, 0.0), "-x": (-1.0, 0.0, 0.0), "+y": (0.0, 1.0, 0.0), "-y": (0.0, -1.0, 0.0),
         "+z": (0.0, 0.0, 1.0), "-z": (0.0, 0.0, -1.0)}


def _tr(m):
    return (m[0], m[3], m[6], m[1], m[4], m[7], m[2], m[5], m[8])


def _mul(a, b):
    from . import ldraw
    return ldraw._mul(a, b)


def _app(m, v):
    from . import ldraw
    return ldraw._app(m, v)


def relative(pa, Ra, pb, Rb):
    """B's turn and position in A's frame."""
    Rt = _tr(Ra)
    return _mul(Rt, Rb), _app(Rt, tuple(pb[k] - pa[k] for k in range(3)))


def sides(a, b, R, p, nudge=NUDGE):
    """The directions in A's frame ('+x' ... '-z') in which moving B (at R, p in A's frame) by `nudge` LDU makes the
    solid test read overlap. Coarse pitch first; when it sees no side, the fine pitch."""
    from . import solid
    for fine in (False, True):
        out = []
        for j, ax in enumerate("xyz"):
            for sg, w in ((1.0, "+"), (-1.0, "-")):
                q = tuple(p[k] + (sg * nudge if k == j else 0.0) for k in range(3))
                try:
                    if fine:
                        hit = solid.fine_overlap(a, (0.0, 0.0, 0.0), I3, b, q, R) >= solid.FINE_HIT
                    else:
                        hit = solid.overlap(a, (0.0, 0.0, 0.0), I3, b, q, R) >= solid.HIT_VOLUME
                except (ValueError, OSError, KeyError):
                    hit = False
                if hit:
                    out.append(w + ax)
        if out:
            return out
    return []


def _local_box(part):
    from . import solid
    s = solid.solid(part)
    return tuple(s.lo), tuple(s.hi)


def _row_points(c):
    """The connector's point, the far end of its length (a stud's top, a pin's tip) and, for a long cylinder, its
    middle (part frame)."""
    from . import joint
    ax = joint._axis(c)
    ln = joint._length(c) if c.kind == "cyl" else 0.0
    if ln <= 0.0:
        return [tuple(c.pos)]
    steps = (-0.5, 0.0, 0.5) if c.center else ((0.0, 1.0) if ln <= 4.0 else (0.0, 0.5, 1.0))
    return [tuple(c.pos[k] + s * ax[k] * ln for k in range(3)) for s in steps]


_rows_memo = {}


def face_rows(part):
    """(rows, unknown): the part's connector rows that can hold something (`joint.rows`, plus clips), each with its
    sample points in the part's frame; `unknown` when the part has no connector rows at all."""
    from . import conn, joint, ldraw
    canon = ldraw.canonical(part)
    got = _rows_memo.get(canon)
    if got is None:
        try:
            allc = conn.points(canon)
            rs = joint.rows(canon)
        except (ValueError, OSError, KeyError):
            allc, rs = [], []
        got = ([(r, _row_points(r.c)) for r in rs if not (r.c.kind == "cyl" and r.role == "tube")], not allc)
        _rows_memo[canon] = got
    return got


def _inside(q, box, reach):
    lo, hi = box
    return all(lo[k] - reach <= q[k] <= hi[k] + reach for k in range(3))


def _on_face(rows, R, p, other_box, reach):
    """The rows (of a part at R, p in the reading frame) with a sample point within `reach` of `other_box`."""
    out = []
    for r, pts in rows:
        for q in pts:
            w = _app(R, q)
            if _inside((w[0] + p[0], w[1] + p[1], w[2] + p[2]), other_box, reach):
                out.append(r)
                break
    return out


def faces(a, b, R, p, reach=REACH):
    """(rows of A on the face toward B, rows of B on the face toward A, A unknown, B unknown), B at (R, p) in A's
    frame."""
    from . import solid
    rows_a, unk_a = face_rows(a)
    rows_b, unk_b = face_rows(b)
    box_a = _local_box(a)
    lo, hi = _local_box(b)
    box_b = solid.box_of(lo, hi, p, R)
    on_a = _on_face(rows_a, I3, (0.0, 0.0, 0.0), box_b, reach)
    on_b = _on_face(rows_b, R, p, box_a, reach)
    return on_a, on_b, unk_a, unk_b


# a male cylinder and a female one of these two words may hold each other whatever their radii (a stud in a Technic
# hole, an axle turning in a round pin hole); any other male and female cylinder only when their radii agree
CYL_FITS = {("stud", "antistud"), ("stud", "pinhole"), ("stud", "hole"), ("pin", "pinhole"), ("pin", "hole"),
            ("peg", "pinhole"), ("peg", "hole"), ("bar", "barhole"), ("bar", "hole"), ("axle", "axlehole"),
            ("axle", "pinhole"), ("axle", "hole")}
RADIUS_FIT = 1.0     # LDU: a male and a female cylinder whose radii differ by no more than this may hold


def may_hold(ra, rb):
    """True when two connector rows are of kinds that hold each other: `joint._may_mate`, and for two cylinders also
    a fitting size (a pin's end does not hold the bar hole in another pin's end)."""
    from . import joint
    if not joint._may_mate(ra, rb):
        return False
    if ra.c.kind == "cyl" and rb.c.kind == "cyl":
        m, f = (ra, rb) if ra.c.gender == "M" else (rb, ra)
        if (m.role, f.role) in CYL_FITS:
            return True
        return abs(joint._radius(m.c) - joint._radius(f.c)) <= RADIUS_FIT
    return True


def _could_mate(on_a, on_b, unk_a, unk_b):
    if unk_a and unk_b:
        return True
    if (unk_a and on_b) or (unk_b and on_a):
        return True
    return any(may_hold(ra, rb) for ra in on_a for rb in on_b)


def classify_rel(a, b, R, p):
    """(class, why) for B at (R, p) in A's frame, the two touching and not joined. `why`: the touching sides, the
    connector words on each face, which part (if any) has no rows."""
    on_a, on_b, unk_a, unk_b = faces(a, b, R, p)
    why = {"a_face": sorted({r.role for r in on_a}), "b_face": sorted({r.role for r in on_b})}
    if unk_a or unk_b:
        why["no_rows"] = [w for w, u in (("a", unk_a), ("b", unk_b)) if u]
    if _could_mate(on_a, on_b, unk_a, unk_b):
        return "unproven", why
    sd = sides(a, b, R, p)
    why["sides"] = sd
    up_b = (R[1], R[4], R[7])           # B's stud axis (its y) in A's frame
    along = [s for s in sd if abs(_AXES[s][1]) >= SQUARE
             or abs(sum(_AXES[s][k] * up_b[k] for k in range(3))) >= SQUARE]
    if not along or not (on_a or on_b or unk_a or unk_b):
        return "beside", why
    return "rests", why


def _key(a, b, R, p):
    return (a, b, tuple(round(x, 3) + 0.0 for x in R), tuple(round(x, 2) + 0.0 for x in p))


class Reader:
    """Classifies contacts between parts at world poses, remembering each relative pose once."""

    def __init__(self):
        self.memo = {}

    def classify(self, a, pa, Ra, b, pb, Rb):
        from . import ldraw
        R, p = relative(pa, Ra, pb, Rb)
        k = _key(ldraw.canonical(a), ldraw.canonical(b), R, p)
        got = self.memo.get(k)
        if got is None:
            got = classify_rel(a, b, R, p)
            self.memo[k] = got
        return got


def classify(a, pa, Ra, b, pb, Rb):
    """(class, why) for part `a` at (pa, Ra) and part `b` at (pb, Rb), world poses, touching and not joined."""
    R, p = relative(pa, Ra, pb, Rb)
    return classify_rel(a, b, R, p)


def worst(classes):
    """The most telling class of several: unproven, then rests, then beside."""
    for c in CLASSES:
        if c in classes:
            return c
    return None
