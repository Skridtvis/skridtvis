#!/usr/bin/env python3
"""render.py MODEL.ldr OUT.png [--pps 8] [--ss 2] [--az 0] [--el 8] [--crop fx0,fy0,fx1,fy1] [--light] [--views "0,8 35,18 90,8"]
A small renderer (C rasteriser beside this file, compiled on first use). Builds per-part triangle caches from the LDraw library.
Printed parts are drawn with their print, and fixed colours in a part's LDraw file (a lamp's lens) with those colours.
Studs are drawn plain, without lettering, always.
--views draws several views in one call instead of --az and --el: azimuth,elevation pairs in one quoted text (--views="-90,0 0,8" when the first
is negative). Each is written as OUT-az<az>-el<el>.png, and OUT.png holds them side by side (Pillow).
A line NOT DRAWN names the parts the LDraw library does not have.
--light draws dark colours (black, reddish brown, dark tones) lifted toward white, so that the shape of a dark model can
be judged. `mostly_dark(ldr)` says when a model needs it; Robot.save does both renders on its own."""
import os, re, sys, struct, zlib, subprocess, time, argparse, collections
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path: sys.path.insert(0, HERE)
from rast_name import rast_name
LD = os.environ.get("LDRAW_DIR", os.path.expanduser("~/ldraw"))
if not os.path.isfile(os.path.join(LD, "LDConfig.ldr")):
    sys.exit("render.py: no LDraw parts library at %s. Download complete.zip from https://library.ldraw.org/updates, "
             "unpack it, and set the environment variable LDRAW_DIR to the unpacked 'ldraw' folder." % LD)
CACHE = os.path.expanduser(os.environ.get("KIT_CACHE", HERE))  # compiled rasteriser, colour table, triangle cache
os.makedirs(CACHE, exist_ok=True)
_SRC = os.path.join(HERE, "rast.c")
RAST = os.path.join(CACHE, rast_name())  # its own name for every rast.c, system and processor: never a stale or a foreign program
if not os.path.exists(RAST):  # first use: compile the rasteriser
    r = subprocess.run([os.environ.get("CC", "cc"), "-O2", "-o", RAST, _SRC, "-lm"], capture_output=True, text=True)
    if r.returncode:
        sys.exit("render.py: could not compile rast.c (a C compiler is needed; set CC to choose one):\n" + r.stderr)
TRI = os.path.join(CACHE, "tricache-plain1")  # triangle caches with plain studs and with prints (older caches have lettered studs: not reused)
os.makedirs(TRI, exist_ok=True)
_idx = None
def find(name):
    global _idx
    if _idx is None:
        _idx = {}
        for sub, pre in (("p/48", "48\\"), ("p/8", "8\\"), ("parts/s", "s\\"), ("p", ""), ("parts", "")):
            d = os.path.join(LD, sub)
            if os.path.isdir(d):
                for f in os.listdir(d):
                    _idx[(pre + f).lower()] = os.path.join(d, f)
    return _idx.get(name.lower().replace("/", "\\"))
def plain(name):
    """The drawing without lettering: stud.dat for stud-logo4.dat and its like, None for the lettering itself (logo.dat, logo2.dat to logo5.dat).
    A print on a part (logo-police-text-01.dat) is the part's own and stays."""
    low = name.lower()
    if re.fullmatch(r"logo\d?\.dat", low): return None
    return re.sub(r"^(stud?\d*)-logo\d*\.dat$", r"\1.dat", low) if "-logo" in low else name
_files = {}
def lines(path):
    if path not in _files:
        _files[path] = [l.split() for l in open(path, errors="replace")]
    return _files[path]
def _code(t, outer):
    """The colour of one LDraw line inside a part: its own code, or `outer` for 16 (the part's colour) and 24 (the edge colour).
    A direct colour (0x2RRGGBB) becomes its number."""
    try: c = int(t, 0)
    except ValueError: return outer
    return outer if c in (16, 24) else c
