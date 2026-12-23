"""check(ldr_text, limits=None, brought=False): do the parts of an LDraw model fit and hold together?

Says which parts overlap, which groups of parts are not joined to each other, and which parts are unknown, with line
numbers. There is no ground plate and no building area. Strength and tipping are not checked.

`brought` is the milder answer for a model that a person brings, never for one that was built here: only a bad overlap fails, a small one is a
place to look at, and so is a loose part. The limits, the measure and the rule for loose parts stand in kit/known_joints/ (brought.py, loose.py,
habits.py); the kit's own check reads the same files.
"""
from __future__ import annotations

import signal
import threading
import time
from contextlib import contextmanager
from itertools import islice

from . import corrections  # noqa: F401, I001  (first: it mends the part data before a part is read)

import bricklayer as bl
import numpy as np

from bricklayer.geometry import collision
from bricklayer.geometry.collision import relative_pose
from bricklayer.ldraw.conversion import pose_from_type1
from bricklayer.ldraw.partdata import record
from bricklayer.modeling.placement import Placement

from known_joints import brought as bring
from known_joints import habits
from known_joints import loose as lying
from known_joints import confirmed, holding  # kit/known_joints: the one list of joints, which the kit's own check reads too
from known_joints.joints import DOUBT, SETBACK, examine, slide
from known_joints.known import BACK, TURNED
from known_joints.overlap import TimeUp

from .ldraw import read
from .meet import count_points, joined, touching

__all__ = ["LIMITS", "check"]

# None means no limit. `reasons` is how many problems are written out; `listed` how many line numbers per group;
# `pairs` how many pairs of crossing parts are looked at before the check gives up on a heap of parts in one place;
# `points` how many studs, holes and other connection points all parts together may have (the largest baseplate has 2,304,
# the largest official set we hold some 300,000): each costs memory. `seconds`: for a brought model only, how long after its
# start the check may go on measuring; what was not measured by then is named, and the model does not pass. `answer_seconds`: also for a
# brought model only, when its answer has to be there. The measuring stops early enough for what comes after it, told by how long the first steps
# of this very check took (REST); and if even that is too long, the check breaks off and says what it knows.
LIMITS = {"parts": 100_000, "bytes": 20_000_000, "reasons": 40, "listed": 1000, "pairs": 20_000, "points": 4_000_000, "seconds": None, "answer_seconds": None}
REST = 1.0  # kept free for what comes after the measuring, in parts of what came before it. Models of 2,862 and 2,866 parts took 0.4 of it, up to 0.7 on a machine that others kept busy
MOST_GROUPS = 200  # of the groups beside the largest, how many are named; all are counted
CHUNK = 1_000_000  # neighbours compared between two looks at that limit; large, as the comparison is faster in order

MOST_HINTS = 10  # looking for a place where two parts fit takes longer than finding that they do not

NOT_CHECKED = ("Strength and tipping are not checked: a model that passes here can still be weak or fall over. "
               "Colours are not checked either.")


# BrickWright turns one shared copy of every shape while it compares; two checks at once would disturb each other.
_ONE_AT_A_TIME = threading.Lock()


def check(ldr_text, limits: dict | None = None, brought: bool = False) -> dict:
    with _ONE_AT_A_TIME:
        return _check(ldr_text, limits, brought)


@contextmanager
def _last_stop(seconds):
    """Within it the work is broken off with TimeUp after so many seconds, wherever it is. Only the main thread can be: elsewhere nothing happens."""
    if seconds is None or threading.current_thread() is not threading.main_thread() or not hasattr(signal, "setitimer"):
        yield
        return

    def over(*_):
        raise TimeUp
    before = signal.signal(signal.SIGALRM, over)
    signal.setitimer(signal.ITIMER_REAL, max(seconds, 0.001), 0.5)  # again and again, in case one is caught on the way
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, before)


