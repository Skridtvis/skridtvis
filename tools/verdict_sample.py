# SPDX-License-Identifier: Apache-2.0
"""Run `verdict` over a named sample of model files and print the table of what it says: how many models end ok,
not ok and incomplete, and per issue code how many issues and how many models carry one. It is how the README's
table of results on real models is made, and how anyone can make it again.

    python3 tools/verdict_sample.py LIST DIR [--jobs N] [--json OUT]

LIST is a text file of model file names, one per line (`#` starts a comment); DIR the folder that holds them. The
models are not part of this package: the README names where the sample comes from (public model files you download
yourself). Needs SKRIDTVIS_LDRAW and SKRIDTVIS_SHADOW set, like `verdict`. Stdlib only.

What it counts for each error, beside its code: whether every part it names has connector rows in the data. An error
that names a part without any connector row is counted as "part without connector data": a model a person built
holds together, so such an error is most likely a gap in the data rather than a fault of the model. It is a lower
bound on the data gaps, not a diagnosis: a part may have rows and still lack the one its joint needs.
"""
import argparse
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))


def read_list(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for ln in f:
            ln = ln.split("#", 1)[0].strip()
            if ln:
                out.append(ln)
    return out


def one(args):
    """(name, verdict summary) for one model file; a failure to run is its own status, never a finding."""
    name, folder = args
    from skridtvis import conn, verdict
    try:
        v = verdict.check_file(os.path.join(folder, name))
    except Exception as e:      # the command failing: status "failed", with its cause
        return name, {"status": "failed", "why": f"{type(e).__name__}: {e}"[:200]}
    rowless = {}

    def has_rows(part):
        if part not in rowless:
            try:
                rowless[part] = not conn.points(part)
            except Exception:
                rowless[part] = True
        return not rowless[part]
    errors = []
    for d in v["issues"]:
        if d["severity"] != "error":
            continue
        gap = any(not has_rows(p["part"]) for p in d["parts"])
        errors.append({"code": d["code"], "part_without_rows": gap})
    warnings = {}
    for d in v["issues"]:
        if d["severity"] == "warning":
            warnings[d["code"]] = warnings.get(d["code"], 0) + 1
    return name, {"status": v.get("status") or ("ok" if v["ok"] else "not ok"), "parts": v["parts"],
                  "checked": v["checked"], "errors": errors, "warnings": warnings}


def table(results):
    """The plain table of a {name: summary} dict, as lines."""
    n = len(results)
    by_status = {}
    for r in results.values():
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1
    out = [f"models: {n}"]
    for s in ("ok", "not ok", "incomplete", "failed"):
        if by_status.get(s):
            out.append(f"  {s:11} {by_status[s]:5}  ({100.0 * by_status[s] / n:.1f} percent)")
    codes = {}
    for r in results.values():
        seen = set()
        for e in r.get("errors", ()):
            c = codes.setdefault(e["code"], {"issues": 0, "models": 0, "without_rows": 0})
            c["issues"] += 1
            c["without_rows"] += 1 if e["part_without_rows"] else 0
            if e["code"] not in seen:
                c["models"] += 1
                seen.add(e["code"])
    out.append("errors by code: issues, models with one, issues naming a part without connector data")
    for code in sorted(codes):
        c = codes[code]
        out.append(f"  {code:15} {c['issues']:6} {c['models']:5} {c['without_rows']:6}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="verdict_sample.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("list", help="text file of model file names, one per line")
    ap.add_argument("dir", help="folder holding the model files")
    ap.add_argument("--jobs", type=int, default=1, help="models checked at once (default 1)")
    ap.add_argument("--json", default=None, help="also write every model's summary to this JSON file")
    a = ap.parse_args(argv)
    names = read_list(a.list)
    missing = [n for n in names if not os.path.isfile(os.path.join(a.dir, n))]
    if missing:
        print(f"verdict_sample.py: {len(missing)} listed file(s) not in {a.dir}, first: {missing[0]}", file=sys.stderr)
        return 2
    work = [(n, a.dir) for n in names]
    if a.jobs > 1:
        with ProcessPoolExecutor(max_workers=a.jobs) as ex:
            results = dict(ex.map(one, work))
    else:
        results = dict(map(one, work))
    for ln in table(results):
        print(ln)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=1, sort_keys=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
