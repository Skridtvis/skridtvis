"""The ops: what a caller may ask of the hands, as JSON. The format is in OPS.md. Every argument is checked here, so
the kit only ever sees clean values, and a wrong one is refused with a sentence that says what to send instead."""
from __future__ import annotations

import math
from functools import lru_cache

from .engine import Hands

COLOUR = "light_bluish_gray"
SIDES = ("up", "down", "front", "back", "left", "right")


def _show(v):
    s = repr(v)
    return s if len(s) <= 60 else s[:57] + "..."


def number(lo=-1e5, hi=1e5):
    def f(v):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
            raise ValueError(f"must be a number from {lo:g} to {hi:g}, not {_show(v)}")
        return int(v) if isinstance(v, float) and v.is_integer() and abs(v) < 1e9 else v
    return f


def real(lo=-1e5, hi=1e5):
    """As number(), kept exactly as sent (a whole number is not made an int)."""
    check = number(lo, hi)

    def f(v):
        check(v)
        return v
    return f


def whole(lo, hi, clamp=False):
    def f(v):
        v = number()(v)
        if not isinstance(v, int):
            raise ValueError(f"must be a whole number, not {_show(v)}")
        if clamp and v > hi:
            return hi
        if not lo <= v <= hi:
            raise ValueError(f"must be a whole number from {lo} to {hi}, not {v}")
        return v
    return f


def yes_no(v):
    if not isinstance(v, bool):
        raise ValueError(f"must be true or false, not {_show(v)}")
    return v


def listing(item, most, least=1):
    def f(v):
        if not isinstance(v, (list, tuple)) or not least <= len(v) <= most:
            raise ValueError(f"must be a list of {least} to {most} values, not {_show(v)}")
        return [item(x) for x in v]
    return f


def point(v):
    if not isinstance(v, (list, tuple)) or len(v) != 3:
        raise ValueError(f"must be three numbers [x, y, h], not {_show(v)}")
    return tuple(real()(x) for x in v)


def direction(v):
    if not isinstance(v, (list, tuple)) or len(v) != 3:
        raise ValueError(f"must be a direction [x, y, up], not {_show(v)}")
    v = tuple(real()(x) for x in v)
    if not math.sqrt(sum(x * x for x in v)) > 1e-9:
        raise ValueError("a direction must not be [0, 0, 0]")
    return v


def side_or_direction(v):
    if isinstance(v, str):
        if v not in SIDES:
            raise ValueError(f"must be one of {', '.join(SIDES)} or a direction [x, y, up], not {_show(v)}")
        return v
    return direction(v)


def sides(v):
    if not isinstance(v, dict) or not v:
        raise ValueError('must be an object like {"up": [0, 0, 1]}')
    for k in v:
        if k not in SIDES:
            raise ValueError(f"does not know the side {_show(k)}; a part has {', '.join(SIDES)}")
    return {k: direction(x) for k, x in v.items()}


def text(v):
    if not isinstance(v, str) or not 0 < len(v) <= 64:
        raise ValueError(f"must be a text of 1 to 64 characters, not {_show(v)}")
    return v


def new_name(v):
    v = text(v)
    if v.startswith("_") or not v.isprintable():
        raise ValueError("must not begin with _ or hold control characters")
    return v


def hosts(v):
    return text(v) if isinstance(v, str) else listing(text, 200)(v)


def pair_hosts(v):
    """One host for both sides, or [left, right]."""
    return text(v) if isinstance(v, str) else tuple(listing(text, 2, 2)(v))


def colour(v):
    if isinstance(v, str):
        return text(v)
    return whole(0, 0x2FFFFFF)(v)


@lru_cache(maxsize=1)
def _kinds():
    from bricklayer.ldraw.partdata import all_connector_types
    return frozenset(all_connector_types())


def kinds(v):
    v = [v] if isinstance(v, str) else listing(text, 40)(v)
    for k in v:
        if k not in _kinds():
            raise ValueError(f"does not know the connector kind {_show(k)}; there are {', '.join(sorted(_kinds()))}")
    return v


