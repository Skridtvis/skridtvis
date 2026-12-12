#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""what the official sets do with one pair of parts, read from the miner's raw records.

    python3 tools/omr_pairs.py index [--out DIR] [--index FILE] [--jobs N]
    python3 tools/omr_pairs.py show A [B ...] [--poses] [--out DIR] [--index FILE]

Input: the per-model records `tools/omr_mine.py` wrote (DIR/raw/*.json; DIR is `--out`, else the environment
variable SKRIDTVIS_OMR_OUT, the folder you gave the miner). The records come from the official set models you mined
(https://library.ldraw.org/omr); no model file is read here and the parts library is not loaded.
Output of `index`: one JSON file, the per-pair index (`--index`, else the environment variable SKRIDTVIS_OMR_PAIRS_INDEX,
else DIR/pairs-index.json). The `conn_*_from_sets.py` tools read it. `show` only reads it and prints.

  index  one pass over the raw records (about a minute for the whole repository)
  show   every partner of A (or only B ...), by poses and sets; with --poses, the relative poses of B in A's
         frame, most sets first

Two sources per model file, both from the miner's record:
  joined    a two-part motif (the engine's conn graph joined them, non-plain joints only)
  touching  a gap row (boxes touch within 0.5 LDU, the conn graph did NOT join them, one is off the main body)
A pose is "R of B in A, position of B in A" rounded as the miner rounds it. Counts are distinct sets.
"""
import argparse
import collections
import json
import os
import sys

RAW = None
INDEX = None


def configure(out=None, index=None):
    """Set the miner's output folder and the index file (each falls back to its environment variable)."""
    global RAW, INDEX
    out = out or os.environ.get("SKRIDTVIS_OMR_OUT")
    RAW = os.path.join(out, "raw") if out else None
    INDEX = index or os.environ.get("SKRIDTVIS_OMR_PAIRS_INDEX") or (os.path.join(out, "pairs-index.json") if out else None)


def _one(path):
    try:
        r = json.load(open(path))
    except Exception:
        return None
    s = r.get("set", "")
    out = []
    for g in r.get("gaps", []) or []:
        out.append(("touching", g["a"], g["b"], tuple(g["R"]), tuple(g["p"])))
    for m in (r.get("motifs") or {}).values():
        ps = m["parts"]
        if len(ps) != 2:
            continue
        a, b = ps[0], ps[1]
        if a["i"] != m["anchor"]:
            a, b = b, a
        # b's pose in a's frame: a is the anchor (identity after its symmetry turn)
        out.append(("joined", a["part"], b["part"], tuple(round(x, 2) + 0.0 for x in b["R"]),
                    tuple(round(x) + 0 for x in b["p"]), m["edges"][0][4]))
    return s, r.get("file"), out


def cmd_index(argv, jobs=8):
    import multiprocessing as mp
    if RAW is None or not os.path.isdir(RAW):
        sys.exit("omr_pairs: the miner's records are not found: give --out or set SKRIDTVIS_OMR_OUT to the folder "
                 "holding raw/")
    if not INDEX:
        sys.exit("omr_pairs: give --index or set SKRIDTVIS_OMR_PAIRS_INDEX")
    raw = RAW
    files = [os.path.join(raw, f) for f in sorted(os.listdir(raw)) if f.endswith(".json")]
    idx = collections.defaultdict(lambda: collections.defaultdict(set))
    with mp.Pool(jobs) as pool:
        for got in pool.imap_unordered(_one, files, chunksize=8):
            if not got:
                continue
            s, fname, rows = got
            for row in rows:
                src, a, b, R, p = row[:5]
                extra = row[5] if len(row) > 5 else ""
                idx[(a, b)][(src, R, p, extra)].add((s, fname))
    entries = []
    for (a, b), v in sorted(idx.items()):
        entries.append({"a": a, "b": b, "poses": [
            {"src": src, "R": list(R), "p": list(p), "extra": extra, "sets": [list(x) for x in sorted(ss)]}
            for (src, R, p, extra), ss in sorted(v.items(), key=lambda kv: repr(kv[0]))]})
    tmp = INDEX + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"format": "pairs-index-1", "pairs": entries}, f, separators=(",", ":"))
    os.replace(tmp, INDEX)
    print(f"{len(entries)} part pairs from {len(files)} records -> {INDEX}")


def _load(path=None):
    """The index as {(a, b): {(src, R, p, extra): [(set, file), ...]}} (JSON, so reading it runs no code)."""
    if path is None and INDEX is None:
        configure()
    path = path or INDEX
    if not path or not os.path.isfile(path):
        sys.exit("omr_pairs: the pairs index is not found: run `python3 tools/omr_pairs.py index` first, or give "
                 "--index (or set SKRIDTVIS_OMR_PAIRS_INDEX)")
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    out = {}
    for e in doc["pairs"]:
        out[(e["a"], e["b"])] = {(x["src"], tuple(x["R"]), tuple(x["p"]), x["extra"]):
                                 [tuple(y) for y in x["sets"]] for x in e["poses"]}
    return out


def add_location_args(ap):
    """The two options every tool that reads the index takes."""
    ap.add_argument("--out", help="the miner's output folder, holding raw/ (default: the environment variable "
                                  "SKRIDTVIS_OMR_OUT)")
    ap.add_argument("--index", help="the pairs index file (default: SKRIDTVIS_OMR_PAIRS_INDEX, else OUT/pairs-index.json)")


def _flip(R, p):
    """A's pose in B's frame from B's pose in A's frame."""
    Rt = (R[0], R[3], R[6], R[1], R[4], R[7], R[2], R[5], R[8])
    q = tuple(-(Rt[3 * r] * p[0] + Rt[3 * r + 1] * p[1] + Rt[3 * r + 2] * p[2]) for r in range(3))
    return tuple(round(x, 2) + 0.0 for x in Rt), tuple(round(x) + 0 for x in q)


def gather(idx, a, b=None):
    """{partner: {(src, R, p, roles): sets}} with poses always of the partner in A's frame."""
    out = collections.defaultdict(lambda: collections.defaultdict(set))
    for (x, y), poses in idx.items():
        if x == a and (b is None or y == b):
            for (src, R, p, ex), ss in poses.items():
                out[y][(src, R, p, ex)] |= {s for s, _f in ss}
        elif y == a and (b is None or x == b) and x != y:
            for (src, R, p, ex), ss in poses.items():
                R2, p2 = _flip(R, p)
                out[x][(src, R2, p2, ex)] |= {s for s, _f in ss}
    return out


def example(idx, a, b, R, p):
    for key in ((a, b), (b, a)):
        for (src, R0, p0, ex), ss in idx.get(key, {}).items():
            if key == (a, b) and (R0, p0) == (R, p):
                return ss[0][1]
            if key == (b, a) and _flip(R0, p0) == (R, p):
                return ss[0][1]
    return ""


def cmd_show(parts, poses=False):
    idx = _load()
    a = parts[0]
    bs = parts[1:] or [None]
    for b in bs:
        g = gather(idx, a, b)
        rank = sorted(g.items(), key=lambda kv: -len(set().union(*kv[1].values())))
        for partner, ps in rank[: (40 if b is None else 1)]:
            alls = set().union(*ps.values())
            src = collections.Counter()
            for (s, _R, _p, _e), ss in ps.items():
                src[s] += len(ss)
            print(f"{a} with {partner}: {len(alls)} sets  ({', '.join(f'{k} {v}' for k, v in src.items())})")
            if poses:
                for (s, R, p, ex), ss in sorted(ps.items(), key=lambda kv: -len(kv[1]))[:12]:
                    print(f"    {len(ss):4d} sets  {s:8s} R {' '.join(f'{x:g}' for x in R)}  p {p}  {ex}"
                          f"  e.g. {example(idx, a, partner, R, p)}")


def main(argv):
    ap = argparse.ArgumentParser(
        prog="omr_pairs",
        description="Index the miner's per-model records by part pair, and show what the official sets do with "
                    "a pair of parts. Reads OUT/raw/*.json (tools/omr_mine.py's output); writes the pairs "
                    "index (JSON). No model file is read and the parts library is not loaded.")
    sub = ap.add_subparsers(dest="cmd")
    pi = sub.add_parser("index", help="build the pairs index from the miner's records")
    add_location_args(pi)
    pi.add_argument("--jobs", type=int, default=8, help="worker processes")
    ps = sub.add_parser("show", help="print the partners of a part, or the poses of one pair")
    ps.add_argument("parts", nargs="+", metavar="PART", help="A, then optionally B ...: part ids as the miner "
                                                              "wrote them (3001, 4624, ...)")
    ps.add_argument("--poses", action="store_true", help="print the relative poses, most sets first")
    add_location_args(ps)
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 2
    configure(a.out, a.index)
    if a.cmd == "index":
        cmd_index([], a.jobs)
    else:
        cmd_show(a.parts, a.poses)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
