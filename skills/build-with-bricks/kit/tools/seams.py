"""seams.py MODEL.ldr [--axis x|y|h] [--parts 58-118,140 | --submodel NAME | --box x0,x1,y0,y1,h0,h1 | --open OTHER.ldr] [--weak N] [--all]
For a long beam, truss, bridge, hull or mast: at every line across it where parts end, how many parts pass the line? Few = a seam: all
layers end there together, and the beam bends or breaks there first. Without --axis it takes the longest one. Name the LONG PIECE ALONE when
other things run beside it (a stand, a wing, a deck): they pass the line too and hide the seam. The four ways to name parts are those of
opens.py; without one it takes the largest group of joined parts, or the whole file when another
group stands end to end with it: a beam cut right through.
  passes   a part that reaches at least 0.3 stud past the line on both sides and is joined to others on both sides
  across   joints that point through the line (studs, pins between a part on one side and a part on the other); they count as holding too
  SEAM     nothing holds at all: no part and no chain of joints leads from one side to the other. Always a seam, at any place and however few parts stop there.
           Or: passes + across is N or fewer (default 3); on each side at least 3 parts stop at the line, and at least 3 times as many as hold; and the
           line is at least a fifth of the length away from both ends, as little pulls on it near an end. A thin neck is no seam: K-WEAK counts its joints
  --all    the parts that pass, for every line. These limits are choices, not a measured strength: nothing here says what a line
           carries, and of 560 recorded sets 65 have such a line and hold. A seam found is a place to look at, not a proven fault.
Exit code 1 when there is a SEAM or the file holds parts the kit cannot read, 2 when the question is not clear, else 0."""
import argparse, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import opens
from opens import checks

holds = lambda r: len(r["pass"]) + r["across"]
PAST = 0.3   # studs past the line on both sides: less is a rounded corner or a part's lip
STOP = 3     # parts that stop at a seam on each side, at least, and so many times those that hold
END = 0.2    # share of the length: a line nearer to an end is counted and shown, not called a seam
LONG = 3.0   # times as long as wide or high: below this the answer says that the piece is not long


def _apart(some, side, pairs):
    """Whether no chain of joints leads from a part on one side of a line to a part on the other. False when all parts are on one side: that line crosses nothing."""
    if {-1, 1} - set(side.values()): return False
    up = {i: i for i in some}
    def root(i):
        while up[i] != i: up[i] = up[up[i]]; i = up[i]
        return i
    for i, j, _ in pairs: up[root(i)] = root(j)
    return not {root(i) for i in some if side[i] < 0} & {root(i) for i in some if side[i] > 0}


def _touch(lo, hi, side, k, main):
    """Whether a part on one side of the line meets one on the other end to end: less than .1 stud between them, and one before the other; one of the two in `main`."""
    o = [n for n in range(3) if n != k]; L, R = ([i for i in side if side[i] == s] for s in (-1, 1))
    return any(abs(float(hi[i, k] - lo[j, k])) < .1 and all(min(hi[i, n], hi[j, n]) - max(lo[i, n], lo[j, n]) > .1 for n in o) for i in L for j in R if i in main or j in main)


def lines(model, some=None, axis=None, main=()):
    """({"axis", "size", "parts"}, [{"at", "pass", "across", "stop": (from the low side, from the high side), "near_end"}]) : one row for every line across, in studs (plates for h)."""
    some = sorted(range(model.n) if some is None else some); mine = set(some); lo, hi = opens.boxes(model)
    size = [float(hi[some, k].max() - lo[some, k].min()) for k in range(3)]; k = size.index(max(size)) if axis is None else "xyh".index(axis)
    a, b = lo[:, k], hi[:, k]; first, last = float(a[some].min()), float(b[some].max()); at = {i: [] for i in some}; pairs = []
    for (i, j), n in model.joints().items():
        if i not in mine or j not in mine: continue
        pairs.append((i, j, n))
        for x, y in model.kinds.get((i, j), []):
            v = checks._s(model.P[j].center if y is None else x.position)[k]; at[i].append(v); at[j].append(v)
    reach = {i: (min(v), max(v)) for i, v in at.items() if v}; rows = []
    for c in sorted({round(float(v), 1) for i in some for v in (a[i], b[i])}):
        if c < first + PAST or c > last - PAST: continue
        by = [i for i in some if a[i] < c - PAST and b[i] > c + PAST and i in reach and reach[i][0] <= c + .05 and reach[i][1] >= c - .05 and reach[i][1] - reach[i][0] > PAST]
        side = lambda i: -1 if b[i] <= c + PAST else 1 if a[i] >= c - PAST else 0
        sides = {i: side(i) for i in some}; cut = not by and _apart(some, sides, pairs)
        rows.append({"at": c, "cut": cut, "edge": len({-1, 1} & set(sides.values())) < 2, "ends_meet": cut and _touch(lo, hi, sides, k, main), "pass": by, "across": sum(n for i, j, n in pairs if side(i) * side(j) < 0), "stop": tuple(sum(bool(abs(v[i] - c) < .06) for i in some) for v in (b, a)),
                     "near_end": min(c - first, last - c) < END * (last - first)})
    # of lines within half a stud of each other, the one that least holds stands for all
    rows = [r for n, r in enumerate(rows) if not any(abs(q["at"] - r["at"]) < .45 and (not q["cut"], holds(q), m) < (not r["cut"], holds(r), n) for m, q in enumerate(rows))]
    return {"axis": "xyh"[k], "size": size, "parts": len(some)}, rows


