"""bending.py: the curve of a bent hose, soft axle or cable, for Slice.bend() (library/knowledge/bent-hoses.md). bent.py makes the part from it.

Two ways to say the curve:
  an arc     part of a circle; what is left of the part goes straight on at both ends (its tails).
  a path     from holder to holder. The rule: an even elastic rod of the part's length that slides through its clips, at rest, bends as little as it can.
             It is worked out as many short straight pieces whose directions are the unknowns (Newton's method with the ends and the length as conditions).
Nothing here knows how stiff a hose is, whether it stays bent, its weight, or whether a clip is strong enough. Try a bend in real parts before you build on it.

Lengths are studs inside, (x, y, z up in studs); the calls take (x, y, h) with h in plates, as the rest of the kit."""
from __future__ import annotations
import itertools, math, re
import numpy as np
import bent

STEP = 12.0  # degrees between two knots at most
WANTS = {"flex": ("clip",), "axle": ("clip",), "ten": ("clip",), "cable": ("clip",), "ribbed": ("pin", "axle"), "link": ("stud", "open_stud")}
TAIL = {"flex": .5, "axle": .5, "ten": .5, "cable": .9, "ribbed": 0.0, "link": 0.0}  # studs from the part's tip to the middle of what holds its end


def _dir(d):
    from slicekit import vec
    v = np.array(vec(d), float); return v / np.linalg.norm(v)


def _ldu(p): return np.array([p[0], -p[2], p[1]]) * 20  # (x, y, z) studs to LDraw's axes


def _knots(P, T):
    """Knots for bent.make(), counted from the first place."""
    a = _ldu(P[0]); return [(*(_ldu(p) - a), *(_ldu(t) / 20)) for p, t in zip(P, T)]


def others(part, need):
    """The shortest part of the same kind that is at least `need` studs long, as "76270 (17L)", or None."""
    from bricklayer.ldraw import partdata
    kind = bent.length(part)[0]; fit = []
    for p in partdata.part_ids():
        t = partdata.taxonomy(p)
        if t is None or not re.search(r"Hose|Axle Flexible|Cable", t.name): continue
        try: k, L, _ = bent.length(p)
        except ValueError: continue
        if k == kind and L / 20 >= need - bent.LIMIT / 20: fit.append((L, p))
    return None if not fit else "%s (%g studs)" % (min(fit)[1], min(fit)[0] / 20)


def short(part, need, L):
    o = others(part, need)
    return f"it would have to be {need:.2f} studs long, {part} is {L:.2f}. " + (f"{o} is long enough" if o else "No part of its kind is that long")


# ------------------------------------------------------------------------------------------------ an arc
def arc(part, centre, radius, degrees=180, face="front", middle="up", tails=None):
    """(places, directions) of an arc round `centre`, seen from `face`; `middle` points from the centre to the middle of the arc. It runs clockwise as seen from `face`."""
    kind, L, stiff = bent.length(part); L /= 20; stiff /= 20; n, m = _dir(face), _dir(middle)
    if abs(n @ m) > 1e-6: raise ValueError(f"bend {part}: middle={middle} must lie at a right angle to face={face}")
    if not radius > 0 or not 0 < degrees <= 360: raise ValueError(f"bend {part}: radius must be over 0 and degrees from 0 to 360")
    a = math.radians(degrees); run = radius * a; rest = L - run; off = bent.LIMIT / 20
    if rest < 2 * stiff - off:
        fit = (L - 2 * stiff) / a
        raise ValueError(f"bend {part}: an arc of {degrees:g} degrees at radius {radius:g} is {run:.2f} studs long; " + short(part, run + 2 * stiff, L) + f". Largest radius for {part} here: {fit:.2f}" + (f" (its ends, {stiff:g} stud each, do not bend)" if stiff else ""))
    if tails is None: tails = (max(rest, 0) / 2,) * 2
    elif None in tails: tails = tuple(max(rest - sum(t or 0 for t in tails), 0) if t is None else t for t in tails)
    if min(tails) < stiff - off: raise ValueError(f"bend {part}: its ends, {stiff:g} stud each, do not bend: tails must be at least that")
    c = np.array([centre[0], centre[1], centre[2] * .4]); side = np.cross(m, n); k = max(2, math.ceil(degrees / STEP - 1e-9)) + 1  # clockwise as seen from face
    w = np.linspace(-a / 2, a / 2, k); P = [c + radius * (m * math.cos(v) + side * math.sin(v)) for v in w]; T = [side * math.cos(v) - m * math.sin(v) for v in w]
    if tails[0] > 1e-9: P.insert(0, P[0] - T[0] * tails[0]); T.insert(0, T[0])
    if tails[1] > 1e-9: P.append(P[-1] + T[-1] * tails[1]); T.append(T[-1])
    return P, T


