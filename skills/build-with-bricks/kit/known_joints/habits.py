"""habits: two habits of files that a person brings, read as they are meant. Used only with the switch `brought`; both checks read the text through tidy().

  A set number before a known part. Files of official sets write a part they carry along as "42044 - 33299b.dat", with its drawing further down in
  the file. It is read as 33299b.dat when that drawing has the shape of 33299b as this check knows it: compared, not assumed. If it differs, or
  cannot be compared (no LDraw parts library: LDRAW_DIR), it stays unread, and that is said.

  A turn that was rounded. Nine numbers with few decimals are not quite a turn. Up to ROUNDED they are taken as the nearest one.
"""
from __future__ import annotations

import os
import re
from collections import Counter
from functools import lru_cache

import bricklayer as bl
import numpy as np

from .overlap import _distance, _spread

ROUNDED = 0.1      # how far the nine numbers may be off a pure turn: the largest entry of M'M - 1, about twice the stretch, so 5 percent. In 829 files
                   # of official and drawn models the turns that were refused before lie at 0.02 to 0.097; the next, a stretched part, at 0.19
SILENT = 0.02      # below this nobody needs to be told: it is what two decimals leave
SAME = 0.45        # LDU: how far any place on one drawing may lie from the other. Two variants of one part (33299a, 33299b) are 0.5 or more apart
MOST = 200_000     # triangles of all drawings of one file together that are looked at; past it the rest stays unread
NUMBERED = re.compile(r"[^\s\\/]+ - ([a-z0-9_.\-]+)\.dat")
_NAME = re.compile(r"(?:(?:s|8|48)/)?[a-z0-9_\-][a-z0-9_.\-]*\.dat")   # nothing that could lead out of the library's folder


def tidy(text: str) -> tuple[str, list[str], dict[str, int]]:
    """(the text with both habits taken as they are meant, what to say about it, the drawings in the file that stand for no known part, with the
    number of lines that place them). The lines keep their numbers."""
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    blocks, of = _blocks(lines)
    drawn = {n for n, b in blocks.items() if any(lines[k].split()[0] in ("2", "3", "4", "5") for k in b)}
    same: dict[str, bool | None] = {}
    left = [MOST]
    names, unread, turns = Counter(), Counter(), 0
    for k, line in enumerate(lines):
        t = line.split()
        if len(t) < 15 or t[0] != "1" or of[k] in drawn or of[k].endswith(".dat"):
            continue
        name = _low(" ".join(t[14:]))
        numbered = NUMBERED.fullmatch(name)
        if numbered and _known(numbered[1]) and not _known(name[:-4]):
            if name not in same:
                same[name] = _same(name, numbered[1], lines, blocks, left) if name in blocks else None
            names[name] += 1
            if same[name]:
                name = numbered[1] + ".dat"
                t[14:] = [name]
                lines[k] = " ".join(t)
        if name in drawn and name.endswith(".dat") and not _known(name[:-4]):
            unread[name] += 1
        if name in blocks or name.endswith(".dat") and _known(name[:-4]):
            off, turn = _meant(tuple(t[5:14]))
            if turn is not None:
                lines[k] = " ".join([*t[:5], *turn, *t[14:]])
                if off > SILENT:
                    turns += 1
    said = []
    for name, n in sorted(names.items()):
        part = NUMBERED.fullmatch(name)[1]
        said.append(f"{name} (x{n}) is read as {part}.dat: the drawing in the file has the shape of that part." if same[name] else
                    f"{name} (x{n}) was not read as {part}.dat: " + ("the drawing in the file has another shape." if same[name] is False else "the two shapes could not be compared here."))
    if turns:
        said.append(f"{turns:,} line{' has a turn that is' if turns == 1 else 's have turns that are'} slightly rounded; read as the turn meant.")
    return "\n".join(lines), said, dict(unread)


def _low(name):
    return name.strip().lower().replace("\\", "/")


@lru_cache(maxsize=65536)
def _known(part):
    try:
        return bool(re.fullmatch(r"[a-z0-9_.\-]+", part) and bl.part_exists(part))
    except Exception:
        return False


