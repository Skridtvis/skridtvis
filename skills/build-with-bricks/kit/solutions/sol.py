#!/usr/bin/env python3
"""Small things that a few parts already make (a tap, an owl's eye, an exhaust pipe): find them, look at them, set them into your model. START.md says more.

    ~/.build-with-bricks/python kit/solutions/sol.py see "tap on a sink"    ONE sheet with the best six drawn at one scale, with number and size; -n 9: more; -o FILE.png: where to
    ~/.build-with-bricks/python kit/solutions/sol.py see 642 379 320        the same for these cards
    python3 kit/solutions/sol.py find "tap on a sink"      [--use U06] [--trick T04] [--part 4599] [-n 5]     the best few in words, with their size, and which of your words they met
    python3 kit/solutions/sol.py find 4599                 the solutions that use this part
    python3 kit/solutions/sol.py show 642                  one card: the trick, the steps, the size, the parts, what held it, the doubt, the source
    python3 kit/solutions/sol.py ldr 642 [FILE.ldr]        its parts as LDraw text, on the screen or into a new file  [--zero 3]  part 3 of the text at 0, 0, 0
    python3 kit/solutions/sol.py kinds                     the words --use and --trick take

In a build script:  import sys; sys.path.insert(0, "<...>/kit/solutions"); import sol
                    names = sol.place(r, 642, at=(4, 2, 3), facing="front")      r: your Slice or Robot; help(sol.place) says the rest
find, show, ldr and kinds run in any Python from 3.9 on, no install, no network. see and place need the kit's own Python."""
import contextlib, functools, io, json, math, os, re, sys, tempfile, unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "techniques"))
from tech import _stem  # noqa: E402  the same endings are taken off words here and there
sys.path.pop(0)


@functools.lru_cache(None)
def _data(name):
    return json.loads((HERE / "data" / f"{name}.json").read_text(encoding="utf-8"))


# ------------------------------------------------------------------------------------------------ search
STOP = set("""a an and any are as at be been being but by can could do does for from get give goes had has have how i if in into is it its just kind like look looking looks make makes made
 making me my need needs of off on one onto or our out over part parts piece pieces lego brick bricks put come comes coming run runs running set so some something sort stuff than that the their them there these they thing
 things this those to too use used using very want wants was we what when where which while who will with without you your build building model models solution""".split())
PLACE = set("on in at of for from with without under over behind beside near into onto by inside above below against along around round before after that which where when through made to".split())
LIGHT = set("""small big large little tiny long short tall old new real simple nice good micro mini side top bottom front back open round flat thin thick high low two three four five six single double
 half full middle end pair row up down left right plate tile slope black white red blue green yellow brown gray grey hold holds turn turned held stand standing work works""".split())
IRREG = dict(bent="bend", hung="hang", knives="knife", shelves="shelf", mice="mouse", geese="goose", wolves="wolf", spun="spin", leaves="leaf", wooden="wood", people="person", men="man", grey="gray",
             colour="color", tyre="tire", tyres="tire", aeroplane="airplane", lying="lie", tied="tie", swung="swing", curly="curl", spotted="spot", striped="stripe", icy="ice", rainy="rain")
NAME, DONOR, STEAL, TRICK, PLAIN = 6.0, 1.8, 3.6, 1.6, .7     # what a word is worth by where it stands: the thing, what it is made from, "steal it for", the trick, steps and part names
GOOD, WEAK = .42, .24                                         # share of the question that a card meets: from GOOD on a match, from WEAK on a weak one
LATER, INSIDE, THING, UNKNOWN = .55, .5, 1.25, .3                                      # words behind "on", "for", "of" say where, not what; a word inside a longer one ("lamp" in "headlamp"); the thing itself


def _plain(text):
    """Small letters without accents: a cafe is found however it is written."""
    return "".join(ch for ch in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(ch)).replace("\u2019", "'").replace("'s", "")


def _word(w):
    return IRREG.get(w) or _stem(w)


def _words(text):
    return [_word(w) for w in re.findall(r"[a-z0-9]+", _plain(text)) if w not in STOP and (len(w) > 1 or w.isdigit())]


def _asked(text):
    """{word: worth}, the words that name the thing. "flower pot for a balcony": the last word before the first small one is the thing (pot), the
    one before it says which (flower), what stands behind says where and counts less. Sizes and colours count little."""
    out, main, last, late = {}, set(), None, False
    for w in [*re.findall(r"[a-z0-9]+", _plain(text)), "of"]:
        if (w in PLACE and out or w == "and") and not late:
            if last: main.add(last)
            late = w in PLACE
        if w in STOP or w in PLACE and (w != "round" or late) or (len(w) < 2 and not w.isdigit()): continue
        s = _word(w); light = w in LIGHT or s in LIGHT; out[s] = max(out.get(s, 0), (LATER if late else 1) * (.3 if light else 1))
        if not late and not light: last = s
    return {w: v * (THING if w in main else 1) for w, v in out.items()}, main


