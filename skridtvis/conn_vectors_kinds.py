# SPDX-License-Identifier: Apache-2.0
"""skridtvis/conn_vectors_kinds.py: test vectors per word for the 0.2.0 release.

For each of the seven connector words of rules.md section 6 (stud, bar, clip, pin, axle, hinge, ball) placements that the engine joins
and placements it refuses, with the engine's answer. Nothing below is a typed answer: every pose is made by the
engine's own join (`joint.resolve`, the code the `join` op runs) from a part pair and two card selectors, every
refusal is made from a good pose by a named change (off by a stud, pulled out, tilted, turned off its step,
blocked by solid, wrong gender), and every expected value is read back from the engine:

- `pairs`, `freedom`: `conn.graph` on the two placements (the release rule's meet rule; `freedom` is conn's, as pinned since
  0.1.0, which reads finger, gen and ball pairs as locked).
- `turn`: the join's turn rule for the pair (rules.md section 7): `joint.freedom` for cyl pairs (an axle in an
  axle hole, the mixed holes of an earlier version), free for a clip, a hinge's detents when either part is a click hinge
  (conn_kinds.CLICK_STEP), the gen row's `turns`, every way for a ball, `fixed` when the joints lie on more than one
  line.
- `holds`: the joint is read AND the solid test finds no solid inside solid between the two (`solid.overlap`
  under `solid.HIT_VOLUME`). The data alone cannot judge this one (the release carries no geometry, the release rule
  section 8): a reader checks `pairs`, `freedom` and `turn`, and a `holds: false` with pairs is the engine's
  word that the meshes refuse what the connectors allow.
- `held` (hinges only): a click hinge within 1 degree of a detent, read from the two finger rows' own frames.

The cases are part pairs chosen by hand (real LDraw numbers, never private designs); the hard ones real designers hit are in: a dome on a jumper's centre stud, the 3960 dish centred on four studs, a click hinge
at a detent and between two.
"""
import math

from . import conn, conn_kinds, joint, ldraw, solid
from .conn_vectors import _Run, _freedom_json, _num

I3 = ldraw.I3


def _mul(a, b):
    return tuple(sum(a[r * 3 + k] * b[k * 3 + c] for k in range(3)) for r in range(3) for c in range(3))


def _app(m, v):
    return tuple(m[r * 3] * v[0] + m[r * 3 + 1] * v[1] + m[r * 3 + 2] * v[2] for r in range(3))