# ------------------------------------------------------------------------------------------------ a path
def _bez(p, q, a, b, h, n, lift=None):
    u = np.linspace(0, 1, n + 1)[:, None]; x = (1 - u) ** 3 * p + 3 * (1 - u) ** 2 * u * (p + a * h) + 3 * (1 - u) * u * u * (q - b * h) + u ** 3 * q
    return x if lift is None else x + np.sin(math.pi * u) ** 2 * lift


def _long(x): return float(np.linalg.norm(np.diff(x, axis=0), axis=1).sum())


def _even(x, n):
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(x, axis=0), axis=1))]; v = np.linspace(0, s[-1], n + 1); return np.stack([np.interp(v, s, x[:, k]) for k in range(3)], 1)


def _first(p, q, a, b, S, n, bow):
    """A first guess for one span: from p along a to q along b, S long."""
    d = q - p; c = np.linalg.norm(d); e = d / c; N = 200
    if min(a @ e, b @ e) > .9:  # nearly straight on: it can only bow out sideways
        l = bow - e * (bow @ e)
        if np.linalg.norm(l) < 1e-3: l = np.array([0, -1.0, 0]) - e * -e[1]
        if np.linalg.norm(l) < 1e-3: l = np.array([1.0, 0, 0])
        l = l / np.linalg.norm(l); f = lambda v: _bez(p, q, a, b, c / 3, N, l * v)
    else: f = lambda v: _bez(p, q, a, b, v, N)
    lo, hi = 0.0, 4 * S
    for _ in range(50): m = (lo + hi) / 2; lo, hi = (m, hi) if _long(f(m)) < S else (lo, m)
    return _even(f(hi), n)


def rest(P, D, S, bow):
    """rod(); where it does not come to rest from the first guess, it is let grow to its length in steps."""
    try: return rod(P, D, S, bow)[:3]
    except ValueError:
        G = [d if d is not None else np.array(P[min(i + 1, len(P) - 1)], float) - np.array(P[max(i - 1, 0)], float) for i, d in enumerate(D)]; a = bent.Curve([(*p, *g) for p, g in zip(P, G)], 20.0).drawn
        if a * 1.02 >= S: raise
        out = None
        for s in np.geomspace(a, S, 2 + math.ceil(math.log(S / a) / .06)): out = rod(P, D, float(s), bow, out and out[3])
        return out[:3]


