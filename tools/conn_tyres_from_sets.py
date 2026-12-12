#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""tyre-on-rim connector rows, read from what the official sets do (never from a list of hopes).

    python3 tools/conn_tyres_from_sets.py [--out DIR] [--index FILE] [--gap-a CSV] [--overrides DIR]
                                          [--write] [--min-sets N]

Inputs, all made from official set models by the other mining tools (run them first, in this order:
`tools/omr_mine.py`, `tools/omr_agg.py`, `tools/omr_pairs.py index`):
  --out DIR     the miner's output folder (default: the environment variable SKRIDTVIS_OMR_OUT)
  --gap-a CSV   the table of parts with no connector rows, `gap-a-no-connectors.csv` (default: DIR/ of that name,
                which `tools/omr_agg.py` writes)
  --index FILE  the pairs index `tools/omr_pairs.py index` wrote (default: SKRIDTVIS_OMR_PAIRS_INDEX, else
                DIR/pairs-index.json)
  The parts library and connector library the engine reads (SKRIDTVIS_LDRAW, SKRIDTVIS_SHADOW), for titles, boxes and the
  solid test. It reads the index and the table, not the model files themselves.
Output: rows for `<part>.patch.json` files, printed; with `--write`, added to the files in `--overrides DIR`
(default: `skridtvis/conn_overrides` of this checkout). Each row written carries `"from": "sets"`.

