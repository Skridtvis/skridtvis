"""How a part lies at rot 0, in a few words: which side a slope falls to, where a side stud points, which corner is cut off.

Everything here is what the kit measures for its own part() (kit/robot.py), shortened; a part the kit says nothing about gets no words.
Measuring takes some 30 thousandths of a second for a part, too long for a list of parts, so the words of all parts lie ready in lies.json:
    LDRAW_DIR=/path/to/ldraw KIT_CACHE=/path/to/a/cache python -m server.lies [K N]     writes it (or part K of N, to be joined with: --join N)
It has to be written again when the kit's measuring or the parts library changes; tests/server/test_find.py says when."""
import functools
import json
import re
import sys
from pathlib import Path

FILE = Path(__file__).with_name("lies.json")
SHAPES = re.compile(r"[~_=]*(Tile|Plate|Brick|Wing|Wedge|Slope|Bracket|Baseplate|Arch|Cylinder|Dish|Panel|Technic|Cone|Roof|Windscreen|Window|Door|Hinge|Tail|Cockpit|Fence|Turntable)\b")
HANGS = re.compile(r"\b(Door|Shutter|Pane|Gate)\b")
TO = {"front": "to the front", "back": "to the back", "left": "to the left", "right": "to the right", "up": "up", "down": "down"}
HAND = ("front", "right", "back", "left")


def _list(words):
    words = list(dict.fromkeys(words))
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def _corners(cs):
    say = lambda p: f"{'back' if p[1] > 0 else 'front'} {'right' if p[0] > 0 else 'left'}"  # noqa: E731
    word = {"rounded": "rounded", "missing": "missing", "cut off": "cut off", "partly missing": "cut into"}
    order = sorted(cs, key=lambda p: (p[1], p[0]))
    kinds = set(cs.values())
    if not kinds - {"partly missing"}:
        return []
    if len(cs) == 3 and kinds == {"cut off"}:       # a triangle
        full = next(p for p in ((-1, -1), (1, -1), (-1, 1), (1, 1)) if p not in cs)
        return [f"its square corner is at the {say(full)}"]
    return [f"{_list([say(p) for p in order if cs[p] == k])} corner{'s' if sum(v == k for v in cs.values()) > 1 else ''} {word[k]}" for k in word if k in kinds]


def _hangs(e, kit):
    """The side a door or a shutter has its hinge on, by its upright hinge joints."""
    if not HANGS.search(e.spec.name):
        return []
    lo, hi = (kit._studs(p) for p in e.bounding_box)
    wide = 0 if hi[0] - lo[0] > hi[1] - lo[1] else 1
    pins = [kit._studs(c.position)[wide] for c in e.connectors if c.type.name.endswith("_in") and kit._hinge(c.type.name) and abs(float(c.axis.z)) > .99]
    share = {round((p - lo[wide]) / (hi[wide] - lo[wide]), 3) for p in pins}
    if not share or not (max(share) < .25 or min(share) > .75):
        return []
    return [f"its hinge is at the {(('left', 'right'), ('front', 'back'))[wide][max(share) >= .25]}"]


def _underside(e, kit):
    """The side an inverted slope's underside rises to: the kit's _top_lines turned over, the lowest surface near the middle of each side. Only
    what a second look does not speak against is said: the stud holes underneath stand away from that side (in the middle, when it rises to two
    opposite sides). Not for windows, whose sloped glass has the holes elsewhere."""
    import numpy as np
    from bricklayer.ldraw import partdata
    from bricklayer.ldraw.conversion import LDrawVec
    if "Inverted" not in e.spec.name or "Window" in e.spec.name:
        return []
    rec = partdata.record(e.ldraw_id)
    try:
        mesh = rec.collision_mesh
    except LookupError:
        return []
    if mesh is None:
        return []
    at = lambda *p: np.array(kit._studs(rec.ldraw_to_element_pose.apply(LDrawVec(*p).to_position())))  # noqa: E731
    o = at(0, 0, 0)
    lo, hi = (np.array(kit._studs(p)) for p in e.alignment_box)
    a, b, c = np.moveaxis((o + mesh.vertices @ np.array([at(1, 0, 0) - o, at(0, 1, 0) - o, at(0, 0, 1) - o]))[mesh.faces], 1, 0)
    d = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    k = abs(d) > 1e-9
    a, b, c, d = a[k], b[k], c[k], d[k]

    def height(x, y):
        u = ((x - a[:, 0]) * (c[:, 1] - a[:, 1]) - (y - a[:, 1]) * (c[:, 0] - a[:, 0])) / d
        v = ((b[:, 0] - a[:, 0]) * (y - a[:, 1]) - (b[:, 1] - a[:, 1]) * (x - a[:, 0])) / d
        hit = (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6)
        return float((a[:, 2] + u * (b[:, 2] - a[:, 2]) + v * (c[:, 2] - a[:, 2]))[hit].min()) / kit.PL if hit.any() else None
    side = {}
    for n, (x, y) in kit.SIDES.items():
        i, p, got = 0 if x else 1, [0., 0.], []
        for f in np.linspace(.12, .88, 9):
            p[i] = hi[i] - .1 if x + y > 0 else lo[i] + .1
            p[1 - i] = lo[1 - i] + f * (hi - lo)[1 - i]
            if (z := height(*p)) is not None:
                got.append(z)
        if len(got) < 3:
            return []
        side[n] = sum(got) / len(got)
    pair = ("front", "back"), ("left", "right")
    holes = [kit._studs(c.position) for c in e.connectors if c.type.name in ("antistud", "tube") and float(c.axis.z) > .99]
    if holes:
        low = min(q[2] for q in holes)
        away = sum(np.array(kit._studs(p)) for p in e.bounding_box)[:2] / 2 - np.mean([q[:2] for q in holes if q[2] < low + .05], 0)
    up = [n for q in pair for n, m in (q, q[::-1]) if side[n] > side[m] + .3]
    if up:
        if holes and set(up) != {n for n, v in kit.SIDES.items() if away @ np.array(v)[:2] > .2}:
            return []
        return [f"its underside rises to the {' and '.join(up)}"]
    for q, r in (pair, pair[::-1]):
        if min(side[n] for n in q) > max(side[n] for n in r) + .3:
            return [] if holes and max(abs(away)) > .2 else [f"its underside rises to the {q[0]} and to the {q[1]}"]
    return []


