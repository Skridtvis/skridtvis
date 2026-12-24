"""The five tools: what they take, what they answer. The engine work itself is done by the workers (jobs.py)."""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
import time

import mcp_types as types

from pictures import VIEWS

from . import elsewhere, words
from .drafts import DraftConflict, DraftUnknown, Full
from .meter import Call
from .pool import Busy, Crashed, OutOfTime, Said, TooMuchMemory, half
from .shelf import Down, within

log = logging.getLogger("server.tools")

DRAFT = {"type": "string", "description": "The id of a draft from an earlier build answer (d_ and 32 characters)."}
MODEL = {"type": "string", "description": "A model as LDraw text: one line per part, `1 colour x y z a b c d e f g h i part.dat`. Submodels (0 FILE) are read too."}


MEASURING = 0.6   # of a call's time: how long a brought model may be measured at most; less when the check's own first steps were slow (check.REST)
ANSWERING = 0.85  # of a call's time: when the answer of a brought model is there, finished or not; the rest brings it to the caller


SEARCHES = 10    # in one call of find_parts
GROUPS = 40      # of a model that is not one group: how many are named in the text
FOUND = 150      # parts in the answer to several searches, all together: some 40,000 characters


class Stop(Exception):
    """The call cannot be done as asked; the text says why and what to send instead."""


class StoreFailed(Exception):
    """The place where the drafts are kept is down or slow; the text says what that means for the caller."""


def _tool(name, title, description, properties, required=(), *, changes=False):
    return types.Tool(
        name=name, title=title, description=description,
        input_schema={"type": "object", "properties": properties, "required": list(required), "additionalProperties": False},
        # build can take parts and steps off its own draft again, so it is marked as one that can destroy
        annotations=types.ToolAnnotations(title=title, read_only_hint=not changes, destructive_hint=changes,
                                          idempotent_hint=not changes, open_world_hint=False))


def listed(s) -> list[types.Tool]:
    return [
        _tool("about", "How building and checking work",
              "Explains the coordinates, every building step with an example, the colours, the limits, and what the check does and does not look at.", {}),
        _tool("find_parts", "Search for parts",
              "Searches LEGO parts by words from their names (\"brick 2 x 4\", \"slope curved\", \"window\", \"tile round\") or by part number: one search in query, or up to 10 at once in queries. Returns each part's id, name, size in studs and plates, its joints and, where it matters, how it lies at rot 0 (which side a slope falls to, where side studs point). Plain parts come before printed ones.",
              {"query": {"type": "string", "maxLength": 200, "description": "Words from the part's name, or a part number."},
               "queries": {"type": "array", "minItems": 1, "maxItems": SEARCHES, "items": {"type": "string", "maxLength": 200},
                           "description": "Instead of query: up to 10 searches in one call, for example [\"brick 2 x 4\", \"slope 45 2 x 1\"]. Each gets an answer of its own."},
               "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 15, "description": "How many parts to return for each search. Several searches together return at most 150."},
               "plain": {"type": "boolean", "default": False, "description": "true leaves out printed and stickered parts."}}),
        _tool("build", "Build a model",
              "Places parts by a list of steps (ops), starting a new model or going on with a draft, and keeps the result as a draft. Send a known run of steps together in one call; split only where the next step needs an answer (a refused step, the check, a picture). Can also take back the draft's last steps. Returns the draft's id, the steps that were refused and why, and whether the parts fit and hold together. Strength and tipping are not checked.",
              {"ops": {"type": "array", "maxItems": s.ops_per_call, "items": {"type": "object"},
                       "description": "The new steps, in order, for example [{\"op\": \"put\", \"part\": \"3001\", \"colour\": \"red\", \"at\": [0, 0, 0], \"name\": \"core\"}, {\"op\": \"stack\", \"part\": \"3003\", \"on\": \"core\"}]. Steps: put, turn, pose, stack, attach, attach_pair, standoff, reach, chain, remove; the tool about describes them."},
               "draft": {**DRAFT, "description": DRAFT["description"] + " Without it a new model is started."},
               "undo": {"type": "integer", "minimum": 0, "description": "Take back this many of the draft's last steps before the new ones."},
               "text": {"type": "boolean", "default": False, "description": "Also return the model text (LDraw). A long one comes in portions from check_model."}}, changes=True),
        _tool("check_model", "Check a model",
              "Checks whether the parts of a model fit and hold together: overlaps, parts with no known joint to the rest, unknown parts, with line numbers. Takes any model as LDraw text, or a draft. For a draft it can also return the model text, in portions. Strength and tipping are not checked.",
              {"model": MODEL, "draft": DRAFT,
               "structured": {"type": "boolean", "default": False, "description": "For programs: also return the verdict and every reason as data (code, detail, all line numbers, sure). With brought also the places to look at and the questions."},
               "brought": {"type": "boolean", "default": False,
                           "description": "With a model: true when a person brings it, never for one you built. Small overlaps and loose parts are then places to look at, and only bad overlaps fail."},
               "text_from": {"type": "integer", "minimum": 1, "description": "With a draft: also return the model text, from this line on (1 is the start)."}}),
        _tool("picture", "Draw a picture of a model",
              "Draws a draft, or a model given as LDraw text, from one side, as a computer drawing of the parts.",
              {"draft": DRAFT, "model": MODEL,
               "view": {"type": "string", "enum": list(VIEWS), "default": "iso",
                        "description": "iso: from above, the front on the lower right and the left side (-x) on the lower left; iso_left: the front on the lower left and the right side (+x) on the lower right; iso_back: from above and behind; or straight at the front, back, left, right or top (the front at the bottom)."},
               "size": {"type": "integer", "minimum": 200, "maximum": 1024, "default": 640, "description": "Width and height in pixels."}}),
    ]


