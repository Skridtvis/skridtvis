"""linkage.py: what moves in a frame of hinges (for K-SWING).

Parts that hold to each other by anything but a free hinge are one body. A body that hangs on the rest by one hinge line is a leaf; bodies whose
hinge lines close a ring are a frame, and whether a frame moves is worked out here, in two steps:
  1. The first tiny step. Each hinge line lets two bodies turn against each other and nothing else; what all the lines together leave free is a
     possible movement. All six ways to move count (three places, three turns), so lines in different directions and two hinges on one line come out
     right. Places are divided by the size of each body: how big the model is and where it stands makes no difference.
  2. A real step of STEP degrees, both ways: one hinge is turned, the other bodies follow. Only when every hinge still meets is it a movement.
     Three pins in one straight line between two fixed ends pass step 1 and fail here.
A joint of studs counts as fixed, a single stud too (K-TURN and K-WEAK speak of those)."""
from __future__ import annotations
import math
import numpy as np

STEP = 3.0    # degrees
GAP = 0.02    # studs: so far apart two hinge halves still count as meeting
GROWTH = 0.01  # all gaps together against the way the farthest hinge went: a frame that moves keeps them shut, one that is forced opens them
LOOSE = 0.05  # step 1: below this a direction counts as free; generous, step 2 decides
MOST = 24     # bodies in one ring of hinges: more are not worked out


def blocks(nodes, pairs):
    """The rings of a graph: lists of pairs (a, b) that lie on common circles; a pair on no circle stands alone."""
    near = {n: [] for n in nodes}
    for a, b in pairs:
        near[a].append(b); near[b].append(a)
    num, low, out, stack = {}, {}, [], []
    for root in nodes:
        if root in num:
            continue
        num[root] = low[root] = len(num); walk = [(root, None, iter(near[root]))]
        while walk:
            u, up, it = walk[-1]
            v = next(it, None)
            if v is None:
                walk.pop()
                if up is not None:
                    low[up] = min(low[up], low[u])
                    if low[u] >= num[up]:
                        k = stack.index((up, u)); out.append([tuple(sorted(p)) for p in stack[k:]]); del stack[k:]
            elif v not in num:
                stack.append((u, v)); num[v] = low[v] = len(num); walk.append((v, u, iter(near[v])))
            elif v != up and num[v] < num[u]:
                stack.append((u, v)); low[u] = min(low[u], num[v])
    return out


def _turn(w):
    a = float(np.linalg.norm(w))
    if a < 1e-12:
        return np.eye(3)
    x, y, z = w / a; K = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * K @ K


def _cross(v):
    return np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])


