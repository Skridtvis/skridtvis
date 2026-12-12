# SPDX-License-Identifier: Apache-2.0
"""Tiny reference reader of a connection release: stdlib only, reads only the release's files, imports nothing from
the package. Usage: python3 conn_ref_reader.py RELEASE_DIR. It prints what it compares (COVER) and checks SHA256SUMS."""
import hashlib, json, math, os, pathlib, sys
rd = lambda *p: json.loads(pathlib.Path(os.path.join(*p)).read_text())  # noqa: E731
LEN, COS, EPS, CE, OVMIN, RTOL, CTOL, ACR, TOUCH = 1e-6, 0.99, 1e-6, 1e-9, 1.0, 1.0, 1.5, 0.5, 0.01
def mm(a, b): return [sum(a[r*3+k]*b[k*3+c] for k in range(3)) for r in range(3) for c in range(3)]
def ap(m, v): return [m[r*3]*v[0]+m[r*3+1]*v[1]+m[r*3+2]*v[2] for r in range(3)]
dot, sub, cross = (lambda a, b: a[0]*b[0]+a[1]*b[1]+a[2]*b[2]), (lambda a, b: [a[0]-b[0], a[1]-b[1], a[2]-b[2]]), (lambda a, b: [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]])  # noqa: E731
def axis(R): v = ap(R, (0, -1, 0)); return [x/(math.sqrt(dot(v, v)) or 1.0) for x in v]
def aa(p, q, t): d = sub(q, p); al = dot(d, t); return abs(al), math.sqrt(max(0.0, dot(d, d)-al*al))
def aligned(a, b): return abs(dot(axis(a["R"]), axis(b["R"]))) >= COS-CE
def fam(v): return "R" if v in ("_L", "L_") else v
def safe(root, f): return os.path.join(root, f) if isinstance(f, str) and f and "\\" not in f and "\0" not in f and not os.path.isabs(f) and f[1:2] != ":" and ".." not in f.split("/") and os.path.commonpath([os.path.realpath(root), os.path.realpath(os.path.join(root, f))]) == os.path.realpath(root) else (_ for _ in ()).throw(ValueError(f"the release names a file outside its folder: {f!r}"))  # a file the release names: a plain relative path inside the release folder, else ValueError
def name(ref): n = ref.lower(); return (n[:-4] if n.endswith(".dat") else n).replace("\\", "__").replace("/", "__")
class Release:
    def __init__(s, root): s.root, s.idx = root, rd(root, "manifest.json")["index"]
    def part(s, ref): e = s.idx[name(ref)]; return rd(safe(s.root, e["file"])) if e.get("file") else {"ref": ref, "snaps": []}
    def world(s, pl):
        p = s.part(pl["ref"]); out = []
        for sn in p["snaps"]:
            sh = p["shapes"][sn[0]]
            pos = [a+b for a, b in zip(ap(pl["rot"], sn[1:4]), pl["pos"])]
            out.append(dict(sh, pos=pos, R=mm(pl["rot"], sn[4] if len(sn) > 4 else sh["ori"]),
                            owner=name(p["ref"]), click=bool(p.get("click"))))
        return out
def ivals(c, ref, t):
    sg = 1.0 if dot(axis(c["R"]), t) >= 0 else -1.0; s = dot(sub(c["pos"], ref), t)
    off = -sum(x[2] for x in c["secs"])/2.0 if c["center"] else 0.0; out = []
    for v, r, ln in c["secs"]:
        a, b = s+sg*off, s+sg*(off+ln); out.append((fam(v), r, min(a, b), max(a, b))); off += ln
    return out
def fit(fv, fr, mv, mr, clip):
    if clip: return abs(mr-fr) <= CTOL+LEN
    if fv == "A": return mv == "A" and abs(mr-fr) <= RTOL+LEN
    if fv == "S": return abs(mr-fr) <= RTOL+LEN or (abs(fr-16) <= 0.01 and mv in "RA" and abs(mr-6) <= RTOL+LEN)
    return fv == "R" and mv in ("R", "S", "A") and abs(mr-fr) <= RTOL+LEN
def best(f, m, clip=False):
    t = axis(f["R"]); b = None
    for fv, fr, flo, fhi in ivals(f, f["pos"], t):
        for mv, mr, mlo, mhi in ivals(m, f["pos"], t):
            if fit(fv, fr, mv, mr, clip) and (b is None or min(fhi, mhi)-max(flo, mlo) > b[2]+LEN):
                b = (fv, mv, min(fhi, mhi)-max(flo, mlo))
    return b or (None, None, None)