def _check(ldr_text, limits, brought) -> dict:
    limits = dict(limits or {})
    if set(limits) - set(LIMITS):
        raise ValueError(f"unknown limit {sorted(set(limits) - set(LIMITS))}; the limits are {sorted(LIMITS)}")
    limits = {**LIMITS, **limits}
    answer = _Answer(limits, brought)
    if not isinstance(ldr_text, str):
        return answer.stop("nothing_to_check", "The model must be LDraw text.")
    size = len(ldr_text.encode("utf-8", "replace"))
    if limits["bytes"] is not None and size > limits["bytes"]:
        return answer.stop("too_large", f"The text is {size:,} bytes; the limit is {limits['bytes']:,} bytes.")

    if not brought:
        return _look(ldr_text, limits, brought, answer, None, None)
    begun = time.monotonic()
    until = begun + limits["seconds"] if limits["seconds"] is not None else None
    try:
        with _last_stop(limits["answer_seconds"]):
            return _look(ldr_text, limits, brought, answer, begun, until)
    except TimeUp:
        answer.unfinished()
        return answer.done()


def _look(ldr_text, limits, brought, answer, begun, until) -> dict:
    if brought:
        ldr_text, answer.notes, _ = habits.tidy(ldr_text)
    model = read(ldr_text, limits["parts"])
    answer.lap("read")
    for line, why in model.problems:
        answer.add("unread_line", why, [line])
    for part, lines in model.unknown.items():
        answer.add("unknown_part", f"{part[:80]} at line {_some(lines)} is not a part this check knows, so it was left out.", lines)
    answer.unknown_parts = [{"part": p, "lines": lines} for p, lines in model.unknown.items()]
    answer.parts = model.count
    if limits["parts"] is not None and model.count > limits["parts"]:
        return answer.stop("too_many_parts", f"The model has {model.count:,} parts; the limit is {limits['parts']:,} parts.")
    if not model.placed:
        return answer.stop("nothing_to_check", "There are no parts to check.")

    placed = model.placed
    elements: dict[str, bl.Element] = {}
    placements = []
    for p in placed:
        if p.part not in elements:
            elements[p.part] = bl.Element(p.part, bl.Color.WHITE)
        placements.append(_placement(elements[p.part], p.part, p.position, p.rotation))
    answer.lap("place")

    bodies = [p.collision_body for p in placements]
    crossing = _crossing(bodies, limits["pairs"])
    if crossing is not None and any(p.part in TURNED for p in placed):
        bodies, crossing = _turn_back(placed, placements, bodies, crossing, limits["pairs"], answer)
    if brought and crossing is not None:
        placements, bodies, crossing = _where_meant(placed, placements, bodies, crossing, limits["pairs"], answer)
    answer.lap("overlaps")
    if crossing is None:
        return answer.stop("too_many_overlaps", f"More than {limits['pairs']:,} pairs of parts run into each other, so the check "
                           "stopped there. Many parts are probably in the same place. How the parts hold together was not looked at.")
    seen: dict = {}
    hints = MOST_HINTS
    if brought:
        if limits["answer_seconds"] is not None:
            now = time.monotonic()
            stop = begun + limits["answer_seconds"] - REST * (now - begun)
            until = stop if until is None else min(until, stop)
        answer.reached = f"{len(crossing):,} pairs of parts run into each other; which of them fit as a joint was still being measured"
        found, answer.tight, left = bring.places(placements, crossing, seen, until)
        _brought(answer, placed, found, left)
        answer.reached = "The overlaps were measured as far as this answer says; how the parts hold together was not looked at to the end"
        crossing = []
    for i, j in crossing:
        pose = relative_pose(bodies[i], bodies[j])
        finding = examine(placements[i], placements[j], pose, seen)
        allowed = finding.allowed or confirmed(placements, i, j)
        if allowed:
            answer.tight[allowed] = answer.tight.get(allowed, 0) + 1
            continue
        answer.overlaps += 1
        answer.possible += not finding.sure
        if answer.room():
            move = None
            if finding.joined and hints:
                hints -= 1
                move = slide(placements[i], placements[j], pose, finding.joints)
            answer.add("overlap", _overlap_text(placed, bodies, i, j, finding, move), [placed[i].line, placed[j].line],
                       sure=finding.sure)
        else:
            answer.ok = False
            answer.only_doubts &= not finding.sure
            answer.cut = True
    answer.lap("joints")

    points = count_points(placements)
    if limits["points"] is not None and points > limits["points"]:
        return answer.stop("too_many_points", f"The parts have {points:,} studs, holes and other connection points together; the limit "
                           f"is {limits['points']:,}. How the parts hold together was not looked at.")
    members = _groups(len(placed), [*joined(placements), *holding(placements)])
    answer.groups = {"count": len(members), "touching": 0, "sizes": [len(g) for g in members[:limits["listed"]]],
                     "list": [{"parts": len(g), "lines": [placed[k].line for k in g[:limits["listed"]]]} for g in members[:limits["listed"]]]}
    if brought:
        _loose(answer, placed, placements, members, not model.unknown and len(model.problems) == model.bare, until)
    elif len(members) > 1:
        _apart(answer, placed, bodies, members)
    answer.lap("groups")
    return answer.done()


