"""Joints that were nearly made: a free stud and a free stud hole of two parts that would join if they met, a little apart.

A stud joins its hole when the two lie within 0.01 stud = 0.2 LDU of each other along each axis, and stand within 0.08 degrees
(the library's tolerance). What is further off holds nothing, and looks the same in a picture.

The border, measured on 63 of our own files and on 117 recorded sets: between parts with no joint there, the misses lie at 0 to 3.25 LDU
and then from 4 LDU on. At 4 LDU begin places that are meant: half a plate, the thickness of a bracket, half a stud. So REACH lies
between the two. For the angle the same: up to 3 degrees, then from 9.

Where the move it names would push the part into another one, the line says so and into which; also where it would still overlap one that it overlaps now. Where the part holds to others, it names how many move with it:
a minifigure's leg is not to be pulled off its hips.

An axle or a pin beside its hole is said too, or one that ends too short to hold in it, but only between two loose groups. A bar beside a clip is not:
in 1,056 recorded sets such places are five times as many as for axles and pins together, most of them one habit of drawing wheels on their holder.

A PIN OFF ITS SEAT is said too, though it holds: half out of its hole, or pushed in too far, the pin joins by the library's rule, but the next part on it will
not meet. A pin with both ends in one hole gets one line, the shorter way; with its ends in two holes that pull it opposite ways each line names its end. Only for a pin 1 stud long in a hole 1 stud deep and in no other hole: of 25,800 such pins in 1,646 recorded sets all but 26 have their end flush with the hole's.

Silent about two parts that a clip, pin, bar or ball already joins (a stud beside that joint is where it belongs), and about every
stud and hole that is in use."""
import collections, itertools, math
import bricklayer as bl
from bricklayer.geometry.collision import _intersects, _world_bounds
from bricklayer.geometry.connections import connectors_mate
from . import interlock

JOIN, REACH, TILT = .2, 3.5, 5.0  # LDU, LDU, degrees
SEAT = 2.5  # LDU off its seat before a pin is named: up to 2, the thickness of its collar, files differ
STUDS, HOLES = {"stud", "open_stud"}, {"antistud", "tube", "post"}
INTO = {"axle": ("axle_hole", "pin_hole"), "pin": ("pin_hole",)}; GRIP = 4.0  # LDU: so far an axle or a pin must be in its hole to hold (the library's rule)
WORD = {"post": "bar end", "axle": "axle", "pin": "pin", "axle_hole": "axle hole", "pin_hole": "pin hole"}


def _ldu(p):
    v = p.to_stud_units()
    return (20 * float(v.x), 20 * float(v.y), 20 * float(v.z))


def in_order(part):
    """The part's connectors in a fixed order. The library keeps them as a set, whose order changes from run to run: of several equal places
    another one would then be named each time."""
    return sorted(part.connectors, key=lambda c: (c.type.name, tuple(round(v, 2) + 0. for v in _ldu(c.position)), tuple(round(v, 3) + 0. for v in _dir(c)), float(c.length)))


def _dir(c):
    return tuple(float(getattr(c.axis, k)) for k in "xyz")


def _fits(a, b):
    return b.type.name != "post" or a.type.name == "open_stud"  # a post goes into a hollow stud only


def _own_grid(part, hole, used):
    """Whether the part is held by another stud or hole from which this one does not stand whole half studs: then no place on the grid
    suits both, and the miss lies in the part's own data, not in where it was put."""
    for c in in_order(part):
        if c in used and c.type.name in STUDS | HOLES and abs(sum(x * y for x, y in zip(_dir(c), _dir(hole)))) > .999:
            if any(abs(v * 2 - round(v * 2)) > .02 for v in _local(part, c, hole)[:2]):
                return True
    return False


def _local(part, a, b):
    """From connector a to connector b of a part, in studs, in the part's own frame."""
    w = [(q - p) / 20 for p, q in zip(_ldu(a.position), _ldu(b.position))]; R = [[float(v) for v in r] for r in part.pose.rotation.entries]
    return [sum(R[i][k] * w[i] for i in range(3)) for k in range(3)]


