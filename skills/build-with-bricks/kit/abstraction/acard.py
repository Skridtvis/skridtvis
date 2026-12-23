#!/usr/bin/env python3
"""acard: the query door of the abstraction catalogue: what official LEGO models keep, drop and make bigger, by class, kind and size.

    python3 acard.py find WORDS...      the class (branch number) of a subject, in common words: dachshund, flower shop, small car
    python3 acard.py REF --parts 320 [--kind k2] [--full] [--more] [--json]        (or --size "150 to 499")
    python3 acard.py tree [REF]         the tree of classes
    python3 acard.py limits             what this catalogue can and cannot tell
    python3 acard.py help

Standard library only: any python3, from any folder, offline. Answers are plain text, by default about 45 lines (--more lifts the cap; --full shows
everything). Reads only the files beside it: cards/ and parents/, tree.csv, extents.csv (sizes in studs), derived.json (examples: sets by number and name),
rebrickable-part-counts.json (part counts of those sets, by Rebrickable) and aliases.json. How its answer is used: collection.md. Direction for a builder, not part engineering.
"""
import csv, json, os, re, sys, collections

HERE = os.path.dirname(os.path.abspath(__file__))
TREE_CSV = os.path.join(HERE, "tree.csv")
SIZES = ["under 50", "50 to 149", "150 to 499", "500 to 999", "1,000 to 2,499", "2,500 and more"]
CAP = 46
FIRST = ("The person's order first, then the chosen direction (SKILL.md, Five directions), then this: habits of official LEGO sets, the usual case; one set may differ. "
         "Where the order or the direction says otherwise, follow them.")
TRUE = ("Shorten, enlarge the naming feature, use few bold colours: that is for toys, playsets, small models and caricature. When the order wants the real thing "
        "(a lifelike display model, a client's own thing, a named original copied true), proportions, feature size and colours stay true, whatever a line below "
        "says; simplify only what is too small to build.")

LIMITS = [
    "What this catalogue can and cannot tell:",
    "- A card is the usual case of official LEGO sets. One particular set may differ. Where the order names an original, the order wins.",
    "- It speaks of what shows from outside. For the back, the inside and small detail go by the order and by the real thing.",
    "- For fiction, 'real' means the design on screen or page.",
    "- An example at a size is one or two sets, not a habit: take ideas from it, no rule.",
    "- Sizes in studs are of official models of the class, all kinds together, scenes among them: a first guess.",
    "- Proportions at a size and the one-line stance are the loosest lines; the do-not lines and the cues are the firmest.",
    "- Whether your model is good shows on your model: render it and look.",
    "- A card says what LEGO shows. It does not say how to build it: parts, joints and techniques are in the technique pages and cards of this skill.",
]

# ---------------------------------------------------------------- helpers

def norm(s):
    return " ".join(str(s).lower().replace(",", "").split())

SIZE_BY_NORM = {norm(s): s for s in SIZES}

def to_size(s):
    return SIZE_BY_NORM.get(norm(s)) if s else None

def parts_to_size(n):
    for lim, s in ((50, SIZES[0]), (150, SIZES[1]), (500, SIZES[2]), (1000, SIZES[3]), (2500, SIZES[4])):
        if n < lim:
            return s
    return SIZES[5]

def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None

_DATA = {}
def data(name):
    if name not in _DATA:
        _DATA[name] = read_json(os.path.join(HERE, name + ".json")) or {}
    return _DATA[name]

