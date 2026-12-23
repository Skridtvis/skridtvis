"""The caller's side of the hands (../../connect.md): one call at a time, and the rule for busy and broken-off answers.
Standard library only. No password, no key, and it never looks for one. Two ways lead to the building tools:
  HANDS_URL is set     straight to that address, as any app does (MCP, Streamable HTTP). The public address stands in the file ADDRESS beside this one.
  it is not set        to the relay, a program outside the builder's workspace, through the socket file hands.sock in the folder one stands in
                       or above it (or HANDS_SOCK). The relay opens the service itself and passes back only the answer text and picture. It
                       allows only the five tools and has a ceiling of calls."""
import base64, json, os, re, socket, ssl, time
import urllib.error, urllib.parse, urllib.request
from pathlib import Path

HERE = Path.cwd()
SOCK = os.environ.get("HANDS_SOCK") or str(next((d / "hands.sock" for d in (HERE, *HERE.parents) if (d / "hands.sock").exists()), HERE / "hands.sock"))
URL = os.environ.get("HANDS_URL", "").strip()
UNSURE = "not certain whether"
BUSY = ("is busy", "is starting up", "No server can be reached", "does not answer at the moment", "memory was full",
        "too many requests", "cannot look up how much money")      # for a server that does not say it as data (_refusal)
PATIENCE = 180          # seconds of waiting for one call, all its tries together


def _name():
    """What this program calls itself at the door: build-with-bricks/VERSION. Some doors refuse the name Python gives itself. VERSION lies in the skill
    (the file for apps) or at the top of the repository; without it the bare name goes out."""
    me, skill = "build-with-bricks", Path(__file__).resolve().parents[2]
    for d in (skill, skill.parent.parent):
        try:
            v = (d / "VERSION").read_text().strip()
        except (OSError, ValueError):
            continue
        if skill.name == me and re.fullmatch(r"[0-9A-Za-z.-]{1,40}", v):
            return me + "/" + v
    return me


class HandsError(RuntimeError):
    pass


def _answer(body, kind):
    """The JSON-RPC answer out of a body that is plain JSON, or an event stream with the answer in one of its events."""
    if "event-stream" in kind:
        for event in re.split(r"\r?\n\r?\n", body):
            data = "\n".join(l[5:].lstrip() for l in event.splitlines() if l.startswith("data:"))
            if data and ("result" in (m := json.loads(data)) or "error" in m):
                return m
        raise ValueError("no answer in the stream")
    return json.loads(body)


def _refusal(facts):
    """What a no says for programs: {"refused": busy | caller_day | total, "retry_after_seconds": ..., "opens_at": ...}; None when it says nothing of the kind."""
    return facts if isinstance(facts, dict) and facts.get("refused") in ("busy", "caller_day", "total") else None


