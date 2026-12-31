#!/usr/bin/env python3
"""Find a sideways, upside-down, offset, angled or round building technique and place it with the kit. Read CATALOGUE.md first.

    python3 tech.py show <name> [--at X Y H] [--turn Q] [--up W --front W] [--mirror] [--all]   limits, where it holds, its parts, in your own coordinates
    python3 tech.py show <part number>                   the techniques that use this part
    ~/.build-with-bricks/python tech.py code <name> [the same options]       the helper call, and the same as plain kit calls (needs the kit's install)
    python3 tech.py find "a door that stands open at an angle"   [--part 4070] [--ldu 4] [--intent X] [--scale micro] [--placeable] [-n 5]
    python3 tech.py intents                              the words --intent takes

In a build script:  import sys; sys.path.insert(0, "<...>/techniques"); import tech
                    names = tech.place(r, "bracket-plate-tile-one-stud", at=(4, 2, 3), turn=1)
                    names, call = tech.place_on(r, "bracket-plate-tile-one-stud", stud=(4.5, 2.5, 10), facing="up")   (onto your own stud)
                    rows = tech.parts("bracket-plate-tile-one-stud", at=(4, 2, 3), turn=1)                       (rows for your own put/turn)
find, show and intents need nothing but this folder; show writes the technique's picture into a file and says where; code and place need the kit (slicekit)."""
import base64, contextlib, functools, io, json, math, os, re, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROLE = {"o": "technique", "m": "mount", "s": "sample", "d": "your model"}
FACING = ("front", "right", "back", "left")
DIRS = {"up": (0, 0, 1), "down": (0, 0, -1), "front": (0, -1, 0), "back": (0, 1, 0), "right": (1, 0, 0), "left": (-1, 0, 0)}
WORD = {v: k for k, v in DIRS.items()}


@functools.cache
def _data(name):
    return json.loads((HERE / "data" / f"{name}.json").read_text(encoding="utf-8"))


def picture(slug):
    """The technique's picture as a file to look at, or None. All of them lie in data/pictures.json; the file is written into the kit's cache or the temporary folder."""
    data = _data("pictures").get(slug)
    if data is None: return None
    base = os.environ.get("KIT_CACHE"); to = (Path(base).expanduser() if base else Path(tempfile.gettempdir()) / "build-with-bricks") / "technique-pictures" / f"{slug}.png"; data = base64.b64decode(data)
    if not (to.is_file() and to.read_bytes() == data): to.parent.mkdir(parents=True, exist_ok=True); to.write_bytes(data)
    return to


def _pictured(slug, lines):
    """The card's lines with the place of its picture in the line PICTURE."""
    try: to = picture(slug)
    except OSError as e: to = f"(could not be written: {e.strerror}; set KIT_CACHE to a folder you can write)"
    return [x.replace(f"pictures/{slug}.png", str(to)) if x.startswith("PICTURE: ") else x for x in lines]


def _slug(s):
    s = str(s).strip().lower(); c = _data("cards")
    s = _data("search")["merged"].get(s, s)
    if s in c: return s
    near = [k for k in c if s and s in k][:5] or [h[2] for h in _rank(s.replace("-", " "))[:3]]
    raise ValueError(f"no technique {s!r}" + (f"; near: {', '.join(near)}" if near else "; see CATALOGUE.md"))


# ------------------------------------------------------------------------------------------------ search
STOP = set("""a an and are as at be but by can do does for from has have how i if in into is it its like me my need needs of on one only or other
 our part parts piece pieces put set so some something than that the their them then there these they thing this those to too use used using want wants
 we what when where which while will with without would you your just should must make makes build built building lego get gets keep way model not no
 look looks come comes attach fix many between over under around read another show toward towards way along itself go goes
 land lands landing finish finished tip tips tipped stick sticks sticking running so that""".split())
# words that stand in many needs and say little: they never make a match good by themselves
# words with another sense in running text: they count only where they stand in a line, a name or the builder's own words
NARROW = set("leg end spin nose number gear scale head".split())
COMMON = set("wall top bottom side small big large front back round flat open line plate brick stud tile place stand face edge corner step straight long short high low two three row turn".split())
IRREG = dict(feet="foot", leaves="leaf", halves="half", windows="window", sideway="sideways", sidewards="sideways", curved="curve", curves="curve", curving="curve",
             rounded="round", rounds="round", angled="angle", angles="angle", turned="turn", turning="turn", rotated="rotate", rotating="rotate", wheels="wheel", teeth="tooth", swung="swing", domed="dome", glazed="glass", stairs="stair", staircase="stair", wings="wing", number="letter",
             numbers="letter", digit="letter", numeral="letter", smoothly="smooth", narrower="narrow", barrels="barrel")


def _stem(w):
    if w in IRREG: return IRREG[w]
    if w.isdigit() or any(ch.isdigit() for ch in w): return w
    for end, n in (("ings", 4), ("ing", 4), ("ies", 3), ("ed", 4), ("es", 4), ("s", 3)):
        if w.endswith(end) and len(w) - len(end) >= n and not w.endswith("ss"):
            w = w[:-len(end)] + ("y" if end == "ies" else "")
            if len(w) > 3 and w[-1] == w[-2] and w[-1] in "bdgmnpt": w = w[:-1]
            break
    return w[:-1] if w.endswith("e") and len(w) > 4 else w


def _words(text):
    """Plain words, stemmed; amounts become one token each: 'half a plate' -> ldu4, '30 LDU' -> ldu30, '1.5 studs' -> ldu30."""
    t = re.sub(r"\b(?:the |a )?numbers? of\b", " ", text.lower()).replace("\u00bd", " half ").replace("\u00bc", " quarter ")
    t = re.sub(r"\b(?:(?:so )?(?:that )?(?:the )?studs? (?:do |does )?not (?:show\w*|visible)|no (?:visible )?studs?(?: show\w*)?|without (?:visible )?studs?|hid\w* (?:the )?studs?)\b", " studless ", t)
    out = []

    def amount(v):
        out.append(f"ldu{v:g}"); return " "
    unit = {"stud": 20, "plate": 8, "brick": 24}
    t = re.sub(r"\bone and a half[ -]+studs?", "1.5 stud", t)
    t = re.sub(r"\bhalf[ -]+(?:an? |of an? )?(stud|plate)s?\b", lambda m: amount(unit[m[1]] / 2) + m[1] + " half ", t)
    t = re.sub(r"\bquarter[ -]+(?:an? |of an? )?(stud|plate)s?\b", lambda m: amount(unit[m[1]] / 4) + m[1] + " quarter ", t)
    t = re.sub(r"\b(\d+(?:\.\d+)?) ?ldu\b", lambda m: amount(float(m[1])), t)
    t = re.sub(r"\b(1\.5|2\.5|0\.5) ?studs?\b", lambda m: amount(float(m[1]) * 20) + "stud ", t)
    t = re.sub(r"(\d) ?(?:by|x) ?(?=\d)", r"\1x", t)
    for w in re.findall(r"[a-z0-9.]+", t):
        w = w.strip(".")
        if w and w not in STOP and (len(w) > 1 or w.isdigit()): out.append(_stem(w))
    return out