class Ctx:
    def __init__(self, parents_dir=None):
        self.parents_dir = parents_dir or os.environ.get("ACARD_PARENTS") or os.path.join(HERE, "parents")
        self.cards_dir = os.environ.get("ACARD_CARDS") or os.path.join(HERE, "cards")
        self.tree = []
        try:
            with open(TREE_CSV, newline="", encoding="utf-8") as f:
                self.tree = list(csv.DictReader(f))
        except OSError:
            pass
        self.by_ref = {r["ref"]: r for r in self.tree}
        self._cards = {}
        self._parents = {}

    def card(self, ref):
        if ref not in self._cards:
            c = read_json(os.path.join(self.cards_dir, ref + ".json"))
            self._cards[ref] = c if isinstance(c, dict) else None
        return self._cards[ref]

    def parent_card(self, ref):
        if ref not in self._parents:
            c = read_json(os.path.join(self.parents_dir, ref + ".json"))
            self._parents[ref] = c if isinstance(c, dict) else None
        return self._parents[ref]

    def name(self, ref):
        if ref == "ALL":
            return "The whole tree"
        r = self.by_ref.get(ref)
        if r:
            return r.get("name", "")
        for c in (self.card(ref), self.parent_card(ref)):
            if c and c.get("name"):
                return c["name"]
        return ""

    def children(self, ref):
        if ref == "ALL":
            return [r["ref"] for r in self.tree if "." not in r["ref"]]
        return [r["ref"] for r in self.tree if r["ref"].rsplit(".", 1)[0] == ref and "." in r["ref"]]

    def known(self, ref):
        return ref in self.by_ref or ref == "ALL" or self.card(ref) is not None or self.parent_card(ref) is not None

    def ancestors(self, ref):
        """nearest first, ALL last."""
        out = []
        r = ref
        while "." in r:
            r = r.rsplit(".", 1)[0]
            out.append(r)
        if ref != "ALL":
            out.append("ALL")
        return out

    def mark(self, ref):
        if self.card(ref):
            return "card"
        if self.parent_card(ref):
            return "parent card"
        return "no card"

    def all_refs(self):
        s = {r["ref"] for r in self.tree}
        try:
            for fn in os.listdir(self.cards_dir):
                if fn.endswith(".json"):
                    s.add(fn[:-5])
        except OSError:
            pass
        return sorted(s, key=refkey)

def refkey(ref):
    return [int(p) if p.isdigit() else 0 for p in ref.split(".")]

# ---------------------------------------------------------------- scope

def in_scope(scope, kind, size):
    scope = scope or {}
    if kind and scope.get("kinds") and kind not in scope["kinds"]:
        return False
    if size and scope.get("sizes") and size not in scope["sizes"]:
        return False
    return True

# ---------------------------------------------------------------- sections and the cap

class Answer:
    def __init__(self):
        self.sections = []  # [name, lines, min_lines]

    def add(self, name, lines, minimum=None, tier=2):
        lines = [l for l in lines if l is not None]
        self.sections.append([name, lines, len(lines) if minimum is None else min(minimum, len(lines)), tier])

    def lines(self, cap):
        secs = [[n, list(l), m, t] for n, l, m, t in self.sections]
        total = sum(len(s[1]) for s in secs)
        cut = 0
        if cap and total > cap:
            while sum(len(s[1]) for s in secs) > cap - 1:
                cand = [x for x in secs if len(x[1]) - x[2] > 0]
                if not cand:
                    break
                lo = min(x[3] for x in cand)
                best = max((x for x in cand if x[3] == lo), key=lambda x: len(x[1]) - x[2])
                best[1].pop()
                cut += 1
            allin = [l for s in secs for l in s[1]]
            if allin.count("From the family:") and "From the family:" in allin and (allin.index("From the family:") + 1 >= len(allin) or not allin[allin.index("From the family:") + 1].startswith("- [")):
                allin.remove("From the family:")
            while len(allin) > cap - 1:  # hard cut, keep the last lines
                del allin[max(1, len(allin) - 6)]
                cut += 1
            allin.append(f"({cut} lines left out to keep this short; use --more, or --full for everything.)")
            return allin
        return [l for s in secs for l in s[1]]

    def as_dict(self, cap):
        return {n: l for n, l, m, t in self.sections}

# ---------------------------------------------------------------- leaf card

def size_index(s):
    return SIZES.index(s) if s in SIZES else 0

