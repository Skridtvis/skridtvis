"""axle_tips.py: a cross axle holds up to its tip.

The LDraw axles with bevelled ends (3704 to 3708, 3737, 4519 and the parts that carry such an axle) have their connector from bevel to bevel: it ends 2 LDU
before each tip, as drawn. Those drawn without the bevel (32062, 32073) have it up to the tip. So a 3706 that ended flush with the top of a 4032 counted as
no joint, and a 32062 in the same place as one. Here the connector of a bevelled axle is made as long as the axle, when the part's data is first read. It reads
the length from the part's mesh; no list of parts. robot.py and kit_read.py import it before they read a part; nothing else has to call it."""
from functools import cached_property
from bricklayer.geometry.connections import Connector
from bricklayer.geometry.spatial import Position
from bricklayer.ldraw.partdata import PartRecord

BEVEL = 2.0  # LDU, from the end of the connector to the tip
DRAWN_IN = 0.25  # LDU: the collision mesh is drawn in by this much on every side
RADIUS = 6.6  # LDU: what lies nearer to the axle's line is the axle


def _past(mesh, c):
    """(LDU, LDU): how far the mesh goes on past the connector's two ends, along its line; 0.0 when it does not."""
    import numpy as np
    p, a = c.position.to_stud_units(), c.axis
    p, a = (np.array([float(getattr(q, k)) for k in "xyz"]) for q in (p, a))
    v = np.stack([mesh.vertices[:, 0], mesh.vertices[:, 2], -mesh.vertices[:, 1]], 1) / 20 - p  # LDraw's y points down, its z back
    t = v @ a; t = t[np.linalg.norm(v - np.outer(t, a), axis=1) * 20 < RADIUS] * 20; L = float(c.length) * 20
    return tuple(max(float((s * t).max()) - L, 0.0) if len(t) else 0.0 for s in (1, -1))


def _to_the_tip(mesh, c):
    one, two = (BEVEL / 20 if abs(g - (BEVEL - DRAWN_IN)) < 0.05 else 0.0 for g in _past(mesh, c))
    if not one + two:
        return c
    return Connector(c.type, c.position + Position.from_stud_units(c.axis * ((one - two) / 2)), c.axis, c.side, float(c.length) + (one + two) / 2)


def _mend():
    old = PartRecord.__dict__["_connectors_raw_frame"]
    if getattr(old, "to_the_tip", False):
        return

    def connectors(self):
        cs = old.func(self)
        if not any(c.type.name == "axle" for c in cs):
            return cs
        try:
            mesh = self.collision_mesh
        except LookupError:  # no mesh: nothing to measure
            return cs
        return tuple(_to_the_tip(mesh, c) if c.type.name == "axle" and mesh is not None else c for c in cs)
    new = cached_property(connectors); new.to_the_tip = True
    new.__set_name__(PartRecord, "_connectors_raw_frame"); PartRecord._connectors_raw_frame = new


_mend()
