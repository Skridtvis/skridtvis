# SPDX-License-Identifier: Apache-2.0
"""The package's command line (`python3 -m skridtvis`)."""
import io
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stdout, redirect_stderr

from skridtvis import __main__ as cli

HERE = os.path.dirname(os.path.abspath(__file__))

# a test that reads parts needs both libraries; without them it is skipped, saying which to set
NEEDS_LIBRARIES = unittest.skipUnless(os.environ.get("SKRIDTVIS_LDRAW") and os.environ.get("SKRIDTVIS_SHADOW"),
                                      "needs the LDraw and shadow libraries: set SKRIDTVIS_LDRAW and SKRIDTVIS_SHADOW")
ROOT = os.path.dirname(HERE)
FIX = os.path.join(HERE, "fixtures", "verdict")


def _run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = cli.main(argv)
    return rc, out.getvalue(), err.getvalue()


class TestOpenMain(unittest.TestCase):
    def test_help_and_unknown_command(self):
        rc, out, _ = _run(["--help"])
        self.assertEqual(0, rc)
        self.assertIn("verdict", out)
        rc, _, err = _run(["frobnicate"])
        self.assertEqual(2, rc)
        self.assertIn("unknown command", err)
        self.assertEqual(2, _run([])[0])

    def test_version(self):
        from skridtvis import __version__
        rc, out, _ = _run(["--version"])
        self.assertEqual(0, rc)
        self.assertEqual(f"skridtvis {__version__}", out.strip())

    def test_conn_help_exits_0(self):
        rc, out, _ = _run(["conn", "--help"])
        self.assertEqual(0, rc)
        self.assertIn("usage", out)

    def test_the_usage_is_usage_only(self):
        rc, out, _ = _run(["--help"])
        self.assertEqual(0, rc)
        self.assertTrue(out.startswith("usage: skridtvis"), out[:40])
        for words in ("export", "engine", "trimmed", "import"):
            self.assertNotIn(words, out)

    @NEEDS_LIBRARIES
    def test_card_takes_an_upper_case_extension(self):
        rc, out, _ = _run(["card", "3001.DAT"])
        self.assertEqual(0, rc)
        self.assertIn("stud", out)

    @NEEDS_LIBRARIES
    def test_card_prints_the_connectors(self):
        rc, out, _ = _run(["card", "3001"])
        self.assertEqual(0, rc)
        self.assertIn("stud", out)

    @NEEDS_LIBRARIES
    def test_verdict_runs_and_exits_by_the_verdict(self):
        rc, out, _ = _run(["verdict", os.path.join(FIX, "clean-stud.ldr")])
        self.assertEqual(0, rc)
        self.assertIn("clean-stud.ldr: ok", out)
        rc, _, _ = _run(["verdict", os.path.join(FIX, "broken-overlap.ldr"), "--json"])
        self.assertEqual(1, rc)

    def test_conn_with_no_command_prints_its_usage(self):
        rc, _, err = _run(["conn"])
        self.assertEqual(2, rc)
        self.assertIn("usage", err)

    def _sub(self, env, *argv):
        env = dict(env, PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run([sys.executable, "-m", cli.__name__] + list(argv), capture_output=True, text=True,
                              cwd=ROOT, env=env)

    @NEEDS_LIBRARIES
    def test_an_unset_shadow_folder_says_what_to_set(self):
        env = {k: v for k, v in os.environ.items() if k != "SKRIDTVIS_SHADOW"}
        p = self._sub(env, "card", "3001")
        self.assertEqual(2, p.returncode, p.stdout + p.stderr)
        self.assertIn("shadow", p.stderr.lower())

    @NEEDS_LIBRARIES
    def test_a_wrong_shadow_folder_says_what_to_set(self):
        env = dict(os.environ, SKRIDTVIS_SHADOW=HERE)       # a real folder with no parts or p inside
        for argv in (["card", "3001"], ["verdict", os.path.join(FIX, "clean-stud.ldr")]):
            with self.subTest(argv=argv):
                p = self._sub(env, *argv)
                self.assertEqual(2, p.returncode, p.stdout + p.stderr)
                self.assertIn("SKRIDTVIS_SHADOW", p.stderr)

    def test_the_origin_report_is_one_type(self):
        from skridtvis import ldr_io
        rep = ldr_io.Model(os.path.join(FIX, "clean-stud.ldr")).origin_report()
        self.assertIsInstance(rep, ldr_io.OriginReport)
        self.assertIsInstance(rep, dict)
        self.assertFalse(rep.table_differs)

    def test_a_wrong_library_folder_says_what_is_missing(self):
        env = dict(os.environ, SKRIDTVIS_LDRAW=HERE)
        p = self._sub(env, "card", "3001")
        self.assertEqual(2, p.returncode, p.stdout + p.stderr)
        self.assertIn("SKRIDTVIS_LDRAW", p.stderr)

    def test_a_missing_library_folder_says_what_to_set(self):
        env = {k: v for k, v in os.environ.items() if k != "SKRIDTVIS_LDRAW"}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        p = subprocess.run([sys.executable, "-m", cli.__name__, "card", "3001"], capture_output=True, text=True,
                           cwd=ROOT, env=env)
        self.assertEqual(2, p.returncode)
        self.assertIn("SKRIDTVIS_LDRAW", p.stderr)


if __name__ == "__main__":
    unittest.main()
