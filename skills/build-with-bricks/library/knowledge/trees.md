# A Christmas tree

Leaves 32607 at free angles on the edge studs of round discs whose width goes up and down on the way to the top, so the outline is ragged and
not a stair. What follows gives 318 parts, 14 studs wide, 45 plates high, and runs about a minute.

1. **Trunk and discs.** One disc every third layer, widths `W` from the bottom: 12, 10, 8, 10, 8, 6, 8, 6, 4, 6, 4, 4, 2. Between two discs two
   layers of a smaller round core, hidden. Fewer or smaller widths give a smaller tree.
2. **Leaves,** from the outermost stud inward, each turned outward; on every other stud one round plate 6141 lifts the leaf over its neighbour.
   `keep()` takes off what hits; then the next angle. Studs left bare lie under the discs above.

```python
import contextlib, io, math, random
from slicekit import Slice
r = Slice("tree"); rnd = random.Random(5); DG, G = "dark_green", "green"
W = (12, 10, 8, 10, 8, 6, 8, 6, 4, 6, 4, 4, 2); H = 6                       # H: where the lowest disc lies
ONE = {6: "11213", 4: "60474", 2: "4032a"}; QUARTER = {12: ("6003", 6), 8: ("30565", 4)}
def disc(d, h, odd=0):
    if d in QUARTER:
        p, n = QUARTER[d]
        for x, y, t in ((0, -n, 0), (0, 0, 1), (-n, 0, 2), (-n, -n, 3)): r.put(p, DG, x, y, h, t)
    elif d == 10:                                                           # a 4 x 10 between two 2 x 8
        for p, a, b in (("3030", -5, -2), ("3034", -4, -4), ("3034", -4, 2)): r.put(p, DG, b if odd else a, a if odd else b, h, odd)
    else: r.put(ONE[d], G if d == 6 else DG, -d / 2, -d / 2, h)             # 11213 was in no set in dark green
for h in (0, 3): r.put("3941", "reddish_brown", -1, -1, h)
for i, d in enumerate(W):
    disc(d, H + 3 * i, i % 2)
    if i + 1 < len(W):
        a, b = sorted((d, W[i + 1])); core = 6 if b == 10 and a == 8 else 4 if a >= 6 else 2
        for k in (1, 2): disc(core, H + 3 * i + k)
edge = []
for _, c in r.free(None, ["stud", "open_stud"]):
    x, y, h = float(c.position.x), float(c.position.y), round(float(c.position.z) * 3)
    inward = W[(h - H) // 3] / 2 - math.hypot(x, y)
    if inward <= 2.2: edge.append((inward, x, y, h))
with contextlib.redirect_stdout(io.StringIO()):                             # each refused try would print a line
    for _, x, y, h in sorted(edge):
        for n in ((1, 0, 2) if (math.floor(x) + math.floor(y)) % 2 else (0, 1, 2)):
            pegs = [r.keep(r.put("6141", G, x - .5, y - .5, h + k))[0] for k in range(n)]; leaf = None
            for t in (0, 15, -15, 30, -30, 45, -45, 60, -60) if all(pegs) else ():
                a = math.atan2(y, x) + math.radians(t + rnd.uniform(-5, 5) - 45)   # its leaves point 45 degrees off its front
                leaf, _ = r.keep(r.pose("32607", G if rnd.random() < .25 else DG, "up", (math.cos(a), math.sin(a), 0), (x, y, h + n), point=2))
                if leaf: break
            if leaf: break
            for p in pegs:
                if p: r.remove(p)
print(r.report())
```

The tree stands round x = y = 0; the trunk's underside is at h 0. Every part was made in the colour used here; whether it is on sale today, look.
Left out: candles and the star. Each leaf, and each 6141 with its leaf, turns by hand (K-TURN).
