"""The supplier slot of the sourceable mode.

There is no default supplier. A user (or a supplier) writes a plug: a small Python file with one
function, and a config file that names it. Until a config is in place the sourceable mode refuses with
`no_supply_check`. No plug is in this package.

Config file: $MODEL_SKILLS_CONFIG/supplier.json (default ~/.config/model-skills/supplier.json):

    {"name": "my-supplier", "plug": "/path/to/my_plug.py", "options": {...}}

The plug file defines:

    def check(lines, options):
        # lines: [{"part": LDraw part id, "colour": LDraw colour code, "qty": int}, ...]
        # return one answer per line, in the same order:
        # [{"verdict": "sure" | "limited" | "not_sure" | "unknown", "qty_sure": int or None,
        #   "as_of": "ISO date and time of the supply reading", "reason": "short text"}, ...]
        # raise ConnectionError (or OSError) when the supplier cannot be reached.

"sure" means the supplier promises the whole quantity within its stated time. Anything else, or a
smaller qty_sure, flags the line `supply_unsure`. A plug carries its own address, keys and terms.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from dataclasses import dataclass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

VERDICTS = ("sure", "limited", "not_sure", "unknown")


class SupplyUnavailable(Exception):
    pass


@dataclass
class SupplyAnswer:
    verdict: str
    qty_sure: int | None
    as_of: str | None
    reason: str = ""


class Supplier:
    def __init__(self, name: str, fn, options: dict | None = None):
        self.name, self._fn, self.options = name, fn, options or {}

    def check(self, lines: list[dict]) -> list[SupplyAnswer]:
        try:
            raw = self._fn(lines, self.options)
        except (ConnectionError, OSError, TimeoutError) as e:
            raise SupplyUnavailable(str(e)) from e
        if not isinstance(raw, list) or len(raw) != len(lines):
            raise SupplyUnavailable("the plug did not return one answer per line")
        out = []
        for a in raw:
            v = a.get("verdict", "unknown")
            if v not in VERDICTS:
                v = "unknown"
            out.append(SupplyAnswer(v, a.get("qty_sure"), a.get("as_of"), a.get("reason", "")))
        return out


def config_path() -> str:
    return os.path.join(common.config_dir(), "supplier.json")


def load_plug(path: str):
    spec = importlib.util.spec_from_file_location("model_skills_supply_plug", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if not hasattr(mod, "check"):
        raise ValueError("plug %s has no check(lines, options) function" % path)
    return mod.check


def configured(path: str | None = None) -> Supplier | None:
    """The configured supplier, or None when there is none. There is no default."""
    path = path or config_path()
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    if not cfg.get("plug"):
        return None
    plug = os.path.expanduser(cfg["plug"])
    if not os.path.isabs(plug):
        plug = os.path.join(os.path.dirname(path), plug)
    return Supplier(cfg.get("name", os.path.basename(plug)), load_plug(plug), cfg.get("options"))
