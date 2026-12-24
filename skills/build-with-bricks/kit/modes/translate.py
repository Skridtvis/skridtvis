"""The number translator: part and colour numbers between BrickLink, LEGO, LDraw and Rebrickable.

    ~/.build-with-bricks/python translate.py colour 86 --from bricklink
    ~/.build-with-bricks/python translate.py colour 71                      (LDraw is the default system)
    ~/.build-with-bricks/python translate.py part 3001
    ~/.build-with-bricks/python translate.py part 4211388 --from element    (a LEGO element number: part and colour)
    ~/.build-with-bricks/python translate.py part 3001 --from lego          (a LEGO design number)

Where the numbers come from:
- Colours: our own table colours-free.json (LDraw code, LEGO number for every LDraw
  colour), and the produced index (Rebrickable colour ids mapped to LDraw).
- Parts, LDraw and Rebrickable: the produced index (Rebrickable's parts) and the user's LDraw
  library (aliases and moved parts).
- Parts, LEGO: Rebrickable's elements file in the produced index (element number, design number).
- BrickLink's part and colour numbers: no public download carries them. If BrickLink's Studio is
  installed, its own tables are read locally (set STUDIO_DATA to its data folder, or it is looked
  for in the usual place). Without it, a BrickLink part number is shown as "same as LDraw, not
  verified": that is right for most plain parts and wrong for some; a colour number is then not known:
  look it up on BrickLink's page "Color Guide", or upload the .ldr, which needs none.
Display names of colours are LDraw's.
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import produced  # noqa: E402

STUDIO_GLOBS = ["/Applications/Studio 2.0*/data", os.path.expanduser("~/Applications/Studio 2.0*/data"),
                "C:/Program Files/Studio 2.0*/data"]


def studio_data_dir() -> str | None:
    d = os.environ.get("STUDIO_DATA")
    if d and os.path.isfile(os.path.join(d, "StudioPartDefinition2.txt")):
        return d
    for g in STUDIO_GLOBS:
        for d in sorted(glob.glob(g)):
            if os.path.isfile(os.path.join(d, "StudioPartDefinition2.txt")):
                return d
    return None


class Translator:
    def __init__(self, ldraw: str | None = None, cache: str | None = None, index: dict | None = None,
                 studio: str | None | bool = None):
        self.colours = common.load_free_colours()["colours"]
        self.by_ldraw = {int(e["ldraw"]): e for e in self.colours}
        self.index = index if index is not None else produced.load_index(cache)
        ld = common.ldraw_dir(ldraw)
        self.lib = common.Library(ld) if ld else None
        self._studio_dir = None if studio is False else (studio or studio_data_dir())
        self._bl = None
        self._bl_colours = None

    # ---------------------------------------------------------- colours
    def bricklink_colours(self) -> dict[int, int]:
        """{LDraw code: BrickLink colour number} from Studio's own table on this machine; empty without Studio."""
        if self._bl_colours is None:
            self._bl_colours = {}
            p = os.path.join(self._studio_dir or "", "StudioColorDefinition.txt")
            if self._studio_dir and os.path.isfile(p):
                with open(p, encoding="utf-8-sig", errors="replace") as f:
                    for r in csv.DictReader(f, dialect="excel-tab"):
                        bl, ld = ((r.get(k) or "").strip() for k in ("BL Color Code", "LDraw Color Code"))
                        if bl.isdigit() and ld.isdigit() and ld != "179":     # Studio puts its Flat Silver at LDraw's Pearl Silver: not passed on
                            self._bl_colours.setdefault(int(ld), int(bl))
        return self._bl_colours

    def colour_to_ldraw(self, value, system: str = "ldraw") -> int | None:
        r = self.colour(value, system)
        return r["ldraw"] if r and r.get("ldraw") is not None else None

    def colour(self, value, system: str = "ldraw") -> dict | None:
        s = str(value).strip()
        if system == "name":
            key = s.lower().replace("_", " ").replace("-", " ").replace("grey", "gray")
            for e in self.colours:
                if key == e["ldraw_name"].lower().replace("_", " ").replace("-", " ").replace("grey", "gray"):
                    return self._colour_row(e)
            return None
        if not s.lstrip("-").isdigit():
            return None
        n = int(s)
        if system == "ldraw":
            e = self.by_ldraw.get(n)
            return self._colour_row(e) if e else None
        if system in ("bricklink", "lego"):
            if system == "bricklink":
                hits = [e for e in self.colours if self.bricklink_colours().get(int(e["ldraw"])) == n]
            else:
                hits = [e for e in self.colours if e.get("lego_id") == n or n in (e.get("lego_ids") or ())]
            hits.sort(key=lambda e: (not e["free"], e["ldraw"]))
            return self._colour_row(hits[0], also=[h["ldraw"] for h in hits[1:]]) if hits else None
        if system == "rebrickable":
            if not self.index:
                return None
            codes = self.index["colour_map"].get(str(n)) or []
            if not codes:
                return {"rebrickable": n, "ldraw": None, "note": "this Rebrickable colour has no LDraw code",
                        "rebrickable_name": self.index["colour_names"].get(str(n))}
            e = self.by_ldraw.get(codes[0])
            return self._colour_row(e, also=codes[1:]) if e else {"ldraw": codes[0]}
        raise ValueError("system must be ldraw, lego, bricklink, rebrickable or name")

    def _colour_row(self, e: dict, also=()) -> dict:
        code = int(e["ldraw"])
        rb = []
        if self.index:
            rb = sorted(int(k) for k, v in self.index["colour_map"].items() if code in v)
        row = {"ldraw": code, "ldraw_name": e["ldraw_name"], "lego": e.get("lego_id"),
               "bricklink": self.bricklink_colours().get(code),
               "rebrickable": rb, "free_mode": bool(e["free"]), "label": common.colour_label(code)}
        if row["bricklink"] is None:
            row["bricklink_note"] = "not in Studio's table" if self.bricklink_colours() else "not known here: it is read from BrickLink's Studio, if you have it. By hand: BrickLink's page Color Guide. A .ldr upload needs no number"
        if also:
            row["also_ldraw"] = list(also)
        return row

    # ---------------------------------------------------------- parts
    def _studio(self):
        if self._bl is None:
            self._bl = {"bl_to_ld": {}, "ld_to_bl": {}}
            if self._studio_dir:
                p = os.path.join(self._studio_dir, "StudioPartDefinition2.txt")
                best_ld: dict[str, tuple] = {}
                best_bl: dict[str, tuple] = {}
                with open(p, encoding="utf-8-sig", errors="replace") as f:
                    for r in csv.DictReader(f, dialect="excel-tab"):
                        bl = (r.get("BL ItemNo") or "").strip().lower()
                        ld = (r.get("LDraw ItemNo") or "").strip().lower().removesuffix(".dat")
                        if not (bl and ld):
                            continue
                        # the main row of an item (its own number is its base number) wins over
                        # colour-specific and older rows; then a part file the library has
                        main = (r.get("Studio ItemNo") or "").strip() == (r.get("BaseStudioItemNo") or "").strip()
                        score = (not main, not (self.lib and ld in self.lib), ld != bl)
                        if bl not in best_ld or score < best_ld[bl][0]:
                            best_ld[bl] = (score, ld)
                        if ld not in best_bl or score < best_bl[ld][0]:
                            best_bl[ld] = (score, bl)
                self._bl["bl_to_ld"] = {k: v[1] for k, v in best_ld.items()}
                self._bl["ld_to_bl"] = {k: v[1] for k, v in best_bl.items()}
        return self._bl

    def part_to_ldraw(self, value: str, system: str = "ldraw") -> str | None:
        r = self.part(value, system)
        return r.get("ldraw") if r else None

    def part(self, value: str, system: str = "ldraw") -> dict:
        v = str(value).strip().lower().removesuffix(".dat")
        idx = self.index
        out: dict = {"query": value, "from": system}
        if system == "element":
            if not idx or v not in idx["elements"]:
                out["note"] = "element number not in the downloaded elements list" if idx else "no produced index built"
                return out
            p, c, design = idx["elements"][v]
            out.update(self._part_rows(p, "rebrickable"))
            out["colour"] = self.colour(c, "rebrickable")
            out["lego_design"] = design or None
            return out
        if system == "lego":
            if not idx:
                out["note"] = "no produced index built"
                return out
            parts = sorted({e[0] for e in idx["elements"].values() if e[2] == v})
            if not parts:
                out["note"] = "design number not in the downloaded elements list"
                return out
            out.update(self._part_rows(parts[0], "rebrickable"))
            if len(parts) > 1:
                out["also_rebrickable"] = parts[1:]
            return out
        if system == "bricklink":
            st = self._studio()
            ld = st["bl_to_ld"].get(v)
            if ld and self.lib and ld in self.lib:
                ld = self.lib.canonical(ld)      # follow LDraw's moved and alias files
            if ld:
                out.update(self._part_rows(ld, "ldraw"))
                out["bricklink"] = v
                out["bricklink_verified"] = True
            else:
                out.update(self._part_rows(v, "ldraw"))
                out["bricklink"] = v
                out["bricklink_verified"] = False
                out["note"] = "taken as the same number in LDraw (no BrickLink table found, or the number is not in it)"
            return out
        if system in ("ldraw", "rebrickable"):
            out.update(self._part_rows(v, system))
            return out
        raise ValueError("system must be ldraw, rebrickable, bricklink, lego or element")

    def _part_rows(self, pid: str, system: str) -> dict:
        import check
        row: dict = {}
        idx = self.index
        if system == "ldraw":
            row["ldraw"] = pid
            row["ldraw_found"] = bool(self.lib and pid in self.lib)
            if idx:
                rb, how = check.resolve_produced(idx, pid, self.lib)
                row["rebrickable"] = rb
                row["rebrickable_how"] = how
        else:
            row["rebrickable"] = pid
            ld = pid if (self.lib and pid in self.lib) else None
            if ld is None and self.lib and idx:
                for base in idx["print_base"].get(pid, []):
                    if base in self.lib:
                        ld = base
                        row["ldraw_note"] = "a print or pattern: LDraw plain part"
                        break
            row["ldraw"] = ld or pid
            row["ldraw_found"] = bool(ld)
        if self.lib and row.get("ldraw") and row["ldraw"] in self.lib:
            row["ldraw_title"] = self.lib.header(row["ldraw"])["title"]
            canon = self.lib.canonical(row["ldraw"])
            if canon != row["ldraw"]:
                row["ldraw_moved_or_alias_to"] = canon
        if idx and row.get("rebrickable"):
            row["rebrickable_name"] = idx["names"].get(row["rebrickable"])
            designs = sorted({e[2] for e in idx["elements"].values() if e[0] == row["rebrickable"] and e[2]})
            row["lego_design"] = designs
        st = self._studio()
        ld = row.get("ldraw")
        bl = st["ld_to_bl"].get(ld) if ld else None
        row["bricklink"] = bl or ld
        row["bricklink_verified"] = bool(bl)
        return row

    def elements_of(self, rb_part: str, ldraw_colour: int | None = None) -> list[dict]:
        if not self.index:
            return []
        out = []
        for el, (p, c, d) in self.index["elements"].items():
            if p != rb_part:
                continue
            codes = self.index["colour_map"].get(str(c)) or []
            if ldraw_colour is not None and ldraw_colour not in codes:
                continue
            out.append({"element": el, "rebrickable_colour": c, "ldraw_colour": codes[0] if codes else None})
        return sorted(out, key=lambda r: r["element"])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Translate part and colour numbers between BrickLink, LEGO, LDraw and Rebrickable.")
    ap.add_argument("what", choices=["colour", "color", "part"])
    ap.add_argument("value")
    ap.add_argument("--from", dest="system", default="ldraw",
                    help="colour: ldraw, lego, bricklink, rebrickable, name; part: ldraw, rebrickable, bricklink, lego, element")
    ap.add_argument("--ldraw")
    ap.add_argument("--cache")
    ap.add_argument("--elements", action="store_true", help="part: also list the LEGO element numbers")
    a = ap.parse_args(argv)
    t = Translator(a.ldraw, a.cache)
    if a.what in ("colour", "color"):
        r = t.colour(a.value, a.system)
    else:
        r = t.part(a.value, a.system)
        if a.elements and r.get("rebrickable"):
            r["elements"] = t.elements_of(r["rebrickable"])
    if t.index:
        r = dict(r or {})
        r["data"] = "Rebrickable downloads of %s; colour numbers: this package's table" % t.index["meta"]["snapshot_date"]
    print(json.dumps(r, indent=1, ensure_ascii=False))
    return 0 if r else 1


if __name__ == "__main__":
    sys.exit(main())
