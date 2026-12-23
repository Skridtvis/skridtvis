"""assemble.py [--final]: puts the newest published slices on the master grid; a slice not published yet stands in as a plain
grey-white box (only in the picture file). Writes state/assembly.ldr (real parts) and state/picture.ldr (with the boxes)."""
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from slicekit import workspace
import bent
W = workspace()
GRID = json.load(open(os.path.join(W, "GRID.json"))); G = GRID["slices"]; TITLE = GRID.get("title", "model")
def run(only=None, nomass=False, out="state"):
    real, pic, got, miss, per, hoses = [], [], [], [], {}, []
    for n, g in G.items():
        if only and n not in only: continue
        f = os.path.join(W, "published", n + ".ldr")
        if os.path.exists(f):
            text, own = bent.split(open(f).read()); hoses += own
            ls = [l.split() for l in text.splitlines() if l.startswith("1 ")]
            got.append(n); per[n] = len(ls)
            for i, dx in enumerate(g["places"]):
                real.append(f"0 // {n} #{i+1}")
                for t in ls: real.append(" ".join([t[0], t[1], "%g" % (float(t[2]) + SX*20*dx)] + t[3:]))
        else:
            miss.append(n)
            if nomass: continue
            for dx in g["places"]:
                for x0, x1, y0, y1, h0, h1 in g["mass"]:
                    c = (SX*20*((x0+x1)/2+dx), -8*(h0+h1)/2, 20*(y0+y1)/2*SY)
                    pic.append("1 %d %g %g %g %g 0 0 0 %g 0 0 0 %g box.dat" % (g["col"], *c, 10*(x1-x0), 4*(h1-h0), 10*(y1-y0)))
    d = os.path.join(W, out); os.makedirs(d, exist_ok=True); head = ["0 " + TITLE, "0 Name: " + TITLE + ".ldr", "0 Author: built with the build-with-bricks kit"]
    open(os.path.join(d, "assembly.ldr"), "w").write(bent.join("\n".join(head + real) + "\n", hoses, "assembly"))
    open(os.path.join(d, "picture.ldr"), "w").write(bent.join("\n".join(head + real + pic) + "\n", hoses, "picture"))
    parts = sum(per[n] * len(G[n]["places"]) for n in got)
    return dict(parts=parts, built=got, boxes=miss, per=per)
SX, SY = 1, 1
if __name__ == "__main__": print(json.dumps(run(nomass="--final" in sys.argv)))
