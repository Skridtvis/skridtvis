"""Make the files that people upload, from the skill's folder. Python 3.11 or later, nothing to install.
  python release/pack.py OUT_DIR                  build-with-bricks-VERSION.zip (the skill) and build-with-bricks-plugin-VERSION.zip
                                                  (skill and connection together); each is read back and compared with its source
  python release/pack.py OUT_DIR --opening        the same for the opening day: asks the address in kit/hands/ADDRESS (the only use of the network), and
                                                  fails and writes nothing until it answers as our building tools, and while an open
                                                  mark such as [SHOP-ADDRESS] is left in the skill or in a page at the top. An
                                                  address of our shop must answer too, if a page names it
  python release/pack.py --check FILE.zip         look at a finished file only
  ... --words FILE                                also refuse every word in FILE, one a line (names that must not get out)
The same input gives the same file, byte for byte, with the same Python and zlib. What Python leaves in the folders when the programs run
(__pycache__, .pyc) is not taken, and the script says so. Nothing else is left out in silence: a link, another cache, a hidden
file, a path of somebody's computer, a key or a size above the limit stops the work, and every finding is named. Exit code 1: refused.
An existing file with other content is never overwritten."""
import argparse, io, json, os, re, stat, sys, urllib.error, urllib.request, zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
NAME = "build-with-bricks"
SERVER = "skridtvis"                                # the connection's name, as in connect.md and INSTALL.md
SITE = "https://github.com/Skridtvis/skridtvis"
LICENCES = "Apache-2.0 AND CC-BY-4.0 AND CC-BY-2.0 AND CC-BY-SA-4.0 AND MIT"          # programs; texts, data, models, pictures; parts of the Solutions; a few techniques; one Solution (NOTICE.md)
ABOUT = "Design, build and check LEGO models with an AI: how to go about a build, and the tools that place parts, check and draw them."
BESIDE = ("CREDITS.md", "LICENSE", "LICENSE-DATA", "NOTICE.md", "VERSION")                   # these stand beside skills/ and travel inside the skill: its licences and its sources

# The makers' limits, read on 2026-12-23; of several the smallest counts.
MOST_FILES = 200                    # Claude's "Upload a skill" refuses more: "Zip contains too many files (maximum 200)", as people reported in 2026. OpenAI allows 500
MOST_FILE = 25 * 10**6              # the same page: one file, unpacked
MOST_ZIP = 50 * 10**6               # the same page: the ZIP
MOST_SKILL = 30 * 10**6             # Anthropic, platform.claude.com/docs/en/build-with-claude/skills-guide: all files, unpacked
MOST_PLUGIN_FILES = 5_000           # Anthropic, claude.com/docs/plugins/platform-support
MOST_PLUGIN = 200 * 10**6           # the same page: unpacked, and the ZIP. OpenAI takes a plugin ZIP of 100 MB
MOST_PLUGIN_ZIP = 100 * 10**6
DEEPEST = 20                        # OpenAI, developers.openai.com/plugins/deploy/submission-errors: parts of a path
FIELDS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}     # agentskills.io/specification

CACHE = re.compile(r"(^|/)(__pycache__|\.[^/]*|node_modules|venv|Thumbs\.db|rast-[0-9a-f]{8}-[^/]*|[^/]*\.(pyc|pyo|tmp|bak|swp|log|orig))(/|$)", re.I)
LEFTOVER = re.compile(r"(^|/)__pycache__/|\.(pyc|pyo)$")            # Python writes these beside a program that runs; they are no part of the skill
INSIDE = [(re.compile(p), what) for p, what in (
    (rb"/Users/(?!Shared\b)[A-Za-z0-9._-]+", "a path of somebody's computer"),
    (rb"/home/(?!user\b|you\b)[a-z][a-z0-9._-]+/", "a path of somebody's computer"),
    (rb"[A-Z]:\\+Users\\+[A-Za-z0-9]", "a path of somebody's computer"),
    (rb"~/\.[a-z0-9-]+-local\b", "a path of a workshop"),
    (rb"/private/(tmp|var)/", "a path of somebody's computer"),
    (rb"-----BEGIN [A-Z ]*PRIVATE KEY", "a private key"),
    (rb"\b(sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,})", "a key"))]


