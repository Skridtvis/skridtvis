# SPDX-License-Identifier: Apache-2.0
"""The shipped mining and census tools (tools/*.py): each answers --help without any environment variable, names its
inputs, reads licence lines per block, credits every block author, has a clock fallback where there is no alarm
signal, imports only modules that ship, and writes its rows with their provenance field. All fixtures are made up."""
import ast
import importlib
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TOOLS = os.path.join(ROOT, "tools")
sys.path.insert(0, TOOLS)
sys.path.insert(0, ROOT)

TEN = ["omr_mine", "omr_agg", "omr_pairs", "conn_tyres_from_sets", "conn_fit_from_sets", "conn_seat_from_sets",
       "conn_gap_scan", "dup_conn_census", "conn_release_diff", "omr_credits"]

SHIPPED = {"__init__", "conn", "conn_contact", "conn_kinds", "conn_ref_reader", "conn_release", "conn_release_check",
           "conn_vectors", "conn_vectors_kinds", "ldraw", "ldr_io", "joint", "solid", "verdict", "verdict_release",
           "lattice", "mass", "mesh", "touch", "stand", "trueshape", "provenance", "mined", "conn_release_files"}
# the package's other names a tool may give: its command line, its folders, the rule text
PACKAGE_NAMES = SHIPPED | {"__main__", "conn_overrides", "schemas", "data", "conn_rules"}

CC2 = "0 !LICENSE Redistributable under CCAL version 2.0 : see CAreadme.txt"
NC = "0 !LICENSE Free for non-commercial use."


def _ldraw_ready():
    return bool(os.environ.get("SKRIDTVIS_LDRAW")) and bool(os.environ.get("SKRIDTVIS_SHADOW"))


class TestHelp(unittest.TestCase):
    def test_every_tool_answers_help_with_no_environment(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("SKRIDTVIS_", "OMR_"))}
        for t in TEN:
            t0 = time.time()
            r = subprocess.run([sys.executable, os.path.join(TOOLS, t + ".py"), "--help"], env=env,
                               capture_output=True, text=True, timeout=120)
            self.assertEqual(0, r.returncode, (t, r.stderr))
            self.assertLess(time.time() - t0, 30, t)
            self.assertIn("usage", r.stdout.lower(), t)

    def test_the_model_folder_has_one_name(self):
        for t in ("omr_mine", "omr_credits"):
            with open(os.path.join(TOOLS, t + ".py"), encoding="utf-8") as f:
                self.assertIn("SKRIDTVIS_SET_MODELS", f.read(), t)

    def test_no_tool_names_a_module_or_a_tool_that_does_not_ship(self):
        tools = set(TEN) | {"verdict_sample"}
        for t in TEN:
            with open(os.path.join(TOOLS, t + ".py"), encoding="utf-8") as f:
                text = f.read()
            for m in re.finditer(r"\bskridtvis[./]([A-Za-z_]\w*)", text):
                self.assertIn(m.group(1), PACKAGE_NAMES, (t, m.group(0)))
            for m in re.finditer(r"\btools/([A-Za-z_]\w*)\.py\b", text):
                self.assertIn(m.group(1), tools, (t, m.group(0)))

    def test_no_tool_imports_a_module_that_does_not_ship(self):
        for t in TEN:
            with open(os.path.join(TOOLS, t + ".py"), encoding="utf-8") as f:
                tree = ast.parse(f.read())
            optional = set()
            for n in ast.walk(tree):
                if isinstance(n, ast.Try) and any(isinstance(h.type, ast.Name) and h.type.id == "ImportError"
                                                  for h in n.handlers):
                    optional |= {id(x) for b in n.body for x in ast.walk(b)}
            for n in ast.walk(tree):
                if id(n) in optional:
                    continue
                if isinstance(n, ast.ImportFrom) and n.module == "skridtvis":
                    for a in n.names:
                        self.assertIn(a.name, SHIPPED, (t, a.name))
                elif isinstance(n, ast.ImportFrom) and n.module and n.module.startswith("skridtvis."):
                    self.assertIn(n.module.split(".")[1], SHIPPED, (t, n.module))
                elif isinstance(n, ast.Import):
                    for a in n.names:
                        if a.name.startswith("skridtvis."):
                            self.assertIn(a.name.split(".")[1], SHIPPED, (t, a.name))


