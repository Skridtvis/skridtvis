"""Which overlaps are a joint doing its work, and which are a mistake.

BrickWright tests the bare shapes. A few real joints are tighter than the space between two parts: friction ridges
stand proud of the pin, a tyre is stretched over its rim, hinge fingers press on each other. BrickWright knows that the
two parts are joined there, yet still reports the overlap.

An overlap is allowed only when all of this holds:
  1. BrickWright's own connection data joins the two parts in exactly this position (its rules, its tolerances; one
     known gap in that data, legs on hips, is closed by `hips`);
  2. the joint is of a kind listed in RULES;
  3. every point of the overlap lies within that joint's reach around its axis;
  4. no point lies deeper than that kind's limit.
The same two parts overlapping anywhere else, or deeper, are still refused. `known.py` adds a short list of places where
BrickWright's data or the LDraw drawings are known to be wrong.

A refused overlap is either sure or only possible. Positions in LDraw files are mostly whole numbers, so a part drawn
1 LDU (0.4 mm) off its true place is common; an overlap no deeper than that is called possible (DOUBT).

The limits were read from 1,057 real models, 529 of them official sets. Depths are between
BrickWright's shapes, which are set back 0.25 LDU on each side; in the LDraw drawings they are 0.5 LDU more.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import bricklayer as bl
import fcl
import numpy as np

from bricklayer.geometry import collision
from bricklayer.geometry.collision import POSE_CACHE_SIZE, build_collider, pose_resting, relative_pose
from bricklayer.geometry.connections import connectors_mate, mating_rule
from bricklayer.ldraw.meshes import Mesh

from .known import NO_ROOM, Zone, holds, name_of, plain, zone
from .overlap import CAP, _distance, _spread, inside, measure, surface

ANY = float("inf")
SETBACK = 0.5  # what BrickWright's shapes leave out between two parts


@dataclass(frozen=True)
class Rule:
    kind: str
    depth: float   # deepest point allowed
    radius: float  # how far from the joint's axis the overlap may lie


# Friction ridges reach 6.5 LDU from the axis and go 0.25 to 0.42 deep. A collar pushed into the bore lies at 7.7, so
# the radius alone tells them apart.
PIN = Rule("pin in hole", 0.45, 6.8)
RIDGE_FROM = 6.0  # just inside the bore, whose flats are 6.13 from the axis
# Jaws around a bar of radius 4. The thick arm of a handle, radius 6, stays refused.
CLIP = Rule("bar in clip", 0.40, 4.5)
# Fingers of click hinges and the pegs of doors and lids: up to 0.35 deep, up to 6.2 from the axis.
HINGE = Rule("hinge", 0.40, 6.8)
# Rubber, stretched over the rim. The joint allows one position only, so a tyre that is off is not excused.
TYRE = Rule("tyre on rim", 1.60, ANY)
# Hair and hats on a head: 0.41 to 0.43 in every one of the 12 official models that have them.
HEAD = Rule("hair or hat on head", 0.50, ANY)
# A stud in the underside of a part that grips it.
STUD = Rule("stud grip", 0.25, 6.2)
# Any joint: less than the rounding of the stored shapes (0.085 LDU on each part).
TOUCH = Rule("touching at a joint", 0.10, ANY)

# BrickWright marks hips and legs with points that miss each other, by 0.35 LDU on the older parts and 1.3 on the newer
# ones, where its own tolerance is 0.2. So it takes every minifigure for three loose groups, and the older legs for an
# overlap, although the shapes only touch. The points count as met within HIP_REACH; nothing but a touch is allowed.
HIP = {"narrow_pin", "narrow_hole"}
HIP_REACH = 1.5

STUDS = {"stud", "open_stud"}

# On some wheels BrickWright's point lies 1 LDU from where the tyre sits in the drawings and in the models. Rubber gives
# way, so a tyre 1 LDU off along the axle still counts as on its rim, but may press less than one that sits right.
TYRE_REACH = 1.1
TYRE_NEAR = Rule("tyre on rim", 0.45, ANY)

# 1 LDU as drawn, the step in which positions are usually written, and a hair for rounding
DOUBT = 1.0 - SETBACK + 0.02


def _rules(types: frozenset, names: tuple[str, str]) -> tuple[Rule, ...]:
    if types == {"pin", "pin_hole"}:
        return (PIN, TOUCH)
    if types == {"bar", "clip"}:
        return (CLIP, TOUCH)
    if all(t.startswith("hinge_") for t in types):
        return (HINGE, TOUCH)
    if all(t.startswith("fixed_") for t in types) and _tyre(*names):
        return (TYRE,)
    if types & STUDS:
        if any(n.startswith("Minifig Head") for n in names) and any(
                n.startswith(("Minifig Hair", "Minifig Hat", "Minifig Helmet", "Minifig Cap")) for n in names):
            return (HEAD,)
        return (STUD, TOUCH)
    return (TOUCH,)


def _tyre(one: str, other: str) -> bool:
    return one.startswith("Tyre") != other.startswith("Tyre") and "Wheel" in (other if one.startswith("Tyre") else one)


@dataclass(frozen=True)
class Joint:
    rules: tuple[Rule, ...]
    pin: int                # which part is the pin: 0 the first, 1 the second, -1 neither
    point: np.ndarray       # on the joint's axis, in the first part's frame
    axis: np.ndarray
    slack: tuple | None     # for a joint that slides: how far the second part may move along the axis, from and to


@dataclass(frozen=True)
class Finding:
    allowed: str | None      # the kind of joint that explains the overlap
    joined: bool             # BrickWright joins the two parts here
    depth: float | None      # deepest point measured, in the drawings; None when not measured
    joints: tuple = ()       # kept for a refused pair, so that `slide` can look for a place where the two fit
    sure: bool = True        # for a refused pair: False when it is no deeper than DOUBT and may be the rounding of the file


def _ldu(connector):
    p, a = connector.position, connector.axis
    return (np.array([float(p.x) * 20, -float(p.z) * 24, float(p.y) * 20]),
            np.array([float(a.x), -float(a.z), float(a.y)]), max(float(connector.length) * 20, 4.0))


def _on_hip(x, y) -> bool:
    if {x.type.name, y.type.name} != HIP:
        return False
    (p, u, _), (q, w, _) = _ldu(x), _ldu(y)
    return bool(np.linalg.norm(p - q) <= HIP_REACH and u @ w > 0.999)


def _near_rim(x, y, names) -> bool:
    """A tyre whose point misses the rim's by no more than TYRE_REACH, along the axle."""
    if not (x.type.name.startswith("fixed_") and y.type.name.startswith("fixed_") and _tyre(*names)):
        return False
    (p, u, _), (q, w, _) = _ldu(x), _ldu(y)
    d = q - p
    return bool(abs(u @ w) > 0.999 and abs(d @ u) <= TYRE_REACH and np.linalg.norm(d - (d @ u) * u) <= 0.2)


