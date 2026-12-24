"""The building-mode check: one verdict per line of a model or parts list, with reason codes and
offers. A line is never dropped: every line comes back, passed or flagged.

Modes:
  free       every shape in the user's LDraw library, in every normal colour (our allow list),
             minus separate systems, stickers and the like. Hard: a failing line fails the model.
             Offline.
  produced   (default) shape and colour were together in an official LEGO set, by Rebrickable's
             public downloads, built into a cache by produced.py. Soft by default (lines are
             flagged, the model still passes), hard on request. Every result names the snapshot.
  sourceable  a configured supplier says the part can be supplied. No supplier is built in. With no
             supplier, or offline, the check refuses with no_supply_check; it never falls back
             to produced.

With --hard a part that passes in Pearl Silver (LDraw 179) or Flat Silver (315) gets a note, no reason code: the source has one
colour for both (`one_colour_for` in the JSON).

Reason codes (a line can carry several):
  unknown_part         the part id is not known to the source this mode uses (not "not produced")
  unknown_colour       the colour has no counterpart in the source (not "not produced")
  no_colour            the line has no colour (colour 16 at the top of a model)
  not_a_normal_colour  free: the colour is not in our allow list
  denied_category      free: a separate system, a sticker or printed card
  not_in_sets          produced: this shape was never in a set in this colour
  printed_only         produced, --hard only: this shape was in sets in this colour only with a print or a pattern; no
                       set shows the plain part in it (not "never made"). Soft: a note, no reason code
  print_other_colour   produced, --hard only: a printed part, and the source knows this print, but in sets only in other
                       colours. A print the source does not know is a note, never a reason. Soft: a note, no reason code
  no_produced_data     produced: the index has not been built yet
  supply_unsure        sourceable: the supplier cannot promise this line at this quantity
  no_supply_check      sourceable: no supplier configured, or it could not be reached

For a print known only in other colours the offers are the colours that print was made in. Else, in this order: the same shape in the nearest produced colour; a mould variant or an
alternate in the same colour; a substitute from smaller parts of the same kind; else keep and flag.
"""
from __future__ import annotations

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import produced  # noqa: E402

LDRAW_PRINT = re.compile(r"^(\d+[a-z]?)(p[0-9a-z]{2,4}|pat[0-9a-z]{2,4})$")
LDRAW_FORMED = re.compile(r"^(.+)-f\d+$")
MOULD_LETTER = re.compile(r"^(\d+)[a-z]$")
SIZE = re.compile(r"^(\d+)x(\d+)$")


# ------------------------------------------------------------------ produced lookups
# Two halves the kit places one by one, and sets list as one part: half -> (the whole part, which half). The half has no colours of its own
# in the source. The only such hinge in sets since 2011: 3830 and 3831, 3937 and 3938, 3639 and 3640, the click hinges are listed half by half.
HALF_OF = {"2429": ("73983", 0), "19952": ("73983", 0), "2430": ("73983", 1), "19953": ("73983", 1)}


def whole_parts(lines: list[dict]) -> list[dict]:
    """The lines with every two halves of one colour as one line of the whole part, where its first half stood, with `halves`. A half without
    its other half stays as it is, with `half_alone`: the whole part has to be bought for it."""
    left = {}
    for l in lines:
        if l["part"] in HALF_OF:
            whole, k = HALF_OF[l["part"]]; n = left.setdefault((whole, l.get("colour")), [0, 0]); n[k] += l.get("qty", 1)
    if not left:
        return lines
    pairs = {k: min(n) for k, n in left.items()}; single = {k: [v - pairs[k] for v in n] for k, n in left.items()}
    out, said = [], set()
    for l in lines:
        if l["part"] not in HALF_OF:
            out.append(l); continue
        whole, k = HALF_OF[l["part"]]; key = (whole, l.get("colour"))
        if pairs[key] and key not in said:
            said.add(key); out.append({"part": whole, "colour": l.get("colour"), "qty": pairs[key], "halves": [h for h, (w, _) in HALF_OF.items() if w == whole][::2]})
        n = min(single[key][k], l.get("qty", 1)); single[key][k] -= n
        if n:
            out.append({**l, "qty": n, "half_alone": whole})
    return out
