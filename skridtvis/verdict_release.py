# SPDX-License-Identifier: Apache-2.0
"""the verdict's joints read from a connector release folder instead of the live library.

`python3 -m skridtvis verdict FILE --release DIR` reads which connector pairs meet from DIR (a release cut by `skridtvis conn
release`: manifest.json, parts/<name>.json), through `skridtvis/conn_release_check.py`, the JSON-only reader written to
stand in for a consumer's own, so this check and a consumer's read the same data by the same rule.
Only the joints come from the release; the solid kernel, the contact and the balance still read the LDraw meshes.

`mini_release(out_dir, parts, version)` writes a release of just the named parts in the same format (for tests and
for a fixture set that travels with its own data); it is not a release cut, and says so in its manifest.
"""
import json
import os


def edges(release_dir, flat, near, trust=None):
    """[(a, b, kind)] of connector pairs that meet, over the FlatParts `flat` (indices into it) for the part pairs
    `near` [(a, b)], read from the release. Parts the release does not know join nothing (`unknown` lists them).
    With a dict `trust`, trust[(a, b)] is set True when at least one meeting pair has both snaps `verified`."""
    from . import conn_release_check as rc
    rel = _release(release_dir)
    world = {}

    def snaps(i):
        if i not in world:
            fp = flat[i]
            part = rel.part(fp.part) if rel.knows(fp.part) else None
            world[i] = rc.world_snaps({"pos": list(fp.pos), "rot": list(fp.R)}, part) if part else []
        return world[i]
    out = []
    for a, b in near:
        wa, wb = snaps(a), snaps(b)
        if not wa or not wb:
            continue
        local = [wa, wb]
        raw = [(0, p, 1, q) for p, x in enumerate(wa) for q, y in enumerate(wb) if rc.snaps_match(x, y)]
        for (_i, p, _j, q) in rc.one_contact_one_edge(local, raw):
            out.append((a, b, wa[p]["kind"]))
            if trust is not None:
                ok = bool(wa[p].get("verified") and wb[q].get("verified"))
                trust[(a, b)] = trust.get((a, b), False) or ok
    return out


def unknown(release_dir, flat):
    """Indices of the FlatParts the release's index does not have."""
    rel = _release(release_dir)
    return [i for i, fp in enumerate(flat) if not rel.knows(fp.part)]


_RELEASES = {}


def _release(release_dir):
    from . import conn_release_check as rc
    key = os.path.abspath(release_dir)
    if key not in _RELEASES:
        _RELEASES[key] = rc.Release(key)
    return _RELEASES[key]


def mini_release(out_dir, parts, version="mini"):
    """Write a release folder holding only `parts` (LDraw ids), in the release's own per-part format."""
    from . import conn_release as cr
    os.makedirs(os.path.join(out_dir, "parts"), exist_ok=True)
    index = {}
    for name in sorted(set(parts)):
        bare = name[:-4] if name.lower().endswith(".dat") else name
        final, _chain, _rel = cr.resolve_ref(bare)
        final = final or bare
        data, cov = cr.part_release_data(final)
        fkey = cr.release_name(final)
        if data["snaps"]:
            with open(os.path.join(out_dir, "parts", fkey + ".json"), "w") as f:
                json.dump(data, f, sort_keys=True)
        entry = {"file": f"parts/{fkey}.json" if data["snaps"] else None, "coverage": cov,
                 "snaps": len(data["snaps"])}
        index[fkey] = entry
        index[cr.release_name(bare)] = entry
    with open(os.path.join(out_dir, "manifest.json"), "w") as f:
        json.dump({"version": version, "about": "a mini release of the listed parts only (skridtvis.verdict_release), "
                   "not a release cut", "index": index}, f, sort_keys=True, indent=1)
    return out_dir