def missed(placements) -> list[tuple[int, int]]:
    """Index pairs that hold each other although BrickWright's points miss: legs on hips, tyres on rims, and the places
    in `known` that join."""
    cells: dict = {}
    found = set()
    for n, placement in enumerate(placements):
        part = placement.content.ldraw_id
        if not _may_miss(part):
            continue
        body = placement.collision_body
        points = [(c, _ldu(c)[0]) for c in placement.connectors if c.type.name in HIP or c.type.name.startswith("fixed_")]
        for c, at in points:
            cells.setdefault(("point", *np.floor(at / 4).astype(int).tolist()), []).append((n, c))
        if holds(part):
            cells.setdefault(("part", *np.floor(body.translation / 8).astype(int).tolist()), []).append((n, None))
    for (what, x, y, z), here in cells.items():
        for d in np.ndindex(3, 3, 3):
            there = cells.get((what, x + d[0] - 1, y + d[1] - 1, z + d[2] - 1), ())
            for n, c in here:
                for m, e in there:
                    if n >= m or (n, m) in found:
                        continue
                    pa, pb = placements[n], placements[m]
                    if c is not None:
                        ok = mating_rule(c.type, e.type) is not None and (
                            _on_hip(c, e) or _near_rim(c, e, (name_of(pa.content.ldraw_id), name_of(pb.content.ldraw_id))))
                    else:
                        at = _zone(pa, pb, relative_pose(pa.collision_body, pb.collision_body))
                        ok = at is not None and at.joined
                    if ok:
                        found.add((n, m))
    found.update(_on_studs(placements))
    return sorted(found)


