"""A stand-in for Google Cloud Storage's JSON interface, as far as shelf.py uses it, written from its documentation. It can
be told to fail: refuse, hang, trickle, throttle, or carry out a write and break off before the answer."""
import json
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit


class FakeBucket:
    def __init__(self, name="models"):
        self.name, self.things, self.lock = name, {}, threading.Lock()   # name: (bytes, generation, time)
        self.generation = 1_700_000_000_000_000
        self.faults = []          # (method or "", fault, how many times; -1: always)
        self.seen = []
        self.page = 1000
        self.now = time.time
        self.then = lambda: None  # what happens elsewhere after a write that broke off
        self.asked = lambda: None # and between the answer which generation is there and its arrival
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            log_message = lambda *a: None  # noqa: E731
            do_GET = do_POST = do_DELETE = lambda self: outer.handle(self)  # noqa: E731
        ThreadingHTTPServer.daemon_threads = True
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.address = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def fail(self, fault, method="", times=-1):
        self.faults.append([method, fault, times])

    def heal(self):
        self.faults.clear()

    def _fault(self, method):
        with self.lock:
            for f in self.faults:
                if f[0] in ("", method) and f[2]:
                    f[2] -= 1
                    return f[1]

    def handle(self, h):
        u = urlsplit(h.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        body = h.rfile.read(int(h.headers.get("content-length", 0)))
        self.seen.append((h.command, u.path, q, dict(h.headers)))
        fault = self._fault(h.command)
        if fault == "hang":
            time.sleep(60)
        if fault in (401, 403, 429, 500, 503):
            return self.answer(h, fault, b"{}")
        status, data, headers = self.carry_out(h.command, u.path, q, body)
        if h.command == "GET" and q.get("fields") == "generation":
            self.asked()
        if fault == "break off":          # done, but nobody hears of it
            self.then()
            h.close_connection = True
            return h.connection.close()
        if fault == "trickle":
            h.send_response(200)
            h.send_header("content-length", "1000")
            h.end_headers()
            for _ in range(1000):
                h.wfile.write(b"x")
                h.wfile.flush()
                time.sleep(0.3)
        self.answer(h, status, data, headers)

    def answer(self, h, status, data, headers=None):
        h.send_response(status)
        for k, v in {"content-length": str(len(data)), **(headers or {})}.items():
            h.send_header(k, v)
        h.end_headers()
        h.wfile.write(data)

    def carry_out(self, method, path, q, body):
        up, objects = f"/upload/storage/v1/b/{self.name}/o", f"/storage/v1/b/{self.name}/o"
        with self.lock:
            if method == "POST" and path == up:
                name, now = q["name"], self.things.get(q["name"])
                if "ifGenerationMatch" in q and int(q["ifGenerationMatch"]) != (now[1] if now else 0):
                    return 412, b"{}", {}
                self.generation += 1
                self.things[name] = (body, self.generation, self.now())
                return 200, json.dumps({"name": name, "generation": str(self.generation)}).encode(), {}
            if method == "GET" and path == objects:
                names = sorted(n for n in self.things if n.startswith(q.get("prefix", "")) and n > q.get("pageToken", ""))
                page = names[:self.page]
                out = {"items": [{"name": n, "generation": str(self.things[n][1]), "size": str(len(self.things[n][0])),
                                  "timeCreated": datetime.fromtimestamp(self.things[n][2], timezone.utc).isoformat().replace("+00:00", "Z")}
                                 for n in page]}
                if not page:
                    del out["items"]
                if len(names) > self.page:
                    out["nextPageToken"] = page[-1]
                return 200, json.dumps(out).encode(), {}
            name = unquote(path.removeprefix(objects + "/"))
            if not path.startswith(objects + "/") or name not in self.things:
                return 404, b"{}", {}
            data, generation, _ = self.things[name]
            if method == "DELETE":
                if "ifGenerationMatch" in q and int(q["ifGenerationMatch"]) != generation:
                    return 412, b"{}", {}
                del self.things[name]
                return 204, b"", {}
            if q.get("generation", str(generation)) != str(generation):
                return 404, b"{}", {}          # overwritten, and no old versions are kept
            if q.get("alt") == "media":        # no header names the generation here: Google documents none
                return 200, data, {}
            return 200, json.dumps({"name": name, "generation": str(generation), "size": str(len(data))}).encode(), {}

    def close(self):
        self.server.shutdown()
        self.server.server_close()
