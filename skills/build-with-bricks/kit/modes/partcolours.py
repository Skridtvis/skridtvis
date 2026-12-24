"""In which colours was this part in official LEGO sets? Ask BEFORE designing with a part.

    ~/.build-with-bricks/python kit/modes/partcolours.py 85984                         every colour it was in a set in
    ~/.build-with-bricks/python kit/modes/partcolours.py 85984 87747 --in white,coral  only these colours, one line per part

A colour is an LDraw name (any case; quote a name with spaces) or an LDraw number. The number after a name is the LDraw
number, the one a script uses. Reads the produced index (Rebrickable's downloads, kit/modes/produced.py); no network.
Where the kit's catalogue lacks a number the set data has (4589b), a line names the kit's own (4589), or says that there is none.
Where the set data knows another number of the same shape only (48310: 47543), a line names that number.
A colour name nobody knows is named in the first line, and the others are answered.
Exit code 0; 2 when it cannot run (no index, or not one colour name known).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check  # noqa: E402
import common  # noqa: E402
import produced  # noqa: E402
from check import twins, with_letter  # noqa: E402


HEAD = "Each colour: LDraw name, LDraw number. The number is LDraw's, for scripts: a shop has its own."


def kit_numbers(pid: str, lib=None) -> list[tuple[str, str]] | None:
    """None when the kit can place `pid`, or cannot be asked (no bricklayer-sdk here). Else the numbers it has instead, each with its
    name, none chosen: where an LDraw pointer leads; the number without its mould letter; the number with another letter. Often empty."""
    try:
        import bricklayer as bl
    except ImportError:
        return None
    if bl.part_exists(pid):
        return None
    m = re.fullmatch(r"(\d+)[a-z]?", pid)
    ways = [[lib.canonical(pid)] if lib is not None and pid in lib else [], [m[1]] if m else [], [m[1] + x for x in "abcdefghijklmnopqrstuvwxyz"] if m else []]
    have = next((h for h in ([p for p in w if bl.part_exists(p)] for w in ways) if h), [])
    return [(p, " ".join(bl.Element(p, bl.Color.WHITE).spec.name.split())) for p in have]


def ask(ctx: check.Context, pid: str, codes=None) -> dict:
    """{part, name, matched_as, known, plain, passes_as: {mould: codes}, moulds, printed_only, no, not_known}: lists of LDraw colour codes.
    Without `codes`: every colour the part was in a set in (then `no` and `not_known` stay empty)."""
    idx = ctx.index
    pid = common.norm_part(pid)
    rb, how = check.resolve_produced(idx, pid, ctx.lib)
    kit = kit_numbers(pid, ctx.lib) if rb else None
    out = {"part": pid, "in_kit": kit is None, "kit_has": kit or [], "name": idx["names"].get(rb, "") if rb else "", "known": rb is not None, "matched_as": rb if rb != pid else None,
           "moulds": [] if rb else with_letter(idx, pid), "twins": [] if idx["_pairs"].get(rb) else twins(idx, pid, ctx.lib),
           "is_print": check.is_print(pid, ctx.lib) and rb != pid, "plain": [], "passes_as": {}, "printed_only": [], "no": [], "not_known": []}
    if out["is_print"]:
        out["print_numbers"] = check.print_numbers(idx, pid, rb, ctx.lib)
        out["print_colours"] = sorted(set().union(*(idx["_own"].get(n, idx["_pairs"][n]) for n in out["print_numbers"])))
    for c in (sorted(idx["_pairs"].get(rb, ())) if codes is None else codes):
        r = check.check_produced(ctx, {"part": rb if out["is_print"] else pid, "colour": c}) if rb else {"produced": None}
        if r["produced"] is None:
            out["not_known"].append(c)
        elif not r["produced"]:
            out["no"].append(c)
        elif r.get("printed_only"):
            out["printed_only"].append(c)
        elif r.get("passes_as"):
            out["passes_as"].setdefault(" or ".join(r["passes_as"]), []).append(c)
        else:
            out["plain"].append(c)
    return out


def colour_code(name: str) -> int | None:
    """The LDraw number of an LDraw colour name or number, hyphens and gray or grey as you like; None when nobody knows it."""
    n = produced.norm_colour(name)
    es = common.load_free_colours()["colours"]
    if n.isdigit():
        return int(n)
    for e in sorted(es, key=lambda e: not e.get("free")):
        if produced.norm_colour(e["ldraw_name"]) == n:
            return int(e["ldraw"])
    return None


def short(ctx: check.Context, codes) -> str:
    """"White 15, Black 0": LDraw names with the LDraw number, solid colours first, then by name."""
    named = [(common._is_trans(c), ctx.label(c).split(" (")[0], c) for c in codes]
    return ", ".join(n if n == "colour %d" % c else "%s %d" % (n, c) for _, n, c in sorted(named))


def text(ctx: check.Context, r: dict, asked: bool) -> str:
    head = r["part"] + (" " + r["name"] if r["name"] else "") + (" (as %s)" % r["matched_as"] if r["matched_as"] else "")
    if r["twins"]:
        return "%s: no set data under %s; the same shape (LDraw) has the number %s, which the source has in sets: ask for %s" % (
            head, r["part"], " or ".join(r["twins"]), "one of them" if len(r["twins"]) > 1 else "that")
    if r["moulds"]:
        return "%s: not known as %s; the source has %s: ask for %s" % (head, r["part"], ", ".join(r["moulds"]), "one of them" if len(r["moulds"]) > 1 else "that")
    if not r["known"]:
        return "%s: not known: the source has no part of this number (that is not 'not made'); check the number" % head
    L = [head + (" [a print: first the print itself, then its plain part]" if r["is_print"] else "")]
    if r["is_print"]:
        L.append("  the print itself%s" % (" (%s) in sets: %s" % (", ".join(r["print_numbers"]), short(ctx, r["print_colours"])) if r["print_numbers"] else ": not known (no number of its own in the set data)"))
    if not r["in_kit"]:
        L.append("  the kit has no %s: %s" % (r["part"], "by number it has %s. Look with part(): if that is your part, use that number in a script" % ", ".join("%s (%s)" % k for k in r["kit_has"])
                                              if r["kit_has"] else "a script cannot place it under this number; search with find()"))
    if r["plain"] or not asked:
        L.append("  in sets: " + (short(ctx, r["plain"]) or "in no set plain, under its own number"))
    L += ["  passes as %s (look at that mould first): %s" % (m, short(ctx, cs)) for m, cs in r["passes_as"].items()]
    if r["printed_only"]:
        L.append("  only with a print, no set shows the plain part: " + short(ctx, r["printed_only"]))
    if r["no"]:
        L.append("  in no set: " + short(ctx, r["no"]))
    if r["not_known"]:
        L.append("  not known (the source has no such colour): " + short(ctx, r["not_known"]))
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="In which colours was this part in official LEGO sets?")
    ap.add_argument("parts", nargs="+", help="LDraw part numbers")
    ap.add_argument("--in", dest="colours", help="only these colours: LDraw names or numbers, with commas")
    ap.add_argument("--ldraw", help="LDraw library folder (default: LDRAW_DIR)")
    ap.add_argument("--cache", help="data cache folder (default: MODEL_SKILLS_CACHE or ~/.cache/model-skills)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    codes, bad = None, []
    if a.colours:
        names = [n.strip() for n in a.colours.split(",") if n.strip()]
        codes = [colour_code(n) for n in names]
        bad = [n for n, c in zip(names, codes) if c is None]
        if bad:
            print("no colour of this name: %s (the names: kit/modes/colours-free.json)%s" % (
                ", ".join(bad), "; the others are answered" if len(bad) < len(names) else ""), file=sys.stderr if a.json else sys.stdout)
        if len(bad) == len(names):
            return 2
        codes = list(dict.fromkeys(c for c in codes if c is not None))
    ctx = check.Context(a.ldraw, a.cache)
    if ctx.index is None:
        print("no up-to-date produced index in the cache: run '~/.build-with-bricks/python kit/modes/produced.py build' once")
        return 2
    res = [ask(ctx, p, codes) for p in a.parts]
    if a.json:
        print(json.dumps({"snapshot": ctx.index["meta"]["snapshot_date"], "source": produced.SOURCE, "unknown_colours": bad, "parts": res}, indent=1))
    else:
        print(HEAD)
        print("\n".join(text(ctx, r, codes is not None) for r in res))
        print("Set data: Rebrickable, snapshot %s. In a set once, not: on sale today." % ctx.index["meta"]["snapshot_date"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