class TestReadme(unittest.TestCase):
    """The README says what this copy holds and does: its Layout names every file and folder of the copy and
    nothing that is not there, and its account of the reference reader names every vector kind the reader runs."""

    def setUp(self):
        p = os.path.join(ROOT, "README.md")
        if not os.path.isfile(p):
            self.skipTest("no README.md at the root of this checkout")
        with open(p, encoding="utf-8") as f:
            self.readme = f.read()

    def _section(self, title):
        m = re.search(r"^## " + re.escape(title) + r"\n(.*?)(?=^## |\Z)", self.readme, re.M | re.S)
        self.assertIsNotNone(m, title)
        return m.group(1)

    def test_the_layout_names_the_copy_and_only_the_copy(self):
        import fnmatch
        named = {t.rstrip("/") for t in re.findall(r"`([^`\s]+)`", self._section("Layout"))}
        ignored = [".git", ".gitignore"]
        if os.path.isfile(os.path.join(ROOT, ".gitignore")):
            with open(os.path.join(ROOT, ".gitignore"), encoding="utf-8") as f:
                ignored += [ln.strip().rstrip("/") for ln in f if ln.strip() and not ln.startswith("#")]

        def kept(name):
            return not any(fnmatch.fnmatch(name, pat) for pat in ignored)
        pkg = "skridtvis"
        here = {n for n in os.listdir(ROOT) if kept(n)} - {pkg}
        here |= {pkg + "/" + n for n in os.listdir(os.path.join(ROOT, pkg)) if kept(n)}
        import glob
        for t in sorted(named):
            self.assertTrue(glob.glob(os.path.join(ROOT, t)), f"the Layout names {t}, which this copy lacks")
        unnamed = [h for h in here if not any(fnmatch.fnmatch(h, t) for t in named)]
        self.assertEqual([], sorted(unnamed), "in this copy but not named in the Layout")

    def test_the_reference_reader_is_described_by_what_it_runs(self):
        from skridtvis import conn_ref_reader
        about = self._section("What the checks show, and what they do not")
        sentence = [s for s in re.split(r"\n- ", about) if "reference reader" in s or "conn_ref_reader" in s]
        self.assertTrue(sentence, "the README says nothing about the reference reader")
        text = " ".join(sentence[0].split())
        self.assertNotIn("join vectors only", text)
        for kind in conn_ref_reader.COVER:
            self.assertIn(kind.rstrip("s"), text, kind)