@functools.lru_cache(None)
def _index():
    """{number: {word: worth}}, {word: in how many cards}, {word: words that mean about the same}, {number: {word: (worth, the line of "could also be")}}"""
    docs, df, ideas = {}, {}, {}; kinds = _data("cards")["uses"]
    for ref, c in _data("cards")["cards"].items():
        d, idea = {}, {}

        def add(text, worth):
            for w in _words(text): d[w] = max(d.get(w, 0), worth)
        thing, _, rest = re.sub(r"[,:]", " from ", c["name"]).partition(" from ")
        first, *more = re.split(r"\b(?:on|in|at|of|with|under|behind|beside|over|between|round|held|for)\b", thing, maxsplit=1)
        what = (first.strip() or thing).split()
        add(what[-1] if what else "", NAME); add(" ".join(what[:-1]), NAME * .65); add(" ".join(more), NAME * .7); add(rest, DONOR)
        for s in c["steal"]:
            a, *b = re.split(r"\b(?:on|in|at|of|with|under|behind|beside|over|between|for|from|to)\b", s, maxsplit=1)
            for text, worth in ((a, STEAL), (" ".join(b), STEAL * .6)):
                for w in _words(text):
                    if worth > idea.get(w, (0, ""))[0]: idea[w] = (worth, s)
        add(c["trick"], TRICK); add(kinds[c["use"]], TRICK); add(" ".join(c["how"]), PLAIN); add(" ".join(p[2] for p in c["parts"]), PLAIN)
        docs[ref], ideas[ref] = d, idea
        for w in {*d, *idea}: df[w] = df.get(w, 0) + 1
    near = {}
    for group in _data("words"):
        for a in (g := [_word(w) for w in group.split()]): near.setdefault(a, set()).update(x for x in g if x != a)
    return docs, df, near, ideas


def _ids(card):
    return {str(p[1]).lower() for p in card["parts"]} | set(re.findall(r"(\S+)\.dat$", _data("ldr")[card["ref"]].lower(), re.M))


def _same_part(asked, ids):
    """3023 finds 3023b; 3023b finds only itself."""
    return any(i == asked or re.fullmatch(re.escape(asked) + r"[a-z]", i) for i in ids)


def _pick(kind, word):
    """U06 or "taps" -> the key of the kind."""
    table = _data("cards")[kind]; up = word.upper()
    if up in table: return up
    hits = [k for k, v in table.items() if _word(word.lower()) in _words(v)]
    if len(hits) == 1: return hits[0]
    raise ValueError(f"{'no kind' if not hits else 'more than one kind'} for {word!r}" + (f": {', '.join(hits)}" if hits else "") + ". python3 kit/solutions/sol.py kinds lists them")


BIT = "a part of the word"
ORDER = lambda h: (0 if not h[4] else 1 if h[4] == BIT else 2, -h[0], int(h[2][3:]))  # noqa: E731  what a card is goes before what it could become


def rank(query="", use=None, trick=None, part=None):
    """[(score, share of the question that was met, number, {word: met by}, what it only could become)], best first; the words known here; the words asked for.
    The fifth is "" for a thing the card is, the line of "could also be" where the thing asked for stands nowhere else, or BIT where only a bit of the word was met: those come after all others."""
    if len(either := [q for q in re.split(r"\bor\b|[,;/]", query) if _asked(q)[0]]) > 1:          # "butterfly or bee": each asked alone, the better answer counts
        all_ = [rank(q, use, trick, part) for q in either]; best = {}
        for h in (h for hits, _, _ in all_ for h in hits):
            if h[2] not in best or h[0] > best[h[2]][0]: best[h[2]] = h
        return sorted(best.values(), key=ORDER), set().union(*(k for _, k, _ in all_)), {w: v for _, _, a in all_ for w, v in a.items()}
    docs, df, near, ideas = _index(); cards = _data("cards")["cards"]; n = len(docs); (asked, main), hits = _asked(query), []
    ways = {}
    for w in asked:
        ways[w] = {w: 1.0}
        for v in near.get(w, ()): ways[w][v] = .75
        if len(w) > 3:
            for v in df:
                if v not in ways[w] and len(v) > len(w) + 1 and (v.startswith(w) or v.endswith(w)): ways[w][v] = INSIDE
                elif v not in ways[w] and len(v) > 3 and len(w) > len(v) + 1 and (w.startswith(v) or w.endswith(v)): ways[w][v] = INSIDE
    known = {w for w in asked if any(v in df for v in ways[w])}
    # how rare a word is, by the cards that have it in a place that counts
    worth = {w: a * math.log(1 + n / (1 + max((df.get(v, 0) * c for v, c in ways[w].items()), default=0))) for w, a in asked.items()}
    worth = {w: v * (1 if w in known else UNKNOWN) for w, v in worth.items()}; main &= known; whole = max(1e-9, sum(worth.values()))
    for ref, d in docs.items():
        c = cards[ref]
        if use and c["use"] != use or trick and trick not in c["tricks"] or part and not _same_part(part.lower(), _ids(c)): continue
        s = 0.0; met, only = {}, {}; g = ideas[ref]
        for w in asked:
            best = max(((d[v] * k, v) for v, k in ways[w].items() if v in d), default=(0, "")); idea = max(((g[v][0] * k, v) for v, k in ways[w].items() if v in g), default=(0, ""))
            if idea[0] > best[0] and best[0] < TRICK * .7: only[w] = g[idea[1]][1]
            if idea[0] > best[0]: best = idea
            if best[0] and len(best[1]) < len(w) and best[1] not in near.get(w, ()) and w not in only: only[w] = BIT          # "fire" is no fireplace
            if best[0]: s += worth[w] * best[0]; met[w] = best[1]
        s *= .6 + .4 * sum(worth[w] for w in met) / whole                    # two words met say more than one met well
        share = s / (whole * STEAL)
        if main and not main & set(met): s *= .6; share *= .6
        if not asked: s = share = c["rank"]
        lead = [w for w in met if w in main] or sorted(met, key=lambda w: -worth[w])[:1]      # the words that say what it is
        if s: hits.append((s * (1 + .04 * c["rank"]) * (.9 if c["state"] == "caution" else 1), share, ref, met, only[lead[0]] if lead and all(w in only for w in lead) and not any(asked[w] >= 1 and w not in only and d.get(met[w], 0) >= NAME * .65 for w in met) else ""))
    return sorted(hits, key=ORDER), known, asked


