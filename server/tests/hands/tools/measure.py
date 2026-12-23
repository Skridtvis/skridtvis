"""Replay against kept drafts: the recorded builds in 20 calls. CPU seconds of this machine, no check, no pictures.

Usage: measure.py OUT.json [build ...]
 replay, kit     every call runs all ops so far from nothing, on the unchanged kit
 replay, hands   the same on the faster hands (shows what the search work alone gives)
 replay, fresh   replay on the unchanged kit with a new Python process for every call
 kept, warm      hands.build on a folder store: load, only the new ops, save, model text; one process, after a warm-up
 kept, fresh     the same with a new Python process for every call, its start and imports counted
"""
import json
import os
import resource
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[3]))
FIX = HERE.parents[1] / "fixtures"
CALLS = 20
cpu = time.process_time


def cuts(ops):
    c = [round(len(ops) * (k + 1) / CALLS) for k in range(CALLS)]
    return list(zip([0, *c], c))


def unchanged_kit():
    from hands.engine import Slice

    class Kit(Slice):
        def _name(self, name, part):
            n = super()._name(name, part)
            while not name and n in self.m.names:
                n = super()._name(name, part)
            return n
    return Kit("model")


def one_replay(name, b):
    from hands import Draft, Limits
    d = Draft(Limits(ops_per_call=1000, seconds=900))
    d.r = unchanged_kit()
    d.run(json.loads((FIX / f"{name}.json").read_text())["ops"][:b])
    d.ldr()


def child(*args):
    t = resource.getrusage(resource.RUSAGE_CHILDREN)
    p = subprocess.run([sys.executable, str(HERE), *args], capture_output=True, check=True, text=True)
    u = resource.getrusage(resource.RUSAGE_CHILDREN)
    return u.ru_utime + u.ru_stime - t.ru_utime - t.ru_stime, p.stdout


def one_call(folder, name, a, b, draft):
    t = cpu()
    from hands import FolderStore, Limits, build
    t1 = cpu()
    out = build(FolderStore(folder), json.loads((FIX / f"{name}.json").read_text())["ops"][a:b], draft or None,
                limits=Limits(ops_per_call=1000, seconds=900))
    print(json.dumps({"draft": out["draft"], "import": t1 - t, "build": cpu() - t1}))


def main():
    from hands import Draft, FolderStore, Limits, build
    L = Limits(ops_per_call=1000, seconds=900)
    names = sys.argv[2:] or ["rooster", "crab"]
    res = {}

    for name in names:
        ops = json.loads((FIX / f"{name}.json").read_text())["ops"]
        Draft(L).run(ops)  # warm-up: part data and meshes are read

        def replay(kit):
            out = []
            for _, b in cuts(ops):
                t = cpu()
                d = Draft(L)
                if kit:
                    d.r = unchanged_kit()
                d.run(ops[:b])
                d.ldr()
                out.append(cpu() - t)
            return out, d.dumps()

        def warm():
            with tempfile.TemporaryDirectory() as f:
                s, draft, out, load = FolderStore(f), None, [], []
                for a, b in cuts(ops):
                    t = cpu()
                    draft = build(s, ops[a:b], draft, limits=L)["draft"]
                    out.append(cpu() - t)
                    t = cpu()
                    Draft.loads(s.load(draft)[0])
                    load.append(cpu() - t)
                return out, load, s.load(draft)[0]

        def fresh():
            with tempfile.TemporaryDirectory() as f:
                draft, out, imp = "", [], []
                for a, b in cuts(ops):
                    used, text = child("--call", f, name, str(a), str(b), draft)
                    out.append(used)
                    r = json.loads(text)
                    draft = r["draft"]
                    imp.append(r["import"])
                return out, imp, FolderStore(f).load(draft)[0]

        kit, s1 = replay(True)
        fast, s2 = replay(False)
        w = [warm() for _ in range(3)]
        fr, imp, s4 = fresh()
        rf = [child("--replay", name, str(b))[0] for _, b in cuts(ops)]
        assert s1 == s2 == w[0][2] == s4, name
        t = cpu()
        Draft(L).run(ops)
        once = cpu() - t
        wm = sorted(w, key=lambda x: sum(x[0]))[1]
        res[name] = {"ops": len(ops), "parts": len(json.loads(s1)["parts"]), "state_bytes": len(s1),
                     "state_bytes_without_journal": len(json.dumps(json.loads(s1)["parts"], separators=(",", ":"))),
                     "replay_kit": kit, "replay_hands": fast, "once_hands": once, "kept_warm": wm[0], "load_warm": wm[1], "kept_fresh": fr, "replay_fresh": rf, "import_fresh": imp}
        r = res[name]
        print(f"{name:10s} ops {r['ops']} parts {r['parts']} | replay kit {sum(kit):.2f} (last call {kit[-1]:.2f}) | replay hands {sum(fast):.2f} ({fast[-1]:.2f}) | "
              f"kept warm {sum(wm[0]):.2f} (median {statistics.median(wm[0]):.3f}, worst {max(wm[0]):.3f}; load of the full draft {wm[1][-1]:.3f}) | "
              f"replay fresh {sum(rf):.2f} (median {statistics.median(rf):.2f}) | kept fresh {sum(fr):.2f} (median {statistics.median(fr):.2f}, import {statistics.median(imp):.2f}) | state {len(s1)} bytes", flush=True)
    Path(sys.argv[1]).write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    if sys.argv[1] == "--call":
        one_call(sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5]), sys.argv[6] if len(sys.argv) > 6 else "")
    elif sys.argv[1] == "--replay":
        one_replay(sys.argv[2], int(sys.argv[3]))
    else:
        main()
