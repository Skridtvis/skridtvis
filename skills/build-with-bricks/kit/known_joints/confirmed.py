"""Places that the drawings show as an overlap and that hold in real parts.

An entry holds for exactly the parts, the gap, the turn and the depth named. It is never widened to parts that look alike. It is
no fault and no joint: what is let pass here does not hold the two parts together, for this check. The parts round the two belong to the
place, so a pair alone never counts.

One entry. The Technic axle joiner 3L 26287 stands between the smooth faces of two tiles 1 x 6 (6636) that lie on their sides:
the faces 16 LDU apart, the joiner in the middle, its axis along the tiles, two of its flats against the faces, and an axle in one of its
cross holes, which keeps it from turning. The flats are drawn 17.45 LDU apart, so each side goes 0.72 LDU into its tile, 0.22 between the shapes used here.
"""
from __future__ import annotations

import numpy as np

from bricklayer.geometry.collision import relative_pose
from bricklayer.geometry.connections import connectors_mate

from .overlap import measure

CONFIRMED = "holds in real parts"
JOINER, TILE = "26287", "6636"
HALF_GAP = 8.0      # LDU from the joiner's axis to each face
OFF = 0.1           # LDU that the axis or the gap may be off, for a file's rounding
DEPTH = 0.25        # LDU between these shapes, 0.75 as drawn
BANDS = (9.5, 30.5)  # LDU from the joiner's middle: its two thick ends. The part between them is thinner
SAME = 0.9998       # cosine: within 1.1 degrees


def confirmed(placements, i: int, j: int) -> str | None:
    """CONFIRMED when the overlap of the parts i and j is such a place, else None."""
    if {placements[k].content.ldraw_id for k in (i, j)} != {JOINER, TILE}:
        return None
    if placements[i].content.ldraw_id == TILE:
        i, j = j, i
    joiner = placements[i]
    face = _face(joiner, placements[j])
    if face is None or not _axle_in(joiner, placements):
        return None
    across = any(p.content.ldraw_id == TILE and (other := _face(joiner, p)) is not None and other @ face < -SAME for p in placements)
    if not across:
        return None
    a, b = joiner.collision_body, placements[j].collision_body
    found = measure(a.collider, b.collider, relative_pose(a, b), DEPTH)
    if not found.whole or found.depth > DEPTH:
        return None
    along = np.abs(found.points[:, 2])
    return CONFIRMED if ((along >= BANDS[0]) & (along <= BANDS[1])).all() else None


def _face(joiner, tile) -> np.ndarray | None:
    """The way the tile's smooth face looks, in the joiner's frame, when the face stands HALF_GAP from the joiner's axis, flat against flat,
    and the joiner lies along the tile, over it. LDraw's frames: the joiner's axis is z, its flats look along x and y; the tile's face is y = 0, x 60
    and z 10 to each side, and looks along -y."""
    a, b = joiner.collision_body, tile.collision_body
    turn, shift = a.rotation.T @ b.rotation, a.rotation.T @ (b.translation - a.translation)
    out = -turn[:, 1]
    if abs(turn[2, 0]) < SAME or np.abs(out[:2]).max() < SAME or abs(-shift @ out - HALF_GAP) > OFF:
        return None
    middle = -turn.T @ shift  # the joiner's middle in the tile's frame
    return out if abs(middle[2]) <= 10 and abs(middle[0]) < 60 + BANDS[1] else None


def _axle_in(joiner, placements) -> bool:
    """Whether an axle is in one of the joiner's cross holes, cross in cross."""
    holes = [c for c in joiner.connectors if c.type.name == "axle_hole"]
    here = joiner.collision_body.translation
    dot = lambda u, v: abs(sum(float(getattr(u, k)) * float(getattr(v, k)) for k in "xyz"))  # noqa: E731
    for p in placements:
        if p is joiner or np.linalg.norm(p.collision_body.translation - here) > 400:
            continue
        for x in p.connectors:
            if x.type.name == "axle" and any(connectors_mate(x, h) and not 0.02 < dot(x.side, h.side) < 0.9998 for h in holes):
                return True
    return False