def _brought(answer, placed, found, left):
    """The overlaps of a model that a person brings: those that fail as reasons, the others as places to look at; each list is cut, and counted whole.
    `left`: pairs that overlap and were not measured, because the time was over."""
    most = bring.LISTED
    bad = [f for f in found if f.fails]
    small = [f for f in found if not f.fails]
    said = lambda f: f"{placed[f.i].where()} overlaps {placed[f.j].where()}: {f.says()}"  # noqa: E731
    answer.overlaps = len(bad)
    for f in bad[:most]:
        answer.reasons.append({"code": "overlap", "detail": said(f) + ".", "lines": [placed[f.i].line, placed[f.j].line], "sure": True})
    if bad:
        answer.ok = answer.only_doubts = False
    if len(bad) > most:
        answer.reasons.append({"code": "more", "detail": f"{len(bad):,} overlaps fail in all; the {most} worst are listed.", "lines": [], "sure": True})
    answer.look = {"count": len(small), "list": [{"detail": said(f) + ".", "lines": [placed[f.i].line, placed[f.j].line], "depth": f.depth} for f in small[:most]]}
    if left:
        answer.unmeasured = len(left)
        answer.add("not_measured", f"{len(left):,} overlap{'' if len(left) == 1 else 's'} could not be measured in the time given, so this is not a pass: "
                   + "; ".join(f"{placed[i].where()} and {placed[j].where()}" for i, j in left[:most])
                   + (f"; and {len(left) - most:,} more" if len(left) > most else "") + ".", [placed[k].line for e in left for k in e], sure=False)


def _loose(answer, placed, placements, members, all_read, until):
    """Parts that nothing holds, in a model that a person brings: places to look at and places to ask about; none of them fails it."""
    found, complete = lying.loose(placements, members, all_read, until)
    ask, look = [b for b in found if b.ask], [b for b in found if not b.ask]

    def said(b):
        n, first = len(b.parts), placed[b.touch[0] if b.touch else b.parts[0]]
        rest = sorted(placed[k].line for k in b.parts if placed[k] is not first)
        who = first.where() + (f" and {n - 1:,} more part{'' if n == 2 else 's'} (line {_some(rest)})" if n > 1 else "")
        return who if b.ask else f"{who} {b.says()}" + (f" {placed[b.touch[1]].where()}, but no joint is known there" if b.touch else "")

    listed = lambda some: [{"detail": said(b) + ".", "lines": sorted(placed[k].line for k in b.parts)[:answer.limits["listed"]]} for b in some[:lying.LISTED]]  # noqa: E731
    answer.loose = {"question": lying.ASK, "ask": len(ask), "look": len(look), "ask_list": listed(ask), "look_list": listed(look), "all_read": all_read, "complete": complete}
    answer.groups["touching"] = sum(b.touch is not None for b in found)


def _where_meant(placed, placements, bodies, crossing, most, answer):
    """Parts that Studio counts from another place, read where the model means them (brought.STUDIO)."""
    def cross(there, mine):
        return _crossing([p.collision_body for p in there], most, mine)

    def move(k, shift, turn):
        p = placed[k]
        return _placement(placements[k].content, p.part, p.position + p.rotation @ shift, p.rotation @ turn)

    there, crossing, told = bring.settle(placements, crossing, cross, move, joined, bring.STUDIO)
    answer.notes += [bring.told(*t) for t in told]
    return there, [p.collision_body for p in there] if told else bodies, crossing