def examples_line(ref, kid, size):
    x = data("derived").get("examples", {}).get(ref, {}).get(f"{kid}|{size}")
    n = data("rebrickable-part-counts").get("part_counts", {})
    return "  Examples: " + "; ".join(f"{s} {what}" + (f" ({n[s]} parts)" if s in n else "") for s, what in x) if x else None

def row_lines(r, kname, tag=""):
    kid = r.get("kind")
    head = f"- {kid} {kname.get(kid, '')}" + (tag if tag else f" at {r.get('size_class')}")
    if r.get("example"):
        return [f"{head}, an example: {r.get('what_it_is', '')}" + (" Direction: " + r["direction"] if r.get("direction") else "")]
    out = [f"{head}: {r.get('what_it_is', '')}"]
    mid = [f"{n}: {r[k]}" for n, k in (("Proportions", "proportions"), ("Scale", "scale"), ("Appears", "appears"), ("Absent", "absent")) if r.get(k)]
    if mid:
        out.append("  " + " ".join(mid))
    tail = []
    if r.get("direction"): tail.append("Direction: " + r["direction"])
    if r.get("usual"): tail.append("Usual: " + r["usual"] + ".")
    if tail:
        out.append("  " + " ".join(tail))
    return out

def leaf_answer(ctx, ref, card, size, kind, full):
    A = Answer()
    kinds = card.get("kinds") or []
    kname = {k.get("id"): k.get("kind", "") for k in kinds}
    rows = card.get("rows") or []
    A.add("first", [FIRST, TRUE])
    A.add("title", [f"# {card.get('ref', ref)} {card.get('name', ctx.name(ref))}"])
    ln = ["Covers: " + card.get("covers", "")]
    if card.get("not_this_card"):
        ln.append("Not this card: " + card["not_this_card"])
    A.add("covers", ln)
    A.add("stance", ["Stance: " + card["stance"]] if card.get("stance") else [])
    kl = ["Kinds:"]
    for k in kinds:
        if kind and k.get("id") != kind:
            continue
        s = f"- {k.get('id')} {k.get('kind', '')}."
        if k.get("tell"): s += " Tell: " + k["tell"]
        if k.get("differs"): s += " Differs: " + k["differs"]
        kl.append(s)
    if kind and len(kl) == 1:
        kl.append(f"- no kind {kind} on this card (kinds: {', '.join(kname)})")
    A.add("kinds", kl)  # never cut: the kind that was ordered may be the last one
    A.add("cues", ["What makes it read:"] + [f"- {q['id']} {q['cue']}" for q in card.get("cues") or [] if in_scope(q.get("scope"), kind, size)], 3)
    if full:
        A.add("distortions", ["Against the real thing:"] + [f"- {d['id']} {d.get('aspect', '')} real: {d.get('reality', '')} | LEGO: {d['lego']}"
                              for d in card.get("distortions") or [] if in_scope(d.get("scope"), kind, size)])
    A.add("direction", ["Direction:"] + [f"- {t}" for t in card.get("direction") or []])
    xl = ["Do not:"] + [f"- {x['text']}" for x in card.get("do_not") or [] if in_scope(x.get("scope"), kind, size)]
    if len(xl) == 1:
        xl.append("- none that applies to this kind and size.")
    A.add("do_not", xl)
    if full:
        fl = []
        if card.get("frame"): fl.append("Frame: " + card["frame"])
        if card.get("surface_colour"): fl.append("Surface and colour: " + card["surface_colour"])
        if card.get("also"): fl += ["Also:"] + [f"- {h}" for h in card["also"]]
        A.add("frame", fl)
    # rows
    ids = [kind] if kind else [k.get("id") for k in kinds]
    if size:
        A.add("rows_head", [f"At {size} parts:"])
        for kid in ids:
            rl = []
            ex_size = None
            far = False
            krows = [r for r in rows if r.get("kind") == kid]
            r = next((r for r in krows if r.get("size_class") == size), None)
            if r:
                rl += row_lines(r, kname)
                ex_size = size
            if not r or r.get("example"):
                good = [x for x in krows if not x.get("example") and x is not r]
                if not r:
                    rl.append(f"- {kid} {kname.get(kid, '')} at {size}: " + ("nothing usual at this size; the nearest:" if krows else
                              "nothing of its own at any size; go by its line under Kinds."))
                    good = good or krows
                if good:
                    i = size_index(size)
                    best = min(good, key=lambda x: (abs(size_index(x.get("size_class")) - i), size_index(x.get("size_class"))))
                    rl += row_lines(best, kname, f" nearest: {best.get('size_class')}")
                    ex_size = best.get("size_class")
                    far = abs(size_index(ex_size) - i) > 1
            A.add("rows_" + str(kid), rl, 1, tier=1 if far else 2)  # a row from a far size goes first
            if ex_size:
                ex = examples_line(ref, kid, ex_size)
                if ex:
                    A.add("examples_" + str(kid), [ex], 0, tier=1)
    else:
        rl = ["Sizes by kind (pass --size \"150 to 499\" or --parts 320 to see one):"]
        for kid in ids:
            parts = [f"{r.get('size_class')}{' (example)' if r.get('example') else ''}"
                     for r in sorted([r for r in rows if r.get("kind") == kid], key=lambda r: size_index(r.get("size_class")))]
            rl.append(f"- {kid} {kname.get(kid, '')}: " + ("; ".join(parts) if parts else "none"))
        A.add("rows", rl, 3)
    # measured
    line = extents(ref, size) if size else ""
    A.add("measured", ["Size in studs: " + line] if line else [])
    # family
    fam = []
    left = 6
    for a in ctx.ancestors(ref):
        pc = ctx.parent_card(a)
        if not pc or left <= 0:
            continue
        for s in (pc.get("shared") or [])[:4]:
            if left <= 0:
                break
            fam.append(f"- [{a} {ctx.name(a)}] {s['text']}")
            left -= 1
    A.add("family", (["From the family:"] + fam) if fam else [], 0, tier=0)
    return A

