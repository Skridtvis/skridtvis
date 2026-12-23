"""The master grid of a toy model in two slices: a wall, placed once, and a post, placed three times on top of it.
Boxes are [x0, x1, y0, y1, h0, h1]: x, y in studs, h in plates. A slice used several times is drawn in LOCAL x
(0 = its own left edge); `places` lists the x offsets where it stands. `mass` = plain boxes that stand in for the
slice in the picture until it is published. Run this file to write GRID.json; the lead designer owns it."""
import json, os
W = os.path.dirname(os.path.abspath(__file__))
S = {}
def s(name, box, places=(0,), mass=None, col=15):
    S[name] = dict(box=box, places=list(places), mass=[box] if mass is None else mass, col=col)
s("wall", [0, 16, 0, 2, 0, 9])                       # stands on the ground, h 0; its top bed is h 9
s("post", [0, 2, -1, 2, 9, 22], places=(1, 7, 13), mass=[[0, 2, 0, 2, 9, 20]])   # on the bed h 9 at x 1, 7, 13; its eyes may reach y -1
json.dump({"title": "two-slices", "slices": S}, open(os.path.join(W, "GRID.json"), "w"), indent=1)
print("GRID.json written:", ", ".join(S))