def walk(name, m, o, acc, depth=0, col=16):
    """Triangles (three points and a colour code, 16 = the part's own) of a part into acc. Lettering on studs is left out."""
    name = plain(name)
    p = find(name) if name else None
    if not p or depth > 14: return
    for t in lines(p):
        if not t: continue
        if t[0] == "1" and len(t) >= 15:
            v = list(map(float, t[2:14]))
            a = v[3:12]
            so = (m[0]*v[0]+m[1]*v[1]+m[2]*v[2]+o[0], m[3]*v[0]+m[4]*v[1]+m[5]*v[2]+o[1], m[6]*v[0]+m[7]*v[1]+m[8]*v[2]+o[2])
            mm = [m[r*3]*a[c]+m[r*3+1]*a[3+c]+m[r*3+2]*a[6+c] for r in range(3) for c in range(3)]
            walk(" ".join(t[14:]), mm, so, acc, depth+1, _code(t[1], col))
        elif t[0] in ("3", "4"):
            n = 3 if t[0] == "3" else 4
            v = list(map(float, t[2:2+3*n])); pts = []; c = _code(t[1], col)
            for i in range(n):
                x, y, z = v[i*3:i*3+3]
                pts.append((m[0]*x+m[1]*y+m[2]*z+o[0], m[3]*x+m[4]*y+m[5]*z+o[1], m[6]*x+m[7]*y+m[8]*z+o[2]))
            acc.append((pts[0], pts[1], pts[2], c))
            if n == 4: acc.append((pts[0], pts[2], pts[3], c))
def _tri(part):
    return os.path.join(TRI, part.lower().replace("\\", "_").replace("/", "_") + ".tri")
def ensure(part):
    f = _tri(part)
    if os.path.exists(f): return
    acc = []; walk(part, [1,0,0,0,1,0,0,0,1], (0,0,0), acc); _write(f, acc)
def _write(f, acc):
    tmp = f + ".%d.tmp" % os.getpid()
    with open(tmp, "wb") as fh:  # n, n triangles, then m, m triangles to be drawn darker (none today), then n + m colour codes
        for group in (acc, ()):
            fh.write(struct.pack("<i", len(group)))
            for tri in group:
                fh.write(struct.pack("<9f", *[c for p in tri[:3] for c in p]))
        fh.write(struct.pack("<%di" % len(acc), *[tri[3] for tri in acc]))
    os.replace(tmp, f)  # atomic: several processes may share this cache
def _table():
    out = {}
    for l in open(os.path.join(LD, "LDConfig.ldr"), errors="replace"):
        t = l.split()
        if len(t) > 6 and t[1] == "!COLOUR":
            code = t[t.index("CODE")+1]; v = t[t.index("VALUE")+1]
            a = int(t[t.index("ALPHA")+1])/255 if "ALPHA" in t else 1
            out[int(code)] = (int(v[1:3],16), int(v[3:5],16), int(v[5:7],16), a)
    return out
DARK = 0.22  # relative luminance below which a colour counts as dark (black 0.01, reddish brown 0.05, dark tan 0.25)
def luminance(rgb):
    def lin(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb[:3]
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)
def colours(light=False):
    f = os.path.join(CACHE, "colours-light.txt" if light else "colours.txt")
    if not os.path.exists(f):
        out = []
        for code, (r, g, b, a) in sorted(_table().items()):
            if light and luminance((r, g, b)) < DARK:  # lift toward white, keeping the hue
                r, g, b = (int(c + (255 - c) * 0.62) for c in (r, g, b))
            out.append("%d %d %d %d %.3f" % (code, r, g, b, a))
        open(f, "w").write("\n".join(out)+"\n")
    return f
