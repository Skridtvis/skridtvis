"""Slice `wall`: three courses of 2-deep bricks, 16 studs long. Its top (h 9) is the bed the posts stand on."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", ".."))   # the kit folder
from slicekit import *
r = Slice("wall")
r.wall("white", 0, 0, 0, 16, 3, depth=2)
r.report()
r.look(os.path.join(os.path.dirname(os.path.abspath(__file__)), "look.png"), az=20, el=15, pps=20)
r.publish("first version: plain wall")