def rod(P, D, S, bow, seed=None):
    """An elastic rod S studs long from P[0] to P[-1] through the places P, along the directions D (None: free there). Returns (nodes, directions, index of each P, what a longer one can start from)."""
    P = [np.array(p, float) for p in P]; m = len(P) - 1; ch = [np.linalg.norm(q - p) for p, q in zip(P, P[1:])]; G = list(D)
    for i in range(m + 1):  # a direction to start from where none is given
        if G[i] is None: v = P[min(i + 1, m)] - P[max(i - 1, 0)]; G[i] = v / np.linalg.norm(v)
    nat = [bent.Curve([(*p, *a), (*q, *b)], 20.0).drawn for p, q, a, b in zip(P, P[1:], G, G[1:])]
    T0 = np.maximum(np.array(nat) * S / sum(nat), np.array(ch) * 1.0005); n = [max(8, round(72 * v / T0.sum())) for v in T0]
    X = [_first(P[j], P[j + 1], G[j], G[j + 1], T0[j], n[j], bow) for j in range(m)]
    t = np.concatenate([np.diff(x, axis=0) for x in X]); t /= np.linalg.norm(t, axis=1)[:, None]; l = np.array([v / k for v, k in zip(T0, n)]); N = len(t)
    if seed: t, l, n = seed[0].copy(), seed[1] * S / float(np.array(seed[2]) @ seed[1]), seed[2]; N = len(t)
    sp = np.repeat(np.arange(m), n); nn = np.array(n, float); dP = np.array([q - p for p, q in zip(P, P[1:])]); start = np.r_[0, np.cumsum(n)]
    pairs = [(i, i + 1) for i in range(N - 1) if sp[i] == sp[i + 1] or D[sp[i + 1]] is None]; held = [(i, D[j]) for j in range(m) for i in [start[j]] if D[j] is not None] + [(start[j + 1] - 1, D[j + 1]) for j in range(m) if D[j + 1] is not None]
    def cons(t, l): return np.r_[np.concatenate([l[j] * t[start[j]:start[j + 1]].sum(0) - dP[j] for j in range(m)]), nn @ l - S]
    def energy(t, l): return sum(2 / (l[sp[i]] + l[sp[k]]) * (1 - t[i] @ t[k]) for i, k in pairs) + sum(2 / l[sp[i]] * (1 - t[i] @ d) for i, d in held)
    lam = np.zeros(3 * m + 1); mu, rho = 1e-3, 1.0; M = 2 * N + m; merit = lambda t, l: energy(t, l) + rho * abs(cons(t, l)).sum(); good = False
    for _ in range(300):
        B = np.empty((N, 3, 2))
        for i in range(N): q = np.eye(3)[int(np.argmin(abs(t[i])))]; b = np.cross(t[i], q); b /= np.linalg.norm(b); B[i] = np.stack([b, np.cross(t[i], b)], 1)
        gt = np.zeros((N, 3)); gl = np.zeros(m); H = np.zeros((M, M)); J = np.zeros((3 * m + 1, M))
        for i, k in pairs:
            a, b = sp[i], sp[k]; s = l[a] + l[b]; c = 2 / s; dc = -2 / s ** 2; w = 1 - t[i] @ t[k]; gt[i] -= c * t[k]; gt[k] -= c * t[i]; gl[a] += dc * w; gl[b] += dc * w
            H[2*i:2*i+2, 2*k:2*k+2] = -c * B[i].T @ B[k]; H[2*k:2*k+2, 2*i:2*i+2] = H[2*i:2*i+2, 2*k:2*k+2].T
            for q in (a, b):
                for r, o in ((i, k), (k, i)): v = -dc * B[r].T @ t[o]; H[2*r:2*r+2, 2*N+q] += v; H[2*N+q, 2*r:2*r+2] += v
                for q2 in (a, b): H[2*N+q, 2*N+q2] += 4 / s ** 3 * w
        for i, d in held:
            a = sp[i]; c = 2 / l[a]; dc = -2 / l[a] ** 2; w = 1 - t[i] @ d; gt[i] -= c * d; gl[a] += dc * w; v = -dc * B[i].T @ d; H[2*i:2*i+2, 2*N+a] += v; H[2*N+a, 2*i:2*i+2] += v; H[2*N+a, 2*N+a] += 4 / l[a] ** 3 * w
        for i in range(N):
            j = sp[i]; f = lam[3*j:3*j+3]; H[2*i:2*i+2, 2*i:2*i+2] += np.eye(2) * -(gt[i] @ t[i] + l[j] * f @ t[i]); J[3*j:3*j+3, 2*i:2*i+2] = l[j] * B[i]; v = B[i].T @ f; H[2*i:2*i+2, 2*N+j] += v; H[2*N+j, 2*i:2*i+2] += v; J[3*j:3*j+3, 2*N+j] += t[i]
        J[-1, 2*N:] = nn; g = np.r_[np.einsum("nij,ni->nj", B, gt).ravel(), gl]; c = cons(t, l)
        if abs(c).max() < 1e-9 and abs(g + J.T @ lam).max() < 1e-7: good = True; break
        base = merit(t, l)
        for _ in range(30):
            K = np.block([[H + mu * np.eye(M), J.T], [J, np.zeros((len(c), len(c)))]])
            try: z = np.linalg.solve(K, np.r_[-g, -c])
            except np.linalg.LinAlgError: mu = max(mu * 4, 1e-6); continue
            w = z[:2 * N].reshape(N, 2); lnew = l + z[2*N:M]; big = np.linalg.norm(w, axis=1).max(); rho = max(rho, 2 * abs(z[M:]).max())
            if big < .6 and lnew.min() > 0:
                tn = t + np.einsum("nij,nj->ni", B, w); tn /= np.linalg.norm(tn, axis=1)[:, None]; base = merit(t, l); now = merit(tn, lnew)
                if now < base or (abs(c).max() < 1e-6 and abs(now - base) < 1e-9): t, l, lam = tn, lnew, z[M:]; mu = mu / 5 if mu > 1e-9 else 0.0; break
            mu = max(mu * 4, 1e-6)
        else: break
    if not good and abs(cons(t, l)).max() > 1e-6: raise ValueError("bend: no curve at rest found between these holders at this length. Give a place it goes through, another bow, or another length")
    x = np.concatenate([np.array([P[0]])] + [P[j] + np.cumsum(t[start[j]:start[j + 1]] * l[j], axis=0) for j in range(m)])
    d = np.empty((N + 1, 3)); d[1:-1] = t[:-1] + t[1:]; d[0], d[-1] = t[0] * 3 - t[1], t[-1] * 3 - t[-2]  # half a step on at a free end
    for j, v in enumerate(D):
        if v is not None: d[start[j]] = v
    for j in range(1, m): x[start[j]] = P[j]
    x[-1] = P[-1]; return x, d / np.linalg.norm(d, axis=1)[:, None], list(start), (t, l, n)