class Refused(Exception):
    """One finding a line."""


def frontmatter(text):
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    return dict(re.findall(r"^([A-Za-z_-]+):[ \t]*(.*)$", m[1], re.M)) if m else None


def address(files):
    return files[f"{NAME}/kit/hands/ADDRESS"].decode().strip()


SERVICE = "building-and-check"                       # the name our server gives itself
TOOLS = {"about", "find_parts", "build", "check_model", "picture"}      # as connect.md names them


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None                                 # an answer from somewhere else is not ours


class _Home(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):         # a page of our shop may lead on, inside its own house only
        a, b = urlsplit(req.full_url), urlsplit(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl) if (a.scheme, a.netloc) == (b.scheme, b.netloc) else None


def _open(q, seconds, way=_Stay):
    q.add_header("User-Agent", f"{NAME}/{(ROOT / 'VERSION').read_text().strip()}")          # some doors refuse the name Python gives itself
    try:
        return urllib.request.build_opener(way).open(q, timeout=seconds)
    except urllib.error.HTTPError as e:
        with e:
            text = e.read(5_000).decode(errors="replace")
        if e.code == 403 and not text.lstrip().startswith("{"):                              # our own door says no in JSON
            raise OSError("somebody in front of the service turned this call away before it got there (HTTP 403)") from None
        raise


def ask(url, method, seconds=30):
    """The service's answer to one question of the MCP protocol that builds nothing and changes nothing."""
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": NAME, "version": "0"}} if method == "initialize" else {}}
    q = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
    with _open(q, seconds) as r:
        text = r.read(5_000_000).decode()
    if "event-stream" in r.headers.get("Content-Type", ""):
        text = next(l[5:] for l in text.splitlines() if l.startswith("data:") and '"result"' in l)
    return json.loads(text)["result"]


def closed(url, ask=ask):
    """Why the address is not our service in working order, or "" when it is."""
    try:
        who = ask(url, "initialize")["serverInfo"]["name"]
        tools = {t["name"] for t in ask(url, "tools/list")["tools"]}
    except Exception as e:                          # whatever went wrong, nobody of ours answered
        return f"it does not answer as our building tools ({type(e).__name__}: {str(e)[:120]})"
    if who != SERVICE:
        return f"somebody else answers there: {str(who)[:60]!r}"
    return "" if tools == TOOLS else f"its tools are not the five of connect.md: {', '.join(sorted(map(str, tools)))[:200] or 'none'}"


MARK = re.compile(rb"\[[A-Z]{2,}(?:-[A-Z]{2,})+\]")          # a place still to be filled, as [SHOP-ADDRESS]


def marks(files):
    """The open marks that are left, each as "[SHOP-ADDRESS] in page.md, other.md"; an empty list when none is."""
    left = {}
    for p in sorted(files):
        for m in set(MARK.findall(files[p])):
            left.setdefault(m.decode(), []).append(p.removeprefix(NAME + "/"))
    return [f"{m} in {', '.join(left[m])}" for m in sorted(left)]


def beside(root=ROOT):
    """The pages at the top that people read first. They are in neither file, but their marks must be filled for the opening too."""
    return {n: (root / n).read_bytes() for n in ("README.md", "INSTALL.md", "CONTRIBUTING.md", "SECURITY.md", "server/NOTICE", "server/README.md") if (root / n).is_file()}


SHOP = (("https://welovewhatyoubuild.com/bricks/shop", None), ("https://mcp.welovewhatyoubuild.com/mcp", "initialize"))     # our own shop: a page, and its tools


def shut(files, ask=None, look=None):
    """The addresses of our shop that a page names and that do not answer; an address nobody names is not asked."""
    out = []
    for url, method in SHOP:
        if any(url.encode() in d for d in files.values()):
            try:
                if method:
                    (ask or globals()["ask"])(url, method)
                else:
                    (look or (lambda u: _open(urllib.request.Request(u), 30, _Home).close()))(url)
            except Exception as e:                  # whatever went wrong, a person would stand before a closed door
                out.append(f"{url}: does not answer ({type(e).__name__}: {str(e)[:120]})")
    return out