# ---------------------------------------------------------------- arguments
def _text(args, key, most=None):
    v = args.get(key)
    if v is None:
        return None
    if not isinstance(v, str):
        raise Stop(f"{key} must be text.")
    if most and len(v.encode("utf-8", "replace")) > most:
        raise Stop(f"{key} is too long: at most {most:,} bytes.")
    return v


def _whole(args, key, default, lo, hi):
    v = args.get(key)
    if v is None:
        return default
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v in (float("inf"), float("-inf")) or int(v) != v or not lo <= v <= hi:
        raise Stop(f"{key} must be a whole number from {lo} to {hi:,}.")
    return int(v)


def _one_of(args, s):
    """(model text, draft id): exactly one of them."""
    model, draft = _text(args, "model", s.model_bytes), _text(args, "draft")
    if (model is None) == (draft is None):
        raise Stop("Send either model (LDraw text) or draft (an id from build), not both and not neither.")
    if model is not None and not model.strip():
        raise Stop("The model is empty. It needs LDraw text with one line per part.")
    return model, draft


def _search_words(q, what):
    if q is not None and not isinstance(q, str):
        raise Stop(f"{what} must be text.")
    if q is not None and len(q.encode("utf-8", "replace")) > 200:
        raise Stop(f"{what} is too long: at most 200 bytes.")
    if not q or not q.strip():
        raise Stop(f"{what} needs words from a part's name, for example \"brick 2 x 4\", or a part number.")
    return q


# ---------------------------------------------------------------- answers
def _found_text(r) -> list[str]:
    """One search's answer in lines."""
    found = r["found"]
    if not found and r["left_out"]:
        return [f"No plain part was found. {_count(r['left_out'], 'printed or stickered part')} would fit: leave plain out to see them."]
    if not found:
        return ["No part was found. Fewer or plainer words may help: brick, plate, tile, slope, cone, dome, arch, round, window, door, fence, plant."]
    turned = any(p["lies"] for p in found)
    out = [("" if r["all_words"] else "No part has all these words in its name; these have most of them. ")
           + ("".join(f"Also searched as: {w}. " for w in r["also"]))
           + f"{_count(len(found), 'part')} (id | name | size, studs on top included | joints{' | how it lies at rot 0, where that matters' if turned else ''}):"]
    for p in found:
        size = "{:g} x {:g} studs, {:g} plates high".format(*p["size"]) if p["size"] else "size unknown"
        out.append(f"{p['id']} | {p['name']} | {size} | {', '.join(f'{k} {n}' for k, n in p['joints'].items()) or 'none known'}" + (f" | {p['lies']}" if p["lies"] else ""))
    return out


def _count(n, what):
    return f"{n:,} {what}" + ("" if n == 1 else "s")


