# SPDX-License-Identifier: Apache-2.0
"""find parts whose LDraw geometry has stud or underside-tube primitives but whose connection data lacks the
matching stud or antistud rows, and (with --write) fill the antistud gaps from the geometry.

A tool, not a test. The parts scanned are those used by the designs under the given folders (any *.json with an
"ops" list, sub-builds included).

    python3 tools/conn_gap_scan.py DIR [DIR ...] [--write] [--overrides DIR]

Inputs: one or more folders of design files (JSON with an "ops" list; sub-builds included, found at any depth);
the LDraw parts library and connector library the engine reads (SKRIDTVIS_LDRAW, SKRIDTVIS_SHADOW). No set model is read.
Output: the findings printed; with `--write`, new `<part>.patch.json` files in `--overrides DIR` (default: the
engine's own `skridtvis/conn_overrides`), each row marked `"from": "scan"`.

Findings per part:
- `no stud`: a stud-family primitive points up, but no `stud top` row;
- `no antistud`: the part takes studs from below by its geometry (an underside tube primitive, or plain top studs
  over a flat bottom) and has no `antistud` row at all.

The derivation (--write) adds one plate-style antistud (female cyl R 6, length 4, at the part's bottom plane, mouth
down) under every top stud whose cell the body covers at its bottom, to `skridtvis/conn_overrides/<part>.patch.json`;
an existing patch file is never overwritten.
"""
import glob
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from skridtvis import conn, joint, ldraw  # noqa: E402


def _parts_in(ops, acc):
    for op in ops if isinstance(ops, list) else []:
        if not isinstance(op, dict):
            continue
        if isinstance(op.get("part"), str):
            acc.add(op["part"])
        if isinstance(op.get("with"), dict) and isinstance(op["with"].get("part"), str):
            acc.add(op["with"]["part"])
        for k in ("ops",):
            if k in op:
                _parts_in(op[k], acc)


def used_parts(dirs):
    acc = set()
    for d in dirs:
        for path in glob.glob(os.path.join(d, "**", "*.json"), recursive=True):
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError, UnicodeDecodeError):
                continue
            if isinstance(data, dict) and isinstance(data.get("ops"), list):
                _parts_in(data["ops"], acc)
    return acc


def scan(part):
    canon = ldraw.canonical(part)
    try:
        inf = ldraw.info(canon)
    except ValueError:
        return None
    rows = joint.rows(canon)
    roles = {r.role for r in rows}
    studs = [r for r in rows if r.role == "stud" and r.side == "top"]
    try:
        places = conn._stud_placements(canon)
    except Exception:
        places = []
    up_prims = [p for p in places if p[1][1] < -0.9]
    try:
        tubes = conn._derive_tube_conns(canon)
    except Exception:
        tubes = []
    out = []
    if up_prims and "stud" not in roles:
        out.append("no stud")
    bottom = inf["max"][1]
    takes_from_below = bool(tubes) or (studs and (inf["max"][1] - inf["min"][1]) in (8.0, 24.0))
    if takes_from_below and "antistud" not in roles:
        out.append("no antistud")
    fill = []
    if "no antistud" in out:
        from skridtvis import mesh
        flat = [v for v in mesh.vertices(canon) if abs(v[1] - bottom) < 0.1]
        for r in studs:
            x, z = r.c.pos[0], r.c.pos[2]
            # the body's bottom face must reach round the cell: geometry, not the box
            near = [v for v in flat if abs(v[0] - x) <= 10.01 and abs(v[2] - z) <= 10.01]
            if (near and min(v[0] for v in near) <= x - 6 and max(v[0] for v in near) >= x + 6
                    and min(v[2] for v in near) <= z - 6 and max(v[2] for v in near) >= z + 6):
                fill.append([x, bottom, z])
    return {"part": canon, "title": ldraw.title(canon), "gaps": out, "fill": fill, "coverage": conn.coverage(canon)}


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(
        prog="conn_gap_scan",
        description="Find parts used by the designs under the given folders whose LDraw geometry has stud or "
                    "underside-tube primitives but whose connection data lacks the matching rows; with --write, "
                    "fill the antistud gaps from the geometry. Reads the parts library; no set model is read.")
    ap.add_argument("dirs", nargs="+", metavar="DIR", help="a folder of design files (*.json with an ops list)")
    ap.add_argument("--write", action="store_true", help="write the antistud rows (default: only print)")
    ap.add_argument("--overrides", help="the folder new correction files go into (default: the engine's own "
                                        "skridtvis/conn_overrides)")
    a = ap.parse_args(argv)
    write, dirs = a.write, a.dirs
    ovr = a.overrides or conn.OVERRIDES_DIR
    parts = sorted(used_parts(dirs))
    found = []
    for p in parts:
        r = scan(p)
        if r and r["gaps"]:
            found.append(r)
    changed = 0
    for r in found:
        line = f"{r['part']:<12} {', '.join(r['gaps']):<24} {r['title']}"
        path = os.path.join(ovr, r["part"].replace("/", "_") + ".patch.json")
        if write and r["fill"] and not os.path.exists(path):
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"_note": "Plate-style antistuds under the top studs, at the bottom plane (the part "
                                    "has none in its connection data).",
                           "add": [{"from": "scan", "kind": "cyl", "gender": "F", "pos": pos, "R": [1, 0, 0, 0, 1, 0, 0, 0, 1],
                                    "secs": [["R", 6, 4]], "caps": "one"} for pos in r["fill"]]}, f, indent=1)
            changed += 1
            line += f"  -> wrote {len(r['fill'])} antistud(s)"
        elif r["fill"]:
            line += f"  (would add {len(r['fill'])} antistud(s))"
        print(line)
    print(f"{len(parts)} part(s) scanned, {len(found)} with a gap, {changed} patch file(s) written")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
