"""One engine process: python -m server.worker <module with JOBS>. Reads jobs, writes answers, one at a time, until its
standard input ends."""
from __future__ import annotations

import importlib
import json
import os
import resource
import sys
import traceback


def cpu():
    return sum(u.ru_utime + u.ru_stime for u in map(resource.getrusage, (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)))


def main():
    # The line to the parent is kept apart: whatever the engine or a child prints goes to standard error.
    line_in, line_out = os.fdopen(os.dup(0), "rb"), os.fdopen(os.dup(1), "wb")
    nothing = os.open(os.devnull, os.O_RDONLY)
    os.dup2(nothing, 0)
    os.dup2(2, 1)

    def say(message):
        data = json.dumps(message).encode()
        line_out.write(len(data).to_bytes(4, "big") + data)
        line_out.flush()

    jobs = importlib.import_module(sys.argv[1])
    from .jobs import Refusal
    jobs.warm_up()
    say({"ready": True})
    while head := line_in.read(4):
        message = json.loads(line_in.read(int.from_bytes(head, "big")))
        t = cpu()
        try:
            reply = {"result": jobs.JOBS[message["job"]](**message["args"])}
            reply["cpu"] = cpu() - t
            say(reply)
        except Refusal as e:
            say({"said": str(e), "cpu": cpu() - t})
        except Exception:
            traceback.print_exc()
            say({"fault": True, "cpu": cpu() - t})


if __name__ == "__main__":
    main()