def _blocks(lines):
    """({name: its lines' places}, the name each line belongs to). As the readers do it: text before the first 0 FILE is a block too."""
    blocks, of, now = {}, [], "(main)"
    for k, line in enumerate(lines):
        t = line.split(None, 2)
        if t and t[0] == "0":
            if len(t) > 1 and t[1].upper() == "FILE":
                now = _low(t[2]) if len(t) > 2 else f"(line {k + 1})"
            elif len(t) > 1 and t[1].upper() == "NOFILE":
                now = "(no file)"
        elif t:
            blocks.setdefault(now, []).append(k)
        of.append(now)
    return blocks, of


@lru_cache(maxsize=65536)
def _meant(nine):
    """(how far off, the nine numbers of the turn that is meant), or (.., None): nothing to mend, a mirror image, or too far off."""
    try:
        m = np.array([float(v) for v in nine]).reshape(3, 3)
    except ValueError:
        return 0.0, None
    if not np.isfinite(m).all() or np.abs(m).max() > 2:
        return 0.0, None
    off = float(np.abs(m.T @ m - np.eye(3)).max())
    if not 1e-9 < off <= ROUNDED or np.linalg.det(m) <= 0:
        return off, None
    u, _, vt = np.linalg.svd(m)
    return off, tuple(f"{v + 0.0:.9f}" for v in (u @ vt).reshape(-1))


# ---------------------------------------------------------------- shapes
def far(name, part, lines, blocks, left):
    """How far the drawing in the file and the library's drawing of `part` lie apart at most, in LDU, both ways; None when it cannot be told."""
    lib = os.path.expanduser(os.environ.get("LDRAW_DIR") or "~/ldraw")
    if not os.path.isfile(os.path.join(lib, "LDConfig.ldr")):
        return None
    mine: list = []
    its: list = []
    if not (_draw(name, np.eye(3), np.zeros(3), lines, blocks, lib, mine, 0, left) and mine
            and _draw(part + ".dat", np.eye(3), np.zeros(3), lines, {}, lib, its, 0, left) and its):
        return None
    mine, its = np.array(mine), np.array(its)
    return max(float(_distance(_points(a), b, cap=4.0).max()) for a, b in ((mine, its), (its, mine)))


def _same(name, part, lines, blocks, left):
    d = far(name, part, lines, blocks, left)
    return None if d is None else d <= SAME


def _points(tris):
    """The corners and the middles of the sides, each once."""
    w = _spread(2)
    return np.unique(np.einsum("kc,tcd->tkd", w, tris).reshape(-1, 3).round(1), axis=0)


def _draw(name, m, o, lines, blocks, lib, out, depth, left) -> bool:
    """The triangles of a drawing, blocks of the file first, then the library. False: something is missing, or it is too much."""
    if depth > 14:
        return False
    if name in blocks:
        rows = [lines[k].split() for k in blocks[name]]
    else:
        rows = _file(lib, name)
        if rows is None:
            return False
    for t in rows:
        if t[0] in ("3", "4"):
            n = int(t[0])
            try:
                p = np.array([float(v) for v in t[2:2 + 3 * n]]).reshape(n, 3) @ m.T + o
            except ValueError:
                return False
            out.append(p[[0, 1, 2]])
            if n == 4:
                out.append(p[[0, 2, 3]])
            left[0] -= 1
        elif t[0] == "1" and len(t) >= 15:
            try:
                v = np.array([float(x) for x in t[2:14]])
            except ValueError:
                return False
            left[0] -= 1
            if left[0] < 0 or not _draw(_low(" ".join(t[14:])), m @ v[3:].reshape(3, 3), m @ v[:3] + o, lines, blocks, lib, out, depth + 1, left):
                return False
        if left[0] < 0:
            return False
    return True


@lru_cache(maxsize=2000)
def _file(lib, name):
    if not _NAME.fullmatch(name):
        return None
    for folder in ("parts", "p"):
        f = os.path.join(lib, folder, name)
        if os.path.isfile(f):
            with open(f, encoding="utf-8", errors="replace") as h:
                return [t for t in map(str.split, h) if t and t[0] in ("1", "3", "4")]
    return None
