"""What pictures of many different parts and of the 48 x 48 baseplate cost: time, memory and calls, through a real server.
The shapes start from a copy of CACHE, as pictures.prepare leaves it, so each run is one on a fresh server.
Usage: measure_pictures.py CACHE OUT.json kinds KINDS SEED [NAME=VALUE ...]     (KINDS different parts, drawn by lot)
       measure_pictures.py CACHE OUT.json heaviest KINDS SKIP [NAME=VALUE ...]  (those with the most triangles, the first SKIP left out)
       measure_pictures.py CACHE OUT.json wordiest KINDS SKIP [NAME=VALUE ...]  (those with the longest files)
       measure_pictures.py CACHE OUT.json baseplate 0 0 [NAME=VALUE ...]"""
import asyncio
import json
import os
import random
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
import psutil  # noqa: E402
from conftest import CACHE, LDRAW, Running  # noqa: E402

os.environ["LDRAW_DIR"], os.environ["KIT_CACHE"] = LDRAW, CACHE

PLATE = "1 2 0 0 0 1 0 0 0 1 0 0 0 1 4186.dat\n"
HOUSE = PLATE + "".join(f"1 4 {x} -24 {z} 1 0 0 0 1 0 0 0 1 3001.dat\n" for x in range(-440, 441, 80) for z in range(-460, 461, 40))


def triangles():
    """For every file of the library: how many triangles the renderer makes of it. Adds up, draws nothing."""
    from pictures.draw import renderer
    r, seen = renderer(), {}

    def count(name, depth=0):
        name = (r.plain(name) or "").lower().replace("/", "\\")
        if name not in seen:
            path, n = r.find(name), 0
            if path and depth < 15:
                for line in open(path, errors="replace"):
                    t = line.split()
                    if t and t[0] in ("3", "4"):
                        n += int(t[0]) - 2
                    elif len(t) >= 15 and t[0] == "1":
                        n += count(" ".join(t[14:]), depth + 1)
            seen[name] = n
        return seen[name]
    return count


def some(what, kinds, seed):
    from check.ldraw import known
    ids = sorted(p.stem.lower() for p in (Path(LDRAW) / "parts").glob("*.dat"))
    if what == "wordiest":
        ids.sort(key=lambda i: -(Path(LDRAW) / "parts" / f"{i}.dat").stat().st_size)
    elif what == "heaviest":
        count = triangles()
        ids.sort(key=lambda i: -count(f"{i}.dat"))
    else:
        random.Random(seed).shuffle(ids)
    skip, out = 0 if what == "kinds" else seed, []
    for i in ids:
        if known(i):
            out.append(i)
            if len(out) == skip + kinds:
                break
    out = out[skip:]
    return "".join(f"1 {k % 15} {120 * (k % 20)} 0 {120 * (k // 20)} 1 0 0 0 1 0 0 0 1 {i}.dat\n" for k, i in enumerate(out))


class Watch:
    """The most memory a worker had, with the renderer it started."""

    def __init__(self, server):
        self.main, self.peak, self.going = psutil.Process(server.proc.pid), 0, True
        self.thread = threading.Thread(target=self.look)
        self.thread.start()

    def look(self):
        while self.going:
            try:
                for w in self.main.children():
                    self.peak = max(self.peak, sum(p.memory_info().rss for p in [w, *w.children(recursive=True)]))
            except psutil.Error:
                pass
            time.sleep(0.01)

    def end(self):
        self.going = False
        self.thread.join()
        return round(self.peak / 2**20)


def main(cache, out, what, kinds, seed, *env):
    folder = Path(tempfile.mkdtemp())
    shutil.copytree(cache, folder / "shapes")
    env = dict(e.split("=") for e in env)
    s = Running(folder, KIT_CACHE=folder / "shapes", **{"MCP_WORKERS": 1, **env})
    if what == "baseplate":
        calls = [("picture", {"model": PLATE}), ("check_model", {"model": PLATE}), ("picture", {"model": HOUSE}), ("check_model", {"model": HOUSE}),
                 ("build", {"ops": [{"op": "put", "part": "4186", "at": [0, 0, 0], "name": "plate"}, {"op": "stack", "part": "3001", "on": "plate"}]})]
    else:
        calls = [("picture", {"model": some(what, int(kinds), int(seed)), "view": "iso", "size": 1024})]
        calls.append(calls[0])
    rows = []
    for tool, args in calls:
        for k in range(1, 30):
            w = Watch(s)
            text, bad, images = asyncio.run(s.acall(tool, args))
            m = s.metered()[-1]
            rows.append({"tool": tool, "parts": args.get("model", "").count("\n"), "try": k, "outcome": m["outcome"], "cpu_s": round(m["cpu"], 2),
                         "wall_s": round(m["wall"], 2), "peak_mb": w.end(), "said": text[:150] if bad else ""})
            if not bad or "Send the same call again" not in text:
                break
    s.stop()
    shapes = folder / "shapes" / "tricache-plain1"
    kept = set((folder / "shapes" / "made-ahead.txt").read_text().split("\n"))
    res = {"what": [what, kinds, seed, env], "new_shapes_mb": round(sum(f.stat().st_size for f in shapes.iterdir() if f.name not in kept) / 2**20),
           "load": [round(x, 1) for x in os.getloadavg()], "calls": rows}
    with open(out, "a") as f:
        f.write(json.dumps(res) + "\n")
    print(json.dumps(res, indent=1))
    shutil.rmtree(folder)


if __name__ == "__main__":
    main(*sys.argv[1:])