def stop(f, m): t = axis(f["R"]); return max([min(fh, mh)-max(fl, ml) for _, fr, fl, fh in ivals(f, f["pos"], t) for _, mr, ml, mh in ivals(m, f["pos"], t) if mr > fr+RTOL+LEN] + [0.0])  # 1.12
def perp(R, t):
    for c in ((R[0], R[3], R[6]), (R[2], R[5], R[8])):
        d = dot(c, t); p = [c[k]-d*t[k] for k in range(3)]; n = math.sqrt(dot(p, p))
        if n > 1e-6: return [x/n for x in p]
def roll_ok(f, m, t):
    a, b = perp(f["R"], t), perp(m["R"], t)
    if a is None or b is None: return True
    g = math.degrees(math.atan2(dot(cross(a, b), t), max(-1, min(1, dot(a, b))))) % 90.0
    return math.cos(math.radians(min(g, 90-g))) >= COS-CE
def fingers(c):
    off, g, out = -sum(c["fingers"]["seq"])/2.0, c["fingers"]["gender"], []
    for w in c["fingers"]["seq"]:
        out.append((g, off, off+w)); off += w; g = "F" if g == "M" else "M"
    return out
def meet(a, b):
    k = {a["kind"], b["kind"]}
    if k == {"cyl"} or k == {"cyl", "clip"}:
        clip = k == {"cyl", "clip"}
        f, m = ((a, b) if a["kind"] == "clip" else (b, a)) if clip else ((a, b) if a["gender"] == "F" else (b, a))
        if m["gender"] != "M" or (not clip and f["gender"] != "F") or a["group"] != b["group"] or not aligned(a, b):
            return False
        fv, mv, ov = best(f, m, clip)
        if ov is None or ov < OVMIN-LEN: return False
        if not clip and (fv == "A" or (fv == "S" and mv == "S")) and not roll_ok(f, m, axis(f["R"])): return False
        return aa(f["pos"], m["pos"], axis(f["R"]))[1] <= ACR+LEN and (clip or not (all(x.get("verified") and x.get("word") in ("pin", "axle") for x in (f, m)) and stop(f, m) > ACR+LEN))  # 1.12 stop (STOP_TOL = ACROSS_TOL)
    if k == {"finger"}:
        if a["group"] != b["group"] or not aligned(a, b): return False
        t = axis(a["R"])
        if aa(a["pos"], b["pos"], t)[1] > ACR+LEN: return False
        sg = 1.0 if dot(t, axis(b["R"])) >= 0 else -1.0; s = dot(sub(b["pos"], a["pos"]), t); tot = 0.0
        for ga, lo, hi in fingers(a):
            for gb, l2, h2 in fingers(b):
                p, q = sorted((s+sg*l2, s+sg*h2)); ov = min(hi, q)-max(lo, p)
                if ov <= TOUCH+LEN: continue
                if ga == gb: return False
                tot += ov
        return tot >= OVMIN-LEN
    if a["kind"] != b["kind"] or a["kind"] not in ("gen", "sph") or not a["gender"] or not b["gender"] \
            or a["gender"] == b["gender"] or (a["kind"] == "gen" and a["group"] != b["group"]):
        return False
    if a["kind"] == "sph": return math.dist(a["pos"], b["pos"]) <= ACR+LEN
    s = a if b["owner"] in (a.get("seat") or {}) else (b if a["owner"] in (b.get("seat") or {}) else None)
    if s is None:
        if math.dist(a["pos"], b["pos"]) > ACR+LEN: return False
    else:
        o = b if s is a else a; t = axis(s["R"]); d = sub(o["pos"], s["pos"]); al = dot(d, t)
        lo, hi, *w = s["seat"][o["owner"]]; lim = max([ACR]+w[:1]) if s["group"] == "wheelmount" else ACR  # 1.11 allowance
        if math.sqrt(max(0, dot(d, d)-al*al)) > lim+LEN or not lo-ACR-LEN <= al <= hi+ACR+LEN: return False
    s = a if a.get("turns") else (b if b.get("turns") else None)
    if s is not None:
        R = s["R"]; q = mm([R[0], R[3], R[6], R[1], R[4], R[7], R[2], R[5], R[8]], (b if s is a else a)["R"])
        if not any((sum(x*y for x, y in zip(tt, q))-1)/2 >= COS-CE for tt in s["turns"]): return False
    g, ba, bb = str(a["group"] or ""), a.get("bounding") or [""], b.get("bounding") or [""]; t = g in ("tyreseat", "tyre", "wheelmount") or g[:3] == "rim"; f, m = (ba, bb) if a["gender"] == "F" else (bb, ba)
    if t and not aligned(a, b) or g in ("tyreseat", "wheelmount") and (ba[0] != "cyl" or bb[0] != "cyl" or abs(ba[1]-bb[1]) > RTOL+LEN) or g == "wheelmount" and f[3:4] == ["A"] != m[3:4]: return False  # rules.md 1.10, 1.11
    if "size" in (a.get("match"), b.get("match")) and (a.get("bounding") or [""])[0] == "sph" == (b.get("bounding") or [""])[0]:
        return abs(a["bounding"][1]-b["bounding"][1]) <= RTOL+LEN
    return True