# ---------------------------------------------------------------- parent card

def parent_answer(ctx, ref, pc, size, full):
    A = Answer()
    A.add("first", [FIRST, TRUE])
    A.add("title", [f"# {pc.get('ref', ref)} {pc.get('name', ctx.name(ref))} (parent card)"])
    A.add("covers", ["Covers: " + str(pc.get("covers", ""))])
    sh = ["What the children share:"]
    for s in pc.get("shared") or []:
        if isinstance(s, dict):
            sh.append(f"- {s.get('text', '')} (for {', '.join(s.get('children') or [])})")
    A.add("shared", sh, 2)
    sp = ["What splits them:"]
    for s in pc.get("splits") or []:
        if isinstance(s, dict):
            sp.append(f"- {s.get('axis', '')}: {s.get('text', '')}")
    A.add("splits", sp, 2)
    rt = ["Route:"]
    for s in pc.get("route") or []:
        if isinstance(s, dict):
            rt.append(f"- if {s.get('if', '')}: go {s.get('go', '')} {ctx.name(s.get('go', ''))}")
    A.add("route", rt)
    if pc.get("kinds_common"):
        A.add("kinds", ["Kinds that recur: " + pc["kinds_common"]])
    lad = []
    for s in pc.get("size_ladder") or []:
        if isinstance(s, dict) and (not size or s.get("size_class") == size):
            lad.append(f"- {s.get('size_class')}: {s.get('text', '')}")
    if lad:
        A.add("ladder", ["Size ladder:" + (f" (only {size})" if size else "")] + lad, 2)
    elif size:
        A.add("ladder", [f"Size ladder: no line for {size}."])
    dr = ["Direction:"] + [f"- {d.get('text') if isinstance(d, dict) else d}" for d in pc.get("direction") or []]
    A.add("direction", dr)
    ch = ["Children:"]
    kids = ctx.children(ref)
    if not kids:
        kids = pc.get("children") or []
    for k in kids:
        ch.append(f"- {k} {ctx.name(k)} [{ctx.mark(k)}]")
    A.add("children", ch, 4)
    return A