def _thin(x, d, keep):
    """Knots from the many nodes: one where the curve has turned by STEP since the last, and all of `keep`."""
    out = [0]; turn = 0.0
    for i in range(1, len(x)):
        turn += math.degrees(math.acos(max(-1, min(1, float(d[i] @ d[i - 1]))))); nxt = math.degrees(math.acos(max(-1, min(1, float(d[i] @ d[min(i + 1, len(x) - 1)])))))
        if i in keep or i == len(x) - 1 or turn + nxt > STEP: out.append(i); turn = 0.0
    return out


def path(part, items, tails, bow, sure):
    """(places, directions) through items [(place, direction or None)]. tails: studs beyond the first and last place; (None, None): the curve goes the short way and the rest
    sticks out. sure: for each item, whether the sign of its direction is the caller's."""
    kind, L, stiff = bent.length(part); L /= 20; stiff /= 20; free = None in tails; t = [0.0 if v is None else float(v) for v in tails]; P = [np.array(p, float) for p, _ in items]; n = len(P)
    if n < 2: raise ValueError(f"bend {part}: a path needs two places at least")
    for e in (0, -1):
        if items[e][1] is None and (t[e] > 0 or stiff or free): raise ValueError(f"bend {part}: the {'first' if e == 0 else 'last'} place needs a direction, as (x, y, h, \"up\")" + (": its ends do not bend" if stiff else ": its end goes straight on there"))
    best = []; open_ = [i for i in range(n) if items[i][1] is not None and not sure[i]]
    for signs in itertools.product((1, -1), repeat=min(len(open_), 7)):  # a clip does not say which way the hose runs through it: the way that bends least
        D = [None if d is None else np.array(d, float) for _, d in items]
        for i, s in zip(open_, signs): D[i] = D[i] * s
        G = [d if d is not None else (P[min(i + 1, n - 1)] - P[max(i - 1, 0)]) / np.linalg.norm(P[min(i + 1, n - 1)] - P[max(i - 1, 0)]) for i, d in enumerate(D)]
        c = bent.Curve([(*p, *g) for p, g in zip(P, G)], 20.0); w = float((np.diff(c.turn) ** 2 / np.maximum(np.diff(c.s), 1e-9)).sum()) * c.drawn
        x = np.array([[v[0], v[2], -v[1]] for v in c.x]) - P[0]; best.append((w, -float((x @ bow).sum()), signs, D, G))
    least = min(b[0] for b in best); D, G = min((b for b in best if b[0] < least * 1.02 + 1e-9), key=lambda b: b[1:3])[3:]  # as good either way: toward bow
    if free:
        c = bent.Curve([(*p, *g) for p, g in zip(P, G)], 20.0); left = L - c.drawn - sum(t)
        if left < -bent.LIMIT / 20: raise ValueError(f"bend {part}: " + short(part, c.drawn + sum(t), L))
        for e in (0, 1):
            if tails[e] is None: t[e] = max(left, 0) / tails.count(None)
        X, T = P, G
    else:
        E = [P[0] + D[0] * max(stiff - t[0], 0) if D[0] is not None else P[0], P[-1] - D[-1] * max(stiff - t[1], 0) if D[-1] is not None else P[-1]]  # where it begins to bend
        S = L - max(t[0], stiff) - max(t[1], stiff); Q = [E[0], *P[1:-1], E[1]]; need = sum(np.linalg.norm(q - p) for p, q in zip(Q, Q[1:]))
        e = (Q[-1] - Q[0]) / max(np.linalg.norm(Q[-1] - Q[0]), 1e-9); line = all(abs(np.linalg.norm(q - Q[0]) - (q - Q[0]) @ e) < 1e-4 for q in Q) and all(abs(v @ e) > .9998 for v in D if v is not None)
        if S < need - bent.LIMIT / 20 or (S < need * 1.00001 and not line): raise ValueError(f"bend {part}: even straight from place to place " + short(part, need + L - S, L) if S < need - bent.LIMIT / 20
                                                                       else f"bend {part}: its length just reaches from place to place, but they are not in one line: it has no length left to bend. Take a longer part or set the places closer")
        if S < need * 1.00001: X, T = [Q[0], Q[-1]], [e, e]  # exactly the length of a straight line through holders in line: straight, no bend
        s = S
        for _ in range(3 if S >= need * 1.00001 else 0):
            x, d, at = rest(Q, D, s, bow); k = _thin(x, d, set(at)); X, T = [x[i] for i in k], [d[i] for i in k]; s *= S / bent.Curve([(*p, *g) for p, g in zip(X, T)], 20.0).drawn
        if t[0] < stiff: X, T = [P[0], *X], [D[0], *T]
        if t[1] < stiff: X, T = [*X, P[-1]], [*T, D[-1]]
    if t[0] > 1e-9: X, T = [X[0] - T[0] * t[0], *X], [T[0], *T]
    if t[1] > 1e-9: X, T = [*X, X[-1] + T[-1] * t[1]], [*T, T[-1]]
    return X, T