def look(files, words=()):
    """What is wrong with {path in the skill's ZIP: bytes}; an empty list when nothing is."""
    bad = []
    for p, data in files.items():
        if CACHE.search(p):
            bad.append(f"{p}: a cache or a hidden file. Delete it. The kit writes its cache outside the skill when KIT_CACHE names another folder")
        if PurePosixPath(p).is_absolute() or ".." in p.split("/") or "\\" in p or p != p.strip() or not p.startswith(NAME + "/"):
            bad.append(f"{p}: does not lie inside {NAME}/")
        if len(p.split("/")) + 1 > DEEPEST:         # one more folder in the plugin
            bad.append(f"{p}: more than {DEEPEST} folders deep")
        if len(data) > MOST_FILE:
            bad.append(f"{p}: {len(data):,} bytes; one file may have {MOST_FILE:,}")
        for rule, what in INSIDE:
            if m := rule.search(data):
                bad.append(f"{p}: {what}: {m[0][:60].decode(errors='replace')}")
        low = data.lower()
        bad += [f"{p}: the word {w!r}" for w in words if w.lower().encode() in low or w.lower() in p.lower()]
    if len({p.casefold() for p in files}) != len(files):
        bad.append("two paths differ only in capitals")
    if len(files) > MOST_FILES:
        bad.append(f"{len(files)} files; a skill may have {MOST_FILES}")
    if (size := sum(map(len, files.values()))) > MOST_SKILL:
        bad.append(f"{size:,} bytes unpacked; a skill may have {MOST_SKILL:,}")
    skills = [p for p in files if p.lower().endswith("/skill.md")]
    if skills != [f"{NAME}/SKILL.md"]:
        return bad + [f"there must be one SKILL.md, in {NAME}/; found: {skills}"]
    head = frontmatter(files[skills[0]].decode())
    if head is None:
        return bad + ["SKILL.md does not begin with its fields between two lines ---"]
    if head.get("name") != NAME or not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", NAME) or len(NAME) > 64:
        bad.append(f"SKILL.md: the name must be {NAME}, like its folder")
    if not 0 < len(head.get("description", "")) <= 1024 or re.search(r"[<>]", head.get("description", "")):
        bad.append("SKILL.md: the description must have 1 to 1,024 characters and no < or >")
    if extra := set(head) - FIELDS:
        bad.append(f"SKILL.md: fields outside the standard: {', '.join(sorted(extra))}")
    for need in ("kit/hands/ADDRESS", *BESIDE):
        if f"{NAME}/{need}" not in files:
            bad.append(f"{need} is missing")
    if f"{NAME}/kit/hands/ADDRESS" in files:
        a = address(files)
        if not re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d+)?/\S*", a) or "@" in a:
            bad.append(f"kit/hands/ADDRESS must hold one address that begins with https://, no key in it; it holds {a!r}")
        else:
            host, same = urlsplit(a).hostname.encode(), re.compile(re.escape(a.encode()) + rb"(?![\w/-])")
            bad += [f"{p}: names the address too; it may stand only in kit/hands/ADDRESS and, letter for letter the same, in SKILL.md" for p, d in files.items()
                    if host in (same.sub(b"", d) if p == f"{NAME}/SKILL.md" else d) and not p.endswith("kit/hands/ADDRESS")]
    return bad


def read(root=ROOT, words=(), left=None):
    """The skill's files as they go into the ZIP. Raises Refused. The paths of what Python left behind go into the list `left`."""
    skill, bad, files = root / "skills" / NAME, [], {}
    if skill.is_symlink() or not skill.is_dir():
        raise Refused(f"{skill} is not a folder")
    todo = [skill]
    while todo:
        for e in sorted(os.scandir(todo.pop()), key=lambda e: e.name):
            at = f"{NAME}/{Path(e.path).relative_to(skill).as_posix()}"
            mode = e.stat(follow_symlinks=False).st_mode
            if stat.S_ISLNK(mode):
                bad.append(f"{at}: a link")
            elif stat.S_ISDIR(mode):
                todo.append(Path(e.path))
            elif stat.S_ISREG(mode) and LEFTOVER.search(at):
                (left if left is not None else []).append(at)
            elif stat.S_ISREG(mode):
                files[at] = Path(e.path).read_bytes()
            else:
                bad.append(f"{at}: neither a file nor a folder")
    for n in BESIDE:
        if f"{NAME}/{n}" in files or (root / n).is_symlink() or not (root / n).is_file():
            bad.append(f"{n} must stand beside skills/, as a file, and not in the skill")
        else:
            files[f"{NAME}/{n}"] = (root / n).read_bytes()
    bad += look(files, words)
    if bad:
        raise Refused("\n".join(bad))
    return files