def nocard_answer(ctx, ref):
    A = Answer()
    nm = ctx.name(ref)
    A.add("first", [FIRST, TRUE])
    kids = ctx.children(ref)
    if kids:
        A.add("title", [f"# {ref} {nm}: no card of its own; choose a child."])
        have = [k for k in kids if ctx.mark(k) != "no card"]
        ch = [f"Children ({len(have)} of {len(kids)} with a card):"]
        for k in kids:
            ch.append(f"- {k} {ctx.name(k)} [{ctx.mark(k)}]")
        A.add("children", ch, 4)
        anc = next((a for a in ctx.ancestors(ref) if ctx.parent_card(a)), None)
        if anc:
            A.add("hint", [f"Nearest parent card: acard.py {anc}"])
        return A
    A.add("title", [f"# {ref} {nm}: no card for this branch."])
    hint = []
    anc = [a for a in ctx.ancestors(ref) if a != "ALL"]
    pc = next((a for a in ctx.ancestors(ref) if ctx.parent_card(a) or ctx.card(a)), None)
    if pc == "ALL":
        hint.append("No parent card either. Ask for the class the built object itself belongs to: acard.py find WORDS (a wall clock: 60.60 Furniture and household objects).")
    elif pc:
        hint.append(f"Nearest card: parent branch {pc} {ctx.name(pc)}: acard.py {pc}")
    elif anc:
        sib = [k for k in ctx.children(anc[0]) if k != ref and ctx.card(k)]
        hint.append(f"Parent branch {anc[0]} {ctx.name(anc[0])}" + (f"; sibling cards: {', '.join(sib)}" if sib else "") + ".")
    A.add("hint", hint)
    return A

# ---------------------------------------------------------------- other commands

FILLER = {"a", "an", "the", "of", "for", "with", "and", "in", "on", "my", "our", "lego", "model", "set", "brick", "built", "small", "large", "big", "little", "tiny", "cute", "real"}

def words_of(text):
    """small letters, hyphens open, a plural s off."""
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in re.findall(r"[a-z0-9]+", str(text).lower().replace("'s", ""))]

def alias_hits(words):
    """[(branch, phrase)], longest phrase first; a word is used once, so 'flower shop' is a shop and no flower, and 'police car with a helicopter' gives both."""
    refs = collections.defaultdict(list)  # a phrase may name two things: a beetle is a car or an insect
    for ref, ps in data("aliases").get("words", {}).items():
        for p in ps:
            refs[tuple(words_of(p))].append(ref)
    table = sorted(refs.items(), key=lambda x: (-len(x[0]), x[0]))
    left = list(words); hits = []
    for phrase, rs in table:
        n = len(phrase)
        for i in range(len(left) - n + 1):
            if n and tuple(left[i:i + n]) == phrase:
                left[i:i + n] = [None] * n
                hits += [(i, ref, " ".join(phrase)) for ref in rs]
    return [(r, p) for _, r, p in sorted(hits)]

def literal(ctx, ws):
    res = []
    for ref in ctx.all_refs():
        r = ctx.by_ref.get(ref, {})
        card = ctx.card(ref)
        pc = ctx.parent_card(ref)
        parts = {
            "name": (r.get("name") or (card or {}).get("name") or (pc or {}).get("name") or "").lower(),
            "path": (r.get("source_path") or "").lower(),
            "covers": ((card or {}).get("covers", "") + " " + (pc or {}).get("covers", "")).lower(),
            "kinds": " ".join(k.get("kind", "") for k in (card or {}).get("kinds", [])).lower(),
        }
        n = {k: [len(re.findall(r"\b" + re.escape(w), v)) for w in ws] for k, v in parts.items()}
        if all(any(n[k][i] for k in n) for i in range(len(ws))):
            res.append((-sum(3 * a + 2 * b + c + d for a, b, c, d in zip(n["name"], n["path"], n["covers"], n["kinds"])), refkey(ref), ref))
    return [x[2] for x in sorted(res)]

