"""Whole recorded models: the verdict stays what it was."""
from pathlib import Path

import pytest

from check import check

MODELS = Path(__file__).parent / "models"


@pytest.mark.parametrize("name,parts,overlaps,groups", [
    ("rooster", 171, 0, 1),
    ("crab", 41, 0, 1),
])
def test_recorded_models(name, parts, overlaps, groups):
    r = check((MODELS / f"{name}.ldr").read_text())
    assert (r["parts"], r["overlaps"], r["groups"]["count"]) == (parts, overlaps, groups)
    assert r["ok"] == (overlaps == 0 and groups == 1 and not r["unknown_parts"])