def text(model, info, rows, weak=3, full=False):
    k = "xyh".index(info["axis"]); u = 2.5 if k == 2 else 1; place = lambda r: "%s %g" % (info["axis"], round(r["at"] * u, 2)); long = info["size"][k]
    wide = sorted(v for i, v in enumerate(info["size"]) if i != k); ratio = long / max(wide[1], .1)
    out = ["seams: %s along %s: %.1f studs long, %.1f by %.1f across, %s where parts end" % (opens._n(info["parts"], "part"), info["axis"], long, wide[1], wide[0], opens._n(len(rows), "line"))]
    if model.lost: out.insert(0, checks.kit_read.said(model.lost, "the model"))
    if ratio < LONG: out.append("  It is only %.1f times as long as it is wide or high. This count is for long pieces: name the long piece alone (--parts, --box ...), or take the answer as a hint." % ratio)
    say = lambda r: "%s: %s, %s across; parts that stop there: %d on one side, %d on the other" % (place(r), "1 part passes" if len(r["pass"]) == 1 else "%d parts pass" % len(r["pass"]), opens._n(r["across"], "joint"), *r["stop"]) + (
        "" if holds(r) or r["cut"] else "; no part lies wholly on the one side, so nothing hangs on this line" if r["edge"] else "; it is held by joints that lie on the line itself")
    bad = [r for r in rows if r["cut"] or holds(r) <= weak and min(r["stop"]) >= STOP * max(1, holds(r)) and not r["near_end"]]
    for r in bad: out.append("  SEAM at %s%s" % (say(r), ". Nothing holds here: it is in two" if r["cut"] else ". Passing: " + ", ".join(model.label(i) for i in r["pass"]) if r["pass"] else ""))
    if bad: out.append("  Move the parts of one layer along by half their length, so that no layer ends where another does; or lay a long part over the line.")
    else:
        inner = [r for r in rows if not r["near_end"]]; inner = [r for r in inner if holds(r)] or inner
        out.append("  No seam%s" % (": the fewest is at %s" % say(min(inner, key=holds)) if inner else ": no part ends between the ends") + (". That says nothing about a beam or truss inside it" if ratio < LONG else ""))
    out.append("  Parts that pass + joints across, line by line (near an end in brackets): " + ", ".join(("(%s: %s)" if r["near_end"] else "%s: %s") % (
        "%g" % round(r["at"] * u, 2), "%d+%d" % (len(r["pass"]), r["across"]) if r["across"] else len(r["pass"])) for r in rows))
    if full: out += ["  %s. Passing: %s" % (say(r), ", ".join(model.label(i) for i in r["pass"]) or "none") for r in rows]
    return "\n".join(out), bool(bad)


def main():
    if "--help" in sys.argv or "-h" in sys.argv: print(__doc__); return 0
    ap = argparse.ArgumentParser(usage=__doc__, add_help=False); ap.add_argument("model"); opens.add_which(ap)
    ap.add_argument("--axis", choices=("x", "y", "h")); ap.add_argument("--weak", type=int, default=3); ap.add_argument("--all", action="store_true"); a = ap.parse_args()
    try:
        model = checks.Model.load(a.model)
        if not model.n: raise opens.Unclear("the file holds no part the kit can read")
        some = opens.which(model, a); groups = model.components(); info, rows = lines(model, some or groups[0], a.axis)
        if not some and len(groups) > 1:
            whole = lines(model, None, a.axis, set(groups[0]))
            if any(r["ends_meet"] for r in whole[1]): info, rows = whole
        if a.weak < 0: raise opens.Unclear("--weak must be 0 or more")
    except (opens.Unclear, OSError) as e:
        print("seams: %s" % ("cannot open %s: %s" % (e.filename, (e.strerror or str(e)).lower()) if isinstance(e, OSError) else e), file=sys.stderr); return 2
    said, bad = text(model, info, rows, a.weak, a.all); print(said)
    return 1 if bad or model.lost else 0


if __name__ == "__main__":
    sys.exit(main())
