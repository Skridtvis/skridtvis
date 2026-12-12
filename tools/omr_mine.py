#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Mine a folder of LDraw set models (the LDraw Official Model Repository) for how joints are really used.

    python3 tools/omr_mine.py [--models DIR] [--out DIR] [--years CSV] [--jobs N] [--cap SECONDS]
                              [--since YEAR] [--until YEAR] [--limit N] [--only TEXT]

Inputs:
  --models DIR   the folder of set models: every .mpd and .ldr file directly in it is read (or, with --only,
                 every one whose file name contains TEXT). Default: the environment variable SKRIDTVIS_SET_MODELS
                 (the old name OMR_MODELS is accepted when that is unset). Get the files from
                 https://library.ldraw.org/omr
  --years CSV    optional: a Rebrickable sets.csv (columns set_num and year), only for the release years that
                 --since, --until and the tables by era use
  The LDraw parts library and the connector library the engine reads (SKRIDTVIS_LDRAW, SKRIDTVIS_SHADOW, and SKRIDTVIS_IO_CACHE
  for converted files), as for every tool that loads parts.
Output (--out DIR, default: the environment variable SKRIDTVIS_OMR_OUT): one JSON record per model in DIR/raw/ (a model
that already has a record is skipped, so a run can be resumed). The tables are made from those records by
`tools/omr_agg.py`; `tools/omr_pairs.py` builds the per-pair index the `conn_*_from_sets.py` tools read.
Nothing in skridtvis/ is changed.

Licences: the licence line of every `0 FILE` block is read (a block without one takes the licence line of the
file's first block). A block that is not CC BY 2.0 or CC BY 4.0 ("Redistributable under CCAL version 2.0 or 4.0",
"Licensed under CC BY 4.0") is kept out of the mining, and is listed in the model's record under `licence` and in
the run's report.

