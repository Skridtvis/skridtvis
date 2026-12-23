"""check_note.py: reads one note sent as a GitHub issue and writes a short answer. It reports and never refuses.

    python check_note.py --event EVENT.json --kit KITDIR [--out ANSWER.md]     (the workflow: EVENT is GitHub's own file)
    python check_note.py --body NOTE.md --kit KITDIR [--file MODEL.ldr|.zip]   (by hand: the text of the issue, a downloaded file)

Everything a sender writes is hostile until shown otherwise:
  - the title is never read; nothing the sender wrote is run, opened as a path, fetched as a link or written back into the answer;
  - the model is rewritten from numbers and checked part numbers before the kit sees it; comments, file names and paths are dropped;
  - size, parts and time are limited; the kit's check runs in its own process with an empty environment (no token).
An empty answer (the text is not one of the five forms) means: say nothing."""
import argparse, io, json, math, os, re, secrets, subprocess, sys, tempfile, zipfile

LIMITS = {"event_bytes": 2_000_000, "body_chars": 70_000, "file_bytes": 2_000_000, "model_bytes": 1_000_000, "lines": 20_000,
          "zip_entries": 20, "blocks": 100, "depth": 8, "parts": 600, "refs": 2_000, "seconds": 60, "memory_bytes": 4 * 1024 ** 3}
HERE = os.path.dirname(os.path.abspath(__file__))
TABLE = {k: v for k, v in json.load(open(os.path.join(HERE, "findings-table.json"))).items() if not k.startswith("_")}

# the labels of the forms (.github/ISSUE_TEMPLATE). The first label of a row is the one only that kind has.
COMMON_END = ["Your name in the credits", "The name to print", "Your own work"]
ORIGIN = ["Where it comes from", "Link to where it comes from"]
PARTS = "The parts: number, colour and place"
MODEL = ["Model as text", "Model file"]
KINDS = {
    "way to build": ["The shape, in one sentence", "A picture", PARTS, *MODEL, "Where it worked", "Where it failed", *ORIGIN, *COMMON_END],
    "small idea": ["The idea, in one sentence", "A picture", PARTS, *MODEL, "Where it worked", "Where it failed", *ORIGIN, *COMMON_END],
    "nickname": ["The nickname", "Language", "The part it names", "A picture", *ORIGIN, *COMMON_END],
    "correction": ["What does not hold", "Where you saw it", "A picture", PARTS, *MODEL, "Where it worked", "Where it failed", *ORIGIN, *COMMON_END],
    "build by hand": ["Which model you built", "A picture", "Where it worked", "Where it failed", PARTS, *MODEL, *ORIGIN, *COMMON_END],
}
NEEDED = {
    "way to build": ["The shape, in one sentence", "Where it comes from"],
    "small idea": ["The idea, in one sentence", "Where it comes from"],
    "nickname": ["The nickname", "Language", "The part it names", "Where it comes from"],
    "correction": ["What does not hold", "Where you saw it", "Where it failed", "Where it comes from"],
    "build by hand": ["Which model you built", "Where it comes from"],
}


class Unread(Exception):
    """The model cannot be read; the text of the exception is ours and may go into the answer."""


def parse(body):
    """(kind, {label: value}) from the text GitHub makes of a form, or (None, {})."""
    lines = body.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    heads = {l[4:].strip() for l in lines if l.startswith("### ")}
    kind = next((k for k, labels in KINDS.items() if labels[0] in heads), None)
    if not kind:
        return None, {}
    fields, now, fenced = {}, None, False
    for l in lines:
        if now == "Model as text" and l.startswith("```"):  # GitHub fences that box; a stray fence elsewhere hides nothing
            fenced = not fenced
        label = l[4:].strip() if l.startswith("### ") and not fenced else None
        if label in KINDS[kind]:
            now = label; fields[now] = []  # the last one wins: GitHub writes the real boxes last
        elif now:
            fields[now].append(l)
    out = {}
    for k, v in fields.items():
        v = "\n".join(v).strip()
        out[k] = "" if v == "_No response_" or v == "None" and k == "Your name in the credits" else v
    return kind, out


def unfence(value):
    m = re.fullmatch(r"(`{3,})[^\n`]*\n(.*?)\n?\1", value.strip(), re.S)
    return m[2] if m else value