LINE_KIND = re.compile(r"\b(string|hose|tube)\b", re.I)
LENGTH = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)L\b")


def named_line(index: dict, pid: str, lib: common.Library) -> str | None:
    """The source's number of a ready line (string, hose, tube) that has another one in LDraw (75924: 14226c21). Two proofs are asked
    for: the LDraw part file names that number, and both names give the same length in studs. One without the other is no proof:
    LDraw's 39L tube names the source's 38L."""
    h = lib.header(pid)
    for n in h["rebrickable"] if LINE_KIND.search(h["title"]) else ():
        name = index["names"].get(n, ""); size = LENGTH.findall(h["title"])
        if n in index["_pairs"] and size and size == LENGTH.findall(name) and LINE_KIND.search(name):
            return n
    return None


def named_letter(index: dict, pid: str, lib: common.Library) -> str | None:
    """The source's number with a mould letter for a part that LDraw has without one, or with another (6177: 6177b). The LDraw part file
    itself must name it, and only one such number; the same digits alone are no proof (3245: 3245a, b, c)."""
    root = re.match(r"\d+", pid)
    own = {n for n in lib.header(pid)["rebrickable"] if root and MOULD_LETTER.match(n) and n[:-1] == root[0] and n in index["_pairs"]}
    return own.pop() if len(own) == 1 and re.fullmatch(r"\d+[a-z]?", pid) else None


def twins(index: dict, pid: str, lib: common.Library | None) -> list[str]:
    """Other numbers of the same shape that the source has in a set, where `pid` itself has none (48310: 47543). Named, never chosen."""
    return [p for p in lib.same_shape(pid) if index["_pairs"].get(p)] if lib is not None and pid in lib else []


def resolve_produced(index: dict, pid: str, lib: common.Library | None = None) -> tuple[str | None, str]:
    """The Rebrickable id that holds the colours of LDraw part `pid`, and how it was found."""
    pairs, known = index["_pairs"], index["_known"]
    seen = set()

    def go(p, depth):
        if p in seen or depth > 6:
            return None, ""
        seen.add(p)
        if p in pairs:
            return p, "exact" if depth == 0 else ""
        if p in HALF_OF and HALF_OF[p][0] in pairs:
            return HALF_OF[p][0], "half of that part"
        if lib is not None and p in lib:
            c = lib.canonical(p)
            if c != p:
                got, _ = go(c, depth + 1)
                if got:
                    return got, "LDraw alias"
        m = LDRAW_FORMED.match(p)
        if m:
            got, _ = go(m.group(1), depth + 1)
            if got:
                return got, "LDraw formed suffix"
        m = LDRAW_PRINT.match(p)
        if m:
            got, _ = go(m.group(1), depth + 1)
            if got:
                return got, "LDraw print to plain part"
        m = MOULD_LETTER.match(p)
        if m:
            got, _ = go(m.group(1), depth + 1)
            if got:
                return got, "mould letter dropped"
        n = named_line(index, p, lib) if lib is not None and p in lib and p not in known else None
        if n:
            return n, "the number its LDraw file names; same length"
        n = named_letter(index, p, lib) if lib is not None and p in lib and p not in known else None
        if n:
            return n, "the number its LDraw file names"
        return None, ""

    got, how = go(pid.lower(), 0)
    if got:
        return got, how or "resolved"
    if pid.lower() in known:
        return pid.lower(), "known part, in no set inventory"
    return None, "unknown"


def produced_has(index: dict, pid: str, code: int, lib=None):
    """True / False, or None when the part or colour is unknown."""
    rb, how = resolve_produced(index, pid, lib)
    if rb is None or code not in index["_mapped"]:
        return None
    return code in index["_pairs"].get(rb, ())


