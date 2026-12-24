"""What a worker does: build, check, look for parts, draw. Plain data in, plain data out; the drafts themselves are read and
kept by the server, so a worker has no way to the store."""
from __future__ import annotations

import base64
import json
import logging
import re
from collections import Counter
from itertools import combinations, zip_longest

from . import equal_words
from .lies import lies

log = logging.getLogger(__name__)


class Refusal(Exception):
    """The caller asked for something that cannot be done; the text is for them."""


class _OneDraft:
    """The store hands.build sees: the one draft the server sent along."""

    def __init__(self, data):
        self.data, self.kept = data, None

    def create(self, data):
        self.kept = data
        return "new", 1

    def load(self, draft_id):
        return self.data, 1

    def save(self, draft_id, data, revision):
        self.kept = data
        return revision + 1


def _names(state: bytes | None) -> list[str]:
    """The part's name for every line of the model text; both follow the order of the parts."""
    return [p[0] for p in json.loads(state)["parts"]] if state else []


def build(state, ops, undo, hands_limits, check_limits):
    import hands
    store = _OneDraft(state.encode() if state else None)
    try:
        out = hands.build(store, ops, "kept" if state else None, undo, hands.Limits(**hands_limits))
    except (hands.StateError, ValueError) as e:
        raise Refusal(str(e)) from None
    now = store.kept or store.data
    return {"state": store.kept.decode() if store.kept else None, "ops": out["ops"], "undone": out["undone"],
            "parts": out["parts"], "results": out["results"], "log": out["log"], "ldr": out["ldr"], "names": _names(now),
            "check": _check(out["ldr"], check_limits) if out["parts"] else None}


def kept(state, limits):
    """The text and the check of a kept draft."""
    import hands
    try:
        d = hands.Draft.loads(state.encode())
    except hands.StateError as e:
        raise Refusal(str(e)) from None
    ldr = d.ldr()
    return {"ldr": ldr, "names": _names(state.encode()), "check": _check(ldr, limits)}


def check(model, limits, brought=False):
    """A model sent as text. `brought`: a person brought it, so it gets the milder answer. A draft was built here and never does (build, kept)."""
    import check as checker
    return checker.check(model, limits, brought)


def _check(text, limits):
    import check as checker
    return checker.check(text, limits)


SIZE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*[x×]\s*(?=\d)", re.I)          # 1x2, 2 x 4 x 3
NUMBER = re.compile(r"u?\d{3,}[a-z0-9]*", re.I)                                   # what a part number looks like within other words
EVERY = 100_000      # all parts that fit the words: which come first is decided after
FILLER = {"a", "an", "the", "with", "and", "of", "for", "in", "on", "to", "part", "parts", "lego", "x"}


def _by_words(words, limit, own=()):
    """(parts, whether they have all the words). When none has them all, those that have most: one word is left out, then
    two; sizes stay. `own`: words in the library's own spelling, which keep their plural."""
    import bricklayer as bl
    words = [w for w in words if w.lower() not in FILLER]
    many = lambda w: len(bl.search_parts(w, limit=300))  # noqa: E731
    words = [w[:-1] if w not in own and len(w) > 3 and w[-1] in "sS" and w[-2] not in "sS" and many(w[:-1]) >= many(w) else w for w in words]
    if not words:
        return [], True
    if found := bl.search_parts(*words, limit=limit):
        return list(found), True
    loose = [k for k, w in enumerate(words) if not w.replace(".", "").isdigit()][:8]
    for out in (1, 2):
        found = {}
        for gone in combinations(loose, out):
            rest = [w for k, w in enumerate(words) if k not in gone]
            if any(not w.replace(".", "").isdigit() for w in rest):
                for place, s in enumerate(bl.search_parts(*rest, limit=limit)):
                    found.setdefault(s.ldraw_id, (place, s))
        if found:
            return [s for _, s in sorted(found.values(), key=lambda x: x[0])], False
    return [], False


COPY = re.compile(r"(.*\d[a-z]?)(?:p[0-9a-z]{2,4}|d(?!c\d)[0-9a-z]{2,3})(?:c\d+)?")      # 3068bp01, 3068bd01: a print and a sticker on 3068b
DECORATED = re.compile(r"(?<!without )\b(?:Pattern|Patt|Sticker)\b", re.I)