def _expand(words):
    """{word: [(the same or a related word, its worth)]}"""
    syn = _data("search")["synonyms"]
    return {w: [(w, 1.0)] + [(v, .6) for v in syn.get(w, ()) if v != w] for w in words}


def _rank(query, part=None, ldu=None, intent=None, scale=None, placeable=False):
    """[(score, share of the query's weight that was met, name, {word: met by})], best first."""
    S = _data("search"); docs = S["docs"]; df = S["df"]; n = len(docs); hits = []
    words = list(dict.fromkeys(_words(query or ""))); asked = _expand(words); raw = set(re.findall(r"[a-z0-9]+", (query or "").lower()))
    ids = {w for w in raw if w in S["parts"]} | ({part.lower()} if part else set())
    known = {w for w in words if df.get(w) or any(df.get(v) for v, _ in asked[w])}
    # a word not known here cannot be met: it keeps a match from passing for a good one, it does not hide the rest
    worth = {w: math.log(1 + n / (1 + df.get(w, 0))) * (.35 if w in COMMON else 1) * (1 if w in known else UNKNOWN) for w in words}
    whole = max(1e-9, sum(worth.values())); rare = max((w for w in known if w not in COMMON), key=lambda w: worth[w], default=None)
    for slug, d in docs.items():
        if part and part.lower() not in d["ids"]: continue
        if ldu is not None and f"ldu{ldu:g}" not in d["w"]: continue
        if intent and intent not in d["solves"]: continue
        if scale and scale not in d["scale"]: continue
        if placeable and d["tier"] > 1: continue
        met = {}; s = share = 0.0
        for w, ways in asked.items():
            best = max(((c * min(1, d["w"].get(v, 0) / FULL), v) for v, c in ways if not (v in NARROW and d["w"].get(v, 0) < 2.5)), default=(0, ""))
            if best[0] > 0: s += worth[w] * best[0]; met[w] = best[1]
        share = s / whole
        if rare in met and met[rare] == rare and d["w"].get(rare, 0) >= FULL: share = max(share, RARE)  # the rarest word of the need, met whole
        elif rare and rare not in met and len(words) > 1: share *= MISSED
        if len(known) < len(words) and sum(w not in COMMON for w in met) < 2: share = min(share, GOOD - .01)  # one known word beside an unknown one says little
        for i in ids:
            if i in d["ids"]: s += 6 + 3 / d["ids"][i]; met[i] = i; share = max(share, .8)
        if slug in (query or "").lower(): s += 50; share = 1
        if not words and not ids: s = 1 / (1 + d["tier"]); share = 1
        s *= (1, .95, .85, .8)[min(d["tier"], 3)] * (1.1 - .1 * min(2, d["len"]))
        if s > 0: hits.append((s, share, slug, met))
    return sorted(hits, key=lambda h: (-h[0], h[2]))


UNKNOWN, RARE, MISSED = .35, .46, .92
FULL = 4.0  # from this weight on a word counts whole: it stands in the line or the name, not only in the text behind them
GOOD, WEAK = .40, .28  # share of the query's weight: from GOOD on a match, from WEAK on a weak one, below that nothing is shown


def elsewhere(query):
    """Lines for what this list does not cover and the package or the part catalogue does."""
    w = set(_words(query)); out = []
    for e in _data("search")["elsewhere"]:
        hit = w & set(e["words"])
        if hit and (not e.get("with") or w & set(e["with"])) and not w & set(e.get("without", ())): out.append(f"NOT COVERED HERE ({e['what']}): {e['where']}")
    return out


def find(query="", n=5, **kw):
    """Printable lines. Each says which words it met; weak matches are marked; nothing close is said plainly."""
    S = _data("search"); D = S["docs"]; filters = any(v for v in kw.values())
    if not _words(query) and not re.search(r"\d", query or "") and not filters:
        return ['Say what you need: python3 tech.py find "a door that stands open at an angle". Or read CATALOGUE.md.']
    hits = _rank(query, **kw); away = elsewhere(query or "")
    if kw.get("part") and not hits: return uses(kw["part"])
    words = list(dict.fromkeys(_words(query or ""))); known = {w for w in words if S["df"].get(w) or any(S["df"].get(v) for v in S["synonyms"].get(w, ()))}
    new = [w for w in words if w not in known]; out = []
    if new: out.append("Words not known here: " + ", ".join(new) + (". What follows is for the rest: " + ", ".join(w for w in words if w in known) if known else ""))
    line_ = GOOD + .15 if away else GOOD  # what the list does not cover needs a better match to pass for an answer
    good = [h for h in hits if h[1] >= line_]; weak = [h for h in hits if WEAK <= h[1] < line_]
    top = hits[0][0] if hits else 0; good = [h for h in good if h[0] >= .5 * top]

    def line(h, i):
        s = h[2]; d = D[s]; mark = f" [{d['mark']}]" if d["mark"] else ""; met = ", ".join(dict.fromkeys(w if v == w else f"{w} as {v}" for w, v in h[3].items()))
        return f"{i}. {s}: {d['does']}. {'Gives: ' + d['gives'] + '. ' if d['gives'] else ''}{'Size ' + d['size'] + '. ' if d.get('size') else ''}{'Parts ' + ', '.join(d['key']) + '.' if d['key'] else ''}{mark}" + (f" <- {met}" if met and words else "")
    force = re.search(r"\b(push|press|squeez|forc|wedg|jam|bend|stuff)", (query or "").lower())
    ban = [h for h in good + weak if D[h[2]]["tier"] == 3]; ban = [h for h in ban if h[0] >= (.5 if force else .75) * top][:2]
    main = [h for h in good if D[h[2]]["tier"] < 2][:n]; idea = [h for h in good if D[h[2]]["tier"] == 2][:2 if main else 3]
    no = [f"NOT ALLOWED {h[2]}: {D[h[2]]['does']}. {D[h[2]]['care']} Instead: {D[h[2]]['instead']}" for h in ban]
    first = bool(ban) and (bool(force) or ban[0][2] == hits[0][2])
    if first: out += no
    out += [line(h, i) for i, h in enumerate(main, 1)]
    if idea: out += ["Ideas, no ready layout:"] + [line(h, "-").replace("-. ", "- ", 1) for h in idea]
    if not main and not idea:
        few = [h for h in weak if D[h[2]]["tier"] < 3][:3]
        if few: out += ["NO CLOSE MATCH. Weak ones, they met only part of your words:"] + [line(h, "-").replace("-. ", "- ", 1) for h in few]
        elif not no: out.append("NOTHING CLOSE here. Read CATALOGUE.md, or use an ordinary part: robot.find(\"word\") in the kit.")
    if no and not first: out += no
    return away + out