def _apart(answer, placed, bodies, members):
    """Says what lies between the groups: nothing (the model falls apart) or a touch that the part data knows no joint
    for (it may still hold). `touching` counts the touches that bring groups together."""
    group = [0] * len(placed)
    for n, g in enumerate(members):
        for k in g:
            group[k] = n
    touches, complete = touching([p.part for p in placed], bodies, group)
    answer.groups["touching"] = len(touches)
    bunches = _groups(len(members), [(group[i], group[j]) for i, j in touches])
    alone = {b[0] for b in bunches if len(b) == 1}
    beside = sorted(({"line": min(placed[k].line for k in g), "parts": len(g), "touches": n not in alone} for n, g in enumerate(members) if n),
                    key=lambda g: (g["touches"], g["line"]))
    answer.groups["beside"] = {"count": len(beside), "list": beside[:MOST_GROUPS]}
    bunch = len(bunches) == 1
    text = (f"The model is in {len(members):,} groups {'with no known joint between them' if bunch else 'that are not joined to each other'}; "
            f"the largest has {len(members[0]):,} of the {len(placed):,} parts. ")
    doubt = ""
    if touches:
        i, j = touches[0]
        doubt = (f"{placed[i].where()} touches {placed[j].where()}, but there is no joint known between these parts; they may still hold"
                 + (f" (and {len(touches) - 1:,} more such places)" if len(touches) > 1 else "") + ".")
    if bunch:
        answer.add("separate_groups", text + doubt, list(dict.fromkeys(placed[k].line for two in touches for k in two)), sure=False)
        return
    # the smallest bunch, by its parts
    loose = min(bunches, key=lambda b: (sum(len(members[g]) for g in b), -b[0]))
    lines = sorted(placed[k].line for g in loose for k in members[g])
    text += (f"{len(bunches) - 1:,} of them touch nothing else, or only touch as plain bricks side by side do, which does not hold; "
             f"the smallest is at line {_some(lines)}. ")
    if not complete:
        text += "There were too many neighbours to look at all of them. "
    answer.add("separate_groups", (text + doubt).strip(), lines)


def _crossing(bodies, most, only=None) -> list[tuple[int, int]] | None:
    """BrickWright's colliding_pairs, a chunk at a time; None when there are more than `most`. With `only`, just the
    pairs that one of these parts is in."""
    if len(bodies) < 2:
        return []
    found = []
    neighbours = collision._candidate_pairs(*collision._world_bounds(bodies))
    while chunk := sorted(islice(neighbours, CHUNK)):
        for i, j in chunk:
            if only is not None and i not in only and j not in only:
                continue
            if collision._intersects(bodies[i], bodies[j]):
                found.append((i, j))
                if most is not None and len(found) > most:
                    return None
    return sorted(found)


def _turn_back(placed, placements, bodies, crossing, most, answer):
    """Two parts were turned by 90 degrees in the LDraw library after many models had been drawn. When such a part runs
    into others as the library shows it today and into fewer the old way, the model is read the old way, and says so."""
    for part in sorted({p.part for p in placed} & set(TURNED)):
        mine = {k for k, p in enumerate(placed) if p.part == part}
        rest = [(i, j) for i, j in crossing if i not in mine and j not in mine]
        now = len(crossing) - len(rest)
        if not now:
            continue
        old = list(placements)
        for k in mine:
            p = placed[k]
            old[k] = _placement(placements[k].content, p.part, p.position, p.rotation @ BACK)
        there = [p.collision_body for p in old]
        before = _crossing(there, most, mine)
        if before is None or len(before) >= now:
            continue
        placements[:], bodies, crossing = old, there, sorted(rest + before)
        answer.notes.append(f"{part}.dat is read turned by 90 degrees: the LDraw library turned this part in {TURNED[part]}, and this "
                            "model fits together only the way it was before. A viewer with today's library shows it the new way.")
    return bodies, crossing


def _placement(element, part, position, rotation) -> Placement:
    return Placement(element, record(part).element_pose(pose_from_type1([*position.tolist(), *rotation.reshape(-1).tolist()])))