For every tyre the miner found with no connector rows (`gap-a`), take its partners that are rims (title says
Wheel or Rim, or the rim plate 122c01) seen in at least N sets (default 2), and their poses in those sets
(`tools/omr_pairs.py`'s index, moved aliases turned to their targets as `ldraw.alias_pose` says). A pose is kept
only when the solid test reads no overlap there. Then:

  - the rim already has a male `gen` (LDCad's tyre snap, group rim8_6 on 4624, 6014, 30027a): the tyre gets a
    female `gen` in that group wherever that point lands in the tyre's frame at each kept pose;
  - the rim has none: it gets a male `gen` at the tyre's centre at the top pose (group: the tyre's own gen group
    if it has one, else `tyre`), and the tyre a female `gen` at its centre.

A `gen` pair joins when group and gender match and the two points meet (conn's 0.5 LDU); the join lines up the
axes. Rows go into `skridtvis/conn_overrides/<part>.patch.json` (`add`, with a plain note describing the rows). Without
`--write` it only prints.
"""
import collections
import csv
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import argparse  # noqa: E402

import omr_pairs  # noqa: E402
from skridtvis import conn, ldraw, solid  # noqa: E402

OVR = os.path.join(os.path.dirname(HERE), "skridtvis", "conn_overrides")
I3 = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)


def tr(m):
    return (m[0], m[3], m[6], m[1], m[4], m[7], m[2], m[5], m[8])


def canon_pose(part, pos, R):
    al = ldraw.alias_pose(part)
    if not al:
        return ldraw.canonical(part), tuple(pos), tuple(R)
    t, Ra, da = al
    sh = ldraw._app(R, da)
    return t, tuple(pos[k] + sh[k] for k in range(3)), ldraw._mul(R, Ra)


def rel(pa, Ra, pb, Rb):
    Rt = tr(Ra)
    return ldraw._mul(Rt, Rb), ldraw._app(Rt, tuple(pb[k] - pa[k] for k in range(3)))


def axis_R(part):
    """The R of a gen row whose axis (R applied to -y) runs along the part's thinnest box axis (a tyre's)."""
    inf = ldraw.info(part)
    ext = [inf["max"][k] - inf["min"][k] for k in range(3)]
    k = ext.index(min(ext))
    return {0: (0.0, 1.0, 0.0, -1.0, 0.0, 0.0, 0.0, 0.0, 1.0),     # axis +x
            1: I3,                                              # axis -y
            2: (1.0, 0.0, 0.0, 0.0, 0.0, -1.0, 0.0, 1.0, 0.0)}[k]  # axis -z (4624's own)


def is_rim(part):
    """A wheel or rim a tyre goes round: not a plate, pin, clip or holder that carries a wheel beside the tyre."""
    c = ldraw.canonical(part)
    if c == "122c01":
        return True
    t = (ldraw.title(c) or "").lstrip("=~_")
    if not (t.startswith("Wheel") or "Rim" in t):
        return False
    if "Rim" in t:
        return "Tyre" not in t and "Cover" not in t
    return not any(w in t for w in ("Tyre", "Pin", "Clip", "Plate", "Holder", "Steering", "Wheelbarrow", "Cover",
                                    "Bearing", "Hub", "Axle Steel", "Spindle"))


def gens(part, gender):
    return [c for c in conn.points(part) if c.kind == "gen" and c.gender == gender
            and (c.group or "").startswith(("rim", "tyre"))]


def common_args(ap):
    """The options every `conn_*_from_sets.py` tool takes."""
    omr_pairs.add_location_args(ap)
    ap.add_argument("--overrides", default=OVR, help="the folder of correction files a --write adds to "
                                                     "(default: skridtvis/conn_overrides of this checkout)")
    ap.add_argument("--write", action="store_true", help="add the rows to the correction files (default: only print)")
    ap.add_argument("--min-sets", type=int, default=2, help="fewest sets a pose must be seen in (default 2)")


def row(pos, R, gender, group, r):
    return {"from": "sets", "kind": "gen", "gender": gender, "group": group, "pos": [round(x, 3) + 0.0 for x in pos],
            "R": [round(x, 6) + 0.0 for x in R], "secs": [["cyl", r, 4]]}


def near(rows, pos, group):
    """The sets round a tyre's place by a unit or two: a row within 1.5 LDU of one in the same group is the same."""
    return any(r["group"] == group and math.dist(r["pos"], pos) <= 1.5 for r in rows)


class _G:
    def __init__(self, group, pos, R):
        self.group, self.pos, self.R = group, tuple(pos), tuple(R)


EXTRA_TYRES = ("3641",)      # a tyre that has its gen row already, for rims that have none (122c01, 3464)


def main(argv):
    ap = argparse.ArgumentParser(
        prog="conn_tyres_from_sets",
        description="Tyre-on-rim connector rows read from what the official set models do. Reads the pairs index "
                    "and the no-connector table the other mining tools wrote (tools/omr_mine.py, tools/omr_agg.py, "
                    "tools/omr_pairs.py index); prints the rows, and with --write adds them to the correction "
                    "files, each row marked from=sets.")
    common_args(ap)
    ap.add_argument("--gap-a", help="the csv of parts with no connectors, gap-a-no-connectors.csv "
                                    "(default: OUT/gap-a-no-connectors.csv)")
    a = ap.parse_args(argv)
    write, min_sets, ovr = a.write, a.min_sets, a.overrides
    omr_pairs.configure(a.out, a.index)
    gap_a = a.gap_a or (os.path.join(a.out or os.environ.get("SKRIDTVIS_OMR_OUT") or "", "gap-a-no-connectors.csv"))
    if not os.path.isfile(gap_a):
        sys.exit("conn_tyres_from_sets: the table gap-a-no-connectors.csv is not found: run tools/omr_agg.py "
                 "first, or give --gap-a")
    idx = omr_pairs._load()
    adds = collections.defaultdict(list)       # canonical part -> rows
    why = collections.defaultdict(list)
    tyres = [r["part"] for r in csv.DictReader(open(gap_a))] + list(EXTRA_TYRES)
    cands = []                                  # (sets, tyre, tyre canonical, rim, R and pos of the tyre in the rim)
    for tyre in tyres:
        tc = ldraw.canonical(tyre)
        if "Tyre" not in (ldraw.title(tc) or ""):
            continue
        g = omr_pairs.gather(idx, tyre)
        for rim, poses in g.items():
            if not is_rim(rim):
                continue
            byp = sorted(poses.items(), key=lambda kv: -len(kv[1]))
            kept = []
            for (src, R, p, _ex), ss in byp[:8]:
                if len(ss) < max(min_sets, len(byp[0][1]) / 4):
                    continue
                # the rim's pose in the tyre's frame is (R, p); the tyre's in the rim's frame is its inverse
                Rr, pr = omr_pairs._flip(R, p)
                rimc, rpos, rR = canon_pose(rim, (0.0, 0.0, 0.0), I3)
                tyc, tpos, tR = canon_pose(tyre, tuple(float(x) for x in pr), tuple(float(x) for x in Rr))
                if rimc != ldraw.canonical(rim) or tyc != tc:
                    continue
                Rt, pt = rel(rpos, rR, tpos, tR)     # tyre in rim's canonical frame
                if any(Rk == R and math.dist(pk, pt) <= 2.5 for _n, Rk, pk in kept):
                    continue          # the same place, rounded a unit or two differently by the sets
                try:
                    v = solid.overlap(rimc, rpos, rR, tyc, tpos, tR)
                except Exception:
                    v = -1
                if v < 0 or v >= solid.HIT_VOLUME:
                    why[tc].append(f"{rim} pose {p} in {len(ss)} sets: overlap {v:.0f} LDU^3, not used")
                    continue
                kept.append((len(ss), R, pt))
                cands.append((len(ss), tyre, tc, rimc, Rt, pt))
    # pass 1: a rim with no tyre gen gets one where its most common tyre sits (each distinct place of it)
    cands.sort(key=lambda c: -c[0])
    for n, tyre, tc, rimc, Rt, pt in cands:
        if gens(rimc, "M"):
            continue
        top = max(c[0] for c in cands if c[3] == rimc)
        first = next(c[1] for c in cands if c[3] == rimc)
        if tyre != first or n < max(min_sets, top // 3):
            continue
        fem = gens(tc, "F")
        group = fem[0].group if fem else "tyre"
        mR = ldraw._mul(Rt, fem[0].R if fem else axis_R(tc))
        mpos = ldraw._app(Rt, fem[0].pos) if fem else (0.0, 0.0, 0.0)
        mpos = tuple(pt[k] + mpos[k] for k in range(3))
        if not near(adds[rimc], mpos, group):
            adds[rimc].append(row(mpos, mR, "M", group, 10))
            why[rimc].append(f"male gen ({group}) where {tyre} sits in {n} sets")
    # pass 2: every tyre gets a female gen wherever a rim's gen lands in its frame at a kept pose
    for n, tyre, tc, rimc, Rt, pt in cands:
        male = gens(rimc, "M") + [_G(a["group"], a["pos"], a["R"]) for a in adds[rimc] if a["gender"] == "M"]
        for m in male:
            Rti = tr(Rt)
            fpos = ldraw._app(Rti, tuple(m.pos[k] - pt[k] for k in range(3)))
            fR = ldraw._mul(Rti, m.R)
            if math.dist(fpos, (0, 0, 0)) > 12:
                continue      # that gen is another wheel of the rim part (122c01 has two), not this tyre's
            have = [{"group": c.group, "pos": list(c.pos)} for c in gens(tc, "F")]
            if near(adds[tc] + have, fpos, m.group):
                continue
            adds[tc].append(row(fpos, fR, "F", m.group, 8))
            why[tc].append(f"female gen ({m.group}) on {rimc} in {n} sets")
    for part in sorted(p for p in adds if adds[p]):
        print(part, ldraw.title(part))
        for a in adds[part]:
            print("   ", a["gender"], a["group"], a["pos"])
        for w in why[part]:
            print("    -", w)
        if write:
            path = os.path.join(ovr, part.replace("/", "_") + ".patch.json")
            data = json.load(open(path)) if os.path.exists(path) else {}
            data.setdefault("_note", "")
            data["_note"] = (data["_note"] + " " if data["_note"] else "") + (
                "Tyre fit rows (" + "; ".join(why[part]) + "); every pose used reads no solid overlap.")
            data.setdefault("add", []).extend(adds[part])
            with open(path, "w") as f:
                json.dump(data, f, indent=1)
                f.write("\n")
    for part in sorted(set(why) - {p for p in adds if adds[p]}):
        print(part, "nothing added:", "; ".join(why[part][:3]))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
