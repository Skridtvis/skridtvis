# SPDX-License-Identifier: Apache-2.0
"""Diff two conn releases part by part.

usage: python3 tools/conn_release_diff.py OLD_RELEASE NEW_RELEASE [--through-bores]

Inputs: two release folders, each holding `parts/<part>.json` (what `conn release` writes). No set model, parts
library or environment variable is needed. Output: printed.

Snaps are matched by (kind, gender, position and axis rounded to 0.001,
center, slide), per part file. Prints, one line per class with its count,
the parts it touches and the first examples: part files added or removed,
snaps added or removed (by gender, profile, caps and verified), and for a
matched snap a change of depth (`secs`), of `caps`, of `verified`, or of its
id (position in `snaps`).

With --through-bores it prints one figure: derived bores open at the far end,
counted per part file as the snaps added against OLD that are a verified
female `R 4` with caps none (a release manifest's
`hollow_stud_bores_measured.derived_caps_none` counts the same bores per
distinct part, colour variants not counted again).
"""
import collections
import json
import os
import sys


def _load(d, k):
    p = os.path.join(d, "parts", k + ".json")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _items(part):
    out = []
    for sid, sn in enumerate(part["snaps"]):
        sh = part["shapes"][sn[0]]
        ori = sn[4] if len(sn) > 4 else sh["ori"]
        ax = tuple(round(x, 3) + 0.0 for x in (-ori[1], -ori[4], -ori[7]))
        key = (sh["kind"], sh["gender"], tuple(round(x, 3) + 0.0 for x in sn[1:4]), ax,
               sh["center"], sh["slide"])
        out.append((key, sid, sh))
    return out


def _g(sh):
    return (sh["gender"] or "-") + " " + " ".join(f"{v}{r:g}x{l:g}" for v, r, l in (sh["secs"] or []))


def diff(old, new):
    ka = {f[:-5] for f in os.listdir(os.path.join(old, "parts"))}
    kb = {f[:-5] for f in os.listdir(os.path.join(new, "parts"))}
    count = collections.Counter()
    parts = collections.defaultdict(set)
    for k in sorted(ka | kb):
        a, b = _load(old, k), _load(new, k)
        if a is None:
            count[("file added",)] += 1
            parts[("file added",)].add(k)
            a = {"snaps": [], "shapes": []}
        if b is None:
            count[("file removed",)] += 1
            parts[("file removed",)].add(k)
            b = {"snaps": [], "shapes": []}
        left = collections.defaultdict(list)
        for key, sid, sh in _items(a):
            left[key].append((sid, sh))
        for key, sid, sh in _items(b):
            if left.get(key):
                sida, sha = left[key].pop(0)
                if sha["secs"] != sh["secs"]:
                    t = ("depth", _g(sha), _g(sh), sh["verified"])
                    count[t] += 1
                    parts[t].add(k)
                if sha["caps"] != sh["caps"]:
                    t = ("caps", _g(sh), sha["caps"], sh["caps"], sh["verified"])
                    count[t] += 1
                    parts[t].add(k)
                if sha["verified"] != sh["verified"]:
                    t = ("verified", _g(sh), sha["verified"], sh["verified"])
                    count[t] += 1
                    parts[t].add(k)
                if sida != sid:
                    count[("id shift",)] += 1
                    parts[("id shift",)].add(k)
            else:
                t = ("added", _g(sh), sh["caps"], sh["verified"])
                count[t] += 1
                parts[t].add(k)
        for lst in left.values():
            for _sid, sh in lst:
                t = ("removed", _g(sh), sh["caps"], sh["verified"])
                count[t] += 1
                parts[t].add(k)
    return count, parts


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(
        prog="conn_release_diff",
        description="Diff two conn releases part by part: part files added or removed, snaps added or removed, "
                    "and changes of depth, caps, verified flag or id. Reads the two release folders "
                    "(parts/<part>.json); nothing else.")
    ap.add_argument("old", metavar="OLD_RELEASE", help="the older release folder")
    ap.add_argument("new", metavar="NEW_RELEASE", help="the newer release folder")
    ap.add_argument("--through-bores", action="store_true",
                    help="print only the count of derived bores open at the far end added against OLD")
    a = ap.parse_args(argv)
    count, parts = diff(a.old, a.new)
    if a.through_bores:
        n = sum(c for t, c in count.items()
                if t[0] == "added" and t[1].startswith("F R4x") and len(t[1].split()) == 2
                and t[2] == "none" and t[3])
        files = set()
        for t, ps in parts.items():
            if t[0] == "added" and t[1].startswith("F R4x") and len(t[1].split()) == 2 \
                    and t[2] == "none" and t[3]:
                files |= ps
        print(f"derived through-bores added, verified F R 4 caps none: {n} snaps in {len(files)} part files")
        return 0
    for t, n in sorted(count.items(), key=lambda kv: (str(kv[0][0]), -kv[1])):
        ps = sorted(parts[t])
        print(n, t, "parts:", len(ps), ps[:12])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