def one_edge(w, ms):  # rules.md 2: one male meeting coaxial overlapping females of one part keeps the best
    grp, drop = {}, set()
    for m in ms:
        a, b = w[0][m[0]], w[1][m[1]]
        if {a["kind"], b["kind"]} <= {"cyl", "clip"}:
            male_first = a["gender"] == "M" if a["kind"] == b["kind"] else a["kind"] == "cyl"
            grp.setdefault((0, m[0]) if male_first else (1, m[1]), []).append((m, b if male_first else a, a if male_first else b))
    for g in grp.values():
        cl = []
        for it in sorted(g, key=lambda x: x[0]):
            f = it[1]; t = None
            for rep, mem in cl:
                tr = axis(rep["R"])
                if abs(dot(tr, axis(f["R"]))) >= COS-CE and aa(rep["pos"], f["pos"], tr)[1] <= 2.0+LEN and any(
                        min(h1, h2)-max(l1, l2) > LEN for _, _, l1, h1 in ivals(rep, rep["pos"], tr)
                        for _, _, l2, h2 in ivals(f, rep["pos"], tr)):
                    mem.append(it); t = 1; break
            if t is None: cl.append((f, [it]))
        for _, mem in cl:
            ovs = [(best(f, m, f["kind"] == "clip")[2] or -1e9, x) for x, f, m in mem]
            top = ovs[0]; [top := o for o in ovs[1:] if o[0] > top[0]+LEN]
            drop |= {x for _, x in ovs if x != top[1]}
    return [m for m in ms if m not in drop]
def four(w, ms, skip=()):  # rules.md 1.9; two parts that already share an edge take no four edge
    out = []
    for g in (0, 1) if not ms else ():
        for fi, f in enumerate(w[g]):
            if (g, fi) in skip or f["kind"] != "cyl" or f["gender"] != "F" or not f["secs"] or f["secs"][0][0] not in "RS" \
                    or abs(f["secs"][0][1]-6) > 0.6: continue
            t, ss = axis(f["R"]), []
            for si, s in enumerate(w[1-g]):
                rs = [x for x in (s["secs"] or []) if x[0] == "R"]
                if s["kind"] == "cyl" and s["gender"] == "M" and rs and all(abs(x[1]-6) <= 0.6 for x in rs) and \
                        sum(x[2] for x in rs) <= 5+1e-6 and aligned(f, s) and dot(t, axis(s["R"])) >= 0:
                    al, ac = aa(f["pos"], s["pos"], t)
                    if al <= 0.75 and abs(ac-10*math.sqrt(2)) <= 0.75: ss.append((si, s))
            if len(ss) >= 4 and math.dist([sum(s["pos"][k] for _, s in ss)/len(ss) for k in range(3)], f["pos"]) <= 0.75:
                out.append((fi, ss[0][0]) if g == 0 else (ss[0][0], fi))
    return out
def turn(w, ms, fs):
    es = [(w[0][a], w[1][b]) for a, b in ms+fs]
    if not es: return None
    t0, p0 = axis(es[0][0]["R"]), es[0][0]["pos"]
    if len(es) > 1 and any(abs(abs(dot(axis(c["R"]), t0))-1) > 1e-3 or aa(p0, c["pos"], t0)[1] > ACR+LEN
                           for e in es[1:] for c in e): return "fixed"
    a, b = es[0]; k = {a["kind"], b["kind"]}
    if fs and not ms: return "free"
    if k == {"cyl"}:
        for x, y in (e for e in es if e[0]["kind"] == "cyl"):  # a gen mount beside a cyl edge has no sections
            f, m = (x, y) if x["gender"] == "F" else (y, x); t = axis(f["R"])
            if any(fv == "A" and mv == "A" and min(h1, h2)-max(l1, l2) >= OVMIN-LEN for fv, _, l1, h1 in ivals(f, f["pos"], t)
                   for mv, _, l2, h2 in ivals(m, f["pos"], t)) or best(f, m)[0:2] == ("S", "S"): return "steps"
        return "free"
    if k == {"finger"}: return "detents" if a["click"] or b["click"] else "free"
    if "sph" in k or any((c.get("bounding") or [""])[0] == "sph" for c in (a, b)): return "ball"
    if k == {"gen"} and (a.get("turns") or b.get("turns")): return "turns"
    return "free"