def uses(pid):
    D = _data("search")["docs"]; hits = [h for h in _rank("", part=pid)]
    if not hits: return [f"{pid}: a part number, used in no technique here. The part itself: robot.part(\"{pid}\") in the kit."]
    hits.sort(key=lambda h: (D[h[2]]["tier"], D[h[2]]["ids"][pid.lower()], h[2]))
    return [f"Techniques that use {pid}:"] + [f"- {h[2]}: {D[h[2]]['does']}.{' [' + D[h[2]]['mark'] + ']' if D[h[2]]['mark'] else ''}" for h in hits]


# ------------------------------------------------------------------------------------------------ cards
n2 = lambda v: f"{round(float(v), 2) + 0:g}"


def _turner(m, at, turn, up="up", front=None, mirror=False):
    """(point -> point, direction word -> direction word) for a module of this size set at `at`; points are x, y in studs, h in plates."""
    Q = _facing(turn, up, front); w, d, hh = m["size"]
    box = [_app(Q, (x, y, z)) for x in (0, w) for y in (0, d) for z in (0, hh * .4)]; low = [min(b[i] for b in box) for i in range(3)]

    def pt(p):
        v = _app(Q, (w - p[0] if mirror else p[0], p[1], p[2] * .4)); return v[0] - low[0] + at[0], v[1] - low[1] + at[1], (v[2] - low[2]) / .4 + at[2]

    def way(k):
        if k not in DIRS: return k
        v = DIRS[k]; return WORD.get(tuple(round(c) for c in _app(Q, (-v[0] if mirror else v[0], v[1], v[2]))), "at an angle")
    return pt, way


def _spots(pts, way, most):
    """Studs or stud holes as text: their plane, then the cells (their corner) or middles."""
    ax = {"up": 2, "down": 2, "front": 1, "back": 1}.get(way, 0); by = {}
    for p in pts: by.setdefault(round(p[ax], 2) + 0.0, set()).add((round(p[0] - .5, 2), round(p[1] - .5, 2)) if ax == 2 else (round(p[0 if ax == 1 else 1], 2), round(p[2], 2)))
    name = ("x", "y", "h")[ax]; kind = ("middles (y,h)", "middles (x,h)", "cells (x,y)")[ax]; out = []
    for plane in sorted(by):
        t = sorted(by[plane])
        if most and len(t) > most:
            a = "; ".join(f"{k} {n2(min(p[i] for p in t))}..{n2(max(p[i] for p in t))}" for i, k in enumerate(("xy", "xh", "yh")[(2, 1, 0).index(ax)])); out.append(f"{name} {n2(plane)}, {len(t)} {kind.split()[0]} within {a}")
        else: out.append(f"{name} {n2(plane)}, {kind} " + " ".join(f"({n2(a)},{n2(b)})" for a, b in t))
    return "; ".join(out[:3] if most else out) + (f"; {len(out) - 3} more levels" if most and len(out) > 3 else "")


HOLD = {("studs", "up"): "stands on your studs facing up at", ("holes", "down"): "hangs under your model, its studs in your stud holes facing down at"}


def hold_lines(m, at, turn, most=8, **lay):
    pt, way = _turner(m, at, turn, **lay); out = []
    for h in m["geo"]["hold"]:
        w = way(h["way"]); head = HOLD.get((h["kind"], w)) or (f"goes onto your side studs facing {w} at" if h["kind"] == "studs" else f"its studs go into your stud holes facing {w} at")
        out.append(f"{head} {_spots([pt(p) for p in h['at']], w, most)}")
        if h["clear"]: out.append(f"  {'that surface must be SMOOTH OR EMPTY' if h['clear_by'] == 'tile' else 'NOTHING of yours may stand in that layer'} at {_spots([pt(p) for p in h['clear']], w, most)}")
    return out


