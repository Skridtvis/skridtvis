"""Small classic cornice with console brackets, round both front corners of a house.
~/.build-with-bricks/python cornice_small.py [FRONT] [SIDE] [WALL COLOUR] [CORNICE COLOUR] [--wall-height PLATES] [--open-top] -> cornice-<front>x<side>.ldr,
in the folder you stand in, or the one OUT names; it says where. Page: library/knowledge/cornice-small.md.
FRONT, SIDE: studs, even; FRONT 12 or more (24), SIDE 6 or more (8). Multiples of 6 give an even row on the front. Colours: tan, white.
--wall-height: plain wall under the cornice, in plates (12). --open-top: studs on the slab from 1 stud behind the wall's face inwards, for a
parapet or a roof; tiles in front. Front face y 0, left face x 0, right face x FRONT; the sides are cut open at y SIDE."""
import argparse, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))          # the kit folder
from slicekit import Slice, made

PLATE = {(1, 3): "3623", (2, 3): "3021", (1, 4): "3710", (2, 4): "3020", (1, 6): "3666", (2, 6): "3795"}    # (across, front to back)
INVERTED = {4: "3395", 2: "11203"}
TILE = {4: "2431", 3: "63864", 2: "3069b"}


def cut(a, b, sizes):
    """a to b in the largest sizes that fit: [(start, size), ...]."""
    out = []
    while a < b: n = next(s for s in sizes if s <= b - a); out.append((a, n)); a += n
    return out


