"""Read LDraw text into placed parts, without trusting it.

Each block (0 FILE) is read once, the number of parts it stands for is counted, and only then is the model spread out,
so a small file cannot ask for a billion parts. Line numbers count from 1 in the text as given.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from functools import lru_cache

import bricklayer as bl
import numpy as np

MAX_DEPTH = 50          # submodels inside submodels
MAX_DISTANCE = 1e6      # LDU from the origin; numbers beyond this lose the precision the check needs
NOT_SQUARE = 0.02       # how far a matrix may be off a pure turn, as rounded decimals leave it


@dataclass(frozen=True)
class Placed:
    part: str               # id in lower case, without .dat
    line: int
    via: tuple[int, ...]    # lines of the submodels it was placed through
    position: np.ndarray
    rotation: np.ndarray

    def where(self) -> str:
        s = f"{self.part}.dat at line {self.line}"
        return s + (f" (placed through line {', '.join(map(str, self.via))})" if self.via else "")


@dataclass
class Model:
    placed: list[Placed] = field(default_factory=list)
    count: int = 0                                                # parts the text stands for
    problems: list[tuple[int, str]] = field(default_factory=list)  # (line, what is wrong)
    unknown: dict[str, list[int]] = field(default_factory=dict)    # part as written: lines
    bare: int = 0                                                 # how many of the problems are bare lines or surfaces, which are no parts


def _name(s: str) -> str:
    return s.strip().lower().replace("\\", "/")


@lru_cache(maxsize=65536)
def known(part: str) -> bool:
    """Whether BrickWright has this part's shape and connections."""
    if not re.fullmatch(r"[a-z0-9_.\-]+", part):
        return False
    try:
        return bool(bl.part_exists(part))
    except Exception:
        return False


def read(text: str, most: int | None) -> Model:
    model = Model()
    blocks = _blocks(text)
    if not blocks:
        return model
    main = next(iter(blocks))
    read_blocks: dict[str, list] = {}
    unknown: dict[str, list[int]] = {}
    order = _children_first(main, blocks, read_blocks, model, unknown)
    model.unknown = {f"{p}.dat": sorted(lines) for p, lines in sorted(unknown.items(), key=lambda kv: min(kv[1]))}
    parts, depth = {}, {}
    for name in order:
        n, d = 0, 0
        for target, line, *_ in read_blocks[name]:
            if target in parts:
                n, d = n + parts[target], max(d, depth[target])
            elif target not in read_blocks:
                n += 1
        parts[name], depth[name] = n, d + 1
    model.count = parts[main]
    if depth[main] > MAX_DEPTH:
        model.problems.append((1, f"The submodels are nested {depth[main]} deep; at most {MAX_DEPTH} can be read."))
        model.count = 0
    elif most is None or model.count <= most:
        model.placed = _spread(main, read_blocks, parts)
    model.problems.sort(key=lambda p: p[0])
    return model


def _blocks(text: str) -> dict[str, list[tuple[int, list[str]]]]:
    blocks: dict[str, list] = {}
    current = None
    for no, line in enumerate(text.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n").split("\n"), 1):
        t = line.split()
        if not t:
            continue
        if t[0] == "0":
            key = t[1].upper() if len(t) > 1 else ""
            if key == "FILE":
                current = _name(line.split(None, 2)[2]) if len(t) > 2 else f"(line {no})"
                blocks.setdefault(current, [])
            elif key == "NOFILE":
                current = "(no file)"  # text between files belongs to no model
            continue
        if current is None:
            current = "(main)"
        blocks.setdefault(current, []).append((no, t))
    return blocks


def _children_first(main, blocks, done, model, unknown) -> list[str]:
    """Read every block that the main one reaches; the order puts a block after everything it uses."""
    order, open_, stack = [], {main}, []

    def enter(name):
        refs = []
        for no, t in blocks[name]:
            ref = _reference(no, t, blocks, model, unknown)
            if ref:
                refs.append(ref)
        done[name] = refs
        stack.append((name, iter(list(refs))))

    enter(main)
    while stack:
        name, rest = stack[-1]
        for ref in rest:
            target, line = ref[0], ref[1]
            if target not in blocks or not ref[4]:
                continue
            if target in open_:
                model.problems.append((line, f"Line {line} places {target} inside itself."))
                done[name].remove(ref)
            elif target not in done:
                open_.add(target)
                enter(target)
                break
        else:
            stack.pop()
            open_.discard(name)
            order.append(name)
    return order


def _reference(no, t, blocks, model, unknown):
    """One part line as (target, line, position, rotation, is it a submodel), or None with the reason noted."""

    def bad(why):
        model.problems.append((no, f"Line {no} {why}"))

    if t[0] in ("2", "3", "4", "5"):
        model.bare += 1
        return bad("draws a bare line or surface; only part lines, which start with 1, can be checked.")
    if t[0] != "1":
        return bad("is not an LDraw line; it should start with 0 or 1.")
    if len(t) < 15:
        return bad(f"has {len(t)} fields; a part line needs 15: 1, colour, x y z, nine numbers for the turn, and the part.")
    try:
        int(t[1], 16 if t[1].lower().startswith("0x") else 10)
        nums = [float(v) for v in t[2:14]]
    except ValueError:
        return bad("has a colour or a number that cannot be read.")
    if not all(math.isfinite(v) for v in nums):
        return bad("has a number that cannot be read.")
    if max(abs(v) for v in nums[:3]) > MAX_DISTANCE:
        return bad(f"is more than {MAX_DISTANCE:,.0f} LDU from the origin.")
    target = _name(" ".join(t[14:]))
    part = target[:-4] if target.endswith(".dat") else None
    is_part = part is not None and known(part)
    if part is not None and not is_part and (target not in blocks or _is_drawing(blocks[target])):
        unknown.setdefault(part, []).append(no)
        return None
    if part is None and target not in blocks:
        return bad(f"places {target[:80]}, which is neither a part (its name ends in .dat) nor a submodel in this text.")
    turn = _turn(tuple(nums[3:]))
    if turn is None:
        return bad("has a turn that stretches or skews the part; only a pure turn is possible.")
    if turn is MIRROR:
        return bad("mirrors the part; a real part cannot be mirrored.")
    return (target if not is_part else part, no, np.array(nums[:3]), turn, not is_part)


MIRROR = object()


@lru_cache(maxsize=65536)
def _turn(nine):
    """The turn nine numbers describe, freed of rounding; MIRROR for a mirror image, None when it is no turn."""
    matrix = np.array(nine).reshape(3, 3)
    if np.abs(matrix).max() > 2:
        return None
    off = np.abs(matrix.T @ matrix - np.eye(3)).max()
    if off > NOT_SQUARE:
        return None
    if np.linalg.det(matrix) < 0:
        return MIRROR
    if off < 1e-12:
        return matrix
    u, _, vt = np.linalg.svd(matrix)
    return u @ vt


def _is_drawing(lines) -> bool:
    return any(t[0] in ("2", "3", "4", "5") for _, t in lines) or not lines


def _spread(main, blocks, parts) -> list[Placed]:
    out = []
    stack = [(main, np.zeros(3), np.eye(3), ())]
    todo = [iter(blocks[main])]
    while stack:
        name, at, turn, via = stack[-1]
        for target, line, position, rotation, sub in todo[-1]:
            p, r = turn @ position + at, turn @ rotation
            if not sub:
                out.append(Placed(target, line, via, p, r))
            elif parts[target]:
                stack.append((target, p, r, (*via, line)))
                todo.append(iter(blocks[target]))
                break
        else:
            stack.pop()
            todo.pop()
    return out