class _Answer:
    def __init__(self, limits, brought=False):
        self.limits, self.brought, self.look = limits, brought, {"count": 0, "list": []}
        self.loose = {"question": lying.ASK, "ask": 0, "look": 0, "ask_list": [], "look_list": [], "all_read": True, "complete": True}
        self.unmeasured = 0
        self.reached = "The overlaps were not measured, and how the parts hold together was not looked at"
        self.ok, self.parts, self.overlaps, self.possible, self.cut = True, 0, 0, 0, False
        self.only_doubts, self.notes = True, []
        self.reasons, self.unknown_parts, self.tight = [], [], {}
        self.groups = {"count": 0, "sizes": [], "list": []}
        self.timing = {}
        self._start = self._last = time.perf_counter()

    def lap(self, name):
        now = time.perf_counter()
        self.timing[name] = round((now - self._last) * 1000, 1)
        self._last = now

    def room(self) -> bool:
        return self.limits["reasons"] is None or len(self.reasons) < self.limits["reasons"]

    def add(self, code, detail, lines, sure=True):
        self.ok = False
        self.only_doubts &= not sure
        # the groups, and what was not measured, are one line each and always worth saying
        if self.room() or code in ("separate_groups", "not_measured", "not_finished"):
            self.reasons.append({"code": code, "detail": detail, "lines": list(lines)[:self.limits["listed"]], "sure": sure})
        else:
            self.cut = True

    def unfinished(self):
        """The time for the answer is over: what is known stays, and it is no pass."""
        self.groups = {"count": 0, "touching": 0, "sizes": [], "list": []}
        self.loose = {**self.loose, "complete": False}
        self.add("not_finished", f"The check could not be finished in the time given, so this is not a pass. {self.reached}. "
                 "A smaller part of the model can be checked by itself.", [], sure=False)

    def stop(self, code, detail) -> dict:
        self.reasons.append({"code": code, "detail": detail, "lines": [], "sure": True})
        self.ok = self.only_doubts = False
        return self.done()

    def done(self) -> dict:
        if self.cut:
            self.reasons.append({"code": "more", "detail": "There are more problems; fix the ones above first.", "lines": [], "sure": not self.only_doubts})
        self.timing["total"] = round((time.perf_counter() - self._start) * 1000, 1)
        verdict = "passed" if self.ok else "doubtful" if self.only_doubts else "failed"
        milder = {"brought": True, "look": self.look, "loose": self.loose, "unmeasured": self.unmeasured} if self.brought else {}
        return {**milder, "ok": self.ok, "verdict": verdict, "possible_overlaps": self.possible, "notes": self.notes, "parts": self.parts, "reasons": self.reasons, "overlaps": self.overlaps,
                "groups": self.groups, "unknown_parts": self.unknown_parts, "tight_joints": self.tight,
                "not_checked": NOT_CHECKED, "timing_ms": self.timing}


def _some(lines, most=5) -> str:
    lines = list(dict.fromkeys(lines))
    s = ", ".join(map(str, lines[:most]))
    return s + (f" and {len(lines) - most:,} more" if len(lines) > most else "")


def _number(v: float) -> str:
    return f"{round(float(v), 1) + 0.0:g}"


def _overlap_text(placed, bodies, i, j, finding, move) -> str:
    a, b = placed[i], placed[j]
    text = f"{a.where()} overlaps {b.where()}"
    if not finding.sure:
        return (text + f", by at most {_number(DOUBT + SETBACK)} LDU (0.4 mm). This may only be the rounding of the file, "
                "or two parts really pressed into each other; the check cannot tell.")
    if not finding.joined:
        return text + ". Move one of them so that they only meet at studs, pins, clips or other joints."
    deep = finding.depth
    text += f". They are joined there, but one is pushed {'at least' if deep >= 2.5 else 'about'} {_number(deep)} LDU into the other"
    if move is None:
        return text + "."
    move = bodies[i].rotation @ move
    size = [float(np.prod(x.collider.hi - x.collider.lo)) for x in (bodies[i], bodies[j])]
    mover = b
    if size[0] < size[1]:  # the smaller one is the easier one to move
        mover, move = a, -move
    return (text + f". These two fit when {mover.where()} slides {_number(np.linalg.norm(move))} LDU along the joint "
            f"(x {_number(move[0])}, y {_number(move[1])}, z {_number(move[2])}); the other parts around it were not looked at.")


def _groups(n, pairs) -> list[list[int]]:
    """The groups of the numbers below n that the pairs join, largest first."""
    parent = list(range(n))

    def top(k):
        while parent[k] != k:
            parent[k] = k = parent[parent[k]]
        return k

    for i, j in pairs:
        parent[top(i)] = top(j)
    members: dict[int, list[int]] = {}
    for k in range(n):
        members.setdefault(top(k), []).append(k)
    return sorted(members.values(), key=lambda g: (-len(g), g[0]))
