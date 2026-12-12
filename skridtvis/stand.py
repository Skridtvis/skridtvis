# SPDX-License-Identifier: Apache-2.0
"""Does a model stand: each part weighed from its true mesh (`mass.props`, the mesh's volume as ABS), the centre of
mass of the whole, the hull of what touches the floor, and the margin between the two. Stdlib only.

What it does not know: friction, clutch, a part's real strength, any load but the model's own weight, and anything
but one rigid body standing on its lowest points.
"""
import math

from . import mass

FLOOR_TOL = 0.5          # LDU: a vertex this close to the floor touches it

def mm(ldu):
    return ldu * mass.LDU_MM


def _app(R, v):
    return (R[0] * v[0] + R[1] * v[1] + R[2] * v[2], R[3] * v[0] + R[4] * v[1] + R[5] * v[2],
            R[6] * v[0] + R[7] * v[1] + R[8] * v[2])


def weigh(part, pos, R, memo=None):
    """(grams, world centre (LDU), world box (lo, hi)) of a part at a pose, or None when it has no mesh. `memo`, a
    dict kept for one model, reads each part at each turn once (a 20,000 part model asked the disk 20,000 times).
    A part with no mesh is asked again each time, as before."""
    key = (part, tuple(R))
    got = memo.get(key) if memo is not None else None
    if got is None:
        try:
            pr = mass.props(part)
        except (ValueError, OSError, KeyError):
            return None
        c = _app(R, pr["centre"])
        lo, hi = pr["lo"], pr["hi"]
        pts = [_app(R, (x, y, z)) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
        got = (pr["grams"], c, tuple(min(p[k] for p in pts) for k in range(3)),
               tuple(max(p[k] for p in pts) for k in range(3)))
        if memo is not None:
            memo[key] = got
    g, c, lo, hi = got
    return g, (c[0] + pos[0], c[1] + pos[1], c[2] + pos[2]), (tuple(lo[k] + pos[k] for k in range(3)),
                                                              tuple(hi[k] + pos[k] for k in range(3)))


def total(items):
    """(grams, centre) of [(grams, centre)]."""
    m = sum(g for g, _c in items)
    if m <= 0:
        return 0.0, (0.0, 0.0, 0.0)
    return m, tuple(sum(g * c[k] for g, c in items) / m for k in range(3))


def hull(points):
    """Convex hull (counter-clockwise in x, z) of 2D points, monotone chain."""
    pts = sorted(set((round(x, 3), round(z, 3)) for x, z in points))
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _seg_dist(p, a, b):
    ax, az = b[0] - a[0], b[1] - a[1]
    L = ax * ax + az * az
    t = 0.0 if L == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * ax + (p[1] - a[1]) * az) / L))
    q = (a[0] + t * ax, a[1] + t * az)
    return math.hypot(p[0] - q[0], p[1] - q[1]), q


def margin(poly, p):
    """(signed distance from p to the polygon's edge, positive inside; the nearest edge point)."""
    if not poly:
        return -1e9, p
    if len(poly) == 1:
        return -math.hypot(p[0] - poly[0][0], p[1] - poly[0][1]), poly[0]
    best, near = 1e18, poly[0]
    inside = len(poly) >= 3
    for k in range(len(poly)):
        a, b = poly[k], poly[(k + 1) % len(poly)]
        d, q = _seg_dist(p, a, b)
        if d < best:
            best, near = d, q
        if (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) < 0:
            inside = False
    return (best if inside else -best), near


def stand(contacts, com, floor_y):
    """The standing record: contacts [(x, z)] on the floor (world y = floor_y, y down), centre of mass."""
    poly = hull(contacts)
    m, near = margin(poly, (com[0], com[2]))
    h = floor_y - com[1]                          # height of the centre of mass above the floor, LDU
    tilt = math.degrees(math.atan2(m, max(h, 1e-6)))
    # the side it goes over: toward the nearest edge from inside, toward the centre of mass from outside
    toward = (near[0] - com[0], near[1] - com[2]) if m >= 0 else (com[0] - near[0], com[2] - near[1])
    return {"polygon": [[round(x, 1), round(z, 1)] for x, z in poly], "contacts": len(contacts),
            "margin_mm": round(mm(m), 1), "height_mm": round(mm(h), 1), "tilt_deg": round(tilt, 1),
            "toward": _dir_words(toward)}


def _dir_words(v):
    x, z = v
    if abs(x) < 1e-9 and abs(z) < 1e-9:
        return "nowhere"
    ws = []
    if abs(x) >= 0.38 * math.hypot(x, z):
        ws.append("+x" if x > 0 else "-x")
    if abs(z) >= 0.38 * math.hypot(x, z):
        ws.append("+z" if z > 0 else "-z")
    return " ".join(ws)


def floor_contacts(items, floor_y, tol=FLOOR_TOL):
    """[(index, x, z)] of the true vertices within `tol` LDU of the floor, over items [(index, part, pos, R, box)]."""
    from . import mesh
    out = []
    for i, part, pos, R, box in items:
        if box[1][1] < floor_y - tol - 1.0:
            continue
        try:
            vs = mesh.vertices(part)
        except (ValueError, OSError):
            continue
        for v in vs:
            w = _app(R, v)
            if w[1] + pos[1] >= floor_y - tol:
                out.append((i, w[0] + pos[0], w[2] + pos[2]))
    return out
