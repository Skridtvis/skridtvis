"""fullcheck.py : the whole model as ONE model on the robot's own connection and collision data. Names slices, not parts.
Then runs the named checks (kit/checks) on the whole and writes state/checks.json. Exit code 1 when a published file holds lines the
kit cannot read; they are named first."""
import sys, os, json, time, collections
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from slicekit import *
from slicekit import _kit, _kit_read, _studs
W = workspace()
G = json.load(open(os.path.join(W, "GRID.json")))["slices"]; t0 = time.time()
r = Slice("whole"); own = {}; per = {}
def key(p): return (p.content.ldraw_id, tuple(round(float(v), 2) for v in _studs(p.center)))
for n, g in G.items():
    f = os.path.join(W, "published", n + ".ldr")
    if not os.path.exists(f): continue
    m, lost = _kit_read().read(f)
    if lost: print(_kit_read().said(lost, n + ".ldr"))
    for k, c in lost.items(): r._lost[k] = r._lost.get(k, 0) + c
    for i, dx in enumerate(g["places"]):
        for p in m.flattened_placements:
            t = p.pose.translation
            q = r.m.add_raw(p.content, bl.Pose(rotation=p.pose.rotation, translation=bl.Position(t.x + dx, t.y, t.z)))
            own[key(q)] = f"{n}#{i+1}" if len(g["places"]) > 1 else n
print("placed", r.m.brick_count, "parts in %.0f s" % (time.time() - t0)); t0 = time.time()
cols, inter, comps = r._state()  # as check() counts: an interlock is a joint, not a collision, and joins the groups it holds
pairs = collections.Counter(); ex = {}
for a, b in cols:
    k = tuple(sorted((own.get(key(a), "?"), own.get(key(b), "?")))); pairs[k] += 1; ex.setdefault(k, (a, b))
print("collisions:", len(cols), "(%.0f s)" % (time.time() - t0))
for k, c in pairs.most_common(40):
    a, b = ex[k]; print(f"  {c:5d} {k[0]} x {k[1]}   e.g. {a.content.ldraw_id} {_kit(a.center)} | {b.content.ldraw_id} {_kit(b.center)}")
if inter: print("interlocks (joints, allowed):", len(inter))
for a, b in inter[:12]:
    print(f"        {own.get(key(a), '?')} x {own.get(key(b), '?')}   {a.content.ldraw_id} {_kit(a.center)} | {b.content.ldraw_id} {_kit(b.center)}")
print("pieces:", len(comps), [len(c) for c in comps[:12]])
for c in comps[:40]:
    print("  ", len(c), dict(collections.Counter(own.get(key(p), "?") for p in c).most_common(8)))
os.makedirs(os.path.join(W, "state"), exist_ok=True)
json.dump(dict(parts=r.m.brick_count, collisions=len(cols), interlocks=len(inter), pieces=len(comps), **({"not_read": sum(r._lost.values())} if r._lost else {})), open(os.path.join(W, "state", "fullcheck.json"), "w"))
# the named checks on the whole (kit/checks); waivers in checks-waivers.json beside GRID.json. Rows name parts, not slices:
# a part's slice is the one whose box holds its position (see the lines above).
import checks
rows, info = checks.run(r, waivers=os.path.join(W, "checks-waivers.json"))
print(checks.report(rows, info))
json.dump({"info": info, "rows": rows}, open(os.path.join(W, "state", "checks.json"), "w"), indent=1, default=str)
sys.exit(1 if r._lost else 0)
