"""Check a model or a parts list in a building mode.

    ~/.build-with-bricks/python kit/modes/cli.py MODEL.ldr                         produced mode (the default), soft
    ~/.build-with-bricks/python kit/modes/cli.py MODEL.ldr --mode free             free mode, hard
    ~/.build-with-bricks/python kit/modes/cli.py MODEL.ldr --mode produced --hard  produced mode, a flagged line fails
    ~/.build-with-bricks/python kit/modes/cli.py MODEL.ldr --mode sourceable       can a supplier deliver it? Needs a supplier; none is built in
    ~/.build-with-bricks/python kit/modes/cli.py LIST.csv --ids bricklink          a parts list in BrickLink numbers
    ~/.build-with-bricks/python kit/modes/cli.py MODEL.ldr --json                  the full result as JSON

A soft pass with flagged lines ends in "PASS (soft), N flagged".
A model with lines the kit leaves out (malformed, mirrored, stretched, a part it does not know) never passes: "NOT READ" says how many and which.
Nor does a file without any part.
Exit code 0 when the check passes (a soft pass too), 1 when it fails, 2 when it cannot run.
Before the first produced check: ~/.build-with-bricks/python kit/modes/produced.py build (downloads once, at most daily).
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check  # noqa: E402
import common  # noqa: E402


def not_read(path):
    """{what: lines} of a model that the kit leaves out: the same account as K-READ of checks.py. None when the kit cannot be asked."""
    kit = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if kit not in sys.path:
        sys.path.append(kit)
    try:
        import bricklayer  # noqa: F401
    except ImportError:
        return None
    import warnings
    import kit_read
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")     # an odd colour is told by the check itself
        return kit_read.read(path)[1]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Check a model or parts list in a building mode.")
    ap.add_argument("path", help=".ldr / .mpd model, or a parts list (.csv, .tsv, BrickLink .xml)")
    ap.add_argument("--mode", type=common.mode_name, choices=common.MODES, default=common.DEFAULT_MODE)
    ap.add_argument("--hard", action="store_true", help="a flagged line fails the check (always so in free and sourceable)")
    ap.add_argument("--ids", choices=["ldraw", "bricklink"], default="ldraw", help="numbering of a parts list")
    ap.add_argument("--ldraw", help="LDraw library folder (default: LDRAW_DIR)")
    ap.add_argument("--cache", help="data cache folder (default: MODEL_SKILLS_CACHE or ~/.cache/model-skills)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        open(a.path, "rb").close()
    except OSError as e:
        print("cannot open %s: %s. Nothing was checked." % (a.path, (e.strerror or str(e)).lower()), file=sys.stderr)
        return 2
    ctx = check.Context(a.ldraw, a.cache)
    tr = None
    if a.ids == "bricklink" or a.path.lower().endswith(".xml"):
        import translate
        tr = translate.Translator(a.ldraw, a.cache, index=ctx.index)
    try:
        lines = common.read_input(a.path, ids=a.ids, translator=tr)
    except (SyntaxError, ValueError) as e:      # a broken XML file (ParseError is a SyntaxError), a quantity that is no number
        print("cannot read %s as a parts list: %s. Nothing was checked." % (a.path, e), file=sys.stderr)
        return 2
    hard = True if a.hard else None
    res = check.run(lines, a.mode, ctx, hard)
    if a.path.lower().endswith(common.MODEL_FILES):
        lost = not_read(a.path)
        if lost is None:
            print("NOTE: bricklayer-sdk is not here, so nobody looked for lines that are mirrored or cannot be read", file=sys.stderr)
        elif lost:
            res["not_read"], res["ok"] = lost, False
    if a.json:
        print(json.dumps(res, indent=1, default=list))
    else:
        print(check.report(res, ctx))
    if any("no_produced_data" in r["reasons"] for r in res["lines"]):
        return 2
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