class Frame:
    """bodies: their ids, the first stands still. hinges: (body, body, point, direction), world studs."""

    def __init__(self, bodies, hinges):
        self.ids = list(bodies); at = {b: k for k, b in enumerate(self.ids)}; self.n = len(self.ids)
        self.h = [(at[a], at[b], np.array(p, float), np.array(u, float) / np.linalg.norm(u)) for a, b, p, u in hinges]
        own = [[p for a, b, p, _ in self.h if k in (a, b)] for k in range(self.n)]
        self.c = np.array([np.mean(o, axis=0) for o in own])
        self.r = np.array([max(1.0, max(np.linalg.norm(p - c) for p in o)) for o, c in zip(own, self.c)])
        self.side = [np.linalg.svd(u[None])[2][1] for _, _, _, u in self.h]  # a direction across each hinge, to read its angle by
        self.start = (np.stack([np.eye(3)] * self.n), self.c.copy())

    def _parts(self, s):
        """Residuals and their derivative: gap and tilt of every hinge (6 rows each), and the turn of every hinge (1 row each)."""
        R, C = s; m = len(self.h); e = np.zeros(6 * m); J = np.zeros((6 * m, 6 * self.n)); a_ = np.zeros(m); T = np.zeros((m, 6 * self.n))
        for k, (a, b, p, u) in enumerate(self.h):
            w = min(self.r[a], self.r[b]); q = 6 * k; ua, ub = R[a] @ u, R[b] @ u
            for i, sign, v in ((a, 1, ua), (b, -1, ub)):
                arm = R[i] @ (p - self.c[i]); e[q:q + 3] += sign * (arm + C[i]); e[q + 3:q + 6] += sign * w * v; j = 6 * i
                J[q:q + 3, j:j + 3] = sign * np.eye(3); J[q:q + 3, j + 3:j + 6] = -sign * _cross(arm) / self.r[i]; J[q + 3:q + 6, j + 3:j + 6] = -sign * w * _cross(v) / self.r[i]
                T[k, j + 3:j + 6] = -sign * ua / self.r[i]
            x, y = R[a] @ self.side[k], R[b] @ self.side[k]; a_[k] = math.atan2(ua @ np.cross(x, y), x @ y)
        return e, J[:, 6:], a_, T[:, 6:]

    def _moved(self, s, d):
        R, C = s; d = np.concatenate([np.zeros(6), d]).reshape(-1, 6)
        return np.stack([_turn(d[i, 3:] / self.r[i]) @ R[i] for i in range(self.n)]), C + d[:, :3]

    def step(self, s, lead, to, guess):
        """The state with hinge `lead` turned to angle `to` (radians), every other hinge as shut as it gets; None when they do not meet."""
        s0 = s; s = self._moved(s, guess)
        for _ in range(12):
            e, J, a, T = self._parts(s); w = 10 * self.r.max(); d = np.linalg.lstsq(np.vstack([J, w * T[lead]]), -np.append(e, w * (a[lead] - to)), rcond=1e-9)[0]
            s = self._moved(s, d)
            if np.abs(d).max() < 1e-9:
                break
        e, _, a, _ = self._parts(s); gaps = [float(np.linalg.norm(e[6 * k:6 * k + 6])) for k in range(len(self.h))]
        far = max(float(np.linalg.norm(s[0][i] @ (p - self.c[i]) + s[1][i] - p)) for x, y, p, _ in self.h for i in (x, y))
        far = max(far, abs(to) * 0.5)  # a frame that only turns on the spot
        return s if abs(a[lead] - to) < 1e-3 and max(gaps) <= GAP and sum(gaps) <= GROWTH * far else None

    def movements(self):
        """[(hinge, direction)] that stand both steps: the hinge that is turned, and how the bodies set out. Empty: the frame stands."""
        e, J, a, T = self._parts(self.start); _, v, V = np.linalg.svd(J, full_matrices=True)
        null = V[int((v > LOOSE).sum()):]; out = []
        if not len(null):
            return out
        rate = T @ null.T
        for k in np.argsort(-np.linalg.norm(rate, axis=1), kind="stable"):
            size = float(rate[k] @ rate[k])
            if size * self.r.max() ** 2 < 1e-4:
                break
            d = null.T @ rate[k] / size  # turns hinge k by 1, the rest as little as it can
            if any(self.step(self.start, k, s * math.radians(STEP), s * math.radians(STEP) * d) for s in (1, -1)):
                out.append((int(k), d))
        return out

    def walk(self, lead, d, sign, most):
        """The states step by step, hinge `lead` turned by STEP each time, until the hinges no longer meet or `most` degrees are reached."""
        s, go, before = self.start, sign * math.radians(STEP) * d, None
        for n in range(1, int(most // STEP) + 2):
            s2 = self.step(s, lead, sign * n * math.radians(STEP), go)
            if s2 is None:
                return
            go = np.concatenate([np.concatenate([s2[1][i] - s[1][i], self._log(s2[0][i] @ s[0][i].T) * self.r[i]]) for i in range(1, self.n)])
            s = s2
            yield n * STEP, s

    @staticmethod
    def _log(R):
        a = math.acos(max(-1.0, min(1.0, (np.trace(R) - 1) / 2))); v = np.array([R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1]])
        return v / 2 if a < 1e-6 else v * a / (2 * math.sin(a))

    def moving(self, s):
        """The ids of the bodies that are not where they were."""
        return [b for i, b in enumerate(self.ids) if np.linalg.norm(s[1][i] - self.c[i]) > 1e-3 or np.linalg.norm(s[0][i] - np.eye(3)) > 1e-3]

    def pose(self, s, k):
        """(R, t) of body number k in state s: world to world."""
        return s[0][k], s[1][k] - s[0][k] @ self.c[k]
