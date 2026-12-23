"""What the building modes share: places on disk, the LDraw colour table, the LDraw
library index, our own colour allow list, and reading a model or a parts list.

Nothing here touches the network.
"""
from __future__ import annotations

import csv
import io
import json
import math
import os
import re
import xml.etree.ElementTree as ET
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
COLOURS_FREE = os.path.join(HERE, "colours-free.json")
CATEGORIES_DENY = os.path.join(HERE, "free-categories-deny.json")
EQUIVALENTS = os.path.join(HERE, "equivalents.json")

MODES = ("free", "produced", "sourceable")
DEFAULT_MODE = "produced"


def mode_name(name: str) -> str:
    """The mode as this kit spells it. "sourcable" means sourceable too."""
    return "sourceable" if name == "sourcable" else name


def cache_dir() -> str:
    """The user cache for downloaded data. Never inside the package."""
    d = os.environ.get("MODEL_SKILLS_CACHE") or os.path.join(
        os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "model-skills")
    return os.path.expanduser(d)


def config_dir() -> str:
    d = os.environ.get("MODEL_SKILLS_CONFIG") or os.path.join(
        os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "model-skills")
    return os.path.expanduser(d)


def ldraw_dir(explicit: str | None = None) -> str | None:
    d = explicit or os.environ.get("LDRAW_DIR") or os.path.expanduser("~/ldraw")
    d = os.path.expanduser(d)
    return d if os.path.isfile(os.path.join(d, "LDConfig.ldr")) else None


# ------------------------------------------------------------------ LDraw colours
_COLOUR = re.compile(r"^0\s+!COLOUR\s+(\S+)\s+CODE\s+(\d+)\s+VALUE\s+#([0-9A-Fa-f]{6})(.*)$")
_LEGOID = re.compile(r"LEGOID\s+(\d+(?:\s*/\s*\d+)*)\s*-\s*(.+?)\s*$")  # "298 / 336 - ..." lists several
_SECTION = re.compile(r"^0\s+//\s+LDraw\s+(.+?)\s+Colou?rs\s*$")


def read_ldconfig(path: str) -> dict[int, dict]:
    """{code: {name, rgb, section, lego_id, lego_name, finish}} from an LDConfig.ldr file."""
    out, section, lego = {}, "", None
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.rstrip("\n")
            m = _SECTION.match(line)
            if m:
                section = m.group(1)
                continue
            m = _LEGOID.search(line) if line.startswith("0 ") and "//" in line else None
            if m:
                ids = [int(x) for x in re.findall(r"\d+", m.group(1))]
                lego = (ids[0], m.group(2), ids)
                continue
            m = _COLOUR.match(line)
            if m:
                code = int(m.group(2))
                rest = m.group(4)
                finish = next((w for w in ("CHROME", "PEARLESCENT", "METAL", "RUBBER", "MATTE_METALLIC")
                               if w in rest.split()), "GLITTER" if "GLITTER" in rest else
                              "SPECKLE" if "SPECKLE" in rest else "")
                out[code] = {"name": m.group(1), "rgb": m.group(3).upper(), "section": section,
                             "lego_id": lego[0] if lego else None, "lego_name": lego[1] if lego else None,
                             "lego_ids": lego[2] if lego else [],
                             "finish": finish, "alpha": "ALPHA" in rest}
                lego = None
            elif not line.startswith("0 //"):
                lego = None
    return out


def load_free_colours() -> dict:
    with open(COLOURS_FREE, encoding="utf-8") as f:
        return json.load(f)


def free_codes() -> dict[int, dict]:
    """Our allow list: {LDraw code: entry} for every colour in the 'in' list."""
    d = load_free_colours()
    return {int(e["ldraw"]): e for e in d["colours"] if e.get("free")}


def colour_entry(code: int) -> dict | None:
    for e in load_free_colours()["colours"]:
        if int(e["ldraw"]) == int(code):
            return e
    return None


def colour_label(code: int, ldconfig: dict | None = None) -> str:
    """LDraw's name with the LEGO and LDraw numbers (an unknown one says so)."""
    e = colour_entry(code)
    if e:
        lego = e.get("lego_id")
        return "%s (LEGO %s, LDraw %d)" % (e["ldraw_name"].replace("_", " "), lego if lego is not None else "unknown", code)
    if ldconfig and code in ldconfig:
        c = ldconfig[code]
        return "%s (LEGO %s, LDraw %d)" % (
            c["name"].replace("_", " "), c["lego_id"] if c["lego_id"] is not None else "unknown", code)
    return "colour %d (LEGO unknown, LDraw %d)" % (code, code)