def flat(ldr):
    """The file to draw: where `ldr` holds sub-files of its own (several `0 FILE` blocks, or a bent part), a file beside the picture cache with
    every sub-file's lines in their place, as the first file sets it; else `ldr` itself. A sub-file nothing places is not drawn, as in any LDraw reader."""
    import re
    text = open(ldr, errors="replace").read()
    if "BENT PART" not in text and len(re.findall(r"^\s*0\s+FILE\s", text, re.M)) < 2: return ldr
    subs = {"(main)": []}; first = None; cur = "(main)"
    for l in text.splitlines():
        t = l.lstrip("﻿").split()
        if t[:2] == ["0", "FILE"] and len(t) > 2: cur = l.lstrip("﻿").split(None, 2)[2].strip().lower(); subs.setdefault(cur, []); first = first or cur
        elif t[:2] == ["0", "NOFILE"]: cur = "(nofile)"; subs.setdefault(cur, [])
        else: subs[cur].append(t)
    if any(t[:1] == ["1"] for t in subs["(main)"]) or first is None: first = "(main)"  # lines placed before the first 0 FILE: those are the model
    out = []; bent = {}
    import hashlib
    def one(name):  # a bent part is one body, as any part is: no lines where its drawn pieces meet
        if name not in bent:
            ls = subs.get(name, ()); bent[name] = None
            if any(t[:4] == ["0", "//", "BENT", "PART"] for t in ls):
                bent[name] = nm = "bent-%s.dat" % hashlib.sha1(repr(ls).encode()).hexdigest()[:16]
                if not os.path.exists(_tri(nm)):
                    acc = []
                    for t in ls:
                        if len(t) >= 15 and t[0] == "1": v = list(map(float, t[2:14])); walk(" ".join(t[14:]), v[3:], v[:3], acc, 1)
                    _write(_tri(nm), acc)
        return bent[name]
    def go(name, m, o, col, stack):
        for t in subs[name]:
            if len(t) < 15 or t[0] != "1": continue
            v = list(map(float, t[2:14])); a = v[3:]; c = col if t[1] in ("16", "24") and col is not None else t[1]; ref = " ".join(t[14:])
            p = [sum(m[r*3+k]*v[k] for k in range(3)) + o[r] for r in range(3)]; q = [sum(m[r*3+k]*a[k*3+j] for k in range(3)) for r in range(3) for j in range(3)]
            if one(ref.lower()): out.append("1 %s %s %s" % (c, " ".join("%.7g" % x for x in p + q), one(ref.lower())))
            elif ref.lower() in stack: continue  # a sub-file that places itself, at once or through others: not drawn again, as the checks reader leaves that line out
            elif ref.lower() in subs and len(stack) < 16: go(ref.lower(), q, p, c, stack + (ref.lower(),))
            else: out.append("1 %s %s %s" % (c, " ".join("%.7g" % x for x in p + q), ref))
    go(first, [1, 0, 0, 0, 1, 0, 0, 0, 1], [0, 0, 0], None, (first,)); text = "\n".join(out) + "\n"
    d = os.path.join(CACHE, "flat"); os.makedirs(d, exist_ok=True); f = os.path.join(d, hashlib.sha1(text.encode()).hexdigest()[:16] + ".ldr")
    if not os.path.exists(f): open(f + ".%d" % os.getpid(), "w").write(text); os.replace(f + ".%d" % os.getpid(), f)
    return f
def mostly_dark(ldr, share=0.5):
    """True when parts in dark colours make up at least `share` of the model, counted by each part's box volume."""
    tab = _table(); tot = dark = 0.0; ldr = flat(ldr)
    for l in open(ldr):
        t = l.split()
        if len(t) < 15 or t[0] != "1": continue
        nm = " ".join(t[14:]); ensure(nm)
        vol = _volume(nm)
        c = int(t[1]) if t[1].lstrip("-").isdigit() else 16
        rgb = tab.get(c)
        tot += vol
        if rgb and luminance(rgb) < DARK: dark += vol
    return tot > 0 and dark / tot >= share
_vols = {}
def _volume(nm):
    if nm not in _vols:
        f = os.path.join(TRI, nm.lower().replace("\\", "_").replace("/", "_") + ".tri")
        data = open(f, "rb").read(); n = struct.unpack("<i", data[:4])[0]
        if n == 0: _vols[nm] = 0.0
        else:
            v = struct.unpack("<%df" % (9 * n), data[4:4 + 36 * n])
            xs, ys, zs = v[0::3], v[1::3], v[2::3]
            _vols[nm] = max(1.0, (max(xs)-min(xs)) * (max(ys)-min(ys)) * (max(zs)-min(zs)))
    return _vols[nm]
def png(path, w, h, rgb):
    raw = b"".join(b"\x00" + rgb[y*w*3:(y+1)*w*3] for y in range(h))
    def ch(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t+d) & 0xffffffff)
    open(path, "wb").write(b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + ch(b"IDAT", zlib.compress(raw, 6)) + ch(b"IEND", b""))
