"""Writes kit/known_joints/library_joints.json from the ready-made assemblies ("Shortcut" files) of the LDraw parts library.

    LDRAW_DIR=/path/to/ldraw python tests/check/tools/library_joints.py

Which assemblies are taken, and what may move in them, was decided by hand (FAMILIES). Taken: what the maker sells as
one thing or what is pressed, snapped or pushed together. Left out, because it only lies, slides or was never shown to
hold: rails side by side, lids of boxes and shakers, forklifts and ladders on their rails, parts still on their sprue, rocks
in two halves, round plates lying in a launcher.
"""
import json
import os
import sys
from pathlib import Path

import bricklayer as bl
import fcl
import numpy as np

ROOT = Path(__file__).parents[3]
sys.path.insert(0, str(ROOT))
from bricklayer.geometry.collision import pose_resting, relative_pose  # noqa: E402
from bricklayer.ldraw.partdata import record  # noqa: E402

from kit_path import KIT  # noqa: E402
from check import _placement  # noqa: E402
from known_joints.known import plain  # noqa: E402
from check.ldraw import read  # noqa: E402

# family: (what may move, files). "none": nothing. "x", "y", "z": turns about that axis of the second part, through its
# origin ("hub": of the first part, through the first part's origin). "wheel": turns about its axle, found from its shape.
FAMILIES = {
    "glass in its frame": ("none", "11293c01 13760c01 17454c01 30185c01 4033c01 4035c01 4181c01 4182c01 45406c01 45706p01c01 89648c01 73878c01 2928c01"),
    "headgear and what is pushed into it": ("none", "10907c01 11303c01 2544c01 30114c01 4506c01 53450c01 61189c01 6122c01"),
    "figure": ("none", "43418-f1 43743-f1 43743-f2 6260c01 2699c01 10679b 37702c01"),
    "figure, arm on torso": ("x", "100811 11408 73141 73152 73161 73441 92456 92815 92816"),
    "figure, legs on hips": ("hub x", "101117 101347 11403 11407 15875 16530 16925 19193 20379 20381 2241 2246 2268 26490 36187 "
                             "36198 59794 92817 92818 92819 92820"),
    "animal or food of several parts": ("none", "18904c01 2547ac01 2547ac02 2547bc01 2547bc02 6026c01 76409c01 33048c01 33172c01"),
    "flower on its stem": ("y", "24855c01 24855c02 3741ac01 3741ac03 3741ac04 3741ac05 3741ac06 99249c01 99249c02 99249c03"),
    "tyre on its rim": ("wheel", "15038c01 2996c01 32123ac01 3464c01 3464c02 3464c03 3739c01 4265ac01 4624c04 49294c01 50862c01 56904c01 "
                        "71720c01 71720c02 84772p01c01 85489ac01 64248 22969ac01 32004bc01 32248 6577c01 6580bc01"),
    "wheel on its axle": ("wheel", "26021c01 38339c01 4719c01 4719c03 4789c01"),
    "turntable": ("y", "3403c01 61485c01 76421"),
    "two halves of one part": ("none", "20033 23999 28925 65781 92709 54779 59278 62792 71958c01"),
    "handle, lid, door or jaw on its hinge": ("none", "12884c01 48245c01 95343c01 19001 2042c01 3997c01 4000c01 2044c01 4220ac01"),
    "parts pressed or snapped together": ("none", "2580c01 73264 958c01 15391c01 15403c01 23922c01 69767c02 303c01 65128c01p01 76319 69963c01 32495c01 41894c01 57518c01 "
                                  "88323c01 88323c03 91347c01-f1"),
    "steel ball in its socket": ("ball", "92911c01"),
    "shock absorber": ("slide y", "41475-f1 41475-f2"),
}
NEAR = 1.0  # shapes this close touch, as in check/meet.py


def placed(name):
    text = (Path(os.environ["LDRAW_DIR"]) / "parts" / f"{name}.dat").read_text(errors="replace")
    parts = read("".join(l.replace("1 16 ", "1 4 ", 1) + "\n" for l in text.splitlines() if l.startswith("1 ")), None).placed
    return [(plain(p.part), p, _placement(bl.Element(p.part, bl.Color.WHITE), p.part, p.position, p.rotation).collision_body) for p in parts]