def with_letter(idx: dict, pid: str) -> list[str]:
    """The numbers the source has that are this one and one mould letter: 3245 gives 3245a, 3245b ... Never chosen between."""
    return [p for p in (pid + x for x in "abcdefghijklmnopqrstuvwxyz") if p in idx["names"]] if pid.isdigit() else []


SILVERS = {179: "Pearl Silver (LDraw 179)", 315: "Flat Silver (LDraw 315)"}     # one colour in the source (produced.OVERRIDES)
PRINTED_ONLY = "in sets only with a print in this colour; no set shows the plain part in it: check before buying"


def is_print(pid: str, lib: common.Library | None = None) -> bool:
    """Is LDraw part `pid` itself a printed part?"""
    pid = pid.lower()
    return any(LDRAW_PRINT.match(p) for p in ([pid, lib.canonical(pid)] if lib is not None and pid in lib else [pid]))


def print_numbers(index: dict, pid: str, rb: str | None, lib: common.Library | None) -> list[str]:
    """The source's own numbers of printed LDraw part `pid`: those its LDraw file names ("Rebrickable 98138pr0082"), when the source
    has them in a set and knows them as a print of the same mould. Empty: not known, which is no "never in a set"."""
    if rb is None or lib is None or pid not in lib:
        return []
    def near(p, maps):  # every number reached from p through these relations
        seen, todo = {p}, [p]
        for q in todo:
            for m in maps:
                new = [x for x in m.get(q, ()) if x not in seen]
                seen.update(new)
                todo.extend(new)
        return seen
    same = near(rb, [index["mould"]])
    return [n for n in dict.fromkeys(lib.header(lib.canonical(pid))["rebrickable"]) if n in index["_pairs"] and n != rb
            and (near(n, [index["print_base"], index["mould"]]) & same or rb == "973" and produced.TORSO_ASSEMBLY.match(n))]


def print_verdict(ctx: Context, idx: dict, pid: str, rb: str | None, code: int) -> dict | None:
    """What the source says of a printed part ITSELF in this colour; None for a part that is no print. `known` True: the print was in
    a set in this colour; False: it was in sets, but not in this colour (with --hard the line fails, print_other_colour); None: not
    known, which fails nothing. `text` says it in words, `colours` where the print was made. Else the plain mould decides."""
    if not is_print(pid, ctx.lib):
        return None
    nums = print_numbers(idx, pid, rb, ctx.lib)
    plain = "in sets in this colour only with another print" if rb and produced.printed_only(idx, rb, code) else "in sets in this colour"
    mould = "the plain mould %s was %s" % (rb, plain) if code in idx["_pairs"].get(rb, ()) else "the plain mould was in no set in this colour either" if rb else "the plain mould is not known"
    if not nums:
        return {"known": None, "numbers": [], "colours": set(), "text": "the print itself: not known (no number of its own in the set data); " + mould}
    own = {n: idx["_own"].get(n, idx["_pairs"][n]) for n in nums}
    have = set().union(*own.values())
    if code in have:
        return {"known": True, "numbers": nums, "colours": have, "text": "the print itself was in sets in this colour (%s)" % ", ".join(n for n in nums if code in own[n])}
    return {"known": False, "numbers": nums, "colours": have, "text": "the print itself (%s) was in sets only in %s, not in this colour; %s" % (
        ", ".join(nums), ", ".join(ctx.label(c).split(" (")[0] for c in sorted(have)), mould)}


# ------------------------------------------------------------------ substitutes
def _kinds():
    with open(common.EQUIVALENTS, encoding="utf-8") as f:
        return json.load(f)["kinds"]


def substitutes(pid: str) -> list[list[tuple[str, int]]]:
    """Ways to make plain brick / plate / tile `pid` from two smaller ones of the same kind."""
    kinds = _kinds()
    for kind, table in kinds.items():
        rev = {v: k for k, v in table.items()}
        if pid not in rev:
            continue
        w, l = map(int, SIZE.match(rev[pid]).groups())
        out = []
        for a in range(l - 1, 0, -1):          # split the length
            b = l - a
            pa, pb = table.get("%dx%d" % (w, a)), table.get("%dx%d" % (w, b))
            if pa and pb and a >= b:
                out.append([(pa, 1), (pb, 1)] if pa != pb else [(pa, 2)])
        if w > 1:                              # split the width
            for a in range(w - 1, 0, -1):
                b = w - a
                pa = table.get("%dx%d" % (min(a, l), max(a, l)))
                pb = table.get("%dx%d" % (min(b, l), max(b, l)))
                if pa and pb and a >= b:
                    out.append([(pa, 1), (pb, 1)] if pa != pb else [(pa, 2)])
        return out
    return []