def part_or_pair(v):
    if isinstance(v, str):
        return text(v)
    if isinstance(v, (list, tuple)) and len(v) == 2:
        return text(v[0]), colour(v[1])
    raise ValueError(f"must be a part id or [part id, colour], not {_show(v)}")


def picks(v):
    return listing(whole(0, 999), 40)(v) if isinstance(v, (list, tuple)) else whole(0, 999)(v)


STEP = number(1, 360)
SLIDES = listing(real(-100, 100), 64)
SEARCH = {  # the options of attach that the other searching ops share
    "src": kinds, "host_types": kinds, "step": STEP, "slides": SLIDES, "radius": real(0, 500),
}
ATTACH = {
    **SEARCH, "flips": listing(yes_no, 2), "w_aim": real(0, 1000), "tries": whole(1, 900, clamp=True),
    "max_err": real(0, 1e5), "must": sides, "must_deg": real(0, 180),
}

# op -> (arguments it needs, arguments it may have). Names mirror the kit's Python calls one to one.
OPS = {
    "base": ({"part": text}, {"colour": colour, "at": point, "rot": whole(-1000, 1000), "name": new_name}),
    "put": ({"part": text, "at": point}, {"colour": colour, "rot": whole(-1000, 1000), "name": new_name}),
    "turn": ({"part": text, "up": side_or_direction, "front": side_or_direction, "at": point},
             {"colour": colour, "name": new_name}),
    "pose": ({"part": text, "up": side_or_direction, "front": side_or_direction, "centre": point},
             {"colour": colour, "name": new_name}),
    "stack": ({"part": text, "on": text},
              {"colour": colour, "dx": real(), "dy": real(), "dh": real(), "rot": whole(-1000, 1000), "name": new_name,
               "center": yes_no}),
    "attach": ({"part": text}, {**ATTACH, "colour": colour, "on": hosts, "near": point, "aim": sides, "name": new_name,
                                "swings": listing(real(-180, 180), 64), "src_pick": picks}),
    "attach_pair": ({"part": text}, {**ATTACH, "colour": colour, "on": pair_hosts, "near": point, "aim": sides,
                                     "name": new_name, "axis_x": real(), "mirror_part": text}),
    "standoff": ({"on": text, "near": point}, {"n": whole(1, 12, clamp=True), "colour": colour, "part": text,
                                               "name": new_name, "radius": real(0, 500)}),
    "reach": ({"part": text, "via": listing(part_or_pair, 12)},
              {**SEARCH, "colour": colour, "on": hosts, "near": point, "aim": sides, "via_colour": colour,
               "n_first": whole(1, 60, clamp=True), "name": new_name, "via_src": kinds, "via_step": STEP}),
    "chain": ({"parts": listing(part_or_pair, 12)},
              {"on": hosts, "near": point, "aim": sides, "beam": whole(1, 48, clamp=True),
               "per": whole(1, 120, clamp=True), "radius": real(0, 500), "name": new_name, "must": sides,
               "slides": SLIDES, "step": STEP}),
    "remove": ({"name": text}, {}),
}
STARTS = ("base", "put", "turn", "pose")  # what can place a part on nothing


def checked(op):
    """(kind, clean arguments). Raises ValueError with a sentence a caller can act on."""
    if not isinstance(op, dict):
        raise ValueError('each op is an object with an "op" key')
    kind = op.get("op")
    if not isinstance(kind, str) or kind not in OPS:
        raise ValueError(f"unknown op {_show(kind)}; known: {', '.join(OPS)}")
    need, may = OPS[kind]
    for k in need:
        if op.get(k) is None:
            raise ValueError(f"{kind} needs {k!r}")
    extra = set(op) - set(need) - set(may) - {"op"}
    if extra:
        raise ValueError(f"{kind} does not take {', '.join(sorted(map(str, extra)))}")
    args = {}
    for k, v in op.items():
        if k == "op" or v is None:
            continue
        try:
            args[k] = (need.get(k) or may[k])(v)
        except ValueError as e:
            raise ValueError(f"{kind}: {k} {e}") from None
    return kind, args


