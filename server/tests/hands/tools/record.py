"""Record a kit build script as ops in the hands' format (hands/OPS.md), with every direct placement as its own op.

Usage: record.py SCRIPT OUT.json [script args]     KIT = the kit folder the script should use.
Run it on a COPY of a script, outside the skill's and the workspace's folders. Dry probes are not ops and are left out.
Nothing is written but OUT.json: save() is switched off.
The fixture holds the ops, and the model the script itself ended with (LDraw part lines), so a replay can be held
against a run that never went through the hands.
"""
import inspect
import json
import os
import runpy
import sys

KIT = os.environ["KIT"]
sys.path.insert(0, KIT)
import robot as R  # noqa: E402
import slicekit as SK  # noqa: E402

REN = {"col": "colour", "p": "part", "via_col": "via_colour"}
rec, depth, robots = [], [0], []


def plain(v):
    if isinstance(v, (tuple, list, range)):
        return [plain(x) for x in v]
    if isinstance(v, dict):
        return {k: plain(x) for k, x in v.items()}
    return v


def wrap(cls, kind):
    orig = getattr(cls, kind)
    sig = inspect.signature(orig)

    def w(self, *a, **k):
        if depth[0]:
            return orig(self, *a, **k)
        if self not in robots:
            robots.append(self)
        depth[0] += 1
        err = None
        try:
            return orig(self, *a, **k)
        except Exception as e:
            err = e
            raise
        finally:
            depth[0] -= 1
            args = dict(sig.bind(self, *a, **k).arguments)
            args.pop("self")
            args.update(args.pop("kw", None) or {})
            if not args.pop("dry", False):
                op = {"op": kind}
                for n, v in args.items():
                    d = sig.parameters[n].default if n in sig.parameters else inspect._empty
                    if v is None or (d is not inspect._empty and v == d):
                        continue
                    op[REN.get(n, n)] = plain(v)
                if kind in ("put", "turn"):
                    op["at"] = [op.pop("x"), op.pop("y"), op.pop("h")]
                rec.append({"robot": robots.index(self), "ok": err is None, "op": op})
    setattr(cls, kind, w)


for k in ("base", "stack", "attach", "attach_pair", "standoff", "reach", "chain", "remove"):
    wrap(R.Robot, k)
for k in ("put", "turn", "pose"):
    wrap(SK.Slice, k)
R.Robot.save = lambda self, *a, **k: None
script, out = sys.argv[1:3]
sys.argv = [script] + sys.argv[3:]
try:
    runpy.run_path(script, run_name="__main__")
finally:
    main = max(range(len(robots)), key=lambda i: sum(r["robot"] == i for r in rec))
    ldr = [l for l in robots[main].ldraw().splitlines() if l.startswith("1 ")]
    ops = [r["op"] for r in rec if r["robot"] == main]
    with open(out, "w") as f:
        json.dump({"script": os.path.basename(script), "refused": sum(not r["ok"] for r in rec if r["robot"] == main),
                   "ops": ops, "ldr": ldr}, f, separators=(",", ":"))
    print("recorded", len(ops), "ops of robot", main, "of", len(robots), "; parts", len(ldr), file=sys.stderr)