class TestLicences(unittest.TestCase):
    def setUp(self):
        import omr_mine
        self.m = omr_mine

    def _mixed(self):
        return "\n".join([
            "0 FILE main.ldr", "0 Name: main.ldr", "0 Author: Made Up [madeup]", CC2,
            "1 16 0 0 0 1 0 0 0 1 0 0 0 1 good.ldr", "1 16 0 0 0 1 0 0 0 1 0 0 0 1 bad.ldr",
            "1 16 0 0 0 1 0 0 0 1 0 0 0 1 plain.ldr",
            "0 FILE good.ldr", "0 Name: good.ldr", "0 Author: Made Up [madeup]",
            "0 !LICENSE Licensed under CC BY 4.0 : see CAreadme.txt",
            "1 16 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat",
            "0 FILE bad.ldr", "0 Name: bad.ldr", "0 Author: Other Made Up [other]", NC,
            "1 16 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat", "1 16 0 20 0 1 0 0 0 1 0 0 0 1 3001.dat",
            "0 FILE plain.ldr", "0 Name: plain.ldr",
            "1 16 0 0 0 1 0 0 0 1 0 0 0 1 3002.dat", ""])

    def test_licence_words(self):
        ok = self.m.licence_ok
        self.assertTrue(ok("Redistributable under CCAL version 2.0 : see CAreadme.txt"))
        self.assertTrue(ok("Redistributable under CCAL version 4.0 : see CAreadme.txt"))
        self.assertTrue(ok("Licensed under CC BY 4.0 : see CAreadme.txt"))
        self.assertTrue(ok("Licenced under CC BY 4.0 : see CAreadme.txt"))
        self.assertFalse(ok("Free for non-commercial use."))
        self.assertFalse(ok("CC BY-SA 4.0, see LICENSE.md"))
        self.assertFalse(ok(""))
        self.assertFalse(ok(None))

    def test_each_block_is_judged_and_a_block_without_a_line_takes_the_header_licence(self):
        got = {b: (ok, why) for b, _l, ok, why in self.m.block_licences(self._mixed())}
        self.assertTrue(got["main.ldr"][0])
        self.assertTrue(got["good.ldr"][0])
        self.assertFalse(got["bad.ldr"][0])
        self.assertTrue(got["plain.ldr"][0])          # no line of its own: the header's CC BY
        self.assertIn("not CC BY", got["bad.ldr"][1])

    def test_a_second_licence_line_after_the_shape_keeps_the_block_out(self):
        text = "\n".join(["0 FILE part.dat", "0 Author: Made Up [mu]", CC2,
                          "1 16 0 0 0 1 0 0 0 1 0 0 0 1 stud.dat", "0 Author: Other Made Up [other]", NC,
                          "0 FILE next.dat", "0 Author: Made Up [mu]", CC2, ""])
        got = {b: (ok, lic) for b, lic, ok, _w in self.m.block_licences(text)}
        self.assertEqual((False, "Free for non-commercial use."), got["part.dat"])
        self.assertTrue(got["next.dat"][0])

    def test_a_licence_line_with_a_meta_line_glued_on_is_cut_back(self):
        text = "0 FILE a.ldr\n" + CC2 + "0 !HELP Copyright somebody\n1 16 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
        (b, lic, ok, _why), = self.m.block_licences(text)
        self.assertTrue(ok)
        self.assertEqual("Redistributable under CCAL version 2.0 : see CAreadme.txt", lic)

    def test_no_licence_line_anywhere_is_kept_out(self):
        (b, lic, ok, why), = self.m.block_licences("0 FILE a.ldr\n1 16 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n")
        self.assertFalse(ok)
        self.assertEqual("no licence line", why)

    def test_a_refused_block_loses_its_lines(self):
        text = self.m.sanitised_text(self._mixed(), {"bad.ldr"})
        self.assertIn("0 FILE bad.ldr", text)
        self.assertNotIn("Other Made Up", text)
        self.assertEqual(1, text.count("3002.dat"))
        self.assertEqual(1, text.count("3001.dat"))

    @unittest.skipUnless(_ldraw_ready(), "SKRIDTVIS_LDRAW and SKRIDTVIS_SHADOW are not set")
    def test_the_miner_uses_only_the_cc_by_block_and_reports_the_other(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "1__1-1.mpd")
            with open(path, "w") as f:
                f.write(self._mixed())
            self.m.configure(d, None, d)
            rec = self.m.mine_one(path, 120)
        self.assertEqual("ok", rec["status"], rec.get("error"))
        self.assertEqual(2, rec["parts"])             # 3001 from good.ldr and 3002 from plain.ldr; not bad.ldr's two
        refused = rec["licence_refused"]
        self.assertEqual(["bad.ldr"], [r["block"] for r in refused])
        self.assertEqual("Free for non-commercial use.", refused[0]["licence"])