def _axis_rot(u, deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    x, y, z = u
    C = 1.0 - c
    return (c + x * x * C, x * y * C - z * s, x * z * C + y * s,
            y * x * C + z * s, c + y * y * C, y * z * C - x * s,
            z * x * C - y * s, z * y * C + x * s, c + z * z * C)


def _perp(t):
    a = (1.0, 0.0, 0.0) if abs(t[0]) < 0.9 else (0.0, 0.0, 1.0)
    p = (t[1] * a[2] - t[2] * a[1], t[2] * a[0] - t[0] * a[2], t[0] * a[1] - t[1] * a[0])
    n = math.sqrt(sum(x * x for x in p))
    return tuple(x / n for x in p)


def _clean(v):
    return tuple(0.0 if abs(x) < 1e-9 else round(x, 9) for x in v)


class Spec:
    """One good join: host (placed at the origin, turned by host_R), its connector, the guest, its connector,
    the angle (and tilt/swing for a ball)."""

    def __init__(self, name, host, its, guest, mine, angle=0.0, note="", tilt=0.0, swing=0.0, slide=None,
                 flip=None):
        self.name, self.host, self.its, self.guest, self.mine = name, host, its, guest, mine
        self.angle, self.note, self.tilt, self.swing, self.slide, self.flip = angle, note, tilt, swing, slide, flip

    def resolve(self, angle=None):
        return joint.resolve(self.host, ((0.0, 0.0, 0.0), I3), self.its, [(self.guest, (0.0, 0.0, 0.0), I3)], 0,
                             self.mine, self.angle if angle is None else angle, self.slide, self.flip,
                             self.tilt, self.swing)


def _same_line(edges):
    a0 = conn._axis(edges[0][3].R)
    p0 = edges[0][3].pos
    for e in edges[1:]:
        for c in (e[3], e[4]):
            a = conn._axis(c.R)
            if abs(abs(sum(a[k] * a0[k] for k in range(3))) - 1.0) > 1e-3:
                return False
            _al, ac = conn._along_across(p0, c.pos, a0)
            if ac > 0.5 + 1e-6:
                return False
    return True


def _finger_turn_deg(ca, cb):
    """The relative turn of two finger rows about their shared axis, in degrees [0, 360): the angle from row a's
    local X axis to row b's, right-handed about row a's axis (its local -Y), both in the world."""
    t = conn._axis(ca.R)
    xa = (ca.R[0], ca.R[3], ca.R[6])
    xb = (cb.R[0], cb.R[3], cb.R[6])

    def proj(v):
        d = sum(v[k] * t[k] for k in range(3))
        w = tuple(v[k] - d * t[k] for k in range(3))
        n = math.sqrt(sum(x * x for x in w)) or 1.0
        return tuple(x / n for x in w)
    xa, xb = proj(xa), proj(xb)
    cr = (xa[1] * xb[2] - xa[2] * xb[1], xa[2] * xb[0] - xa[0] * xb[2], xa[0] * xb[1] - xa[1] * xb[0])
    s = sum(cr[k] * t[k] for k in range(3))
    c = sum(xa[k] * xb[k] for k in range(3))
    return math.degrees(math.atan2(s, c)) % 360.0


def pair_turn(parts, edges):
    """The join's turn rule for the edges between part 0 and part 1 (rules.md section 7). `parts` the two
    canonical part names."""
    if not edges:
        return None
    if len(edges) > 1 and not _same_line(edges):
        return {"rule": "fixed"}
    kinds = {edges[0][3].kind, edges[0][4].kind}
    ek = edges[0][2]
    ca, cb = edges[0][3], edges[0][4]
    if ek == "four":
        return {"rule": "free", "about": "axis"}
    if kinds == {"cyl"}:
        step = any(joint.freedom(e[3], e[4]).get("rotate") == "step90" for e in edges)
        return {"rule": "steps", "about": "axis", "step": 90.0} if step else {"rule": "free", "about": "axis"}
    if kinds == {"cyl", "clip"}:
        return {"rule": "free", "about": "axis"}
    if kinds == {"finger"}:
        if any(conn_kinds.is_click_part(p) for p in parts):
            return {"rule": "detents", "about": "axis", "step": conn_kinds.CLICK_STEP,
                    "held_within": conn_kinds.CLICK_HELD_WITHIN}
        return {"rule": "free", "about": "axis"}
    if kinds == {"sph"} or (kinds == {"gen"} and (joint._is_ball(ca) or joint._is_ball(cb))):
        return {"rule": "ball", "about": "point"}
    if kinds == {"gen"}:
        s = ca if ca.turns else (cb if cb.turns else None)
        if s is not None:
            return {"rule": "turns", "about": "axis", "turns": [[_num(v) for v in t] for t in s.turns]}
        return {"rule": "free", "about": "axis"}
    return {"rule": "free", "about": "axis"}


def _case(word, name, host, host_pose, guest, guest_pose, why, derivation):
    """Run the engine on one placement and write the vector."""
    entries = [("16", host_pose[1], host_pose[0], host), ("16", guest_pose[1], guest_pose[0], guest)]
    run = _Run(entries)
    try:
        edges = [e for e in run.graph.edges if {e[0], e[1]} == {0, 1}]
        parts = [ldraw.canonical(host), ldraw.canonical(guest)]
        if edges:
            pairs = [[[i, run.snap_id(i, ci)], [j, run.snap_id(j, cj)]] for (i, j, _k, ci, cj) in edges]
            for n, e in enumerate(edges):
                if e[2] == "four":
                    pairs[n] = _four_lowest(run, e, pairs[n])
            freedom = _freedom_json(run.graph.freedom(0, 1))
        else:
            pairs = freedom = None
        turn = pair_turn(parts, edges)
        ps = run.parts
        vol = solid.overlap(ps[0].part, ps[0].pos, ps[0].R, ps[1].part, ps[1].pos, ps[1].R)
        # a tyre on its rim: the seated pair's own allowance (rules.md 1.10), only while its seat joins it here
        allow = joint.seat_allowance(ps[0].part, ps[0].pos, ps[0].R, ps[1].part, ps[1].pos, ps[1].R) if edges else 0.0
        holds = bool(edges) and (vol < solid.HIT_VOLUME or (allow > 0.0 and vol <= allow + 1e-6))
        if edges and not holds:
            why += f" (the connectors still meet; the solid test refuses: {vol:g} LDU^3 solid in solid)"
        expect = {"pairs": pairs, "freedom": freedom, "turn": turn, "holds": holds,
                  "solid_ldu3": round(float(vol), 1), "reason": why, "derivation": derivation}
        fing = [e for e in edges if e[3].kind == "finger"]
        if fing and turn and turn.get("rule") == "detents":
            d = _finger_turn_deg(fing[0][3], fing[0][4])
            k = round(d / conn_kinds.CLICK_STEP)
            off = d - k * conn_kinds.CLICK_STEP
            expect["held"] = abs(off) <= conn_kinds.CLICK_HELD_WITHIN
            expect["finger_turn_deg"] = round(d, 6)
        return {"name": name, "kind": "pair", "word": word, "join": holds,
                "placements": run.placements(), "expect": expect}
    finally:
        run.close()


def _four_lowest(run, e, pair):
    """rules.md 1.9 writes a four edge with the lowest snap id of the four studs (conn's graph names whichever its
    spatial hash met first, which a reader cannot reproduce): the studs of the stud side that stand round the
    antistud by the rule, the lowest id."""
    (i, pi), (j, pj) = pair
    ci, cj = e[3], e[4]
    if ci.gender == "F":
        fem, side, k = ci, j, 1
    else:
        fem, side, k = cj, i, 0
    ax = conn._axis(fem.R)
    ids = []
    for n, c in enumerate(conn.world(run.parts[side], model=run.model)):
        if c.gender != "M" or not conn._stud_like(c) or not conn._axes_aligned(fem.R, c.R):
            continue
        sa = conn._axis(c.R)
        if sum(ax[q] * sa[q] for q in range(3)) < 0:
            continue
        al, ac = conn._along_across(fem.pos, c.pos, ax)
        if al <= conn.FOUR_TOL and abs(ac - conn.FOUR_DIAG) <= conn.FOUR_TOL:
            ids.append(n)
    out = [list(pair[0]), list(pair[1])]
    if ids:
        out[k] = [side, min(ids)]
    return out


def good(word, s, angle=None):
    r = s.resolve(angle)
    a = s.angle if angle is None else angle
    deriv = (f"engine: join {s.guest} '{s.mine}' on {s.host} '{s.its}' at angle {a:g}"
             + (f", tilt {s.tilt:g}, swing {s.swing:g}" if (s.tilt or s.swing) else "") + " (joint.resolve)")
    return r, _case(word, s.name if angle is None else f"{s.name}_at_{a:g}", s.host, ((0.0, 0.0, 0.0), I3),
                    s.guest, (r["pos"], r["R"]), s.note or f"{word}: {s.guest} on {s.host}", deriv)


def variant(word, s, how, r=None):
    """A refusal made from the good pose of `s` by one named change."""
    r = r or s.resolve()
    P, R, t, pt = r["pos"], r["R"], r["axis"], r["point"]
    hp = ((0.0, 0.0, 0.0), I3)
    if how == "off_stud":
        d = _perp(t)
        pos = _clean(tuple(P[k] + 20.0 * d[k] for k in range(3)))
        return _case(word, f"{s.name}_off_by_a_stud", s.host, hp, s.guest, (pos, R),
                     f"{word}: the good pose of {s.name} moved 20 LDU (a stud) across the joint axis",
                     "engine: the good pose (joint.resolve) translated 20 LDU perpendicular to the joint axis")
    if how == "pulled_out":
        for d in (4.0, 6.0, 8.0, 12.0, 16.0, 24.0, 32.0, 48.0):
            pos = _clean(tuple(P[k] + d * t[k] for k in range(3)))
            c = _case(word, f"{s.name}_pulled_out_{d:g}", s.host, hp, s.guest, (pos, R),
                      f"{word}: the good pose of {s.name} pulled {d:g} LDU out along the joint axis (wrong depth)",
                      f"engine: the good pose translated {d:g} LDU along the host connector's outward axis; the "
                      f"first of 4, 6, 8, 12, 16, 24, 32, 48 LDU the engine reads as no joint")
            if not c["expect"]["pairs"]:
                return c
        return None
    if how == "tilted":
        u = _perp(t)
        Rx = _axis_rot(u, 30.0)
        R2 = _clean(_mul(Rx, R))
        d = _app(Rx, tuple(P[k] - pt[k] for k in range(3)))
        pos = _clean(tuple(pt[k] + d[k] for k in range(3)))
        return _case(word, f"{s.name}_tilted_30", s.host, hp, s.guest, (pos, R2),
                     f"{word}: the good pose of {s.name} tilted 30 degrees about a line across the joint point "
                     f"(wrong angle: the axes no longer line up)",
                     "engine: the good pose turned 30 degrees about an axis perpendicular to the joint axis "
                     "through the joint point")
    if how == "turned_off_step":
        Rx = _axis_rot(t, 45.0)
        R2 = _clean(_mul(Rx, R))
        d = _app(Rx, tuple(P[k] - pt[k] for k in range(3)))
        pos = _clean(tuple(pt[k] + d[k] for k in range(3)))
        return _case(word, f"{s.name}_turned_45", s.host, hp, s.guest, (pos, R2),
                     f"{word}: the good pose of {s.name} turned 45 degrees about the joint axis (off a 90 degree "
                     f"step, or off the turns the sets use)",
                     "engine: the good pose turned 45 degrees about the joint axis through the joint point")
    if how == "blocked":
        rot = 90 if (r.get("freedom") or {}).get("rotate") == "step90" else 15
        for a in range(0, 360, rot):
            try:
                rb = s.resolve(float(a))
            except joint.JoinError:
                continue
            if rb["host_overlap"] >= solid.HIT_VOLUME:
                c = _case(word, f"{s.name}_blocked_at_{a}", s.host, hp, s.guest, (rb["pos"], rb["R"]),
                          f"{word}: {s.guest} on {s.host} at angle {a}: the connectors meet but the part runs "
                          f"into its host (blocked by solid)",
                          f"engine: join at angle {a} (joint.resolve), the first angle in {rot} degree steps whose "
                          f"pose the solid test refuses")
                if c["expect"]["pairs"] and not c["expect"]["holds"]:
                    return c
        return None
    raise ValueError(how)


def wrong_gender(word, name, host, its, guest, mine, why):
    """Two connectors of the same gender (or two that never mate) put point on point, axes on one line, by the
    engine's own mount (joint.mount), with no confirmation asked."""
    hrow = joint.select(host, its, "its")
    mrow = joint.select(guest, mine, "mine")
    cands = joint.mount(((0.0, 0.0, 0.0), I3), host, hrow, guest, (0.0, 0.0, 0.0), I3, mrow, 0.0, 0.0, None)
    got = None
    for (_f, Rb, pos, _pt, _t) in cands:
        # of the two ways along the line, the one where no other pair of connectors happens to meet (a copy of a
        # plate turned over onto itself would meet stud to antistud, which says nothing about these two)
        c = _case(word, name, host, ((0.0, 0.0, 0.0), I3), guest, (_clean(pos), _clean(Rb)), why,
                  f"engine: joint.mount puts {guest} '{mine}' on {host} '{its}' point to point, axes on one "
                  f"line, flip {str(_f).lower()}; nothing confirmed")
        if got is None or (got["expect"]["pairs"] and not c["expect"]["pairs"]):
            got = c
    return got


# ---------------------------------------------------------------------------
# The specs, by word (part pairs chosen by hand; poses and answers from the engine).
# ---------------------------------------------------------------------------

SPECS = {
    "stud": [
        Spec("stud_brick_on_brick", "3005", "stud top #0", "3005", "antistud bottom #0"),
        Spec("stud_plate_on_one_stud_turned_30", "3001", "stud top #3", "3024", "antistud bottom #0", 30.0),
        Spec("stud_plate_on_headlight_side_stud", "4070", "stud -z #0", "3024", "antistud bottom #0"),
        Spec("stud_dome_on_jumper_centre_stud", "18674", "stud top #0", "24947", "tube top #0", 0.0,
             "stud: the inverted dome 24947 on the 2 x 2 round jumper's centre stud (a duck's head)", flip=None),
        Spec("stud_dish_3960_centred_on_four_studs", "87081", "between #2", "3960", "antistud", 0.0,
             "stud: the 4 x 4 dish 3960 centred on the four middle studs of a 4 x 4 round brick"),
        Spec("stud_dome_86500_on_round_plate", "60474", "stud top #0", "86500", "antistud #4", 0.0,
             "stud: the smooth dome 86500 on a 4 x 4 round plate, by its lip's patch antistuds"),
        Spec("stud_cone_on_plate", "3020", "stud top #0", "4589", "antistud bottom #0", 0.0,
             "stud: the 1 x 1 cone's open bottom on a stud"),
    ],
    "bar": [
        Spec("bar_in_open_stud_85861", "85861", "barhole top #0", "30374", "bar bottom #0", 0.0,
             "bar: a bar standing in the open stud of 85861"),
        Spec("bar_in_jumper_hollow_stud", "3794b", "barhole top #0", "30374", "bar bottom #0"),
        Spec("bar_in_2x2_jumper_hollow_stud", "87580", "barhole top #0", "30374", "bar bottom #0"),
        Spec("bar_in_technic_brick_top", "3894", "barhole top #0", "30374", "bar bottom #0"),
        Spec("bar_in_clip_light_hole", "4081b", "barhole +x #0", "30374", "bar bottom #0"),
        Spec("bar_in_plate_with_holes", "2817", "barhole top #0", "30374", "bar bottom #0"),
        Spec("bar_in_bracket_hole", "99780", "barhole -z #0", "30374", "bar bottom #0"),
    ],
    "clip": [
        Spec("clip_61252_on_bar", "61252", "clip -x #0", "30374", "bar bottom #0", 30.0),
        Spec("clip_6019_on_bar", "6019", "clip", "30374", "bar bottom #0"),
        Spec("clip_4085c_on_bar", "4085c", "clip", "30374", "bar bottom #0", 90.0),
        Spec("clip_tile_15712_on_bar", "15712", "clip", "30374", "bar bottom #0"),
        Spec("clip_tile_2555_on_bar", "2555", "clip", "30374", "bar bottom #0"),
        Spec("clip_60470b_on_bar", "60470b", "clip -x #0", "30374", "bar bottom #0"),
        Spec("clip_handle_60478_in_63868", "60478", "bar -z #0", "63868", "clip -z #0", 45.0),
    ],
    "pin": [
        Spec("pin_3673_in_technic_brick", "3700", "pinhole -z #0", "3673", "pin +x #0"),
        Spec("pin_2780_in_technic_brick", "3700", "pinhole -z #0", "2780", "pin -x #0"),
        Spec("pin_2780_in_beam_3", "32523", "pinhole bottom #0", "2780", "pin +x #0"),
        Spec("pin_half_4274_in_beam_5", "32316", "pinhole bottom #0", "4274", "pin +x #0"),
        Spec("pin_long_6558_in_brick_1x6", "3894", "pinhole -z #0", "6558", "pin +x #0"),
        Spec("pin_2780_in_beam_7", "32524", "pinhole top #0", "2780", "pin -x #0", 60.0),
    ],
    "axle": [
        Spec("axle_in_bush", "3713", "axlehole +z #0", "32062", "axle +x #0"),
        Spec("axle_in_gear_hole_at_90", "3648b", "axlehole -z #0", "32062", "axle +x #0", 90.0),
        Spec("axle_in_cross_block", "6536", "axlehole -x #0", "3705", "axle +x #0"),
        Spec("axle_in_mixed_hole_4032a", "4032a", "axlehole bottom #0", "4519", "axle +x #0", 0.0,
             "axle: an axle in 4032a's round-then-cross hole holds in quarter turns"),
        Spec("axle_3_in_bush_at_180", "3713", "axlehole +z #0", "4519", "axle +x #0", 180.0),
        Spec("axle_in_round_pin_hole_turns_free", "3700", "pinhole -z #0", "32062", "axle +x #0", 30.0,
             "axle: an axle in a round pin hole turns freely (the axle word on a free joint)"),
    ],
    "hinge": [
        Spec("hinge_click_at_detent_67_5", "44301b", "hinge", "44302", "hinge", 67.5,
             "hinge: a click hinge at a detent (67.5 = 3 x 22.5): held"),
        Spec("hinge_click_between_detents_100", "44301b", "hinge", "44302", "hinge", 100.0,
             "hinge: a click hinge between detents (100): joined, not held"),
        Spec("hinge_click_at_detent_292_5", "44301b", "hinge", "44302", "hinge", 292.5),
        Spec("hinge_elbow_3937_3938", "3937", "hinge +x #0", "3938", "hinge +x #0", 45.0),
        Spec("hinge_plate_3639_3640_at_180", "3639", "hinge", "3640", "hinge", 180.0),
        Spec("hinge_plate_2429_2430_at_210", "2429", "hinge", "2430", "hinge", 210.0),
        Spec("hinge_roof_holder_4315_4213_at_120", "4315", "hinge", "4213", "hinge", 120.0),
    ],
    "ball": [
        Spec("ball_14417_in_socket_14704", "14704", "socket", "14417", "ball", 0.0),
        Spec("ball_tilted_20_swing_15", "14704", "socket", "14417", "ball", 0.0, tilt=20.0, swing=15.0),
        Spec("ball_in_socket_14418", "14418", "socket", "14417", "ball", 90.0),
        Spec("ball_in_socket_14419", "14419", "socket", "14417", "ball", 0.0),
        Spec("ball_14419_in_socket_14704", "14704", "socket", "14419", "ball", 0.0),
        Spec("ball_turned_180", "14704", "socket", "14417", "ball", 180.0),
    ],
}

# the change each good case's refusal is made by, cycled per word; a word whose joint never blocks or turns
# stepwise takes the next change that applies
VARIANTS = {
    "stud": ["off_stud", "pulled_out", "tilted", "blocked", "off_stud", "pulled_out", "tilted"],
    "bar": ["off_stud", "pulled_out", "tilted", "blocked", "off_stud", "pulled_out", "tilted"],
    "clip": ["off_stud", "pulled_out", "tilted", "blocked", "off_stud", "tilted", "blocked"],
    "pin": ["off_stud", "pulled_out", "tilted", "blocked", "off_stud", "pulled_out"],
    "axle": ["turned_off_step", "off_stud", "pulled_out", "tilted", "turned_off_step", "blocked"],
    "hinge": ["off_stud", "pulled_out", "tilted", "blocked", "off_stud", "tilted", "blocked"],
    "ball": ["off_stud", "pulled_out", "off_stud", "pulled_out", "off_stud", "pulled_out"],
}

GENDER = {
    "stud": ("stud_on_stud_wrong_gender", "3005", "stud top #0", "3005", "stud top #0",
             "stud: two studs tip to tip (wrong gender)"),
    "bar": ("bar_on_bar_wrong_gender", "30374", "bar bottom #0", "30374", "bar bottom #0",
            "bar: two bars end to end (wrong gender)"),
    "clip": ("clip_on_clip_wrong_gender", "61252", "clip -x #0", "61252", "clip -x #0",
             "clip: a clip on a clip (no bar between)"),
    "pin": ("pin_on_pin_wrong_gender", "2780", "pin +x #0", "2780", "pin +x #0",
            "pin: two pins end to end (wrong gender)"),
    "axle": ("axle_on_axle_wrong_gender", "32062", "axle +x #0", "32062", "axle +x #0",
             "axle: two axles end to end (wrong gender)"),
    "hinge": ("hinge_same_half_twice", "44301b", "hinge", "44301b", "hinge",
              "hinge: two of the same hinge half 44301b, fingers in the same places (they do not interleave)"),
    "ball": ("ball_on_ball_wrong_gender", "14417", "ball", "14417", "ball",
             "ball: a ball on a ball (wrong gender)"),
}

# hard refusals the designers hit, by hand-chosen pose, answered by the engine
EXTRA_BAD = {
    "stud": [("stud_plate_1x2_beside_jumper_stud", "18674", "stud top #0", "3023", "antistud bottom #0")],
}


def build():
    """[case]: every word's joins and refusals, the engine's answers."""
    out = []
    for word, specs in SPECS.items():
        goods = []
        for s in specs:
            try:
                r, c = good(word, s)
            except joint.JoinError as e:
                raise ValueError(f"{word} {s.name}: the engine refuses the good join: {e}") from None
            goods.append((s, r))
            out.append(c)
        cycle = VARIANTS[word]
        for i, (s, r) in enumerate(goods):
            how = cycle[i % len(cycle)]
            c = variant(word, s, how, r)
            for alt in ("pulled_out", "off_stud", "tilted"):
                if c is not None and not c["join"]:
                    break
                c = variant(word, s, alt, r)
            if c is not None:
                out.append(c)
        g = GENDER[word]
        out.append(wrong_gender(word, *g))
        for (name, host, its, guest, mine) in EXTRA_BAD.get(word, ()):
            out.append(_offside(word, name, host, its, guest, mine))
    return out


def _offside(word, name, host, its, guest, mine):
    """A guest seated on the host's stud with its connector one stud off: the guest's own `mine` row moved 20
    LDU along +x from the host's `its` point, the axis kept (the 1 x 2 plate beside a jumper's centre stud)."""
    s = Spec(name, host, its, guest, mine)
    r = s.resolve()
    pos = _clean(tuple(r["pos"][k] + (10.0 if k == 0 else 0.0) for k in range(3)))
    return _case(word, name, host, ((0.0, 0.0, 0.0), I3), guest, (pos, r["R"]),
                 f"{word}: {guest} beside the centre stud of {host}, 10 LDU off it: not held",
                 "engine: the good pose (joint.resolve) moved 10 LDU along x, onto the grid beside the stud")
