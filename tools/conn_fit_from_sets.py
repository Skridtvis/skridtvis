#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""a rigid fit (glass in a window frame, a pane in a window, a sunroof in its roof) read from the official sets.

    python3 tools/conn_fit_from_sets.py FRAME:GUEST [FRAME:GUEST ...] [--out DIR] [--index FILE]
                                        [--overrides DIR] [--write] [--min-sets N]

Inputs: the pairs index `tools/omr_pairs.py index` wrote (--index, else SKRIDTVIS_OMR_PAIRS_INDEX, else
`pairs-index.json` in --out, else in the folder SKRIDTVIS_OMR_OUT names), which is made from the records of
`tools/omr_mine.py` over the official set models you mined; and the parts library and connector library the engine
reads (SKRIDTVIS_LDRAW, SKRIDTVIS_SHADOW). The model files themselves are not read. FRAME:GUEST are part ids, for example
`3853:3856`.
Output: rows printed; with `--write`, added to the `<part>.patch.json` files in `--overrides DIR` (default:
`skridtvis/conn_overrides` of this checkout), each row marked `"from": "sets"`.

For each pair, the guest's poses in the frame's frame are read from `tools/omr_pairs.py`'s index (moved aliases
turned to their targets). Each distinct place the guest takes in at least N sets (default 2, and at least a quarter
of the most common place's sets) whose solid test reads no overlap becomes a male `gen` row on the frame at the
guest's origin, axis along the guest's thinnest box axis, group `fit-<guest>`; the guest gets one female `gen` at its
origin in that group. each frame row also carries `turns`, every turn (the guest's row read in the frame row's
frame) at which the sets seat the guest there, so a pane joins only the ways the sets put it. A `gen` pair joins when group and gender match and the points meet, so the guest is held at
exactly the places the sets use, and nowhere else. Rows go into `skridtvis/conn_overrides/<part>.patch.json` (`add`).
"""
import collections
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import argparse  # noqa: E402

import omr_pairs  # noqa: E402
from conn_tyres_from_sets import I3, OVR, axis_R, canon_pose, common_args, rel, row  # noqa: E402
from skridtvis import conn, ldraw, solid  # noqa: E402


def _tr(m):
    return (m[0], m[3], m[6], m[1], m[4], m[7], m[2], m[5], m[8])


def main(argv):
    ap = argparse.ArgumentParser(
        prog="conn_fit_from_sets",
        description="A rigid fit (glass in a window frame, a pane in a window) read from what the official set "
                    "models do: reads the pairs index tools/omr_pairs.py wrote and the engine's parts library; "
                    "prints rows, and with --write adds them to the correction files, each marked from=sets.")
    ap.add_argument("pairs", nargs="+", metavar="FRAME:GUEST", help="part ids, e.g. 3853:3856")
    common_args(ap)
    a = ap.parse_args(argv)
    write, min_sets, ovr = a.write, a.min_sets, a.overrides
    pairs = []
    for x in a.pairs:
        if x.count(":") != 1 or not all(x.split(":")):
            ap.error(f"{x!r} is not FRAME:GUEST")
        pairs.append(x.split(":"))
    omr_pairs.configure(a.out, a.index)
    idx = omr_pairs._load()
    adds = collections.defaultdict(list)
    why = collections.defaultdict(list)
    for frame, guest in pairs:
        fc, gc = ldraw.canonical(frame), ldraw.canonical(guest)
        group = "fit-" + gc
        poses = omr_pairs.gather(idx, guest, frame).get(frame, {})
        byp = sorted(poses.items(), key=lambda kv: -len(kv[1]))
        if not byp:
            why[fc].append(f"{guest}: no pose in the sets")
            continue
        top = len(byp[0][1])
        for (src, R, p, _ex), ss in byp[:10]:
            if len(ss) < max(min_sets, top / 4):
                continue
            if src == "joined":
                why[fc].append(f"{guest} at {p} in {len(ss)} sets is joined by conn already")
                continue
            Rr, pr = omr_pairs._flip(R, p)               # the guest in the frame's frame
            f0, fpos, fR = canon_pose(frame, (0.0, 0.0, 0.0), I3)
            g0, gpos, gR = canon_pose(guest, tuple(float(x) for x in pr), tuple(float(x) for x in Rr))
            Rt, pt = rel(fpos, fR, gpos, gR)
            try:
                v = solid.overlap(f0, fpos, fR, g0, gpos, gR)
            except Exception:
                v = -1
            if v < 0 or v >= solid.HIT_VOLUME:
                why[fc].append(f"{guest} at {p} in {len(ss)} sets: overlap {v:.0f} LDU^3, not used")
                continue
            gRow = ldraw._mul(Rt, axis_R(gc))           # the guest's row, read in the frame
            same = [r for r in adds[fc] if r["group"] == group and math.dist(r["pos"], pt) <= 2.5]
            if same:                                     # the same place, maybe turned: one more turn of that row
                r0 = same[0]
                q = [round(x, 6) + 0.0 for x in ldraw._mul(_tr(r0["R"]), gRow)]
                if not any(sum(a * b for a, b in zip(t, q)) >= 2.9 for t in r0["turns"]):
                    r0["turns"].append(q)
                    why[fc].append(f"{guest} turned at {p} in {len(ss)} sets ({src})")
                continue
            r = row(pt, gRow, "M", group, 6)
            r["turns"] = [[1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]]
            adds[fc].append(r)
            why[fc].append(f"{guest} sits here in {len(ss)} sets ({src})")
            if not any(r["group"] == group for r in adds[gc]):
                adds[gc].append(row((0.0, 0.0, 0.0), axis_R(gc), "F", group, 6))
                why[gc].append(f"held at its origin by {group} rows on its frames")
    for part in sorted(set(adds) | set(why)):
        print(part, ldraw.title(part))
        for a in adds[part]:
            print("   ", a["gender"], a["group"], a["pos"])
        for w in why[part]:
            print("    -", w)
        if write and adds[part]:
            path = os.path.join(ovr, part.replace("/", "_") + ".patch.json")
            data = json.load(open(path)) if os.path.exists(path) else {}
            have = data.get("add", [])
            new = []
            turned = 0
            for a in adds[part]:
                old = [h for h in have if h.get("group") == a["group"] and h.get("pos") == a["pos"]]
                if not old:
                    new.append(a)
                elif "turns" in a and old[0].get("turns") != a["turns"]:
                    old[0]["turns"] = a["turns"]     # the turns the sets use, on a row an earlier version wrote
                    turned += 1
            if not new and not turned:
                continue
            if new:
                note = ("A rigid fit (" + "; ".join(why[part]) + "); every pose used reads no solid overlap.")
                data["_note"] = (data.get("_note", "") + " " + note).strip()
            if turned and "Each frame row carries `turns`" not in data.get("_note", ""):
                data["_note"] += (" Each frame row carries `turns`, the turns about it at which the sets seat"
                                  " the guest; any other turn does not join.")
            data["add"] = have + new
            with open(path, "w") as f:
                json.dump(data, f, indent=1)
                f.write("\n")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]) or 0)