def _brought_verdict(v) -> list[str]:
    """The answer for a model that a person brings: what fails, then the places to look at, then what nothing holds, as a question."""
    look, loose = v["look"], v["loose"]
    head = {"passed": "Check: passed", "doubtful": "Check: not finished (ok: false)", "failed": "Check: not passed"}[v["verdict"]]
    places = loose["ask"] + loose["look"]
    out = [f"{head}, as a model that a person brings. {_count(v['parts'], 'part')}, "
           + (f"{_count(v['overlaps'], 'overlap')} too bad to pass" if v["overlaps"] else "no bad overlap found so far" if any(r["code"] == "not_finished" for r in v["reasons"]) else "no bad overlap")
           + (f", {_count(look['count'], 'small overlap')} to look at" if look["count"] else "")
           + (", all joined in one group." if v["groups"]["count"] == 1 else f", {_count(places, 'place')} with loose parts." if places else "."),
           *(f"- {r['detail']}" for r in v["reasons"])]
    if look["count"]:
        out += [f"Look here ({look['count']:,}" + (f", the {len(look['list'])} deepest are listed" if look["count"] > len(look["list"]) else "") + "):",
                *(f"- {x['detail']}" for x in look["list"])]
    for n, listed, title in ((loose["ask"], loose["ask_list"], loose["question"]), (loose["look"], loose["look_list"], "Loose parts, look here")):
        if n:
            out += [f"{title} ({n:,}" + (f", {len(listed)} are listed" if n > len(listed) else "") + "):", *(f"- {x['detail']}" for x in listed)]
    if places and not loose["all_read"]:
        out.append("Some parts were not read (above). One of them may be what holds a loose part.")
    if not loose["complete"]:
        out.append("There was no time to look at everything around the loose parts.")
    return [*out, *(f"Note: {n}" for n in v["notes"]), v["not_checked"]]


def _verdict(v, names=None) -> list[str]:
    """The check's answer in lines: what is surely wrong first, then what is only possible, as a warning. With names, a
    line number is given its part's name."""
    def line(r):
        which = [f"line {n} is {names[n - 1]}" for n in r["lines"][:8] if 0 < n <= len(names)] if names else []
        return f"- {r['detail']}" + (f" ({', '.join(which)})" if which else "")

    def groups():
        """Every group beside the largest by its first line, those that touch nothing first."""
        beside = v.get("groups", {}).get("beside")
        if not beside:
            return []
        name = lambda n: f" ({names[n - 1]})" if names and 0 < n <= len(names) else ""  # noqa: E731
        one = lambda g: f"line {g['line']}{name(g['line'])}, {_count(g['parts'], 'part')}" + (", touches another group" if g["touches"] else "")  # noqa: E731
        shown = beside["list"][:GROUPS]
        more = beside["count"] - len(shown)
        return ["The groups beside the largest, each by its first line: " + "; ".join(map(one, shown)) + (f"; and {_count(more, 'more group')}" if more else "") + "."]

    possible = v["possible_overlaps"]
    surely = v["overlaps"] - possible
    warnings = [line(r) for r in v["reasons"] if r["code"] == "overlap" and not r["sure"]]
    rest = [line(r) for r in v["reasons"] if r["code"] != "overlap" or r["sure"]]
    if v["verdict"] == "passed":
        out = [f"Check: passed. {_count(v['parts'], 'part')}, no overlaps, all joined in one group."]
    elif v["verdict"] == "doubtful":
        apart = any(r["code"] == "separate_groups" for r in v["reasons"])
        out = ["Check: doubtful (ok: false)." + (f" There are no sure overlaps, but {_count(possible, 'possible overlap')}." if possible else " There are no overlaps.")
               + (f" {v['groups']['count']:,} groups of parts touch where no joint is known." if apart else "")
               + " This is a warning, not a failure: the parts may " + ("fit" if possible else "") + (" and " if possible and apart else "")
               + ("hold" if apart else "") + " in reality, and the check cannot tell."]
    else:
        out = ["Check: not passed." + (f" {_count(surely, 'sure overlap')}, {_count(possible, 'possible overlap')}." if possible else
                                       f" {_count(surely, 'overlap')}." if surely else "")]
    if v["verdict"] == "doubtful":
        out += warnings + rest + groups()
    else:
        out += rest + groups()
        if warnings:
            out += ["Warnings, overlaps that are only possible:", *warnings]
    return [*out, *(f"Note: {n}" for n in v["notes"]), v["not_checked"]]


