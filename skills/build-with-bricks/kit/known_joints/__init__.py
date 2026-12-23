"""known_joints: the joints that the part data and the drawings do not show, in one list. The kit's check (checks/) and the building tools' check
both read it, so that they cannot say different things about the same place.

  known.py             places where the part data or the drawings are known to be wrong: a stick in its base, a hose, gears that mesh, a stud under a wedge
  assemblies.py        parts that hold each other although no connector says so (library_joints.json, and places that official sets share)
  joints.py, overlap.py  how deep two parts overlap, where, and whether a joint accounts for all of it
  confirmed.py         places that hold in real parts, for exactly the parts and measures named there
  brought.py           the milder answer for a model that a person brings: which overlaps still fail, and how they are measured
  loose.py             its loose parts: which are places to look at, and which nothing holds
  habits.py            two habits of its files, read as they are meant: a set number before a known part, a rounded turn

  kind(a, b)           what accounts for the overlap of two placed parts, in words, or None: then it is an overlap
  holding(parts)       pairs that hold each other although no connector pair says so
  confirmed(parts, i, j)  the same as kind, for a place that only counts with the parts round it"""
import figure_joints  # noqa: F401  (first: it mends the part data before a part is read)

from .assemblies import assembled
from .confirmed import CONFIRMED, confirmed
from .joints import kind, missed

__all__ = ["CONFIRMED", "confirmed", "holding", "kind"]


def holding(placements) -> set[tuple[int, int]]:
    """Index pairs of parts that hold each other although BrickWright's connectors do not meet there."""
    return {*missed(placements), *assembled(placements)}