def _on_studs(placements):
    """Parts in `known.NO_ROOM` and the parts whose studs they sit on."""
    tight = [n for n, p in enumerate(placements) if plain(p.content.ldraw_id) in NO_ROOM]
    if not tight:
        return
    bodies = [p.collision_body for p in placements]
    lo, hi = collision._world_bounds(bodies)
    for n in tight:
        for at in NO_ROOM[plain(placements[n].content.ldraw_id)][2]:
            foot = bodies[n].rotation @ np.array(at, float) + bodies[n].translation
            for m in np.nonzero(np.all((lo <= foot + 1) & (hi >= foot - 1), axis=1))[0].tolist():
                i, j = min(n, m), max(n, m)
                place = _zone(placements[i], placements[j], relative_pose(bodies[i], bodies[j])) if i != j else None
                if place is not None and place.joined:
                    yield i, j


@lru_cache(maxsize=None)
def _may_miss(part: str) -> bool:
    return holds(part) or any(c.type.name in HIP or c.type.name.startswith("fixed_")
                              for c in bl.Element(part, bl.Color.WHITE).connectors)


def _zone(pa, pb, pose: bytes) -> Zone | None:
    v = np.frombuffer(pose)
    return zone(pa.content.ldraw_id, pb.content.ldraw_id, v[:9].reshape(3, 3), v[9:])


def joints_between(a, b, rotation, shift) -> list[Joint]:
    """Every connection BrickWright sees between two placements; rotation and shift place the first one."""
    names = (name_of(a.content.ldraw_id), name_of(b.content.ldraw_id))
    out = []
    for x in a.connectors:
        for y in b.connectors:
            rule = mating_rule(x.type, y.type)
            if rule is None:
                continue
            met = connectors_mate(x, y)
            if not met and not _on_hip(x, y) and not _near_rim(x, y, names):
                continue
            (p, u, reach), (q, _, other) = _ldu(x), _ldu(y)
            slack = None
            if rule.joint.name in ("CYLINDRICAL", "PRISMATIC"):
                now, most = float((q - p) @ u), reach + other - 4.0  # 4 LDU of grip is the least BrickWright accepts
                slack = (-most - now, most - now)
            pin = 0 if x.type.name == "pin" else 1 if y.type.name == "pin" else -1
            rules = _rules(frozenset({x.type.name, y.type.name}), names)
            if rules == (TYRE,) and not met:
                rules = (TYRE_NEAR,)
            out.append(Joint(rules, pin,
                             rotation.T @ (p - shift), rotation.T @ u, slack))
    # connectors come in no fixed order; the answer must not depend on it
    return sorted(out, key=lambda j: (j.rules[0].kind, *np.round([*j.point, *j.axis], 3)))


@lru_cache(maxsize=POSE_CACHE_SIZE)
def _crosses(a, b, pose: bytes) -> bool:
    pose_resting(b, pose)
    return bool(fcl.collide(a.static, b.resting, fcl.CollisionRequest(), fcl.CollisionResult()))