class TestAlarmFallback(unittest.TestCase):
    def test_the_miner_works_where_there_is_no_alarm_signal(self):
        import omr_mine
        saved = signal.SIGALRM
        try:
            del signal.SIGALRM
            m = importlib.reload(omr_mine)
            self.assertFalse(m._HAS_ALARM)
            m._timer_start(0.05)
            m._tick()                                  # inside the allowance: nothing happens
            time.sleep(0.1)
            with self.assertRaises(m.Timeout):
                m._tick()
            m._timer_stop()
            m._tick()                                  # no deadline set: nothing happens
        finally:
            signal.SIGALRM = saved
            importlib.reload(omr_mine)
        self.assertTrue(omr_mine._HAS_ALARM)

    @unittest.skipUnless(_ldraw_ready(), "SKRIDTVIS_LDRAW and SKRIDTVIS_SHADOW are not set")
    def test_a_model_is_stopped_by_the_clock_check_without_an_alarm(self):
        import omr_mine
        saved = signal.SIGALRM
        try:
            del signal.SIGALRM
            m = importlib.reload(omr_mine)
            with tempfile.TemporaryDirectory() as d:
                path = os.path.join(d, "1__1-1.mpd")
                with open(path, "w") as f:
                    f.write("0 FILE a.ldr\n0 Name: a.ldr\n" + CC2 + "\n"
                            + "1 16 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n" * 5)
                m.configure(d, None, d)
                rec = m.mine_one(path, 0.0)
            self.assertEqual("timeout", rec["status"])
        finally:
            signal.SIGALRM = saved
            importlib.reload(omr_mine)


