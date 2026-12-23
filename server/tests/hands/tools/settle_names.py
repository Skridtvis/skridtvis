"""Bring a raw recording's automatic names in line with the hands.

The kit counts a refused op when it makes up names (p12_3001), the hands do not (a refused op leaves no trace), so a
recorded build that refers to automatic names would miss its hosts. This runs the recording on the unchanged kit and on
the hands side by side and renames the references. Usage: settle_names.py RAW.json OUT.json
"""
import json
import sys

from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[3]))
from hands.draft import Draft, Limits  # noqa: E402
from hands.engine import Slice  # noqa: E402
from hands.ops import run_op  # noqa: E402

raw = json.load(open(sys.argv[1]))
kit, d, ren, out = Slice("m"), Draft(Limits(seconds=600)), {}, []


def refs(v):
    return ren.get(v, v) if isinstance(v, str) else [refs(x) for x in v]


for op in raw["ops"]:
    mine = dict(op)
    for k in ("on",) + (("name",) if op["op"] == "remove" else ()):
        if mine.get(k) is not None:
            mine[k] = refs(mine[k])
    out.append(mine)
    before = set(kit.m.names)
    try:
        run_op(kit, op)
        new = [n for n in kit.m.names if n not in before]
    except Exception:
        new = []
    res = d.run([mine])["results"][0]
    if res["ok"] and op["op"] != "remove" and len(new) == len(res["names"]):
        ren.update({a: b for a, b in zip(new, res["names"]) if a != b})
raw["ops"] = out
json.dump(raw, open(sys.argv[2], "w"), separators=(",", ":"))
print(sys.argv[1], len(out), "ops,", d.parts, "parts,", len(out) - len(d.journal), "refused")
