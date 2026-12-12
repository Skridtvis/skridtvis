# SPDX-License-Identifier: Apache-2.0
"""skridtvis/conn_kinds.py: what the 0.2.0 connection release adds per shape.

Three things a reader of the release needs and that the release rule did not carry, each computed here from the
same Conn rows the release writes, never from a second source:

1. **Provenance and licence per row** (`source`, `ldcad`, `licence`). `conn.points` already applies every hand
   correction (`conn_overrides/<part>.patch.json`, the `drop` and `add` rows of a patch file,
   and the one full override `1762.json`); this module says which row came from where.
   - `shadow`: read from the LDCad shadow library (inherited rows included). LDCad data: CC-BY-SA-4.0.
   - `derived`: the engine's own rows derived from LDraw geometry at the named part (underside tubes, hollow-stud
     bores, the composite stud and section twins). Marked `ldcad: true` on purpose: a twin copies the
     sections of a shadow row, and a tube or bore is deduplicated against the shadow rows, so LDCad data is
     under the row as shipped. The conservative reading is the honest one.
   - `override`: a full hand override (`1762.json`), written in a shadow row's values (so `ldcad` true).
   - `patch:<tag>`: an `add` row of a hand patch file; `<tag>` is `hand` (written by hand from the LDraw meshes,
     measured or read, the part's own or against other parts, or copied from a shadow row, then `ldcad` true; the note says which) or `scan` (written by
     `tools/conn_gap_scan.py` from the mesh).
   - `sets`: a row a mining tool read from the poses models put the parts in (`tools/`).
   The label is read from each row's required structured field `from` (`hand`, `scan` or `sets`), never from the
   free text of a note; the loader refuses a correction row without it.
   A pure patch, override or sets row carries no LDCad data (`ldcad: false`), except the rows a note says were
   copied from a shadow row (`COPIED_FROM_SHADOW`). Every row ships under CC-BY-SA-4.0, the release's one licence;
   the `ldcad` flag says, row by row, whether a row carries shadow library data.

2. **The seven connector words** (`word`, defined in rules.md section 6, this package's own vocabulary): stud,
   bar, clip, pin, axle, hinge, ball, and an eighth, `other`, for what is none of the seven (tyre and glass fits, large pegs and holes). `role` keeps the engine's card word
   (`joint.role`), which is finer (stud vs antistud, pin vs pinhole).

3. **The turn rule per row** (`turn`): what the join lets the part do about this connector, as `joint.py` and
   `try` use it. The rule of a PAIR is in rules.md section 7 (the more constrained of the two rows, with the
   axle and second-axis cases), and every vector carries the engine's answer for its pair.
"""
import json
import os
import re

from . import conn

LICENCE = "CC-BY-SA-4.0"

WORDS = ("stud", "bar", "clip", "pin", "axle", "hinge", "ball", "other")

# joint.role (the card) to the release's connector word
ROLE_WORD = {
    "stud": "stud", "antistud": "stud", "tube": "stud",
    "bar": "bar", "barhole": "bar",
    "clip": "clip",
    "pin": "pin", "pinhole": "pin",
    "axle": "axle", "axlehole": "axle",
    "hinge": "hinge",
    "ball": "ball", "socket": "ball",
    "peg": "other", "hole": "other", "gen": "other",
}

WORD_NOTES = {
    "stud": "a stud and what takes it: an antistud, a plate's or brick's underside, a tube (card roles stud, "
            "antistud, tube)",
    "bar": "a bar (radius 4) and a bar hole, a hollow stud's bore included (card roles bar, barhole)",
    "clip": "a clip (kind clip): it takes a bar, a stud or a handle",
    "pin": "a Technic pin and a round pin hole (radius 6, longer than a stud) (card roles pin, pinhole)",
    "axle": "an axle and an axle hole: any connector with a cross (A) section (card roles axle, axlehole)",
    "hinge": "hinge fingers (kind finger): interleaving knuckles that turn on one line",
    "ball": "a ball and its socket (kind sph, or gen with a sphere bounding) (card roles ball, socket)",
    "other": "none of the seven: a tyre on a rim, glass in a frame (gen fits), a large peg "
             "or hole (card roles gen, peg, hole). Not forced into a word it is not",
}

# a click (locking) hinge holds at detents; the spacing is an outside figure, not in any snap data
CLICK_STEP = 22.5
CLICK_HELD_WITHIN = 1.0      # a click hinge within a degree of a detent is held

# correction files whose rows copy a shadow row, or take a shadow row as their template (each note says so): 18729
# copies 3003's four bottom anti-studs, 1762 writes its four in 3003's rows' values. Their rows ship `ldcad` true, so
# the shadow library is credited for them
COPIED_FROM_SHADOW = {"18729", "1762"}

_patch_memo = {}


def patch_info(canon):
    """None, or {"file", "rounds", "sets", "added", "dropped", "note"} for the part's hand correction file."""
    canon = canon[:-4] if canon.lower().endswith(".dat") else canon
    if canon in _patch_memo:
        return _patch_memo[canon]
    out = None
    for fname, kind in ((canon.replace("/", "_") + ".patch.json", "patch"), (canon.replace("/", "_") + ".json",
                                                                              "override")):
        path = os.path.join(conn.OVERRIDES_DIR, fname)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        note = str(data.get("_note", ""))
        froms = {str(r.get("from")) for r in data.get("add", data.get("conns", [])) + data.get("drop", [])
                 if isinstance(r, dict)}
        rounds = ["scan" if "scan" in froms else "hand"]
        out = {"file": fname, "kind": kind, "rounds": rounds, "sets": "sets" in froms,
               "added": len(data.get("add", data.get("conns", []))), "dropped": len(data.get("drop", [])),
               "note": note, "copied_from_shadow": canon.lower() in COPIED_FROM_SHADOW}
        break
    _patch_memo[canon] = out
    return out


