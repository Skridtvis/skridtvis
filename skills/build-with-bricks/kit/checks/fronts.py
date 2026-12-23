"""Hair or a hat that sits back to front on its head.

What 603 recorded sets show, 1,176 hats and hair on a head's stud: 1,159 stand exactly as their head does, in the LDraw files' own frame; 8 are slanted or turned sideways, as one
wears a hat. 4 heads with a face on both sides (2-Sided) are turned right round, and the hair stays with the torso. 5 are back to front: two police hats, two tricornes, and
one helmet on a head without a face or a torso. None of the 786 with a clear front is back to front where a face or a torso shows it. So a row is written only when
  1. the headgear has a CLEAR FRONT: by its own shape it leaves the face free and covers the back of the head (OPEN), or it is named in PEAK;
  2. it is turned by more than BACK degrees against the torso, or against a head with one printed face;
  3. nothing speaks for it: where both are there, face and torso, it must be turned against both.
A cap with a peak has no clear front in this sense: one wears it either way round. It is a question (P3), never a stop."""
import math, re
import numpy as np
from bricklayer.geometry.connections import connectors_mate
from . import interlock

BACK = 135.0
OPEN = .5  # so much more of the head is covered at the back than at the face. Measured on 454 hats and hair: 315 reach it, none of them the wrong way round but a welding helmet
PEAK = re.compile(r"(3833|3834|30135)([a-z]\d*)*$")  # helmets and the kepi with a peak in front: in recorded sets 114 of 114 stand as the head does
SEEN = re.compile(r"(28145|53450|15601|15602)([a-z]\d*)*$")  # a front the eye sees and the rays miss: glasses, a nose guard, a neck guard behind (in no recorded set)
ROUND = re.compile(r"90388([a-z]\d*)*$")  # the sombrero: round, no front, though its rays find one
_open: dict = {}


def clear_front(p):
    """Whether the shape of this placed headgear tells its front: rays from the head's middle outward, 40 degrees to each side, at the height of the face; how many it stops
    in front and how many at the back."""
    pid = p.content.ldraw_id
    if pid not in _open:
        holes = [c for c in p.content.connectors if c.type.name in ("tube", "antistud")]
        _open[pid] = bool(PEAK.match(pid) or SEEN.match(pid))
        if len(holes) == 1 and not _open[pid] and not ROUND.match(pid):
            interlock._solid(p); q = holes[0].position.to_stud_units(); T = (interlock._meshes[pid] - np.array([float(q.x), float(q.y), float(q.z)])) * 20
            e1, e2 = T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]; hit = {-1: 0, 1: 0}; n = 0
            for a in range(-40, 41, 10):
                for side in hit:
                    d = np.array([math.sin(math.radians(a)), side * math.cos(math.radians(a)), 0]); N = np.cross(d, e2); det = (e1 * N).sum(1); ok = abs(det) > 1e-9; det = np.where(ok, det, 1.0)
                    for z in range(-19, -5, 2):  # LDU under the head's top, on which the stud stands; the face lies there
                        S = np.array([0, 0, z]) + d * 8 - T[:, 0]; u = (S * N).sum(1) / det; K = np.cross(S, e1); v = (K @ d) / det; t = (e2 * K).sum(1) / det
                        hit[side] += bool((ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 0)).any()); n += side > 0
            _open[pid] = (hit[1] - hit[-1]) / n >= OPEN
    return _open[pid]


def turned(a, b):
    """Degrees from a's front to b's front about a's up, -180 to 180; None where the two do not stand on one axis."""
    col = lambda p, k, s=1: np.array([s * float(r[k]) for r in p.pose.rotation.entries]); up, f, g = col(a, 2), col(a, 1, -1), col(b, 1, -1)
    if up @ col(b, 2) < .9: return None
    return math.degrees(math.atan2(g @ np.cross(up, f), g @ f))


def find(model):
    """[(gear, head, torso or None, degrees)]: numbers of parts in model.P."""
    name = lambda i: getattr(getattr(model.P[i].content, "spec", None), "name", ""); out = []
    gear = [i for i in range(model.n) if interlock.headgear(name(i))]
    if gear: model.joints()
    for i in gear:
        for h in model.adj[i]:
            if not interlock.HEAD.match(name(h)) or not any(connectors_mate(s, o) for s in model.P[h].connectors if s.type.name in ("stud", "open_stud") for o in model.P[i].connectors if o.type.name in ("tube", "antistud")):
                continue
            torso = next((t for t in model.adj[h] if re.search(r"\bTorso\b", name(t)) and turned(model.P[t], model.P[h]) is not None), None)
            face = "Pattern" in name(h) and "2-Sided" not in name(h); far = [turned(model.P[k], model.P[i]) for k in ([h] if face else []) + ([torso] if torso is not None else [])]
            far = [v for v in far if v is not None]
            if far and all(abs(v) > BACK for v in far) and clear_front(model.P[i]): out.append((i, h, torso, face, far[0]))
    return out
