"""Pediment of two bars on plain studs, in a piece of wall.  ~/.build-with-bricks/python gable_large.py [width] [point] [flush] -> gable-large-<width>-<point>.ldr (with -flush),
in the folder you stand in, or the one OUT names; it says where. Page: library/knowledge/gable-large.md.
width = level moulding in studs: 12, 13, 16 or 17. point = plug, cut, lap (or flat: both cut ends in one layer: collides).
flush = nothing of the fixing shows: moulding row, foot and point bricks in the wall's colour, the point on 3700 + pin 4274 + 6141; even widths only."""
import sys, os
from math import acos, ceil, degrees, hypot, sqrt
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))          # the kit folder
from slicekit import Slice

SIZES = {12: (5.5, 6), 13: (6, 7), 16: (7.5, 8), 17: (8, 10)}   # width: foot stud to middle line; foot hole to point hole, along the bar
PLATE = {1: "3024", 2: "3023b", 3: "3623", 4: "3710", 6: "3666", 8: "3460"}; TILE = {1: "3070b", 2: "3069b", 3: "63864", 4: "2431", 6: "6636", 8: "4162"}
# lengths along the bar, lower end first: joints never above each other. Short layer = N - 1 (two kinds), long = N; tiles short, tiles long
LAYERS = {6: ((3, 2), (2, 3), (4, 2), (3, 2), (6,)), 7: ((4, 2), (2, 4), (3, 4), (6,), (4, 3)), 8: ((4, 3), (3, 4), (6, 2), (4, 3), (8,)), 10: ((6, 3), (3, 6), (4, 6), (6, 3), (6, 4))}
MOULDING = {12: ((6, 6), (4, 4, 4), (4, 4, 4)), 13: ((6, 1, 6), (3, 4, 3, 3), (3, 4, 3, 3)), 16: ((8, 8), (6, 4, 6), (4, 8, 4)), 17: ((8, 1, 8), (6, 3, 2, 6), (4, 4, 1, 4, 4))}


def box(x0, x1, y0=0, y1=2):
    return {(x, y) for x in range(int(x0), int(x1)) for y in range(y0, y1)}


