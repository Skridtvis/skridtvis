"""The one place from which the owner is told something. For now it only writes a line to the log, one JSON object, which
a cloud's log service can look for ("alert": true)."""
import json
import sys
import time


def tell(text: str, **facts):
    print(json.dumps({"severity": "ERROR", "alert": True, "message": text, "at": round(time.time(), 3), **facts}),
          file=sys.stderr, flush=True)