@lru_cache(maxsize=1024)
def _peeled(collider, point: tuple, axis: tuple):
    """A pin without its friction ridges: whatever stands RIDGE_FROM to PIN.radius off its axis is pressed back to
    RIDGE_FROM. A collar lies further out and stays."""
    v = collider.mesh.vertices
    p, u = np.array(point), np.array(axis)
    along = np.outer((v - p) @ u, u) + p
    away = v - along
    radius = np.linalg.norm(away, axis=1)
    ridge = (radius > RIDGE_FROM) & (radius <= PIN.radius)
    out = v.copy()
    out[ridge] = along[ridge] + away[ridge] * (RIDGE_FROM / radius[ridge])[:, None]
    return build_collider(Mesh(out, collider.mesh.faces))


def _only_ridges(a, b, pose, joints) -> bool:
    """Whether the overlap is gone once the pin's ridges are taken off. Then it lay wholly in the thin ring where the
    ridges are, so this says the same as measuring it, in a hundredth of the time."""
    joint = next((j for j in joints if j.pin >= 0), None)
    if joint is None:
        return False
    point, axis = joint.point, joint.axis
    if joint.pin == 1:
        v = np.frombuffer(pose)
        rotation = v[:9].reshape(3, 3)
        point, axis = rotation.T @ (point - v[9:]), rotation.T @ axis
    # the same line however the joint was found, so that one peeled pin serves every place it is used in
    axis = axis if axis[np.argmax(np.abs(axis))] > 0 else -axis
    point = point - (point @ axis) * axis
    key = (tuple((np.round(point, 2) + 0.0).tolist()), tuple((np.round(axis, 4) + 0.0).tolist()))
    if joint.pin == 0:
        return not _crosses(_peeled(a, *key), b, pose)
    return not _crosses(a, _peeled(b, *key), pose)


@lru_cache(maxsize=POSE_CACHE_SIZE)
def _measured(a, b, pose, stop):
    return measure(a, b, pose, stop)


@lru_cache(maxsize=POSE_CACHE_SIZE)
def _nudged_free(a, b, pose: bytes) -> bool:
    """Whether the two come apart when one moves by DOUBT along an axis of either part. That is 1 LDU as drawn, the step
    in which positions are written. Two parts in one place, or crossing each other, do not."""
    v = np.frombuffer(pose)
    ways = np.round(np.vstack([np.eye(3), v[:9].reshape(3, 3).T]), 6) + 0.0
    ways = ways * np.sign(ways[np.arange(6), np.argmax(np.abs(ways), axis=1)])[:, None]
    for way in np.unique(ways, axis=0):
        for step in (DOUBT, -DOUBT):
            moved = v.copy()
            moved[9:] += step * way
            if not _crosses(a, b, moved.tobytes()):
                return True
    return False


def _explained(a, b, pose, joints, place: Zone | None) -> tuple[str | None, float]:
    """What accounts for the whole overlap, if anything does, and the depth found (CAP when it was not worth measuring)."""
    if place is not None and place.depth == ANY and place.holds is None:
        return place.kind, 0.0
    if _only_ridges(a, b, pose, joints):
        return PIN.kind, PIN.depth
    most = max([*(r.depth for j in joints for r in j.rules), *([place.depth] if place else [])])
    found = _measured(a, b, pose, most)
    depth = found.depth
    if not len(found.points):
        return (TOUCH.kind if joints or place else None), 0.0  # the surfaces cross by less than a sample can show
    if not found.whole:
        return None, max(depth, DOUBT + 0.001)  # deeper than any rule; how much was not measured
    left = np.ones(len(found.points), bool)
    used = []
    if place is not None:
        fits = (found.depths <= place.depth) & (place.holds(found.points) if place.holds else True)
        if fits.any():
            used.append(place.kind)
            left &= ~fits
    for joint in joints:
        away = found.points - joint.point
        radius = np.linalg.norm(away - np.outer(away @ joint.axis, joint.axis), axis=1)
        for rule in joint.rules:
            fits = left & (found.depths <= rule.depth) & (radius <= rule.radius)
            if fits.any():
                used.append(rule.kind)
                left &= ~fits
    return (None if left.any() else used[0]), depth


