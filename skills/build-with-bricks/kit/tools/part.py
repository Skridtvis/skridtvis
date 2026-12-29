"""part.py WORD ... | NUMBER ... [--limit N] [--full]
Looks parts up from the shell: number, name, box (studs, height in plates, top studs counted) and studs, one line a part.
    ~/.build-with-bricks/python kit/tools/part.py 3062b 85861        by number (LDraw numbers)
    ~/.build-with-bricks/python kit/tools/part.py corner round       by the catalogue's words, as find("corner round")
    ~/.build-with-bricks/python kit/tools/part.py plate "5 x 5"      with a size: that size first
--limit N: lines for words (12). --full: for numbers, everything part("id") prints: connectors, corners, side studs.
A number that stops at its p (98138p) lists the prints of that part.
Exit code 1 when a number is not in the catalogue (numbers that begin with the same digits are then named) or no part holds the words."""
import argparse, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import robot
import bricklayer as bl
import checks  # noqa: F401  it brings the kit's own joints
from bricklayer.ldraw import partdata
from known_joints import known

line = robot.line_of
robot.line_of = lambda pid, with_studs=False: line(pid, with_studs) + ("" if list(bl.Element(pid, bl.Color.WHITE).connectors) or known.holds(pid) else "; the kit knows no joint for it")          # find prints its lines through it too

ap = argparse.ArgumentParser(usage=__doc__)
# words people say and the names do not have: the parts, shown first
ALSO = {"wagon wheel": "4489a 2470", "cart wheel": "4489a 2470", "spoked wheel": "4489a 2470"}
ap.add_argument("what", nargs="+"); ap.add_argument("--limit", type=int, default=12); ap.add_argument("--full", action="store_true")
a = ap.parse_args()
ids = partdata.part_ids()
asked = [w.lower().removesuffix(".dat") for w in a.what]
if not all(w in ids or re.fullmatch(r"\d{3,}[a-z]?\w*", w) for w in asked):  # words, perhaps with a size
    also = [p for p in ALSO.get(re.sub(r"s$", "", " ".join(asked)), "").split() if p in ids]
    for p in also: print("  " + robot.line_of(p, True))
    sys.exit(0 if robot.find(*a.what, limit=a.limit, with_studs=True) else 1)
missing = False
for w in asked:
    if w in ids:
        robot.part(w) if a.full else print("  " + robot.line_of(w, True))
        continue
    prints = sorted(p for p in ids if p.startswith(w)) if re.fullmatch(r"\d+[a-z]?p\w*", w) else []
    if prints:
        print("  %s is no number of its own; it begins the number of %d print%s: %s%s" % (w, len(prints), "s" * (len(prints) > 1), ", ".join(prints[:a.limit]), " ..." if len(prints) > a.limit else ""))
        continue
    missing = True
    root = re.match(r"\d+", w)[0]; near = sorted(p for p in ids if re.fullmatch(root + r"[a-z]?", p))
    print(f"  NO part {w} in the catalogue" + ("; it has " + ", ".join(near) if near else ""))
sys.exit(1 if missing else 0)
