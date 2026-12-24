"""Small gable of wedges on edge, in a strip of wall.  ~/.build-with-bricks/python gable_row.py [width] [quiet|flat] -> gable-row-<width>.ldr (with -quiet or -flat),
in the folder you stand in, or the one OUT names; it says where. Page: library/knowledge/gable-row.md.
width = 4, 6, 8 (wedge plates) or 10 (wedges 3505 and 3504). quiet = 4, 6, 8 only: one wedge layer at the wall, fewer notches in view, flatter gable.
flat = 4, 6, 8 only: wedge y -0.4, plate -0.8, tile -1.2."""
import sys, os
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))          # the kit folder
from slicekit import Slice

KINDS = {4: ("24307", "24299", "3710", "2431"), 6: ("43722a", "43723a", "3666", "6636"), 8: ("41769a", "41770a", "3460", "4162")}   # left wedge, right wedge, plate, tile


def gable(width=10, quiet=False, flat=False):
    if width not in (4, 6, 8, 10) or (quiet or flat) and width == 10 or quiet and flat: raise SystemExit(__doc__)
    r = Slice("gable-row-%d%s%s" % (width, "-quiet" * quiet, "-flat" * flat)); p = r.put
    n = width // 2; X = 2; end = width + 4; b = 1.5; W = "white"        # b = underside of the 87087 row + 0.5
    def F(part, x, y, up="up"): return r.turn(part, W, "front", up, x, y, b)
    for k in range(0, end, 2): p("3022", "tan", k, 0, 0); p("3022", "tan", k, 0, 7); p("3022", "tan", k, 0, 8)     # a wall strip
    for k in (0, end - 1): p("3005", "tan", k, 1, 1); p("3004", "tan", k, 0, 4, 1)
    for k in range(1, end - 1, 2): p("3004", "tan", k, 1, 1); p("3003", "tan", k, 0, 4)
    for k in (0, end - 2): p("3004", "tan", k, 0, 1)
    for k in range(width): p("87087", W, X + k, 0, 1)                   # one side-stud brick per stud of width
    if width == 10:
        for x, part in ((0, "3023b"), (2, "3795"), (8, "3023b")): F(part, X + x, -.4)
        for x, part in ((0, "3623"), (3, "3020"), (7, "3623")): F(part, X + x, -.8)
        for y in (-1.2, -1.6): F("4477", X, y)
        for x, part in ((0, "3069b"), (2, "6636"), (8, "3069b")): F(part, X + x, -2.0)
        r.pose("3505", W, "front", "left", (X + 2.5, -.4, b + 3.75), point=(.5, -.5, 0))
        r.pose("3504", W, "front", "right", (X + 7.5, -.4, b + 3.75), point=(-.5, -.5, 0))
    else:
        left, right, plate, tile = KINDS[width]
        for k, what in enumerate("wp" if flat else "wppp" if quiet else "ppww"):
            y = -.4 * (k + 1)
            if what == "p": F(plate, X, y)
            else: F(left, X, y, "left"); F(right, X + n, y, "right")    # the second wedge starts at half the width
        F(tile, X, -1.2 if flat else -2.0)
    return r


if __name__ == "__main__":
    a = sys.argv[1:]; r = gable(int(a[0]) if a else 10, "quiet" in a[1:], "flat" in a[1:]); out = os.path.abspath(os.environ.get("OUT") or "."); os.makedirs(out, exist_ok=True)
    r.report(); print(r.check()); r.rules()
    f = os.path.join(out, r.title + ".ldr"); open(f, "w").write(r.ldraw()); print("written:", f)