def slide(pa, pb, pose: bytes, joints):
    """The shortest slide of the second part along a joint, in whole LDU, after which the two parts fit; else None."""
    a, b = pa.collision_body.collider, pb.collision_body.collider
    values = np.frombuffer(pose)
    for step in range(1, 31):
        for joint in joints:
            if joint.slack is None:
                continue
            for way in (step, -step):
                if not joint.slack[0] <= way <= joint.slack[1]:
                    continue
                moved = values.copy()
                moved[9:] = np.round(moved[9:] + way * joint.axis, 6)
                there = moved.tobytes()
                if not _crosses(a, b, there) or _only_ridges(a, b, there, joints):
                    return way * joint.axis
    return None


def examine(pa, pb, pose: bytes, cache: dict) -> Finding:
    """Judge one overlapping pair. `pose` is BrickWright's relative_pose of the two."""
    body = pa.collision_body
    a, b = body.collider, pb.collision_body.collider
    key = (a, b, pose)
    if key not in cache:
        joints = joints_between(pa, pb, body.rotation, body.translation)
        place = _zone(pa, pb, pose)
        if joints or place is not None:
            kind, depth = _explained(a, b, pose, joints, place)
        else:
            kind, depth = None, CAP
        sure = kind is None and not (joints and depth <= DOUBT) and not _nudged_free(a, b, pose)
        cache[key] = Finding(kind, bool(joints), min(depth, CAP) + SETBACK, () if kind else tuple(joints), sure)
    return cache[key]


# ---------------------------------------------------------------- the same verdict, in a hurry
_kinds: dict = {}


def kind(a, b) -> str | None:
    """What accounts for the overlap of two placed parts, as `examine` finds it, without its slow question of how sure a refusal is; None
    when nothing does. `a` is the part placed first."""
    body, other = a.collision_body, b.collision_body
    pose = relative_pose(body, other)
    key = (body.collider, other.collider, pose)
    if key not in _kinds:
        met = joints_between(a, b, body.rotation, body.translation)
        place = _zone(a, b, pose)
        most = max((r.depth for j in met for r in j.rules), default=0)
        if not met and place is None or place is None and _runs_deep(body.collider, other.collider, pose, most + 0.05):
            _kinds[key] = None
        else:
            _kinds[key] = _explained(body.collider, other.collider, pose, met, place)[0]
    return _kinds[key]


def _runs_deep(a, b, pose, most):
    """A quick look before the check's full measurement: whether some point of the crossing triangles lies deeper than
    `most`. One is enough to refuse; a search meets many such places."""
    v = np.frombuffer(pose)
    collision.pose_resting(b, pose)
    found = fcl.CollisionResult()
    fcl.collide(a.static, b.resting, fcl.CollisionRequest(num_max_contacts=100, enable_contact=True), found)
    sa, sb = surface(a), surface(b)
    tris_a, tris_b = sa.tris, sb.tris @ v[:9].reshape(3, 3).T + v[9:]
    for tris, hit, other, closed in ((tris_a, {c.b1 for c in found.contacts}, tris_b, sb.closed),
                                     (tris_b, {c.b2 for c in found.contacts}, tris_a, sa.closed)):
        p = np.einsum("kc,tcd->tkd", _spread(5), tris[sorted(hit)]).reshape(-1, 3)
        p = p[np.all((p > other.min((0, 1)) + most) & (p < other.max((0, 1)) - most), axis=1)]
        p = p[::len(p) // 80 + 1]
        p = p[inside(p, other, closed)]
        if len(p) and (_distance(p, other) > most).any():
            return True
    return False
