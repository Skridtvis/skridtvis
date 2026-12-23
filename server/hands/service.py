"""The hands for a server: one call in, plain data out.

build() runs new ops on a draft (or starts one) and keeps the result; model() gives a draft's model text, for the check,
the pictures, or the caller. Neither judges the model: the server passes `ldr` to the check.
"""
from __future__ import annotations

import threading
import time

from .draft import Draft, Limits
from .store import DraftStore

# The SDK moves shared collision objects about while it tests, so one process works on one draft at a time.
# Several processes side by side are fine.
_ONE_AT_A_TIME = threading.Lock()


def build(store: DraftStore, ops: list, draft: str | None = None, undo: int = 0, limits: Limits = Limits()) -> dict:
    """Take back the last `undo` ops of `draft`, then carry out `ops` on it; without `draft`, start a new one.

    Returns {"ok": every op was carried out, "draft": id, "ops": ops the draft holds, "undone", "parts", "ldr",
    "results": [{"i", "ok", "names" | "error"}], "log": [...], "ms"}. A new draft is kept only when a part was placed
    ("draft" is None otherwise). Raises DraftUnknown, DraftConflict, StateError, or ValueError for a call that makes no
    sense as a whole; then nothing was changed.
    """
    t0 = time.perf_counter()
    if draft is None and undo:
        raise ValueError("undo works only with a draft")
    with _ONE_AT_A_TIME:
        if draft is None:
            d, rev = Draft(limits), None
        else:
            data, rev = store.load(draft)
            d = Draft.loads(data, limits)
        undone = d.undo(undo)
        out = d.run(ops)
        if draft is not None:
            if undone or any(x["ok"] for x in out["results"]):
                store.save(draft, d.dumps(), rev)
        elif d.journal:
            draft, _ = store.create(d.dumps())
        return {"ok": out["ok"], "draft": draft, "ops": len(d.journal), "undone": undone, "parts": d.parts,
                "ldr": d.ldr(), "results": out["results"], "log": out["log"],
                "ms": round((time.perf_counter() - t0) * 1000, 1)}


def model(store: DraftStore, draft: str) -> dict:
    """{"draft", "parts", "ops", "ldr"} of a kept draft."""
    with _ONE_AT_A_TIME:
        d = Draft.loads(store.load(draft)[0])
        return {"draft": draft, "parts": d.parts, "ops": len(d.journal), "ldr": d.ldr()}