def plugin(files):
    """The skill and the connection as one plugin, for the apps of both makers."""
    url, version = address(files), files[f"{NAME}/VERSION"].decode().strip()
    base = {"name": NAME, "version": version, "description": ABOUT, "author": {"name": "Skridtvis", "url": SITE}, "repository": SITE, "license": LICENCES}
    readme = f"""# Build with bricks

{ABOUT}

It holds two things: the skill `{NAME}`, a folder of pages and a kit, and the connection `{SERVER}` to our building tools on the internet
(about, find_parts, build, check_model, picture). In a chat app the connection has to be switched on once, under Connectors on the plugin's
page. There is no sign-in. If nothing answers, the service
is not open or is down; the pages and the kit work without it. If you have added the address by hand already, one of the two is enough.

Then say what you want to build, in your own words. The first test: "Use the Skridtvis tools. Build one brick 2 x 4 and show me a picture of it."

What is sent: the search words, the steps and the model that your AI builds go to the building tools. A draft can be opened there for 24 hours
after its last change, and is deleted after that, at the latest some days later. Photographs and your talk with the AI are not sent there. All
of it, with who works for us: `skills/{NAME}/connect.md`, "What is sent, and what is kept". The tools do not test strength or balance.

Licences: Apache 2.0 for the programs (`LICENSE`), CC BY 4.0 for our texts, data and pictures (`LICENSE-DATA`), CC BY-SA 4.0 for a few building
techniques, marked in `skills/{NAME}/kit/techniques/SOURCES.md`. The parts of each Solution stay under the licence of the model they were cut from:
`skills/{NAME}/kit/solutions/SOURCES.md`. Where things come from: `skills/{NAME}/NOTICE.md` and
`CREDITS.md` beside it. LEGO is a trademark of the LEGO Group, which does not sponsor, authorize or endorse this plugin.
"""
    def js(x):
        return (json.dumps(x, indent=2, ensure_ascii=False) + "\n").encode()
    extra = {
        "README.md": readme.encode(),
        **{n: files[f"{NAME}/{n}"] for n in ("LICENSE", "LICENSE-DATA")},
        # Claude: chat, Cowork and Claude Code (claude.com/docs/plugins/build)
        ".claude-plugin/plugin.json": js({**base, "displayName": "Build with bricks"}),
        ".mcp.json": js({"mcpServers": {SERVER: {"type": "http", "url": url}}}),
        # ChatGPT and Codex (developers.openai.com/plugins/build/plugins). For the public directory OpenAI also wants "extensions":
        # {"com.openai": {"auth": {"type": "none"}}} at the server; with it Codex 0.177.3 left the connection out without a word, so it is not here
        "plugin.json": js({"$schema": "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json", **base}),
        "mcp.json": js({"$schema": "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json", "mcpServers": {
            SERVER: {"type": "streamable-http", "url": url}}}),
    }
    return {**{f"{NAME}/{p}": d for p, d in extra.items()}, **{f"{NAME}/skills/{p}": d for p, d in files.items()}}


def zipped(files):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in sorted(files):
            i = zipfile.ZipInfo(p, (1980, 1, 1, 0, 0, 0))
            i.create_system, i.external_attr, i.compress_type = 3, (stat.S_IFREG | 0o644) << 16, zipfile.ZIP_DEFLATED
            z.writestr(i, files[p])
    return b.getvalue()


