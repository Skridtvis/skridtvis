# SPDX-License-Identifier: Apache-2.0
"""Loaders for tables a user builds with the mining tools in `tools/`. The tables are data (CC BY-SA 4.0, like the
connection rows) and live in `skridtvis/data/` when present; a copy without them reads empty tables, and every rule that
needs one is then off (it never guesses a value)."""
import functools
import json
import os

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


@functools.lru_cache(maxsize=None)
def _load(name):
    path = os.path.join(DATA, name)
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def hub_sets():
    """{rim: (share, placements, sets)}: how much of a rim's hub an axle covers, per rim the table names ({} when
    there is no table)."""
    d = _load("hub-sets.json")
    if not d:
        return {}
    return {k: (v["share"], v["placements"], v["sets"]) for k, v in d["rims"].items()}


def hub_default():
    """(share, evidence in words) for a wheel the table does not name; (None, None) when there is no table."""
    d = _load("hub-sets.json")
    if not d:
        return None, None
    return d["default_share"], d["default_evidence"]
