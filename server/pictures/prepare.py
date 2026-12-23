"""python -m pictures.prepare: compile the renderer and make the shapes of the common parts (warm_parts.txt) ahead of time."""
from pathlib import Path

from . import cache
from .draw import renderer


def main():
    r = renderer()
    r.colours()
    ids = [w for line in (Path(__file__).parent / "warm_parts.txt").read_text().splitlines()
           if not line.startswith("#") for w in line.split()]
    known = [f"{i}.dat" for i in ids if r.find(f"{i}.dat")]
    for part in known:
        r.ensure(part)
    cache.keep()
    print(f"shapes of {len(known)} of {len(ids)} parts are ready")


if __name__ == "__main__":
    main()