# ------------------------------------------------------------------ the check
class Context:
    """Everything a check reads, loaded once."""

    def __init__(self, ldraw: str | None = None, cache: str | None = None, index_path: str | None = None,
                 supplier=None):
        self.ldraw = common.ldraw_dir(ldraw)
        self.lib = common.Library(self.ldraw) if self.ldraw else None
        self.ldconfig = common.read_ldconfig(os.path.join(self.ldraw, "LDConfig.ldr")) if self.ldraw else {}
        self.free = common.free_codes()
        self.rgb = {int(e["ldraw"]): e["rgb"] for e in common.load_free_colours()["colours"]}
        self.deny = common.load_category_deny()
        self.cache = cache
        self._index_path = index_path
        self._index = False
        self.supplier = supplier

    @property
    def index(self):
        if self._index is False:
            self._index = produced.load_index(self.cache, self._index_path)
        return self._index

    def label(self, code):
        return common.colour_label(code, self.ldconfig) if code is not None else "no colour"


def _line_out(line, mode):
    return {"part": line["part"], "colour": line.get("colour"), "qty": line.get("qty", 1), "mode": mode,
            "ok": True, "reasons": [], "offers": [], "notes": [],
            **{k: line[k] for k in ("source_ids", "halves", "half_alone") if k in line}}


def _denied(ctx: Context, pid: str) -> str | None:
    if ctx.lib is None or pid not in ctx.lib:
        return None
    h = ctx.lib.header(ctx.lib.canonical(pid))
    cat = (h["category"] or "").lower()
    first = (h["title"].lstrip("~_=|").split() or [""])[0].lower()
    for d in ctx.deny:
        if cat == d or first == d:
            return h["category"] or first
    return None


def check_free(ctx: Context, line: dict) -> dict:
    out = _line_out(line, "free")
    pid, code = line["part"], line.get("colour")
    if ctx.lib is None:
        out.update(ok=False, reasons=["unknown_part"], notes=["no LDraw library found (set LDRAW_DIR): free mode needs it"])
        return out
    if pid not in ctx.lib:
        out["ok"] = False
        out["reasons"].append("unknown_part")
        out["notes"].append("no part file %s.dat in the LDraw library" % pid)
    else:
        d = _denied(ctx, pid)
        if d:
            out["ok"] = False
            out["reasons"].append("denied_category")
            out["notes"].append("category %s is out of the free mode" % d)
    if code is None:
        out["ok"] = False
        out["reasons"].append("no_colour")
    elif code not in ctx.free:
        out["ok"] = False
        out["reasons"].append("not_a_normal_colour" if code in ctx.ldconfig or code in ctx.rgb else "unknown_colour")
        near = common.nearest_colours(code, ctx.free, ctx.rgb, 1) if code in ctx.rgb else []
        for c, dist in near:
            out["offers"].append({"kind": "nearest_normal_colour", "part": pid, "colour": c,
                                  "label": ctx.label(c), "distance": dist})
    if not out["ok"] and not out["offers"]:
        out["offers"].append({"kind": "keep_and_flag"})
    return out


