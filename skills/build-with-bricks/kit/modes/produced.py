"""Produced mode data: build the index of (part, colour) pairs that were in an official LEGO set.

The package ships this script and no data. Each user downloads Rebrickable's public CSV files
(https://rebrickable.com/downloads/) into a cache outside the package and builds the index there.
Rebrickable's downloads page allows an automated download at most once a day and asks that
Rebrickable be acknowledged as the data source. This script keeps to both: it refuses to download
again within 24 hours of the last download, and every verdict built on the index names the source
and the snapshot date.

    ~/.build-with-bricks/python produced.py build            download (if the last one is older than a day) and build
    ~/.build-with-bricks/python produced.py build --offline  build from the newest download already in the cache
    ~/.build-with-bricks/python produced.py status           what is in the cache, and its date
    ~/.build-with-bricks/python produced.py check            run the validation pairs against the built index

Rules (what counts as "produced"):
- Pairs come from the part lists of set inventories only. Parts sold only outside sets (Pick a
  Brick, replacement part service, element catalogue) do not count: elements.csv is read only for
  the number translator and for one report line, never for pairs.
- Every Rebrickable set counts, whatever its theme, including part packs and service packs that
  LEGO sold under a set number: they are official sets with a set number and a box.
- Rebrickable's "Unused Parts Database Set" entries do NOT count: they collect parts that exist but were found in no
  set. The other entries of its theme "Database Sets" (prints of one set, trading cards and the like) still count.
- A minifigure that is packed inside a set puts its parts into that set. A minifigure inventory
  that belongs to no set inventory is left out.
- Spare parts in a set count: they are real parts packed in that colour.
- Shapes: M (mould variant) relations join one shape group and share colours. A print or a
  pattern (P, T) gives its colour to its plain base part, not the other way round. A (alternate)
  is NOT used to share colours: Rebrickable's "alternate" is wider than "same shape" (the 2 x 4
  brick 3001 is listed as alternate of a magnet brick), so it is used only to offer an alternate.
  R (left/right) and B (sub-part of an assembly) are not used.
- The index also keeps, for a part whose shape group adds colours, the colours it had under its own number ("own"; its
  prints and minifigure assemblies included), so that a check can say "passes as" the other mould (passes_as()).
- And the colours a part had only through its prints and patterns ("print_only"), so that a check can say that no set
  shows the plain part in them (printed_only()). For a plain torso the printed torso assemblies count as prints. For hips and legs an
  assembly does not say which of them is printed, and for arms and hands it says nothing of prints: there, none is noted.
- Colours: Rebrickable colour ids are mapped to LDraw codes by name (normalised), then by the
  overrides below, each with its reason. A Rebrickable colour with no LDraw code is listed as
  unmapped and its pairs are counted as unknown, never as "not produced".
- The index also keeps the last year in which each colour was in any set ("last_year", counted from the set inventories),
  so that offers can put colours no longer made behind current ones (not_current()). It says nothing about one part.
- Minifig parts: LDraw splits a minifigure into torso, arms, hands, hips and legs where
  Rebrickable lists assemblies. The colours of each component are read from the assembly ids
  and names.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import sys
import urllib.request
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

SOURCE = "Rebrickable (rebrickable.com/downloads)"
BASE_URL = "https://cdn.rebrickable.com/media/downloads/"
FILES = ["colors", "parts", "part_categories", "part_relationships", "elements", "sets", "themes",
         "inventories", "inventory_parts", "inventory_minifigs"]
USER_AGENT = "model-skills-produced-build/0.2 (open source; once a day at most)"
INDEX_NAME = "produced-index.json.gz"
BUILDER_VERSION = 4  # 2: the "Unused Parts" lists no longer count as sets; "own" colours kept. 3: "print_only" kept. 4: "last_year" kept
MIN_HOURS = 24
CURRENT_YEARS = 3  # a colour with no set this many years before the snapshot's year, or since, counts as no longer made

# Rebrickable colour id -> LDraw code(s), where a plain name match does not decide it.
OVERRIDES: dict[int, tuple[list[int], str]] = {
    89: ([89], "Royal Blue = LDraw 89 Blue_Violet (same id, name alias)"),
    112: ([112], "Medium Bluish Violet = LDraw 112 Medium_Violet (same id, name alias)"),
    1001: ([], "Medium Violet: its name matches LDraw 112, held by Rebrickable 112; RGB differs; unmapped"),
    1147: ([], "Blue Violet (2026): its name matches LDraw 89, held by Rebrickable 89; RGB far apart; unmapped"),
    125: ([125, 121], "Light Orange: same id 125 Spud_Orange and name match 121 Light_Orange; both"),
    179: ([315, 179], "Flat Silver: name match 315 Flat_Silver, and same id 179 Pearl_Silver with identical RGB; both"),
    69: ([69], "Light Purple = LDraw 69 Bright_Reddish_Lilac (same id, alias)"),
    85: ([85], "Dark Purple = LDraw 85 Medium_Lilac (same id, alias)"),
    137: ([137], "Pearl Sand Blue = LDraw 137 Metallic_Blue (same id, alias)"),
    178: ([178], "Flat Dark Gold = LDraw 178 Pearl_Yellow (same id, alias)"),
    1004: ([231], "Trans-Flame Yellowish Orange = LDraw 231 (identical RGB)"),
    1066: ([180], "Curry = LDraw 180 Dark_Yellow (identical RGB)"),
    1068: ([123], "Bright Reddish Orange = LDraw 123 Dark_Salmon (identical RGB)"),
    1070: ([185], "Pearl Blue = LDraw 185 Metallic_Bright_Blue (identical RGB)"),
    1071: ([186], "Pearl Green = LDraw 186 Metallic_Dark_Green (identical RGB)"),
    1089: ([371], "Warm Tan = LDraw 371 Medium_Tan (identical RGB)"),
    1103: ([316], "Pearl Titanium = LDraw 316 Titanium_Metallic (identical RGB)"),
    236: ([44], "Trans-Light Purple = LDraw 44 Trans_Bright_Reddish_Lilac (LEGO colour name)"),
    1057: ([227], "Trans-Light Bright Green = LDraw 227 Trans_Bright_Light_Green (LEGO colour name)"),
}
SKIP_COLOURS = {-1, 9999}

TORSO_ASSEMBLY = re.compile(r"^973(pr\d+|pat\d+)?c\d+")
HIPS_LEGS = re.compile(r"^(970c\d+)(pr\d+|pat\d+)*$")
TORSO_ARMS = re.compile(r"^(973c\d+h\d+)(pr\d+|pat\d+)*$")


def norm_colour(s: str) -> str:
    s = s.lower().replace("gray", "grey").replace("lt ", "light ").replace("dbgrey", "dark bluish grey")
    return re.sub(r"[^a-z0-9]+", "", s)


# ------------------------------------------------------------------ download
def downloads_root(cache: str | None = None) -> str:
    return os.path.join(cache or common.cache_dir(), "rebrickable")


def newest_download(cache: str | None = None) -> str | None:
    root = downloads_root(cache)
    if not os.path.isdir(root):
        return None
    done = [d for d in sorted(os.listdir(root)) if os.path.isfile(os.path.join(root, d, "MANIFEST.json"))]
    return os.path.join(root, done[-1]) if done else None


def read_manifest(folder: str) -> dict:
    with open(os.path.join(folder, "MANIFEST.json"), encoding="utf-8") as f:
        return json.load(f)


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def download(cache: str | None = None, force_age_check: bool = True, opener=None) -> str:
    """Downloads every file into <cache>/rebrickable/<UTC timestamp>/ and writes MANIFEST.json
    with the date, sizes and sha256 of each file. Refuses within 24 hours of the last download."""
    last = newest_download(cache)
    now = dt.datetime.now(dt.timezone.utc)
    if last and force_age_check:
        when = dt.datetime.fromisoformat(read_manifest(last)["fetched_at"])
        if (now - when).total_seconds() < MIN_HOURS * 3600:
            raise RuntimeError("the last download is from %s, less than %d hours ago; Rebrickable allows "
                               "one automated download a day. Use it (build --offline)." % (when.isoformat(timespec="minutes"), MIN_HOURS))
    folder = os.path.join(downloads_root(cache), now.strftime("%Y-%m-%dT%H%M%SZ"))
    tmp = folder + ".part"
    os.makedirs(tmp, exist_ok=True)
    opener = opener or urllib.request.urlopen
    files = {}
    for name in FILES:
        url = BASE_URL + name + ".csv.gz"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        dest = os.path.join(tmp, name + ".csv.gz")
        with opener(req, timeout=120) as r, open(dest, "wb") as out:
            shutil.copyfileobj(r, out)
        with gzip.open(dest, "rb") as g:  # proves the file is whole
            while g.read(1 << 20):
                pass
        files[name] = {"url": url, "bytes": os.path.getsize(dest), "sha256": sha256(dest)}
    manifest = {"source": SOURCE, "fetched_at": now.isoformat(timespec="seconds"),
                "snapshot_date": now.date().isoformat(), "files": files,
                "terms": "Free for personal and commercial use, provided you acknowledge Rebrickable as your "
                         "data source. Automated download at most once a day (rebrickable.com/downloads)."}
    with open(os.path.join(tmp, "MANIFEST.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=1)
    os.replace(tmp, folder)
    return folder


def verify(folder: str) -> list[str]:
    """Files whose checksum no longer matches the manifest."""
    m = read_manifest(folder)
    bad = []
    for name, info in m["files"].items():
        p = os.path.join(folder, name + ".csv.gz")
        if not os.path.isfile(p) or sha256(p) != info["sha256"]:
            bad.append(name)
    return bad


def rows(folder: str, name: str):
    with gzip.open(os.path.join(folder, name + ".csv.gz"), "rt", encoding="utf-8", newline="") as f:
        yield from csv.DictReader(f)


# ------------------------------------------------------------------ build
def colour_map(rb_rows: list[dict], ld: dict[int, dict]):
    by_name = {norm_colour(v["name"]): k for k, v in ld.items()}
    out, report = {}, []
    for r in rb_rows:
        i = int(r["id"])
        if i in SKIP_COLOURS:
            continue
        if i in OVERRIDES:
            codes, why = OVERRIDES[i]
            codes = [c for c in codes if c in ld]
            out[i] = codes
            report.append({"rb": i, "name": r["name"], "ldraw": codes, "how": "override: " + why})
            continue
        m = by_name.get(norm_colour(r["name"]))
        if m is not None:
            out[i] = [m]
            if m != i:
                report.append({"rb": i, "name": r["name"], "ldraw": [m], "how": "name match, id differs"})
            continue
        out[i] = []
        report.append({"rb": i, "name": r["name"], "ldraw": [], "how": "unmapped: no LDraw colour"})
    return out, report


class DSU:
    def __init__(self):
        self.p: dict[str, str] = {}

    def find(self, x):
        p = self.p
        p.setdefault(x, x)
        root = x
        while p[root] != root:
            root = p[root]
        while p[x] != root:
            p[x], x = root, p[x]
        return root

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if ra > rb:
                ra, rb = rb, ra
            self.p[rb] = ra


def build(folder: str, ldconfig: dict[int, dict]) -> dict:
    manifest = read_manifest(folder)
    rb_colours = list(rows(folder, "colors"))
    cmap, creport = colour_map(rb_colours, ldconfig)

    inv_set = {r["id"]: r["set_num"] for r in rows(folder, "inventories")}
    sets = {r["set_num"]: r for r in rows(folder, "sets")}
    unused = {n for n, r in sets.items() if "unused parts" in r["name"].lower()}
    set_invs = {i for i, s in inv_set.items() if not s.startswith("fig-") and s not in unused}
    year_of = {i: int(sets[inv_set[i]]["year"]) for i in set_invs if inv_set[i] in sets}
    figs_in_sets: dict[str, int] = {}  # the last year a set held this figure
    for r in rows(folder, "inventory_minifigs"):
        if r["inventory_id"] in set_invs:
            figs_in_sets[r["fig_num"]] = max(figs_in_sets.get(r["fig_num"], 0), year_of.get(r["inventory_id"], 0))
    fig_invs = {i for i, s in inv_set.items() if s in figs_in_sets}
    use = set_invs | fig_invs
    year_of.update((i, figs_in_sets[inv_set[i]]) for i in fig_invs)
    last_year: Counter = Counter()

    raw: dict[str, set[int]] = defaultdict(set)
    freq: Counter = Counter()
    stats: Counter = Counter()
    for r in rows(folder, "inventory_parts"):
        if r["inventory_id"] not in use:
            stats["rows_left_out"] += 1
            continue
        stats["rows_used"] += 1
        p, c = r["part_num"].lower(), int(r["color_id"])
        raw[p].add(c)
        last_year[c] = max(last_year[c], year_of.get(r["inventory_id"], 0))
        if r["inventory_id"] in set_invs and r["is_spare"] != "True":
            freq[(p, c)] += 1

    mapped: dict[str, set[int]] = defaultdict(set)
    unmapped_colour_pairs: Counter = Counter()
    for p, cs in raw.items():
        for c in cs:
            codes = cmap.get(c)
            if codes:
                mapped[p].update(codes)
            elif c not in SKIP_COLOURS:
                unmapped_colour_pairs[c] += 1

    rb_names, rb_cat = {}, {}
    for r in rows(folder, "parts"):
        rb_names[r["part_num"].lower()] = r["name"]
        rb_cat[r["part_num"].lower()] = r["part_cat_id"]

    dsu = DSU()
    child_to_base: dict[str, set[str]] = defaultdict(set)
    mould: dict[str, set[str]] = defaultdict(set)
    alternate: dict[str, set[str]] = defaultdict(set)
    rel_counts: Counter = Counter()
    for r in rows(folder, "part_relationships"):
        t, a, b = r["rel_type"], r["child_part_num"].lower(), r["parent_part_num"].lower()
        rel_counts[t] += 1
        if t == "M":
            dsu.union(a, b)
            mould[a].add(b)
            mould[b].add(a)
        elif t in ("P", "T"):
            child_to_base[a].add(b)
        elif t == "A":
            alternate[a].add(b)
            alternate[b].add(a)

    # prints and patterns give their colour to their base part (following chains of bases)
    colours: dict[str, set[int]] = {p: set(cs) for p, cs in mapped.items()}
    for child, cs in list(mapped.items()):
        seen, todo = set(), list(child_to_base.get(child, ()))
        while todo:
            b = todo.pop()
            if b in seen:
                continue
            seen.add(b)
            colours.setdefault(b, set()).update(cs)
            todo.extend(child_to_base.get(b, ()))
    # what came only from a print or a pattern: `mapped` still holds what the plain part itself had
    print_only: dict[str, set[int]] = {p: cs - mapped.get(p, set()) for p, cs in colours.items()}
    # mould variants share colours; `own` keeps what a part had before that, so a pass through another mould can be told
    own: dict[str, set[int]] = {p: set(colours.get(p, ())) for p in list(dsu.p)}
    group: dict[str, set[int]] = defaultdict(set)
    for p in list(colours):
        group[dsu.find(p)] |= colours[p]
    for p in list(dsu.p):
        g = group.get(dsu.find(p))
        if g:
            colours[p] = set(colours.get(p, ())) | g

    def add_own(p, cs):
        colours[p] = set(colours.get(p, ())) | cs
        if p in own:
            own[p] |= cs

    # minifig components
    torso = set(colours.get("3814", ()))
    for p in raw:
        if TORSO_ASSEMBLY.match(p):
            torso |= colours.get(p, set())
    if torso:
        add_own("973", torso)
        plain = set(mapped.get("973", ())) | set(mapped.get("3814", ()))
        for p in raw:
            m = TORSO_ASSEMBLY.match(p)
            if m and not m.group(1):
                plain |= mapped.get(p, set())
        print_only["973"] = colours["973"] - plain
    rb_colour_by_name = {norm_colour(r["name"]): int(r["id"]) for r in rb_colours}

    def name_colour(s):
        return set(cmap.get(rb_colour_by_name.get(norm_colour(s), -1)) or [])

    comp: dict[str, set[int]] = defaultdict(set)
    for p, cs in raw.items():
        listed = {code for c in cs for code in (cmap.get(c) or ())}
        m = HIPS_LEGS.match(p)
        if m:
            comp["hips"] |= listed
            nm = re.match(r"Hips and (.+) Legs", rb_names.get(m.group(1), ""))
            comp["legs"] |= name_colour(nm.group(1)) if nm else listed
            continue
        m = TORSO_ARMS.match(p)
        if m:
            nm = rb_names.get(m.group(1), "")
            a = re.match(r"Torso, (.+?) Arms and Hands", nm)
            b = re.match(r"Torso, (.+?) Arms, (.+?) Hands", nm)
            if a:
                comp["arms"] |= name_colour(a.group(1))
                comp["hands"] |= name_colour(a.group(1))
            elif b:
                comp["arms"] |= name_colour(b.group(1))
                comp["hands"] |= name_colour(b.group(2))
    for ids, key in ((("3815",), "hips"), (("3816", "3817", "20460", "20461"), "legs"),
                     (("3818", "3819"), "arms"), (("3820",), "hands")):
        for i in ids:
            if comp[key]:
                add_own(i, comp[key])

    # elements: for the translator, and one report line
    elements = {}
    elem_pairs = set()
    for r in rows(folder, "elements"):
        p, c = r["part_num"].lower(), int(r["color_id"])
        elements[r["element_id"]] = [p, c, r.get("design_id") or ""]
        elem_pairs.add((p, c))
    elem_not_in_sets = sum(1 for p, c in elem_pairs if c not in raw.get(p, ()))

    mapped_codes = sorted({c for cs in cmap.values() for c in cs})
    index = {
        "meta": {
            "source": SOURCE, "builder_version": BUILDER_VERSION,
            "snapshot_date": manifest["snapshot_date"], "fetched_at": manifest["fetched_at"],
            "built_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "download_folder": os.path.basename(folder),
            "files": manifest["files"],
            "counts": {
                "set_inventories": len(set_invs), "unused_parts_lists_left_out": len(unused), "minifig_inventories_in_sets": len(fig_invs),
                "rows_used": stats["rows_used"], "rows_left_out": stats["rows_left_out"],
                "rb_parts_in_sets": len(raw), "rb_pairs_in_sets": sum(len(v) for v in raw.values()),
                "parts_with_colours": len(colours), "pairs": sum(len(v) for v in colours.values()),
                "relationships": dict(rel_counts),
                "element_pairs": len(elem_pairs), "element_pairs_not_in_set_inventories": elem_not_in_sets,
                "unmapped_colour_pairs": {str(k): v for k, v in unmapped_colour_pairs.most_common()},
            },
        },
        "pairs": {p: sorted(cs) for p, cs in sorted(colours.items()) if cs},
        "own": {p: sorted(cs) for p, cs in sorted(own.items()) if cs != colours.get(p, set())},
        "print_only": {p: sorted(cs) for p, cs in sorted(print_only.items()) if cs},
        "known_parts": sorted(rb_names),
        "names": rb_names,
        "mould": {p: sorted(v) for p, v in mould.items()},
        "alternate": {p: sorted(v) for p, v in alternate.items()},
        "print_base": {p: sorted(v) for p, v in child_to_base.items()},
        "colour_map": {str(k): v for k, v in cmap.items()},
        "colour_names": {str(int(r["id"])): r["name"] for r in rb_colours},
        "colour_report": creport,
        "mapped_codes": mapped_codes,
        "elements": elements,
        "last_year": {str(code): max(y) for code in mapped_codes if (y := [v for c, v in last_year.items() if v and code in cmap.get(c, ())])},
    }
    index["_freq_top"] = [[p, c, n] for (p, c), n in freq.most_common(2000)]
    return index


def write_index(index: dict, cache: str | None = None) -> str:
    path = os.path.join(cache or common.cache_dir(), INDEX_NAME)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=6) as g:
        json.dump(index, g, separators=(",", ":"))
    os.replace(tmp, path)
    return path


_LOADED: dict[str, dict] = {}


def load_index(cache: str | None = None, path: str | None = None) -> dict | None:
    path = path or os.path.join(cache or common.cache_dir(), INDEX_NAME)
    if path in _LOADED:
        return _LOADED[path]
    if not os.path.isfile(path):
        return None
    with gzip.open(path, "rt", encoding="utf-8") as g:
        d = json.load(g)
    if d["meta"].get("builder_version", 0) < BUILDER_VERSION or any(k not in d for k in ("own", "print_only", "last_year")):
        print("the produced index in the cache was built by an older kit, with other rules: "
              "run '~/.build-with-bricks/python kit/modes/produced.py build --offline' (no download)", file=sys.stderr)
        return None
    d["_pairs"] = {k: set(v) for k, v in d["pairs"].items()}
    d["_own"] = {k: set(v) for k, v in d["own"].items()}
    d["_print_only"] = {k: set(v) for k, v in d["print_only"].items()}
    d["_known"] = set(d["known_parts"])
    d["_mapped"] = set(d["mapped_codes"])
    _LOADED[path] = d
    return d


def not_current(index: dict, codes) -> dict[int, int]:
    """{LDraw code: last year} of those colours that were in no set of any kind for CURRENT_YEARS years: the old grays and the
    like. A colour whose year is not known is not in it."""
    since = int(index["meta"]["snapshot_date"][:4]) - CURRENT_YEARS
    return {c: y for c in codes if (y := index["last_year"].get(str(c))) and y < since}


def _in_sets(index: dict, rb: str, code: int):
    """How Rebrickable part `rb` came in LDraw colour `code`, under its own number: "plain", "print" (only printed or
    patterned) or None; and the same for its other moulds, the nearest in the mould relations first."""
    pairs, own, only, mould = index["_pairs"], index["_own"], index["_print_only"], index["mould"]

    def how(p):
        return None if code not in own.get(p, pairs.get(p, ())) else "print" if code in only.get(p, ()) else "plain"
    seen, todo, out = {rb}, [rb], []
    for p in todo:      # grows while it is walked: breadth first through the shape group
        for q in mould.get(p, ()):
            if q not in seen:
                seen.add(q)
                todo.append(q)
                if how(q):
                    out.append((q, how(q)))
    return how(rb), out


def passes_as(index: dict, rb: str, code: int) -> list[str]:
    """The other moulds that prove `rb` in colour `code`: those that were in a set plain, when `rb` itself was not; where no
    mould was, those that were there with a print, when `rb` was not there at all. Empty when `rb` needs none of them."""
    itself, others = _in_sets(index, rb, code)
    plain = [q for q, h in others if h == "plain"]
    return [] if itself == "plain" else plain or ([] if itself else [q for q, _ in others])


def printed_only(index: dict, rb: str, code: int) -> bool:
    """True when the shape was in sets in this colour only with a print or a pattern: neither `rb` nor another mould was
    there plain. It does not say that the plain part was never made."""
    itself, others = _in_sets(index, rb, code)
    hows = [h for h in [itself] + [h for _, h in others] if h]
    return bool(hows) and "plain" not in hows


# ------------------------------------------------------------------ validation
# LDraw part ids and LDraw colour codes. Pairs that must be in a good index.
MUST_IN = [
    ("3001", 4), ("3001", 15), ("3001", 1), ("3001", 14), ("3001", 0), ("3001", 71), ("3001", 72), ("3001", 19),
    ("3020", 71), ("3020", 0), ("3023", 0), ("3023", 15), ("3023", 72), ("3069b", 14), ("3069b", 15), ("3069b", 0),
    ("3004", 4), ("3005", 1), ("3010", 15), ("3022", 2), ("3024", 47), ("3024", 36), ("3024", 46), ("3062b", 47),
    ("3062b", 36), ("3710", 70), ("3666", 28), ("2780", 0), ("6558", 1), ("3673", 71),
    ("32523", 72), ("3626c", 14), ("3626c", 78), ("973", 15), ("3815", 1), ("3816", 1), ("3818", 4), ("3820", 14),
    ("3040b", 4), ("3039", 15), ("3070b", 19), ("15573", 72), ("87087", 72), ("98138", 25), ("2412b", 72),
    ("3700", 0), ("43722", 15), ("3460", 71), ("3795", 0), ("3009", 15), ("4162", 71), ("54200", 47), ("85984", 0),
    ("11477", 15), ("3941", 4), ("3001", 383), ("3001", 334),
]
# Pairs that must be out: finishes a plain brick never had, modern moulds in colours retired
# before the mould existed, the alternate over-join (3001 in Magenta via the magnet brick).
MUST_OUT = [
    ("3001", 61), ("3001", 62), ("3001", 64), ("3001", 75), ("3001", 76), ("3001", 132), ("3001", 256),
    ("3001", 375), ("3001", 493), ("3001", 10047), ("3001", 20004), ("3001", 30001), ("3069b", 75),
    ("3069b", 76), ("3020", 60), ("3020", 61), ("87087", 6), ("87087", 7), ("18654", 7), ("99780", 8),
    ("11211", 6), ("15068", 7), ("24866", 8), ("35480", 6), ("87580", 7), ("26047", 7), ("3001", 26),
]


def check_index(index: dict, lib=None) -> dict:
    import check as chk  # local import: check imports this module
    res = {}
    for label, pairs, want in (("must_in", MUST_IN, True), ("must_out", MUST_OUT, False)):
        bad = []
        for p, c in pairs:
            got = chk.produced_has(index, p, c, lib)
            # a must-out pair passes when it is out or unknown (an unmapped colour); never when in
            if (want and got is not True) or (not want and got is True):
                bad.append((p, c, got))
        res[label] = {"ok": len(pairs) - len(bad), "of": len(pairs), "wrong": bad}
    # the most frequent plain pairs in set inventories, mapped to LDraw codes
    cmap = index["colour_map"]
    top, seen = [], set()
    for p, c, _n in index.get("_freq_top", []):
        if not re.fullmatch(r"[0-9]+[a-z]?", p):
            continue
        for code in cmap.get(str(c)) or ():
            if (p, code) not in seen:
                seen.add((p, code))
                top.append((p, code))
        if len(top) >= 200:
            break
    miss = [(p, c) for p, c in top if c not in index["_pairs"].get(p, ())]
    res["frequent"] = {"ok": len(top) - len(miss), "of": len(top), "wrong": miss}
    return res


def status(cache: str | None = None) -> dict:
    folder = newest_download(cache)
    idx_path = os.path.join(cache or common.cache_dir(), INDEX_NAME)
    out = {"cache": cache or common.cache_dir(), "download": None, "index": None}
    if folder:
        m = read_manifest(folder)
        out["download"] = {"folder": folder, "fetched_at": m["fetched_at"], "files": len(m["files"]),
                           "checksums_ok": not verify(folder)}
    if os.path.isfile(idx_path):
        with gzip.open(idx_path, "rt", encoding="utf-8") as g:
            meta = json.load(g)["meta"]
        out["index"] = {"path": idx_path, "snapshot_date": meta["snapshot_date"], "built_at": meta["built_at"],
                        "pairs": meta["counts"]["pairs"]}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build the produced-mode index from Rebrickable's public downloads.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--offline", action="store_true", help="do not download; use the newest download in the cache")
    b.add_argument("--ldraw", help="LDraw library folder (default: LDRAW_DIR)")
    b.add_argument("--cache", help="cache folder (default: MODEL_SKILLS_CACHE or ~/.cache/model-skills)")
    s = sub.add_parser("status")
    s.add_argument("--cache")
    c = sub.add_parser("check")
    c.add_argument("--cache")
    c.add_argument("--ldraw")
    a = ap.parse_args(argv)
    if a.cmd == "status":
        print(json.dumps(status(a.cache), indent=1))
        return 0
    if a.cmd == "check":
        idx = load_index(a.cache)
        if not idx:
            print("no index: run '~/.build-with-bricks/python kit/modes/produced.py build' first")
            return 2
        ld = common.ldraw_dir(a.ldraw)
        res = check_index(idx, common.Library(ld) if ld else None)
        print(json.dumps(res, indent=1, default=list))
        return 0 if all(v["ok"] == v["of"] for v in res.values()) else 1
    ld = common.ldraw_dir(a.ldraw)
    if not ld:
        print("produced.py: no LDraw library found (set LDRAW_DIR); its LDConfig.ldr is needed to map colours")
        return 2
    folder = newest_download(a.cache)
    if not a.offline:
        try:
            folder = download(a.cache)
            print("downloaded into", folder)
        except RuntimeError as e:
            print("not downloaded:", e)
    if not folder:
        print("no download in the cache; run without --offline once")
        return 2
    bad = verify(folder)
    if bad:
        print("checksum mismatch in", folder, bad)
        return 1
    idx = build(folder, common.read_ldconfig(os.path.join(ld, "LDConfig.ldr")))
    path = write_index(idx, a.cache)
    m = idx["meta"]
    print("index:", path)
    print("snapshot:", m["snapshot_date"], "source:", m["source"])
    print(json.dumps({k: v for k, v in m["counts"].items() if k != "unmapped_colour_pairs"}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
