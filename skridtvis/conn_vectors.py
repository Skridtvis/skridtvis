# SPDX-License-Identifier: Apache-2.0
"""The conformance vectors of a connection release, `vectors.json`.

Every case below is a hand-made placement of real, numbered LDraw parts
(never taken from private designs: no business
data enters a shippable file). Most reuse placements already
verified by hand in `tests/test_conn.py` (same parts, same offsets, in
several cases the identical `_mesh_at`-style computation that file itself
uses); a few (the baseplate edge stud, the hollow-stud refusal, the mirrored
part, the moved-to ref threshold pair at 0.9) are new, built the
same way and checked the same way: run the real matcher
(`build_vectors()` does exactly that, never hand-typed expected values), then
read the result back against the geometry before it ships. Where a case
merely repeats a `tests/test_conn.py` positive/negative control, this
module's own docstring on that case cites the test it mirrors instead of
re-deriving the geometry from scratch.

**The expected values in every case are the real matcher's own output**,
captured by `build_vectors()`, not hand-typed -- the module docstring's own
requirement ("running the real matcher to fill the expected values, then
checked by you against the geometry by hand": the checking happened case by
case while this file was written, cited per case below; a vector generated
and never looked at is a snapshot, not a test).

## Snap ids

A vector's own expected snap ids are exactly the index a fresh
`conn.points(ref)` (equivalently `conn.world(flatpart)`, which maps 1:1 over
the same list) gives that Conn -- the same id `conn_release.py`'s own
`part_release_data` assigns when building `parts/<name>.json` (see that
module's docstring). `_snap_id` below finds it by structural equality
(`Conn` is a plain dataclass), not object identity, since `graph()`'s own
edges and a fresh `conn.world()` call are different Python objects with the
same field values.
"""
import math
import os
import shutil
import tempfile

from . import conn, ldraw, ldr_io

I3 = ldraw.I3


def _rot_y(deg):
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return (c, 0.0, s, 0.0, 1.0, 0.0, -s, 0.0, c)


def _rot_z(deg):
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return (c, -s, 0.0, s, c, 0.0, 0.0, 0.0, 1.0)


def _rot_x(deg):
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return (1.0, 0.0, 0.0, 0.0, c, -s, 0.0, s, c)


def _round4(x):
    r = round(float(x), 4)
    if r == 0.0:
        r = 0.0
    return r


def _num(x):
    """a placement number at full float precision, `-0.0`
    normalised to `0.0`: the same number the engine's own run reads back from its
    `.ldr` (written with `repr`, below), so both lanes see one placement."""
    r = float(x)
    if r == 0.0:
        r = 0.0
    return r


def _align(u, v):
    """A proper rotation taking unit vector `u` to unit vector `v`
    (Rodrigues about `u x v`), row-major like an LDraw type-1 matrix."""
    c = u[0] * v[0] + u[1] * v[1] + u[2] * v[2]
    ax = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    n = math.sqrt(ax[0] * ax[0] + ax[1] * ax[1] + ax[2] * ax[2])
    if n < 1e-12:
        return I3
    x, y, z = ax[0] / n, ax[1] / n, ax[2] / n
    ang = math.atan2(n, c)
    co, si = math.cos(ang), math.sin(ang)
    C = 1.0 - co
    return (co + x * x * C, x * y * C - z * si, x * z * C + y * si,
            y * x * C + z * si, co + y * y * C, y * z * C - x * si,
            z * x * C - y * si, z * y * C + x * si, co + z * z * C)


def _write_ldr(path, entries, submodels=None):
    def block(es):
        lines = []
        for colour, R, pos, part in es:
            if not (part.lower().endswith(".dat") or part.lower().endswith(".ldr")):
                part = part + ".dat"
            vals = list(pos) + list(R)
            # full precision (repr round-trips exactly), never
            # 6 decimals, so the placement the engine reads is the one the JSON carries.
            lines.append("1 " + colour + " " + " ".join(repr(_num(v)) for v in vals) + " " + part)
        return lines

    lines = ["0 Name: vector", "0 Author: conn_vectors"]
    lines += block(entries)
    if submodels:
        for name, es in submodels.items():
            lines.append("0 FILE " + name)
            lines += block(es)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def _mesh_at(part_a, part_b, kind):
    """The offset that puts `part_b`'s own first Conn of `kind` at the same
    world position as `part_a`'s own first, both placed with `I3` rotation
    and `part_a` at the origin (same pattern `tests/test_conn.py`'s own
    `_mesh_at` helpers use, case by case)."""
    a = next(c for c in conn.points(part_a) if c.kind == kind)
    b = next(c for c in conn.points(part_b) if c.kind == kind)
    return tuple(_round4(a.pos[i] - b.pos[i]) for i in range(3))


def _seat(male_ref, female_ref, male_index=0, female_index=0, male_gender="M", female_gender="F"):
    """The offset that seats `female_ref`'s own `female_index`-th cyl Conn of
    `female_gender` onto `male_ref`'s own `male_index`-th cyl Conn of
    `male_gender`, both placed with `I3` rotation and `male_ref` at the
    origin."""
    male_c = [c for c in conn.points(male_ref) if c.kind == "cyl" and c.gender == male_gender][male_index]
    fem_c = [c for c in conn.points(female_ref) if c.kind == "cyl" and c.gender == female_gender][female_index]
    return tuple(_round4(male_c.pos[i] - fem_c.pos[i]) for i in range(3))


class _Run:
    def __init__(self, entries, submodels=None):
        self.tmp = tempfile.mkdtemp(prefix="skridtvis_conn_vectors_")
        path = os.path.join(self.tmp, "v.ldr")
        _write_ldr(path, entries, submodels=submodels)
        self.model = ldr_io.Model(path)
        self.parts = self.model.flat()
        conn._cache.clear()
        self.graph = conn.graph(self.model, parts=self.parts)

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def snap_id(self, part_idx, world_conn):
        wc = conn.world(self.parts[part_idx], model=self.model)
        for k, c in enumerate(wc):
            if c == world_conn:
                return k
        raise ValueError(f"snap not found for part #{part_idx} ({self.parts[part_idx].part})")

    def placements(self):
        return [
            {"ref": p.part, "pos": [_num(v) for v in p.pos], "rot": [_num(v) for v in p.R]}
            for p in self.parts
        ]


def _freedom_json(fr):
    if fr is None:
        return None
    slide = fr.get("slide")
    return {"rotate": fr["rotate"], "slide": ([_num(v) for v in slide] if slide is not None else None)}


def _pair_case(name, entries, reason, derivation, raw=None):
    """`raw`: when given, the JSON placements are these exact,
    unrounded `{ref, pos, rot}` dicts instead of the 4-decimal ones read
    back from the run, so a vector can carry a raw float frame (cos 90 =
    6.123233995736766e-17) the way a consumer building matrices from
    quaternions produces it. the engine's own run writes and reads
    its `.ldr` at full precision too, so the two lanes see one placement."""
    run = _Run(entries)
    try:
        edges = [e for e in run.graph.edges if {e[0], e[1]} == {0, 1}]
        if edges:
            pairs = [
                [[i, run.snap_id(i, ci)], [j, run.snap_id(j, cj)]]
                for (i, j, _k, ci, cj) in edges
            ]
            freedom = _freedom_json(run.graph.freedom(0, 1))
        else:
            pairs = None
            freedom = None
        return {
            "name": name, "kind": "pair",
            "placements": raw if raw is not None else run.placements(),
            "expect": {"pairs": pairs, "freedom": freedom, "reason": reason, "derivation": derivation},
        }
    finally:
        run.close()


def _model_case(name, entries, reason, derivation, submodels=None):
    run = _Run(entries, submodels=submodels)
    try:
        edges = [
            [[i, run.snap_id(i, ci)], [j, run.snap_id(j, cj)]]
            for (i, j, _k, ci, cj) in run.graph.edges
        ]
        return {
            "name": name, "kind": "model",
            "placements": run.placements(),
            "expect": {"edges": edges, "reason": reason, "derivation": derivation},
        }
    finally:
        run.close()


