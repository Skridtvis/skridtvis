"""What calls cost, measured from outside: the recorded builds in 20 calls each through HTTP, then a check and pictures.
Usage: measure.py OUT.json [workers ...]"""
import asyncio
import json
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
import psutil  # noqa: E402
from conftest import Running, draft_id, recorded, unpack  # noqa: E402


def memory(s):
    main = psutil.Process(s.proc.pid)
    kids = [p.memory_info().rss for p in main.children() if "server.worker" in " ".join(p.cmdline())]
    return {"server_mb": round(main.memory_info().rss / 2**20), "workers_mb": sorted(round(k / 2**20) for k in kids),
            "all_mb": round((main.memory_info().rss + sum(kids)) / 2**20)}


async def drive(url, name):
    from mcp import Client
    ops, d, size = recorded(name), None, 0
    cut = [round(len(ops) * k / 20) for k in range(21)]
    async with Client(url, read_timeout_seconds=240) as c:
        for a, b in zip(cut, cut[1:]):
            text, bad, _ = unpack(await c.call_tool("build", {"ops": ops[a:b], **({"draft": d} if d else {})}))
            assert not bad, text
            d, size = draft_id(text), size + len(text)
        await c.call_tool("check_model", {"draft": d})
        for view in ("iso", "iso", "front"):
            await c.call_tool("picture", {"draft": d, "view": view})
    return size


def summary(rows):
    return {k: {"sum": round(sum(r[k] for r in rows), 3), "median": round(statistics.median(r[k] for r in rows), 3),
                "worst": round(max(r[k] for r in rows), 3)} for k in ("cpu", "wall")}


def main(out, sizes):
    res = {}
    for workers in sizes:
        folder = Path(tempfile.mkdtemp())
        t0 = time.time()
        s = Running(folder, MCP_WORKERS=workers)
        r = res[f"{workers} workers"] = {"all_ready_s": round(time.time() - t0, 1), "at_rest": memory(s)}
        r["worker_start"] = [m for m in s.metered() if m["tool"] == "worker_start"]
        for name in ("rooster", "crab"):
            for run in ("first", "again"):
                n = len(s.metered())
                size = asyncio.run(drive(s.url, name))
                rows = s.metered()[n:]
                r[f"{name}, {run}"] = {"build": summary([m for m in rows if m["tool"] == "build"]), "build_answers_chars": size,
                                       "check_s": [m["cpu"] for m in rows if m["tool"] == "check_model"],
                                       "picture_cpu": [m["cpu"] for m in rows if m["tool"] == "picture"],
                                       "picture_wall": [m["wall"] for m in rows if m["tool"] == "picture"]}

        async def crowd():
            await asyncio.gather(*(drive(s.url, n) for n in ["rooster", "crab", "rooster", "crab"][:workers]))
        asyncio.run(crowd())
        r["after_work"] = memory(s)
        s.stop()
    # from nothing to the first answer: the process is started, and a build is asked for until it is answered
    times = []
    for _ in range(3):
        folder = Path(tempfile.mkdtemp())
        t0 = time.time()
        s = Running(folder, MCP_WORKERS=1)
        assert not s.call("build", ops=[{"op": "put", "part": "3001", "at": [0, 0, 0]}])[1]
        times.append(round(time.time() - t0, 2))
        s.stop()
    res["start_to_first_build_answer_s"] = times
    res["load_average"] = psutil.getloadavg()
    Path(out).write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


main(sys.argv[1], [int(x) for x in sys.argv[2:]] or [2, 4])
