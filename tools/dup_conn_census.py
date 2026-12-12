# SPDX-License-Identifier: Apache-2.0
"""Duplicate-connector census of the LDCad shadow library.

    python3 tools/dup_conn_census.py [--shadow DIR]

Input: the folder of the LDCad shadow library (`--shadow`, else the environment variable SKRIDTVIS_SHADOW): every part
file in its `parts/` and `parts/s/` is read, through the engine's own reader (`skridtvis.conn.points`, which also
needs the LDraw parts library, SKRIDTVIS_LDRAW). No set model is read.
Output, printed: how many parts carry two or more local connectors at one identical position, and how many of those
also share a gender, with `30250.dat` (two female connectors at one point, differing only in `secs`) named as the
smallest real example. Deterministic, foreground.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from skridtvis import conn  # noqa: E402

SHADOW = None


def _names():
    out = []
    for sub, prefix in (("parts", ""), (os.path.join("parts", "s"), "s/")):
        d = os.path.join(SHADOW, sub)
        for fn in sorted(os.listdir(d)):
            if fn.lower().endswith(".dat"):
                out.append(prefix + fn)
    return out


def main(argv=None):
    global SHADOW
    ap = argparse.ArgumentParser(
        prog="dup_conn_census",
        description="Count the parts of the LDCad shadow library that carry two or more connectors at one "
                    "identical position (and of those, the ones that also share a gender). Reads the shadow "
                    "library through the engine's reader; no set model is read.")
    ap.add_argument("--shadow", help="the folder of the LDCad shadow library (default: the environment variable "
                                     "SKRIDTVIS_SHADOW)")
    a = ap.parse_args(argv)
    SHADOW = a.shadow or os.environ.get("SKRIDTVIS_SHADOW")
    if not SHADOW or not os.path.isdir(os.path.join(SHADOW, "parts")):
        print("dup_conn_census: give --shadow or set SKRIDTVIS_SHADOW to the folder of the LDCad shadow library "
              "(the one holding parts/)", file=sys.stderr)
        return 2
    names = _names()
    dup_pos = 0
    dup_pos_gender = 0
    example_reported = False
    for nm in names:
        pts = conn.points(nm)
        by_pos = {}
        by_pos_gender = {}
        for c in pts:
            key = tuple(round(x, 4) for x in c.pos)
            by_pos.setdefault(key, []).append(c)
            by_pos_gender.setdefault((key, c.gender), []).append(c)
        if any(len(v) >= 2 for v in by_pos.values()):
            dup_pos += 1
        if any(len(v) >= 2 for v in by_pos_gender.values()):
            dup_pos_gender += 1
        if nm.lower() == "30250.dat" and not example_reported:
            example_reported = True
            dupes = [v for v in by_pos_gender.values() if len(v) >= 2]
            for v in dupes:
                print(f"  30250.dat example: {len(v)} Conns at {v[0].pos}, "
                      f"secs {[c.secs for c in v]}")

    print(f"total part names: {len(names)}")
    print(f"parts with >=2 Conns at one identical position: {dup_pos}")
    print(f"parts with >=2 Conns at one identical position AND gender: {dup_pos_gender}")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]) or 0)