def _ready(query):
    """The one LDraw part that is the thing asked for by itself (a saucepan, a cat, an apple), or None: [number, name, its words]."""
    near = _index()[2]; best = None
    for q in re.split(r"\bor\b|[,;/]", query):
        asked, main = _asked(q); first = {w for w, v in asked.items() if v >= 1}; known = {w for _, _, t, _ in _data("single-parts") for w in _words(t)}
        if not first: continue
        if not main & known and not any(v in known for m in main for v in near.get(m, ())): main = first
        for p in _data("single-parts"):
            t = set(_words(p[2])); hit = {w for w in first if w in t}; also = {w for w in first - hit if near.get(w, set()) & t}
            if not (main & first) <= hit | also and not (main == first and hit): continue
            more = len(t) - len(hit) - len(also)
            if also and first - hit - also: continue                                          # "traffic light" is no lantern
            if more > 1 or more and len(first) > len(hit) or first - hit - also and len(t) > 1 and main != first: continue
            key = (len(first - hit - also), len(also), more, not p[3], len(p[1]))              # of two as good the one the kit can join
            if best is None or key < best[0]: best = (key, p)
    return best and best[1]


def size(c):
    """Width, depth and height in studs, its best side in front, the number of parts, and whether it leaves the stud grid."""
    n = len(_rows(c)); return "{} x {} x {} studs, {} part{}".format(*(f"{v:g}" for v in c["size"]), n, "" if n == 1 else "s") + ("" if c.get("base") else ", off the grid")


def needs(c):
    """What the card has to hold on to: what it was joined to in the model it was cut from."""
    return c["needs"] if c["needs"] == "stands by itself" else f"needs: {c['needs']}"


def _rows(c):
    return [r for r in _data("ldr")[c["ref"]].splitlines() if r.startswith("1 ")]


def _first(text, most=150):
    s = re.split(r"(?<=[.!?]) ", text)[0]
    return s if len(s) <= most else s[:most].rsplit(" ", 1)[0].rstrip(",;:") + " ..."


def _found(query, n, use, trick, part):
    """What find and see have in common: (lines before, [(mark, hit)], lines after, no good match?)."""
    q = query.strip(); use, trick = use and _pick("uses", use), trick and _pick("tricks", trick); before, after = [], []
    ids = {i for c in _data("cards")["cards"].values() for i in _ids(c)}
    if not part and re.fullmatch(r"\d{3,6}[a-z]?\w*", q.lower()): q, part = "", q
    if part and not _same_part(part.lower(), ids): return [f"{part}: a part number that no solution here uses. The techniques may: python3 kit/techniques/tech.py show {part}"], [], [], True
    if not (_asked(q)[0] or use or trick or part):
        return ["Search in English, please: the cards are in English."] if re.search(r"[^\W\d_]", re.sub(r"[a-z]", "", _plain(q))) else ['Say what the thing is: python3 kit/solutions/sol.py find "tap on a sink". python3 kit/solutions/sol.py kinds lists the kinds of use and of trick.'], [], [], True
    hits, known, asked = rank(q, use, trick, part); raw = {_word(w): w for w in reversed(re.findall(r"[a-z0-9]+", _plain(q)))}                     # the words as they were typed
    first = {w for w, v in asked.items() if v >= 1}
    if (one := q and _ready(q)) and first - set(_words(one[2])) and any(first <= set(h[3]) and not h[4] for h in hits): one = None          # a card meets more of the words than the part
    if one: before.append(f"ONE PART may do it: {one[0]} {one[1]}. See its size: ~/.build-with-bricks/python kit/tools/part.py {one[0]}" + ("" if one[3] else ". The kit knows no joint for it"))
    if new := [raw.get(w, w) for w in asked if w not in known]: before.append("Words not known here: " + ", ".join(new) + ". Try another word for the same thing, or what it looks like.")
    top = max((h[0] for h in hits), default=0); fits = [h for h in hits if h[1] >= GOOD and h[0] >= .3 * top]; good = [h for h in fits if not h[4]]
    if good and one and first <= set(_words(one[2])) and not any(first <= set(h[3]) for h in good): fits = [h for h in fits if h[4]] ; hits = [h for h in hits if not h[4]]; good = []         # a wine glass is that part, not every card with a glass
    if good:
        if len(first & known) > 1 and not any(first & known <= set(h[3]) for h in fits[:n]): before.append(f"None of these meets all of {', '.join(raw.get(w, w) for w in asked if w in first & known)}: look twice.")
        got = [(f"{i}.", h) for i, h in enumerate(fits[:n], 1)]
        if (rest := len(fits) - n) > 0: after.append(f"{rest} more; -n {min(n + rest, 40)} shows {'them' if n + rest <= 40 else 'some of them'}.")
        return before, got, after, False
    few = fits[:min(3, n)] or [h for h in hits if h[1] >= WEAK][:min(3, n)]
    if not few: return [*before, "NO GOOD MATCH, and nothing near. Say what it looks like instead of what it is (\"small dish on a stalk\"), or try python3 kit/solutions/sol.py kinds."], [], [], True
    before.append("NO GOOD MATCH. " + ("Nothing here is made as this; these could become it:" if few and all(h[4] not in ("", BIT) for h in few) else "These met only part of your words:"))
    return before, [("-", h) for h in few], after, True


