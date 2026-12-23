"""draw(): a model as a picture, with the kit's own renderer (kit/render/)."""
from __future__ import annotations

import contextlib
import fcntl
import importlib
import io
import os
import sys
import tempfile
from functools import lru_cache

import numpy as np
from PIL import Image

from check.ldraw import read
from kit_path import KIT

from . import cache

RENDER = str(KIT / "render")
if RENDER not in sys.path:
    sys.path.append(RENDER)  # last: only render.py and rast_name.py are taken from there

# (turn, tilt) in degrees. The front of a model is -y in the hands' words, -z in LDraw. Left is -x and right is +x, as seen from the front.
VIEWS = {"iso": (45, 30), "iso_left": (-45, 30), "iso_back": (225, 30), "front": (0, 8), "back": (180, 8),
         "right": (-90, 8), "left": (90, 8), "top": (0, 90)}
BACKGROUND = (206, 219, 232)  # the renderer's own
MAX_BYTES = 90_000            # as base64 this is 120,000 characters; an answer must stay under 150,000
PLAIN = 71                    # light bluish grey, for a part that was given no colour of its own
PROBE = 1200                  # pixels the first, rough pass may be wide


class NoPictures(RuntimeError):
    """This server cannot draw: no parts library, or the renderer could not be compiled."""


@lru_cache(maxsize=1)
def renderer():
    """The kit's renderer. Several workers may start at once; the first one compiles, the others wait."""
    cache = os.environ.get("KIT_CACHE")
    if not cache:
        raise NoPictures("no folder is set for the picture cache")
    os.makedirs(cache, exist_ok=True)
    with open(os.path.join(cache, ".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            mod = importlib.import_module("render")
            mod.colours()
        except SystemExit as e:  # what render.py does when the library or a compiler is missing
            sys.modules.pop("render", None)
            raise NoPictures(str(e)) from None
    return mod


@lru_cache(maxsize=1)
def _palette():
    codes = {c: rgba[:3] for c, rgba in renderer()._table().items() if 0 <= c < 1024 and rgba[3] == 1}
    return list(codes), np.array(list(codes.values()), dtype=int)


def _colour(field: str) -> int:
    """An LDraw colour the renderer knows. A direct colour (0x2RRGGBB) becomes the nearest one in the table."""
    code = int(field, 16 if field.lower().startswith("0x") else 10)
    if code >= 0x2000000:
        rgb = [(code >> s) & 255 for s in (16, 8, 0)]
        codes, table = _palette()
        return codes[int(((table - rgb) ** 2).sum(axis=1).argmin())]
    return code


def _flat(text: str, most: int):
    """(part lines, parts left out, middle points). Only known part ids and numbers go on from here."""
    model = read(text, most)
    if model.count > most:
        raise ValueError(f"The model has {model.count:,} parts; a picture can show at most {most:,}.")
    if not model.placed:
        raise ValueError("There are no parts to draw.")
    source = text.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n").split("\n")  # as the check counts lines

    @lru_cache(maxsize=None)
    def at(line):
        return _colour(source[line - 1].split(None, 2)[1])

    out = []
    for p in model.placed:
        colour = next((c for c in map(at, (p.line, *reversed(p.via))) if c not in (16, 24)), PLAIN)
        numbers = " ".join(f"{float(v):.6g}" for v in (*p.position, *p.rotation.reshape(-1)))
        out.append(f"1 {colour} {numbers} {p.part}.dat")
    left_out = len(model.problems) + sum(len(v) for v in model.unknown.values())
    return out, left_out, np.array([p.position for p in model.placed])


def draw(text: str, view: str = "iso", size: int = 640, most: int = 3000, kinds: int = 130, cache_bytes: int = 400 << 20,
         make_seconds: float = 10.0) -> dict:
    """`most` parts, of at most `kinds` different ones; `cache_bytes` is what the shapes may take on disk, and one picture
    may use half of it; `make_seconds` is for making the shapes that are missing.
    {"data": bytes, "mime", "parts", "left_out": lines that could not be read, "no_shape": parts without a drawing}."""
    if view not in VIEWS:
        raise ValueError(f"view is one of {', '.join(VIEWS)}")
    mod = renderer()
    lines, left_out, where = _flat(text, most)
    parts = sorted({l.split()[-1] for l in lines})
    if len(parts) > kinds:
        raise ValueError(f"The model has {len(parts):,} different parts; a picture can show at most {kinds:,}. "
                         "Draw the model in portions: send some of its lines of model text at a time.")
    no_shape = [p for p in parts if not mod.find(p)]
    turn, tilt = VIEWS[view]
    # the buffer grows with the model's reach, so the reach decides how fine the first pass is
    reach = float(np.linalg.norm(where.max(axis=0) - where.min(axis=0))) + 2000
    rough = min(4.0, PROBE * 20 / reach)
    cache.trim(cache_bytes)  # a worker that was stopped may have left half a shape, or the limit was higher
    with cache.ready(mod, parts, cache_bytes // 2, cache_bytes, make_seconds):
        im = _rendered(mod, lines, size, rough, turn, tilt)
    if len(mod._files) > 2000:  # parsed library files; the triangle cache on disk is what counts
        mod._files.clear()
    im.thumbnail((size, size), Image.LANCZOS)
    page = Image.new("RGB", (size, size), BACKGROUND)
    page.paste(im, ((size - im.width) // 2, (size - im.height) // 2))
    data, mime = _small(page)
    return {"data": data, "mime": mime, "parts": len(lines), "left_out": left_out, "no_shape": no_shape}


def _rendered(mod, lines, size, rough, turn, tilt):
    """The picture as the renderer gives it."""
    with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
        model, out = os.path.join(d, "m.ldr"), os.path.join(d, "m.png")
        with open(model, "w") as f:
            f.write("\n".join(lines) + "\n")
        frame = mod.render(model, out, pps=rough, ss=1, az=turn, el=tilt)
        if frame:
            scale = size / max(frame["w"], frame["h"]) * 0.98
            if min(frame["w"], frame["h"]) * scale < 2:
                raise ValueError("The parts lie so far apart that a picture would show nothing.")
            fine = rough * scale
            frame = mod.render(model, out, pps=fine, ss=2, az=turn, el=tilt)
        if not frame:
            raise RuntimeError("the renderer wrote no picture")
        with Image.open(out) as im:
            return im.convert("RGB")


def _small(im):
    b = io.BytesIO()
    im.save(b, "PNG", optimize=True)
    if b.tell() <= MAX_BYTES:
        return b.getvalue(), "image/png"
    for quality in (90, 80, 70, 55, 40, 25, 10):
        b = io.BytesIO()
        im.save(b, "JPEG", quality=quality, optimize=True)
        if b.tell() <= MAX_BYTES:
            break
    return b.getvalue(), "image/jpeg"