def _data(v) -> dict:
    """The check's answer for a program, in the check's own words. Only what it says of the caller's model; how it came to it
    (the joints it let pass, the times, the lines of every group) stays here. `groups_beside_the_largest` names each by its first line, at most 200. With `brought` also the places to look at and the questions, each with a
    code of its own; they are no reasons, as none of them fails the model. What was not measured is a reason: `not_measured`."""
    def coded(some, code):
        return [{"code": code, "detail": x["detail"], "lines": x["lines"]} for x in some]

    out = {"verdict": v["verdict"], "ok": v["ok"], "parts": v["parts"], "overlaps": v["overlaps"], "possible_overlaps": v["possible_overlaps"],
            "groups": v["groups"]["count"], "groups_beside_the_largest": v["groups"].get("beside", {"count": 0, "list": []}), "reasons": v["reasons"], "unknown_parts": v["unknown_parts"], "notes": v["notes"],
            "not_checked": v["not_checked"]}
    if v.get("brought"):
        look, loose = v["look"], v["loose"]
        out |= {"brought": True, "not_measured": v["unmeasured"],
                "look_here": {"small_overlaps": look["count"], "loose_parts": loose["look"],
                              "list": coded(look["list"], "small_overlap") + coded(loose["look_list"], "loose_part")},
                "questions": {"question": loose["question"], "count": loose["ask"], "list": coded(loose["ask_list"], "nothing_holds")},
                "all_parts_read": loose["all_read"], "all_neighbours_seen": loose["complete"]}
    return out


BELOW = re.compile(r": (?:put|base) at \(.*; it reaches .* below that, down to h ")
OFF = re.compile(r"off target by (\d+(?:\.\d+)?)")


def _build_text(s, draft, ops, r, text) -> str:
    good = [x for x in r["results"] if x["ok"]]
    bad = [x for x in r["results"] if not x["ok"]]
    out = [f"Draft: {draft}" if draft else "No draft was kept, because no part was placed.",
           f"The model has {_count(r['parts'], 'part')} from {_count(r['ops'], 'step')}."]
    if r["undone"]:
        out.append(f"Taken back: {r['undone']}.")
    if ops:
        out.append(f"New steps carried out: {len(good)} of {len(ops)}.")
    if bad:
        out.append("Refused (these placed nothing and are not kept; op 0 is the first one sent):")
        for x in bad:
            op = ops[x["i"]] if isinstance(ops[x["i"]], dict) else {}
            what = " ".join(v[:40] for v in (op.get("op"), op.get("part")) if isinstance(v, str))
            out.append(f"- op {x['i']} {f'({what}) ' if what else ''}refused: {x['error'][:400]}")
    given = []
    for x in good:
        op = ops[x["i"]]
        if op.get("op") != "remove" and x["names"] != [op.get("name")]:
            given.append(f"op {x['i']}: {', '.join(x['names'])}")
    if given:
        out.append("Names of the new parts: " + "; ".join(given) + ".")
    off = [l for l in r["log"] if (m := OFF.search(l)) and float(m.group(1)) > 0.5]
    if off:
        out += ["Placed away from where they were asked to be:", *(f"- {l[:300]}" for l in off[:20])]
    low = [l for l in r["log"] if BELOW.search(l)]
    if low:
        out += ["Reaching below the h that was given:", *(f"- {l[:300]}" for l in low[:20])]
    moved = [l for l in r["log"] if "; moved, because" in l and l not in off]
    if moved:
        out += ["Not in the first place tried, where the parts would run into each other:", *(f"- {l[:300]}" for l in moved[:20])]
    if r["check"]:
        out += ["", *_verdict(r["check"], r["names"])]
        if text:
            out += _portion(s, r["ldr"], 1)
        else:
            out += ["", "The model text (LDraw) comes with \"text\": true, or from check_model with this draft and text_from 1."]
    return "\n".join(out)


def _portion(s, ldr, start) -> list[str]:
    lines = ldr.splitlines()
    if start > len(lines):
        raise Stop(f"The model text has {len(lines):,} lines; text_from must be one of them.")
    size, end = 0, start - 1
    while end < len(lines) and size + len(lines[end]) + 1 <= s.portion_chars:
        size += len(lines[end]) + 1
        end += 1
    more = f" The rest follows from check_model with text_from {end + 1}." if end < len(lines) else ""
    return ["", f"Model text (LDraw), lines {start:,} to {end:,} of {len(lines):,}.{more}", *lines[start - 1:end]]