def _prepare(ldr):
    seen = set()
    for l in open(ldr):
        t = l.split()
        if len(t) >= 15 and t[0] == "1":
            nm = " ".join(t[14:])
            if nm not in seen: seen.add(nm); ensure(nm)
    return sorted(nm for nm in seen if os.path.getsize(_tri(nm)) <= 8 and not find(nm))  # 8 bytes: no triangle; only then is the library asked
def render(ldr, out, pps=8, ss=2, az=0, el=8, crop=(0,0,1,1), light=False, mask=None):
    t0 = time.time(); ldr = flat(ldr); gone = _prepare(ldr)
    if gone and not mask: print("  NOT DRAWN, not in the LDraw library: " + ", ".join(gone[:12]) + (" and %d more" % (len(gone) - 12) if len(gone) > 12 else ""))
    raw = out + ".rgb"
    r = subprocess.run([RAST, ldr, TRI, colours(light), raw, str(pps), str(ss), str(az), str(el)] + [str(c) for c in crop] + ([mask] if mask else []), capture_output=True, text=True)
    if r.returncode: print(r.stderr); return
    o = r.stdout.split(); w, h = int(o[0]), int(o[1])
    if out.endswith(".png"):
        png(out, w, h, open(raw, "rb").read())
    if os.path.exists(raw): os.remove(raw)  # the .rgb is a transient buffer of this call
    if not mask:
        print("  rendered %s %dx%d in %.1fs; %s" % (os.path.basename(out), w, h, time.time()-t0, r.stderr.strip()))
    return dict(w=w, h=h, wx0=float(o[2]), wy0=float(o[3]), px_per_ldu=float(o[4]))
def _label(free):
    """Connected regions (4-neighbour) of a boolean numpy image: (label image, count). Plain Python flood fill."""
    import numpy as np
    H, W = free.shape; lab = np.zeros((H, W), dtype=np.int32); n = 0
    fl = free.ravel(); lb = lab.ravel()
    for k in np.flatnonzero(fl):
        if lb[k]: continue
        n += 1; lb[k] = n; q = [k]
        while q:
            u = q.pop(); y, x = divmod(int(u), W)
            for v in ((u - 1) if x > 0 else -1, (u + 1) if x < W - 1 else -1, (u - W) if y > 0 else -1, (u + W) if y < H - 1 else -1):
                if v >= 0 and fl[v] and not lb[v]:
                    lb[v] = n; q.append(v)
    return lab, n
def _shift_op(img, r, op):
    """Dilate (op=max) or erode (op=min) a numpy image with a disc of radius r pixels."""
    import numpy as np
    H, W = img.shape; out = img.copy(); fill = 0 if op is np.maximum else (img.max() if img.dtype != bool else True)
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if dx * dx + dy * dy > r * r or (dx == 0 and dy == 0): continue
            sh = np.full_like(img, fill)
            ys, yd = (slice(dy, H), slice(0, H - dy)) if dy >= 0 else (slice(0, H + dy), slice(-dy, H))
            xs, xd = (slice(dx, W), slice(0, W - dx)) if dx >= 0 else (slice(0, W + dx), slice(-dx, W))
            sh[yd, xd] = img[ys, xs]
            out = op(out, sh)
    return out