# ------------------------------------------------------------------------------------------------ holders among the placed parts
def holder(r, item, kind, end):
    """(place, direction or None, whether its sign is sure) of one item of a path: (x, y, h), (x, y, h, direction), "name", ("name", connector number) or ("name", connector number, direction)."""
    from slicekit import _studs
    if not isinstance(item, str) and not isinstance(item[0], str):
        return np.array([item[0], item[1], item[2] * .4], float), _dir(item[3]) if len(item) > 3 else None, True
    name, k, way = (item, None, None) if isinstance(item, str) else (*item, None, None)[:3]; p = r._placed(name); want = WANTS[kind] if end else ("clip",)
    from slicekit import _kit
    if k is not None:
        own = sorted(p.content.connectors, key=lambda c: (c.type.name, tuple(_kit(c.position))))
        if not 0 <= k < len(own): raise ValueError(f"bend: {name} has no connector number {k}; part(id) lists them")
        q = own[k].position; cs = [min(p.connectors, key=lambda c: math.dist(_studs(c.position), _studs(p.pose.apply(q))) + (c.type.name != own[k].type.name))]
    else:
        cs = [c for c in p.connectors if c.type.name in want]
        if len(cs) > 1: free = [c for c in cs if not any(r._mates(c, o) for o in r.m.flattened_placements if not r._belongs(o, p))]; cs = free or cs  # the one still free
    if len(cs) > 1 and len({(tuple(round(v, 3) for v in _studs(c.position))) for c in cs}) == 1: cs = cs[:1]
    if len(cs) != 1:
        raise ValueError(f"bend: {name} ({p.content.ldraw_id}) has {len(cs) or 'no'} place{'s' if len(cs) != 1 else ''} of the kind {' or '.join(want)}" + (": say which, (name, number), numbered as part(id) lists them" if cs else " to hold it"))
    c = cs[0]; q = np.array(_studs(c.position), float); a = np.array([float(c.axis.x), float(c.axis.y), float(c.axis.z)]); sure = False
    if c.type.name in ("pin", "axle"):  # pushed on as far as it goes: the tip stands at the pin's root, the end nearer to the rest of its part
        mid = np.array(_studs(p.center), float); h = float(c.length); u, v = q - a * h, q + a * h
        if np.linalg.norm(u - mid) > np.linalg.norm(v - mid): u, a = v, -a
        q, sure = u, True
        if end == 2: a = -a
    elif c.type.name in ("stud", "open_stud"): sure = True; a = -a if end == 2 else a
    elif end:  # a hollow stud: the tip stands in it, so the hose comes out at its top
        up = [k.axis for k in p.connectors if k.type.name == "open_stud" and math.dist(_studs(k.position), q) < .25 and abs(np.array([float(k.axis.x), float(k.axis.y), float(k.axis.z)]) @ a) > .99]
        if len(up) == 1: a = np.array([float(up[0].x), float(up[0].y), float(up[0].z)]) * (-1 if end == 2 else 1); sure = True
    if way is not None:
        w = _dir(way)
        if abs(w @ a) < .9: raise ValueError(f"bend: {name} holds it along ({a[0]:.2f}, {a[1]:.2f}, {a[2]:.2f}), not along {way}")
        a = a * (1 if w @ a > 0 else -1); sure = True
    return q, a, sure