class TestCredits(unittest.TestCase):
    def setUp(self):
        import omr_credits
        self.c = omr_credits
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)

    def _file(self, name, text):
        p = os.path.join(self.d.name, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return p

    def test_every_block_author_is_credited_in_any_letter_case(self):
        p = self._file("1__1-1.mpd", "\n".join([
            "0 FILE a.ldr", "0 Author: First Person [one]", CC2, "1 16 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat",
            "0 FILE b.ldr", "0 author: Second Person [two]", CC2,
            "0 FILE c.ldr", "0 AUTHOR Third Person [three]", ""]))
        _name, authors, _lic = self.c.credit_entry(p)
        self.assertEqual(["First Person [one]", "Second Person [two]", "Third Person [three]"], authors)

    def test_an_author_line_after_the_shape_is_credited_too(self):
        p = self._file("1__1-1.mpd", "\n".join([
            "0 FILE a.ldr", "0 Author: First Person [one]", CC2, "1 16 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat",
            "0 Author: Late Person [late]", NC, ""]))
        _n, authors, lic = self.c.credit_entry(p)
        self.assertEqual(["First Person [one]", "Late Person [late]"], authors)
        self.assertEqual(2, len(lic))

    def test_a_lower_case_author_line_is_not_a_null(self):
        p = self._file("1__1-1.mpd", "0 FILE a.ldr\n0 author: Only Person [only]\n" + CC2 + "\n")
        _n, authors, _l = self.c.credit_entry(p)
        self.assertEqual(["Only Person [only]"], authors)

    def test_duplicates_are_dropped_and_names_decoded(self):
        p = self._file("1__1-1.mpd", "\n".join([
            "0 FILE a.ldr", "0 Author: Jos%C3%A9 Made Up [jose]", CC2,
            "0 FILE b.ldr", "0 Author: José Made Up [jose]", CC2,
            "0 FILE c.ldr", "0 Author: José Made Up [jose]", CC2, ""]))
        _n, authors, lic = self.c.credit_entry(p)
        self.assertEqual(["José Made Up [jose]"], authors)
        self.assertEqual(1, len(lic))

    def test_a_glued_licence_line_is_unglued(self):
        p = self._file("1__1-1.mpd", "0 FILE a.ldr\n0 Author: A B [ab]\n" + CC2 + "0 !HELP Copyright somebody\n")
        _n, _a, lic = self.c.credit_entry(p)
        self.assertEqual(["Redistributable under CCAL version 2.0 : see CAreadme.txt"], lic)

    def test_an_address_is_left_out_of_a_credit(self):
        self.assertEqual("A B [ab]", self.c.credit_name("A B [ab] <" + "ab" + "@" + "example.org" + ">"))

    def test_the_tool_writes_one_entry_per_file_with_no_null_author(self):
        self._file("5__5-1.mpd", "0 FILE a.ldr\n0 author: Lower Case [lc]\n" + CC2 + "\n")
        out = os.path.join(self.d.name, "out.json")
        self.assertEqual(0, self.c.main([out, "--fetched", "2026-01-01", "--models", self.d.name]))
        with open(out) as f:
            doc = json.load(f)
        self.assertEqual(1, doc["models"])
        self.assertEqual("Lower Case [lc]", doc["files"][0]["author"])


class TestPairsIndex(unittest.TestCase):
    def test_the_index_is_json_and_reads_back(self):
        import omr_pairs
        with tempfile.TemporaryDirectory() as d:
            raw = os.path.join(d, "raw")
            os.makedirs(raw)
            rec = {"file": "1__9-1.mpd", "set": "9-1", "gaps": [{"a": "3001", "b": "3002", "R": [1, 0, 0, 0, 1, 0, 0, 0, 1],
                                                                  "p": [0, -8, 0]}], "motifs": {}}
            with open(os.path.join(raw, "1__9-1.mpd.json"), "w") as f:
                json.dump(rec, f)
            omr_pairs.configure(d, None)
            omr_pairs.cmd_index([], 1)
            with open(os.path.join(d, "pairs-index.json"), "rb") as f:
                self.assertEqual(b"{", f.read(1))
            idx = omr_pairs._load()
            got = omr_pairs.gather(idx, "3001", "3002")
            self.assertEqual({"3002"}, set(got))
            (key, sets), = got["3002"].items()
            self.assertEqual("touching", key[0])
            self.assertEqual({"9-1"}, sets)


class TestProvenanceField(unittest.TestCase):
    def test_rows_the_set_tools_build_say_from_sets(self):
        import conn_tyres_from_sets as t
        r = t.row((0, 0, 0), t.I3, "M", "g", 6)
        self.assertEqual("sets", r["from"])

    @unittest.skipUnless(_ldraw_ready(), "SKRIDTVIS_LDRAW and SKRIDTVIS_SHADOW are not set")
    def test_the_gap_scan_writes_from_scan(self):
        import conn_gap_scan
        from skridtvis import conn
        with tempfile.TemporaryDirectory() as d:
            des = os.path.join(d, "des")
            ovr = os.path.join(d, "ovr")
            os.makedirs(des)
            os.makedirs(ovr)
            with open(os.path.join(des, "a.json"), "w") as f:
                json.dump({"ops": [{"part": "4740"}]}, f)
            if conn_gap_scan.scan("4740") is None or not conn_gap_scan.scan("4740")["fill"]:
                self.skipTest("this library has no gap to fill for the sample part")
            self.assertEqual(0, conn_gap_scan.main([des, "--write", "--overrides", ovr]))
            with open(os.path.join(ovr, "4740.patch.json")) as f:
                data = json.load(f)
            self.assertTrue(data["add"])
            self.assertTrue(all(r["from"] == "scan" for r in data["add"]))
            self.assertTrue(conn.OVERRIDES_DIR != ovr)


class TestMineAggEndToEnd(unittest.TestCase):
    @unittest.skipUnless(_ldraw_ready(), "SKRIDTVIS_LDRAW and SKRIDTVIS_SHADOW are not set")
    def test_miner_then_aggregator_make_tables_from_a_small_model_folder(self):
        with tempfile.TemporaryDirectory() as d:
            models = os.path.join(d, "models")
            out = os.path.join(d, "out")
            os.makedirs(models)
            with open(os.path.join(models, "1__77-1.mpd"), "w") as f:
                f.write("0 FILE m.ldr\n0 Name: m.ldr\n0 Author: Made Up [mu]\n" + CC2 + "\n"
                        "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n1 4 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n")
            env = dict(os.environ)
            for t, args in (("omr_mine", ["--models", models, "--out", out, "--jobs", "1"]),
                            ("omr_agg", ["--out", out])):
                r = subprocess.run([sys.executable, os.path.join(TOOLS, t + ".py")] + args, env=env,
                                   capture_output=True, text=True, timeout=600)
                self.assertEqual(0, r.returncode, r.stderr)
            self.assertTrue(os.path.isfile(os.path.join(out, "raw", "1__77-1.mpd.json")))
            self.assertTrue(os.path.isfile(os.path.join(out, "usage.csv")))
            with open(os.path.join(out, "summary.json")) as f:
                self.assertEqual(1, json.load(f)["models_ok"])


if __name__ == "__main__":
    unittest.main()
