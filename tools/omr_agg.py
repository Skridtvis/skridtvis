#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Tables from the per-model records `tools/omr_mine.py` wrote.

    python3 tools/omr_agg.py [--out DIR] [--years CSV]

Input: DIR/raw/*.json, the miner's records (DIR is `--out`, else the environment variable SKRIDTVIS_OMR_OUT: the same
folder you gave the miner). `--years` (else SKRIDTVIS_OMR_YEARS) is the optional Rebrickable sets.csv the miner used,
for the by-era tables.
Output, written into DIR: coverage.csv, usage.csv, usage-summary.csv, usage-stud-world-by-host-side.csv,
trend-by-era.csv, snot-*.csv, turned-subassembly-hosts.csv, pairs-<family>.csv, hinge-angle-histogram.csv,
clip-angle-histogram.csv, gap-a-no-connectors.csv (the parts with no connector rows, which
`tools/conn_tyres_from_sets.py` reads), gap-a2-no-geometry.csv, gap-b-touching-unjoined.csv,
gap-c-joined-but-colliding.csv, motifs.csv, motifs-top.json, sanity-per-model.csv, licence-kept-out.csv (the blocks
the miner kept out for their licence), and summary.json (also printed).
Needs the standard library only; it does not load the parts library.
"""
import argparse
import collections
import csv
import glob
import json
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import omr_mine  # noqa: E402

OUT = None
RAW = None

ERAS = [("to1989", 0, 1989), ("1990s", 1990, 1999), ("2000s", 2000, 2010), ("2011on", 2011, 9999)]


def era(y):
    for n, lo, hi in ERAS:
        if lo <= y <= hi:
            return n
    return "unknown"


def wcsv(name, header, rows):
    with open(os.path.join(OUT, name), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def records():
    for p in sorted(glob.glob(os.path.join(RAW, "*.json"))):
        with open(p) as f:
            yield json.load(f)


def family(j):
    r = j["roles"]
    h, g = r.split(">")
    s = {h, g}
    if "hinge" in s:
        return "hinge"
    if "ball" in s or "socket" in s:
        return "ball"
    if "clip" in s:
        return "clip-" + ("stud" if "stud" in s else "bar")
    if "bar" in s or "barhole" in s:
        return "bar-hole"
    if "axle" in s or "axlehole" in s:
        return "axle"
    if "pin" in s or "pinhole" in s:
        return "pin"
    if h == "stud":
        return "stud"
    return "other"


def stud_class(j):
    """For a stud joint, where it points: plain (stud up, guest upright), sideways, studs-down, offNN."""
    if j["w"] == "up":
        return "stud-up" if j["turn"] < 5 else "stud-up-guest-turned"
    if j["w"] == "side":
        return "sideways"
    if j["w"] == "down":
        return "studs-down"
    return j["w"]


def load_years():
    return omr_mine.load_years()


def cmd_agg(argv):
    global OUT, RAW
    ap = argparse.ArgumentParser(
        prog="omr_agg",
        description="Make the usage, gap and motif tables from the per-model records tools/omr_mine.py wrote "
                    "(OUT/raw/*.json). Writes csv and json tables into OUT. Standard library only.")
    ap.add_argument("--out", help="the miner's output folder (default: the environment variable SKRIDTVIS_OMR_OUT)")
    ap.add_argument("--years", help="the Rebrickable sets.csv the miner used (default: SKRIDTVIS_OMR_YEARS)")
    a = ap.parse_args(argv)
    OUT = a.out or os.environ.get("SKRIDTVIS_OMR_OUT")
    if not OUT or not os.path.isdir(os.path.join(OUT, "raw")):
        print("omr_agg: give --out or set SKRIDTVIS_OMR_OUT to the miner's output folder (the one holding raw/)",
              file=sys.stderr)
        return 2
    RAW = os.path.join(OUT, "raw")
    omr_mine.configure(None, a.years or os.environ.get("SKRIDTVIS_OMR_YEARS"), OUT)
    years = load_years()
    st = collections.Counter()
    use_j = collections.Counter()
    use_s = collections.defaultdict(set)
    fam_era = collections.defaultdict(set)
    sets_era = collections.defaultdict(set)
    host_s = collections.defaultdict(set)
    host_j = collections.Counter()
    guest_s = collections.defaultdict(set)
    guest_j = collections.Counter()
    hg_s = collections.defaultdict(set)
    hg_j = collections.Counter()
    wt_s = collections.defaultdict(set)
    wt_j = collections.Counter()
    host_era = collections.defaultdict(lambda: collections.defaultdict(set))
    fam_pairs = {f: (collections.defaultdict(set), collections.Counter()) for f in
                 ("clip-bar", "clip-stud", "hinge", "ball", "pin", "axle", "bar-hole")}
    hinge_hist = collections.Counter()
    clip_hist = collections.Counter()
    pin_brick = (collections.defaultdict(set), collections.Counter())
    noconn_s = collections.defaultdict(set)
    noconn_n = collections.Counter()
    noconn_ex = {}
    missing_s = collections.defaultdict(set)
    gap_s = collections.defaultdict(set)
    gap_ex = {}
    coll_s = collections.defaultdict(set)
    coll_v = collections.defaultdict(list)
    coll_ex = {}
    mot_s = collections.defaultdict(set)
    mot_ex = {}
    sanity = []
    covered = []
    total_parts = total_joints = 0
    lic_out = []
    secs = 0.0
    for r in records():
        st[r["status"]] += 1
        secs += r.get("secs", 0)
        for x in r.get("licence_refused", []):
            lic_out.append((r["file"], x.get("block", ""), x.get("licence") or "", x.get("why", "")))
        s = r["set"]
        y = years.get(s, 0)
        covered.append((r["file"], s, y, r["status"], r.get("parts", ""), r.get("secs", "")))
        if r["status"] != "ok":
            continue
        e = era(y)
        sets_era[e].add(s)
        total_parts += r["parts"]
        total_joints += len(r["joints"])
        bp = r["body_parts"]
        sanity.append((r["file"], s, y, r["parts"], bp, r["in_main"], round(r["in_main"] / bp, 3) if bp else "",
                       round(r.get("in_big", 0) / bp, 3) if bp else "",
                       r["components"], r["isolated_body"], json.dumps(r.get("kinds", {}))))
        for p, n in r["noconn"].items():
            noconn_s[p].add(s)
            noconn_n[p] += n
            noconn_ex.setdefault(p, r["file"])
        for p in r.get("missing", {}):
            missing_s[p].add(s)
        for j in r["joints"]:
            if j["noise"]:
                continue
            f = family(j)
            cls = stud_class(j) if f == "stud" else j["w"]
            k = (f, j["roles"], cls, j["hs"])
            use_j[k] += 1
            use_s[k].add(s)
            tag = f if f != "stud" else ("stud-" + cls if cls in ("sideways", "studs-down") else
                                         ("stud-off" if cls.startswith("off") else "stud-plain"))
            fam_era[(tag, e)].add(s)
            if f == "stud" and j["hs"] == "top" and j["turn"] < 5 and cls != "stud-up":
                # plain stacking inside a sub-assembly that the set turns as a whole
                wt_s[(j["h"], cls if not cls.startswith("off") else "off-quarter")].add(s)
                wt_j[(j["h"], cls if not cls.startswith("off") else "off-quarter")] += 1
            if f == "stud" and (j["hs"] != "top" or j["turn"] >= 5):
                host_s[j["h"]].add(s)
                host_j[j["h"]] += 1
                host_era[j["h"]][e].add(s)
                guest_s[j["g"]].add(s)
                guest_j[j["g"]] += 1
                hg_s[(j["h"], j["g"], cls, j["hs"])].add(s)
                hg_j[(j["h"], j["g"], cls, j["hs"])] += 1
            if f in fam_pairs:
                d, c = fam_pairs[f]
                d[(j["h"], j["g"], j["roles"])].add(s)
                c[(j["h"], j["g"], j["roles"])] += 1
            if f == "hinge":
                hinge_hist[int(15 * round(j["rot"] / 15))] += 1
            if f.startswith("clip"):
                clip_hist[int(15 * round(j["rot"] / 15))] += 1
            if f == "pin":
                pin_brick[0][(j["h"], j["g"], j["roles"])].add(s)
                pin_brick[1][(j["h"], j["g"], j["roles"])] += 1
        for gp in r["gaps"]:
            k = (gp["a"], gp["b"], tuple(gp["R"]), tuple(gp["p"]), gp["ra"] > 0 and gp["rb"] > 0)
            gap_s[k].add(s)
            gap_ex.setdefault(k, (r["file"], gp["ia"], gp["ib"]))
        for c in r["coll"]:
            k = (c["a"], c["b"], tuple(c["R"]), tuple(c["p"]), c["roles"])
            coll_s[k].add(s)
            coll_v[k].append(c["v"])
            coll_ex.setdefault(k, (r["file"], c["ia"], c["ib"]))
        for ks, m in r["motifs"].items():
            mot_s[ks].add(s)
            if ks not in mot_ex:
                mot_ex[ks] = dict(m, file=r["file"], set=s)

    ok = [x for x in sanity]
    nsets = len({x[1] for x in ok})
    # ------------------------------------------------------------------ 0 coverage
    wcsv("coverage.csv", ["file", "set", "year", "status", "parts", "secs"], covered)
    wcsv("licence-kept-out.csv", ["file", "block", "licence line", "why"], lic_out)
    # ------------------------------------------------------------------ 1 usage
    rows = sorted(((k[0], k[1], k[2], k[3], use_j[k], len(use_s[k])) for k in use_j), key=lambda x: -x[4])
    wcsv("usage.csv", ["family", "roles host>guest", "world class", "host side", "joints", "sets"], rows)
    fam = collections.Counter()
    fam_sets = collections.defaultdict(set)
    for k in use_j:
        f = k[0] if k[0] != "stud" else ("stud-" + k[2] if k[2] in ("sideways", "studs-down", "stud-up",
                                                                     "stud-up-guest-turned") else "stud-off-quarter")
        fam[f] += use_j[k]
        fam_sets[f] |= use_s[k]
    summ = sorted(((f, fam[f], len(fam_sets[f]), round(100 * len(fam_sets[f]) / max(1, nsets), 1)) for f in fam),
                  key=lambda x: -x[1])
    wcsv("usage-summary.csv", ["class", "joints", "sets", "% of sets"], summ)
    # host side breakdown for studs
    hs = collections.Counter()
    hs_s = collections.defaultdict(set)
    for k in use_j:
        if k[0] == "stud":
            hs[(k[2], k[3])] += use_j[k]
            hs_s[(k[2], k[3])] |= use_s[k]
    wcsv("usage-stud-world-by-host-side.csv", ["world class", "host connector side", "joints", "sets"],
         sorted(((a, b, hs[(a, b)], len(hs_s[(a, b)])) for (a, b) in hs), key=lambda x: -x[2]))
    eras = [n for n, _, _ in ERAS]
    tags = sorted({t for (t, _e) in fam_era})
    wcsv("trend-by-era.csv", ["technique"] + [f"% sets {e} (n={len(sets_era[e])})" for e in eras],
         [[t] + [round(100 * len(fam_era[(t, e)]) / max(1, len(sets_era[e])), 1) for e in eras] for t in tags])

    # ------------------------------------------------------------------ 2 parts carrying techniques
    def top(d, c, n=40):
        return sorted(d, key=lambda k: (-len(d[k]), -c[k]))[:n]

    wcsv("snot-hosts.csv", ["host part", "sets", "joints"] + [f"sets {e}" for e in eras],
         [(h, len(host_s[h]), host_j[h]) + tuple(len(host_era[h][e]) for e in eras) for h in top(host_s, host_j)])
    wcsv("turned-subassembly-hosts.csv", ["host part (top studs, whole assembly turned)", "world class", "sets", "joints"],
         [k + (len(wt_s[k]), wt_j[k]) for k in top(wt_s, wt_j, 40)])
    wcsv("snot-guests.csv", ["guest part", "sets", "joints"], [(g, len(guest_s[g]), guest_j[g]) for g in top(guest_s, guest_j)])
    wcsv("snot-pairs.csv", ["host", "guest", "world class", "host side", "sets", "joints"],
         [k + (len(hg_s[k]), hg_j[k]) for k in top(hg_s, hg_j, 60)])
    for f, (d, c) in fam_pairs.items():
        wcsv(f"pairs-{f}.csv", ["host (male side)", "guest", "roles", "sets", "joints"],
             [k + (len(d[k]), c[k]) for k in top(d, c, 40)])
    wcsv("hinge-angle-histogram.csv", ["relative turn (deg, 15 deg bins)", "hinge joints"], sorted(hinge_hist.items()))
    wcsv("clip-angle-histogram.csv", ["relative turn (deg, 15 deg bins)", "clip joints"], sorted(clip_hist.items()))

    # ------------------------------------------------------------------ 4 gaps
    wcsv("gap-a-no-connectors.csv", ["part", "sets", "pieces", "example file"],
         [(p, len(noconn_s[p]), noconn_n[p], noconn_ex[p]) for p in top(noconn_s, noconn_n, 200)])
    wcsv("gap-a2-no-geometry.csv", ["part", "sets"], sorted(((p, len(v)) for p, v in missing_s.items()), key=lambda x: -x[1]))
    gb = sorted(gap_s, key=lambda k: -len(gap_s[k]))
    wcsv("gap-b-touching-unjoined.csv", ["part a", "part b", "both have rows", "sets", "R of b in a", "pos of b in a",
                                        "example file", "line idx a", "line idx b"],
         [(k[0], k[1], k[4], len(gap_s[k]), " ".join(f"{x:g}" for x in k[2]), " ".join(map(str, k[3])))
          + gap_ex[k] for k in gb[:300]])
    gc = sorted(coll_s, key=lambda k: (-len(coll_s[k]), -max(coll_v[k])))
    wcsv("gap-c-joined-but-colliding.csv", ["part a", "part b", "roles", "sets", "max LDU^3", "R of b in a",
                                           "pos of b in a", "example file", "flat idx a", "flat idx b"],
         [(k[0], k[1], k[4], len(coll_s[k]), max(coll_v[k]), " ".join(f"{x:g}" for x in k[2]),
           " ".join(map(str, k[3]))) + coll_ex[k] for k in gc[:300]])

    # ------------------------------------------------------------------ 3 motifs
    ranked = sorted(mot_s, key=lambda k: -len(mot_s[k]))
    mrows = []
    top_m = []
    for ks in ranked[:2500]:
        m = mot_ex[ks]
        parts = " + ".join(p["part"] for p in m["parts"])
        roles = "; ".join(e[4] for e in m["edges"])
        mrows.append((len(mot_s[ks]), len(m["parts"]), parts, roles, m["set"], ks))
        top_m.append(dict(m, sets=len(mot_s[ks]), key=ks))
    wcsv("motifs.csv", ["sets", "parts", "part ids", "joints (roles)", "example set", "canonical key"], mrows)
    with open(os.path.join(OUT, "motifs-top.json"), "w") as f:
        json.dump(top_m, f)

    # ------------------------------------------------------------------ 5 sanity
    shares = [x[6] for x in ok if x[6] != ""]
    shares_big = [x[7] for x in ok if x[7] != ""]
    wcsv("sanity-per-model.csv", ["file", "set", "year", "parts", "body parts (no minifig/sticker/flex)",
                                  "body parts in main body", "share", "share in bodies of 10+ parts", "components", "isolated", "noise kinds"],
         sorted(ok, key=lambda x: (x[6] if x[6] != "" else 2)))
    summary = {
        "status": dict(st), "models_ok": len(ok), "sets_ok": nsets, "parts": total_parts, "joints": total_joints,
        "cpu_secs": round(secs), "share_median": statistics.median(shares) if shares else None,
        "share_mean": round(statistics.mean(shares), 3) if shares else None,
        "share_p10": sorted(shares)[len(shares) // 10] if shares else None,
        "share_bodies10_median": statistics.median(shares_big) if shares_big else None,
        "share_bodies10_p10": sorted(shares_big)[len(shares_big) // 10] if shares_big else None,
        "models_by_era": {e: sum(1 for x in ok if era(x[2]) == e) for e in eras + ["unknown"]},
        "noconn_parts": len(noconn_s), "motif_keys": len(mot_s),
        "licence_blocks_kept_out": len(lic_out),
    }
    with open(os.path.join(OUT, "summary.json"), "w") as f:
        json.dump(summary, f, indent=1)
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(cmd_agg(sys.argv[1:]))