def unzipped(data):
    """{path: bytes} of a finished file. Raises Refused for anything but plain files, each there once."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        names = [i.filename for i in z.infolist() if not i.is_dir()]
        odd = [i.filename for i in z.infolist() if (m := i.external_attr >> 16) and not (stat.S_ISREG(m) or stat.S_ISDIR(m) or not stat.S_IFMT(m))]
        if odd or len(set(names)) != len(names):
            raise Refused(f"links, or the same path twice: {odd or 'twice'}")
        if sum(i.file_size for i in z.infolist()) > MOST_PLUGIN:
            raise Refused(f"unpacks to more than {MOST_PLUGIN:,} bytes")
        return {n: z.read(n) for n in names}
    except (zipfile.BadZipFile, OSError, EOFError) as e:
        raise Refused(f"not a sound ZIP file: {e}") from None


def check(data, words=()):
    """What a finished file is, "skill" or "plugin", and the skill's files. Raises Refused."""
    files = unzipped(data)
    is_plugin = f"{NAME}/.claude-plugin/plugin.json" in files
    if len(data) > (MOST_PLUGIN_ZIP if is_plugin else MOST_ZIP):
        raise Refused(f"the file has {len(data):,} bytes; that is above the limit")
    if not is_plugin:
        if bad := look(files, words):
            raise Refused("\n".join(bad))
        return "skill", files
    if len(files) > MOST_PLUGIN_FILES:
        raise Refused(f"{len(files)} files; a plugin may have {MOST_PLUGIN_FILES}")
    lead = f"{NAME}/skills/"
    skill = {p[len(lead):]: d for p, d in files.items() if p.startswith(lead)}
    if bad := look(skill, words):
        raise Refused("\n".join(bad))
    if files != plugin(skill):
        raise Refused("the plugin's own files are not those this script writes for this skill (version, address, or a file too many)")
    return "plugin", skill


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", nargs="?"); ap.add_argument("--check"); ap.add_argument("--opening", action="store_true"); ap.add_argument("--words")
    a = ap.parse_args()
    if bool(a.out) == bool(a.check):
        ap.error("name a folder for the files, or --check FILE.zip")
    try:
        words = [w.strip() for w in Path(a.words).read_text().splitlines() if w.strip()] if a.words else ()
        if a.check:
            data = Path(a.check).read_bytes()
            kind, files = check(data, words)
            todo = []
        else:
            files = read(ROOT, words, over := [])
            if over:
                print(f"not taken: {len(over)} files that Python left beside the programs, such as {over[0]}")
            version = files[f"{NAME}/VERSION"].decode().strip()
            if not re.fullmatch(r"[0-9A-Za-z.-]+", version):
                raise Refused(f"VERSION is no version: {version!r}")
            todo = [(f"{NAME}-{version}.zip", files), (f"{NAME}-plugin-{version}.zip", plugin(files))]
        left = marks(files if a.check else {**files, **beside()})
        if a.opening:
            no = [f"open marks are left: {m}" for m in left]
            if why := closed(address(files)):
                no.append(f"{address(files)}: {why}")
            no += shut({**files, **beside()})
            if no:
                raise Refused("\n".join(f"not for the opening: {n}" for n in no))
        for name, content in todo:
            data = zipped(content)
            check(data, words)
            if unzipped(data) != content:
                raise Refused(f"{name}: does not unpack to what went in")
            to = Path(a.out) / name
            if to.exists() and to.read_bytes() != data:
                raise Refused(f"{to} is there with other content. Take a new version or another folder")
            to.parent.mkdir(parents=True, exist_ok=True)
            to.write_bytes(data)
            print(f"{to}: {len(content)} files, {sum(map(len, content.values())):,} bytes, packed {len(data):,}")
        if a.check:
            print(f"{a.check}: a {kind}, sound. The skill has {len(files)} files")
        if not a.opening:
            print(f"NOT CHECKED FOR THE OPENING: nobody asked whether {address(files)} answers (--opening does)")
            if left:
                print("OPEN MARKS, --opening refuses while one is left: " + "; ".join(left))
    except (Refused, OSError) as e:
        sys.exit("REFUSED\n" + str(e))


if __name__ == "__main__":
    main()
