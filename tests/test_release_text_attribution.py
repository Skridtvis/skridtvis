# SPDX-License-Identifier: Apache-2.0
"""Every release's ATTRIBUTION.md names its licensor, carries the notice of the licence's disclaimer of warranties,
credits the LDraw part authors by a plain reference, and states the trademarks as NOTICE does; the release checker
refuses an attribution without them. Reads the files only: no library is needed."""
import os
import re
import shutil
import tempfile
import unittest

from skridtvis import conn_release, conn_release_files

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "fixtures", "verdict", "release")
# NOTICE sits at the root of the published copy, and under open/ in the tree it is exported from
NOTICES = [os.path.join(HERE, "..", "NOTICE"), os.path.join(HERE, "..", "open", "NOTICE")]


def _fold(text):
    return " ".join(text.split())


class TestTheAttributionText(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp(prefix="skridtvis_attribution_")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        self.path = os.path.join(d, "ATTRIBUTION.md")
        conn_release.write_attribution(self.path, "9.9.9", "2026-01-01T00:00:00Z", ["3001"])
        with open(self.path, encoding="utf-8") as f:
            self.text = _fold(f.read())

    def test_it_names_the_licensor_of_the_release(self):
        self.assertIn("## Licensor", self.text)
        self.assertIn("Copyright 2026", self.text)
        self.assertIn("licensed under CC BY-SA 4.0 by that holder", self.text)

    def test_it_carries_the_disclaimer_notice(self):
        self.assertIn("## Disclaimer of warranties", self.text)
        self.assertIn("without warranties of any kind", self.text)
        self.assertIn("section 5 (Disclaimer of Warranties and Limitation of Liability)", self.text)

    def test_it_credits_the_part_authors_by_reference(self):
        self.assertIn("credited by reference", self.text)
        self.assertIn("`0 Author:`", self.text)
        self.assertIn("`0 !HISTORY`", self.text)
        self.assertIn("Copyright (c) Roland Melkert and contributors", self.text)

    def test_quatro_and_scala_are_lego_group_names(self):
        self.assertIn("DUPLO, TECHNIC, QUATRO, SCALA and the other LEGO Group names", self.text)
        self.assertIn("Hubelino is a trademark of its owner", self.text)
        self.assertNotRegex(self.text, r"(?i)other part systems \(Quatro, Scala")

    def test_the_trademark_lines_agree_with_notice(self):
        found = [p for p in NOTICES if os.path.isfile(p)]
        if not found:
            self.skipTest("no NOTICE file in this checkout")
        with open(found[0], encoding="utf-8") as f:
            notice = _fold(f.read())
        for line in ("DUPLO, TECHNIC, QUATRO, SCALA and the other LEGO Group names used to describe parts are "
                     "trademarks of the LEGO Group.", "Hubelino is a trademark of its owner."):
            self.assertIn(line, notice)
            self.assertIn(line, self.text)

    def test_the_fixture_release_carries_the_same_text(self):
        with open(os.path.join(FIXTURE, "ATTRIBUTION.md"), encoding="utf-8") as f:
            fixture = _fold(f.read())
        for needle in ("## Licensor", "## Disclaimer of warranties", "credited by reference",
                       "DUPLO, TECHNIC, QUATRO, SCALA"):
            self.assertIn(needle, fixture)


class TestTheFixtureAttributionIsTheTemplates(unittest.TestCase):
    def test_the_fixture_is_written_by_the_current_template(self):
        import json
        with open(os.path.join(FIXTURE, "manifest.json"), encoding="utf-8") as f:
            man = json.load(f)
        derived = []
        for entry in man["index"].values():
            fn = entry.get("file")
            if fn:
                with open(os.path.join(FIXTURE, fn), encoding="utf-8") as f:
                    if any(sh.get("source") == "derived" for sh in json.load(f)["shapes"]):
                        derived.append(fn[len("parts/"):-len(".json")])
        d = tempfile.mkdtemp(prefix="skridtvis_attribution_fixture_")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        p = os.path.join(d, "ATTRIBUTION.md")
        conn_release.write_attribution(p, man["version"], man["created"], sorted(set(derived)))
        with open(p, encoding="utf-8") as f, open(os.path.join(FIXTURE, "ATTRIBUTION.md"), encoding="utf-8") as g:
            self.assertEqual(f.read(), g.read())


class TestTheCheckerRefusesAnIncompleteAttribution(unittest.TestCase):
    def _copy(self):
        parent = tempfile.mkdtemp(prefix="skridtvis_attribution_copy_")
        self.addCleanup(shutil.rmtree, parent, ignore_errors=True)
        d = os.path.join(parent, "release")
        shutil.copytree(FIXTURE, d)
        return d

    def test_the_fixture_passes(self):
        ok, lines = conn_release_files.check_files(FIXTURE)
        self.assertTrue(ok, lines)

    def test_a_missing_section_is_refused(self):
        for heading in ("## Licensor", "## Disclaimer of warranties"):
            with self.subTest(heading=heading):
                d = self._copy()
                p = os.path.join(d, "ATTRIBUTION.md")
                with open(p, encoding="utf-8") as f:
                    text = f.read()
                text = re.sub(r"(?ms)^" + re.escape(heading) + r"\n.*?(?=^## )", "", text)
                with open(p, "w", encoding="utf-8") as f:
                    f.write(text)
                import json
                with open(os.path.join(d, "manifest.json"), encoding="utf-8") as f:
                    man = json.load(f)
                man["sha256sums"] = conn_release_files.write_sums(d)
                with open(os.path.join(d, "manifest.json"), "w", encoding="utf-8") as f:
                    json.dump(man, f, indent=2, sort_keys=True)
                ok, lines = conn_release_files.check_files(d)
                self.assertFalse(ok)
                self.assertIn(heading, "\n".join(lines))


if __name__ == "__main__":
    unittest.main()