def check_produced(ctx: Context, line: dict, hard: bool = False) -> dict:
    out = _line_out(line, "produced")
    out["produced"] = None      # True: in a set in this colour; False: never in one; None: not known
    idx = ctx.index
    if idx is None:
        out.update(ok=False, reasons=["no_produced_data"],
                   notes=["no up-to-date produced index in the cache: run '~/.build-with-bricks/python kit/modes/produced.py build' once"])
        return out
    out["snapshot"] = idx["meta"]["snapshot_date"]
    pid, code = line["part"], line.get("colour")
    rb, how = resolve_produced(idx, pid, ctx.lib)
    if how not in ("exact", "unknown"):
        out["notes"].append("matched as %s (%s)" % (rb, how))
    if code is None:
        out["reasons"].append("no_colour")
    if rb is None:
        out["reasons"].append("unknown_part")
        out["notes"].append("part not in the downloaded catalogue under this number: unknown, not 'not produced'")
        out["moulds"] = {m: produced._in_sets(idx, m, code)[0] for m in with_letter(idx, pid)}      # "plain", "print" or None, under its own number
        if out["moulds"]:       # named, never chosen: the line stays unknown
            out["mould_note"] = "not known as %s; the source has %s: name the one you mean" % (pid, ", ".join(
                m + ("" if code not in idx["_mapped"] else {"plain": " (in sets in this colour)", "print": " (in this colour only with a print)"}.get(how, " (in no set in this colour)")) for m, how in out["moulds"].items()))
            out["notes"].append(out["mould_note"])
        out["twins"] = {m: produced._in_sets(idx, m, code)[0] for m in twins(idx, pid, ctx.lib)}
        if out["twins"]:        # named, never chosen, as above
            out["twin_note"] = "not known as %s; the same shape has another number the source knows: %s. Use that number" % (pid, ", ".join(
                m + ("" if code not in idx["_mapped"] else {"plain": " (in sets in this colour)", "print": " (in this colour only with a print)"}.get(how, " (in no set in this colour)")) for m, how in out["twins"].items()))
            out["notes"].append(out["twin_note"])
    if code is not None and code not in idx["_mapped"]:
        out["reasons"].append("unknown_colour")
        out["notes"].append("colour %s has no counterpart in the downloaded colour list: unknown, not 'not produced'" % code)
    if out["reasons"]:
        out["ok"] = not hard
        out["offers"].append({"kind": "keep_and_flag"})
        return out
    have = idx["_pairs"].get(rb, set())
    out["produced"] = code in have
    own = print_verdict(ctx, idx, pid, rb, code)
    if own:             # a note in the soft check; in the hard one a print known only in other colours fails
        out["print_itself"] = own["known"]
        out["print_numbers"] = own["numbers"]
        out["print_note"] = own["text"]
        out["notes"].append(own["text"])
    if out["produced"]:
        other = produced.passes_as(idx, rb, code)
        same = [m for m in other if ctx.lib is not None and ctx.lib.canonical(m) == ctx.lib.canonical(pid)]
        if same:        # LDraw moved one number to the other: the same part, only spelled differently; not for the report
            out["notes"].append("matched as %s (LDraw alias)" % same[0])
        elif other:     # a note, not a flag: neither `ok` nor the exit code changes
            out["passes_as"] = other
            itself = "only with a print in this colour" if code in idx["_print_only"].get(rb, ()) else "in no set in this colour"
            out["notes"].append("passes as %s: %s itself was %s, the other mould was" % (" or ".join(other), rb, itself))
        if produced.printed_only(idx, rb, code) and not is_print(pid, ctx.lib):      # a note too; the model's own prints are not judged
            out["printed_only"] = True
            out["notes"].append(PRINTED_ONLY)
            if hard:
                out["ok"] = False
                out["reasons"].append("printed_only")
                out["offers"] = proven_offers(ctx, idx, rb, pid, code, have)
    else:
        out["ok"] = not hard
        out["reasons"].append("not_in_sets")
        out["offers"] = (proven_offers if hard else offers_for)(ctx, idx, rb, pid, code, have)
    if own and own["known"] is False:
        if hard:
            out["ok"] = False
            out["reasons"].append("print_other_colour")
        if out["reasons"]:      # a flagged line: the colours of the print, not of its plain mould
            out["offers"] = colour_offers(ctx, idx, pid, code, own["colours"]) or [{"kind": "keep_and_flag"}]
    if hard and out["ok"] and code in SILVERS and any(set(SILVERS) <= set(c) for c in idx["colour_map"].values()):
        out["one_colour_for"] = [c for c in SILVERS if c != code]       # a note: the line still passes
        out["notes"].append("the set data has one colour for %s: it does not say which of the two this was made in" % " and ".join(SILVERS.values()))
    return out


