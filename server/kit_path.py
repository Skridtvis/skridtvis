"""Where the kit is. The server has no kit of its own: it reads the one of the skill, so that the skill and the server cannot say different things.

Looked for in this order: the folder named in KIT_DIR; a folder `kit` beside this file (as in a container, see context.sh);
`skills/build-with-bricks/kit` in this folder or in one above it, which is where it lies in the repository."""
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent


def find() -> Path:
    given = os.environ.get("KIT_DIR")
    places = [Path(given).expanduser()] if given else [HERE / "kit", *(p / "skills" / "build-with-bricks" / "kit" for p in (HERE, *HERE.parents))]
    for p in places:
        if (p / "robot.py").is_file() and (p / "known_joints").is_dir():
            return p.resolve()
    raise SystemExit(f"The kit of the skill was not found at {places[0]}" + ("" if given else " nor in skills/build-with-bricks/kit of the repository")
                     + ". Get the whole repository, or name the folder in KIT_DIR.")


KIT = find()