def show(slug, at=(0, 0, 0), turn=0, full=False, up="up", front=None, mirror=False):
    """The card. at, turn, up, front and mirror, as in place, give its numbers where you set it; full lists every stud and part."""
    if re.fullmatch(r"\d{2,6}[a-z]?\d*", str(slug)): return "\n".join(uses(str(slug)))
    slug = _slug(slug); c = _data("cards")[slug]; m = _data("modules")["modules"].get(slug)
    if not c["place"]: return "\n".join(c["top"] + c["end"])
    for n, v in (("up", up), ("front", front)):
        if v is not None and v not in DIRS: raise ValueError(f"{n}={v!r} is not a direction. Use " + ", ".join(f'"{d}"' for d in DIRS))
    if mirror and m.get("no_mirror"): raise ValueError(f"{slug} cannot be mirrored: {m['no_mirror']}")
    laid = up != "up" or front is not None; lay = dict(up=up, front=front, mirror=mirror); how = "".join(f", {k}={v!r}" for k, v in lay.items() if (laid and v is not None if k != "mirror" else v))
    g = m["geo"]; pt, way = _turner(m, at, turn, **lay); moved = tuple(at) != (0, 0, 0) or _turn(turn) != 0 or laid or mirror; most = 0 if full else 6; a = m["anchor"]; L = []
    L.append(f"PLACE at=({', '.join(map(n2, at))}), turn={_turn(turn)}{how}; x, y in studs, h in plates, " + ("in your model's numbers:" if moved else "counted from `at`; --at X Y H --turn Q prints them for your place, --up, --front and --mirror too:"))

    def box(lo, hi):
        p, q = pt(lo), pt(hi); return [tuple(sorted((p[i], q[i]))) for i in range(3)]
    w = [q[1] - q[0] for q in box((0, 0, 0), m["size"])[:2]]
    L.append("  at = front left corner and underside of " + (f"part {a} ({m['parts'][a][0]})" if a is not None else "the stud cells under the module (no part lies square there)") + f", {n2(w[0])} x {n2(w[1])} studs")
    sp = box(*g["space"]); L.append("  takes up " + ", ".join(f"{k} {n2(v[0])}..{n2(v[1])}" for k, v in zip("xyh", sp)) + ", studs included")
    L += ["  HOLDS: " + x if not x.startswith(" ") else "  " + x for x in hold_lines(m, at, turn, 0 if full else 8, **lay)] or ["  HOLDS: no stud joint of its own to your model: see the parts"]
    for x in g["notes"]:
        if not (laid and x.startswith("turned parts look")): L.append("  " + x)
    of = [f"{way(k)} {_spots([pt(p) for p in pl], way(k), most)}" for k, pl in g["free"].items() if k != "-"]
    if "-" in g["free"]: of.append(f"{len(g['free']['-'])} at an angle")
    if sum(map(len, of)) > 330 and not full:
        of = []
        for k, pl in g["free"].items():
            if k == "-": of.append(f"{len(pl)} at an angle"); continue
            k = way(k); ax = {"up": 2, "down": 2, "front": 1, "back": 1}.get(k, 0); v = [pt(p)[ax] for p in pl]; of.append(f"{k} {len(pl)} ({'xyh'[ax]} {n2(min(v))}" + (f"..{n2(max(v))})" if max(v) - min(v) > .01 else ")"))
        of[-1] += "; --all lists them"
    if of: L.append("  free studs for more: " + " / ".join(of))
    rows = g["rows"]
    if len(rows) > 16 and not full:
        L.append("  parts by the way their tops face, inside to outside (--all lists each one):"); by = {}
        for i, lo, hi, k, off, nm in rows:
            if m["parts"][i][4] == "d": continue
            b = box(lo, hi); k = way(k) if k in DIRS else k; ax = {"up": 2, "down": 2, "front": 1, "back": 1, "left": 0, "right": 0}.get(k)
            key = (b[ax][0], b[ax][1]) if ax is not None else ("", ""); by.setdefault(k, {}).setdefault(key, {}); by[k][key][m["parts"][i][0]] = by[k][key].get(m["parts"][i][0], 0) + 1
        for k, lay in by.items():
            o = sorted(lay, key=lambda v: (v[0] if k in ("up", "back", "right") else -v[1]) if v[0] != "" else 0); ax = {"up": "h", "down": "h", "front": "y", "back": "y"}.get(k, "x")
            L.append(f"    {k}: " + "; ".join((f"{ax} {n2(v[0])}..{n2(v[1])} " if v[0] != "" else "") + ", ".join(f"{c} x {p}" for p, c in lay[v].items()) for v in o))
    else:
        L.append("  parts: no. id name, from..to in x / y / h without studs, where its top faces")
        for i, lo, hi, k, off, nm in rows:
            b = box(lo, hi); role = m["parts"][i][4]
            L.append(f"    {i} {m['parts'][i][0] if not mirror else _data('modules')['mirror'][m['parts'][i][0]][0]} {nm}, " + " / ".join(f"{n2(p)}..{n2(q)}" for p, q in b) + f", {way(k) if k in DIRS else k}" + (f", {off if not laid else 'off the grid'}" if off else "") + {"o": "", "m": " (mount: skip it where your wall does this)", "s": " (sample: swap, recolour or skip)", "d": " (stands for YOUR model: not placed)"}[role])
    return "\n".join(c["top"] + L + _pictured(slug, c["place"]) + c["end"])


# ------------------------------------------------------------------------------------------------ placement
def _kit():
    if "slicekit" in sys.modules: return sys.modules["slicekit"]
    tries = [os.environ.get("KIT", ""), str(HERE.parent)]
    for k in tries:
        if k and (Path(k) / "slicekit.py").is_file():
            sys.path.insert(0, k)
            try: import slicekit
            except (ImportError, SyntaxError) as e:
                raise RuntimeError(f"this Python cannot run the kit ({e}). code and place need the kit's own: ~/.build-with-bricks/python tech.py code NAME. Not there? kit/INSTALL.md makes it. find and show run in any Python") from None
            return slicekit
    raise RuntimeError("the kit is not found: set KIT to the folder that holds slicekit.py")