def _lab(rgb: str):
    r, g, b = (int(rgb[i:i + 2], 16) / 255.0 for i in (0, 2, 4))

    def lin(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = lin(r), lin(g), lin(b)
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883

    def f(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def colour_distance(rgb1: str, rgb2: str) -> float:
    a, b = _lab(rgb1), _lab(rgb2)
    return math.sqrt(sum((p - q) ** 2 for p, q in zip(a, b)))


def nearest_colours(code: int, candidates, rgb_of: dict[int, str], n: int = 3, last=()) -> list[tuple[int, float]]:
    """Candidates sorted by colour distance to `code` (CIE Lab, D65). Transparent and solid are
    kept apart: a solid colour is never offered for a transparent one, and the other way round. Those in `last` come behind
    all others, however near."""
    src = rgb_of.get(code)
    if not src:
        return []
    trans = _is_trans(code)
    scored = []
    for c in candidates:
        if c == code or c not in rgb_of or _is_trans(c) != trans:
            continue
        scored.append((c, round(colour_distance(src, rgb_of[c]), 1)))
    if not scored:  # none of the same kind: offer the other kind, and say so
        for c in candidates:
            if c != code and c in rgb_of:
                scored.append((c, round(colour_distance(src, rgb_of[c]), 1)))
    scored.sort(key=lambda t: (t[0] in last, t[1], t[0]))
    return scored[:n]


_TRANS_CACHE: dict[int, bool] = {}


def _is_trans(code: int) -> bool:
    if not _TRANS_CACHE:
        for e in load_free_colours()["colours"]:
            _TRANS_CACHE[int(e["ldraw"])] = bool(e.get("transparent"))
    return _TRANS_CACHE.get(int(code), False)


# ------------------------------------------------------------------ LDraw library
_ALIAS_LINE = re.compile(r"^1\s+16\s+0\s+0\s+0\s+1\s+0\s+0\s+0\s+1\s+0\s+0\s+0\s+1\s+(\S+?)(?:\.dat)?\s*$", re.I)


class Library:
    """A light index of the user's LDraw parts folder: which part ids exist, each part's title
    and category, and where an id is an alias or 'moved to' pointer. Headers are read lazily."""

    def __init__(self, root: str):
        self.root = root
        self.parts_dir = os.path.join(root, "parts")
        self.ids = {f[:-4].lower() for f in os.listdir(self.parts_dir) if f.lower().endswith(".dat")}
        self._hdr: dict[str, dict] = {}
        self._same: dict[str, list] | None = None

    def __contains__(self, pid: str) -> bool:
        return pid.lower() in self.ids

    def header(self, pid: str) -> dict:
        pid = pid.lower()
        if pid in self._hdr:
            return self._hdr[pid]
        h = {"title": "", "category": "", "alias_of": None, "moved_to": None, "rebrickable": []}
        path = os.path.join(self.parts_dir, pid + ".dat")
        if os.path.isfile(path):
            with open(path, encoding="utf-8", errors="replace") as f:
                first = True
                is_alias = False
                for i, line in enumerate(f):
                    s = line.strip()
                    if first:
                        h["title"] = s[2:].strip() if s.startswith("0 ") else s
                        first = False
                        t = h["title"]
                        m = re.match(r"^~Moved to\s+(\S+)", t)
                        if m:
                            h["moved_to"] = m.group(1).lower().removesuffix(".dat")
                        is_alias = t.startswith("=")
                        continue
                    if s.startswith("0 !LDRAW_ORG") and "Alias" in s:
                        is_alias = True
                    if s.startswith("0 !KEYWORDS"):  # "Rebrickable 98138pr0082": the number of this very (printed) part there
                        h["rebrickable"] += [n.lower() for n in re.findall(r"\brebrickable\s+([0-9a-z]+)", s, re.I)]
                    if s.startswith("0 !CATEGORY"):
                        h["category"] = s[len("0 !CATEGORY"):].strip()
                    m = _ALIAS_LINE.match(s)
                    if m and is_alias:
                        h["alias_of"] = m.group(1).lower()
                    if i > 40:
                        break
            if not h["category"]:
                w = h["title"].lstrip("~_=|").split()
                h["category"] = w[0] if w else ""
        self._hdr[pid] = h
        return h

    def same_shape(self, pid: str) -> list[str]:
        """The other numbers of the shape that `pid` draws: the files titled "=..." that point to the same drawn part, and that part
        itself. The first call reads the first line of every part file once."""
        if self._same is None:
            self._same = {}
            for p in sorted(self.ids):
                with open(os.path.join(self.parts_dir, p + ".dat"), "rb") as f:
                    alias = f.readline().startswith(b"0 =")
                if alias and self.canonical(p) != p:
                    self._same.setdefault(self.canonical(p), []).append(p)
        c = self.canonical(pid)
        return [p for p in [c] + self._same.get(c, []) if p != pid.lower()]

    def canonical(self, pid: str, depth: int = 0) -> str:
        """Follows 'moved to' and alias pointers to the part file that holds the shape."""
        h = self.header(pid)
        nxt = h["moved_to"] or h["alias_of"]
        if nxt and depth < 5 and nxt != pid.lower():
            return self.canonical(nxt, depth + 1)
        return pid.lower()


def load_category_deny() -> list[str]:
    with open(CATEGORIES_DENY, encoding="utf-8") as f:
        return [c.lower() for c in json.load(f)["deny"]]


# ------------------------------------------------------------------ model and list input
def norm_part(name: str) -> str:
    n = name.strip().replace("\\", "/").lower()
    n = n.split("/")[-1] if n.startswith("parts/") else n
    return n[:-4] if n.endswith(".dat") else n


def read_model(path: str) -> list[dict]:
    """Lines of a model: [{part, colour, qty}] from an .ldr or .mpd file. Sub-models of an MPD
    are expanded with their colour (16 = the colour of the line that places the sub-model).
    A part placed in colour 16 at the top level has no colour: it is kept with colour None."""
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    files: dict[str, list[str]] = {}
    order: list[str] = []
    cur = None
    for line in text.splitlines():
        s = line.strip()
        m = re.match(r"^0\s+FILE\s+(.+)$", s)
        if m:
            cur = m.group(1).strip().lower()
            files[cur] = []
            order.append(cur)
            continue
        if re.match(r"^0\s+NOFILE", s):
            cur = None
            continue
        if cur is None and not files:
            cur = "__main__"
            files[cur] = []
            order.append(cur)
        if cur is not None:
            files[cur].append(s)
    count: Counter = Counter()

    def walk(name: str, colour, depth: int):
        for s in files.get(name, []):
            t = s.split()
            if len(t) < 15 or t[0] != "1":
                continue
            c = int(t[1]) if t[1].isdigit() else None
            if c == 16 or c == 24:
                c = colour
            ref = " ".join(t[14:]).strip().lower()
            real = next((m[1] for m in (re.match(r"0 // BENT PART (\S+)", x) for x in files.get(ref, ())) if m), None)
            if real:  # one part, bent: its sub-file only draws it
                count[(real.lower(), c)] += 1
            elif ref in files and depth < 20:
                walk(ref, c, depth + 1)
            else:
                count[(norm_part(ref), c)] += 1
    walk(order[0] if order else "__main__", None, 0)
    return [{"part": p, "colour": c, "qty": q} for (p, c), q in sorted(count.items(), key=lambda t: (t[0][0], t[0][1] or -1))]


def read_list(path: str, ids: str = "ldraw", translator=None) -> list[dict]:
    """A parts list: CSV or TSV with columns part, colour (or color), qty (quantity), or a
    BrickLink XML wanted list (ITEMID, COLOR, MINQTY). `ids` says which numbering the file uses:
    'ldraw' (default) or 'bricklink'. BrickLink numbers are translated to LDraw with the number
    translator, which reads them from BrickLink's Studio on this machine; a line it cannot translate
    is kept with its original numbers and marked."""
    raw: list[dict] = []
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        text = f.read()
    if text.lstrip().startswith("<"):
        root = ET.fromstring(text)
        for item in root.iter("ITEM"):
            g = {c.tag.upper(): (c.text or "").strip() for c in item}
            if g.get("ITEMTYPE", "P") != "P":
                continue
            raw.append({"part": g.get("ITEMID", ""), "colour": g.get("COLOR") or None,
                        "qty": int(g.get("MINQTY") or g.get("QTY") or 1)})
        ids = "bricklink"
    else:
        dialect = "excel-tab" if "\t" in (text.splitlines() or [""])[0] else "excel"
        for r in csv.DictReader(io.StringIO(text), dialect=dialect):
            r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
            part = r.get("part") or r.get("part_num") or r.get("itemid") or r.get("design") or ""
            col = r.get("colour") or r.get("color") or r.get("color_id") or ""
            qty = r.get("qty") or r.get("quantity") or "1"
            if not part:
                continue
            raw.append({"part": part, "colour": col or None, "qty": int(float(qty))})
    out = []
    for r in raw:
        if ids == "bricklink":
            src = {"bricklink_part": r["part"], "bricklink_colour": r["colour"]}
            p = c = None
            if translator is not None:
                p = translator.part_to_ldraw(r["part"], "bricklink")
                c = translator.colour_to_ldraw(r["colour"], "bricklink") if r["colour"] is not None else None
            out.append({"part": p or r["part"].lower(), "colour": c, "qty": r["qty"], "source_ids": src,
                        "translated": bool(p) and (c is not None or r["colour"] is None)})
        else:
            out.append({"part": norm_part(r["part"]), "colour": int(r["colour"]) if r["colour"] not in (None, "") and str(r["colour"]).lstrip("-").isdigit() else None,
                        "qty": r["qty"]})
    return out


MODEL_FILES = (".ldr", ".mpd", ".dat", ".l3b")


def read_input(path: str, ids: str = "ldraw", translator=None) -> list[dict]:
    low = path.lower()
    if low.endswith(MODEL_FILES):
        return read_model(path)
    return read_list(path, ids=ids, translator=translator)
