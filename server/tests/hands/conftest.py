import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT))
FIX = Path(__file__).parent / "fixtures"
BUILDS = sorted(f.stem for f in FIX.glob("*.json"))


def recording(name):
    return json.loads((FIX / f"{name}.json").read_text())


def ops_of(name):
    return recording(name)["ops"]


_full = {}


def full_run(name):
    """(state, results, log) of one uninterrupted run; run once per test session."""
    from hands import Draft, Limits
    if name not in _full:
        d = Draft(Limits(ops_per_call=1000, seconds=900))
        out = d.run(ops_of(name))
        _full[name] = (d.dumps(), d.ldr(), out)
    return _full[name]


@pytest.fixture
def roomy():
    from hands import Limits
    return Limits(ops_per_call=1000, seconds=900)