def gable(M=12, point="plug", flush=False):
    if M not in SIZES or point not in ("plug", "cut", "lap", "flat"): raise SystemExit(__doc__)
    if flush and M % 2: raise SystemExit("flush: only at even widths (12, 16). At an odd one the jumper that holds the point stays in view")
    host = "tan" if flush else "white"; D, N = SIZES[M]; S1, S2, L, TS, TL = LAYERS[N]
    rise = round(2.5 * sqrt(N * N - D * D)); far = hypot(D, rise / 2.5)   # foot stud to point stud: plates up; studs along the slope
    c = D / far; s = rise / 2.5 / far; e = (far - N) / 2                  # cosine, sine; the bar's error, half at each end
    r = Slice("gable-large-%d-%s%s" % (M, point, "-flush" * flush)); t = r.turn; cx = M / 2 + 2; W = M + 4
    B = 1; H = B + .5; F = B + 3; Z0 = F + 1.75; P = F + rise; ZP = P + 1.75; TOP = P + 5   # rows of hosts: moulding B, feet F, point P; Z = studs
    hosts = {F: box(cx - D - .5, cx - D + .5, 0, 1) | box(cx + D - .5, cx + D + .5, 0, 1), P: box(cx - 1, cx + 1, 0, 1) if M % 2 == 0 else box(cx - .5, cx + .5, 0, 1)}
    # ---- wall: one plate a course; white where the field shows
    r.cover("plates", "tan", box(0, W), 0)
    for x in range(2, W - 2): r.put("87087" if min(x - 2, W - 3 - x) in (0, 1, 4, 7) else "3005", host, x, 0, B)
    for f, cells in hosts.items():
        if f == P and flush: r.put("3700", host, cx - 1, 0, P); continue
        for x, y in cells: r.put("87087", host, x, y, f)
    for h in range(B, TOP):
        free = box(0, W) - (box(2, W - 2, 0, 1) if h < F else set())
        for f, cells in hosts.items(): free -= cells if f <= h < f + 3 else set()
        u = ((ZP - h) / 2.5 - .5 / c) * c / s                             # half width of the field at this course
        half = cx % 1; w = min(ceil(u - half) + half, D - .5) if u > 0 and h >= F else 0
        white = (box(cx - w, cx + w, 0, 1) if w > 0 else set()) & free
        if white: r.cover("plates", "white", white, h)
        r.cover("plates", "tan", free - white, h)
    # ---- level moulding: three plate layers, then tiles
    A, Q, TQ = MOULDING[M]
    for y, kind, lens in ((-.4, PLATE, A), (-.8, PLATE, Q), (-1.2, PLATE, A), (-1.6, TILE, TQ)):
        x = 2
        for m in lens: t(kind[m], "white", "front", "up", x, y, H); x += m
    # ---- the point's stud, on the middle line
    if flush: r.pose("4274", "white", "up", "left", (cx, 0, ZP), point=(0, 0, 0)); r.pose("6141", "white", "front", "up", (cx, 0, ZP), point=(0, 0, 0))
    elif M % 2 == 0: t("15573", "tan", "front", "up", cx - 1, -.4, ZP - 1.25)
    else: t("3024", "tan", "front", "up", cx - .5, -.4, ZP - 1.25)

    # ---- bars: side 1 = right; a = studs along the bar from its lower end; back = y of the layer's back; foot hole at .5
    def bar(side, part, start, length, back):
        a = start + length / 2 - .5 + e
        r.pose(part, "white", (0, -1, 0), (-side * s, 0, -c), (cx + side * (D - a * c), back, Z0 + 2.5 * a * s), point=(0, 0, 0))

    def run(side, lens, back, kind=PLATE, start=0):
        for m in lens: bar(side, kind[m], start, m, back); start += m

    def cut(side, back):                                                  # tiles with a 45 degree end, the long edge on top
        run(side, TS, back, TILE); a = N - 1 + e
        r.pose("5091" if side == 1 else "5092", "white", (0, -1, 0), (s, 0, side * c), (cx + side * (D - a * c), back, Z0 + 2.5 * a * s), point=(0, 0, 0))
    for side in (1, -1): run(side, S1, 0)
    run(1, S2, -.4); bar(1, "35480", N - 1, 2, -.4); run(1, L, -.8)         # right bar: round end behind
    run(-1, L, -.4); run(-1, S2, -.8); bar(-1, "35480", N - 1, 2, -.8)      # left bar: round end in front, both on the point's stud
    if point == "plug":
        for side in (1, -1): run(side, TL, -1.2, TILE)
        r.pose("24246", "white", "front", "down", (cx, -1.2, ZP), point=(0, 0, 0))
    if point == "flat": cut(1, -1.2); cut(-1, -1.2)
    if point == "cut": run(1, L, -1.2); cut(1, -1.6); cut(-1, -1.2)
    if point == "lap":
        T = {4: (4,), 5: (3, 2), 6: (6,), 8: (8,)}[N - 2] + (3,)
        run(-1, T, -1.2, TILE); run(1, S2, -1.2); run(1, T, -1.6, TILE)
    print("width %d: slope %.1f degrees, rise %d plates, bar %.4f stud off" % (M, degrees(acos(c)), rise, abs(far - N)))
    return r


if __name__ == "__main__":
    a = sys.argv[1:]; r = gable(int(a[0]) if a else 12, a[1] if len(a) > 1 else "plug", "flush" in a[2:]); out = os.path.abspath(os.environ.get("OUT") or "."); os.makedirs(out, exist_ok=True)
    r.report(); print(r.check()); r.rules()
    f = os.path.join(out, r.title + ".ldr"); open(f, "w").write(r.ldraw()); print("written:", f)