def _line(mark, h, query):
    c = _data("cards")["cards"][h[2]]; raw = {_word(w): w for w in reversed(re.findall(r"[a-z0-9]+", _plain(query)))}
    met = ", ".join(raw.get(w, w) + ("" if v == w else f" as {v}") for w, v in h[3].items()); weak = {"caution": " [weak or disputed]", "seen": " [not every hold proven]"}.get(c["state"], "")
    return f"{mark} {h[2]} {c['name']} ({size(c)}; {needs(c)}): {_first(c['trick'])}{weak}" + (" [doubt]" if c["doubt"] else "") + (f" [only our own idea: could also be {h[4]}]" if h[4] not in ("", BIT) else "") + (f" <- {met}" if met else "")


def find(query="", n=5, use=None, trick=None, part=None):
    """Printable lines, best first; each says its size and which words it met. That nothing fits is said first."""
    before, got, after, _ = _found(query, n, use, trick, part); out = before + [_line(m, h, query) for m, h in got] + after
    if got: out += [f"One card in words: python3 kit/solutions/sol.py show {got[0][1][2][3:].lstrip('0')}", "Do not judge them by these words. See them drawn, on one sheet: ~/.build-with-bricks/python kit/solutions/sol.py see " + " ".join(h[2][3:].lstrip("0") for _, h in got[:24])]
    return out


# ------------------------------------------------------------------------------------------------ one card
def _card(number):
    m = re.fullmatch(r"(?:ib[- ]?)?0*(\d+)", str(number).strip().lower()); cards = _data("cards")["cards"]; ref = f"IB-{int(m[1]):03d}" if m else None
    if ref not in cards: raise ValueError(f"no solution {number!r}. A number as find gives it: 642 or IB-642" + (". Some numbers were never given out, or taken back" if ref else ""))
    return cards[ref]


def state(c):
    """The sentence on what was checked. Where a builder confirmed the hold, his sentence stands in the place of "try it first"."""
    s = _data("cards")["states"][c["state"]]
    if "confirmed" in c: s = s.replace(" Try it in real parts first.", "") + " " + c["confirmed"]
    return s


def checked(c):
    """[] or the line on what the kit's own, stricter check found on this very card; and the parts nobody can draw."""
    gone = [_rows(c)[k - 1].split(None, 14)[14][:-4] for k in c.get("gone", ())]
    return ([f"check: {c['check']}"] if "check" in c else []) + [f"not drawn: {g} is not in the LDraw library" for g in gone]


def held(c):
    """What joined the card to the rest of the model it was cut from, the lowest first: one line, in studs and plates from the corner that place() sets; "" where the source does not say."""
    if not c.get("hold"): return ""
    by = {}
    for k, how, *at in sorted(c["hold"], key=lambda v: abs(v[4])): by.setdefault((k, how), []).append("({:g}, {:g}, {:g})".format(*at))
    said = [f"part {k} by its {how}{'s' if len(v) > 1 else ''}, round {', '.join(v[:3])}{' and more' if len(v) > 3 else ''}" for (k, how), v in by.items()]
    return "; ".join(said[:4]) + (f"; and {len(said) - 4} more" if len(said) > 4 else "")


def stands(c):
    if not c.get("base"): return "no part of it is square to the grid: place() sets it as it is, `at` is the smallest corner of the whole"
    a = c["span"]
    return f"`at` is the corner of part {c['base'][0]}" + (", which lies on its side" if c["base"][1] == "lies" else "") + "; counted from there the whole takes up x {:g} to {:g}, y {:g} to {:g}, h {:g} to {:g}".format(a[0], a[3], a[1], a[4], a[2], a[5]) + " (best side in front, h in plates)"


def source(c):
    """The lines every card and every text ends with."""
    s = c["source"]
    credit = ["credit: Skridtvis, David Kokai, https://github.com/Skridtvis/skridtvis"] if s["author"].startswith("Our own") else []
    return [f"source: {s['title']}", f"author: {s['author']}", f"licence: {s['licence']}, {_data('cards')['licences'][s['licence']]}", f"link: {s['link']}", *credit,
            "changed: cut out of the whole model" + (f". {c['changed']}" if "changed" in c else ", nothing else"), *c.get("notice", ())]