def cmd_find(ctx, words):
    """common words first (aliases.json), then words that begin like one in a name, path, 'covers' or kind of a card."""
    ws = words_of(" ".join(words))
    if not ws:
        return ["Usage: acard.py find WORDS..."], {}
    def line(ref, how=""):
        return f"- {ref} {ctx.name(ref)} [{ctx.mark(ref)}]{how}  {ctx.by_ref.get(ref, {}).get('source_path', '')}"
    hits = []
    for ref, phrase in alias_hits(ws):
        if ref not in [h[0] for h in hits]:
            hits.append((ref, phrase))
    core = [w for w in ws if w not in FILLER] or ws
    lit = [r for r in literal(ctx, core) if r not in [h[0] for h in hits]]
    q = " ".join(words)
    if hits:
        out = [f"'{q}': " + ("the class is" if len(hits) == 1 else "one word, two things: take the one that is meant" if len({p for _, p in hits}) == 1 else "a mixture, one class each (the one that names the main mass leads):")]
        out += [line(r, f" ('{p}')") for r, p in hits]
        if lit:
            out.append("Also named in: " + "; ".join(f"{r} {ctx.name(r)}" for r in lit[:4]))
    elif lit:
        out = [f"{len(lit)} {'branch matches' if len(lit) == 1 else 'branches match'} '{q}' (best first):"] + [line(r) for r in lit]
    else:
        some = [r for w in core for r in literal(ctx, [w])[:3]]
        out = [f"No branch holds '{q}'. Say what kind of thing it is (a breed: dog; a make: car), or open the tree: acard.py tree"]
        if some:
            out += ["Branches that hold one of the words:"] + [line(r) for r in dict.fromkeys(some)]
        return out, {"matches": []}
    return out + ["Next: acard.py REF --parts N (the parts of the main model)."], {"matches": [h[0] for h in hits] + lit}

def tree_lines(ctx, ref, depth, out, maxdepth=None):
    card = ctx.card(ref)
    out.append("  " * depth + f"{ref} {ctx.name(ref)}: " + (f"card, {len(card.get('kinds') or [])} kinds" if card else ctx.mark(ref)))
    if maxdepth is None or depth < maxdepth:
        for k in ctx.children(ref):
            tree_lines(ctx, k, depth + 1, out, maxdepth)

def descendants(ctx, ref):
    out = [ref] if ref != "ALL" else []
    for k in ctx.children(ref):
        out += descendants(ctx, k)
    return out

def cmd_tree(ctx, ref, more):
    if ref and not ctx.known(ref):
        return [f"Unknown branch {ref}. Try: acard.py find WORDS"], {}
    out = []
    if not ref or ref == "ALL":
        out.append("Pass a REF to open a subtree (the whole tree: --more).")
        roots = ctx.children("ALL")
        if more:
            for r in roots:
                tree_lines(ctx, r, 0, out)
        else:
            for r in roots:
                ds = descendants(ctx, r)
                cards = [d for d in ds if ctx.card(d)]
                out.append(f"{r} {ctx.name(r)}: {len(ds)} branches, {len(cards)} cards"
                           + (", parent card" if ctx.parent_card(r) else ""))
    else:
        tree_lines(ctx, ref, 0, out)
    return out, {}

HELP = """acard.py, the door of the abstraction catalogue: what official LEGO models keep, drop and make bigger, by class, kind and size.
  acard.py find WORDS...      the class of a subject, in common words (dachshund, T-rex, flower shop; a mixture gives one class each)
  acard.py REF --parts 320    the card of a class at that size (parts of the main model); or --size "150 to 499"; --kind k2 for one kind only
  acard.py tree [REF]         the tree of classes
  acard.py limits             what this catalogue can and cannot tell
Options: --more (lift the 45 line cap), --full (everything), --json.
Size classes: under 50; 50 to 149; 150 to 499; 500 to 999; 1,000 to 2,499; 2,500 and more.
For parts, joints and techniques use this skill's technique pages (collection.md)."""

