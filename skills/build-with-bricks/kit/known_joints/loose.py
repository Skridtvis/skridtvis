"""loose: parts that no joint holds, in a model that a person brings. Used only with the switch `brought`, by both checks. None of them fails the model.

Each check first puts the parts into groups by its joints. Then there are three answers:
  held                 the part is in the largest group;
  a place to look at   nothing this check knows holds it, but it touches the model, stands on the lowest level, or is part of something larger;
  ASK                  nothing holds it, and it is a small bunch in clear air: a load in a truck is meant so, a part placed by eye is not. Only the
                       person knows, so the check asks.

The question is asked only for a bunch of fewer than FEWER parts, more than NEAR from everything else, that does not reach the lowest level, and only
in a model of which every part was read: what is missing may be what holds it.
"""
from __future__ import annotations

from dataclasses import dataclass

import fcl
import numpy as np

from bricklayer.geometry import collision
from bricklayer.geometry.collision import pose_resting, relative_pose

from .overlap import TimeUp, _tick, time_limit

NEAR = 1.5      # LDU between BrickWright's shapes, which leave 0.5 between two parts that touch as drawn
FEWER = 6       # parts
GROUND = 4.0    # LDU above the lowest point of the model
LISTED = 40     # places written out; the rest is counted
ASK = "Nothing holds this. Is it meant to lie loose?"


@dataclass(frozen=True)
class Loose:
    """A bunch of parts that no joint joins to the largest group."""
    parts: tuple[int, ...]
    ask: bool
    touch: tuple[int, int] | None    # (a part of it, the part of the largest group's bunch it touches)
    ground: bool

    def says(self) -> str:
        """What there is to look at, in words, to be written behind the part's name; the part it touches follows when there is one."""
        many = len(self.parts) > 1
        if self.touch:
            return "touch" if many else "touches"
        if self.ground:
            return "stand by themselves on the lowest level" if many else "stands by itself on the lowest level"
        return "hold to nothing else" if many else "holds to nothing"


def loose(placements, groups, all_read: bool, until=None) -> tuple[list[Loose], bool]:
    """(the loose bunches, those to ask about first; whether there was time to look at all neighbours). `groups`: the parts of each group, largest
    first. When the time ran out nothing is asked: what holds a part may be among the neighbours not looked at."""
    if len(groups) < 2:
        return [], True
    of = [0] * len(placements)
    for n, g in enumerate(groups):
        for k in g:
            of[k] = n
    top = list(range(len(groups)))

    def root(k):
        while top[k] != k:
            top[k] = k = top[top[k]]
        return k

    bodies = [p.collision_body for p in placements]
    lo, hi = collision._world_bounds(bodies)
    touch: dict[int, tuple[int, int]] = {}
    complete = True
    with time_limit(until):
        try:
            for i, j in collision._candidate_pairs(lo - NEAR / 2, hi + NEAR / 2):
                x, y = root(of[i]), root(of[j])
                if x == y or np.linalg.norm(np.maximum(0, np.maximum(lo[i] - hi[j], lo[j] - hi[i]))) > NEAR:
                    continue
                _tick()
                if _near(bodies[i], bodies[j]):
                    top[max(x, y)] = min(x, y)      # the smaller number stays on top: 0 is the largest group
                    touch.setdefault(of[i], (i, j))
                    touch.setdefault(of[j], (j, i))
        except TimeUp:
            complete = False
    level = max(float(_low(b)) for b in bodies)
    out = []
    bunches: dict[int, list[int]] = {}
    for n in range(1, len(groups)):
        if root(n) == 0:
            out.append(Loose(tuple(groups[n]), False, touch[n], False))
        else:
            bunches.setdefault(root(n), []).extend(groups[n])
    for parts in bunches.values():
        ground = any(level - _low(bodies[k]) <= GROUND for k in parts)
        out.append(Loose(tuple(sorted(parts)), all_read and complete and not ground and len(parts) < FEWER, None, ground))
    return sorted(out, key=lambda b: (not b.ask, b.touch is not None, len(b.parts), b.parts[0])), complete


def _near(a, b) -> bool:
    x, y = a.collider, b.collider
    pose_resting(y, relative_pose(a, b))
    return bool(fcl.collide(x.static, y.resting, fcl.CollisionRequest(), fcl.CollisionResult())
                or fcl.distance(x.static, y.resting, fcl.DistanceRequest(), fcl.DistanceResult()) <= NEAR)


def _low(body) -> float:
    """The lowest point of a placed part, in LDU: y points down."""
    return float((body.collider.mesh.vertices @ body.rotation[1] + body.translation[1]).max())
