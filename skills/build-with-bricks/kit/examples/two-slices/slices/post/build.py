"""Slice `post`: a 2 x 2 post on the wall's bed at h 9, drawn in LOCAL x (0..2). The grid places it three times.
Its underside at h 9 is plain brick bottom, so it mates with the wall's studs; its top is a smooth cap."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", ".."))   # the kit folder
from slicekit import *
r = Slice("post")
r.put("3003", "white", 0, 0, 9)                      # 2 x 2 brick
r.put("3004", "white", 0, 1, 12)                     # 1 x 2 brick at the back
r.put("87087", "white", 0, 0, 12, name="eye_l")      # two 1 x 1 bricks with a stud on one side, at the front
r.put("87087", "white", 1, 0, 12, name="eye_r")
r.put("3003", "white", 0, 0, 15)
r.put("3022", "light_bluish_gray", 0, 0, 18)         # 2 x 2 plate
r.put("3068b", "white", 0, 0, 19)                    # 2 x 2 tile: no bare studs on top
r.show_free(["eye_l", "eye_r"], ["stud"])           # where do the side studs point? read it, do not assume
# a round tile on each side stud, by wish: the robot finds the connection; max_err refuses a pose far from the wish
for n, x in (("eye_l", 0.5), ("eye_r", 1.5)):
    r.attach("98138", "black", on=n, near=(x, -0.3, 13.2), aim={"up": (0, -1, 0)}, max_err=0.6)
r.report()
r.publish("first version: post with cap")
