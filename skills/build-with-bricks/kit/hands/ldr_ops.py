"""A finished model (LDraw text) as steps for the hands: every part where it stands. put where it is upright on the grid, else pose.
Uses the kit beside it (or KIT) only to know where the centre of a part's body is. ops(path) -> (steps, the part lines)."""
import sys
from pathlib import Path
import os
sys.path.insert(0, os.environ.get("KIT") or str(Path(__file__).resolve().parents[1]))
import numpy as np  # noqa: E402
import slicekit as SK  # noqa: E402
import bricklayer as bl  # noqa: E402


def ops(path, only=None):
    m, text, out = bl.read_ldraw(str(path)), lines(path), []
    assert len(text) == len(m.flattened_placements), 'the file has lines that the part data does not know'
    for i, p in enumerate(m.flattened_placements):
        if only is not None and i not in only:
            continue
        e, rot = p.content, np.array([[float(v) for v in r] for r in p.pose.rotation.entries])
        t = p.pose.translation.to_stud_units()
        t = np.array([float(t.x), float(t.y), float(t.z)])
        lo, hi = SK.body(e)
        c = rot @ ((np.array(lo, float) + np.array(hi, float)) / 2) + t
        out.append({"op": "pose", "part": e.ldraw_id, "colour": int(text[i].split()[1]), "name": f"n{i}",
                    "up": [round(float(v), 9) for v in rot[:, 2]], "front": [round(float(-v), 9) for v in rot[:, 1]],
                    "centre": [round(float(c[0]), 7), round(float(c[1]), 7), round(float(c[2] / .4), 7)]})
    return out


def apart(a, b):
    """The largest difference of any number between two lists of part lines (LDU, turns in their own units); parts and colours must match."""
    worst = (0.0, 0.0)
    if len(a) != len(b):
        return None
    for x, y in zip(a, b):
        x, y = x.split(), y.split()
        if x[1] != y[1] or x[14].lower() != y[14].lower():
            return None
        d = [abs(float(p) - float(q)) for p, q in zip(x[2:14], y[2:14])]
        worst = (max(worst[0], *d[:3]), max(worst[1], *d[3:]))
    return worst


def lines(path):
    return [l.strip() for l in open(path, encoding="utf-8", errors="replace") if l.startswith("1 ")]


if __name__ == "__main__":      # ~/.build-with-bricks/python ldr_ops.py IN.ldr STEPS.json [PREFIX]: a group laid out or turned elsewhere, as steps for the hands
    import json
    steps = ops(sys.argv[1]); pre = sys.argv[3] if len(sys.argv) > 3 else "n"
    for s in steps:
        s["name"] = pre + s["name"][1:]
    Path(sys.argv[2]).write_text(json.dumps(steps)); print(f"{len(steps)} steps; send at most 200 at once")