def gaps(ldr, az, el, pps=10, min_area=0.3, slit=1.0, deep=1.5, slit_area=0.6):
    """What a viewer looking along one axis sees through or into, from the outline and depth of an orthographic view.
    holes: background the model encloses on every side (see-through).
    slits: narrow gaps (up to `slit` studs wide) that cut into the outline, or that show a part more than `deep` studs
           behind the surface round them (a gap that shows the stand post behind the fins).
    Each: {"at": (x, y, h) kit coordinates (None along the view axis), "area": square studs, "width": studs}; but for a view from above also "high" and "foot",
    plates: its height, and where it begins above the model's lowest point; and "beside", studs: the wider of the solid runs left and right of it."""
    import tempfile, shutil, numpy as np
    d = tempfile.mkdtemp(prefix="see-"); mk = os.path.join(d, "mask.bin"); out = os.path.join(d, "x.rgb")
    info = render(ldr, out, pps=pps, ss=1, az=az, el=el, mask=mk)
    if not info or not os.path.exists(mk):
        shutil.rmtree(d, ignore_errors=True); return dict(holes=[], slits=[])
    data = open(mk, "rb").read(); shutil.rmtree(d, ignore_errors=True)
    W, H = struct.unpack("<ii", data[:8])
    cov = np.frombuffer(data[8:8 + W * H], dtype=np.uint8).reshape(H, W).astype(bool)
    z = np.frombuffer(data[8 + W * H:8 + W * H * 5], dtype=np.float32).reshape(H, W).astype(np.float64)
    ldu = 1.0 / info["px_per_ldu"]; px_area = (ldu / 20.0) ** 2
    def where(ys, xs):
        sx = info["wx0"] + (xs.mean() + 0.5) * ldu; sy = info["wy0"] + (ys.mean() + 0.5) * ldu
        if el >= 89: at = (sx / 20.0, -sy / 20.0, None)
        elif abs(az - 90) < 1: at = (None, -sx / 20.0, -sy / 8.0)
        else: at = (sx / 20.0, None, -sy / 8.0)
        return tuple(None if v is None else round(float(v), 1) for v in at)
    def beside(ys, xs):  # the wider of the two solid runs left and right of a region, row by row the widest, in studs
        wide = 0
        for y in np.unique(ys):
            x = xs[ys == y]
            for row in (cov[y, x.max() + 1:], cov[y, :x.min()][::-1]):
                wide = max(wide, len(row) if row.all() else int(np.argmin(row)))
        return round(wide * ldu / 20.0, 1)
    def regions(mask, amin):
        lab, n = _label(mask); res = []
        if not n: return res
        counts = np.bincount(lab.ravel())
        for k in range(1, n + 1):
            if counts[k] * px_area < amin: continue
            ys, xs = np.nonzero(lab == k)
            width = min(xs.max() - xs.min() + 1, ys.max() - ys.min() + 1) * ldu / 20.0
            res.append(dict(at=where(ys, xs), area=round(counts[k] * px_area, 2), width=round(width, 2)))
            if el < 45:  # in plates: how high the region is, and how high above the lowest point of the model it begins
                res[-1].update(high=round(float(ys.max() - ys.min() + 1) * ldu / 8.0, 1), foot=round(float(np.flatnonzero(cov.any(1)).max() - ys.max()) * ldu / 8.0, 1), beside=beside(ys, xs))
        return sorted(res, key=lambda h: -h["area"])
    # holes: background not reachable from the border
    lab, n = _label(~cov)
    border = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    enclosed = (lab > 0) & ~np.isin(lab, list(border))
    holes = regions(enclosed, min_area)
    # slits: close the solid outline with a disc of half the slit width; what closing adds is a narrow gap.
    r = max(1, int(round(slit * 20.0 / ldu / 2)))
    zf = np.where(cov, z, np.inf)
    front = _shift_op(np.where(cov, z, 1e30), 2 * r, np.minimum)  # nearest surface round each pixel
    deep_px = cov & (zf > front + deep * 20.0)
    solid = cov & ~deep_px
    closed = _shift_op(_shift_op(solid, r, np.maximum), r, np.minimum)
    slits = regions(closed & ~solid & ~enclosed, slit_area)
    return dict(holes=holes, slits=slits)
def see_through(ldr, az, el, pps=10, min_area=0.3):
    """Holes in the model's outline seen along one axis (see gaps)."""
    return gaps(ldr, az, el, pps=pps, min_area=min_area)["holes"]
if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("ldr"); ap.add_argument("out"); ap.add_argument("--pps", type=float, default=8)
    ap.add_argument("--ss", type=int, default=2); ap.add_argument("--az", type=float, default=0); ap.add_argument("--el", type=float, default=8)
    ap.add_argument("--crop", default="0,0,1,1"); ap.add_argument("--light", action="store_true"); ap.add_argument("--views"); a = ap.parse_args()
    crop = tuple(map(float, a.crop.split(",")))
    if not a.views: render(a.ldr, a.out, a.pps, a.ss, a.az, a.el, crop, a.light)
    else:
        stem, ext = os.path.splitext(a.out); files = []
        for az, el in (map(float, v.split(",")) for v in a.views.split()):
            files.append("%s-az%g-el%g%s" % (stem, az, el, ext)); render(a.ldr, files[-1], a.pps, a.ss, az, el, crop, a.light)
        sys.path.insert(0, os.path.dirname(HERE))
        import kit_pictures
        print("  joined:", kit_pictures.join(files, a.out))