def printed(pid, name):
    """Whether a part is a printed, stickered or two-coloured copy of a plain one: its name says so, or its number does and the plain part exists."""
    import bricklayer as bl
    return bool(DECORATED.search(name) or (m := COPY.fullmatch(pid)) and bl.part_exists(m[1]))


def _search(words):
    """(parts, whether they have all the words, the other words that found some of them). Equal words are searched too; both take turns, so that neither hides the other. Plain parts come first."""
    ways = [words, *equal_words.equals(words)]
    got = [_by_words(w, EVERY, set(w) - set(words)) for w in ways]
    all_words = any(f and a for f, a in got)
    if all_words:
        got = [(f if a else [], a) for f, a in got]
    seen, turns, also = set(), [], []
    for row in zip_longest(*(f for f, _ in got)):
        for way, s in zip(ways, row):
            if s is not None and s.ldraw_id not in seen:
                seen.add(s.ldraw_id)
                turns.append(s)
                if way is not words and way not in also:
                    also.append(way)
    asked = {w.lower() for w in words}
    if not asked & {"pattern", "patterned", "printed", "print", "sticker", "stickered"}:       # those are asked for: the search's own order
        turns.sort(key=lambda s: printed(s.ldraw_id, s.name))
    return turns, all_words or not turns, [" ".join(w) for w in also]


def _found(query, limit, plain):
    import bricklayer as bl
    words = SIZE.sub(r"\1 x ", query.replace(",", " ")).split()
    ids = [w.lower().removesuffix(".dat") for w in words]
    found, rest = [], []
    for word, i in zip(words, ids):
        try:
            # a number within other words is a size, unless it is long enough for a part number
            if (len(words) == 1 or word.lower().endswith(".dat") or NUMBER.fullmatch(i)) and len(found) < 5 and bl.part_exists(i):
                found.append(bl.Element(i, bl.Color.WHITE).spec)
                continue
        except Exception:
            pass
        rest.append(word)
    all_words, also, left_out = True, [], 0
    try:
        more, all_words, also = _search(words if not found else rest)
        if plain:       # a part asked for by its number stays
            kept = [s for s in more if not printed(s.ldraw_id, s.name)]
            more, left_out = kept, len(more) - len(kept)
        found += more
    except Exception:
        log.exception("a search failed")
    out = {}
    for s in found:
        if s.ldraw_id in out or len(out) >= limit:
            continue
        try:
            e = bl.Element(s.ldraw_id, bl.Color.WHITE)
            lo, hi = e.bounding_box
            size = [round(float(hi.x - lo.x), 2), round(float(hi.y - lo.y), 2), round(float(hi.z - lo.z) * 3, 2)]
            joints = dict(Counter(c.type.name for c in e.connectors))
        except Exception:
            size, joints = None, {}
        out[s.ldraw_id] = {"id": s.ldraw_id, "name": " ".join(s.name.split()), "size": size, "joints": joints, "lies": lies(s.ldraw_id)}
    return {"found": list(out.values()), "all_words": all_words, "also": also, "left_out": left_out}


def find(queries, limit, plain=False):
    """One answer for each search, in their order."""
    return [_found(q, limit, plain) for q in queries]


def picture(model, state, view, size, limits):
    from pictures import NoPictures, draw
    if state:
        import hands
        try:
            model = hands.Draft.loads(state.encode()).ldr()
        except hands.StateError as e:
            raise Refusal(str(e)) from None
    try:
        p = draw(model, view, size, **limits)
    except NoPictures as e:
        print("no pictures:", e)
        raise Refusal("this server cannot draw pictures at the moment; building and checking still work") from None
    except ValueError as e:
        raise Refusal(str(e)) from None
    return {**p, "data": base64.b64encode(p["data"]).decode()}


def warm_up():
    """Read in what the first call would otherwise wait for."""
    import hands
    store = _OneDraft(None)
    out = hands.build(store, [
        {"op": "put", "part": "3001", "at": [0, 0, 0], "name": "a"},
        {"op": "stack", "part": "3001", "on": "a", "name": "b"},
        {"op": "attach", "part": "3062b", "on": "b", "near": [0.5, 0.5, 7.75]}])
    _check(out["ldr"], {})
    find(["brick"], 1)
    try:
        from pictures import draw
        draw(out["ldr"], "iso", 64)
    except Exception as e:
        print("no pictures:", e)


JOBS = {f.__name__: f for f in (build, kept, check, find, picture)}