def proven_offers(ctx: Context, idx: dict, rb: str, pid: str, code: int, have: set[int]) -> list[dict]:
    """offers_for() without any pair that was in sets only with a print: under --hard such an offer would fail again."""
    proven = {c for c in have if not produced.printed_only(idx, rb, c)}
    return [o for o in offers_for(ctx, idx, rb, pid, code, proven) if not _rests_on_print(ctx, idx, o)] or [{"kind": "keep_and_flag"}]


def _rests_on_print(ctx: Context, idx: dict, offer: dict) -> bool:
    """Would this offer itself hold a printed-only pair?"""
    return any(produced.printed_only(idx, resolve_produced(idx, o["part"], ctx.lib)[0] or o["part"], o["colour"])
               for o in offer.get("parts", [offer] if "part" in offer else []))


def colour_offers(ctx: Context, idx: dict, pid: str, code: int, have: set[int]) -> list[dict]:
    """The same part in the nearest of the colours `have`: up to three, colours no longer made last."""
    offers = []
    normal_have = [c for c in have if c in ctx.free]
    old = produced.not_current(idx, normal_have)
    for c, dist in common.nearest_colours(code, normal_have, ctx.rgb, 3, last=old):
        o = {"kind": "nearest_produced_colour", "part": pid, "colour": c, "label": ctx.label(c), "distance": dist}
        if common._is_trans(c) != common._is_trans(code):
            o["note"] = "changes between solid and transparent: no colour of the same kind was produced"
        if c in old:
            o["last_year"] = old[c]
            o["label"] += ", a colour in no set since %d" % old[c]
        offers.append(o)
    return offers


def offers_for(ctx: Context, idx: dict, rb: str, pid: str, code: int, have: set[int]) -> list[dict]:
    offers = colour_offers(ctx, idx, pid, code, have)
    for kind, table in (("mould_variant", idx["mould"]), ("alternate", idx["alternate"])):
        for other in table.get(rb, ()):
            if code in idx["_pairs"].get(other, ()):
                offers.append({"kind": kind, "part": other, "colour": code, "label": ctx.label(code),
                               "name": idx["names"].get(other, "")})
    for option in substitutes(pid if pid in _all_equivalent_ids() else rb):
        if all(code in idx["_pairs"].get(resolve_produced(idx, p, ctx.lib)[0] or p, ()) for p, _ in option):
            offers.append({"kind": "substitute_smaller_parts", "parts": [{"part": p, "colour": code, "per_line": n}
                                                                          for p, n in option],
                           "label": ctx.label(code), "note": "joins at a seam: weaker than one part"})
            break
    if not offers:
        offers.append({"kind": "keep_and_flag"})
    return offers


_EQ_IDS: set[str] = set()


def _all_equivalent_ids() -> set[str]:
    if not _EQ_IDS:
        for t in _kinds().values():
            _EQ_IDS.update(t.values())
    return _EQ_IDS


