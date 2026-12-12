#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""how far onto its rim a tyre sits, read from the official sets.

    python3 tools/conn_seat_from_sets.py TYRE:RIM [TYRE:RIM ...] [--out DIR] [--index FILE] [--overrides DIR]
                                         [--write] [--min-sets N]

Inputs: the pairs index `tools/omr_pairs.py index` wrote (--index, else SKRIDTVIS_OMR_PAIRS_INDEX, else
`pairs-index.json` in --out, else in the folder SKRIDTVIS_OMR_OUT names), made from the records of `tools/omr_mine.py`
over the official set models you mined; the tyre rows `tools/conn_tyres_from_sets.py --write` added (or any `gen`
rows of the tyre and rim in the connector library or a correction file); and the parts library and connector
library the engine reads (SKRIDTVIS_LDRAW, SKRIDTVIS_SHADOW). TYRE:RIM are part ids, for example `6015:6014`.
Output: the seat ranges printed; with `--write`, set as `seat` on the tyre's rows of the correction files in
`--overrides DIR` (default: `skridtvis/conn_overrides` of this checkout); rows already there keep their `from` field.

A `gen` pair meets at one point (0.5 LDU). The sets do not: they seat 6015 on 6014 at 6 LDU in 49 sets and at 5 in
23. For each pair, every pose of the tyre in the rim's frame (from `tools/omr_pairs.py`'s index, moved aliases
turned to their targets) is read as the signed distance, along the tyre row the rim's gen lands nearest, from that
row to the rim's gen, with the rim's gen within 0.5 LDU of the row's axis line. Every distance seen in at least N
sets (default 2, and at least a quarter of the most common one's sets) whose pose reads no solid overlap is kept;
the tyre's rows in the rim's group get `"seat": {rim: [lo, hi]}`, the range kept, for that rim only (the tyre is
the same both ways round, so the distances are pooled over its rows). A pair with one distance gets no seat.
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
from conn_tyres_from_sets import I3, OVR, canon_pose, common_args, rel  # noqa: E402
from skridtvis import conn, ldraw, solid  # noqa: E402


def gen_rows(part, gender):
    return [c for c in conn.points(part) if c.kind == "gen" and c.gender == gender]


def main(argv):
    ap = argparse.ArgumentParser(
        prog="conn_seat_from_sets",
        description="How far onto its rim a tyre sits, read from what the official set models do: reads the "
                    "pairs index tools/omr_pairs.py wrote and the engine's connector library; prints the seat "
                    "ranges, and with --write sets them on the tyre's rows of the correction files.")
    ap.add_argument("pairs", nargs="+", metavar="TYRE:RIM", help="part ids, e.g. 6015:6014")
    common_args(ap)
    a = ap.parse_args(argv)
    write, min_sets, ovr = a.write, a.min_sets, a.overrides
    pairs = []
    for x in a.pairs:
        if x.count(":") != 1 or not all(x.split(":")):
            ap.error(f"{x!r} is not TYRE:RIM")
        pairs.append(x.split(":"))
    omr_pairs.configure(a.out, a.index)
    idx = omr_pairs._load()
    seats = collections.defaultdict(dict)     # tyre -> {(group, rim): (lo, hi, why)}
    for tyre, rim in pairs:
        tc, rc = ldraw.canonical(tyre), ldraw.canonical(rim)
        poses = omr_pairs.gather(idx, rim, tyre).get(tyre, {})
        rims = gen_rows(rc, "M")
        tys = gen_rows(tc, "F")
        dist = collections.defaultdict(set)
        bad = {}
        for (src, R, p, _ex), ss in poses.items():
            r0, rpos, rR = canon_pose(rim, (0.0, 0.0, 0.0), I3)
            t0, tpos, tR = canon_pose(tyre, tuple(float(x) for x in p), tuple(float(x) for x in R))
            Rr, pr = rel(tpos, tR, rpos, rR)          # the rim in the tyre's frame
            best = None
            for g in rims:
                gp = ldraw._app(Rr, g.pos)
                gp = tuple(gp[k] + pr[k] for k in range(3))
                for t in tys:
                    if t.group != g.group:
                        continue
                    ax = conn._axis(t.R)
                    d = tuple(gp[k] - t.pos[k] for k in range(3))
                    along = sum(d[k] * ax[k] for k in range(3))
                    _a, across = conn._along_across(t.pos, gp, ax)
                    if across <= 0.5 and abs(along) <= 3.0 and (best is None or abs(along) < abs(best[0])):
                        best = (along, t.group)
            if best is None:
                continue
            key = (round(best[0] * 2) / 2, best[1])
            if key not in bad:
                try:
                    bad[key] = solid.overlap(r0, rpos, rR, t0, tpos, tR) >= solid.HIT_VOLUME
                except Exception:
                    bad[key] = True
            if not bad[key]:
                dist[key] |= set(ss)
        if not dist:
            print(f"{tyre} on {rim}: no pose lands a rim gen on a tyre row")
            continue
        by_group = collections.defaultdict(dict)
        for (a, grp), ss in dist.items():
            by_group[grp][a] = len(ss)
        for grp, d in by_group.items():
            top = max(d.values())
            kept = sorted(a for a, n in d.items() if n >= max(min_sets, top / 4))
            print(f"{tyre} on {rim} ({grp}): " + ", ".join(f"{a:+g} LDU in {n} sets" for a, n in sorted(d.items()))
                  + f"; kept {kept}")
            if len(kept) < 2 or 0.0 not in kept:
                continue
            lo, hi = min(kept), max(kept)
            why = f"on {rc}: " + ", ".join(f"{a:+g} in {d[a]} sets" for a in kept)
            seats[tc][(grp, rc)] = (lo, hi, why)
    for tc, got in seats.items():
        for (grp, rc), (lo, hi, why) in got.items():
            print(f"  {tc} rows in {grp}, with {rc}: seat [{lo:g}, {hi:g}]  ({why})")
        if not write:
            continue
        path = os.path.join(ovr, tc.replace("/", "_") + ".patch.json")
        data = json.load(open(path)) if os.path.exists(path) else {}
        changed = False
        for e in data.get("add", []):
            if e.get("kind") != "gen":
                continue
            want = {rc: [lo, hi] for (grp, rc), (lo, hi, _w) in got.items() if grp == e.get("group")}
            if want and e.get("seat") != want:
                e["seat"] = want
                changed = True
        if not changed:
            print(f"  {tc}: its rows in that group are not patch rows; nothing written")
            continue
        note = ("This tyre seats at more than one depth on its rim ("
                + "; ".join(w for (_l, _h, w) in got.values()) + "), every one with no solid overlap;"
                " the rows carry that range, per rim, as `seat`.")
        data["_note"] = (data.get("_note", "") + " " + note).strip()
        with open(path, "w") as f:
            json.dump(data, f, indent=1)
            f.write("\n")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]) or 0)