def meet(r, part, P, T):
    """More knots where a clip that is already placed grips the curve, so that the joint is exact; and [(part, how far off, degrees)] for clips that just miss it."""
    from slicekit import _studs
    if bent.length(part)[0] not in ("flex",): return P, T, []
    L = bent.length(part)[1]; o = P[0]; c = bent.Curve(_knots(P, T), L); near = []; add = []
    for p in r.m.flattened_placements:
        for k in p.connectors:
            if k.type.name != "clip": continue
            q = _ldu(np.array(_studs(k.position), float) - o); d = np.linalg.norm(c.x - q, axis=1); i = int(d.argmin())
            if d[i] > 12: continue
            s = c.s[i]
            for _ in range(5): x, t, _, _ = c.at(s); s = min(max(s + float((q - x[0]) @ t[0]), 0), L)
            x, t, _, _ = c.at(s); off = float(np.linalg.norm(q - x[0])); a = _ldu(np.array([float(k.axis.x), float(k.axis.y), float(k.axis.z)])) / 20; deg = math.degrees(math.acos(min(1.0, abs(float(a @ t[0])))))
            if off < .25 and deg < .6: add.append((s, q, a * np.sign(a @ t[0])))
            elif off < 6 and deg < 30: near.append((p, off / 20, deg))
    at = list(c.at_knots); P, T = list(P), list(T); back = lambda v: np.array([v[0], v[2], -v[1]]) / 20
    for s, q, a in add:  # a clip near an end, the curve straight from it to that end, nothing else held there: the end moves with the snap, so no small S-bend between
        v = back(q - c.at(s)[0][0])
        for side, lo, hi in ((0, 0, s), (1, s, L)):
            if c.turned(lo, hi) < 1 and not any(lo < s2 < hi for s2, _, _ in add if s2 != s):
                for j in range(len(P)):
                    if (at[j] < s - 1e-6) if side == 0 else (at[j] > s + 1e-6): P[j] = np.array(P[j], float) + v
    for s, q, a in sorted(add, key=lambda v: v[0]):
        i = min(range(len(at)), key=lambda j: abs(at[j] - s))
        if abs(at[i] - s) < 3: P[i], T[i], at[i] = back(q) + o, back(a) * 20, s  # two knots almost in one place would kink (an end too: a tip in its clip)
        else: i = int(np.searchsorted(at, s)); i = min(max(i, 1), len(at) - 1); P.insert(i, back(q) + o); T.insert(i, back(a) * 20); at.insert(i, s)
    return P, T, near