# ---------------------------------------------------------------- the measured extents

def extents(ref, size):
    """one line from extents.csv for the class's own models at that size, or with its sub-branches; '' when there is none."""
    q = lambda r, k: f"{round(float(r[k + '_p25']))} to {round(float(r[k + '_p75']))}"
    m = lambda r, k: str(round(float(r[k + "_median"])))
    try:
        with open(os.path.join(HERE, "extents.csv"), newline="", encoding="utf-8") as f:
            cells = {r["scope"]: r for r in csv.DictReader(f) if r["ref"] == ref and r["size_class"] == size}
    except OSError:
        return ""
    r = cells.get("own") or cells.get("rollup")
    if not r:
        return ""
    return (f"official models of this class, all kinds together, a first guess: about {m(r, 'width')} wide x {m(r, 'length')} long x {m(r, 'height')} high in studs "
            f"(middle half {q(r, 'width')} x {q(r, 'length')} x {q(r, 'height')})")

# ---------------------------------------------------------------- main

def main(argv):
    a = list(argv)
    flags = {"--full": False, "--more": False, "--json": False}
    for f in flags:
        while f in a:
            a.remove(f); flags[f] = True
    def take(name):
        if name in a:
            i = a.index(name)
            v = a[i + 1] if i + 1 < len(a) else None
            del a[i:i + 2]
            return v
        return None
    size_arg = take("--size"); parts_arg = take("--parts"); kind = take("--kind"); parents = take("--parents")
    ctx = Ctx(parents)
    if not a or a[0] in ("help", "-h", "--help"):
        emit([FIRST] + HELP.split("\n"), flags, {"command": "help"}); return 0
    cmd = a[0]
    cap = None if (flags["--more"] or flags["--full"]) else CAP
    def emit_cap(lines, extra=None):
        if cap and len(lines) > cap:
            n = len(lines) - cap + 1
            lines = lines[:cap - 1] + [f"({n} more lines; use --more.)"]
        emit([FIRST] + lines, flags, extra or {})
    if cmd == "limits":
        emit([FIRST] + LIMITS, flags, {"command": "limits"}); return 0
    if cmd == "find":
        lines, extra = cmd_find(ctx, a[1:]); emit_cap(lines, dict(extra, command="find")); return 0
    if cmd == "tree":
        lines, extra = cmd_tree(ctx, a[1] if len(a) > 1 else None, flags["--more"]); emit_cap(lines, dict(extra, command="tree")); return 0
    ref = cmd
    size = None
    if size_arg is not None:
        size = to_size(size_arg)
        if not size:
            emit([f"Unknown size class '{size_arg}'. Use one of: " + "; ".join(SIZES) + "."], flags, {"error": "size"}); return 1
    elif parts_arg is not None:
        try:
            size = parts_to_size(int(str(parts_arg).replace(",", "")))
        except ValueError:
            emit([f"--parts wants a whole number of parts, got '{parts_arg}'."], flags, {"error": "parts"}); return 1
    if not ctx.known(ref):
        emit([FIRST, f"Unknown branch '{ref}'. Try: acard.py find WORDS   (or acard.py tree)."], flags, {"error": "unknown ref"}); return 1
    card = ctx.card(ref)
    pc = ctx.parent_card(ref)
    if card and not (ref == "ALL"):
        A = leaf_answer(ctx, ref, card, size, kind, flags["--full"])
    elif pc:
        A = parent_answer(ctx, ref, pc, size, flags["--full"])
    else:
        A = nocard_answer(ctx, ref)
    lines = A.lines(cap)
    emit(lines, flags, {"ref": ref, "size": size, "kind": kind, "sections": A.as_dict(cap)})
    return 0

def emit(lines, flags, extra):
    if flags.get("--json"):
        d = dict(extra); d["lines"] = lines
        print(json.dumps(d, ensure_ascii=False, indent=1))
    else:
        print("\n".join(lines))

if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except BrokenPipeError:
        sys.exit(0)