def measure(pid: str) -> str:
    """The words for one part, measured by the kit."""
    import robot as kit
    e = kit.el(pid)
    if not SHAPES.match(e.spec.name):
        return ""
    out = []
    if (top := kit._top_lines(e)) and (m := re.match(r"the top (falls to|is a hump, low at) the (.*?) at rot 0", top[0])):
        out.append(f"the top {m[1]} the {m[2]}")
    out += _underside(e, kit)
    sides = {n for c in e.connectors if c.type.name in ("stud", "open_stud") and abs(float(c.axis.z)) < .01
             for n, v in kit.SIDES.items() if kit._dist((float(c.axis.x), float(c.axis.y)), v) < .02}
    if len(sides) == 4:
        out.append("side studs on all four sides")
    elif sides:
        out.append(f"side studs point {_list([TO[s] for s in HAND if s in sides])}")
    out += _hangs(e, kit)
    long = kit._long_edge_lines(e)
    if long and (m := re.match(r"its long edge lies (\w+) at rot 0", long[0])):
        out.append(f"its long edge is at the {m[1]}")
    beside = kit._out_lines(e)
    if beside and not long:
        if m := re.match(r"(its [\w ]+?|what stands out of its cell)(?: \[\d+\])? (?:lies|points?) (?:to the )?(front|back|left|right) at rot 0", beside[0]):
            out.append(f"{'it reaches out' if m[1][0] == 'w' else m[1] + ' reaches'} {TO[m[2]]}")
        elif m := re.match(r"(its [\w ]+?|what stands out of its cell)(?: \[\d+\])? (?:lies|points?) down .*along the (\w+) edge at rot 0", beside[0]):
            out.append(f"{'it' if m[1][0] == 'w' else m[1]} reaches down along the {m[2]}")
    if not long and not (beside and "what stands out" in beside[0]) and "Inverted" not in e.spec.name:    # there the cell is not the part, and its corners say nothing; nor do those of a slope that is cut away underneath
        out += _corners(kit._corners(pid))
    ends: dict[str, list[str]] = {}
    for l in kit._pin_lines(e):
        for k, s in re.findall(r"(pin|axle) \[\d+\] points (front|back|left|right) at rot 0", l):
            ends.setdefault(k, []).append(s)
    out += [f"its {k} points {TO[s[0]]}" if len(set(s)) == 1 else f"its {k}s point {_list([TO[w] for w in HAND if w in s])}" for k, s in sorted(ends.items())]
    return "; ".join(dict.fromkeys(out))


@functools.lru_cache(maxsize=1)
def _all() -> dict[str, str]:
    if not FILE.is_file():
        return {}
    return {pid: words for words, ids in json.loads(FILE.read_text()).items() for pid in ids.split()}


def lies(pid: str) -> str:
    return _all().get(pid, "")


def _write(found, to):
    by: dict[str, list[str]] = {}
    for pid in sorted(found):
        by.setdefault(found[pid], []).append(pid)
    to.write_text("{\n" + ",\n".join(f"{json.dumps(w)}: {json.dumps(' '.join(by[w]))}" for w in sorted(by)) + "\n}\n")


if __name__ == "__main__":
    part = lambda k: FILE.with_name(f"lies-{k}.part")  # noqa: E731
    if sys.argv[1:2] == ["--join"]:
        _write({p: w for k in range(int(sys.argv[2])) for w, ids in json.loads(part(k).read_text()).items() for p in ids.split()}, FILE)
    else:
        import hands  # noqa: F401  (finds the kit)
        from bricklayer.parts.catalog import all_parts
        k, n = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (0, 1)
        found = {}
        for pid in sorted(s.ldraw_id for s in all_parts())[k::n]:
            try:
                if w := measure(pid):
                    found[pid] = w
            except Exception as e:
                print(pid, type(e).__name__, e, file=sys.stderr)
        _write(found, part(k) if n > 1 else FILE)