def show(number):
    c = _card(number); D = _data("cards"); L = [f"{c['ref']} {c['name']}", f"for: {D['uses'][c['use']]}   by: {'; '.join(D['tricks'][t] for t in c['tricks'])}", "", c["trick"]]
    L += [f"  {i}. {h}" for i, h in enumerate(c["how"], 1)]
    if c["steal"]: L.append("could also be (our own ideas, nobody has built them): " + "; ".join(c["steal"]))
    L += [f"size: {size(c)} (wide x deep x high, its best side in front)", needs(c) + (" (the source does not say)" if c["needs"] == "not known" else ""), "parts, with their numbers in the text:"] + [f"  {n} x {i} {t}, {col}" + (f" (no. {', '.join(map(str, k))})" if k and len(k) < 13 else "") for (n, i, t, col), k in zip(c["parts"], c["rows"])]
    L += [f"to place it: {stands(c)}"] + ([f"joined to the rest of its model: {h}"] if (h := held(c)) else [])
    L += [f"doubt: {c['doubt'] or 'none written down'}", f"state: {state(c)}", *checked(c)]
    if "pictured" in " ".join(c["how"]): L.append('"as pictured": see draws it')
    if c.get("technique"): L.append("the joint behind it: " + ", ".join(f"python3 kit/techniques/tech.py show {t}" for t in c["technique"]))
    if c["designs"] > 1: L.append(f"seen in {c['designs']} different designs; the parts are cut from this one:")
    return "\n".join(L + source(c))


def ldr(number, zero=None):
    """LDraw text: the parts as they stand in the source, then doubt, state and source as comments. zero = n puts the n-th part's own zero at 0, 0, 0."""
    c = _card(number); all_ = _data("ldr")[c["ref"]].splitlines(); rows = [r for r in all_ if r.startswith("1 ")]; head = [r for r in all_ if not r.startswith("1 ")]
    if not any(h.startswith("0 Author: ") for h in head): head.insert(0, f"0 Author: {c['source']['author']}")
    if zero is not None:
        if not 1 <= zero <= len(rows): raise ValueError(f"--zero {zero}: this one has parts 1 to {len(rows)}, in the order of its lines")
        o = [float(v) for v in rows[zero - 1].split()[2:5]]
        rows = [" ".join([*(f := r.split(None, 14))[:2], *(f"{float(a) - b + 0:.6f}".rstrip("0").rstrip(".") for a, b in zip(f[2:5], o)), *f[5:]]).replace(" -0 ", " 0 ") for r in rows]
    end = [f"doubt: {c['doubt'] or 'none written down'}", f"state: {state(c)}", *checked(c), *source(c)]
    return "\n".join([f"0 {c['name']}", f"0 Name: {c['ref']}.ldr", *head, *rows, *(f"0 // {x}" for x in end)]) + "\n"


def kinds():
    D = _data("cards"); count = lambda key, k: sum(k == c["use"] if key == "uses" else k in c["tricks"] for c in D["cards"].values())  # noqa: E731
    return [x for key, opt in (("uses", "--use"), ("tricks", "--trick")) for x in (f"{opt}, with how many cards each has:", *(f"  {k} {v} ({count(key, k)})" for k, v in D[key].items()))]


# ------------------------------------------------------------------------------------------------ see and place: these two need the kit's own Python
KIT = HERE.parent
GROUND = "#cfdcea"                                    # the ground of the kit's pictures


def _need(what, *modules):
    """The modules, or one sentence on which Python has them."""
    for p in (str(KIT), str(KIT / "render"), str(KIT / "techniques")):
        if p not in sys.path: sys.path.insert(0, p)
    try: return [__import__(m) for m in modules]
    except (ImportError, SyntaxError) as e:
        raise RuntimeError(f"this Python cannot {what} ({e}). Take the kit's own: ~/.build-with-bricks/python kit/solutions/sol.py see ... Not there? kit/INSTALL.md makes it. find, show and ldr run in any Python") from None
    except SystemExit as e: raise RuntimeError(str(e).replace("render.py: ", "")) from None                  # no parts library, no compiler: the renderer says it


