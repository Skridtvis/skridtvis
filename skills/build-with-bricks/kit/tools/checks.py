"""checks.py MODEL.ldr [--only K-WEAK,K-SEE] [--skip K-SEE] [--waivers FILE] [--json OUT.json] [--weak N] [--full] [--brought] [--list]
Runs the named checks on a saved model and prints one row per finding: id, severity (P0 worst), rule, where, what.
The last line says PASS or FAIL, as the exit code does, and which findings fail.
--list prints the rules. A file with parts the kit cannot read says so in the first line (K-READ, P0). Round 1x1 parts whose turn
does not show are one line; --full lists each. --brought: the milder answer, only for a model that a person brings, never for one you built: small
overlaps, weak joints and loose parts are places to look at, and only bad overlaps stay open. --weak N flags cuts of N joints or fewer (default 2). Waivers: see kit/checks/__init__.py.
Exit code 1 when an open (not waived) P0 or P1 finding remains, or the file holds no part the kit can read; 2 when the file cannot be opened; else 0. K-SEE needs LDRAW_DIR."""
import argparse, json, os, sys
KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, KIT); sys.path.insert(0, os.path.join(KIT, "render"))
import checks

ap = argparse.ArgumentParser(usage=__doc__)
ap.add_argument("model", nargs="?"); ap.add_argument("--only"); ap.add_argument("--skip"); ap.add_argument("--waivers")
ap.add_argument("--json"); ap.add_argument("--weak", type=int, default=2); ap.add_argument("--list", action="store_true"); ap.add_argument("--full", action="store_true")
ap.add_argument("--brought", action="store_true")
a = ap.parse_args()
if a.list or not a.model:
    print(checks.rules_table()); sys.exit(0)
try:
    open(os.path.expanduser(a.model), "rb").close()
except OSError as e:
    print("FAIL: cannot open %s: %s. Nothing was checked." % (a.model, (e.strerror or str(e)).lower()), file=sys.stderr); sys.exit(2)
rows, info = checks.run(a.model, only=set(a.only.split(",")) if a.only else None, skip=set(a.skip.split(",")) if a.skip else None,
                        waivers=a.waivers, weak_threshold=a.weak, brought=a.brought)
print(checks.report(rows, info, a.full))
if not info["parts"]:
    print("checks: %s holds no part the kit can read. Nothing was checked: this is NOT a pass." % a.model)
if a.json:
    json.dump({"info": info, "rows": rows}, open(a.json, "w"), indent=1, default=str)
ok, said = checks.verdict(rows, info, bool(a.only or a.skip))
print(said)
sys.exit(0 if ok else 1)