def place(r, part, col, path_, centre, radius, degrees, face, middle, tails, bow, roll, name):
    """The work of Slice.bend()."""
    import bricklayer as bl
    from bricklayer.ldraw import partdata
    from slicekit import color, _kit, _studs
    kind, L, _ = bent.length(part)
    if (path_ is None) == (centre is None): raise ValueError("bend: give either a path (places and clips) or an arc (centre= and radius=)")
    if centre is not None:
        if radius is None: raise ValueError("bend: an arc needs radius=")
        P, T = arc(part, centre, radius, degrees, face, middle, tails)
    else:
        tl = tails if hasattr(tails, "__len__") else (tails, tails)
        if any(v is not None and v < 0 for v in tl): raise ValueError(f"bend {part}: tails are studs of the part beyond its first and last holder: 0 or more (0: it ends in the holder), or None")
        it = [holder(r, v, kind, 1 if i == 0 else 2 if i == len(path_) - 1 else 0) for i, v in enumerate(path_)]
        P, T = path(part, [v[:2] for v in it], (TAIL[kind],) * 2 if tails is None else tuple(tails) if hasattr(tails, "__len__") else (tails,) * 2, _dir(bow), [v[2] for v in it])
    P, T, near = meet(r, part, P, T); knots = _knots(P, T); c = bent.Curve(knots, L, roll); off = (c.drawn - L) / 20; rad = c.radius()[0] / 20; what, least, usual, src = bent.KINDS[kind]
    if abs(off) > bent.LIMIT / 20: raise ValueError(f"bend {part}: the curve is {c.drawn / 20:.2f} studs long, the part {L / 20:.2f}: more than {bent.LIMIT / 20:g} apart. " + (short(part, c.drawn / 20, L / 20) if off > 0 else "Give longer tails"))
    x_ = bent.crossing(part, c)
    if x_: raise ValueError(f"bend {part}: it would pass through itself ({x_[1] / 20:.1f} and {x_[2] / 20:.1f} studs along it lie {x_[0] / 20:.2f} stud apart; it is {bent.thickness(part) / 20:.2f} thick). Fewer degrees, other tails, or another path")
    if rad < least - .005: raise ValueError(f"bend {part}: it would bend to a radius of {rad:.2f} studs; {what}: not under {least:g} ({src}; real parts may stop sooner). Set the holders wider apart, or take a longer part")
    b = bent.make(part, knots, roll); e = bl.Element(b, color(col)); z = _studs(partdata.record(b).ldraw_pose(bl.Pose()).translation)  # where the kit's own frame of it has the first end
    name = r._raw(e, [[1, 0, 0], [0, 1, 0], [0, 0, 1]], [float(u) - v for u, v in zip(P[0], z)], name); me = r._placed(name)
    rest_ = [p for p in r.m.flattened_placements if not r._belongs(p, me)]; me_ = next(p for p in r.m.flattened_placements if r._belongs(p, me)); h = bent.holds(me_, rest_); hits = sorted(r._hit_names(name, real=True)); q = bent.INFO[b]
    clash = [x for x in h if any(r._belongs(x[1], r._placed(n_)) for n_ in hits)]; h = [x for x in h if x not in clash]  # a holder it also hits is a collision in check(), not a hold
    kit = lambda v: (round(float(v[0]), 2), round(float(v[1]), 2), round(float(v[2]) / .4, 2)); says = (f"{name}: {what} {part}, {L / 20:g} studs long, drawn {q['drawn'] / 20:.2f}; tightest radius {min(rad, 999):.2f} studs, seldom under {usual:g} in recorded sets; from {kit(P[0])} to {kit(P[-1])}; "
        + (f"held {len(h)}x: " + ", ".join(f"{x[1].content.ldraw_id} at {x[0] / 20:.1f}" for x in h[:12]) + " studs along it" if h else "held by nothing placed so far"))
    print("  BEND " + says)
    for _, text in bent.faults(me_, [p for p in rest_ if not any(p is x[1] for x in clash)]): print(f"  BEND {name} !! {text}")
    for s, o_, d, _ in clash:
        print(f"  BEND {name} !! {o_.content.ldraw_id} at {s / 20:.1f} studs along it grips it and hits it: check() counts a collision, so it is no hold"
              + (f". A ribbed hose is straight for {bent.length(part)[2] / 20:g} stud at its end: a pin or axle that goes in further hits its bend; one that goes in 1 stud (3673) fits" if kind == "ribbed" and d.type.name in ("pin", "axle") else ""))
    held = {id(x[1]) for x in h}
    if path_ is not None and WANTS[kind] == ("clip",):  # an end in a clip or a hollow stud holds only with the tip far enough in (a 27328 between clips 10 studs apart, tails (None, None), loses both)
        for e_ in (0, -1):
            v = path_[e_]; n_ = v if isinstance(v, str) else v[0] if isinstance(v[0], str) else None
            if n_ is None or any(r._belongs(x[1], r._placed(n_)) for x in h + clash): continue
            t_ = float(np.linalg.norm(np.array(P[e_], float) - it[e_][0]))
            print(f"  BEND {name} !! {n_} does not hold its {'first' if e_ == 0 else 'last'} end" + (f": the tip ends {t_:.2f} stud past the middle of its clip, which is half empty. With tails 0.2 or more there a clip or a hollow stud holds it: set the holders closer, or take a longer part" if t_ < .2 - 1e-6 else ""))
    if path_ is not None and kind != "flex":  # only a Flex hose is a bar all along; the others are gripped at their ends only
        for v in path_[1:-1]:
            n_ = v if isinstance(v, str) else v[0] if isinstance(v[0], str) else None
            if n_ is not None and id(r._placed(n_)) not in held and not any(r._belongs(x[1], r._placed(n_)) for x in h):
                print(f"  BEND {name}: {n_} does not hold it: the middle of {part} is thicker than a bar, and only its ends are gripped. The curve goes through {n_}; check() counts what it hits")
    for p, o, g in near:
        if id(p) not in held: print(f"  BEND {name}: the clip of {p.content.ldraw_id} at {_kit(p.center)} just misses it: {o:.2f} stud off, turned {g:.0f} degrees. Name the clip in a path, or move it")
    if hits: print(f"  BEND {name}: it hits {', '.join(hits[:12])}. Not moved; report() at the end must be ok")
    return {"name": name, "part": part, "id": b, "length": L / 20, "drawn": q["drawn"] / 20, "radius": rad, "ends": (kit(P[0]), kit(P[-1])), "held": [(round(x[0] / 20, 2), x[1].content.ldraw_id) for x in h], "hits": hits, "says": says}