def see(*asked, n=6, use=None, trick=None, part=None, out=None):
    """Draws ONE sheet of the best hits for some words, or of the cards named by number: all at one scale, each from the side that shows it best, with number, name and size.
    Returns printable lines, the path of the sheet among them."""
    cards = _data("cards")["cards"]; words = " ".join(map(str, asked)).strip(); given = [re.fullmatch(r"(?:ib-?)?0*(\d{1,4})", w.lower()) for w in re.split(r"[\s,]+", words) if w]
    if given and all(given) and (len(given) > 1 or f"IB-{int(given[0][1]):03d}" in cards) and not (use or trick or part):
        refs = list(dict.fromkeys(_card(m[1])["ref"] for m in given)); lines = [f"{r} {cards[r]['name']} ({size(cards[r])}; {needs(cards[r])})" + (" [doubt]" if cards[r]["doubt"] else "") for r in refs]; none = False; name = "-".join(r[3:].lstrip("0") for r in refs[:8])
    else:
        before, got, after, none = _found(words, n, use, trick, part); refs = [h[2] for _, h in got]; lines = before + [_line(m, h, words) for m, h in got] + after
        name = re.sub(r"[^a-z0-9]+", "-", _plain(" ".join(filter(None, (words, use, trick, part))))).strip("-")[:50]
    if not refs: return lines
    if len(refs) > 24: raise ValueError(f"{len(refs)} cards are too many for one sheet; 24 at most")
    render, _ = _need("draw", "render", "PIL"); from PIL import Image, ImageDraw, ImageFont
    if out: to = Path(out).expanduser()
    else:
        here = Path.cwd(); inside = KIT.parent in (here, *here.parents) or not os.access(here, os.W_OK)
        to = (Path(tempfile.gettempdir()) if inside else here) / f"solutions-{name}.png"
    if to.suffix.lower() != ".png": raise ValueError(f"{to}: the sheet needs a name that ends in .png")
    try: to.parent.mkdir(parents=True, exist_ok=True)
    except OSError as e: raise ValueError(f"{to.parent} cannot be made ({e.strerror or e}). Give another place with -o") from None
    fields = {}
    with tempfile.TemporaryDirectory() as d:
        def draw(ref, pps, ss):
            f = Path(d) / f"{ref}.ldr"
            if not f.exists(): f.write_text("\n".join(_rows(cards[ref])) + "\n", encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()) as said: got = render.render(str(f), str(Path(d) / f"{ref}.png"), pps, ss, *cards[ref]["view"][:2])
            if not got: raise ValueError(said.getvalue().strip().splitlines()[-1] if said.getvalue().strip() else "the renderer gave no picture")
            return got["w"], got["h"]
        for ref in refs:                                    # once small, to know how large each will be
            try:
                if len(cards[ref].get("gone", ())) == len(_rows(cards[ref])): raise ValueError("none of its parts is in the LDraw library")
                w, h = draw(ref, 10, 1); fields[ref] = (w / 10, h / 10)
            except (ValueError, OSError) as e: fields[ref] = str(e)[:160]
        W, small, bar = 1500, 250, 92

        def rows(pps):
            out_, x = [[]], 0
            for ref in refs:
                w, h = (small, 120) if isinstance(fields[ref], str) else (int(fields[ref][0] * pps) + 2, int(fields[ref][1] * pps) + 2); cell = max(w, small) + 12
                if x and x + cell > W: out_.append([]); x = 0
                out_[-1].append((ref, x, cell, h)); x += cell
            return out_, sum(max(h for *_, h in row) + bar for row in out_), max(sum(c for _, _, c, _ in row) for row in out_)
        pps = 60
        while pps > 4 and (rows(pps)[1] > 1300 or rows(pps)[2] > W): pps -= 1 if pps < 24 else 2
        grid, high, wide = rows(pps); sheet = Image.new("RGB", (max(wide, 700), high + 44), "white"); pen = ImageDraw.Draw(sheet); y = 0; font = ImageFont.load_default
        for row in grid:
            tall = max(h for *_, h in row)
            for ref, x, cell, h in row:
                pen.rectangle([x + 3, y + 3, x + cell - 4, y + tall], fill=GROUND); c = cards[ref]; note = ""
                if not isinstance(fields[ref], str):
                    try:
                        draw(ref, pps, 2)
                        with Image.open(Path(d) / f"{ref}.png") as im: sheet.paste(im.convert("RGB").crop((1, 1, im.width - 1, im.height - 1)), (x + (cell - im.width) // 2 + 1, y + 1 + max(2, tall - im.height)))
                        if c.get("gone"): note = f"; {len(c['gone'])} part{'s' if len(c['gone']) > 1 else ''} not drawn"
                    except (ValueError, OSError) as e: fields[ref] = str(e)[:160]
                if isinstance(fields[ref], str):
                    for i in range(0, len(fields[ref]), 36): pen.text((x + 12, y + 14 + i // 36 * 17), fields[ref][i:i + 36], fill="black", font=font(13))
                text, k = c["name"], 16
                while k > 9 and pen.textlength(text, font=font(k)) > cell - 14: k -= 1
                pen.text((x + 7, y + tall + 4), ref[3:].lstrip("0"), fill="black", font=font(22)); pen.text((x + 7, y + tall + 31), text, fill="black", font=font(k)); pen.text((x + 7, y + tall + 51), size(c) + note, fill="#444444", font=font(13))
                text, k = needs(c), 13
                while k > 9 and pen.textlength(text, font=font(k)) > cell - 14: k -= 1
                pen.text((x + 7, y + tall + 68), text, fill="#444444", font=font(k))
            y += tall + bar
        k = next(v for v in (1, 2, 4, 8, 16) if v * pps >= 60); pen.line([10, y + 26, 10 + k * pps, y + 26], fill="black", width=3)
        for v in range(k + 1): pen.line([10 + v * pps, y + 18, 10 + v * pps, y + 30], fill="black", width=2)
        pen.text((22 + k * pps, y + 15), f"{k} stud{'s' if k > 1 else ''}, all at one scale" + (". NO GOOD MATCH for these words, only near ones" if none else ""), fill="black", font=font(15))
        try: sheet.save(to)
        except OSError as e: raise ValueError(f"{to} cannot be written ({e.strerror or e}). Give another place with -o") from None
    bad = [f"{r}: {v}" for r, v in fields.items() if isinstance(v, str)]
    return lines + [f"SHEET: {to} ({len(refs) - len(bad)} drawn)"] + [f"NOT DRAWN {b}" for b in bad] + [f"Set one in: sol.place(r, {refs[0][3:].lstrip('0')}, at=(x, y, h), facing=\"front\"); what it is made of: python3 kit/solutions/sol.py show {refs[0][3:].lstrip('0')}"]


FACING = ("front", "right", "back", "left")


def place(r, number, at=(0, 0, 0), facing="front", *, col=None, skip=(), name=None, quiet=False):
    """Sets a solution into model r (Slice or Robot). Returns the names of its parts; all of them or, with a ValueError, none.
    at      (x, y, h) in studs, studs and plates: smallest x and y of the part the card stands by, after turning, and its underside, as in put(); show names that part
    facing  where the card's best side (the one the sheet shows) looks: "front" "right" "back" "left"
    col     one colour for all, or {part number of the card, part id or a colour of the card: the new colour}, e.g. {"white": "tan", 3: "red"}
    skip    [part number of the card or part id, ...] left out
    Refused when a part of it hits a part of yours. What the kit cannot read is named. The card's own state and doubt are in show."""
    c = _card(number); sk, tech, kit_read, robot = _need("place", "slicekit", "tech", "kit_read", "robot"); rows = _rows(c); ref = c["ref"]; np = sk.np; bl = sk.bl
    if facing not in FACING: raise ValueError(f"facing={facing!r}: use one of " + ", ".join(f'"{f}"' for f in FACING))
    try: at = tuple(float(v) for v in at); assert len(at) == 3 and all(map(math.isfinite, at))
    except (TypeError, ValueError, AssertionError): raise ValueError(f"at={at!r}: give (x, y, h)") from None
    ids = [q.split(None, 14)[14][:-4].lower() for q in rows]; lost = {int(k): v for k, v in c.get("unread", {}).items()}; have = "; ".join(f"{k} = {i}" for k, i in enumerate(ids[:30], 1)) + ("; and so on to " + str(len(ids)) if len(ids) > 30 else "")
    known = lambda k: isinstance(k, int) and not isinstance(k, bool) and 1 <= k <= len(ids) or isinstance(k, str) and k.lower() in ids  # noqa: E731
    if isinstance(skip, (str, int)): skip = [skip]
    if odd := [k for k in skip if not known(k)]: raise ValueError(f"{ref}: skip names {', '.join(map(repr, odd))}, which it does not have. It has {have}")
    out = {k for k in range(1, len(ids) + 1) if k in skip or ids[k - 1] in {s.lower() for s in skip if isinstance(s, str)}}
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "card.ldr"; f.write_text("\n".join(q for k, q in enumerate(rows, 1) if k not in lost) + "\n", encoding="utf-8"); m, more = kit_read.read(str(f)); parts = list(m.flattened_placements)
    if more or len(parts) != len(ids) - len(lost): raise ValueError(f"{ref}: {kit_read.said(more, 'the card') or 'not every part was read'}. Nothing placed")
    parts = dict(zip((k for k in range(1, len(ids) + 1) if k not in lost), parts)); wish = {}
    if isinstance(col, dict):
        tones = {p.content.color.ldraw_id for p in parts.values()}
        for k, v in col.items():
            if known(k): wish[k.lower() if isinstance(k, str) else k] = v; continue
            try: t = robot.color(k, hint=False).ldraw_id if isinstance(k, str) else None
            except Exception: t = None
            if t not in tones: raise ValueError(f"{ref}: col names {k!r}, which is no part and no colour of it. Parts: {have}. Colours: {', '.join(sorted({p[3] for p in c['parts']}))}")
            wish["colour", t] = v
    # the way asked: quarter turns, counterclockwise from above; the box of the part it stands by is kept with its best side in front
    S = [[1, 0], [0, 1]]
    for _ in range((c["view"][2] // 90 + FACING.index(facing)) % 4): S = [[-S[1][0], -S[1][1]], [S[0][0], S[0][1]]]
    F = [[1, 0], [0, 1]]
    for _ in range(FACING.index(facing)): F = [[-F[1][0], -F[1][1]], [F[0][0], F[0][1]]]
    b = c["box"]; ends = [[F[i][0] * x + F[i][1] * y for x in (b[0], b[3]) for y in (b[1], b[4])] for i in (0, 1)]; move = [at[0] - min(ends[0]), at[1] - min(ends[1]), at[2] * .4 - b[2]]
    before = set(r.m.names); n0 = r._ncoll(); names = []; stem = name or ref; k = 1
    while any(q.startswith(stem + ".") for q in before): k += 1; stem = f"{name or ref}~{k}"
    try:
        for k, p in parts.items():
            if k in out: continue
            R = [[float(v) for v in q] for q in p.pose.rotation.entries]; o = sk._pos(p.pose.translation); new = wish.get(k, wish.get(ids[k - 1], wish.get(("colour", p.content.color.ldraw_id)))) if isinstance(col, dict) else col
            R = [[S[i][0] * R[0][j] + S[i][1] * R[1][j] for j in range(3)] for i in (0, 1)] + [R[2]]; t = [S[0][0] * o[0] + S[0][1] * o[1] + move[0], S[1][0] * o[0] + S[1][1] * o[1] + move[1], o[2] + move[2]]
            pose = bl.Pose(rotation=bl.Mat3.from_array(np.array([[round(v, 12) for v in q] for q in R], dtype=float)), translation=bl.Position(t[0], t[1], t[2] / 1.2))
            r.m.add_raw(p.content if new is None else sk.el(p.content.ldraw_id, new), pose, name=f"{stem}.{k}"); names.append(f"{stem}.{k}")
        own = []
        if r._ncoll() > n0:
            hits = [(q, o) for q in names for o in sorted(r._hit_names(q, real=True))]; yours = [(q, o) for q, o in hits if o in before]; own = sorted({tuple(sorted((int(q.rsplit(".", 1)[1]), int(o.rsplit(".", 1)[1])))) for q, o in hits if o not in before})
            if yours:
                say = [f"part {(n := int(q.rsplit('.', 1)[1]))} ({ids[n - 1]}) hits your {o}" + (" by its studs only: that surface must be smooth or empty there" if tech._only_studs(sk, r, q, o) else "") for q, o in yours[:4]]
                raise ValueError(f"{ref} does not fit at {tuple(f'{v:g}' for v in at)}, facing {facing}: ".replace("'", "") + "; ".join(say) + (f"; and {len(yours) - 4} more" if len(yours) > 4 else "") + ". Nothing placed" + f". What it takes up: python3 kit/solutions/sol.py show {ref[3:].lstrip('0')}")
    except Exception:
        for q in names: r.m.remove(q)
        raise
    if quiet: return names
    text = [f"{ref} {c['name']}: {len(names)} parts, facing {facing}."]
    if gone := {k: v for k, v in lost.items() if k not in out}: text.append(f"NOT PLACED, the kit cannot read {'it' if len(gone) == 1 else 'them'}: " + ", ".join(f"part {k} ({ids[k - 1]})" for k in list(gone)[:6]) + (f" and {len(gone) - 6} more" if len(gone) > 6 else "") + ".")
    if not c.get("base"): text.append("It does not sit on the grid: set as it is, its smallest corner at `at`.")
    if own: text.append("In the card's own drawing " + ", ".join(f"parts {a} and {b_}" for a, b_ in own[:4]) + (f" and {len(own) - 4} more pairs" if len(own) > 4 else "") + " overlap.")
    groups = [g for g in r._state()[2] if any(r._belongs(l, r.m.named(q)) for l in g for q in names)]; tied = [g for g in groups if any(r._belongs(l, r.m.named(q)) for l in g for q in before)]
    text.append("First in this model." if not before else "It holds to your model." if len(tied) == len(groups) else "It holds to NOTHING placed so far, fine if that comes later." if not tied else f"It holds to your model, except {len(groups) - len(tied)} loose group{'s' if len(groups) - len(tied) > 1 else ''}: see report().")
    if c.get("hold"):                                                             # turned and moved with it
        spots = {}
        for k, how, x, y, h in sorted(c["hold"], key=lambda v: abs(v[4])):
            X, Y = x + b[0], y + b[1]; spots.setdefault((k, how), []).append("({:g}, {:g}, {:g})".format(*(round(v, 2) + 0 for v in (F[0][0] * X + F[0][1] * Y + move[0], F[1][0] * X + F[1][1] * Y + move[1], h + at[2]))))
        text.append("The model it was cut from was joined to it by: " + "; ".join(f"part {k}'s {how} round {', '.join(v[:3])}" for (k, how), v in list(spots.items())[:4]) + (f"; and {len(spots) - 4} more" if len(spots) > 4 else "") + ".")
    if c["doubt"]: text.append(f"Doubt: {c['doubt']}")
    print("  SOLUTION " + " ".join(text)); return names


def main(a):
    for out in (sys.stdout, sys.stderr):
        if hasattr(out, "reconfigure"): out.reconfigure(errors="replace")              # a terminal without a letter shows ? for it
    if not a or "-h" in a or "--help" in a: print(__doc__); return 0
    takes = {"see": ("use", "trick", "part", "n", "o"), "find": ("use", "trick", "part", "n"), "show": (), "ldr": ("zero",), "kinds": ()}; cmd, a = a[0], a[1:]; opt, rest = {}, []
    if cmd not in takes: raise ValueError(f"no command {cmd!r}. There are: {', '.join(takes)}")
    while a:
        w = a.pop(0)
        if not (w.startswith("--") or w in ("-n", "-o")): rest.append(w); continue
        k = w.lstrip("-")
        if k not in takes[cmd]: raise ValueError(f"{cmd} has no option {w}. It takes: {', '.join(('-' if len(x) == 1 else '--') + x for x in takes[cmd]) or 'none'}")
        try: opt[k] = int(a.pop(0)) if k in ("n", "zero") else a.pop(0)
        except (IndexError, ValueError): raise ValueError(f"{w} needs {'a number' if k in ('n', 'zero') else 'a value'}") from None
    if opt.get("n", 1) < 1: raise ValueError("-n needs a number from 1 on")
    if cmd == "find": print("\n".join(find(" ".join(rest), **opt)))
    elif cmd == "see": print("\n".join(see(*rest, **({"out": opt.pop("o")} if "o" in opt else {}), **opt)))
    elif cmd == "kinds": print("\n".join(kinds()))
    elif not rest: raise ValueError(f"{cmd} needs a number, as find gives it")
    elif cmd == "show": print("\n\n".join(show(r) for r in rest))
    elif len(rest) > 2: raise ValueError("ldr takes one number and one file")
    else:
        text = ldr(rest[0], **opt)
        if len(rest) == 1: print(text, end=""); return 0
        to = Path(rest[1]).expanduser()
        if to.is_dir(): raise ValueError(f"{to} is a folder. Give the name of a file in it")
        if not to.parent.is_dir(): raise ValueError(f"there is no folder {to.parent}. Make it first")
        if to.exists() and to.read_text(encoding="utf-8", errors="replace") != text: raise ValueError(f"{to} is there with other content. Take another name")
        try: to.write_text(text, encoding="utf-8")
        except PermissionError: raise ValueError(f"{to.parent} does not let me write. Take a folder of your own") from None
        print(f"{to} written: {len(_rows(_card(rest[0])))} parts. Its last lines name the source: keep them.")
    return 0


if __name__ == "__main__":
    try: sys.exit(main(sys.argv[1:]))
    except (ValueError, OSError, RuntimeError) as err: print(err); sys.exit(1)
