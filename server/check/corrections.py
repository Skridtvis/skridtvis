"""The kit's corrections of BrickWright's part data (kit/figure_joints.py and what it loads: own_places, axle_tips, no_area), in
place before the first part is read. The hands place by them, so the check has to judge by them, whoever is loaded first."""
import sys

from kit_path import KIT as _KIT

KIT = str(_KIT)
if KIT not in sys.path:
    sys.path.insert(0, KIT)

import figure_joints  # noqa: E402, F401