def touch(a, b):
    pose_resting(b.collider, relative_pose(a, b))
    two = a.collider.static, b.collider.resting
    return fcl.collide(*two, fcl.CollisionRequest(), fcl.CollisionResult()) or fcl.distance(*two, fcl.DistanceRequest(), fcl.DistanceResult()) <= NEAR


def tree(parts):
    """Each part once, joined to the one that touches the most others, or to one already joined."""
    n = len(parts)
    near = {i: [j for j in range(n) if j != i and touch(parts[i][2], parts[j][2])] for i in range(n)}
    done = [max(near, key=lambda i: len(near[i]))]
    out = []
    for i in done:
        for j in near[i]:
            if j not in done:
                done.append(j)
                out.append((i, j))
    return out


def axle(part):
    """The axis of a round part: the one direction in which its size differs from the two equal others."""
    size = record(part).collider.hi - record(part).collider.lo
    odd = int(np.argmax([abs(size[(k + 1) % 3] - size[(k + 2) % 3]) < 0.6 and abs(size[k] - size[(k + 1) % 3]) for k in range(3)]))
    assert abs(size[(odd + 1) % 3] - size[(odd + 2) % 3]) < 0.6, (part, size)
    return odd


def even(part, k):
    """Whether the part looks the same from both ends of this axis, as far as its size tells."""
    c = record(part).collider
    return bool(abs(c.lo[k] + c.hi[k]) < 0.3)


def rows():
    seen, slides = {}, {}
    for family, (free, files) in FAMILIES.items():
        for name in files.split():
            parts = placed(name)
            for i, j in tree(parts):
                if free == "hub x" and parts[i][0] not in ("92248", "1015152"):
                    i, j = j, i
                (a, p, _), (b, q, _) = parts[i], parts[j]
                turn, shift = p.rotation.T @ q.rotation, p.rotation.T @ (q.position - p.position)
                row = {"kind": family, "from": name, "a": a, "b": b}
                unit = np.eye(3)
                if free == "none":
                    row |= {"pa": shift, "pb": np.zeros(3), "turn": turn.reshape(-1)}
                elif free == "ball":
                    row |= {"pa": shift, "pb": np.zeros(3)}
                elif free == "hub x":
                    row |= {"pa": np.zeros(3), "pb": -turn.T @ shift, "ua": unit[0], "ub": turn.T @ unit[0]}
                else:
                    k = axle(b) if free == "wheel" else "xyz".index(free[-1])
                    row |= {"pa": shift, "pb": np.zeros(3), "ua": turn @ unit[k], "ub": unit[k]}
                    if free == "wheel" and even(b, k):
                        row["either_way"] = True
                    if free.startswith("slide"):
                        slides.setdefault((a, b), []).append(row)
                        continue
                key = (a, b, *np.round(np.concatenate([np.asarray(row[x], float).reshape(-1) for x in ("pa", "pb", "turn", "ua", "ub") if x in row]), 2).tolist())
                seen.setdefault(key, row)
    for two in slides.values():
        first = two[0]
        along = [float((r["pa"] - first["pa"]) @ first["ua"]) for r in two]
        seen[first["a"], first["b"]] = first | {"slide": np.array([min(along), max(along)])}
    return [{k: (np.round(v, 4) + 0.0).tolist() if isinstance(v, np.ndarray) else v for k, v in r.items()} for r in seen.values()]


if __name__ == "__main__":
    out = rows()
    head = ("Places of parts in ready-made assemblies of the LDraw.org Parts Library (https://library.ldraw.org/), by the authors named in "
            "those files, CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). Changed: only the place of one part "
            "relative to another was taken.")
    (KIT / "known_joints" / "library_joints.json").write_text(
        '{"source": ' + json.dumps(head) + ',\n"rows": [\n' + ",\n".join(json.dumps(r, separators=(",", ":")) for r in out) + "\n]}\n")
    print(len(out), "places,", len({(r["a"], r["b"]) for r in out}), "pairs of parts")
