"""python release/test_pack.py: the upload files, and the paths and commands that the pages name. Needs nothing but Python 3.11, and no network."""
import contextlib, io, os, re, shutil, subprocess, sys, tempfile, unittest, zipfile
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pack
from pack import NAME, ROOT, Refused

SKILL = ROOT / "skills" / NAME
GOOD = pack.read()
PAGES = [*(ROOT / n for n in ("README.md", "INSTALL.md", "CONTRIBUTING.md", "SECURITY.md")), *sorted(p for p in SKILL.rglob("*.md"))]


def fill(files):
    """The same files with something in place of every open mark."""
    return {p: pack.MARK.sub(b"https://filled.example.org", d) for p, d in files.items()}


class Files(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.tmp)

    def small(self):
        """A root with a skill of four files."""
        s = self.tmp / "skills" / NAME; (s / "kit/hands").mkdir(parents=True)
        (s / "SKILL.md").write_text(f"---\nname: {NAME}\ndescription: Use when.\n---\n# x\n")
        (s / "kit/hands/ADDRESS").write_text("https://tools.example.org/mcp\n")
        for n in pack.BESIDE:
            (self.tmp / n).write_text("1.0\n")
        return s

    def refused(self, *words):
        with self.assertRaises(Refused) as e:
            pack.read(self.tmp)
        for w in words:
            self.assertIn(w, str(e.exception))

    def test_same_input_same_file(self):
        self.assertEqual(pack.zipped(GOOD), pack.zipped(dict(reversed(list(pack.read().items())))))

    def test_skill_unpacks_to_its_source(self):
        kind, files = pack.check(pack.zipped(GOOD))
        self.assertEqual((kind, files), ("skill", GOOD))
        on_disk = {f"{NAME}/{p.relative_to(SKILL).as_posix()}" for p in SKILL.rglob("*") if p.is_file()}
        on_disk = {p for p in on_disk if not pack.LEFTOVER.search(p)}
        self.assertEqual(set(files) - on_disk, {f"{NAME}/{n}" for n in pack.BESIDE})
        self.assertEqual(on_disk - set(files), set())

    def test_plugin_brings_skill_and_connection(self):
        import json
        whole = pack.plugin(GOOD)
        self.assertEqual(pack.check(pack.zipped(whole)), ("plugin", GOOD))
        a = pack.address(GOOD)
        for f in (".mcp.json", "mcp.json"):
            self.assertEqual(json.loads(whole[f"{NAME}/{f}"])["mcpServers"][pack.SERVER]["url"], a)
        self.assertGreaterEqual(len(whole[f"{NAME}/README.md"].split()), 40)
        for f in ("LICENSE", "LICENSE-DATA"):
            self.assertEqual(whole[f"{NAME}/{f}"], (ROOT / f).read_bytes())
        for f in (".claude-plugin/plugin.json", "plugin.json"):
            self.assertEqual(json.loads(whole[f"{NAME}/{f}"])["license"], "Apache-2.0 AND CC-BY-4.0 AND CC-BY-2.0 AND CC-BY-SA-4.0 AND MIT")

    def test_small_one_is_fine(self):
        self.small(); self.assertEqual(len(pack.read(self.tmp)), 2 + len(pack.BESIDE))

    def test_links(self):
        s = self.small(); (s / "a.md").symlink_to(s / "SKILL.md"); (s / "d").symlink_to(self.tmp); self.refused("a.md: a link", "d: a link")

    def test_caches_and_hidden_files(self):
        s = self.small(); (s / "kit/__pycache__").mkdir()
        for f in ("kit/__pycache__/x.pyc", "kit/__pycache__/.hidden", ".DS_Store", "kit/rast-585cb886-darwin-arm64"):
            (s / f).write_text("x")
        self.refused(".DS_Store: a cache", "rast-585cb886-darwin-arm64: a cache")
        self.assertTrue(pack.look({**GOOD, f"{NAME}/kit/__pycache__/x.pyc": b""}))              # in a finished file it is still a fault

    def test_what_python_leaves_behind_changes_nothing(self):
        s = self.small(); (s / "kit/a.py").write_text("x = 1\n"); clean = pack.zipped(pack.read(self.tmp))
        for f in ("kit/__pycache__/a.cpython-314.pyc", "__pycache__/b.cpython-311.pyc", "kit/old.pyc"):
            (s / f).parent.mkdir(exist_ok=True); (s / f).write_bytes(b"/Users/" + b"somebody/x")
        self.assertEqual(pack.zipped(pack.read(self.tmp, left=(over := []))), clean); self.assertEqual(len(over), 3)
        (s / "kit/.env").write_text("x"); self.refused(".env: a cache or a hidden file")

    def test_inside_paths_and_keys(self):
        s = self.small(); (s / "a.md").write_text("see /Users/" + "somebody/x"); (s / "b.py").write_text("k='sk-" + "a1" * 12 + "'")
        self.refused("a.md: a path of somebody", "b.py: a key")

    def test_words(self):
        self.small()
        with self.assertRaises(Refused):
            pack.read(self.tmp, ["USE WHEN"])

    def test_outside_paths_in_a_finished_file(self):
        for p in (f"{NAME}/../x", "x.md", f"/{NAME}/x"):
            self.assertTrue(pack.look({**GOOD, p: b""}), p)
            with self.assertRaises(Refused):
                pack.check(pack.zipped({**GOOD, p: b""}))

    def test_limits(self):
        self.assertTrue(any("a skill may have 200" in b for b in pack.look({**GOOD, **{f"{NAME}/f{i}": b"" for i in range(500)}})))
        self.assertTrue(any("one file may have" in b for b in pack.look({**GOOD, f"{NAME}/big": bytes(pack.MOST_FILE + 1)})))
        self.assertTrue(any("unpacked" in b for b in pack.look({**GOOD, **{f"{NAME}/f{i}": bytes(12 * 10**6) for i in range(3)}})))

    def test_fields(self):
        for old, new in ((b"name: build", b"name: Build"), (b"\nname:", b"\nwhen_to_use: x\nname:"), (b"description: Use", b"description: <b>Use"), (b"---\n", b"\n---\n")):
            f = GOOD[f"{NAME}/SKILL.md"]; self.assertIn(old, f)
            self.assertTrue(pack.look({**GOOD, f"{NAME}/SKILL.md": f.replace(old, new, 1)}), new)
        self.assertTrue(pack.look({**GOOD, f"{NAME}/kit/skill.md": b"x"}))

    def test_address(self):
        s = self.small()
        for a in ("http://x.org/mcp", "https://key@x.org/mcp", "", "https://x.org/mcp\nhttps://y.org/mcp"):
            (s / "kit/hands/ADDRESS").write_text(a); self.refused("ADDRESS must hold one address")
        (s / "kit/hands/ADDRESS").write_text("https://tools.example.org/mcp"); (s / "a.md").write_text("at tools.example.org"); self.refused("names the address too")

    def test_changed_plugin_is_refused(self):
        whole = pack.plugin(GOOD); whole[f"{NAME}/.mcp.json"] = b"{}"
        with self.assertRaises(Refused):
            pack.check(pack.zipped(whole))

    def test_broken_file(self):
        for d in (b"", b"no zip", pack.zipped(GOOD)[:-500]):
            with self.assertRaises(Refused):
                pack.check(d)

    def opening(self, answer, *more, filled=True, closed_shop=()):
        """pack.py OUT --opening, with `answer` in place of the network and the open marks filled in: (what it refused or None, files written)."""
        out, asked = self.tmp / "out", []
        def ask(url, method):
            asked.append((url, method))
            a = answer(method) if callable(answer) else answer
            if isinstance(a, Exception): raise a
            return a
        front = pack.beside
        if filled:
            pack.beside = lambda: fill(front())
        old, sys.argv = (pack.ask, pack.closed.__defaults__, sys.argv), ["pack.py", str(out), "--opening", *more]
        pack.closed.__defaults__ = (ask,); read = pack.read
        shut, pack.shut = pack.shut, lambda files: list(closed_shop)                # no network here
        pack.read = lambda root, words=(), left=None: fill(read(root, words, left)) if filled else read(root, words, left)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                pack.main()
            no = None
        except SystemExit as e:
            no = str(e)
        finally:
            pack.closed.__defaults__, sys.argv, pack.read = old[1], old[2], read; pack.beside = front; pack.shut = shut
        self.assertTrue(asked and all(u == pack.address(GOOD) for u, _ in asked))
        self.assertLessEqual({m for _, m in asked}, {"initialize", "tools/list"})
        return no, sorted(out.iterdir()) if out.exists() else []

    ours = staticmethod(lambda m: {"serverInfo": {"name": pack.SERVICE}} if m == "initialize" else {"tools": [{"name": n} for n in pack.TOOLS]})

    def test_opening_waits_for_our_service(self):
        """No network here: the answers are made up. Anything but our own service refuses, and nothing is written."""
        import urllib.error
        few = lambda m: self.ours(m) if m == "initialize" else {"tools": [{"name": "about"}]}
        for answer, why in ((urllib.error.URLError("no such host"), "does not answer"), (TimeoutError(), "does not answer"), ({}, "does not answer"), (ValueError("<html>"), "does not answer"),
                            ({"serverInfo": {"name": "parked"}, "tools": []}, "somebody else"), (few, "not the five")):
            no, written = self.opening(answer)
            self.assertIn("not for the opening", no or ""); self.assertIn(why, no); self.assertEqual(written, [])
        no, written = self.opening(self.ours)
        self.assertIsNone(no); self.assertEqual(len(written), 2)

    def test_opening_waits_for_a_shop_that_is_named_and_for_no_other(self):
        no, written = self.opening(self.ours, closed_shop=["https://shop.example.org: does not answer"])
        self.assertIn("not for the opening: https://shop.example.org", no); self.assertEqual(written, [])
        asked = []
        def shut_door(url, *a): asked.append(url); raise OSError("403")
        self.assertEqual(pack.shut({"a.md": b"Our shop opens soon."}, shut_door, shut_door), []); self.assertEqual(asked, [])
        was, pack.SHOP = pack.SHOP, (("https://shop.example.org/", None), ("https://tools.example.org/mcp", "initialize")); self.addCleanup(setattr, pack, "SHOP", was)
        page = " ".join(u for u, _ in pack.SHOP).encode()
        self.assertEqual(len(pack.shut({"a.md": page}, shut_door, shut_door)), 2); self.assertEqual(asked, [u for u, _ in pack.SHOP])
        self.assertEqual(pack.shut({"a.md": page}, lambda *a: {}, lambda *a: None), [])

    def test_the_shop_is_named_in_one_way(self):
        """Either every page speaks of the open shop with its addresses, or every page says that it opens soon, and this script knows none of it."""
        text = {p: p.read_text() for p in PAGES}
        named = [u for u, _ in pack.SHOP if any(u in t for t in text.values())]; soon = [p.name for p, t in text.items() if "opens soon" in t]
        self.assertIn((len(pack.SHOP), len(named), sorted(soon)), ((2, 2, []), (0, 0, ["README.md", "SKILL.md", "parts.md"])))

    def test_opening_waits_for_the_open_marks(self):
        """While a mark is left --opening refuses, whoever answers, and writes nothing; a plain packing is made and names each mark."""
        s = self.small(); self.assertEqual(pack.marks(pack.read(self.tmp)), [])
        (s / "a.md").write_text("at [SHOP-ADDRESS], a [link](b.md), [X], [A-Z] and [care]"); (s / "b.md").write_text("[SHOP-ADDRESS] [OTHER-ONE-MORE]")
        self.assertEqual(pack.marks(pack.read(self.tmp)), ["[OTHER-ONE-MORE] in b.md", "[SHOP-ADDRESS] in a.md, b.md"])
        real = pack.read
        for text, refused in (("at [SHOP-ADDRESS]", True), ("at https://shop.example.org", False)):
            pack.read = lambda root, words=(), left=None: {**fill(GOOD), f"{NAME}/a.md": text.encode()}
            page = pack.beside; pack.beside = lambda: fill(page())
            try:
                no, written = self.opening(self.ours, filled=False)
            finally:
                pack.read, pack.beside = real, page
            if refused:
                self.assertIn("not for the opening: open marks are left: [SHOP-ADDRESS] in a.md", no); self.assertEqual(written, [])
            else:
                self.assertIsNone(no); self.assertEqual(len(written), 2)
        if left := pack.marks({**GOOD, **pack.beside()}):                # the package as it stands
            shutil.rmtree(self.tmp / "out"); no, written = self.opening(self.ours, filled=False)
            for m in left:
                self.assertIn(m, no)
            self.assertEqual(written, [])
            r = subprocess.run([sys.executable, str(ROOT / "release/pack.py"), str(self.tmp / "plain")], capture_output=True, text=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("OPEN MARKS", r.stdout)
            for m in left:
                self.assertIn(m, r.stdout)

    def test_opening_waits_for_a_mark_in_the_install_page(self):
        """INSTALL.md is in neither file; a mark in it alone refuses all the same."""
        page = pack.beside
        for text, refused in ((b"at [RELEASE-FILES]", True), (b"at https://files.example.org", False)):
            pack.beside = lambda: {"INSTALL.md": text}
            real = pack.read; pack.read = lambda root, words=(), left=None: fill(GOOD)
            try:
                no, written = self.opening(self.ours, filled=False)
            finally:
                pack.read, pack.beside = real, page
            if refused:
                self.assertIn("not for the opening: open marks are left: [RELEASE-FILES] in INSTALL.md", no); self.assertEqual(written, [])
            else:
                self.assertIsNone(no); self.assertEqual(len(written), 2)

    def test_the_address_on_the_main_page(self):
        """SKILL.md may name the address, letter for letter; no other page, and no other address of that host."""
        s = self.small(); p = s / "SKILL.md"; t = p.read_text(); a = "https://tools.example.org/mcp"
        p.write_text(t + f"One address, {a}, free."); self.assertEqual(len(pack.read(self.tmp)), 2 + len(pack.BESIDE))
        for other in ("https://tools.example.org/other", a + "2", a + "/x", "http://tools.example.org/mcp"):
            p.write_text(t + other); self.refused("SKILL.md: names the address too")
        self.assertIn(pack.address(GOOD), GOOD[f"{NAME}/SKILL.md"].decode())

    def test_an_answer_over_the_wire(self):
        """The same questions against a stand-in on this computer: ours, a redirect, a page."""
        import http.server, json, threading
        class Stand(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                q = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                code, body = {"/mcp": (200, json.dumps({"jsonrpc": "2.0", "id": 1, "result": Files.ours(q["method"])})), "/page": (200, "<html>")}.get(self.path, (302, ""))
                self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Location", "/mcp"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body.encode())
            def log_message(self, *a): pass
        s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stand); threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close); self.addCleanup(s.shutdown); at = "http://127.0.0.1:%d" % s.server_address[1]
        self.assertEqual(pack.closed(at + "/mcp"), "")
        self.assertIn("does not answer", pack.closed(at + "/page")); self.assertIn("does not answer", pack.closed(at + "/moved"))

    def test_the_shop_may_lead_on_inside_its_own_house_only(self):
        """The shop's page may answer with a redirect, but only to the same scheme, host and port, at every step; its tools may not at all."""
        import http.server, json, threading, urllib.request
        seen = []
        class House(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                port = self.server.server_address[1]; seen.append((self.headers["Host"].split(":")[0], self.path))
                to = {"/shop": "/service", "/whole": f"http://127.0.0.1:{port}/service", "/twice": "/shop", "/away": f"http://localhost:{port}/service", "/chain": "/away"}.get(self.path)
                self.send_response(302 if to else 200 if self.path == "/service" else 404)
                if to: self.send_header("Location", to)
                self.send_header("Content-Length", "0"); self.end_headers()
            def do_POST(self):
                q = json.loads(self.rfile.read(int(self.headers["Content-Length"]))); seen.append((self.headers["Host"].split(":")[0], self.path))
                body = json.dumps({"jsonrpc": "2.0", "id": 1, "result": Files.ours(q["method"])}).encode() if self.path == "/mcp" else b""
                self.send_response(200 if body else 307 if self.path == "/tools307" else 302); self.send_header("Location", "/mcp"); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
            def log_message(self, *a): pass
        s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), House); threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close); self.addCleanup(s.shutdown); at = "http://127.0.0.1:%d" % s.server_address[1]
        self.addCleanup(setattr, pack, "SHOP", pack.SHOP)
        def shut(path, method=None):
            seen.clear(); pack.SHOP = ((at + path, method),); return pack.shut({"a.md": (at + path).encode()})
        for path, way in (("/service", ["/service"]), ("/shop", ["/shop", "/service"]), ("/whole", ["/whole", "/service"]), ("/twice", ["/twice", "/shop", "/service"])):
            self.assertEqual(shut(path), [], path); self.assertEqual(seen, [("127.0.0.1", p) for p in way])
        for path, way in (("/away", ["/away"]), ("/chain", ["/chain", "/away"])):               # the other host is never asked
            no = shut(path); self.assertEqual(len(no), 1, path); self.assertIn("HTTP Error 302", no[0]); self.assertEqual(seen, [("127.0.0.1", p) for p in way])
        self.assertEqual(len(shut("/gone")), 1)
        self.assertEqual(shut("/mcp", "initialize"), [])
        for path in ("/tools302", "/tools307"):                                                 # the tools lead on to a door that would answer
            no = shut(path, "initialize"); self.assertEqual(len(no), 1, path); self.assertIn("HTTP Error 30", no[0]); self.assertEqual(seen, [("127.0.0.1", path)])
        q = urllib.request.Request("https://shop.example.org/a"); lead = lambda to: pack._Home().redirect_request(q, None, 302, "Found", {}, to)
        self.assertEqual(lead("https://shop.example.org/b").full_url, "https://shop.example.org/b")
        for to in ("http://shop.example.org/b", "https://other.example.org/b", "https://shop.example.org:8443/b", "https://shop.example.org.example.net/b"):
            self.assertIsNone(lead(to), to)

    def test_it_says_its_name_and_a_guard_in_front_is_told_apart(self):
        """A stand-in that refuses the name Python gives itself, as Cloudflare does: 403 in plain text."""
        import http.server, json, threading, urllib.error, urllib.request
        names = []
        class Front(http.server.BaseHTTPRequestHandler):
            refuse = "Python-urllib"
            def do_POST(self):
                q = json.loads(self.rfile.read(int(self.headers["Content-Length"]))); names.append(self.headers["User-Agent"]); no = names[-1].startswith(Front.refuse)
                body = "error code: 1010" if no else json.dumps({"jsonrpc": "2.0", "id": 1, "result": Files.ours(q["method"])})
                self.send_response(403 if no else 200); self.send_header("Content-Type", "text/plain" if no else "application/json"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body.encode())
            def log_message(self, *a): pass
        s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Front); threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close); self.addCleanup(s.shutdown); at = "http://127.0.0.1:%d/mcp" % s.server_address[1]
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(urllib.request.Request(at, b'{"method": "initialize"}'))
        e.exception.close()
        self.assertEqual(pack.closed(at), ""); self.assertEqual(set(names[1:]), {f"{NAME}/{(ROOT / 'VERSION').read_text().strip()}"})
        Front.refuse = NAME; self.assertIn("turned this call away before it got there", pack.closed(at))

    def test_plain_packing_says_that_nobody_asked(self):
        self.assertIn("NOT CHECKED FOR THE OPENING", subprocess.run([sys.executable, str(ROOT / "release/pack.py"), str(self.tmp / "o")], capture_output=True, text=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}).stdout)

    def test_existing_file_is_kept(self):
        out = self.tmp / "o"; out.mkdir(); f = out / f"{NAME}-{(ROOT / 'VERSION').read_text().strip()}.zip"; f.write_text("x")
        r = subprocess.run([sys.executable, str(ROOT / "release/pack.py"), str(out)], capture_output=True, text=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(r.returncode, 1); self.assertIn("other content", r.stderr); self.assertEqual(f.read_text(), "x")


class Pages(unittest.TestCase):
    def test_every_path_named_is_there(self):
        """`x/y.md`, `x.py`, `dir/` in backticks and the scripts in commands, seen from the page, the skill, the kit or the root."""
        missing, seen = [], 0
        for page in PAGES:
            text = page.read_text()
            named = set(re.findall(r"`((?:\.\./)*[A-Za-z0-9_][A-Za-z0-9_./-]*(?:\.(?:md|py|json|csv|c|txt)|/))(?: [^`\n]*)?`", text))
            named |= set(re.findall(r"python3? ((?:SKILL/)?(?:kit|release)/[A-Za-z0-9_./-]+\.py)", text)) | set(re.findall(r"`((?:skills/|kit/)[A-Za-z0-9_./-]*ADDRESS)`", text))
            for n in named:
                n = n.removeprefix("SKILL/")
                seen += 1
                if not any((base / n).exists() for base in (page.parent, SKILL, SKILL / "kit", ROOT, SKILL / "kit/modes", SKILL / "kit/tools", SKILL / "kit/hands", SKILL / "library")):
                    missing.append(f"{page.relative_to(ROOT)}: {n}")
        self.assertGreater(seen, 100)
        self.assertEqual([m for m in missing if m not in NOT_FILES], [])

    def test_every_link_inside_leads_somewhere(self):
        for page in (ROOT / n for n in ("README.md", "INSTALL.md", "CONTRIBUTING.md", "SECURITY.md")):
            for to in re.findall(r"\]\(([^)\s]+)\)", page.read_text()):
                self.assertTrue("://" in to or (page.parent / to).exists(), f"{page.name}: {to}")

    def test_connect_commands_are_the_same_on_both_pages(self):
        a, b = (ROOT / "INSTALL.md").read_text(), (SKILL / "connect.md").read_text()
        for c in (f"claude mcp add --transport http --scope user {pack.SERVER} ADDRESS", f"codex mcp add {pack.SERVER} --url ADDRESS"):
            self.assertIn(c, a); self.assertIn(c, b)

    def test_the_install_page_names_both_files(self):
        t = (ROOT / "INSTALL.md").read_text()
        for n in (f"`{NAME}-VERSION.zip`", f"`{NAME}-plugin-VERSION.zip`", '"Download ZIP"'):
            self.assertIn(n, t)

    def test_modes(self):
        for page in PAGES:
            self.assertNotIn("sourcable", page.read_text().replace("`sourcable` is still taken as input", ""), page)
        t = (SKILL / "choose.md").read_text()
        for w in ('"Use free mode."', '"Use sourceable mode."', "--mode free", "--mode sourceable", "--hard", "Supply was not checked"):
            self.assertIn(w, t)

    def test_no_page_says_that_the_service_is_open(self):
        for page in PAGES:
            text = page.read_text(); self.assertNotIn(".invalid", text, page); self.assertNotIn("now open", text, page); self.assertNotIn("is open now", text, page)
        for page in (ROOT / "INSTALL.md", SKILL / "connect.md"):
            self.assertIn("the service is not open", page.read_text())

    def test_the_real_thing_is_said_alike(self):
        """SKILL.md and the head line of the cards."""
        sys.path.insert(0, str(SKILL / "kit/abstraction")); import acard
        both = "(a lifelike display model, a client's own thing, a named original copied true), proportions, feature size and colours stay true"
        for t in (acard.TRUE, (SKILL / "SKILL.md").read_text()):
            self.assertIn(both, t); self.assertIn("simplify only what is too small to build", t)

    def test_no_long_dash(self):
        self.assertEqual([str(p) for p in PAGES if chr(0x2014) in p.read_text()], [])


# Names in backticks that are no file of the package, each looked at: the builder's own first script, files of the large build told as an example, and the server's settings, which lie in the server's own folder.
NOT_FILES = {"skills/build-with-bricks/" + n for n in ("kit/START.md: first.py", "library/large-builds.md: bodies_v6.py", "library/large-builds.md: bodies_v7.py",
             "library/large-builds.md: GRID.json", "library/large-builds.md: state/CHANGES.txt", "library/techniques-creatures-figures-cloth.md: bodies_v6.py",
             "connect.md: server/settings.py")}

if __name__ == "__main__":
    unittest.main()