def check_sourceable(ctx: Context, lines: list[dict]) -> list[dict]:
    import supply
    outs = [_line_out(l, "sourceable") for l in lines]
    sup = ctx.supplier if ctx.supplier is not None else supply.configured()
    if sup is None:
        for o in outs:
            o.update(ok=False, reasons=["no_supply_check"],
                     notes=["no supplier is configured: supply cannot be checked (this mode does not fall back to produced)"])
        return outs
    try:
        answers = sup.check([{"part": l["part"], "colour": l.get("colour"), "qty": l.get("qty", 1)} for l in lines])
    except supply.SupplyUnavailable as e:
        for o in outs:
            o.update(ok=False, reasons=["no_supply_check"], notes=["supplier %s could not be reached: %s" % (sup.name, e)])
        return outs
    for o, a in zip(outs, answers):
        o["supplier"] = sup.name
        o["as_of"] = a.as_of
        o["supply"] = {"verdict": a.verdict, "qty_sure": a.qty_sure, "reason": a.reason}
        if a.verdict != "sure" or (a.qty_sure is not None and a.qty_sure < o["qty"]):
            o["ok"] = False
            o["reasons"].append("supply_unsure")
            idx = ctx.index
            if idx is not None and o["colour"] is not None:
                rb, _ = resolve_produced(idx, o["part"], ctx.lib)
                if rb:
                    o["offers"] = offers_for(ctx, idx, rb, o["part"], o["colour"], idx["_pairs"].get(rb, set()))
                    o["notes"].append("offers come from the produced data (snapshot %s); their supply is not checked yet"
                                      % idx["meta"]["snapshot_date"])
            if not o["offers"]:
                o["offers"].append({"kind": "keep_and_flag"})
    return outs


def run(lines: list[dict], mode: str = common.DEFAULT_MODE, ctx: Context | None = None, hard: bool | None = None) -> dict:
    """Checks every line in `mode`. Returns {mode, ok, hard, snapshot?, source?, lines, summary}."""
    mode = common.mode_name(mode)
    if mode not in common.MODES:
        raise ValueError("mode must be one of %s" % ", ".join(common.MODES))
    ctx = ctx or Context()
    if hard is None:
        hard = mode in ("free", "sourceable")
    if mode != "free":
        lines = whole_parts(lines)
    if mode == "free":
        res = [check_free(ctx, l) for l in lines]
    elif mode == "produced":
        res = [check_produced(ctx, l, hard) for l in lines]
    else:
        res = check_sourceable(ctx, lines)
    flagged = [r for r in res if r["reasons"]]
    out = {"mode": mode, "hard": hard, "ok": bool(res) and all(r["ok"] for r in res), "lines": res,
           "summary": {"lines": len(res), "parts": sum(r["qty"] for r in res), "flagged_lines": len(flagged),
                       "by_reason": {}}}
    for r in res:
        for c in r["reasons"]:
            out["summary"]["by_reason"][c] = out["summary"]["by_reason"].get(c, 0) + 1
    if mode == "produced" and ctx.index is not None:
        out["snapshot"] = ctx.index["meta"]["snapshot_date"]
        out["source"] = "Set data: Rebrickable (rebrickable.com), downloaded %s" % ctx.index["meta"]["snapshot_date"]
    if mode == "free":
        out["source"] = "LDraw library at %s, colours: our allow list" % (ctx.ldraw or "(not found)")
    return out


def supplier_said(result: dict) -> str:
    """Who answered in sourceable mode. Never a supplier that was not asked or did not answer."""
    if any("no_supply_check" in r["reasons"] for r in result["lines"]):
        return "none. SUPPLY WAS NOT CHECKED (no supplier is connected, or it did not answer). Say so; do not say that the parts can be bought"
    return "configured supplier" if result["lines"] else ""