# ------------------------------------------------------------------------------------------------ the sender's model
def from_file(path):
    """The model text out of a file given by hand: .ldr, .mpd, .txt, or a .zip that holds one of them. Nothing is unpacked to disk."""
    if not os.path.isfile(path) or os.path.getsize(path) > LIMITS["file_bytes"]:
        raise Unread("the file is missing or larger than %d MB" % (LIMITS["file_bytes"] // 1_000_000))
    data = open(path, "rb").read(LIMITS["file_bytes"] + 1)
    if data[:2] == b"PK":
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
            entries = z.infolist()
            if len(entries) > LIMITS["zip_entries"]:
                raise Unread("the zip holds more than %d files" % LIMITS["zip_entries"])
            if any(e.filename.startswith(("/", "\\")) or ".." in re.split(r"[/\\]", e.filename) or ":" in e.filename for e in entries):
                raise Unread("the zip holds odd file paths; please zip the model file alone")
            models = [e for e in entries if e.filename.lower().endswith((".ldr", ".mpd", ".txt")) and not e.filename.startswith("__MACOSX")]
            if len(models) != 1:
                raise Unread("the zip has to hold exactly one .ldr, .mpd or .txt file")
            with z.open(models[0]) as f:
                data = f.read(LIMITS["model_bytes"] + 1)  # the size a zip states is not trusted
        except Unread:
            raise
        except Exception:
            raise Unread("the zip could not be opened (broken, locked or of an unknown kind)")
    if len(data) > LIMITS["model_bytes"]:
        raise Unread("the model is larger than %d MB" % (LIMITS["model_bytes"] // 1_000_000))
    return data.decode("utf-8", "replace")


def clean(text):
    """(LDraw text made anew, lines left out). Only placing lines with checked numbers and part names, and sub-models under
    names of our own, reach the kit. Raises Unread for a model that is too big to check."""
    if len(text.encode("utf-8", "replace")) > LIMITS["model_bytes"]:
        raise Unread("the model is larger than %d MB" % (LIMITS["model_bytes"] // 1_000_000))
    lines = text.lstrip("\ufeff").splitlines()
    if len(lines) > LIMITS["lines"]:
        raise Unread("the model has more than %d lines" % LIMITS["lines"])
    norm = lambda s: s.strip().replace("\\", "/").lower()
    blocks, order, now, preamble, left = {}, [], None, [], 0
    for raw in lines:
        f = raw.strip().split(maxsplit=2)
        if len(f) == 3 and f[0] == "0" and f[1].upper() == "FILE":
            now = norm(f[2])
            if now in blocks:
                now = None; preamble = []  # a name declared twice: the second is left out
                left += 1
                continue
            blocks[now] = []; order.append(now)
            continue
        f = raw.strip().split(maxsplit=14)
        if not f or f[0] in ("0", "2", "3", "4", "5"):
            continue
        (blocks[now] if now is not None else preamble).append(f)
    if not order:
        blocks, order = {"": preamble}, [""]
    else:
        left += len(preamble)
    if len(order) > LIMITS["blocks"]:
        raise Unread("the model has more than %d sub-models" % LIMITS["blocks"])
    names = {k: ("main.ldr" if i == 0 else "sub%d.ldr" % i) for i, k in enumerate(order)}
    kept = {k: [] for k in order}
    for key in order:
        for f in blocks[key]:
            try:
                if f[0] != "1" or len(f) != 15 or not re.fullmatch(r"\d{1,6}|0x2[0-9A-Fa-f]{6}", f[1]):
                    raise ValueError
                n = [float(v) for v in f[2:14]]
                if not all(math.isfinite(v) for v in n) or any(abs(v) > 100_000 for v in n[:3]) or any(abs(v) > 1.01 for v in n[3:]):
                    raise ValueError
            except ValueError:
                left += 1
                continue
            target = norm(f[14])
            if target in blocks:
                kept[key].append((f[1], n, None, target))
            elif re.fullmatch(r"[a-z0-9_\-]{1,40}\.dat", target):
                kept[key].append((f[1], n, target, None))
            else:
                left += 1

    seen = {}

    def size(key, above):  # (parts, references) with every sub-model opened out
        if key in above:
            raise Unread("its sub-models refer to each other in a circle")
        if len(above) >= LIMITS["depth"]:
            raise Unread("its sub-models are nested more than %d deep" % LIMITS["depth"])
        if (key, len(above)) not in seen:
            parts = refs = 0
            for _, _, part, sub in kept[key]:
                p, r = (1, 0) if part else size(sub, above | {key})
                parts += p; refs += r + 1
                if parts > LIMITS["parts"] or refs > LIMITS["refs"]:
                    raise Unread("it has more than %d parts, more than the automatic check takes" % LIMITS["parts"])
            seen[key, len(above)] = parts, refs
        return seen[key, len(above)]

    if not size(order[0], frozenset())[0]:
        raise Unread("no line in it places a part")
    out = []
    for key in order:
        if len(order) > 1:
            out += ["0 FILE " + names[key], "0 note"]
        out += ["1 %s %s %s" % (c, " ".join("%.6f" % v for v in n), part or names[sub]) for c, n, part, sub in kept[key]]
    return "\n".join(out) + "\n", left


def limit_child():
    import resource
    resource.setrlimit(resource.RLIMIT_CPU, (LIMITS["seconds"], LIMITS["seconds"] + 5))
    resource.setrlimit(resource.RLIMIT_FSIZE, (20_000_000, 20_000_000))
    if sys.platform.startswith("linux"):
        resource.setrlimit(resource.RLIMIT_AS, (LIMITS["memory_bytes"],) * 2)


def run_check(model_text, kit):
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "note.ldr")
        open(path, "w", encoding="utf-8").write(model_text)
        env = {"PATH": "/usr/bin:/bin", "HOME": d, "KIT_CACHE": d, "PYTHONDONTWRITEBYTECODE": "1"}
        if os.environ.get("LDRAW_DIR"):
            env["LDRAW_DIR"] = os.environ["LDRAW_DIR"]  # our own setting: the parts library, for colour names
        try:
            p = subprocess.run([sys.executable, "-I", "-B", os.path.abspath(__file__), "--child", path, "--kit", os.path.abspath(kit)],
                               cwd=d, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=LIMITS["seconds"], preexec_fn=limit_child)
        except subprocess.TimeoutExpired:
            raise Unread("the check took longer than %d seconds and was stopped" % LIMITS["seconds"])
        if p.returncode:
            sys.stderr.write("check failed (%d):\n%s\n" % (p.returncode, p.stderr.decode("utf-8", "replace")[-2000:]))
            raise Unread("the check could not finish on this file; a person has to look")
        return json.loads(p.stdout.decode("utf-8").strip().split("\n")[-1])


def child(path, kit):
    sys.path.insert(0, kit)
    import checks
    rows, info = checks.run(path, only=set(TABLE) | {"K-READ"}, waivers=os.path.join(os.path.dirname(path), "none.json"))
    unknown, lost = [], 0
    for why, n in info.get("not_read", {}).items():
        lost += n
        unknown += re.findall(r"does not know: '([a-z0-9_\-]{1,40})'", why)
    print(json.dumps({"parts": info["parts"], "collisions": info["collisions"], "lost": lost, "unknown": sorted(set(unknown)),
                      "rows": [{"rule": r["rule"], "n": len(set(r["parts"])), "where": r["where"], "detail": r["detail"]} for r in rows if r["rule"] in TABLE]}))


# ------------------------------------------------------------------------------------------------ the answer
def many(n, word, more=None):
    return "%d %s" % (n, word if n == 1 else more or word + "s")


def safe(s):
    """A label of the kit ("3001 at (1.0, 2.0, 0.0)"): only the characters such a label has."""
    return re.sub(r"[^A-Za-z0-9 _.,()\-]", "", s)[:60]


def model_report(found, left):
    rows = found["rows"]
    if not found["parts"]:
        return "Not checked: no part in it is one the check knows.%s" % (
            " Parts the check does not know: %s." % ", ".join(found["unknown"][:5]) if found["unknown"] else "")
    by = {r: [x for x in rows if x["rule"] == r] for r in TABLE}
    by["K-COLLIDE"] = [x for x in by["K-COLLIDE"] if x["n"]]  # the kit lists 40 pairs and a row "n more pairs": count the pairs
    count = {r: len(hits) for r, hits in by.items()}
    count["K-COLLIDE"] = found["collisions"]
    loose = sum(x["n"] for x in by.get("K-FLOAT", []))
    no = sum(n for r, n in count.items() if TABLE[r]["counts"] == "no")
    looks = sum(count.values()) - no
    head = "seen: %s, %s, %s to look at" % (many(found["parts"], "part"), many(loose, "loose part") if loose else "no loose part",
                                            many(looks, "place") if looks else "no place")
    if no:
        head += ", %s to mend before it can go in" % many(no, "thing")
    out = [head + "."]
    for rule, hits in by.items():
        if hits:
            where = ", ".join(safe(x["where"]) for x in hits[:3]) if rule != "K-WEAK" else ", ".join(safe(x["where"].split(",")[0]) for x in hits[:3])
            out.append("- %s (%d): %s%s" % (TABLE[rule]["say"], count[rule], where, " and more" if count[rule] > 3 else ""))
    skipped = found["lost"] + left
    if skipped:
        out.append("")
        out.append("%s of the file could not be read, so what is said above is about the other parts only.%s" % (
            many(skipped, "line"), " Parts the check does not know: %s." % ", ".join(found["unknown"][:5]) if found["unknown"] else ""))
    out.append("")
    out.append("A place to look at is not a verdict: good models have them too. Places are given as studs across, studs deep and plates up. "
               "The check does not see strength, colours, or whether it looks right.")
    return "\n".join(out)


def answer(body, kit, file=None):
    if len(body) > LIMITS["body_chars"]:
        return "Thank you for your note. It is too long for the automatic check, so nothing was checked. A shorter note, or one note for each thing, helps.\n"
    kind, f = parse(body)
    if not kind:
        return ""
    missing = ["**%s**" % k for k in NEEDED[kind] if not f.get(k)]
    if kind == "build by hand" and not f.get("Where it worked") and not f.get("Where it failed"):
        missing.append("**Where it worked** or **Where it failed**")
    if f.get("Your name in the credits") not in ("With my name", "Without my name"):
        missing.append("**Your name in the credits**: with or without")
    elif f["Your name in the credits"] == "With my name" and not f.get("The name to print"):
        missing.append("**The name to print**, as you chose to be named")
    if not re.search(r"^- \[[xX]\] ", f.get("Your own work", ""), re.M):
        missing.append("the tick under **Your own work**")
    wanted = []
    if "A picture" in KINDS[kind] and not f.get("A picture"):
        wanted.append("a picture (a photo of real bricks is best)")
    if kind in ("way to build", "small idea"):
        if not f.get(PARTS) and not f.get("Model as text") and not f.get("Model file"):
            wanted.append("the parts, or a model file")
        if not f.get("Where it failed"):
            wanted.append("where it failed (the most useful line)")

    model = None
    if "Model as text" in KINDS[kind]:
        pasted = unfence(f.get("Model as text", ""))
        try:
            if file or pasted:
                text, left = clean(from_file(file) if file else pasted)
                model = model_report(run_check(text, kit), left)
            elif f.get("Model file"):
                model = ("A file is attached. The automatic check does not open attachments. To have it checked now, open the .ldr or .mpd "
                         "in a text editor and paste all of it into **Model as text**.")
        except Unread as e:
            model = "Not checked: %s." % e

    out = ["Thank you for your note (%s). This answer is automatic. The creators of Skridtvis decide what goes in." % kind]
    if model:
        out += ["", "**Your model**", "", model]
    if missing:
        out += ["", "**Still missing:** %s." % "; ".join(missing)]
    if wanted:
        out += ["", "**It would help to add:** %s." % "; ".join(wanted)]
    out += ["", "Nothing is turned down by this answer. You can edit your note at any time, and it is read again."]
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser(description="answers one note")
    for a in ("--event", "--body", "--file", "--kit", "--out", "--child"):
        ap.add_argument(a)
    ap.add_argument("--github-output", action="store_true", help="write the answer to the step's output 'answer'")
    a = ap.parse_args()
    if not a.kit or not os.path.isdir(a.kit):
        ap.error("--kit must name the folder of the kit")
    if a.child:
        return child(a.child, a.kit)
    try:
        if a.event:
            if os.path.getsize(a.event) > LIMITS["event_bytes"]:
                body = "x" * (LIMITS["body_chars"] + 1)
            else:
                body = json.load(open(a.event, encoding="utf-8"))["issue"]["body"] or ""
        else:
            body = open(a.body, encoding="utf-8", errors="replace").read(LIMITS["body_chars"] + 1)
        said = answer(body, a.kit, a.file)
    except Exception as e:  # never a traceback to the sender, and never silence about our own fault
        sys.stderr.write("check_note: %s: %s\n" % (type(e).__name__, str(e)[:500]))
        said = "Thank you for your note. The automatic check could not run on it. That is our fault or an unusual file, not a no.\n"
    if a.out:
        open(a.out, "w", encoding="utf-8").write(said)
    if a.github_output and os.environ.get("GITHUB_OUTPUT"):
        mark = "END_" + secrets.token_hex(16)
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write("answer<<%s\n%s\n%s\n" % (mark, said.rstrip("\n"), mark))
    if not a.out:
        sys.stdout.write(said)


if __name__ == "__main__":
    main()