def run_op(r: Hands, op) -> list[str]:
    """Carry out one op. Returns the names it placed (or took off). Raises when it is refused; what a refused op left
    behind in `r` is the caller's to clear (Draft does)."""
    kind, a = checked(op)
    if kind not in STARTS and not r.m.names:
        raise ValueError("there is no part yet: the first part starts the model, with put, turn or pose"
                         if kind != "remove" else "there is no part to remove")
    col = a.pop("colour", "white" if kind == "standoff" else COLOUR)
    name = a.pop("name", None)
    if kind == "remove":
        r.remove(name)
        return [name]
    if name is not None and any(n in r.m.names for n in ((name + "_L", name + "_R") if kind == "attach_pair" else (name,))):
        raise ValueError(f"a part named {name!r} already exists")
    if kind == "base":
        n = r.base(a["part"], col, at=a.get("at", (0, 0, 0)), rot=a.get("rot", 0), name=name)
        r.log[-1] += below(r, n, a.get("at", (0, 0, 0))[2])
        return [n]
    if kind == "put":
        n = r.put(a["part"], col, *a["at"], rot=a.get("rot", 0), name=name)
        r.log.append(f"{n}: put at {a['at']}{below(r, n, a['at'][2])}")
        return [n]
    if kind in ("turn", "pose"):
        _square(a["up"], a["front"])
        if kind == "turn":
            n = r.turn(a["part"], col, a["up"], a["front"], *a["at"], name=name)
            r.log.append(f"{n}: turned, at {a['at']}")
        else:
            n = r.pose(a["part"], col, a["up"], a["front"], a["centre"], name=name)
            r.log.append(f"{n}: posed, centre at {a['centre']}")
        return [n]
    part = a.pop("part", None)
    if kind == "stack":
        return [r.stack(part, col, a.pop("on"), name=name, **a)]
    if kind == "attach":
        return [r.attach(part, col, name=name, **a)]
    if kind == "attach_pair":
        return list(r.attach_pair(part, col, name=name, **a))
    if kind == "standoff":
        before = len(r.m.placements)
        r.standoff(a.pop("on"), a.pop("near"), col=col, part=part or "6141", name=name, **a)
        return [r.m.name_of(p) for p in r.m.placements[before:]]
    if kind == "reach":
        return list(r.reach(part, col, via_col=a.pop("via_colour", None), name=name, **a))
    if kind == "chain":
        return r.chain(a.pop("parts"), name=name, **a)
    raise AssertionError(kind)


def below(r, name, h):
    """What put and base add to their line when a part reaches lower than the h given: that is the underside of its grid cell, so of its studs and
    stud holes. An upside-down slope without stud holes (32803), a baseplate or a ball at the side reaches below it."""
    low = float(r.m.named(name).bounding_box[0].z) * 3
    n = round(h - low, 1)
    return f"; it reaches {n:g} plate{'' if n == 1 else 's'} below that, down to h {round(low, 1) + 0.:g}" if h - low > .3 else ""


def _square(up, front):
    import slicekit
    if 1 - abs(sum(p * q for p, q in zip(slicekit.vec(up), slicekit.vec(front)))) < 1e-9:
        raise ValueError("up and front lie on one line; they must point in two different directions")


def reason(e: Exception) -> str:
    """Why an op was refused, as a sentence for the caller."""
    if isinstance(e, KeyError):
        return str(e.args[0]) if e.args else "unknown name"
    if isinstance(e, ValueError):
        return str(e)
    if isinstance(e, TypeError) and "interpreted as an integer" in str(e):
        return "step must be a whole number of degrees for a ball joint"
    return f"the op could not be carried out ({type(e).__name__}: {str(e)[:200]})"