def _mul(A, B): return [[sum(A[i][k] * B[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
def _app(A, v): return [sum(A[i][k] * v[k] for k in range(3)) for i in range(3)]


def _turn(turn):
    """Quarter turns 0 to 3 from a whole number or a word."""
    if isinstance(turn, str) and re.fullmatch(r"-?\d+", turn.strip()): turn = int(turn)
    if isinstance(turn, str):
        if turn.strip().lower() not in FACING: raise ValueError(f"turn={turn!r} is not a turn. Use 0, 1, 2, 3 (quarter turns, counterclockwise from above) or where its front shall look: " + ", ".join(f'"{f}"' for f in FACING))
        return FACING.index(turn.strip().lower())
    if isinstance(turn, bool) or not isinstance(turn, (int, float)) or turn != int(turn): raise ValueError(f"turn={turn!r} is not a whole number of quarter turns; for another angle turn the parts by hand: r.swing")
    return int(turn) % 4


def _rot_from(up, front):
    """slicekit.rot_from, word for word the same answer, so that show needs no kit (tests/hands/test_small_faults.py holds them together)."""
    def vec(d):
        d = DIRS[d] if isinstance(d, str) else d
        n = math.sqrt(sum(c * c for c in d))
        if not n: raise ValueError(f"the direction {d} has no length: it points nowhere")
        return tuple(c / n for c in d)
    u, f = vec(up), vec(front)
    d = sum(a * b for a, b in zip(u, f))
    if abs(d) > 1 - 1e-12:
        raise ValueError(f"up={up} and front={front} lie on one line, so they do not say how the part is turned: its front must point across its up. "
                         'A part that faces the viewer: up="front", front="up" (or "left", "right", "down")')
    f = vec(tuple(a - d * b for a, b in zip(f, u)))
    b = tuple(-c for c in f)
    l = (b[1] * u[2] - b[2] * u[1], b[2] * u[0] - b[0] * u[2], b[0] * u[1] - b[1] * u[0])
    return [[l[i], b[i], u[i]] for i in range(3)]


def _facing(turn, up, front):
    if up != "up" or front is not None:  # up given alone on a side means front="up"
        return _rot_from(up, front or ("up" if up not in ("up", "down") else "front"))
    c, s = ((1, 0), (0, 1), (-1, 0), (0, -1))[_turn(turn)]
    return [[c, -s, 0], [s, c, 0], [0, 0, 1]]


ROLES = {"technique": "o", "mount": "m", "sample": "s", "demo": "d", "your model": "d"}


def _strict(slug, m, leave, skip, swap, col, up, front):
    """Refuse every name the module does not have; nothing is ignored without a word."""
    parts = m["parts"]; have = "; ".join(f"{i} = {p[0]} ({ROLE[p[4]]}{', not placed' if p[4] == 'd' else ''})" for i, p in enumerate(parts[:40])) + (f"; and so on to {len(parts) - 1}" if len(parts) > 40 else "")
    ids = {p[0] for p in parts}

    def bad(what, keys, words=()):
        k = [x for x in keys if not (isinstance(x, int) and not isinstance(x, bool) and 0 <= x < len(parts)) and x not in ids and x not in words]
        if k: raise ValueError(f"{slug}: {what} names {', '.join(map(repr, k))}, which this module does not have. Valid: the number or the part id of one of these: {have}" + (f"; or {', '.join(map(repr, words))}" if words else ""))
    if isinstance(leave, str): raise ValueError(f'leave={leave!r}: give a tuple, as ("your model", "sample")')
    k = [x for x in leave if x not in ROLES and x not in ROLE]
    if k: raise ValueError(f"{slug}: leave names {', '.join(map(repr, k))}. Valid: {', '.join(repr(x) for x in ROLES if x != 'demo')}")
    if isinstance(skip, (str, int)): raise ValueError(f"skip={skip!r}: give a list, as skip=[{skip!r}]")
    bad("skip", skip); bad("swap", swap or {})
    if isinstance(col, dict): bad("col", col, tuple(w for w in ("technique", "mount", "sample") if any(ROLE[p[4]] == w for p in parts)))
    for n, v in (("up", up), ("front", front)):
        if isinstance(v, str) and v not in DIRS: raise ValueError(f"{n}={v!r} is not a direction. Use " + ", ".join(f'"{d}"' for d in DIRS) + " or a vector")


def _size(e):
    """The grid cell and the real outline of a part, without studs: (lo, hi), (lo, hi) in studs."""
    sk = _kit(); return sk.body(e), sk.outline(e) or sk.body(e)


def _same_size(slug, old, new):
    if old == new: return
    sk = _kit()
    try: a, b = _size(sk.el(old)), _size(sk.el(new))
    except Exception: raise ValueError(f"{slug}: swap: no part {new!r} in the part files; robot.find() in the kit looks parts up") from None
    if all(abs(x - y) < .06 for p, q in zip(a, b) for u, v in zip(p, q) for x, y in zip(u, v)): return
    say = lambda p: "{} x {} studs, {} plates high".format(*(n2(p[1][1][i] - p[1][0][i]) for i in (0, 1)), n2((p[1][1][2] - p[1][0][2]) / .4)).replace(", 1 plates", ", 1 plate")
    same = "" if say(a) != say(b) else " The sizes agree, but the shape lies elsewhere about the part's zero."
    raise ValueError(f"{slug}: swap refused, {new} is not the size of {old}: {old} is {say(a)}; {new} is {say(b)}.{same} Skip part {old} and set {new} yourself")


def layout(slug, at=(0, 0, 0), turn=0, *, up="up", front=None, mirror=False, leave=("d",), skip=(), swap=None, col=None, _force=False):
    """[(index, part id, colour, rotation, (x, y, h) of the part's own zero, role)]; nothing is placed."""
    slug = _slug(slug); M = _data("modules"); m = M["modules"].get(slug)
    if not m: raise ValueError(f"{slug} is an idea: no ready layout, nothing to place. See: tech.py show {slug}")
    if m.get("not_placeable") and not _force: raise ValueError(f"{slug} cannot be placed: {m['not_placeable']}")
    if mirror and m.get("no_mirror"): raise ValueError(f"{slug} cannot be mirrored: {m['no_mirror']}")
    _strict(slug, m, leave, skip, swap, col, up, front)
    if len(tuple(at)) != 3: raise ValueError(f"at={at!r}: give (x, y, h)")
    Q = _facing(turn, up, front); w, d, hh = m["size"]
    box = [(x, y, z) for x in (0, w) for y in (0, d) for z in (0, hh * .4)]; box = [_app(Q, b) for b in box]
    low = [min(b[i] for b in box) for i in range(3)]; shift = [at[0] - low[0], at[1] - low[1], at[2] * .4 - low[2]]
    leave = {ROLES.get(x, x) for x in leave}; out = []
    for i, (pid, code, R, t, role) in enumerate(m["parts"]):
        if role in leave or i in skip or pid in skip: continue
        told = pid
        t = [t[0], t[1], t[2] * .4]
        if mirror:
            pid2, S, s = M["mirror"][pid]
            X = [[-1, 0, 0], [0, 1, 0], [0, 0, 1]]; t = [a + b for a, b in zip(_app(_mul(X, R), s), _app(X, t))]; t[0] += w; R = _mul(_mul(X, R), S); pid = pid2
        new = (swap or {}).get(i, (swap or {}).get(told))
        if new is None: new = pid
        else: _same_size(slug, told, new)
        c = code if col is None else col if not isinstance(col, dict) else col.get(i, col.get(told, col.get(ROLE[role], code)))
        p = [a + b for a, b in zip(_app(Q, t), shift)]
        out.append((i, new, c, _mul(Q, R), (round(p[0], 7), round(p[1], 7), round(p[2] / .4, 7)), role))
    return out


def m_id(rows, i):
    return next(x[1] for x in rows if x[0] == i)


def _only_studs(sk, r, a, b):
    """Do the two parts touch by studs alone? True if their bodies without studs, as boxes, do not overlap."""
    out = []
    for q in (a, b):
        p = r.m.named(q); e = p.content
        if not hasattr(e, "ldraw_id"): return False
        lo, hi = sk.outline(e) or sk.body(e); t = sk._studs(p.pose.translation); R = [[float(p.pose.rotation[j, k]) for k in range(3)] for j in range(3)]
        c = [[v + w for v, w in zip(_app(R, (x, y, z)), t)] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
        out.append(([min(v[k] for v in c) for k in range(3)], [max(v[k] for v in c) for k in range(3)]))
    return any(min(out[0][1][k], out[1][1][k]) - max(out[0][0][k], out[1][0][k]) < .03 for k in range(3))


def place(r, slug, at=(0, 0, 0), turn=0, *, up="up", front=None, mirror=False, leave=("d",), skip=(), swap=None, col=None, name=None, accept=False, quiet=False, _force=False):
    """Place a ready technique in model r (Slice or Robot). Returns the names of its parts; all of them or, with a ValueError, none.
    at    (x, y, h) of the marked corner on the card: smallest x and y of the anchor part after turning, and its underside, as in put()
    turn  quarter turns counterclockwise from above (as rot in put()), or where its front shall look: "front" "right" "back" "left"
    up, front   lay the whole module over, words as in turn(); then `at` is the smallest corner of the anchor part as it then lies
    mirror=True   left and right exchanged (refused where a part has no mirror image)
    leave   roles left out. "your model" parts are left out by default; ("your model", "sample") also drops the sample tiles and plates
    skip    [number on the card or part id, ...] left out;  swap {number or id: other id of the same size}, another size is refused
    col     one colour for all, or {number on the card, part id, "technique", "mount" or "sample": colour}; the number goes before the id
    A name the module does not have is refused in all of them.
    accept=True   needed for a technique marked [disputed] or [unclear if allowed]"""
    sk = _kit(); slug = _slug(slug); d = _data("search")["docs"][slug]; st = d["status"]
    if not _force:
        if st == "illegal": raise ValueError(f"{slug} is not allowed: {d['care']} Instead: {d['instead']}")
        if st in ("disputed", "unknown") and not accept: raise ValueError(f"{slug}: {d['mark']}. {d['care']} Pass accept=True if you take it all the same")
    rows = layout(slug, at, turn, up=up, front=front, mirror=mirror, leave=leave, skip=skip, swap=swap, col=col, _force=_force)
    before = set(r.m.names); n0 = r._ncoll(); names = []; stem = name or slug; k = 1
    while any(f"{stem}.{i}" in before for i, *_ in rows): k += 1; stem = f"{name or slug}~{k}"
    bl = sk.bl; np = sk.np
    try:
        for i, pid, c, R, (x, y, h), role in rows:
            pose = bl.Pose(rotation=bl.Mat3.from_array(np.array([[round(v, 12) for v in q] for q in R], dtype=float)), translation=bl.Position(x, y, h / 3))
            r.m.add_raw(sk.el(pid, c), pose, name=f"{stem}.{i}"); names.append(f"{stem}.{i}")
        bad = r._ncoll() - n0
        if bad > 0 and not _force:
            own = []
            for q in names:
                for o in sorted(r._hit_names(q, real=True)): own.append((q, o))
            say = []
            for q, o in own[:4]:
                i = int(q.rsplit(".", 1)[1]); t = f"part {i} ({m_id(rows, i)}) hits {'your ' if o in before else ''}{o}"
                if o in before and _only_studs(sk, r, q, o): t += " by its studs only: that surface must be smooth or empty there"
                say.append(t)
            raise ValueError(f"{slug} does not fit at {tuple(at)}, turn {turn}: " + "; ".join(say) + (f"; and {len(own) - 4} more" if len(own) > 4 else "") + f". Nothing placed. What it takes up here: tech.show({slug!r}, at={tuple(at)}, turn={turn!r})")
    except Exception:
        for q in names: r.m.remove(q)
        raise
    if not quiet:
        groups = r._state()[2]; mine = {q: r.m.named(q) for q in names}; sets = []
        for g in groups:
            inside = [q for q, p in mine.items() if any(r._belongs(l, p) for l in g)]
            if inside: sets.append((inside, any(r._belongs(l, r.m.named(q)) for q in before for l in g)))
        loose = [x for x, held in sets if not held]; text = "" if st == "legal" else f" {d['mark']}: {d['care']}"
        tell = lambda x: ", ".join(f"{i} ({m_id(rows, i)})" for i in [int(q.rsplit(".", 1)[1]) for q in x[:5]]) + (f" and {len(x) - 5} more" if len(x) > 5 else "")
        if not before: text += " First in this model." + (f" By itself it is {len(sets)} groups: your model must join them (see show)." if len(sets) > 1 else "")
        elif len(loose) == len(sets):
            text += " It holds to NOTHING placed so far" + (": the kit counts no joint for this one (friction, or it rests)." if d["loose"] else ", fine if that comes later.")
        elif not loose: text += " It holds to your model."
        else: text += " It holds to your model, except " + "; ".join("part" + ("s " if len(x) > 1 else " ") + tell(x) for x in loose[:4]) + (f"; and {len(loose) - 4} groups more" if len(loose) > 4 else "") + ": loose so far."
        free = [x.strip() for x in hold_lines(_data("modules")["modules"][slug], at, turn, 8, up=up, front=front, mirror=mirror) if x.startswith("  ")] if not skip and not swap else []
        if free: text += " Keep in mind: " + "; ".join(free) + "."
        print(f"  TECH {slug}: {len(names)} parts.{text}")
    return names


# ------------------------------------------------------------------------------------------------ onto a model that stands
OPP = dict(up="down", down="up", front="back", back="front", left="right", right="left")


def _free_studs(r, facing, kind="studs"):
    """[(x, y, h)] of the model's free studs (kind "studs") or free stud holes (kind "holes") that look the way `facing`; x, y in studs, h in plates."""
    sk = _kit(); out = []
    for _, c in r.free():
        t = c.type.name; ax = (float(c.axis.x), float(c.axis.y), float(c.axis.z))
        if kind == "studs" and t not in ("stud", "open_stud"): continue
        if kind == "holes" and t not in ("antistud", "tube"): continue
        v = ax if kind == "studs" else tuple(-a for a in ax)
        w = next((k for k, d in DIRS.items() if sum(a * b for a, b in zip(v, d)) > .999), None)
        if w == facing:
            p = sk._studs(c.position); out.append((p[0], p[1], p[2] / .4))
    return out


def _lays(facing):
    """Every way to set a module: (turn, up, front); upright ones first where the studs face up, laid over onto that face first where they face sideways."""
    up_ = [(t, "up", None) for t in range(4)]
    laid = [(0, u, f) for u in DIRS if u != "up" for f in DIRS if f not in (u, OPP[u])]
    if facing in ("up", "down"): return up_ + laid
    return sorted(laid, key=lambda q: q[1] != facing) + up_


def place_on(r, slug, stud, facing="up", *, near=0.3, allow_loose=False, quiet=False, **kw):
    """Place a ready layout onto a model that already stands, by one of ITS studs. No `at` to work out.
    stud    (x, y, h) of one of your free studs: x, y in studs, h in plates, as show() prints hold points (the stud's base: a top stud of
            cell (3, 2) on a part whose top is at h 10 is (3.5, 2.5, 10); a side stud is given by its middle across and its base on the face).
            The nearest free stud of your model within `near` that looks the way `facing` is taken, so a rounded number is enough.
    facing  where that stud points: "up", "front", "back", "left", "right", "down" (a stud hole facing down for modules that hang).
    Every turn and lay of the module whose own hold looks that way is tried, each of its hold points on your stud in turn; the first
    that fits (no hit) and holds to your model is kept. Other keywords (col, skip, swap, leave, accept, mirror) as in place().
    Returns (names, call): call is the plain tech.place(...) line that puts the same parts, for your script."""
    sk = _kit(); slug = _slug(slug); m = _data("modules")["modules"].get(slug)
    if not m: raise ValueError(f"{slug} is an idea: no ready layout, nothing to place. See: tech.py show {slug}")
    holds = m.get("geo", {}).get("hold", [])
    if not holds: raise ValueError(f"{slug}: no hold by studs is known for it (see its card); use place() with at=")
    if facing not in DIRS: raise ValueError(f"facing={facing!r} is not a direction. Use " + ", ".join(f'"{d}"' for d in DIRS))
    tried = []; stumbles = []
    for kind in dict.fromkeys(h["kind"] for h in holds):
        mine = _free_studs(r, facing, kind)
        if not mine: stumbles.append(f"your model has no free {'stud' if kind == 'studs' else 'stud hole'} facing {facing}"); continue
        best = min(mine, key=lambda p: sum((a - b) ** 2 for a, b in zip(p, stud)))
        d = max(abs(best[0] - stud[0]), abs(best[1] - stud[1]), abs(best[2] - stud[2]) / 2.5)
        if d > near: stumbles.append(f"no free {'stud' if kind == 'studs' else 'stud hole'} of yours facing {facing} within {near} of {tuple(stud)}; nearest at {tuple(round(v, 2) for v in best)}"); continue
        n0 = len(r._state()[2])
        for turn, up, front in _lays(facing):
            pt, way = _turner(m, (0, 0, 0), turn, up=up, front=front, mirror=kw.get("mirror", False))
            for h in holds:
                if h["kind"] != kind or way(h["way"]) != facing: continue
                for p in h["at"]:
                    q = pt(p); at = tuple(round(b - a, 6) + 0.0 for a, b in zip(q, best))
                    if (at, turn, up, front) in tried: continue
                    tried.append((at, turn, up, front))
                    lay = dict(up=up, front=front) if up != "up" else {}
                    try: names = place(r, slug, at=at, turn=turn, quiet=True, **lay, **kw)
                    except ValueError as e: stumbles.append(str(e)[:160]); continue
                    if not allow_loose and len(r._state()[2]) > n0:
                        for q_ in names: r.m.remove(q_)
                        stumbles.append(f"at {at}, turn {turn}{', up=' + up if up != 'up' else ''}: fits but does not hold to your model"); continue
                    call = f'tech.place(r, "{slug}", at=({", ".join(n2(v) for v in at)}), turn={turn}' + "".join(f", {k}={v!r}" for k, v in lay.items()) + "".join(f", {k}={v!r}" for k, v in kw.items()) + ")"
                    if not quiet: print(f"  TECH {slug}: {len(names)} parts onto your stud at {tuple(round(v, 2) for v in best)} facing {facing}. Same as: {call}")
                    return names, call
    if "leave" not in kw and "skip" not in kw and any(q[4] == "m" for q in m["parts"]):  # the mount does your wall's job: try without it
        try:
            names, call = place_on(r, slug, stud, facing, near=near, allow_loose=allow_loose, quiet=True, leave=("your model", "mount"), **kw)
            if not quiet: print(f"  TECH {slug}: {len(names)} parts, its mount left out (your model does that job). Same as: {call}")
            return names, call
        except ValueError as e: stumbles.append("without its mount too: " + str(e).split(": tried")[0][-80:])
    raise ValueError(f"{slug} found no place on your stud {tuple(stud)} facing {facing}: tried {len(tried)} ways. First reasons: " + " | ".join(dict.fromkeys(stumbles)) if stumbles else f"{slug}: nothing tried")


def parts(slug, at=(0, 0, 0), turn=0, offset=(0, 0, 0), **kw):
    """The layout as part rows in YOUR grid, for a script that places every part with its own calls: [{"no", "id", "colour", "role",
    "up", "front", "corner", "put"}]. corner = (x, y, h) as turn() takes it (smallest corner of the part's grid cell after turning),
    plus `offset` (your grid's zero in the kit's numbers, subtracted: give the kit point that is (0, 0, 0) for you). put = (x, y, h, rot)
    when the part stands upright and square, else None. Up and front are words, or vectors for a part at an angle."""
    sk = _kit(); out = []; words = {(0, 0, 1): "up", (0, 0, -1): "down", (0, -1, 0): "front", (0, 1, 0): "back", (1, 0, 0): "right", (-1, 0, 0): "left"}
    def wd(v):
        k = tuple(round(c) for c in v)
        return words[k] if k in words and all(abs(a - b) < 1e-6 for a, b in zip(k, v)) else tuple(round(c, 6) for c in v)
    for i, pid, c, R, p, role in layout(slug, at, turn, **kw):
        e = sk.el(pid, c); up = wd([q[2] for q in R]); front = wd([-q[1] for q in R]); lo = sk._corner(R, sk.body(e))
        corner = tuple(round(v, 6) + 0.0 for v in (p[0] + lo[0] - offset[0], p[1] + lo[1] - offset[1], p[2] + lo[2] / .4 - offset[2]))
        put = (*corner, FACING.index(front)) if up == "up" and isinstance(front, str) and front in FACING else None
        out.append(dict(no=i, id=pid, colour=c, role=ROLE[role], up=up, front=front, corner=corner, put=put))
    return out


def calls(slug, at=(0, 0, 0), turn=0, **kw):
    """The same placement as plain kit calls."""
    sk = _kit(); out = []; num = lambda v: f"{round(v, 5) + 0:g}" if abs(v * 1000 - round(v * 1000)) < 1e-6 else f"{v:.7g}"
    words = {(0, 0, 1): "up", (0, 0, -1): "down", (0, -1, 0): "front", (0, 1, 0): "back", (1, 0, 0): "right", (-1, 0, 0): "left"}

    def way(v):
        k = tuple(round(c) for c in v)
        return words[k] if all(abs(a - b) < 1e-6 for a, b in zip(k, v)) and k in words else tuple(round(c, 7) + 0.0 for c in v)
    for i, pid, c, R, p, role in layout(slug, at, turn, **kw):
        e = sk.el(pid, c); up = way([q[2] for q in R]); front = way([-q[1] for q in R]); col = c if isinstance(c, str) else getattr(sk.color(c), "name", None)
        col = repr(col.lower()) if isinstance(col, str) and " " not in col else repr(c); tag = f"  # {i}, {ROLE[role]}"
        lo = sk._corner(R, sk.body(e)); cx, cy, ch = p[0] + lo[0], p[1] + lo[1], p[2] + lo[2] / .4; tries = []
        if isinstance(up, str) and isinstance(front, str):
            if up == "up": tries.append((f'r.put("{pid}", {col}, {num(cx)}, {num(cy)}, {num(ch)}, rot={FACING.index(front)})', "put", (cx, cy, ch, FACING.index(front))))
            tries.append((f'r.turn("{pid}", {col}, "{up}", "{front}", {num(cx)}, {num(cy)}, {num(ch)})', "turn", (up, front, cx, cy, ch)))
        tries.append((f'r.pose("{pid}", {col}, {up!r}, {front!r}, ({num(p[0])}, {num(p[1])}, {num(p[2])}), point=(0, 0, 0))', "pose", (up, front, p)))
        for text, how, a in tries:
            s = sk.Slice("x"); s._say_off = lambda *_, **__: None
            try:
                with contextlib.redirect_stdout(io.StringIO()): n = getattr(s, how)(pid, c, *a) if how != "pose" else s.pose(pid, c, *a, point=(0, 0, 0))
            except Exception: continue
            q = s.m.named(n).pose; t = sk._studs(q.translation); rot = [[float(q.rotation[j, k]) for k in range(3)] for j in range(3)]
            if max(abs(t[0] - p[0]), abs(t[1] - p[1]), abs(t[2] / .4 - p[2])) < 2e-4 and max(abs(rot[j][k] - R[j][k]) for j in range(3) for k in range(3)) < 1e-4:
                out.append(text + tag); break
        else: out.append(f"# part {i}, {pid}: no plain kit call gives this place; use tech.place(..., skip=...) for it")
    return out


def code(slug, at=(0, 0, 0), turn=0, **kw):
    slug = _slug(slug); d = _data("search")["docs"][slug]
    if d["status"] == "illegal": return [f"{slug} is not allowed: {d['care']} Instead: {d['instead']}"]
    if slug not in _data("modules")["modules"]: return [f"{slug} is {'not allowed' if d['status'] == 'illegal' else 'an idea'}: no ready layout, no code."]
    extra = ", accept=True" if d["status"] in ("disputed", "unknown") else ""
    g = lambda v: f"{v:g}"; turn = turn if isinstance(turn, str) and _turn(turn) is not None and turn in FACING else _turn(turn); more = "".join(f", {k}={v!r}" for k, v in kw.items())
    return ([f"# {d['mark']}. {d['care']}"] if d["status"] != "legal" else []) + \
        [f'tech.place(r, "{slug}", at=({", ".join(map(g, at))}), turn={turn!r}{extra}{more})', "# or, part by part (r = Slice):"] + calls(slug, at, turn, **kw)


def main(a):
    if not a or a[0] in ("-h", "--help"): print(__doc__); return 0
    cmd, a = a[0], a[1:]; opt = {}; rest = []
    known = {"find": ("part", "ldu", "intent", "scale", "placeable", "n"), "show": ("at", "turn", "up", "front", "mirror", "all"), "code": ("at", "turn", "up", "front", "mirror"), "intents": ()}
    if cmd not in known: raise ValueError(f"no command {cmd!r}. There are: {', '.join(known)}")
    while a:
        w = a.pop(0)
        if w.startswith("--") or w == "-n":
            k = w.lstrip("-")
            if k not in known[cmd]: raise ValueError(f"{cmd} has no option {w}. It takes: {', '.join('--' + x if x != 'n' else '-n' for x in known[cmd]) or 'none'}")
            try: opt[k] = True if k in ("placeable", "all", "mirror") else tuple(float(a.pop(0)) for _ in range(3)) if k == "at" else float(a.pop(0)) if k == "ldu" else int(a.pop(0)) if k == "n" else a.pop(0)
            except (IndexError, ValueError): raise ValueError(f"{w} needs {'three numbers: --at X Y H' if k == 'at' else 'a value'}") from None
        else: rest.append(w)
    D = _data("search")["docs"]
    if opt.get("intent") and not any(opt["intent"] in d["solves"] for d in D.values()): raise ValueError(f"no intent {opt['intent']!r}; python3 tech.py intents lists them")
    if cmd in ("show", "code") and not rest: raise ValueError(f"{cmd} needs a name; CATALOGUE.md lists them")
    if "all" in opt: opt["full"] = opt.pop("all")
    if cmd == "find": lines = find(" ".join(rest), **opt)
    elif cmd == "show": lines = [show(s, **opt) for s in rest]
    elif cmd == "code": lines = code(rest[0], **opt)
    else: lines = [", ".join(sorted({i for d in D.values() for i in d["solves"]}))]
    print("\n".join(lines)); return 0


if __name__ == "__main__":
    try: sys.exit(main(sys.argv[1:]))
    except (ValueError, RuntimeError, TypeError) as err: print(f"{err or type(err).__name__}"); sys.exit(1)