# ---------------------------------------------------------------- the tools
class Tools:
    def __init__(self, settings, pool, store, meter, spend):
        self.s, self.pool, self.store, self.meter, self.spend = settings, pool, store, meter, spend
        self.drafts: dict[str, list] = {}   # draft: [its lock, how many hold it or wait]
        self.running: set[asyncio.Task] = set()
        self.tools = listed(settings)
        self.takes = {t.name: set(t.input_schema["properties"]) for t in self.tools}
        self.about_text = words.ABOUT % {"hours": settings.draft_hours, "safe": settings.draft_safe_hours,
                                         "ops_per_call": settings.ops_per_call,
                                         "draft_parts": settings.draft_parts, "draft_ops": settings.draft_ops,
                                         "model_parts": settings.model_parts, "op_seconds": settings.op_seconds,
                                         "picture_parts": settings.picture_parts, "picture_kinds": settings.picture_kinds}
        self.hands_limits = {"ops_per_call": settings.ops_per_call, "ops": settings.draft_ops, "parts": settings.draft_parts,
                             "seconds": settings.build_seconds, "op_seconds": settings.op_seconds}
        self.picture_limits = {"most": settings.picture_parts, "kinds": settings.picture_kinds,
                               "make_seconds": settings.picture_make_seconds, "cache_bytes": settings.picture_cache_mb << 20}
        self.check_limits = {"parts": settings.model_parts, "bytes": settings.model_bytes, "reasons": settings.reasons,
                             "listed": 20}
        self.data_limits = {**self.check_limits, "reasons": 40, "listed": 1000}     # what the check itself gives

    async def call(self, name: str, args: dict) -> types.CallToolResult:
        """A call goes on to its end even if the caller hangs up: what it costs must reach the meter and the month's figure."""
        self.spend.begin()
        task = asyncio.create_task(self._call(name, args))
        self.running.add(task)
        task.add_done_callback(lambda t: (self.running.discard(t), self.spend.end()))
        return await asyncio.shield(task)

    async def _call(self, name, args):
        """One call from beginning to end: the limits, the work, plain words for whatever goes wrong, the meter."""
        t0 = time.monotonic()
        spent = {"cpu": 0.0, "waited": 0.0, "data": None}
        outcome = "ok"
        size_in = len(json.dumps(args))
        try:
            extra = set(args) - self.takes[name]
            if extra:
                known = ", ".join(sorted(self.takes[name])) or "nothing"
                raise Stop(f"{name} does not take {', '.join(sorted(e[:40] for e in extra))}. It takes: {known}.")
            if why := await self.spend.resting():
                outcome = "resting"
                opens = self.spend.opens()      # None: the figure could not be looked up, which passes in a minute
                elsewhere.not_done("resting" if opens else "busy", opens)
                content = [why]
            else:
                content = await getattr(self, name)(args, spent)
        except DraftUnknown:
            outcome, content = "refused", [words.DRAFT_UNKNOWN]
        except Full:
            outcome, content = "full", [words.NO_ROOM]
        except StoreFailed as e:
            outcome, content = "store", [str(e)]
        except (Stop, Said, DraftConflict) as e:
            spent["cpu"] += getattr(e, "cpu", 0.0)
            outcome, content = "refused", [_sentence(str(e))]
        except Busy as e:
            outcome = "busy"
            content = ["The server is starting up. Nothing was done; try again in half a minute." if str(e) == "starting" else
                       "The server is busy, with other models or with an earlier call for this one. Nothing was done; try again in a few seconds."]
        except OutOfTime as e:
            spent["cpu"] += e.cpu
            outcome = "out_of_time"
            content = [f"The picture took more than {self.s.picture_seconds:g} seconds and was stopped. Draw a smaller part of the model, sent as its lines of model text."
                       if name == "picture" else
                       f"The work was stopped after {self.s.call_seconds:g} seconds, and nothing of this call was kept. Send less at once: fewer steps, or a smaller model."]
        except TooMuchMemory as e:
            spent["cpu"] += e.cpu
            outcome = "memory"
            content = ["The server's memory was full with several large models at once, so this work was stopped, and nothing of this call was kept. "
                       "Try again in a minute, or send a smaller model." if e.together else
                       "The work was stopped because it needed too much memory, and nothing of this call was kept. Send a smaller model, or draw a smaller part of it."]
        except Crashed as e:
            spent["cpu"] += e.cpu
            outcome = "crashed"
            content = ["The work broke off through a fault on the server's side, and nothing of this call was kept. Try it once more; if it happens again, send fewer steps to find the one that causes it."]
        except Exception:
            log.exception("%s failed", name)
            outcome, content = "crashed", ["Something went wrong on the server's side, and this call gave no result. Try it once more."]
        blocks = [types.TextContent(type="text", text=self._fit(c)) if isinstance(c, str) else c for c in content]
        data = spent["data"] if outcome == "ok" else None
        size_out = sum(len(b.text if b.type == "text" else b.data) for b in blocks) + (len(json.dumps(data)) if data else 0)
        self.meter.record(Call(name, outcome, spent["cpu"], time.monotonic() - t0, spent["waited"], size_in, size_out))
        return types.CallToolResult(content=blocks, structured_content=data, is_error=outcome != "ok")

    def _fit(self, text):
        text = text.encode("utf-8", "replace").decode()  # half characters cannot be sent
        if len(text) <= self.s.answer_chars:
            return text
        return text[:self.s.answer_chars - 100] + "\n(The answer was too long and ends here.)"

    async def _work(self, spent, job, **args):
        picture = job == "picture"
        try:
            done = await self.pool.run(job, args, picture or job == "check", self.s.picture_seconds if picture else None)
        except Busy:
            elsewhere.not_done("busy")      # no worker was free, so nothing was begun
            raise
        spent["cpu"] += done.cpu
        spent["waited"] += done.waited
        return done.result

    async def _load(self, draft):
        data, revision = await self._store(words.NOT_READ, self.store.load, draft)
        return data.decode(), revision

    async def _store(self, otherwise, fn, *args):
        """The store, or a plain refusal when it is down or slow: never a wait without end."""
        self.spend.store()
        try:
            return await within(self.s.store_seconds + 2, fn, *args)
        except (Down, TimeoutError, OSError) as e:
            log.error("the drafts' store failed: %s: %s", type(e).__name__, e)
            raise StoreFailed(otherwise) from None

    @contextlib.asynccontextmanager
    async def _alone(self, draft):
        """Calls for one draft wait for each other, from reading it to keeping it. Between containers the store decides."""
        turn = self.drafts.setdefault(draft, [asyncio.Lock(), 0])
        if turn[1] > half(self.s.waiting):
            raise Busy("busy")
        turn[1] += 1
        try:
            try:
                await asyncio.wait_for(turn[0].acquire(), self.s.wait_seconds)
            except TimeoutError:
                raise Busy("busy") from None
            try:
                yield
            finally:
                turn[0].release()
        finally:
            turn[1] -= 1
            if not turn[1]:
                self.drafts.pop(draft, None)

    async def about(self, args, spent):
        return [self.about_text]

    async def find_parts(self, args, spent):
        one, many = args.get("query"), args.get("queries")
        if (one is None) == (many is None):
            raise Stop("Send either query (one search) or queries (a list of up to 10 searches), not both and not neither.")
        limit, plain = _whole(args, "limit", 15, 1, 50), args.get("plain")
        if plain is not None and not isinstance(plain, bool):
            raise Stop("plain is true or false.")
        if many is None:
            query = _search_words(one, "query")
            return ["\n".join(_found_text((await self._work(spent, "find", queries=[query], limit=limit, plain=bool(plain)))[0]))]
        if isinstance(many, str):  # some clients send a list as text
            try:
                many = json.loads(many)
            except (ValueError, RecursionError):
                many = None
        if not isinstance(many, list) or not many:
            raise Stop("queries must be a list of searches, for example [\"brick 2 x 4\", \"slope 45 2 x 1\"].")
        if len(many) > SEARCHES:
            raise Stop(f"These are {len(many):,} searches; one call takes {SEARCHES}. Send them in several calls.")
        told = {}
        for k, q in enumerate(many):       # a search that cannot be done says so in its place; the others are done
            try:
                _search_words(q, "This search")
            except Stop as e:
                told[k] = str(e)
        good = [k for k in range(len(many)) if k not in told]
        each = min(limit, FOUND // len(many))
        found = dict(zip(good, await self._work(spent, "find", queries=[many[k] for k in good], limit=each, plain=bool(plain)))) if good else {}
        out = []
        if each < limit:
            out += [f"Each search returns {each} parts at most here: {len(many)} searches together return no more than {FOUND}.", ""]
        for k, q in enumerate(many):
            said = " ".join(q.split())[:200] if isinstance(q, str) else ""
            out += [f"Search {k + 1}" + (f": {said}" if said else ""), *([told[k]] if k in told else _found_text(found[k])), ""]
        return ["\n".join(out[:-1])]

    async def build(self, args, spent):
        ops, draft = args.get("ops"), _text(args, "draft")
        if isinstance(ops, str):  # some clients send a list as text
            try:
                ops = json.loads(ops)
            except (ValueError, RecursionError):
                raise Stop("ops must be a list of steps.") from None
        ops = [] if ops is None else ops
        if not isinstance(ops, list):
            raise Stop("ops must be a list of steps.")
        if len(ops) > self.s.ops_per_call:
            raise Stop(f"These are {len(ops):,} steps; one call takes {self.s.ops_per_call}. Send them in several calls, with the draft id from the first.")
        undo = _whole(args, "undo", 0, 0, 1_000_000)
        if draft is None and undo:
            raise Stop("undo needs a draft to take steps back from.")
        if draft is None and not ops:
            raise Stop("Send ops to start a model, or a draft to go on with.")
        text = args.get("text")
        if text is not None and not isinstance(text, bool):
            raise Stop("text is true or false.")
        if draft is None:
            await self._store(words.NOT_STARTED, self.store.room)
            return await self._built(spent, None, ops, undo, text)
        async with self._alone(draft):
            return await self._built(spent, draft, ops, undo, text)

    async def _built(self, spent, draft, ops, undo, text):
        state, revision = await self._load(draft) if draft else (None, None)
        r = await self._work(spent, "build", state=state, ops=ops, undo=undo, hands_limits=self.hands_limits,
                             check_limits=self.check_limits)
        if r["state"] is not None:
            if len(r["state"].encode()) > self.s.draft_bytes:
                raise Stop("The draft would become too large to keep, so nothing of this call was kept. Send fewer steps, shorter names and shorter lists in them.")
            if draft:
                await self._store(words.PERHAPS_KEPT, self.store.save, draft, r["state"].encode(), revision)
            else:
                draft, _ = await self._store(words.NOT_STARTED, self.store.create, r["state"].encode())
        return [_build_text(self.s, draft, ops, r, text)]

    async def check_model(self, args, spent):
        model, draft = _one_of(args, self.s)
        start = _whole(args, "text_from", None, 1, 1_000_000)
        brought = args.get("brought")
        if brought is not None and not isinstance(brought, bool):
            raise Stop("brought is true or false.")
        if brought and draft:
            raise Stop("brought is for a model that a person brings, sent as text. A draft was built here and is checked strictly.")
        data = args.get("structured")
        if data is not None and not isinstance(data, bool):
            raise Stop("structured is true or false.")
        limits = self.data_limits if data else self.check_limits
        limits = {**limits, "seconds": MEASURING * self.s.call_seconds, "answer_seconds": ANSWERING * self.s.call_seconds} if brought else limits
        if model is not None:
            if start:
                raise Stop("text_from works only with a draft.")
            v = await self._work(spent, "check", model=model, limits=limits, **({"brought": True} if brought else {}))
            spent["data"] = _data(v) if data else None
            return ["\n".join(_brought_verdict(v) if brought else _verdict(v))]
        r = await self._work(spent, "kept", state=(await self._load(draft))[0], limits=limits)
        spent["data"] = _data(r["check"]) if data else None
        return ["\n".join(_verdict(r["check"], r["names"]) + (_portion(self.s, r["ldr"], start) if start else []))]

    async def picture(self, args, spent):
        model, draft = _one_of(args, self.s)
        view = _text(args, "view") or "iso"
        if view not in VIEWS:
            raise Stop(f"view is one of {', '.join(VIEWS)}.")
        size = _whole(args, "size", 640, 200, 1024)
        state = (await self._load(draft))[0] if draft else None
        p = await self._work(spent, "picture", model=model, state=state, view=view, size=size, limits=self.picture_limits)
        text = f"{_count(p['parts'], 'part')}, view {view}."
        if p["left_out"]:
            text += f" {_count(p['left_out'], 'line')} could not be read or named an unknown part, and were left out."
        if p["no_shape"]:
            text += f" Not drawn, because the parts library has no shape for them: {', '.join(p['no_shape'][:20])}."
        return [text, types.ImageContent(type="image", data=p["data"], mime_type=p["mime"])]


def _sentence(text):
    text = text[:1].upper() + text[1:]
    return text if text.endswith((".", "!", "?")) else text + "."
