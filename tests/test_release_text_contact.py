# SPDX-License-Identifier: Apache-2.0
"""Security reports and conduct reports each have their own private route, with a fallback address, and a conduct
report is never sent through the security form."""
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PRIMARY = "opensource@skridtvis.com"
FALLBACK = "wlwyb@wlwyb.com"


def _read(name):
    # the published copy keeps these files at its root; the tree it is exported from keeps them under open/
    for p in (os.path.join(HERE, "..", name), os.path.join(HERE, "..", "open", name)):
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as f:
                return " ".join(f.read().split())
    return None


class TestContactRoutes(unittest.TestCase):
    def _text(self, name):
        t = _read(name)
        if t is None:
            self.skipTest(f"no {name} in this checkout")
        return t

    def test_security_reports_have_two_routes_and_a_fallback(self):
        t = self._text("SECURITY.md")
        self.assertIn("Report a vulnerability", t)
        self.assertIn(PRIMARY, t)
        self.assertIn(FALLBACK, t)
        self.assertLess(t.index(PRIMARY), t.index(FALLBACK))

    def test_conduct_reports_go_by_e_mail_not_through_the_security_form(self):
        t = self._text("CODE_OF_CONDUCT.md")
        self.assertIn(PRIMARY, t)
        self.assertIn(FALLBACK, t)
        self.assertIn("Do not use the repository's security reporting form", t)
        self.assertNotIn("through the repository's private vulnerability reporting form", t)


if __name__ == "__main__":
    unittest.main()