def report(result: dict, ctx: Context | None = None) -> str:
    """A short plain-text report: one line per flagged line, one per line that passes through another mould
    or only through a print, the summary."""
    ctx = ctx or Context()
    head = "mode %s (%s)" % (result["mode"], "hard" if result["hard"] else "soft")
    if result.get("snapshot"):
        head += ", data snapshot %s" % result["snapshot"]
    lines = [head, "source: %s" % (result.get("source") or supplier_said(result))]
    if any("no_produced_data" in r["reasons"] for r in result["lines"]):     # one answer for all lines: nothing was looked up
        old = os.path.isfile(os.path.join(ctx.cache or common.cache_dir(), "produced-index.json.gz"))
        return "\n".join([head, "NOT CHECKED: %d lines, %d parts. The kit has no list%s of the colours that parts were made in. This says nothing about the model." % (
            len(result["lines"]), sum(r["qty"] for r in result["lines"]), " of this version" if old else ""),
            "Do this once, then run the check again: ~/.build-with-bricks/python %s build%s" % (os.path.join(os.path.dirname(os.path.abspath(__file__)), "produced.py"), " --offline   (no download)" if old else "   (downloads public lists from rebrickable.com, at most once a day)"),
            "No network: say in the note that the colours were not checked, or run --mode free, which asks for a normal colour only."])
    for r in result["lines"]:
        if not r["reasons"]:
            continue
        lab = ctx.label(r["colour"])
        s = "  %s x%d in %s: %s" % (r["part"], r["qty"], lab, ", ".join(r["reasons"]))
        if r.get("moulds"):
            s += "\n      " + r["mould_note"]
        if r.get("twins"):
            s += "\n      " + r["twin_note"]
        for o in r["offers"][:3]:
            if o["kind"] == "keep_and_flag":
                s += "\n      offer: keep it and flag it"
            elif o["kind"] == "substitute_smaller_parts":
                s += "\n      offer: %s from %s (%s)" % (o["kind"], " + ".join("%dx %s" % (p["per_line"], p["part"]) for p in o["parts"]), o["note"])
            else:
                s += "\n      offer: %s: %s in %s" % (o["kind"], o["part"], o["label"])
        lines.append(s)
    for r in result["lines"]:
        said = (["passes as " + " or ".join(r["passes_as"])] if r.get("passes_as") else []) + ([PRINTED_ONLY] if r.get("printed_only") and not r["reasons"] else []) + ([r["print_note"]] if r.get("print_note") else [])
        if said:
            lines.append("  %s in %s: %s" % (r["part"], ctx.label(r["colour"]), ", ".join(said)))
    for r in result["lines"]:
        if r.get("halves"):
            lines.append("  %s x%d in %s: one part for every two halves (%s) of the model" % (r["part"], r["qty"], ctx.label(r["colour"]), " + ".join(r["halves"])))
        elif r.get("half_alone"):
            lines.append("  %s x%d in %s: half of %s, and its other half is not there in this colour: the whole part is to be bought for it" % (r["part"], r["qty"], ctx.label(r["colour"]), r["half_alone"]))
    for c in SILVERS:       # one line for the colour, however many parts
        ps = list(dict.fromkeys(r["part"] for r in result["lines"] if r.get("one_colour_for") and r["colour"] == c and not r["reasons"]))
        if ps:
            lines.append("  in %s: %s: passes, but the set data has one colour for this and %s, and does not say in which of the two a part was made: check before buying" % (
                SILVERS[c], ", ".join(ps[:12]) + (" and %d more" % (len(ps) - 12) if len(ps) > 12 else ""), " and ".join(n for o, n in SILVERS.items() if o != c)))
    sm = result["summary"]
    verdict = "PASS" if result["ok"] else "FAIL"
    if result["ok"] and sm["flagged_lines"]:        # only produced mode, soft, can pass with a flag
        verdict = "PASS (soft), %d flagged: not for a client who wants only parts made in their colour" % sm["flagged_lines"]
    if not result["lines"]:
        verdict = "FAIL: no part was found in it, so nothing was checked"
    if result.get("not_read"):      # cli.py: a model whose lines were not all read
        lost = result["not_read"]; n = sum(lost.values()); what = sorted(lost.items(), key=lambda kv: (-kv[1], kv[0]))
        lines.append("  NOT READ: %d line%s of the model left out by the kit, so no check stands for %s: %s" % (
            n, "" if n == 1 else "s", "it" if n == 1 else "them", "; ".join("%s (x%d)" % (k.replace("a matrix that is not a rotation,", "mirrored, stretched or skewed:"), v) for k, v in what[:8]) + ("; and %d more kinds" % (len(what) - 8) if len(what) > 8 else "")))
        verdict = "FAIL, %d line%s left out%s" % (n, "" if n == 1 else "s", "" if result["lines"] else ", and no part was found")
    lines.append("%d lines, %d parts, %d flagged %s -> %s" % (sm["lines"], sm["parts"], sm["flagged_lines"],
                                                             json.dumps(sm["by_reason"]), verdict))
    return "\n".join(lines)
