"""An eight-sided basin: foot, wall, water, rim.  ~/.build-with-bricks/python basin.py [14|12|16] -> basin.ldr, or basin-12.ldr, basin-16.ldr,
in the folder you stand in, or the one OUT names; it says where. Page: library/knowledge/basin.md. Corner at (0, 0), n studs across. Corners cost the same at every size; only the straights between them change."""
import sys, os
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))          # the kit folder
from slicekit import Slice
S, W = "tan", "medium_azure"

def four(r, p, size, x0, h, n, first=3):
    """A corner part in all four corners of a square that starts at x0; first = its rot at the front left."""
    a, b = x0, n - x0 - size
    for (x, y), k in (((a, a), 0), ((b, a), 1), ((b, b), 2), ((a, b), 3)): r.put(p, S, x, y, h, (first + k) % 4)

def sides(r, p, x0, h, n, length, deep=1):
    """One straight part in the middle of each side."""
    a, m, b = x0, (n - length) // 2, n - x0 - deep
    for x, y, rot in ((m, a, 0), (m, b, 0), (a, m, 1), (b, m, 1)): r.put(p, S, x, y, h, rot)

def disc(r, h, n, turn=0):
    """A plate layer n - 2 across with round corners."""
    if n == 14: four(r, "6003", 6, 1, h, n); return
    size, p = {12: (4, "30565"), 16: (6, "6003")}[n]; m = n // 2 - 1      # corners and a cross 2 wide between them
    four(r, p, size, 1, h, n)
    long, arm = {12: ((("3832", 10),), "3020"), 16: ((("3034", 8), ("3795", 6)), "3795")}[n]
    at = 1
    for q, l in long: r.put(q, S, *((m, at) if turn else (at, m)), h, turn); at += l
    for a in (1, n - 1 - size): r.put(arm, S, *((a, m) if turn else (m, a)), h, 1 - turn)

def water(r, h, n):
    lo, hi, cells = 5, n - 5, set()
    for x in range(2, n - 2):
        for y in range(2, n - 2):
            dx, dy = max(lo - x, x + 1 - hi, 0), max(lo - y, y + 1 - hi, 0)      # inside of the wall: radius 3 round (5, 5)
            if dx * dx + dy * dy <= 9.01: cells.add((x, y))
            elif {dx, dy} == {1, 3}: r.put("25269", W, x, y, h, (3 if y < lo else 2) if x < lo else (0 if y < lo else 1))
    r.cover("tiles", W, cells, h)

def basin(n=14):
    r = Slice("basin" if n == 14 else f"basin-{n}"); c = n // 2
    four(r, "48092", 4, c - 4, 0, n); r.put("74611", S, c - 4, c - 4, 3)         # foot, 8 across
    disc(r, 4, n)                                                              # floor
    four(r, "48092", 4, 1, 5, n); r.put("3003", S, c - 1, c - 1, 5)             # wall, and a prop in the middle
    sides(r, {12: "3004", 14: "3010", 16: "3009"}[n], 1, 5, n, n - 10)
    disc(r, 8, n, 1)                                                           # deck
    four(r, "80015", 5, 1, 9, n)                                               # ring round the water
    if n > 12: sides(r, {14: "3023b", 16: "3710"}[n], 1, 9, n, n - 12)
    water(r, 9, n)
    sides(r, {12: "3020", 14: "3795", 16: "3034"}[n], 0, 10, n, n - 8, 2); four(r, "2450", 3, 1, 10, n)   # rim plates
    if n == 16:
        for x, y, rot in ((4, 0, 0), (8, 0, 0), (4, 14, 0), (8, 14, 0), (0, 4, 1), (0, 8, 1), (14, 4, 1), (14, 8, 1)): r.put("87079", S, x, y, 11, rot)
    else: sides(r, {12: "87079", 14: "69729"}[n], 0, 11, n, n - 8, 2)
    b = n - 4
    for x in (2, b):
        for y in (2, b): r.put("3068b", S, x, y, 11)
    for x, y, rot in ((2, 0, 2), (0, 2, 2), (b, 0, 3), (b + 2, 2, 3), (b, b + 2, 0), (b + 2, b, 0), (2, b + 2, 1), (0, b, 1)): r.put("35787", S, x, y, 11, rot)
    return r

if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 14; r = basin(n); out = os.path.abspath(os.environ.get("OUT") or "."); os.makedirs(out, exist_ok=True)
    r.report(); print(r.check()); r.rules()
    f = os.path.join(out, "basin.ldr" if n == 14 else f"basin-{n}.ldr"); open(f, "w").write(r.ldraw()); print("written:", f)