The model run is stopped after --cap seconds per model: by an alarm signal where the system has one, otherwise by
a check of the clock inside the loops. Two read-time hooks are installed in-process: conn.world is wrapped so each
world connector can be traced back to its part-frame row, and the part caches are pointed at a per-process file so
parallel workers never write one JSON file at once.
"""
import collections
import csv
import json
import math
import os
import re
import signal
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

# set from the command line (or the environment) by configure(), never at import
MODELS = None
YEARS = None
OUT = None
RAW = None


def configure(models=None, years=None, out=None):
    """Set the model folder, the years file and the output folder (the last two may stay None)."""
    global MODELS, YEARS, OUT, RAW
    MODELS = models
    YEARS = years
    OUT = out
    RAW = os.path.join(out, "raw") if out else None


UP = (0.0, -1.0, 0.0)
PLAIN_ROLES = {"stud>antistud", "pin>antistud", "stud>tube"}
OVERLAP_FLAG = 50.0      # LDU^3 of solid in solid on a joined pair that we call "more than a little"


# ----------------------------------------------------------------------------------------- small maths

def app(m, v):
    return (m[0] * v[0] + m[1] * v[1] + m[2] * v[2], m[3] * v[0] + m[4] * v[1] + m[5] * v[2],
            m[6] * v[0] + m[7] * v[1] + m[8] * v[2])


def tr(m):
    return (m[0], m[3], m[6], m[1], m[4], m[7], m[2], m[5], m[8])


def mul(a, b):
    return tuple(sum(a[r * 3 + k] * b[k * 3 + c] for k in range(3)) for r in range(3) for c in range(3))


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def unit(v):
    n = math.sqrt(dot(v, v)) or 1.0
    return (v[0] / n, v[1] / n, v[2] / n)


def ang(a, b):
    return math.degrees(math.acos(max(-1.0, min(1.0, dot(unit(a), unit(b))))))


def rot_angle(R):
    t = (R[0] + R[4] + R[8] - 1.0) / 2.0
    return math.degrees(math.acos(max(-1.0, min(1.0, t))))


def rkey(R):
    return tuple(round(x, 2) + 0.0 for x in R)


def pkey(p):
    return tuple(round(x) + 0 for x in p)


# ----------------------------------------------------------------------------------------- names

_PAT = re.compile(r"^(\d+[a-z]?)(p[a-z0-9]{1,4}|pat[0-9]+|pr\d+|c\d\d)$")


def norm(part):
    """Lower case, no .dat, pattern and sticker-composite suffixes folded (3069bp01 -> 3069b)."""
    n = part.lower().replace("\\", "/")
    if n.endswith(".dat"):
        n = n[:-4]
    n = n.split("/")[-1]
    m = _PAT.match(n)
    return m.group(1) if m else n


def set_of(fname):
    m = re.match(r"^\d+__(.+?-\d+)(?:_|\.)", fname)
    return m.group(1) if m else fname


def load_years():
    out = {}
    if YEARS and os.path.exists(YEARS):
        for r in csv.DictReader(open(YEARS)):
            try:
                out[r["set_num"]] = int(r["year"])
            except ValueError:
                pass
    return out


# ----------------------------------------------------------------------------------------- licences

_LIC_LINE = re.compile(r"^\s*0\s+!LICEN[CS]E\b(.*)$", re.IGNORECASE)
_LIC_GLUE = re.compile(r"(?<=\S)0\s+!")
_CC_BY = re.compile(r"\bccal\s+version\s+(2\.0|4\.0)\b|\bcc\s*by\s+(2\.0|4\.0)\b|"
                    r"\bcreative\s+commons\s+attribution\s+(2\.0|4\.0)\b")


def licence_ok(text):
    """True when a licence line is CC BY 2.0 or CC BY 4.0 (CCAL version 2.0 or 4.0 is the repository's wording
    for them). ShareAlike, non-commercial, empty and unknown lines are not."""
    t = " ".join((text or "").lower().replace("-", " ").split())
    if not t or "non commercial" in t or "noncommercial" in t or re.search(r"\bsa\b|share ?alike", t):
        return False
    return bool(_CC_BY.search(t))


def block_licences(text):
    """[(block name, licence line or None, accepted, reason)] for every `0 FILE` block of an LDraw text (the
    lines before a first `0 FILE` are one block, named ""). A block may carry more than one licence line (a part
    file with connector data added by another author does); it is kept only when every one of them is CC BY, and
    the line reported is then the first one that is not. A block with no licence line takes the first licence line
    of the first block. A licence line with another meta line glued to its end is cut back to the licence."""
    blocks = []
    cur = None
    for ln in text.splitlines():
        if re.match(r"^\s*0\s+FILE\b", ln):
            cur = {"block": ln.strip()[6:].strip(), "licences": []}
            blocks.append(cur)
            continue
        if cur is None:
            if not ln.strip():
                continue
            cur = {"block": "", "licences": []}
            blocks.append(cur)
        m = _LIC_LINE.match(ln)
        if m:
            cur["licences"].append(_LIC_GLUE.split(m.group(1), 1)[0].strip())
    header = blocks[0]["licences"][0] if blocks and blocks[0]["licences"] else None
    out = []
    for b in blocks:
        own = bool(b["licences"])
        bad = [x for x in b["licences"] if not licence_ok(x)]
        lic = bad[0] if bad else (b["licences"][0] if own else header)
        ok = not bad and licence_ok(lic)
        reason = "" if ok else ("no licence line" if not lic else
                                "not CC BY 2.0 or 4.0" + ("" if own else " (the file's header licence)"))
        out.append((b["block"], lic, ok, reason))
    return out


def sanitised_text(text, refused):
    """The LDraw text with the lines inside every refused block removed (its `0 FILE` line stays, so a
    reference to it still finds a block, now empty). `refused` is a set of block names."""
    out = []
    skipping = False
    first = True
    for ln in text.splitlines():
        if re.match(r"^\s*0\s+FILE\b", ln):
            name = ln.strip()[6:].strip()
            skipping = name in refused
            out.append(ln)
            first = False
            continue
        if first:
            first = False
            skipping = "" in refused
        if not skipping:
            out.append(ln)
    return "\n".join(out) + "\n"


# ----------------------------------------------------------------------------------------- worker

class Timeout(Exception):
    pass


_HAS_ALARM = hasattr(signal, "SIGALRM")
_DEADLINE = [None]


def _alarm(_s, _f):
    raise Timeout()


def _tick():
    """Cooperative time limit, the only one where there is no alarm signal (Windows); a cheap extra check
    where there is one."""
    d = _DEADLINE[0]
    if d is not None and time.monotonic() > d:
        raise Timeout()


def _timer_start(cap):
    _DEADLINE[0] = time.monotonic() + cap
    if _HAS_ALARM:
        signal.alarm(int(cap))


def _timer_stop():
    _DEADLINE[0] = None
    if _HAS_ALARM:
        signal.alarm(0)


_TAG = {}
_ROLE = {}
_KIND = {}
_BOX = {}


def _init(out=None):
    global OUT, RAW
    if out:
        OUT = out
        RAW = os.path.join(out, "raw")
    from skridtvis import conn, ldraw
    pid = os.getpid()
    tmpd = os.path.join(OUT, "tmp")
    os.makedirs(tmpd, exist_ok=True)
    ldraw.CACHE = os.path.join(tmpd, f"partinfo.{pid}.json")
    ldraw.LATTICE_CACHE = os.path.join(tmpd, f"lattice.{pid}.json")
    orig = conn.world

    def tagged(fp, model=None):
        base = conn.points(fp.part, model)
        out = orig(fp, model)
        for k, c in enumerate(out):
            _TAG[id(c)] = (k, base[k])
        return out
    conn.world = tagged
    if _HAS_ALARM:
        signal.signal(signal.SIGALRM, _alarm)


def part_kind(part):
    """'minifig', 'sticker', 'flex' or '' from the LDraw title."""
    from skridtvis import ldraw
    k = _KIND.get(part)
    if k is None:
        try:
            t = ldraw.title(part) or ""
        except Exception:
            t = ""
        tl = t.lower().lstrip("~_=")
        if tl.startswith("minifig") or tl.startswith("figure ") or "minifig " in tl[:30]:
            k = "minifig"
        elif "sticker" in tl:
            k = "sticker"
        elif ("string" in tl or "hose" in tl or "cable" in tl or "lsynth" in tl or "band" in tl[:12]
              or "rubber belt" in tl or "chain" in tl[:12] or "segment" in tl or "tube" in tl[:10]
              or tl.startswith("cylinder") or tl.startswith("electric wire")):
            k = "flex"
        elif not ldraw._find(part.lower() if part.lower().endswith(".dat") else part.lower() + ".dat"):
            k = "embedded"      # a part block carried inside the model file (LSynth output, custom parts)
        elif part.lower().replace(".dat", "").replace("\\", "/").split("/")[0] in ("s", "48", "8") \
                or re.match(r"^\d+-\d+[a-z]", part.lower()):
            k = "primitive"
        else:
            k = ""
        _KIND[part] = k
    return k


def roles_of(part, model):
    """[role] per part-frame connector, from the engine's own card vocabulary."""
    from skridtvis import conn, joint, ldraw
    key = part.lower()
    got = _ROLE.get(key)
    if got is not None:
        return got
    cs = conn.points(part, model)
    try:
        bottom = ldraw.info(ldraw.canonical(part))["max"][1]
    except Exception:
        bottom = None
    out = []
    try:   # the card's words (joint.words_for), so a joint reads as a person would name it
        words = joint.words_for(ldraw.canonical(part), cs, bottom)
    except Exception:
        words = [None] * len(cs)
    for c, w in zip(cs, words):
        try:
            r = w or joint.role(c, bottom)
        except Exception:
            r = "?"
        try:
            side = joint.side_word(joint.outward(c))
        except Exception:
            side = "angled"
        out.append((r, side, joint.outward(c)))
    _ROLE[key] = out
    return out