def over_http(url, tool, args, seconds=180):
    """One call at an address, no second try: {"how": ok | said | refused, "text": ..., "picture": base64 or None}, as the relay answers;
    "refusal" beside it when the service said no and why as data (_refusal).
    HandsError when nothing is there to talk to; any other exception means that the call broke off on its way."""
    at = urllib.parse.urlsplit(url)
    if not (at.scheme == "https" or at.scheme == "http" and at.hostname in ("127.0.0.1", "localhost", "::1")):
        raise HandsError("HANDS_URL must be an address that begins with https:// (http:// only on this computer): %s" % url)
    ask = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}}
    req = urllib.request.Request(url, json.dumps(ask).encode(), {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", "User-Agent": _name()})
    try:
        with urllib.request.urlopen(req, timeout=seconds) as r:
            body, kind = r.read().decode("utf-8", "replace"), r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:         # the service says no without looking at the call: too busy, too large, resting
        with e:
            body = e.read().decode("utf-8", "replace")
        try:
            e_ = json.loads(body)["error"]
            return {"how": "said", "text": e_["message"], "refusal": _refusal(e_.get("data"))}
        except (ValueError, KeyError, TypeError):
            if e.code in (408, 429, 500, 502, 503, 504):
                return {"how": "said", "text": "the service is busy (HTTP %d)" % e.code}
            if e.code == 403:                   # our own door says no in JSON: this was somebody in front of it
                raise HandsError("something in front of %s turned this call away before it reached the building tools (HTTP 403). Nothing was done, and sending it again will not help. "
                                 "The service itself may be fine: say so, and go on with the kit" % url) from None
            raise HandsError("%s does not answer like the building tools (HTTP %d). Is the address right?" % (url, e.code)) from None
    except urllib.error.URLError as e:
        if isinstance(e.reason, (ConnectionRefusedError, socket.gaierror, ssl.SSLCertVerificationError)):
            raise HandsError("no connection to the building tools (nothing answers at %s): not open, or down. Build with the kit and say so in the note" % url) from None
        raise
    try:
        m = _answer(body, kind)
    except ValueError:
        if "json" in kind or "event-stream" in kind:
            raise                               # cut off in the middle
        raise HandsError("%s does not answer like the building tools. Is the address right?" % url) from None
    if "error" in m:
        return {"how": "said", "text": m["error"].get("message", ""), "refusal": _refusal(m["error"].get("data"))}
    res = m["result"]
    parts = res.get("content", [])
    return {"how": "said" if res.get("isError") else "ok", "text": "\n".join(c["text"] for c in parts if c.get("type") == "text"),
            "picture": next((c["data"] for c in parts if c.get("type") == "image"), None),
            "refusal": _refusal(res.get("structuredContent")) if res.get("isError") else None}


class Hands:
    def __init__(self, url=None, log=None, patient=True):
        self.url, self.log, self.patient = url or URL or SOCK, log or os.environ.get("HANDS_LOG"), patient
        self.by = "address" if "://" in self.url else "relay"
        self.draft, self.steps, self.parts = None, 0, 0
        self.calls = []                 # (tool, seconds, served by, how it ended)
        self.refusal = None             # of the last request, when the service said no as data
        self.waited = 0                 # seconds, for the call that is being tried now

    def raw(self, tool, args):
        """One request, through the relay or to the address, no second try. (how: ok | said | unsure | busy | cut, text, picture or None)
        HandsError when the calls of the day or the service's money are used up: no further try would help."""
        t, text, pic, how = time.time(), "", None, "cut"
        self.refusal = None
        if len(json.dumps(args)) > 2_400_000:
            raise HandsError("this call is larger than the service takes (2.5 MB): send fewer steps at once")
        try:
            m = over_http(self.url, tool, args) if self.by == "address" else self._relay(tool, args)
            how, text, self.refusal = m["how"], m.get("text") or "", _refusal(m.get("refusal"))
            pic = base64.b64decode(m["picture"]) if m.get("picture") else None
        except HandsError:
            raise
        except (FileNotFoundError, ConnectionRefusedError):
            raise HandsError("no connection to the hands (nothing answers at %s). None was set up: connect to the address (HANDS_URL, ../../connect.md), or build with the kit and say so in the note. It worked before: stop and say so" % self.url) from None
        except Exception as e:  # noqa: BLE001
            how, text = "cut", type(e).__name__
        if how == "refused":
            raise HandsError("the relay refused: " + text)
        if how == "said" and text.startswith("refused at the gate"):
            raise HandsError(text)
        no = self.refusal["refused"] if how == "said" and self.refusal else None
        if no:
            how = "busy" if no == "busy" else "said"
        elif how == "said":
            how = "unsure" if UNSURE in text else "busy" if any(b in text for b in BUSY) else "said"
        self.calls.append((tool, round(time.time() - t, 3), self.by, how))
        if self.log:
            with open(self.log, "a") as f:
                f.write(json.dumps({"tool": tool, "s": self.calls[-1][1], "by": self.by, "how": how, "ops": len(args.get("ops") or []),
                                    "parts": self.parts, "text": "" if how == "ok" else text[:300]}) + "\n")
        if no in ("caller_day", "total"):
            opens = self.refusal.get("opens_at")
            raise HandsError(("your calls for the day are used up" if no == "caller_day" else "the service has reached its limit, for everybody")
                             + (f"; it opens again at {opens}" if opens else "") + ". Nothing was done. Do not call again before then; go on with the kit. It said: " + text)
        return how, text, pic

    def _wait(self, k, text):
        """Before try k + 2 of one call: as long as the service says, else a little longer each time."""
        if k == 0:
            self.waited = 0
        says = (self.refusal or {}).get("retry_after_seconds")
        n = says if isinstance(says, (int, float)) and not isinstance(says, bool) and says >= 0 else min(10, 1 + k)
        if self.waited + n > PATIENCE:
            raise HandsError(f"no answer after {self.waited:g} seconds of waiting, and it asks for {n:g} more. It said: {text[:200]}")
        self.waited += n
        time.sleep(n if self.patient else .05)

    def _relay(self, tool, args):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(180)
        s.connect(self.url)
        s.sendall(json.dumps({"tool": tool, "arguments": args}).encode() + b"\n")
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = s.recv(1 << 20)
            if not chunk:
                break
            buf += chunk
        s.close()
        return json.loads(buf)

    def look(self, tool, args, tries=20):
        """A call that changes nothing: it may be sent again as often as needed."""
        for k in range(tries):
            how, text, pic = self.raw(tool, args)
            if how in ("ok", "said"):
                return how, text, pic
            self._wait(k, text)
        raise HandsError(f"{tool}: no answer after {tries} tries: {text[:200]}")

    def _count(self, text):
        m = re.search(r"The model has ([\d,]+) parts? from ([\d,]+) steps?", text)
        return (int(m[1].replace(",", "")), int(m[2].replace(",", ""))) if m else None

    def steps_now(self):
        how, text, _ = self.look("build", {"draft": self.draft})
        c = self._count(text)
        if how != "ok" or not c:
            raise HandsError("the draft cannot be read: " + text[:200])
        return c[1]

    def build(self, ops, tries=20):
        """New steps, kept exactly once. The rule: busy = nothing was done, wait and send again. Not certain = look at the
        draft first. If its step count has grown, take exactly that many steps back and send the call again: so the answer
        (names, refused steps, the check) is not lost either, and no step is there twice."""
        for k in range(tries):
            how, text, _ = self.raw("build", {"ops": ops, **({"draft": self.draft} if self.draft else {})})
            if how == "ok":
                self.draft = re.search(r"d_[0-9a-f]{32}", text)[0] if "d_" in text else self.draft
                c = self._count(text)
                self.parts, self.steps = c if c else (self.parts, self.steps)
                return text
            if how == "said":
                raise HandsError(text)
            self._wait(k, text)
            if how in ("unsure", "cut") and self.draft:
                while (more := self.steps_now() - self.steps) > 0:
                    self.raw("build", {"draft": self.draft, "undo": more})      # whatever it answers, the count is looked at again
                if more < 0:
                    raise HandsError("the draft has fewer steps than before the call")
        raise HandsError(f"build: no answer after {tries} tries: {text[:200]}")

    def undo(self, n):
        """Take back the last n steps, once, by the same rule."""
        want = max(0, self.steps - n)
        for k in range(20):
            how, text, _ = self.raw("build", {"draft": self.draft, "undo": self.steps - want})
            if how == "said":
                raise HandsError(text)
            if how != "ok":
                self._wait(k, text)
            now = self.steps_now()
            if now == want:
                self.steps = now
                return
            if now != self.steps:
                raise HandsError(f"the draft has {now} steps; it should have {self.steps} or {want}")
        raise HandsError("undo: no answer")

    def text(self):
        """The whole model text, in portions."""
        out, at = [], 1
        while True:
            how, t, _ = self.look("check_model", {"draft": self.draft, "text_from": at})
            if how != "ok":
                raise HandsError(t)
            out += [l for l in t.splitlines() if re.match(r"1 \S+ [-\d]", l) and l.endswith(".dat")]
            m = re.search(r"with text_from (\d+)", t)
            if not m:
                return out
            at = int(m[1])


def refused(text):
    return re.findall(r"^- op (\d+) .*?refused: (.*)$", text, re.M)


def verdict(text):
    """What the check says, as plain figures: (word, overlaps, groups apart?)"""
    m = re.search(r"Check: (passed|not passed|doubtful)", text)
    n = re.search(r"([\d,]+) (?:sure )?overlaps?\b", text)
    return (m[1] if m else None, int(n[1].replace(",", "")) if n else 0)