def _hits(P, group, by, now):
    """The parts outside the group (numbers in P) that some part of it would run into when the whole group is moved by `by` LDU, and does not now;
    and those it overlaps now and would still overlap there."""
    d = bl.Position.from_stud_units([v / 20 for v in by]); t = bl.LegoBuild()
    for i in group:
        t.add_raw(P[i].content, bl.Pose(rotation=P[i].pose.rotation, translation=P[i].pose.translation + d))
    rest = sorted(set(range(len(P))) - set(group)); new = t.flattened_placements
    (lo, hi), (a, b) = now, _world_bounds([p.collision_body for p in new]); out, still = {}, {}
    for i, p, u, v in zip(group, new, a, b):
        for j in rest:
            if (lo[j] < v).all() and (u < hi[j]).all() and _intersects(p.collision_body, P[j].collision_body) and not interlock.explained(p, P[j]):
                (out if not _intersects(P[i].collision_body, P[j].collision_body) or interlock.explained(P[i], P[j]) else still)[j] = None
    return list(out), [j for j in still if j not in out]


def _rods(P, where):
    """(i, j, axle or pin of i, hole of j, way from the one to the other in LDU, degrees): those up to REACH beside the hole's line, or up to REACH too short to
    hold in it, the two parts in different groups."""
    holes = collections.defaultdict(list); rods = [(i, c) for i, p in enumerate(P) for c in in_order(p) if c.type.name in INTO]
    if not rods: return
    for j, p in enumerate(P):
        for h in in_order(p):
            if h.type.name in ("axle_hole", "pin_hole"): y = _ldu(h.position); holes[tuple(int(v // 40) for v in y)].append((j, h, y))
    for i, c in rods:
        x, u, long = _ldu(c.position), _dir(c), max(20 * float(c.length), GRIP); k = [int(v // 40) for v in x]; r = range(-int(long // 40) - 1, int(long // 40) + 2)
        for d in itertools.product(r, repeat=3):
            for j, h, y in holes.get((k[0] + d[0], k[1] + d[1], k[2] + d[2]), ()):
                if where[id(P[i])] == where[id(P[j])] or h.type.name not in INTO[c.type.name]: continue
                tilt = math.degrees(math.acos(min(1, abs(sum(a * b for a, b in zip(u, _dir(h)))))))
                if tilt > TILT: continue
                w = [b - a for a, b in zip(x, y)]; along = sum(a * b for a, b in zip(w, u)); side = [a - along * b for a, b in zip(w, u)]
                short = max(abs(along) + GRIP - long - max(20 * float(h.length), GRIP), 0)
                if math.hypot(*side) <= REACH and short <= REACH: yield i, j, c, h, [a + math.copysign(short, along) * b for a, b in zip(side, u)], tilt


def _seats(m, P):
    """A pin in its hole, but not as deep as it goes: entries for find(). At its seat the collar at the pin's foot, 2 LDU
    thick, lies in the sunk rim of the hole: the pin's middle is then 1 LDU past the hole's, away from the part's body."""
    at = {id(p): i for i, p in enumerate(P)}; out = []; near = collections.defaultdict(list)
    for i, j in m._mating.pairs: near[i].append(j); near[j].append(i)
    for i, p in enumerate(P):
        mine = []
        for c in in_order(p):
            if c.type.name != "pin" or abs(20 * float(c.length) - 9) > .01: continue
            holes = [(j, h) for j in sorted(near[i]) for h in in_order(P[j]) if h.type.name in ("pin_hole", "axle_hole") and connectors_mate(c, h)]
            if len(holes) != 1 or holes[0][1].type.name != "pin_hole" or abs(20 * float(holes[0][1].length) - 10) > .01: continue
            j, h = holes[0]; u = _dir(h); along = sum((a - b) * w for a, b, w in zip(_ldu(c.position), _ldu(h.position), u))
            lo, hi = (_ldu(v) for v in p.content.bounding_box); mid = _ldu(p.pose.apply(bl.Position.from_stud_units([(a + b) / 40 for a, b in zip(lo, hi)]))); body = sum((a - b) * w for a, b, w in zip(mid, _ldu(c.position), u))
            go = min((s - along for s in (1, -1) if abs(body) < 1 or s * body < 0), key=abs)
            if abs(go) > SEAT: mine.append({"seat": "in" if go * body > 0 else "out", "with": 0, "hits": [], "still": [], "move": p, "to": P[j], "by": tuple(go * w for w in u), "off": abs(go), "tilt": 0.0, "n": 1,
                                            "loose": False, "mine": c, "its": h, "own": False, "middle": None})
        # a pin with two ends, pushed in so far that both are in the one hole: each end asks for a seat of its own, the two ways lie opposite. The shorter one is named
        mine = [f for k, f in enumerate(mine) if not any(g is not f and g["its"] is f["its"] and (round(g["off"], 2), n) < (round(f["off"], 2), k) for n, g in enumerate(mine))]
        if any(sum(a * b for a, b in zip(f["by"], g["by"])) < 0 for f in mine for g in mine):  # its ends in two holes that ask for opposite ways: say which end is meant
            for f in mine: f["end"] = _ldu(f["mine"].position)
        out += mine
    return out


def find(m, groups):
    """[{"move": part, "to": part, "by": (x, y, z) in LDU that brings the stud and the hole together, "off": LDU, "tilt": degrees, "n": pairs with
    that same miss, "loose": True when the two are in different groups, "own": True when the part's own data is the cause, "with": how many other parts move with it,
    "middle": the part, when it would hold at both ends if set by its middle, "hits": parts it would then run into that it does not touch now, "still": parts it overlaps now and would overlap there too (both only where nothing is askew)}], nearest first.
    groups: the connected groups, lists of placements. One entry for two loose groups, one for two parts of one group."""
    P = list(m.flattened_placements); used = m._mating.connectors; where = {id(p): k for k, g in enumerate(groups) for p in g}
    size = [len(g) for g in groups]; joined = {tuple(sorted(e)) for e in m._mating.pairs}; cells = collections.defaultdict(list); studs = []
    for i, p in enumerate(P):
        for c in in_order(p):
            if c.type.name in STUDS | HOLES and c not in used:
                at = _ldu(c.position)
                if c.type.name in STUDS: studs.append((i, c, at))
                else: cells[tuple(math.floor(v / REACH) for v in at)].append((i, c, at))
    best = collections.defaultdict(lambda: collections.defaultdict(list))
    for i, s, a in studs if cells else ():
        k = [math.floor(v / REACH) for v in a]
        for d in itertools.product((-1, 0, 1), repeat=3):
            for j, h, b in cells.get((k[0] + d[0], k[1] + d[1], k[2] + d[2]), ()):
                off = math.dist(a, b)
                if i == j or off > REACH or not _fits(s, h): continue
                tilt = math.degrees(math.acos(min(1, abs(sum(x * y for x, y in zip(_dir(s), _dir(h)))))))
                if tilt > TILT: continue
                e = (min(i, j), max(i, j)); gi, gj = where[id(P[i])], where[id(P[j])]
                if e in joined and not _by_studs(P[e[0]], P[e[1]], used): continue
                move, to = (i, j) if gi != gj and (size[gi], -i) < (size[gj], -j) or gi == gj and i > j else (j, i)
                by = [(q - p) * (1 if move == i else -1) for p, q in zip(a, b)]
                best[(gi, gj) if gi < gj else (gj, gi) if gi > gj else ("in", *e)][tuple(round(v, 1) for v in by), round(tilt, 1)].append((off, move, to, by, tilt, s if move == i else h, h if move == i else s))
    for i, j, c, h, way, tilt in _rods(P, where):
        gi, gj = where[id(P[i])], where[id(P[j])]; key = (gi, gj) if gi < gj else (gj, gi)
        if any(a[5].type.name in STUDS | HOLES for l in best.get(key, {}).values() for a in l): continue  # a stud tells more
        move, to = (i, j) if (size[gi], -i) < (size[gj], -j) else (j, i); by = [v if move == i else -v for v in way]
        best[key][tuple(round(v, 1) for v in by), round(tilt, 1)].append((math.hypot(*way), move, to, by, tilt, c if move == i else h, h if move == i else c))
    out = []; now = None; at = {id(p): i for i, p in enumerate(P)}
    for key, by_miss in best.items():
        same = max(by_miss.values(), key=lambda l: (len(l), -l[0][0])); off, move, to, by, tilt, mine, its = min(same, key=lambda t: (t[0], t[1], t[2]))
        loose = key[0] != "in"
        mates = [at[id(p)] for p in groups[where[id(P[move])]]]; hits = still = []
        if loose and tilt <= .08:
            if now is None: now = _world_bounds([p.collision_body for p in P])
            hits, still = ([P[j] for j in l] for l in _hits(P, mates, by, now))
        out.append({"with": len(mates) - 1, "hits": hits, "still": still, "move": P[move], "to": P[to], "by": tuple(by), "off": off, "tilt": tilt, "n": len(same), "loose": loose, "mine": mine, "its": its,
                    "own": not loose and (_own_grid(P[move], mine, used) or _own_grid(P[to], its, used)),
                    "middle": next((p for p, c in ((P[move], mine), (P[to], its)) if not loose and tilt <= .08 and _by_its_middle(p, c, by, used)), None)})
    return sorted(out + _seats(m, P), key=lambda f: (not f["loose"], round(f["off"], 2)))


def _by_its_middle(part, c, by, used):
    """Whether both ends of the part would hold if it were set by its middle: one stud or stud hole of it holds, 2 studs or more from c, and the miss at c
    is at most twice what a joint allows. Then it was set by the one end, which left the whole miss to the other."""
    held = [d for d in part.connectors if d in used]
    if len(held) != 1 or held[0].type.name not in STUDS | HOLES or not any(by): return False
    return math.dist(_ldu(held[0].position), _ldu(c.position)) >= 40 and math.hypot(*by) <= 2 * JOIN


def _by_studs(pa, pb, used):
    """Whether two joined parts hold by a stud in a stud hole (then another stud of theirs that misses is worth a word)."""
    kinds = STUDS | HOLES; mine = [c for c in pa.connectors if c in used and c.type.name in kinds]; its = [c for c in pb.connectors if c in used and c.type.name in kinds]
    return any(connectors_mate(a, b) for a in mine for b in its)


def say(f, name):
    """One line for a find. name(placement) -> how the part is called."""
    way = ", ".join("%s %+.3f" % (n, v / u) for n, v, u in zip("xyh", f["by"], (20, 20, 8)) if abs(v) > .05)
    if f.get("seat"):
        end = "the end of its pin at %s" % (tuple(round(v / u, 2) + 0. for v, u in zip(f["end"], (20, 20, 8))),) if f.get("end") else "its pin"
        return "%s: %s holds in %s, but it sits %.1f LDU too far %s. %s at its seat when moved by %s (studs; h in plates)" % (name(f["move"]), end, name(f["to"]), f["off"], f["seat"], "That end is" if f.get("end") else "It is", way)
    what, other = ("stud" if c.type.name in STUDS else WORD.get(c.type.name, "stud hole") for c in (f["mine"], f["its"]))
    out = "%s: its %s is %.2f LDU off the %s of %s%s%s" % (name(f["move"]), what, f["off"], other, name(f["to"]), ", %.1f degrees askew" % f["tilt"] if f["tilt"] > .08 else "", " (%d alike)" % f["n"] if f["n"] > 1 else "")
    if f["own"]:
        return out + ". Both are held elsewhere, and the holes of one of them do not lie on the stud grid in the data: no place suits all"
    if not f["loose"]:
        return out + ". Both are held elsewhere, but not here" + (": the way from one to the other is %s (studs; h in plates)" % way if way else "") + (
            ". Set %s by its middle, halfway between the two studs: each end is then off by half of it, and both hold" % f["middle"].content.ldraw_id if f.get("middle") else "")
    need = ["moved by %s (studs; h in plates)" % way] * bool(way) + ["turned straight"] * (f["tilt"] > .08 or not way)
    others = " together with the %s it holds to" % ("part" if f["with"] == 1 else "%d parts" % f["with"]) if f["with"] else ""
    hits = ". But there it runs into %s%s" % (name(f["hits"][0]), " and %d more" % (len(f["hits"]) - 1) if len(f["hits"]) > 1 else "") if f["hits"] else ""
    if f.get("still"): hits += ". There it still overlaps %s%s" % (name(f["still"][0]), " and %d more" % (len(f["still"]) - 1) if len(f["still"]) > 1 else "")
    return out + ". It joins when " + " and ".join(need) + others + hits


def alike(finds):
    """[(first, count)]: finds with the same two parts, the same miss and the same parts in the way are one."""
    by = collections.OrderedDict()
    for f in finds:
        by.setdefault((f["move"].content.ldraw_id, f["to"].content.ldraw_id, round(f["off"], 1), round(f["tilt"], 1), f["loose"], f["own"], f.get("seat"), f.get("end") and tuple(round(v, 1) for v in f["by"]), f["with"], tuple(sorted(p.content.ldraw_id for p in f["hits"])), tuple(sorted(p.content.ldraw_id for p in f.get("still", ())))), []).append(f)
    return [(l[0], len(l)) for l in by.values()]