def box_of(fp):
    from skridtvis import ldraw
    key = fp.part.lower()
    b = _BOX.get(key)
    if b is None:
        try:
            inf = ldraw.info(ldraw.canonical(fp.part))
            b = (tuple(inf["min"]), tuple(inf["max"]))
        except Exception:
            b = False
        _BOX[key] = b
    if not b:
        return None
    lo, hi = b
    pts = [app(fp.R, (x, y, z)) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
    return (tuple(min(p[k] for p in pts) + fp.pos[k] for k in range(3)),
            tuple(max(p[k] for p in pts) + fp.pos[k] for k in range(3)))


def orient_class(a):
    if a < 5:
        return "up"
    if a > 175:
        return "down"
    if abs(a - 90) < 5:
        return "side"
    return f"off{int(5 * round(a / 5))}"


def rel(fa, fb):
    """Pose of b in a's frame: (R, pos)."""
    Rt = tr(fa.R)
    d = tuple(fb.pos[k] - fa.pos[k] for k in range(3))
    return mul(Rt, fb.R), app(Rt, d)


_YROT = [(1, 0, 0, 0, 1, 0, 0, 0, 1), (0, 0, 1, 0, 1, 0, -1, 0, 0), (-1, 0, 0, 0, 1, 0, 0, 0, -1),
         (0, 0, -1, 0, 1, 0, 1, 0, 0)]
_SYM = {}


def anchor_syms(part):
    """The quarter turns about the part's own up axis that map its body box onto itself (so a placement
    on a 2 x 2 plate's left and right count once). A box test, so it can over-fold a part whose box is
    symmetric and its shape is not; accepted for counting."""
    from skridtvis import ldraw
    k = part.lower()
    got = _SYM.get(k)
    if got is not None:
        return got
    out = [_YROT[0]]
    try:
        inf = ldraw.info(ldraw.canonical(part))
        lo, hi = inf["min"], inf["max"]
        sx = abs(lo[0] + hi[0]) < 0.5
        sz = abs(lo[2] + hi[2]) < 0.5
        sq = abs((hi[0] - lo[0]) - (hi[2] - lo[2])) < 0.5
        if sx and sz:
            out.append(_YROT[2])
            if sq:
                out += [_YROT[1], _YROT[3]]
    except Exception:
        pass
    _SYM[k] = out
    return out


def canon_key(sub, fl):
    """Position- and colour-free key of a set of parts: the smallest over anchors (and over the anchor's
    box symmetries) of the sorted (part, relative turn, relative position) of the others in the
    anchor's frame. Returns (key, anchor index, symmetry turn used)."""
    best = None
    for a in sub:
        fa = fl[a]
        for S in anchor_syms(fa.part):
            items = []
            for b in sub:
                if b == a:
                    continue
                R, p = rel(fa, fl[b])
                R, p = mul(S, R), app(S, p)
                items.append((norm(fl[b].part), rkey(R), pkey(p)))
            k = (norm(fa.part), tuple(sorted(items)))
            if best is None or k < best[0]:
                best = (k, a, S)
    return best


def mine_one(path, cap):
    from skridtvis import conn, ldr_io, solid
    t0 = time.time()
    fname = os.path.basename(path)
    rec = {"file": fname, "set": set_of(fname), "status": "ok"}
    _TAG.clear()
    _ROLE.clear()   # a model's own embedded file can share a library part's name (10251's 22885.dat):
                    # conn.points is per model, so a role list cached from another model can be the wrong length
    _timer_start(cap)
    tmp_model = None
    try:
        with open(path, "rb") as fh:
            text = fh.read().decode("utf-8", "replace")
        lic = block_licences(text)
        refused = {b: (l, why) for b, l, ok, why in lic if not ok}
        rec["blocks"] = len(lic)
        rec["licence_refused"] = [{"block": b, "licence": l, "why": why} for b, (l, why) in refused.items()]
        use = path
        if refused:
            fd, tmp_model = tempfile.mkstemp(suffix=os.path.splitext(fname)[1] or ".ldr", prefix="licence-")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(sanitised_text(text, set(refused)))
            use = tmp_model
        m = ldr_io.Model(use)
        fl = m.flat()
        rec["parts"] = len(fl)
        kinds = [part_kind(fp.part) for fp in fl]
        rows = []
        missing = collections.Counter()
        noconn = collections.Counter()
        for fp in fl:
            _tick()
            try:
                rows.append(roles_of(fp.part, m))
            except Exception:
                rows.append([])
                missing[norm(fp.part)] += 1
                continue
            if not rows[-1]:
                noconn[fp.part.lower().replace(".dat", "")] += 1
        rec["noconn"] = dict(noconn)
        rec["missing"] = dict(missing)
        g = conn.graph(m, parts=fl)
        comps = g.components()
        comp_of = {}
        for ci, cc in enumerate(comps):
            for i in cc:
                comp_of[i] = ci
        # the main body: the biggest component counted over non-noise parts
        size = collections.Counter(comp_of[i] for i in range(len(fl)) if not kinds[i])
        main = size.most_common(1)[0][0] if size else 0
        body = [i for i in range(len(fl)) if not kinds[i]]
        rec["body_parts"] = len(body)
        rec["in_main"] = sum(1 for i in body if comp_of[i] == main)
        rec["components"] = len({comp_of[i] for i in body})
        big = {c for c, n in size.items() if n >= 10}
        rec["in_big"] = sum(1 for i in body if comp_of[i] in big)
        rec["isolated_body"] = sum(1 for i in body if not any(True for _ in ()) and len(comps[comp_of[i]]) == 1)
        rec["kinds"] = dict(collections.Counter(k for k in kinds if k))

        # ---------------------------------------------------------------- joints
        joints = []
        adj = collections.defaultdict(set)
        pair_joint = {}
        for (i, j), es in g.part_edges():
            _tick()
            best = None
            for (kind, ci, cj) in es:
                ti, tj = _TAG.get(id(ci)), _TAG.get(id(cj))
                if ti is None or tj is None:
                    continue
                ri, rj = rows[i][ti[0]], rows[j][tj[0]]
                # host: the male side; a genderless pair (hinge fingers) keeps the file order
                if ci.gender == "F" and cj.gender == "M":
                    h, gu, th, tg, rh, rg, ch = j, i, tj, ti, rj, ri, cj
                else:
                    h, gu, th, tg, rh, rg, ch = i, j, ti, tj, ri, rj, ci
                rp = f"{rh[0]}>{rg[0]}"
                w = app(fl[h].R, rh[2])
                wa = ang(w, UP)
                score = 0 if (rh[0] == "stud" and wa < 5) else 1
                cand = (score, rp, h, gu, th[0], tg[0], rh, rg, wa, kind)
                if best is None or cand[0] > best[0]:
                    best = cand
            if best is None:
                continue
            score, rp, h, gu, kh, kg, rh, rg, wa, kind = best
            fh, fg = fl[h], fl[gu]
            hside = rh[1] if rh[1] in ("top", "bottom", "angled") else "side"
            upa = ang(app(fh.R, UP), app(fg.R, UP))
            Rrel, prel = rel(fh, fg)
            joints.append({
                "h": norm(fh.part), "g": norm(fg.part), "roles": rp, "kind": kind,
                "w": orient_class(wa), "wa": round(wa, 1), "hs": hside, "turn": round(upa, 1),
                "rot": round(rot_angle(Rrel), 1), "n": len(es),
                "noise": bool(kinds[h] or kinds[gu]), "hi": h, "gi": gu, "kh": kh, "kg": kg,
                "plain": hside == "top" and upa < 5 and rp in PLAIN_ROLES,
            })
            adj[h].add(gu)
            adj[gu].add(h)
            pair_joint[(min(h, gu), max(h, gu))] = len(joints) - 1
        rec["joints"] = joints

        # ---------------------------------------------------------------- (c) joined but colliding
        coll = []
        seen = {}
        if time.time() - t0 < cap * 0.4:
            for (a, b), ji in pair_joint.items():
                _tick()
                fa, fb = fl[a], fl[b]
                R, p = rel(fa, fb)
                k = (norm(fa.part), norm(fb.part), rkey(R), pkey(p))
                if k in seen:
                    v = seen[k]
                else:
                    try:
                        v = solid.overlap(fa.part, fa.pos, fa.R, fb.part, fb.pos, fb.R)
                    except Exception:
                        v = -1
                    seen[k] = v
                if v > OVERLAP_FLAG:
                    coll.append({"a": norm(fa.part), "b": norm(fb.part), "v": round(v, 1),
                                 "roles": joints[ji]["roles"], "R": rkey(R), "p": pkey(p),
                                 "ia": a + 1, "ib": b + 1})
                if time.time() - t0 > cap * 0.7:
                    rec["coll_cut"] = True
                    break
        else:
            rec["coll_cut"] = True
        rec["coll"] = coll

        # ---------------------------------------------------------------- (b) touching, unjoined, one off the body
        boxes = [box_of(fp) for fp in fl]
        grid = collections.defaultdict(list)
        G = 40.0
        for i, b in enumerate(boxes):
            if b is None or kinds[i]:
                continue
            for x in range(int(math.floor(b[0][0] / G)), int(math.floor(b[1][0] / G)) + 1):
                for y in range(int(math.floor(b[0][1] / G)), int(math.floor(b[1][1] / G)) + 1):
                    for z in range(int(math.floor(b[0][2] / G)), int(math.floor(b[1][2] / G)) + 1):
                        grid[(x, y, z)].append(i)
        near = set()
        for cell, ids in grid.items():
            _tick()
            if len(ids) > 400:
                continue
            for x in range(len(ids)):
                for y in range(x + 1, len(ids)):
                    a, b = ids[x], ids[y]
                    if a > b:
                        a, b = b, a
                    if (a, b) in near or (a, b) in pair_joint:
                        continue
                    if comp_of[a] == comp_of[b]:
                        continue
                    if comp_of[a] == main or comp_of[b] == main or len(comps[comp_of[a]]) == 1 \
                            or len(comps[comp_of[b]]) == 1:
                        ba, bb = boxes[a], boxes[b]
                        if all(ba[0][k] <= bb[1][k] + 0.5 and bb[0][k] <= ba[1][k] + 0.5 for k in range(3)):
                            near.add((a, b))
        gaps = []
        for (a, b) in near:
            na, nb = norm(fl[a].part), norm(fl[b].part)
            if (na, nb) > (nb, na):
                a, b, na, nb = b, a, nb, na
            R, p = rel(fl[a], fl[b])
            if na == nb:   # the same part twice: key from the lower-indexed... keep both orders comparable
                R2, p2 = rel(fl[b], fl[a])
                if (rkey(R2), pkey(p2)) < (rkey(R), pkey(p)):
                    R, p, a, b = R2, p2, b, a
            gaps.append({"a": na, "b": nb, "R": rkey(R), "p": pkey(p), "ia": a + 1, "ib": b + 1,
                         "ra": len(rows[a]), "rb": len(rows[b])})
        rec["gaps"] = gaps

        # ---------------------------------------------------------------- motifs (2 and 3 parts)
        motifs = {}

        def add(sub, edges):
            key, anchor, S = canon_key(sub, fl)
            ks = json.dumps(key)
            if ks in motifs:
                return
            fa = fl[anchor]
            parts = []
            for i in sub:
                R, p = rel(fa, fl[i])
                R, p = mul(S, R), app(S, p)
                parts.append({"i": i, "part": norm(fl[i].part), "raw": fl[i].part.lower().replace(".dat", ""),
                              "R": rkey(R), "p": [round(x, 2) for x in p]})
            motifs[ks] = {"anchor": anchor, "parts": parts,
                          "edges": [(joints[e]["hi"], joints[e]["gi"], joints[e]["kh"], joints[e]["kg"],
                                     joints[e]["roles"]) for e in edges]}

        for e, jt in enumerate(joints):
            _tick()
            if jt["plain"] or jt["noise"]:
                continue
            a, b = jt["hi"], jt["gi"]
            add((a, b), [e])
            for x in (a, b):
                if len(adj[x]) > 12:
                    continue
                for c in adj[x]:
                    if c in (a, b) or kinds[c]:
                        continue
                    e2 = pair_joint[(min(x, c), max(x, c))]
                    add(tuple(sorted((a, b, c))), [e, e2])
            if len(motifs) > 3000:
                rec["motif_cut"] = True
                break
        rec["motifs"] = motifs
    except Timeout:
        rec["status"] = "timeout"
    except Exception as ex:   # a model the engine cannot read is a finding, not a crash
        rec["status"] = "error"
        rec["error"] = f"{type(ex).__name__}: {ex}"[:300]
    finally:
        _timer_stop()
        if tmp_model and os.path.exists(tmp_model):
            os.remove(tmp_model)
    rec["secs"] = round(time.time() - t0, 2)
    return rec


def _work(args):
    path, cap = args
    rec = mine_one(path, cap)
    dst = os.path.join(RAW, os.path.basename(path) + ".json")
    tmp = dst + f".{os.getpid()}.tmp"
    with open(tmp, "w") as f:
        json.dump(rec, f, separators=(",", ":"))
    os.replace(tmp, dst)
    return rec["file"], rec["status"], rec["secs"], rec.get("parts"), rec.get("licence_refused") or []


def main(argv):
    import argparse
    import multiprocessing as mp
    ap = argparse.ArgumentParser(
        prog="omr_mine",
        description="Mine a folder of LDraw set models (.mpd and .ldr, from https://library.ldraw.org/omr) for "
                    "how joints are really used. Reads the models and the parts library the engine uses "
                    "(SKRIDTVIS_LDRAW, SKRIDTVIS_SHADOW); writes one JSON record per model to OUT/raw/. The tables are "
                    "made from those records by tools/omr_agg.py. Blocks whose licence is not CC BY 2.0 or "
                    "4.0 are kept out and listed in the record.")
    ap.add_argument("--models", help="the folder of set models; every .mpd and .ldr file in it is read "
                                     "(default: the environment variable SKRIDTVIS_SET_MODELS)")
    ap.add_argument("--out", help="the folder to write into (default: the environment variable SKRIDTVIS_OMR_OUT)")
    ap.add_argument("--years", help="optional Rebrickable sets.csv (set_num, year), for the release years "
                                    "--since and --until use (default: the environment variable SKRIDTVIS_OMR_YEARS)")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 4) - 2), help="worker processes")
    ap.add_argument("--cap", type=float, default=180, help="seconds allowed per model")
    ap.add_argument("--since", type=int, default=0, help="only sets released in or after this year (needs --years)")
    ap.add_argument("--until", type=int, default=9999, help="only sets released in or before this year")
    ap.add_argument("--limit", type=int, default=0, help="mine at most this many models, smallest first")
    ap.add_argument("--only", default="", help="only model files whose name contains this text")
    if argv and argv[0] == "mine":
        argv = argv[1:]
    a = ap.parse_args(argv)
    models = a.models or os.environ.get("SKRIDTVIS_SET_MODELS") or os.environ.get("OMR_MODELS")
    out = a.out or os.environ.get("SKRIDTVIS_OMR_OUT")
    years_csv = a.years or os.environ.get("SKRIDTVIS_OMR_YEARS")
    if not models or not os.path.isdir(models):
        print("omr_mine: give --models or set SKRIDTVIS_SET_MODELS to a folder of set model files "
              "(.mpd, .ldr) from https://library.ldraw.org/omr", file=sys.stderr)
        return 2
    if not out:
        print("omr_mine: give --out or set SKRIDTVIS_OMR_OUT to a folder this tool may write its records into",
              file=sys.stderr)
        return 2
    configure(models, years_csv, out)
    os.makedirs(RAW, exist_ok=True)
    years = load_years()
    todo = []
    for f in sorted(os.listdir(MODELS)):
        if not f.lower().endswith((".mpd", ".ldr")):
            continue
        if a.only and a.only not in f:
            continue
        y = years.get(set_of(f), 0)
        if not (a.since <= y <= a.until):
            continue
        if os.path.exists(os.path.join(RAW, f + ".json")):
            continue
        todo.append((os.path.getsize(os.path.join(MODELS, f)), f))
    todo.sort()          # small first: early tables arrive early
    if a.limit:
        todo = todo[:a.limit]
    print(f"{len(todo)} models to mine", flush=True)
    t0 = time.time()
    refused = []
    with mp.Pool(a.jobs, initializer=_init, initargs=(OUT,), maxtasksperchild=40) as pool:
        for n, (f, st, s, np_, lr) in enumerate(pool.imap_unordered(
                _work, [(os.path.join(MODELS, f), a.cap) for _sz, f in todo]), 1):
            if lr:
                refused.append((f, lr))
            if st != "ok" or n % 50 == 0:
                print(f"{n}/{len(todo)} {time.time() - t0:.0f}s {f} {st} {s}s {np_}", flush=True)
    for f, lr in sorted(refused):
        for r in lr:
            print(f"licence: {f}: block {r['block'] or '(header)'} kept out ({r['why']}): {r['licence']}", flush=True)
    print(f"done {time.time() - t0:.0f}s; {len(refused)} models had blocks kept out for their licence", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