def front_brackets(W):
    """The studs of the front's brackets: the first 1 stud from the corner, then bracket 1, gap 2. A front off this rhythm gets gaps of 1 at both ends."""
    n = -(-W // 3); short = 3 * n - W               # brackets; gaps to close by 1 stud
    if W % 6 and short % 2: n += 1; short += 3      # keep both ends alike
    gaps = [2] * (n - 1)
    for i in range(short // 2): gaps[i] -= 1; gaps[-1 - i] -= 1
    xs = [1]
    for g in gaps: xs.append(xs[-1] + 1 + g)
    return xs


def cornice(front=24, side=8, wall="tan", trim="white", wall_height=12, open_top=False):
    if front % 2 or side % 2 or front < 12 or side < 6 or wall_height < 3: raise SystemExit("FRONT and SIDE must be even, FRONT 12 or more, SIDE 6 or more, the wall 3 plates or more")
    W, D, T, C, H = front, side, wall, trim, wall_height      # H = foot of the cornice
    r = Slice("cornice-%dx%d" % (W, D)); FX, SY = front_brackets(W), list(range(1, D, 3))
    long = (4, 2) if made("3395", C) else (2,)      # the 2x4 inverted tile only where a set had it in this colour; without set data the 2x2 alone

    def band(a, d):
        """Cells of a U that starts at a (negative: in front of the wall) and is d deep; open at the back."""
        return {(x, y) for x in range(a, W - a) for y in range(a, D) if y < a + d or x < a + d or x >= W - a - d}

    def both(part, x, width, y, h, left, right):
        """The same part on the left side and, mirrored, on the right; width = its size along x; left, right = rot."""
        r.put(part, C, x, y, h, left); r.put(part, C, W - x - width, y, h, right)

    def underside(h, out, x0, x1, y1):
        """Inverted tiles 2 deep, their front edge `out` studs before the wall: the corners, the front from x0 to x1, the sides to y1."""
        both("11203", -out, 2, -out, h, 0, 0)
        for x, n in cut(x0, x1, long): r.put(INVERTED[n], C, x, -out, h)
        for y, n in cut(x0, y1, long): both(INVERTED[n], -out, 2, y, h, int(n == 4), int(n == 4))

    def plates(h, a, b, c, at, deep, narrow):
        """Plates front to back, `deep` long, their front edge at `at`: side by side on the front from a to b, on the sides from a to c."""
        for x, n in [(a, 1)] * narrow + cut(a + narrow, b, (2, 1)): r.put(PLATE[n, deep], C, x, at, h, 1)
        for y, n in [(a, 1)] * narrow + cut(a + narrow, c, (2, 1)): both(PLATE[n, deep], at, deep, y, h, 0, 0)

    def layer(h, at, deep, narrow, end):
        """A whole layer of such plates, with a large plate at each corner."""
        both({4: "3031", 6: "3958"}[deep], at, deep, at, h, 0, 0); plates(h, at + deep, W - at - deep, end, at, deep, narrow)

    def bracket(face, a, h):
        """1 wide, 5 plates tall, on a brick with two side studs; a = the stud along the wall."""
        r.put("32952", C, *{"front": (a, 0, h, 0), "left": (0, a, h, 3), "right": (W - 1, a, h, 1)}[face])
        def t(part, near, thick, hh, up):           # near, thick: distance from the wall, thickness (studs)
            x, y = {"front": (a, -near - thick), "left": (-near - thick, a), "right": (W + near, a)}[face]; r.turn(part, C, face, up, x, y, hh)
        t("3023b", 0, .4, h, "left" if face == "front" else "front")    # upright plate on both side studs: the hold
        t("3024", .4, .4, h + 2.5, "up"); t("49307", .8, .8, h + 2.5, "up")     # upper half: a plate, then the roll
        t("54200", .4, .4, h, "down")               # lower half: the slope, thick end up

    # the wall: bricks, the rest in plates on top
    for c in range(H // 3): r.course(3 * c, [(0, W, 0, 2, T), (0, 2, 2, D, T), (W - 2, W, 2, D, T)], turn=c)
    for h in range(H - H % 3, H): r.cover("plates", T, band(0, 2), h)
    # 0 to 3, the moulding: tiles on side studs; the front strip sits half a stud off the grid and covers the ends of both side strips
    h = H
    for x in range(0, W, 2): r.put("86876", C, x, 0, h)
    for y, n in cut(1, D, (4, 2, 1)): both({4: "30414", 2: "11211", 1: "87087"}[n], 0, 1, y, h, 3, 1)
    r.course(h, [(1, W - 1, 1, 2, T), (1, 2, 2, D, T), (W - 2, W - 1, 2, D, T)], turn=1)
    for x, n in [(-.5, 3)] + cut(2.5, W + .5, (4, 2)): r.turn(TILE[n], C, "front", "up", x, -.4, h + .5)
    for y, n in cut(0, D, (4, 2)): r.turn(TILE[n], C, "left", "up", -.4, y, h + .5); r.turn(TILE[n], C, "right", "up", W, y, h + .5)
    # 3 to 8, the brackets and the plain wall between them
    h = H + 3
    for x in FX: bracket("front", x, h)
    for y in SY: bracket("left", y, h); bracket("right", y, h)
    taken = {(x, 0) for x in FX} | {(x, y) for y in SY for x in (0, W - 1)}
    r.course(h, [(0, W, 0, 2, C), (0, 2, 2, D, C), (W - 2, W, 2, D, C)], skip=taken)
    for k in (3, 4): r.cover("plates", C, band(0, 2) - taken, h + k)
    # 8 to 9, the soffit 2 studs out; plates behind it on the wall
    h = H + 8
    underside(h, 2, 0, W, D); both("11212", 0, 3, 0, h, 0, 0); plates(h, 3, W - 3, D, 0, 3, True)
    # 9 to 11, the bed and the groove above it, whose plates stand 1 stud back
    h = H + 9
    r.cover("tiles", C, band(-2, 1), h)             # smooth front row of the bed, the floor of the groove
    layer(h, -1, 4, False, D); layer(h + 1, -1, 4, True, D - 1)
    # 11 to 14, the slab 3 studs out, smooth from below; the long plates hold the overhang
    layer(h + 2, -1, 4, False, D - 1); underside(h + 2, 3, -1, W + 1, D - 1)
    both("35459", -3, 3, D - 1, h + 2, 0, 0); both("3070b", -1, 1, D - 1, h + 1, 0, 0)      # the odd stud at the cut end of each side; no stud may stand under that tile
    for k in (1, 2): both("3623", 0, 3, D - 1, h + k, 0, 0)
    layer(h + 3, -3, 6, True, D)
    r.cover("tiles", C, band(-3, 4 if open_top else 6), h + 4)
    if open_top: r.cover("plates", C, band(1, 2), h + 4)    # a parapet or a roof stands here
    return r


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name, kind, default in (("front", int, 24), ("side", int, 8), ("wall", str, "tan"), ("trim", str, "white")): ap.add_argument(name, nargs="?", type=kind, default=default)
    ap.add_argument("--wall-height", type=int, default=12); ap.add_argument("--open-top", action="store_true"); a = ap.parse_args()
    r = cornice(a.front, a.side, a.wall, a.trim, a.wall_height, a.open_top); out = os.path.abspath(os.environ.get("OUT") or "."); os.makedirs(out, exist_ok=True)
    r.report(); print(r.check()); r.rules(); big = made("3395", a.trim)
    print("undersides:", "3395 and 11203" if big else "11203 only (3395: %s)" % ("no set data" if big is None else "in no set in " + a.trim))
    f = os.path.join(out, r.title + ".ldr"); open(f, "w").write(r.ldraw()); print("written:", f)