def held(w, ms):
    a, b = w[0][ms[0][0]], w[1][ms[0][1]]; t = axis(a["R"]); pa, pb = [perp((c["R"][0], 0, 0, c["R"][3], 0, 0, c["R"][6], 0, 0), t) for c in (a, b)]
    d = math.degrees(math.atan2(dot(cross(pa, pb), t), dot(pa, pb))) % 360.0; return abs(d-round(d/22.5)*22.5) <= 1.0
COVER = {"joins": "edges (rules.md 1, 2, 1.9), the turn rule's name and held (7)", "pairs": "edges (1, 2, 1.9)", "models": "edges (1, 2, 1.9)"}
def edges(rel, pl, skip=()):  # the edges between two placed parts: meet, one edge (2), four (1.9)
    w = [rel.world(p) for p in pl]; ms = one_edge(w, [(i, j) for i, a in enumerate(w[0]) for j, b in enumerate(w[1]) if meet(a, b)])
    return w, ms, four(w, ms, skip)
def case_ok(rel, k, c):
    e, pl = c["expect"], c["placements"]
    if k == "models":
        got, ws = set(), {}
        for x, y in ((x, y) for x in range(len(pl)) for y in range(x+1, len(pl))):
            w, ms, _ = ws[x, y] = edges(rel, [pl[x], pl[y]]); got |= {frozenset([(x, a), (y, b)]) for a, b in ms}
        used = {q for ed in got for q in ed}
        for (x, y), (w, ms, _) in ws.items():
            got |= {frozenset([(x, a), (y, b)]) for a, b in four(w, ms, {(0, i) for q, i in used if q == x} | {(1, i) for q, i in used if q == y})}
        return got == {frozenset(map(tuple, p)) for p in e["edges"]}
    w, ms, fs = edges(rel, pl)
    ok = {frozenset([(0, a), (1, b)]) for a, b in ms+fs} == {frozenset(map(tuple, p)) for p in (e["pairs"] or [])}
    if k == "pairs" or not ok: return ok
    return turn(w, ms, fs) == (e["turn"] or {}).get("rule") and ("held" not in e or held(w, ms) == e["held"])
def verify(root):  # the files against SHA256SUMS, and SHA256SUMS against the manifest's sha256sums
    h, sp = lambda f: hashlib.sha256(pathlib.Path(safe(root, f)).read_bytes()).hexdigest(), os.path.join(root, "SHA256SUMS")
    if not os.path.isfile(sp) or h("SHA256SUMS") != rd(root, "manifest.json").get("sha256sums"): return ["(SHA256SUMS missing or not the manifest's)"]
    return [f for s, f in (ln.split("  ", 1) for ln in pathlib.Path(sp).read_text().splitlines()) if not os.path.isfile(safe(root, f)) or h(f) != s]
def run(root, kinds=("joins",)):
    rel, vec, n, bad = Release(root), rd(root, "vectors.json"), 0, []
    for k in kinds:
        for c in vec.get(k) or []:
            n += 1; ok = False
            try: ok = case_ok(rel, k, c)
            except (KeyError, IndexError, TypeError, ValueError): pass
            bad += [] if ok else [c["name"]]
    return n, bad
if __name__ == "__main__":
    if len(sys.argv) != 2: print("usage: " + __doc__.split("Usage: ")[1].split(". It")[0], file=sys.stderr); sys.exit(2)
    try: files, (n, bad) = verify(sys.argv[1]), run(sys.argv[1], tuple(COVER))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as x: print(f"cannot read the release {sys.argv[1]}: {x}", file=sys.stderr); sys.exit(2)
    print("compares: " + "; ".join(f"{k}: {v}" for k, v in COVER.items()) + "; not: the freedom of rules.md 3 (rotate, slide)")
    print(f"{n - len(bad)} of {n} vectors agree" + ("; disagree: " + ", ".join(bad) if bad else "") + ("; files differ from SHA256SUMS: " + ", ".join(files) if files else "") + ("" if n else "; no case to check"))
    sys.exit(1 if bad or files or not n else 0)