def row_source(c, pinfo):
    """(source, ldcad) for one Conn of a part whose correction file is `pinfo`."""
    if c.source == "shadow":
        return "shadow", True
    if c.source == "derived":
        return "derived", True
    copied = bool(pinfo and pinfo.get("copied_from_shadow"))
    if c.source == "override":
        return "override", copied
    if c.source == "sets":          # a row whose structured provenance (`from`) is a mining tool
        return "sets", copied
    if c.source in ("patch:hand", "patch:scan"):      # the row's own `from` field, never its file's free text
        return c.source, copied
    return str(c.source), True


_bottom_memo = {}


def part_bottom(name):
    """The part's lowest point (largest y, LDU, part frame), read from its geometry without writing any cache.
    None when the part has no geometry."""
    from . import ldraw
    key = name if name.lower().endswith(".dat") else name + ".dat"
    if key in _bottom_memo:
        return _bottom_memo[key]
    got = None
    inf = ldraw._info_cache().get(key)
    if inf is not None:
        got = inf["max"][1]
    else:
        acc = {"pts": [], "studs": [], "missing": set()}
        try:
            ldraw._walk(key, ldraw.I3, (0, 0, 0), acc)
        except (OSError, ValueError, RecursionError):
            acc["pts"] = []
        if acc["pts"]:
            got = max(p[1] for p in acc["pts"])
    _bottom_memo[key] = got
    return got


def _needs_bottom(c):
    from . import joint
    if c.kind != "cyl" or c.gender != "F" or "A" in {str(s[0]) for s in c.secs if s}:
        return False
    return abs(joint._radius(c) - 6) <= 0.6 and joint._length(c) > 5.0 and joint.facing(c) == "bottom"


def role_of(c, name):
    """The engine's card word for the row (`joint.role`); the part's bottom is read only where the card needs it (a
    long round socket facing down: an antistud at the bottom, a pin hole elsewhere)."""
    from . import joint
    bottom = part_bottom(name) if _needs_bottom(c) else None
    return joint.role(c, bottom)


def word_of(role, c=None, verified=False):
    """The release's connector word for a card role. One correction: a female the release verifies as the stud system (by
    provenance, rules.md 1.7) that the card calls a pin hole or a hole is an antistud the card's bottom test
    missed (a minifig hip socket, R 6 11; a tile's 2 x 2 centre socket, S 16 4), so its word is `stud`; and a
    female whose first section is S (the anti-stud family) is `stud` too. A wheel mount row (rules.md 1.11) takes
    the word of the joint it is: `axle` when keyed, `bar` at radius 4, `pin` otherwise."""
    if c is not None and c.kind == "gen" and c.group == conn.WHEEL_MOUNT_GROUP and c.secs:
        # a wheel mount (rules.md 1.11) speaks the carrier's word: a keyed one is an axle, radius 4 a bar, else a pin
        b = c.secs[0]
        if len(b) > 3 and str(b[3]).upper() == "A":
            return "axle"
        return "bar" if len(b) > 1 and abs(float(b[1]) - 4.0) <= 1.0 else "pin"
    if c is not None and c.kind == "cyl" and c.gender == "F" and role in ("pinhole", "hole") and (
            verified or (c.secs and str(c.secs[0][0]) == "S")):
        return "stud"
    return ROLE_WORD.get(role, "other")


def is_click_part(name):
    """a hinge part whose LDraw title says Locking or Click holds at detents (`CLICK_STEP` apart)."""
    from . import ldraw
    t = (ldraw.title(name) or "").lower()
    return "locking" in t or "click" in t


def _num(x):
    r = float(x)
    return 0.0 if r == 0.0 else r


def turn_of(c, click=False):
    """The row's turn rule, as the join uses it (joint.resolve, joint.freedom, is_click_part):
    {"rule": "free" | "steps" | "detents" | "turns" | "ball", "about": "axis" | "point", ...}."""
    from . import joint
    if c.kind == "cyl":
        if any(str(s[0]) == "A" for s in c.secs if s):
            return {"rule": "steps", "about": "axis", "step": 90.0}
        return {"rule": "free", "about": "axis"}
    if c.kind == "clip":
        return {"rule": "free", "about": "axis"}
    if c.kind == "finger":
        if click:
            return {"rule": "detents", "about": "axis", "step": CLICK_STEP, "held_within": CLICK_HELD_WITHIN,
                    "zero": "join"}
        return {"rule": "free", "about": "axis"}
    if c.kind == "sph" or joint._is_ball(c):
        return {"rule": "ball", "about": "point"}
    if c.kind == "gen":
        if c.turns:
            return {"rule": "turns", "about": "axis", "turns": [[_num(v) for v in t] for t in c.turns]}
        return {"rule": "free", "about": "axis"}
    return {"rule": "free", "about": "axis"}