# ---------------------------------------------------------------------------
# "at minimum" -- the
# additions. Every placement below was run and its result read back against
# the geometry (checked by hand, case by case) while this file was written;
# see each case's own comment for what was checked.
# ---------------------------------------------------------------------------

def _cases():
    out = []

    # Brick on brick, flush.
    out.append(_pair_case(
        "brick_on_brick_flush",
        [("4", I3, (0.0, 0.0, 0.0), "3001"), ("4", I3, (0.0, -24.0, 0.0), "3001")],
        "two 2x4 bricks stacked flush: all 8 studs meet, locked (parallel edges off-axis).",
        "s/3001s01.dat lines 32-39 place stud.dat (shadow: M R 6 4) at x +-10/+-30, z +-10, y 0; "
        "its shadow line 9 declares the anti-studs F R 6 20 at pos (0,24,0) grid C 4 C 2 20 20, "
        "the same 8 x/z positions, spanning y 24 up to 4. The top brick at y -24 brings them to "
        "world y 0 to -20; each stud spans 0 to -4: 8 coincident pairs, 4 LDU overlap each.",
    ))

    out.append(_pair_case(
        "plate_on_brick",
        [("4", I3, (0.0, 0.0, 0.0), "3001"), ("4", I3, _seat("3001", "3024"), "3024")],
        "a 1x1 plate's antistud seated on one of a 2x4 brick's eight top studs.",
        "3001's first stud (s/3001s01.dat line 32) sits at (30,0,10); 3024's shadow line 8 "
        "declares its anti-stud F S 6 4 at (0,8,0), spanning y 8 up to 4. 3024 placed at "
        "(30,-8,10) brings it to world y 0 to -4 on that stud: 1 edge, 4 LDU overlap; every other "
        "stud is 20 LDU or more across.",
    ))

    out.append(_pair_case(
        "brick_on_brick_offset_one_stud",
        [("4", I3, (0.0, 0.0, 0.0), "3001"), ("4", I3, (20.0, -24.0, 0.0), "3001")],
        "offset one stud (20 LDU) along the 4-length: 6 of 8 studs still overlap.",
        "the top brick's anti-stud x positions (s/3001s01.dat line 9 grid) shifted +20 read "
        "{50,30,10,-10}; the bottom brick's stud x positions (lines 32-39) are {30,10,-10,-30}: "
        "3 shared columns times both z rows (+-10) = 6 coincident pairs.",
    ))

    out.append(_pair_case(
        "brick_on_brick_offset_ten_ldu",
        [("4", I3, (0.0, 0.0, 0.0), "3001"), ("4", I3, (10.0, -24.0, 0.0), "3001")],
        "offset 10 LDU (half a stud pitch): no stud grid position coincides, no edge.",
        "the top brick's anti-stud x positions shifted +10 read (40,20,0,-20); the bottom "
        "brick's studs are at (30,10,-10,-30), every one 10 LDU away, beyond ACROSS_TOL 0.5.",
    ))

    # derivation rewritten from the parts.
    out.append(_pair_case(
        "round_tile_on_stud",
        [("4", I3, (0.0, 0.0, 0.0), "3024"), ("4", I3, (0.0, -8.0, 0.0), "98138")],
        "a 1x1 round tile's antistud seated flush on a 1x1 plate's stud.",
        "98138.dat line 12 references s/98138s01.dat, whose line 17 references s/98138s02.dat, "
        "whose line 12 places stud4o.dat at (0,4,0) with matrix 1 0 0 0 -1 0 0 0 1 (Y flipped); "
        "stud4o's shadow declares F R 6 4 (id aStud), so the tile carries F R 6 4 at (0,4,0) "
        "spanning y 4 to 8. 3024's stud (s/3024s01.dat line 19, stud.dat at the origin) spans y "
        "0 to -4. The tile at y -8 puts its socket at world -4 to 0: overlap 4.",
    ))

    out.append(_pair_case(
        "round_tile_floating_above_stud",
        [("4", I3, (0.0, 0.0, 0.0), "3024"), ("4", I3, (0.0, -16.0, 0.0), "98138")],
        "the same tile lifted 8 LDU above flush: no overlap, no edge.",
        "the same socket (y 4 to 8 local) at tile y -16 spans world -12 to -8; the stud spans "
        "0 to -4: they are 4 LDU apart, overlap negative, under OVERLAP_MIN 1.0.",
    ))

    # the pin on its real seat (pin centre on the beam face).
    out.append(_pair_case(
        "pin_in_beam_hole",
        [("4", I3, (0.0, 0.0, 0.0), "3700"), ("4", _rot_y(-90.0), (0.0, 10.0, -10.0), "3673")],
        "a Technic pin (3673) seated half-way in a beam's round hole (3700), pin centre on the beam face.",
        "3700's shadow line 9 includes connhole.dat at (0,10,0), ori 1 0 0 0 0 1 0 -1 0; "
        "connhole's shadow line 8 is F [R 8 2, R 6 16, R 8 2] centred: axis world +Z, the R 6 "
        "section z -8 to 8, the R 8 counterbores z -10 to -8 and 8 to 10 (3700.dat lines 19-20: "
        "peghole at z +-10, the two faces). 3673's shadow line 10 is M [L_ 6.25 2, R 6 16, R 8 4, "
        "R 6 16, _L 6.25 2] centred on its origin, axis local +X; turned -90 about Y the axis is "
        "world +Z. Placed at (0,10,-10), the pin centre on the face z -10: its R 6 sections span "
        "z -28 to -12 and -8 to 8, the second overlapping the hole's R 6 by 16 LDU. Both sides set "
        "slide: reach 16 - 1 = 15 each way.",
    ))

    # the axle outside the pin body.
    out.append(_pair_case(
        "axle_in_axle_hole",
        [("4", I3, (0.0, 0.0, 0.0), "32054"), ("4", I3, (-50.0, 0.0, 0.0), "3705")],
        "a Technic axle (3705) seated in the axle hole of a pin with stop bush (32054): step90.",
        "32054's shadow line 11 declares F A 6 20 at (-30,0,0), ori 0 -1 0 1 0 0 0 0 1: axis "
        "world +X, spanning x -30 to -10 (the bush, 32054.dat line 15 bush0.dat at x -20); its "
        "line 9 puts the pin body from x -10 to +30. 3705's shadow line 8 is M A 6 80 centred, "
        "axis +X (same ori). At x -50 the axle spans -90 to -10: it fills the bush's axle hole, "
        "20 LDU, and stops at the pin body. A in A, radius 6 both: step90.",
    ))

    out.append(_pair_case(
        "axle_in_round_hole",
        [("4", I3, (0.0, 0.0, 0.0), "3700"), ("4", _rot_y(-90.0), (0.0, 10.0, 0.0), "3705")],
        "an axle through an ordinary round connhole: an axle turns in a round hole of its size.",
        "3700's connhole (shadow line 9, connhole.dat line 8): F [R 8 2, R 6 16, R 8 2] centred "
        "at (0,10,0), axis +Z, R 6 section z -8 to 8. 3705 (shadow line 8, M A 6 80 centred) "
        "turned -90 about Y has axis +Z; at (0,10,0) it spans z -40 to 40, through the brick "
        "and out both faces. A female R takes a male A at equal radius: overlap 16, free.",
    ))

    out.append(_pair_case(
        "bar_in_clip",
        [("4", I3, (0.0, 0.0, 0.0), "4085c"), ("4", I3, (0.0, 20.5, -20.0), "4628")],
        "a bar (4628) seated in a clip (4085c).",
        "4085c's clip (SNAP_INCL 4085a; 4085c.dat line 32 places clip2.dat at (0,4,-10)) is R 4 "
        "8 at (0,4,-20), axis -Y; 4628's shadow line 8 is M R 4 28 centred at (0,-16.5,0). 4628 "
        "at (0,20.5,-20) puts the bar centre at (0,4,-20): same point, same radius 4.",
    ))

    # the socket turned so the ball enters its opening.
    out.append(_pair_case(
        "ball_in_socket",
        [("4", I3, (0.0, 0.0, 0.0), "22890"), ("4", _rot_y(90.0), (50.0, 0.0, 0.0), "14704")],
        "a ball joint (22890) seated in a socket (14704) turned to face it.",
        "22890.dat line 24 places joint8ball.dat at (30,4,0), matrix 0 0 -1 0 1 0 1 0 0; the "
        "primitive's stem runs along its local +Z (joint8ball.dat line 1: 4-4cyli at (0,0,10)), "
        "which that matrix sends to world -X: the ball sits at x 30 on a stem from the plate. "
        "Its shadow line 10: M gen sph 8 at (30,4,0). 14704.dat line 53 places joint8socket1.dat "
        "at (0,4,-20): the socket sticks out of the plate's side along -Z and opens that way; "
        "shadow (joint8socket1): F gen sph 8. 14704 turned 90 about Y maps its -Z to -X, the "
        "opening facing the ball plate, and (0,4,-20) to (-20,4,0); at (50,0,0) the socket "
        "centre is (30,4,0): 0 LDU apart, same group (none), opposite genders.",
    ))

    # derivation follows the rule as changed.
    out.append(_pair_case(
        "click_hinge",
        [("4", I3, (0.0, 0.0, 0.0), "60596"), ("4", I3, _mesh_at("60596", "60616a", "finger"), "60616a")],
        "a door frame's hinge comb (60596) meshed with its real door (60616a).",
        "60596's shadow line 10: FGR group door, genderOfs M, seq 2 132 2 at (-32,70,5); "
        "60616a's shadow line 9: FGR group door, genderOfs M, seq 132 at (0,70,0). Placed so the "
        "two positions coincide, centred on it: the frame reads M -68..-66, F -66..66, M 66..68, "
        "the door M -66..66. Same-gender teeth only touch (0 overlap at +-66); the opposite-gender "
        "overlap sums to 132, at least OVERLAP_MIN 1.0: meets.",
    ))

    out.append(_pair_case(
        "turned_part_90_degrees",
        [("4", I3, (0.0, 0.0, 0.0), "3024"), ("4", _rot_y(90.0), (0.0, -8.0, 0.0), "3024")],
        "a 1x1 plate on a 1x1 plate turned 90 degrees about the vertical axis: still connects.",
        "3024's stud (s/3024s01.dat line 19, at the origin) and anti-stud (shadow line 8, (0,8,0)) "
        "both lie on x = z = 0; a turn about that line keeps them there. Flush at y -8: overlap 4.",
    ))

    out.append(_pair_case(
        "mirrored_part",
        [("4", I3, (0.0, 0.0, 0.0), "3001"),
         ("4", (-1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0), (0.0, -24.0, 0.0), "3001")],
        "the top brick placed through an X-mirrored transform: still connects, 8 studs.",
        "3001's anti-stud grid (s/3001s01.dat line 9, C 4 C 2 20 20) is symmetric about x = 0; "
        "x -> -x maps it onto itself, so the flush stack gives the same 8 pairs, 4 LDU each.",
    ))

    out.append(_pair_case(
        "finger_hinge_real_position",
        [("4", I3, (0.0, 0.0, 0.0), "44301b"), ("4", I3, (0.0, 0.0, 0.0), "44302")],
        "a click-hinge pair (44301b/44302) at its real, coincident origin: meshes.",
        "44302 is ~Moved to 44302a; 44302a's shadow line 10: FGR lckHng, genderOfs M, seq 4 8 4 "
        "at (30,2,0), ori 1 0 0 0 0 1 0 -1 0 (axis +Z); 44301b's comb (lckHng, seq 8, M) sits at "
        "the same (30,2,0), axis +Z (s/44301s01.dat line 31, clh6.dat; clh6's shadow line 8: "
        "FGR lckHng seq 8). Centred: 44302a M -8..-4, F -4..4, M 4..8 against 44301b M "
        "-4..4: same-gender only touching, opposite overlap 8: meets.",
    ))
    out.append(_pair_case(
        "finger_hinge_shifted_one_tooth",
        [("4", I3, (0.0, 0.0, 0.0), "44301b"), ("4", I3, (0.0, 0.0, 8.0), "44302")],
        "the same pair shifted 8 LDU along the shared axis: a tooth collides, refused.",
        "44302a shifted +8 along Z reads M 0..4, F 4..12, M 12..16; 44301b's M -4..4 now "
        "overlaps 44302a's M by 4 LDU, more than FGR_TOUCH: refused.",
    ))

    out.append(_pair_case(
        "moved_to_ref",
        [("4", I3, (0.0, 0.0, 0.0), "3001"), ("4", I3, _seat("3001", "3023b"), "3023")],
        "3023 (~Moved to 3023b) placed under its OLD name, seated on a stud: resolves and connects.",
        "3023.dat's title is \"~Moved to 3023b\" and its one type-1 line references 3023b.dat; "
        "s/3023bs01.dat shadow line 9 declares F S 6 4 at (0,8,0) grid C 2 1 20 0, so the first "
        "anti-stud is at (-10,8,0). Placed at 3001's stud (30,0,10) minus that: overlap 4.",
    ))

    # derivation corrected (an edge stud, not a corner).
    out.append(_pair_case(
        "baseplate_edge_stud",
        [("4", I3, (0.0, 0.0, 0.0), "3811"), ("4", I3, (-310.0, -8.0, 170.0), "3024")],
        "a baseplate's grid-expanded edge stud (x -310, the edge column) takes a plate.",
        "3811.dat line 28 places stug8.dat (~Moved to stug-8x8: stug-4x4 at +-40, stug-2x2 at "
        "+-20, stud.dat at +-10) at (-240,0,240): its first stud is at (-240-40-20-10, 0, "
        "240-40-20-10) = (-310,0,170), in the x -310 edge column (the plate edge is x -320, "
        "s/3811s01.dat line 18); not a corner, which would be z +-310. 3024 at (-310,-8,170) "
        "seats on it: overlap 4.",
    ))

    # the threshold pair on a physical lift (the plate lifted 3 LDU
    # above flush, -Y is up); the first release candidate placed it at y -5, which pushes the top
    # plate 3 LDU INTO the bottom one and only reads 1.0 by symmetry.
    out.append(_pair_case(
        "insertion_threshold_1_0_meets",
        [("4", I3, (0.0, 0.0, 0.0), "3024"), ("4", I3, (0.0, -11.0, 0.0), "3024")],
        "section overlap exactly 1.0 LDU (OVERLAP_MIN): meets.",
        "the bottom stud (s/3024s01.dat line 19) spans y 0 to -4; flush is y -8, and the top "
        "plate at y -11 (3 LDU above flush) puts its anti-stud (shadow line 8, S 6 4 at y 8) at "
        "world -3 to -7: overlap -4 to -3 = 1.0, which meets.",
    ))
    out.append(_pair_case(
        "insertion_threshold_0_9_refused",
        [("4", I3, (0.0, 0.0, 0.0), "3024"), ("4", I3, (0.0, -11.1, 0.0), "3024")],
        "section overlap 0.9 LDU, under OVERLAP_MIN: refused.",
        "the top plate 3.1 LDU above flush: anti-stud at world -3.1 to -7.1, overlap -4 to -3.1 "
        "= 0.9 < 1.0: refused.",
    ))

    # the same threshold under a raw 90-degree frame.
    rz = _rot_z(90.0)
    for lift, name, reason, verdict in (
            (3.0, "insertion_threshold_1_0_meets_raw_turned_frame",
             "overlap exactly 1.0 under a raw 90-degree frame (cos 90 = 6.123233995736766e-17 kept): meets.",
             "1.0, which the float arithmetic lands at 0.9999999999999996; with EPS it meets"),
            (3.1, "insertion_threshold_0_9_refused_raw_turned_frame",
             "overlap 0.9 under the same raw frame: refused.",
             "0.9, refused")):
        local = (-10.0, -8.0 - lift, 10.0)
        off = ldraw._app(rz, local)
        out.append(_pair_case(
            name,
            [("4", rz, (0.0, 0.0, 0.0), "3001"), ("4", rz, off, "3024")],
            reason,
            "both parts share the frame Rz(90) = (c,-s,0, s,c,0, 0,0,1) with c = cos 90 carried "
            "raw. In 3001's own frame 3024 sits at (-10,-8-%s,10): on the stud at (-10,0,10) "
            "(s/3001s01.dat line 34), %s LDU above flush, so the anti-stud (3024 shadow line 8, "
            "y 8 local) spans local y %s to %s against the stud's 0 to -4: overlap %s."
            % (lift, lift, -lift, -4.0 - lift, verdict),
            raw=[{"ref": "3001.dat", "pos": [0.0, 0.0, 0.0], "rot": list(rz)},
                 {"ref": "3024.dat", "pos": list(off), "rot": list(rz)}],
        ))

    out.append(_pair_case(
        "derived_tube_stud_real_seat",
        [("4", I3, (0.0, 0.0, 0.0), "3001"), ("4", I3, (0.0, 24.0, 0.0), "3024")],
        "a plate's stud pushed flush into 3001's derived underside tube (20 LDU deep).",
        "s/3001s01.dat line 21 places stud4.dat at (0,4,0) with Y scale -5: the tube spans y 4 "
        "to 24; the engine derives F R 6 20 there (stud4's own snap is commented out). 3024 flush "
        "under 3001 at y 24 puts its stud at 24 to 20: overlap 4.",
    ))

    # a physical placement: a flipped plate's stud pointing down
    # into the rear hollow stud from above.
    out.append(_pair_case(
        "stud_into_hollow_stud_bore_refused",
        [("4", I3, (0.0, 0.0, 0.0), "3665a"), ("4", _rot_x(180.0), (0.0, -4.0, -20.0), "3024")],
        "a full stud (R 6) pointed into a hollow stud's bore (R 4): radius mismatch, refused.",
        "s/3665as01.dat line 48 places stud2a.dat at (0,4,-20) with Y scale 2 (the rear hollow "
        "stud, y 4 to -4) and that subpart's shadow line 10 declares the bore F R 4 4 caps A at "
        "(0,0,-20), spanning y 0 to -4. 3024 turned 180 "
        "about X has its stud pointing down (+Y); at (0,-4,-20) the stud spans y -4 to 0, inside "
        "the bore, and the plate body sits above the hollow stud's top. R 4 female, R 6 male: "
        "|6 - 4| = 2 > RADIUS_TOL: refused.",
    ))

    out.append(_pair_case(
        "jumper_at_half_offset",
        [("4", I3, (0.0, 0.0, 0.0), "3022"), ("4", I3, (0.0, 8.0, 0.0), "15573")],
        "15573's jumper stud seated in 3022's 2x2 centre socket (S 16), half a stud off its grid.",
        "3022's shadow line 10 declares F S 16 4 at (0,8,0); its studs (lines 30-33) are at x/z "
        "+-10, so the centre is 10 LDU off the grid both ways. 15573's centre stud is at its "
        "origin (15573.dat line 66, stud2.dat); at (0,8,0) it enters the S 16 socket, which "
        "takes an R 6 male by the centre exception (S 16 exactly).",
    ))

    for label, rot, verdict in (
            ("0_degrees_meets", I3, "0, a multiple of 90: meets"),
            ("90_degrees_meets", (1.0, 0.0, 0.0, 0.0, 0.0, -1.0, 0.0, 1.0, 0.0),
             "90, a multiple of 90: meets"),
            ("45_degrees_refused", (1.0, 0.0, 0.0, 0.0, 0.7071068, -0.7071068, 0.0, 0.7071068, 0.7071068),
             "45, 45 degrees from the nearest step (more than 8.11): refused")):
        out.append(_pair_case(
            "axle_roll_" + label,
            [("4", I3, (0.0, 0.0, 0.0), "32054"), ("4", rot, (-50.0, 0.0, 0.0), "3705")],
            "an axle rolled about its own axis in the axle hole (%s)." % verdict.split(",")[0],
            "the axle_in_axle_hole seat (32054 shadow line 11: F A 6 20, x -30 to -10; 3705 at "
            "x -50 spans -90 to -10). Both oris are 0 -1 0 1 0 0 0 0 1 (local X column world +Y); "
            "the placement rolls the axle about world X, so its X column turns by the roll angle: "
            + verdict + ".",
        ))

    # the tilted axle, where "sign of the dot, lengths
    # unscaled" and a true projection disagree.
    tilt = 7.0
    rt = _rot_z(tilt)
    out.append(_pair_case(
        "axle_tilted_7_degrees_end_1_2_ldu_in_meets",
        [("4", I3, (0.0, 0.0, 0.0), "32054"), ("4", rt, (-68.8, 0.0, 0.0), "3705")],
        "rules 1.1 step 4: sections map onto the female's axis by the sign of the dot only, "
        "lengths unscaled; an axle tilted 7 degrees, its end 1.2 LDU into the hole, meets.",
        "32054's axle hole (shadow line 11) spans x -30 to -10, axis +X. 3705 (shadow line 8, A 6 "
        "80 centred) turned 7 degrees about Z, centre at (-68.8,0,0) on the hole's axis line "
        "(across 0). cos 7 = 0.9925 >= AXIS_COS. Unscaled, the axle's interval on the hole axis "
        "is -68.8 +- 40 = [-108.8, -28.8]: overlap 1.2 >= 1.0, meets. A true projection would "
        "give -68.8 +- 39.70, overlap 0.90, refused: the vector pins the unscaled reading. The "
        "roll: the axle's X column after the tilt is (-sin 7, cos 7, 0), perpendicular to the "
        "axis (0,1,0), the hole's own: 0 degrees, a step. (The tip sits 4.9 LDU off the axis "
        "line, inside the R 6 mouth: a rule probe, not a build.)",
    ))

    # a SNOT stud in a crane arm's hole meets under the
    # rule; the hole is not verified, so a consumer does not snap it.
    out.append(_pair_case(
        "snot_stud_in_crane_arm_hole",
        [("4", I3, (0.0, 0.0, 0.0), "2351"), ("4", _rot_y(-90.0), (-18.0, -10.0, 10.0), "87087")],
        "87087's side stud in one of 2351's Technic holes: a real meet under the rule; the hole "
        "ships verified false, so a consumer that snaps verified pairs only does not snap it.",
        "2351's shadow line 8: F R 6 16 centred, slide, at (0,0,10), ori 0 -1 0 1 0 0 0 0 1 "
        "(axis +X), grid 1 C 15 0 20: 15 holes at z -130 to 150, each spanning x -8 to 8; the one "
        "at z 10 is used. 87087.dat line 38 places stud2a.dat (shadow: M R 6 4, id studO) at "
        "(0,10,-10), matrix 1 0 0 0 0 1 0 1 0: axis -Z. Turned -90 about Y that axis is +X and "
        "the stud base goes to "
        "(10,10,0); 87087 at (-18,-10,10) puts it at (-8,0,10), on the hole's axis at the arm's "
        "face, the brick against the face: the stud spans x -8 to -4 inside the hole, overlap 4.",
    ))

    # an underside pin in a hollow-stud bore.
    out.append(_pair_case(
        "underside_pin_in_hollow_stud_bore",
        [("4", I3, (0.0, 0.0, 0.0), "3700"), ("4", I3, (10.0, -8.0, 0.0), "3710")],
        "a 1x4 plate half a stud off on a Technic brick's hollow studs: its underside pins "
        "enter the bores. Both snaps of both pairs are verified.",
        "3700.dat lines 59-60 place stud2.dat at (+-10,0,0); stud2's shadow declares M R 6 4 and "
        "the bore F R 4 4 at (0,-4,0), axis +Y, spanning y -4 to 0 (id studO). 3710 (s/3710s01 "
        "line 12, stug3-1x3: stud3 at x -20, 0, 20, y 4, Y flipped) carries M R 4 4 (id stud3) "
        "spanning y 4 to 8. At (10,-8,0) its pins are at x -10, 10, 30, spanning world y -4 to "
        "0: the two at x +-10 fill the bores, 4 LDU each. Its anti-studs (x -20, 0, 20, 40) are "
        "10 LDU off every stud.",
    ))

    # an alias ref.
    out.append(_pair_case(
        "alias_ref_beam_with_pin",
        [("4", I3, (0.0, 0.0, 0.0), "64289"), ("4", _rot_z(90.0), (0.0, -10.0, 0.0), "3673")],
        "64289 (=Technic Beam 9, a Part Alias of 40490) placed under its alias name takes a pin.",
        "64289.dat: title \"=Technic Beam  9\", !LDRAW_ORG Part Alias, one type-1 line (line 14) "
        "1 16 0 0 0 1 0 0 0 1 0 0 0 1 40490.dat. 40490.dat line 35 places beamhole.dat at "
        "(0,0,0), Y flipped; beamhole's shadow line 8: F [R 8 2, R 6 16, R 8 2] centred, so "
        "the hole spans y -10 to 10, R 6 at -8 to 8. 3673 (shadow line 10) turned 90 about Z "
        "has axis +Y; at "
        "(0,-10,0) its centre is on the beam face and its R 6 section 2 to 18 lies at y -8 to 8: "
        "overlap 16.",
    ))

    # mutation survivors: one refusal vector each.
    out.append(_pair_case(
        "bar_in_plate_s6_socket_refused",
        [("4", I3, (0.0, 0.0, 0.0), "3024"), ("4", I3, (0.0, 4.0, 0.0), "87994")],
        "a bar (R 4) pushed into a plate's S 6 anti-stud: radius mismatch, refused.",
        "3024's shadow line 8: F S 6 4 at (0,8,0), spanning y 8 up to 4 (the socket's ceiling). "
        "87994's shadow line 8: M R 4 60 centred at (0,30,0), axis up, spanning y 0 to 60 local; "
        "at (0,4,0) its top end touches the ceiling at y 4, 4 LDU inside the socket. S female "
        "takes any family within RADIUS_TOL: |4 - 6| = 2: refused.",
    ))
    out.append(_pair_case(
        "pin_in_axle_hole_refused",
        [("4", I3, (0.0, 0.0, 0.0), "32054"), ("4", I3, (-30.0, 0.0, 0.0), "3673")],
        "a round Technic pin in an axle hole: a female A takes only a male A, refused.",
        "32054's axle hole (shadow line 11): F A 6 20, x -30 to -10. 3673 (shadow line 10, axis "
        "+X unturned) centred at x -30 spans -50 to -10: its R 6 section at -28 to -12 lies in "
        "the hole, same radius, overlap 16; R into A is not a fit: refused.",
    ))
    for dx, verdict in ((0.4, "meets"), (0.6, "refused")):
        out.append(_pair_case(
            "plate_on_brick_across_%s_%s" % (str(dx).replace(".", "_"), verdict),
            [("4", I3, (0.0, 0.0, 0.0), "3001"), ("4", I3, (30.0 + dx, -8.0, 10.0), "3024")],
            "3024 on 3001's stud, %s LDU across: %s (ACROSS_TOL 0.5)." % (dx, verdict),
            "3001's stud at (30,0,10) (s/3001s01.dat line 32); 3024's anti-stud (shadow line 8) "
            "at (30+%s,0,10): axes parallel, overlap 4, the axes %s LDU apart: %s."
            % (dx, dx, verdict),
        ))
    out.append(_pair_case(
        "bar_in_wrong_clip_refused",
        [("4", I3, (0.0, 0.0, 0.0), "4628"), ("4", I3, (0.0, -16.5, 0.0), "2702")],
        "an R 4 bar in an R 6 clip (a Technic figure's hand): outside CLIP_RADIUS_TOL, refused.",
        "4628's shadow line 8: M R 4 28 centred at (0,-16.5,0), spanning y -30.5 to -2.5. "
        "2702's shadow line 9: SNAP_CLP radius 6 length 10 centred at its origin; at "
        "(0,-16.5,0) the clip spans y -21.5 to -11.5 on the bar: overlap 10, but |4 - 6| = 2 > "
        "1.5: refused.",
    ))
    out.append(_pair_case(
        "ball_group_mismatch_refused",
        [("4", I3, (0.0, 0.0, 0.0), "50921"), ("4", I3, (0.0, -4.0, 80.0), "14704")],
        "a Technic ball (group techBallJnt) at a ball-8 socket (no group): different groups, refused.",
        "50921's shadow line 8: M gen group techBallJnt, sph 12.7, no match, at (0,0,60). "
        "14704's socket (joint8socket1 shadow: F gen, no group, sph 8, no match) at (0,4,-20); "
        "14704 at (0,-4,80) puts it at (0,0,60): 0 LDU apart, opposite genders, neither side "
        "has match=size, so only the group differs: refused.",
    ))
    out.append(_pair_case(
        "ball_size_mismatch_refused",
        [("4", I3, (0.0, 0.0, 0.0), "92911"), ("4", I3, (0.0, -4.0, 20.0), "14417")],
        "a ball-8 (match=size) in a 2.25 diameter socket (sph 24, match=size): refused by size.",
        "92911's shadow line 9: F gen sph 24 match=size at its origin; 14417's shadow line 9: M "
        "gen sph 8 match=size at (0,4,-20). 14417 at (0,-4,20) puts the ball at the origin: "
        "same (absent) group, opposite genders, 0 LDU apart, |8 - 24| > RADIUS_TOL: refused "
        "(the verification's 53585-into-14704 meets under rule 1.5, since neither side "
        "sets match=size).",
    ))
    out.append(_pair_case(
        "finger_group_mismatch_refused",
        [("4", I3, (0.0, 0.0, 0.0), "44301b"),
         ("4", ldraw._mul(_rot_z(180.0), _rot_y(90.0)), (30.0, 2.0, 10.0), "30536")],
        "a locking-hinge comb (group lckHng) against a comb with no group that would otherwise "
        "mesh: refused.",
        "44301b's comb (s/44301s01.dat line 31, clh6.dat; clh6's shadow line 8: FGR lckHng, "
        "genderOfs M, seq 8) at (30,2,0), axis +Z: M -4..4. 30536's shadow line 8: FGR (no "
        "group), genderOfs M, seq 4 8 4 at (10,0,0), ori 0 1 0 -1 0 0 0 0 1 (axis -X); turned "
        "90 about Y, then 180 about Z (which keeps 30536's own studs and anti-studs away from "
        "44301b's), the axis is +Z and (10,0,0) goes to (0,0,-10), so 30536 at (30,2,10) puts "
        "the comb at (30,2,0): M -8..-4, F -4..4, M 4..8. Same-gender teeth "
        "only touch, opposite overlap 8: it would mesh, but the groups differ: refused. (Bodies "
        "are not checked: collision is not this rule's.)",
    ))

    # ------------------------------------------------------------------
    # two derivation paths that planted a false verified
    # anti-stud. Each expects no edge; on an earlier release candidate's data both met.
    # ------------------------------------------------------------------
    # The vector
    # "duplo_round_brick_centre_bore_takes_no_system_stud" (98220) is
    # retired with Duplo. Its clause, a tube primitive scaled across derives
    # no anti-stud, has no System instance in this library (no part outside
    # Duplo and Scala places stud4.dat, stud4a.dat or stud18a.dat scaled in X
    # or Z); the clause stays in the code and in rules.md 1.7 item 1, pinned
    # by tests/test_conn_release.py's test_98220_tube_is_not_derived, which
    # reads the LDraw file directly.
    for sub in ("s\\2566s01", "s\\2566bs01"):
        out.append(_pair_case(
            "pin_primitive_is_not_an_anti_stud_" + sub.replace("s\\", ""),
            [("4", I3, (0.0, 0.0, 0.0), sub), ("4", _rot_x(180.0), (10.0, -4.0, 10.0), "3024")],
            "a plate turned over, its stud pressed onto the solid top of the palm-top "
            "quarter %s at its pin: the pin is male, there is no socket there." % sub,
            "%s.dat places stud3a.dat at (10,0,10) with Y scale 5 (line %s: 1 16 10 0 10 1 0 0 "
            "0 5 0 0 0 1 stud3a.dat): the solid underside pin, y 0 to 20, which 2566's own "
            "shadow declares as M R 4 20. The quarter's top face is the 1-4ndis at y 0. 3024 "
            "turned 180 about X at (10,-4,10) has its stud pointing down, spanning y -4 to 0: "
            "its tip on that face above the pin. stud3a is a male pin primitive, so no female is "
            "derived from it and the subpart carries no snap at all; an earlier release candidate derived a "
            "verified F R 6 20 there, spanning y 0 to -20, and the stud met it by 4."
            % (sub.replace("\\", "/"), "17" if sub.endswith("s01") and "bs" not in sub else "16"),
        ))

    # a verified pair at exactly OVERLAP_MIN on a tilted axis,
    # where the 4-decimal rounding of an earlier release candidate moved the socket 3.2e-5 LDU
    # deeper along its own axis, so the JSON lane refused what conn.py met.
    # (10679's tilted socket, the verifier's example, rounds the other way
    # for a stud entering at its mouth, so it met in both lanes and could
    # not fail on the old data; it is in the parity test instead.)
    bore = conn.points("13608")[1]
    ab = conn._axis(bore.R)
    pin = conn.points("3710")[1]
    rpin = _align(conn._axis(pin.R), ab)
    wpin = ldraw._app(rpin, pin.pos)
    ppin = tuple(bore.pos[n] - 3.0 * ab[n] - wpin[n] for n in range(3))
    out.append(_pair_case(
        "tilted_hollow_stud_bore_at_exactly_1_0_meets",
        [("4", I3, (0.0, 0.0, 0.0), "13608"), ("4", rpin, ppin, "3710")],
        "a 1x4 plate's middle underside pin 1.0 LDU into the bore of 13608's hollow stud, "
        "whose axis is tilted 18 degrees: meets, from the JSON exactly as from LDraw.",
        "13608.dat line 17 references s/87993s01.dat, whose line 12 places stud2.dat at "
        "(0,-22.147,-23.477), matrix 0 0 1 0.95106 0.30902 0 -0.30902 0.95106 0; stud2's shadow "
        "line 10 declares the bore F R 4 4 (id studO) at (0,-4,0), axis local +Y, so snap 1 is "
        "at (0, %r, %r), axis (0, 0.30902, 0.95106) (normalised), its mouth at the stud's top "
        "and 4 LDU deep. 3710's snap 1 is its middle underside pin, M R 4 4 (id stud3) at "
        "(0,4,0), axis +Y. 3710 is turned about X so that axis is the bore's, the pin's base 3 "
        "LDU before the mouth: the pin spans [-3, 1] against the bore's [0, 4], overlap exactly "
        "1.0, across 0, R 4 in R 4. Its other pins and sockets are 10 LDU or more across from "
        "any snap of 13608. an earlier release candidate's 4-decimal position moved the bore 3.2e-5 deeper, overlap "
        "0.99997: the JSON lane refused." % (bore.pos[1], bore.pos[2]),
    ))

    # ------------------------------------------------------------------
    # one vector per clause no vector pinned before. Each fails
    # on a reader with that clause flipped (tests/test_conn_release.py
    # flips each one in the checker and names the vector that catches it).
    # ------------------------------------------------------------------
    for label, roll, verdict in (("0_degrees_meets_step90", 0.0, "meets, step90"),
                                 ("45_degrees_refused", 45.0, "refused")):
        out.append(_pair_case(
            "axle_through_2825_section_tie_" + label,
            [("4", I3, (0.0, 0.0, 0.0), "2825"),
             ("4", ldraw._mul(_rot_y(roll), _rot_z(90.0)), (0.0, 0.0, 0.0), "3705")],
            "the section tie (rules 1.1 step 6): an axle through 2825's boss hole, whose "
            "two sections both fit it with equal overlap; the first fitting pair in secs order "
            "wins, A in A, so the roll decides (%s)." % verdict,
            "2825's shadow line 14 gives snap 3: F [A 6 10, R 6 10] centred at (0,0,0), axis -Y: the A "
            "section spans y 10 to 0, the R section 0 to -10. 3705 (shadow line 8, M A 6 80 "
            "centred, axis local +X) turned 90 about Z has axis +Y and spans y -40 to 40, "
            "through both. A fits A (radius 6 = 6) with overlap 10; A fits R (an axle turns in a "
            "round hole) with overlap 10: a tie, and the first pair in (female section, male "
            "section) order is kept, A in A. Its roll then is %s degrees about the axis: %s. "
            "Both set slide: reach 10 - 1 = 9. With the last pair kept instead (R), the answer "
            "would be free at 0 and a meet at 45. Snaps 0 to 2 are 20 LDU or more across."
            % (int(roll), verdict),
        ))

    # the same tie under a raw 90-degree frame, the axle's end
    # flush with the liftarm's A-side face: the A overlap computes as
    # 9.999999999999996 and the R overlap as 10.0, so a strict `>` let the
    # rounding pick R. Within EPS_LEN the first pair (A) wins.
    gz = _rot_z(90.0)
    p25 = (13.7, 7.1, 3.3)
    boss = conn.points("2825")[3]
    wb = ldraw._app(gz, boss.pos)
    wbp = tuple(wb[n] + p25[n] for n in range(3))
    bax = conn._axis(ldraw._mul(gz, boss.R))
    pax = tuple(wbp[n] + 30.0 * bax[n] for n in range(3))
    out.append(_pair_case(
        "axle_through_2825_tie_within_eps_turned_frame_step90",
        [("4", gz, p25, "2825"), ("4", ldraw._mul(gz, _rot_z(90.0)), pax, "3705")],
        "the 2825 section tie under a raw turned frame, where the two equal overlaps "
        "differ by rounding: a tie within EPS_LEN keeps the first pair (A in A), step90.",
        "2825 turned 90 about Z (cos 90 carried raw) at (13.7,7.1,3.3): its boss snap 3, F [A 6 "
        "10, R 6 10] centred (shadow line 14), has the A section on [-10, 0] and the R section on "
        "[0, 10] along its axis. 3705 (M A 6 80 centred) under the same frame, then turned 90 "
        "about Z, is coaxial, its centre 30 along that axis: it spans [-10, 70], its end flush with "
        "the boss's A-side face, and fills both sections, 10 each. In floats the A overlap reads "
        "9.999999999999996 and the R overlap 10.0; within EPS_LEN that is a tie, so A in A wins: "
        "step90, slide [-9, 9] (8.999999999999996 in floats, from the A overlap). A strict "
        "comparison would pick R: free.",
    ))

    # the slide clamp at 0. The overlap is 0.9999995, under 1.0
    # but within EPS_LEN, so the pair meets; o - OVERLAP_MIN is -5e-7, and
    # only the clamp keeps the range from being inverted.
    out.append(_pair_case(
        "axle_end_just_under_1_0_in_axle_hole_slide_clamped",
        [("4", I3, (0.0, 0.0, 0.0), "32054"), ("4", I3, (-69.0000005, 0.0, 0.0), "3705")],
        "an axle entering 32054's axle hole by 0.9999995 LDU, within EPS_LEN of "
        "OVERLAP_MIN: meets, and its slide range is clamped to [0, 0], never inverted.",
        "32054's shadow line 11: F A 6 20 at (-30,0,0), axis +X, spanning x -30 to -10, slide. "
        "3705 (shadow line 8, M A 6 80 centred, slide, same ori) at x -69.0000005 spans "
        "-109.0000005 to -29.0000005: overlap 0.9999995 >= OVERLAP_MIN - EPS_LEN, A in A at "
        "radius 6, roll 0: meets, step90. Slide: o - OVERLAP_MIN = -5e-7, clamped at 0: [0, 0]. "
        "Without the clamp the range would read [5e-7, -5e-7], inverted.",
    ))

    # The axle-radius
    # clause moves from a Duplo gear (6529) to System parts.
    out.append(_pair_case(
        "thin_shaft_in_technic_bush_axle_hole_refused",
        [("4", I3, (0.0, 0.0, 0.0), "3713"), ("4", _rot_y(90.0), (0.0, 0.0, 30.0), "457")],
        "axle radius (rules 1.2): the thin A 4 shaft of a Maxifig oar (457) through a "
        "Technic bush's axle hole (A 6): an axle fits an axle hole of its own radius only, "
        "refused.",
        "3713.dat line 17 places bush.dat, whose line 20 places bush0.dat; bush0.dat line 17 "
        "places bush0a.dat, whose line 12 "
        "places axlehol5.dat at (0,0,-10), matrix 0 0 -1 -1 0 0 0 20 0 (Y scale 20 along +Z); "
        "the shadow's axlehol5.dat line 12, F A 6 1 (id axleHole, slide, pos (0,1,0), scale "
        "YOnly), becomes 3713's one snap, F A 6 20 at (0,0,10), axis -Z, spanning z 10 to -10. "
        "457's shadow line 8 declares M A 4 60 slide at (-1,0,0), ori 0 -1 0 1 0 0 0 0 1 (axis "
        "+X). Turned 90 about Y the axis is -Z; at (0,0,30) the shaft spans z 31 to -29: overlap "
        "20, across 0, A in A, but |4 - 6| = 2 > RADIUS_TOL: refused. Without the radius check it "
        "would meet. Neither shape carries a group.",
    ))

    out.append(_pair_case(
        "axle_through_3262_two_coaxial_edges_most_constrained",
        [("4", I3, (0.0, 0.0, 0.0), "3262"), ("4", _rot_z(90.0), (0.0, 24.0, 0.0), "3705")],
        "part-pair freedom (rules 3): an axle up through a dome cylinder's round bottom "
        "socket and on through its axle hole: two coaxial edges that disagree; the most "
        "constrained answer wins.",
        "s/3262s01.dat line 22 places axl3hol8.dat at (0,4,0) with Y scale 15; its shadow's "
        "F A 6 1 (id axleHole3, slide, pos (0,1,0), scale YOnly) becomes snap 1, F A 6 15 at "
        "(0,19,0), axis -Y, spanning y 19 to 4. 3262's shadow line 8 gives snap 2, F R 6 5 at "
        "(0,24,0), axis -Y, spanning y 24 to 19 (no slide). 3705 (M A 6 "
        "80 centred, slide) turned 90 about Z at (0,24,0) spans y -16 to 64, through both. Their "
        "spans only touch at y 19, so they are two contacts, two edges. Snap 1: A in A, overlap "
        "15, step90, slide [-14, 14]. Snap 2: A in R, overlap 5, free, slide [-4, 4]. The pair: "
        "step90 (over free), slide the intersection [-4, 4]. The first edge's own answer would "
        "be step90 [-14, 14]. The four R 6 4 sockets at x, z +-10 are 14 LDU across.",
    ))

    out.append(_pair_case(
        "door_in_wrong_frame_female_teeth_collide",
        [("4", I3, (0.0, 0.0, 0.0), "4071"), ("4", I3, (-49.0, 14.0, -14.0), "80683")],
        "fingers (rules 1.4): a 1x3x6 door (80683) hung in a 2x6x7 frame's hinge (4071): "
        "the door's end teeth are female, and so is the frame's whole hinge; refused.",
        "4071's shadow: FGR group door, genderOfs F, seq 152 at (-49,84,-14), axis -Y: one F "
        "segment -76 to 76 about it. 80683's shadow: FGR group door, genderOfs F, seq 2 132 2 "
        "at (0,70,0), axis -Y: F -68..-66, M -66..66, F 66..68. 80683 at (-49,14,-14) puts its "
        "comb centre on the frame's. The M 132 meets the frame's F by 132, but each F end tooth "
        "overlaps the frame's F by 2, more than FGR_TOUCH: a same-gender collision refuses the "
        "pair. A reader that refused only M against M would sum 136 and meet.",
    ))

    out.append(_pair_case(
        "finger_hinge_teeth_touching_0_01_meets",
        [("4", I3, (0.0, 0.0, 0.0), "44301b"), ("4", I3, (0.0, 0.0, 0.01), "44302")],
        "the hinge-teeth touching allowance (FGR_TOUCH): the click-hinge pair with 44302 "
        "shifted 0.01 LDU along the hinge axis: two male teeth overlap by 0.01, which is "
        "touching, not a collision; meets.",
        "the finger_hinge_real_position pair (44302a M -8..-4, F -4..4, M 4..8 against 44301b M "
        "-4..4, both at (30,2,0), axis +Z) with 44302 moved +0.01 along Z: 44302a's first M "
        "reads -7.99..-3.99 and overlaps 44301b's M by 0.01, at FGR_TOUCH, so it is ignored; "
        "its second M (4.01..8.01) misses; its F (-3.99..4.01) meets 44301b's M by 7.99. "
        "Without the allowance the 0.01 M against M would refuse.",
    ))

    out.append(_model_case(
        "submodel_jumper_and_tube_model",
        [
            ("4", I3, (0.0, 0.0, 0.0), "3020"),
            ("4", I3, (0.0, 8.0, 0.0), "3024"),
            ("4", I3, (200.0, 0.0, 0.0), "3022"),
            ("4", I3, (200.0, 8.0, 0.0), "15573"),
            ("4", I3, (400.0, 0.0, 0.0), "3001"),
            ("4", _rot_y(180.0), (400.0, -24.0, 0.0), "sub.ldr"),
        ],
        "a 6-part model with a plate on a tube, a jumper at half offset, and a part placed "
        "through a submodel, the three clusters out of each other's reach.",
        "cluster 1: 3020.dat line 17 places stud4.dat at (0,4,0), Y flipped (tube y 4 to 8); "
        "the engine derives F R 6 4 there, and 3024 flush under the plate at y 8 puts its stud at 8 to "
        "4: 1 edge. cluster 2: 3022's S 16 (shadow line 10) at (200,8,0) takes 15573's stud: 1 "
        "edge. cluster 3: a 3001 at (400,0,0) and a second 3001 that the engine reads through a "
        "submodel referenced at (400,-24,0) turned 180 about Y; the JSON carries only its "
        "composed world placement. A 2x4's stud grid is symmetric under that "
        "turn: 8 edges. 200 LDU between clusters: 10 edges.",
        submodels={"sub.ldr": [("4", I3, (0.0, 0.0, 0.0), "3001")]},
    ))

    # the pin seated in both beams, centre on the shared face.
    out.append(_model_case(
        "technic_pin_joins_two_beams",
        [
            ("4", I3, (0.0, 0.0, 0.0), "3700"),
            ("4", I3, (0.0, 0.0, -20.0), "3700"),
            ("4", _rot_y(-90.0), (0.0, 10.0, -10.0), "3673"),
        ],
        "a Technic pin joining two beams, its centre on their shared face.",
        "each 3700's connhole (shadow line 9, connhole.dat line 8) is centred on its own "
        "(0,10,0): beam 0 at the origin spans z -10 to 10 (R 6 -8 to 8), beam 1 at z -20 spans "
        "-30 to -10 (R 6 -28 to -12); the shared face is z -10. 3673 turned -90 about Y (axis +Z) "
        "at (0,10,-10): its R 6 sections at z -28 to -12 and -8 to 8, one in each beam, 16 LDU "
        "each: 2 edges (0-2, 1-2). The beams sit face to face, no snap of one reaching the other.",
    ))

    out.append(_model_case(
        "coaxial_duplicate_socket_collapses_to_one_edge",
        [
            ("4", I3, (0.0, 0.0, 0.0), "3062b"),
            ("4", I3, (0.0, -8.0, 0.0), "3024"),
            ("4", I3, (0.0, 24.0, 0.0), "3024"),
        ],
        "one contact, one edge, through the release JSON; the tie goes to the lower snap id.",
        "s/3062bs01.dat line 24 places stud4od.dat at (0,4,0) with Y scale -5: F R 6 20 (id "
        "aStud) spanning y 4 to 24 (3062b snap 1); 3062b's shadow line 9 declares F [R 6 20, R 4 "
        "8] at (0,24,0), axis up, over the same cavity (snap 2). A stud pushed flush at y 24 "
        "spans 24 to 20 and overlaps each by 4.0: one contact, and the tie keeps snap 1. Part 1 "
        "on the top hollow stud (s/3062bs01.dat line 18, stud2a at the origin): 1 edge. 2 edges.",
    ))
    # the same, parts listed in the reverse order.
    out.append(_model_case(
        "coaxial_duplicate_socket_reverse_order",
        [
            ("4", I3, (0.0, 24.0, 0.0), "3024"),
            ("4", I3, (0.0, -8.0, 0.0), "3024"),
            ("4", I3, (0.0, 0.0, 0.0), "3062b"),
        ],
        "the coaxial-duplicate model with its parts listed in the reverse order; the kept "
        "female is still 3062b's snap 1.",
        "the same three placements as coaxial_duplicate_socket_collapses_to_one_edge, listed "
        "3024 (under), 3024 (on top), 3062b: the stud of part 0 overlaps 3062b's snaps 1 and 2 "
        "by 4.0 each; ties go to the lower snap id, so the edge is (0, stud) to (2, 1), and part "
        "1 gives its ordinary edge to 3062b's top stud: 2 edges.",
    ))

    # 0.1.1: the three contacts v0.1.0 missed, each on public parts, placed by hand.
    out.append(_pair_case(
        "plate_on_6141_derived_stud",
        [("4", I3, (0.0, 0.0, 0.0), "6141"), ("4", I3, (0.0, -8.0, 0.0), "3024")],
        "0.1.1: a 1x1 plate on a 1x1 round plate. 6141's stud is a derived snap of its own "
        "(verified) beside its unverified composite; the plate's socket meets both.",
        "6141.dat line 27 places stud.dat at the origin (R 6, y 0 to -4). 6141's shadow line 9 "
        "SNAP_CLEARs the inherited studC and line 11 declares M [R 10 3, R 6 4] slide at (0,3,0), "
        "axis -Y: R 10 y 3 to 0, R 6 y 0 to -4, the second section exactly on stud.dat. The engine "
        "derives M R 6 4 at the origin (snap 3). 3024's shadow line 8 declares F S 6 4 at "
        "(0,8,0), y 8 to 4; 3024 at y -8 puts it at 0 to -4: S 6 takes R 6, overlap 4 with the "
        "derived stud and with the composite's R 6 section (its R 10 is 4 LDU off S 6, refused). "
        "Two edges, one per male (males are never reduced); the part pair reads free, slide "
        "null (the derived stud has no slide).",
    ))

    out.append(_pair_case(
        "underside_pin_in_87087_side_stud_bore",
        [("4", I3, (0.0, 0.0, 0.0), "87087"), ("4", _rot_x(90.0), (0.0, 10.0, -18.0), "3710")],
        "0.1.1: a 1x4 plate's middle underside pin in 87087's hollow side stud; the part's own "
        "declared bore (at the stud's tip, pointing in) is now verified.",
        "87087.dat line 38 places stud2a.dat at (0,10,-10), matrix 1 0 0 0 0 1 0 1 0: the stud "
        "points -Z, z -10 to -14. 87087's shadow line 9 declares F R 4 20 at (0,10,-14), ori 1 0 "
        "0 0 0 1 0 -1 0: axis +Z, z -14 to 6, its mouth at the stud's tip, where stud2.dat's own "
        "bore sits (snap 3, verified by rules.md 1.7 item 3). 3710 (s/3710s01.dat line 12, "
        "stug3-1x3.dat, Y flipped) carries M R 4 4 (id stud3) at (0,4,0), axis +Y. Turned 90 "
        "about X the pin axis is +Z; 3710 at (0,10,-18) puts the pin at (0,10,-14), z -14 to "
        "-10: R 4 in R 4, overlap 4. Its anti-studs (x +-10, +-30) sit 10 LDU or more across "
        "from the side stud.",
    ))

    out.append(_pair_case(
        "underside_pin_in_derived_hollow_stud_bore",
        [("4", I3, (0.0, 0.0, 0.0), "2453a"), ("4", I3, (0.0, -8.0, 0.0), "3710")],
        "0.1.1: a 1x4 plate half a stud off on a 1x1x5 brick's hollow stud: the pin enters the "
        "bore the engine derives from stud2a.dat (the part declares none).",
        "2453a.dat line 39 places stud2a.dat at the origin (y 0 to -4, bore R 4); its shadow "
        "(line 8) declares only F S 6 116 at (0,120,0), so the stud keeps stud2a's M R 6 4 (id "
        "studO) and the engine derives F R 4 4 at the tip (0,-4,0), axis +Y, y -4 to 0 (the last snap). "
        "3710's middle pin (s/3710s01.dat line 12: M R 4 4, id stud3, at (0,4,0), axis +Y) with "
        "3710 at (0,-8,0) spans y -4 to 0: R 4 in R 4, overlap 4. 3710's anti-studs at x +-10 and "
        "+-30 sit 10 LDU or more across from 2453a's stud.",
    ))

    # 4070's back opening ships as a vector (the contact is real, and the count is 2 to 3: a stud there
    # meets the derived S 6 12 and the composite channel alike, so this
    # case also depends on the one-contact-one-edge reduction). It pins the
    # snap id shift: the derived section is snap 3, the composite snap 4.
    # A model (three parts), listed last, so the checker reports it after
    # the two coaxial model vectors.
    out.append(_model_case(
        "stud_in_4070_back_opening",
        [("4", I3, (0.0, 0.0, 0.0), "4070"), ("4", _rot_x(90.0), (0.0, 10.0, 10.0), "3024"),
         ("4", I3, (0.0, -8.0, 0.0), "3024")],
        "0.1.1: a 1x1 plate's stud in 4070's back opening, another 1x1 plate on its top stud. The "
        "back edge is the derived S 6 12 (snap 3), which wins the tie against the composite "
        "channel (snap 4) by the lower id: 2 edges.",
        "4070.dat frames its back face z 10 with four quads (lines 64 to 67) leaving an opening "
        "x -6 to 6, y 4 to 16; side walls x +-6 (lines 89, 90, 93, 94), ceiling y 4 (line 39), "
        "front wall z -2 (lines 71 to 74): a 12 x 12 square socket 12 deep. 4070's shadow line 9 "
        "declares F [R 4 8, S 6 12] center slide at (0,10,0), ori 1 0 0 0 0 1 0 -1 0 (axis +Z): "
        "R 4 z -10 to -2, S 6 z -2 to 10. The engine derives F S 6 12 caps one at (0,10,10), axis -Z, "
        "z 10 to -2 (snap 3, before the composite, snap 4). 3024's stud is s/3024s01.dat line 19's "
        "stud.dat at the origin (R 6, y 0 to -4, snap 0). Turned 90 about X its axis is -Z; at "
        "(0,10,10) it spans z 10 to 6: R 6 in S 6, overlap 4 with snap 3 and with snap 4's S 6 "
        "section alike (its R 4 section is 2 LDU off), so one edge, the lower id; that plate's "
        "body (y 0 to 8) lies at z 10 to 18, behind the back face. The second 3024 at (0,-8,0): "
        "its shadow line 8, F S 6 4 at (0,8,0), spans y 0 to -4 over 4070.dat line 99's stud.dat "
        "at the origin (snap 0, y 0 to -4): overlap 4.",
    ))

    return out


def build_vectors():
    """`{"pairs": [...], "models": [...]}` -- the
    `vectors.json`. Runs the real matcher for every case (see module
    docstring); never hand-typed."""
    cases = _cases()
    pairs = [c for c in cases if c["kind"] == "pair"]
    models = [c for c in cases if c["kind"] == "model"]
    out = {"pairs": pairs, "models": models}
    if JOINS[0]:
        #: per word, placements the engine joins and refuses (conn_vectors_kinds)
        from . import conn_vectors_kinds
        out["joins"] = conn_vectors_kinds.build()
    return out


# the per-word vectors are part of every build; a test may turn them off to time the 0.1.x set alone
JOINS = [True]


if __name__ == "__main__":
    import json
    import sys
    json.dump(build_vectors(), sys.stdout, indent=2, sort_keys=True)
