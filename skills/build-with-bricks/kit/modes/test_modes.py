"""Tests of the building modes and the number translator, on invented fixtures only.

    ~/.build-with-bricks/python kit/modes/test_modes.py          (standard library only; no network, no real data)
"""
from __future__ import annotations

import contextlib

import datetime as dt
import gzip
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
FIX = os.path.join(HERE, "fixtures")
LDRAW = os.path.join(FIX, "ldraw")

import check  # noqa: E402
import common  # noqa: E402
import produced  # noqa: E402
import supply  # noqa: E402
import translate  # noqa: E402


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def fake_opener(req, timeout=0):
    """Serves the invented fixture CSVs, gzipped, instead of the network."""
    name = req.full_url.rsplit("/", 1)[1].replace(".csv.gz", "")
    assert req.full_url.startswith(produced.BASE_URL)
    assert "@" not in req.get_header("User-agent")  # a generic client name, no contact details
    with open(os.path.join(FIX, "rebrickable", name + ".csv"), "rb") as f:
        raw = f.read()
    return FakeResponse(gzip.compress(raw))


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="modes-test-")
        cls.cache = os.path.join(cls.tmp, "cache")
        cls.folder = produced.download(cls.cache, opener=fake_opener)
        cls.ld = common.read_ldconfig(os.path.join(LDRAW, "LDConfig.ldr"))
        produced.write_index(produced.build(cls.folder, cls.ld), cls.cache)
        produced._LOADED.clear()
        cls.ctx = check.Context(LDRAW, cls.cache)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def line(self, part, colour, qty=1):
        return {"part": part, "colour": colour, "qty": qty}


class TestInput(Base):
    def test_mpd_submodel_colour_inherited(self):
        lines = common.read_model(os.path.join(FIX, "model.mpd"))
        got = {(l["part"], l["colour"]): l["qty"] for l in lines}
        self.assertEqual(got[("3001", 4)], 2)
        self.assertEqual(got[("3003", 15)], 1)      # colour 16 in the sub-model takes the caller's 15
        self.assertEqual(got[("3062b", 14)], 1)
        self.assertEqual(got[("3001", 26)], 1)

    def test_bricklink_wanted_list(self):
        def read(studio):
            tr = translate.Translator(LDRAW, self.cache, studio=studio)
            return [(l["part"], l["colour"], l["qty"], l["translated"]) for l in common.read_input(os.path.join(FIX, "wanted-bricklink.xml"), translator=tr)]
        self.assertEqual(read(studio_like(self)), [("3001", 4, 3, True), ("3003", 15, 2, True)])
        self.assertEqual(read(False), [("3001", None, 3, False), ("3003", None, 2, False)])      # no Studio: the colour is not known, and said so


def studio_like(case) -> str:
    """A folder with tables like Studio's, a few rows of our own."""
    d = tempfile.mkdtemp(); case.addCleanup(shutil.rmtree, d)
    for name, rows in (("StudioPartDefinition2.txt", ["Studio ItemNo\tBaseStudioItemNo\tBL ItemNo\tLDraw ItemNo", "1\t1\t3001\t3001.dat"]),
                       ("StudioColorDefinition.txt", ["BL Color Code\tLDraw Color Code", "5\t4", "1\t15", "86\t71", "\t0"])):
        with open(os.path.join(d, name), "w", encoding="utf-8") as f:
            f.write("\n".join(rows) + "\n")
    return d


class TestFree(Base):
    def test_normal_part_passes(self):
        r = check.run([self.line("3001", 4)], "free", self.ctx)
        self.assertTrue(r["ok"])
        self.assertTrue(r["hard"])

    def test_modulex_colour_fails_with_offer(self):
        r = check.run([self.line("3001", 30001)], "free", self.ctx)
        ln = r["lines"][0]
        self.assertFalse(r["ok"])
        self.assertEqual(ln["reasons"], ["not_a_normal_colour"])
        self.assertEqual(ln["offers"][0]["kind"], "nearest_normal_colour")
        self.assertEqual(ln["offers"][0]["colour"], 15)   # Modulex White -> White

    def test_rubber_colour_out_chrome_in(self):
        self.assertIn("not_a_normal_colour", check.run([self.line("3001", 256)], "free", self.ctx)["lines"][0]["reasons"])
        self.assertTrue(check.run([self.line("3001", 61)], "free", self.ctx)["ok"])

    def test_duplo_and_sticker_denied(self):
        for p in ("3437", "99990"):
            ln = check.run([self.line(p, 4)], "free", self.ctx)["lines"][0]
            self.assertIn("denied_category", ln["reasons"], p)

    def test_unknown_part_is_hard_fail_and_kept(self):
        r = check.run([self.line("3001", 4), self.line("nosuch", 4)], "free", self.ctx)
        self.assertFalse(r["ok"])
        self.assertEqual(len(r["lines"]), 2)            # never dropped
        self.assertEqual(r["lines"][1]["reasons"], ["unknown_part"])


class TestProduced(Base):
    def test_manifest_and_daily_limit(self):
        m = produced.read_manifest(self.folder)
        self.assertEqual(len(m["files"]), len(produced.FILES))
        for info in m["files"].values():
            self.assertEqual(len(info["sha256"]), 64)
        with self.assertRaises(RuntimeError):
            produced.download(self.cache, opener=fake_opener)
        self.assertEqual(produced.verify(self.folder), [])

    def test_checksum_mismatch_found(self):
        tmp = tempfile.mkdtemp()
        try:
            f2 = os.path.join(tmp, "copy")
            shutil.copytree(self.folder, f2)
            with open(os.path.join(f2, "colors.csv.gz"), "ab") as f:
                f.write(b"x")
            self.assertEqual(produced.verify(f2), ["colors"])
        finally:
            shutil.rmtree(tmp)

    def test_in_set_pair_passes_with_snapshot(self):
        r = check.run([self.line("3001", 4)], "produced", self.ctx)
        self.assertTrue(r["ok"])
        self.assertEqual(r["snapshot"], dt.datetime.now(dt.timezone.utc).date().isoformat())
        self.assertIn("Rebrickable", r["source"])
        self.assertEqual(r["lines"][0]["snapshot"], r["snapshot"])

    def test_not_in_sets_soft_by_default_hard_on_request(self):
        soft = check.run([self.line("3001", 15)], "produced", self.ctx)
        self.assertTrue(soft["ok"])
        self.assertEqual(soft["lines"][0]["reasons"], ["not_in_sets"])
        hard = check.run([self.line("3001", 15)], "produced", self.ctx, hard=True)
        self.assertFalse(hard["ok"])

    def test_soft_pass_with_a_flag_says_so(self):
        def last(lines, **kw):
            return check.report(check.run(lines, "produced", self.ctx, **kw), self.ctx).splitlines()[-1]
        clean, flagged = self.line("3001", 4), self.line("3001", 15)
        self.assertTrue(last([clean]).endswith("-> PASS"))
        self.assertIn("-> PASS (soft), 1 flagged: not for a client", last([clean, flagged]))
        self.assertTrue(last([clean, flagged], hard=True).endswith("-> FAIL"))

    def test_unused_parts_lists_are_not_sets(self):
        res = check.run([self.line("3001", 0), self.line("3001", 4), self.line("3010", 0)], "produced", self.ctx)
        # only in an "Unused Parts" list: no; there and in a real set: yes; in another database entry: yes
        self.assertEqual([r["produced"] for r in res["lines"]], [False, True, True])
        self.assertEqual(self.ctx.index["meta"]["counts"]["unused_parts_lists_left_out"], 1)

    def test_an_index_of_an_older_kit_is_not_used(self):
        tmp = tempfile.mkdtemp(prefix="modes-old-")
        try:
            old = produced.build(self.folder, self.ld); old["meta"]["builder_version"] = 1
            produced.write_index(old, tmp)
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertIsNone(produced.load_index(tmp))
            self.assertIn("build --offline", err.getvalue())
            for key in ("own", "print_only"):       # a trial index without one of the two
                trial = produced.build(self.folder, self.ld); del trial[key]
                produced.write_index(trial, tmp)
                with contextlib.redirect_stderr(io.StringIO()) as err:
                    self.assertIsNone(produced.load_index(tmp), key)
                self.assertIn("build --offline", err.getvalue())
            produced.write_index(produced.build(self.folder, self.ld), tmp)     # the good twin: rebuilt, it is used
            self.assertIsNotNone(produced.load_index(tmp))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_produced_field_is_yes_no_or_not_known(self):
        res = check.run([self.line("3001", 4), self.line("3001", 15), self.line("no-such-part", 4)], "produced", self.ctx)
        self.assertEqual([r["produced"] for r in res["lines"]], [True, False, None])

    def test_offers_in_order(self):
        ln = check.run([self.line("3001", 15)], "produced", self.ctx)["lines"][0]
        kinds = [o["kind"] for o in ln["offers"]]
        self.assertEqual(kinds[0], "nearest_produced_colour")      # 3001 in red
        self.assertEqual(ln["offers"][0]["colour"], 4)
        self.assertIn("substitute_smaller_parts", kinds)           # 2 x 3003 in white
        sub = [o for o in ln["offers"] if o["kind"] == "substitute_smaller_parts"][0]
        self.assertEqual(sub["parts"][0]["part"], "3003")
        self.assertEqual(sub["parts"][0]["per_line"], 2)
        self.assertLess(kinds.index("nearest_produced_colour"), kinds.index("substitute_smaller_parts"))

    def test_colours_no_longer_made_come_behind(self):
        idx = self.ctx.index
        self.assertEqual(idx["last_year"]["4"], 2000)       # the year of the set, not 2012, that of the "Unused Parts" list it is in too
        year = int(idx["meta"]["snapshot_date"][:4]); kept = dict(idx["last_year"])
        try:
            idx["last_year"].update({"4": year, "14": year, "15": year})
            before = [o["colour"] for o in check.offers_for(self.ctx, idx, "3062b", "3062b", 0, {4, 14, 15})]
            self.assertEqual(before[:3], [15, 4, 14])                        # all current: by distance alone, as ever
            idx["last_year"]["4"] = year - produced.CURRENT_YEARS        # the good twin: just recent enough
            self.assertEqual([o["colour"] for o in check.offers_for(self.ctx, idx, "3062b", "3062b", 0, {4, 14, 15})], before)
            idx["last_year"]["4"] = 2007; del idx["last_year"]["14"]     # red gone long ago; yellow's year not known: left alone
            got = check.offers_for(self.ctx, idx, "3062b", "3062b", 0, {4, 14, 15})
            self.assertEqual([o["colour"] for o in got][:3], [15, 14, 4])
            self.assertEqual([o.get("last_year") for o in got][:3], [None, None, 2007])
            self.assertIn("in no set since 2007", got[2]["label"])
            self.assertEqual([o["colour"] for o in check.offers_for(self.ctx, idx, "3062b", "3062b", 0, {4})][:1], [4])  # better than none
        finally:
            idx["last_year"] = kept

    def test_hard_never_offers_a_printed_only_colour(self):
        def near(hard):
            ln = check.run([self.line("3626c", 4)], "produced", self.ctx, hard=hard)["lines"][0]
            self.assertEqual(ln["reasons"], ["not_in_sets"])
            return [o["colour"] for o in ln["offers"] if o["kind"] == "nearest_produced_colour"]
        self.assertEqual(sorted(near(False)), [14, 15])                  # yellow: a printed head only
        self.assertEqual(near(True), [15])

    def test_alternate_does_not_share_colours_but_is_offered(self):
        # the magnet brick 30160 is an "alternate" of 3001 and came in Magenta; 3001 never did
        ln = check.run([self.line("3001", 26)], "produced", self.ctx)["lines"][0]
        self.assertEqual(ln["reasons"], ["not_in_sets"])
        alt = [o for o in ln["offers"] if o["kind"] == "alternate"]
        self.assertEqual(alt[0]["part"], "30160")

    def test_mould_variant_shares_colours(self):
        self.assertTrue(check.produced_has(self.ctx.index, "3062b", 14, self.ctx.lib))

    def test_a_pass_through_another_mould_says_so(self):
        ask = [self.line("3062b", 14), self.line("3062b", 4), self.line("3062b", 15), self.line("3001", 4)]
        for hard in (False, True):      # a note, never a flag
            res = check.run(ask, "produced", self.ctx, hard=hard)
            self.assertTrue(res["ok"])
            self.assertEqual(res["summary"]["flagged_lines"], 0)
            self.assertTrue(all(r["ok"] and r["produced"] and not r["reasons"] for r in res["lines"]))
        other, itself, spelled, plain = res["lines"]
        self.assertEqual(other["passes_as"], ["3062a"])         # 3062b was never in a set in yellow, 3062a was
        self.assertTrue(any(n.startswith("passes as 3062a") for n in other["notes"]))
        self.assertNotIn("passes_as", itself)                   # the good twin: 3062b itself was in a set in red
        self.assertEqual(itself["notes"], [])
        self.assertNotIn("passes_as", spelled)                  # 3062c is 3062b under a second number: only a JSON note
        self.assertEqual(spelled["notes"], ["matched as 3062c (LDraw alias)"])
        self.assertEqual(plain["notes"], [])
        text = check.report(res, self.ctx)
        said = [l for l in text.splitlines() if "passes as" in l]
        self.assertEqual(len(said), 1)
        self.assertTrue(said[0].startswith("  3062b in Yellow") and said[0].endswith(": passes as 3062a"))
        self.assertNotIn("matched as", text)
        self.assertTrue(text.endswith("-> PASS"))

    def test_a_colour_that_rests_on_a_print_says_so(self):
        ask = [self.line("3626c", 14), self.line("3626c", 15), self.line("3626cp01", 14), self.line("973", 15), self.line("973", 4)]
        for hard in (False, True):      # a note, never a flag
            res = check.run(ask, "produced", self.ctx, hard=hard)
            self.assertEqual(res["ok"], not hard)           # --hard: the printed-only lines fail, with their own reason; the twins pass
            self.assertEqual(res["summary"]["by_reason"], {"printed_only": 2} if hard else {})
            self.assertEqual([r["ok"] for r in res["lines"]], [not hard, True, True, not hard, True])
            self.assertTrue(all(r["produced"] for r in res["lines"]))
            self.assertEqual(all(r["offers"] for r in res["lines"] if r["reasons"]), True)
        self.assertEqual([o["colour"] for o in res["lines"][0]["offers"] if o["kind"] == "nearest_produced_colour"], [15])  # proven plain
        res = check.run(ask, "produced", self.ctx)
        # printed only; the good twin, in a set printed AND plain; a part that is a print itself; a torso, printed and plain
        self.assertEqual([r.get("printed_only", False) for r in res["lines"]], [True, False, False, True, False])
        self.assertEqual([check.PRINTED_ONLY in r["notes"] for r in res["lines"]], [True, False, False, True, False])
        text = check.report(res, self.ctx)
        said = [l for l in text.splitlines() if "print" in l and "the print itself" not in l]
        self.assertEqual([l.split(" in ")[0] for l in said], ["  3626c", "  973"])
        self.assertTrue(said[0].endswith(": in sets only with a print in this colour; no set shows the plain part in it: check before buying"))
        self.assertTrue(text.endswith("-> PASS"))
        self.assertNotIn("never made", text)

    def test_hard_says_that_the_source_has_one_colour_for_two_silvers(self):
        ask = [self.line("3003", 179), self.line("3003", 179), self.line("3003", 315), self.line("3003", 15), self.line("3010", 179)]
        res = check.run(ask[:4], "produced", self.ctx, hard=True); text = check.report(res, self.ctx)
        self.assertEqual((res["ok"], res["summary"]["by_reason"]), (True, {}))      # fails nothing
        self.assertEqual([r.get("one_colour_for") for r in res["lines"]], [[315], [315], [179], None])
        said = [l for l in text.splitlines() if "one colour" in l]
        self.assertEqual([l.split(": passes")[0].split(": ")[-1] for l in said], ["3003", "3003"])     # one line for each colour, both ways
        self.assertTrue("LDraw 179" in said[0].split(":")[0] and "LDraw 315" in said[1].split(":")[0], said)
        self.assertTrue(text.endswith("-> PASS"))
        res = check.run(ask[4:], "produced", self.ctx, hard=True)       # in no set in either: fails as before, no such note
        self.assertEqual((res["ok"], "one colour" in check.report(res, self.ctx)), (False, False))
        self.assertNotIn("one colour", check.report(check.run(ask, "produced", self.ctx), self.ctx))      # soft: as before

    def test_a_printed_part_says_what_is_known_of_the_print_itself(self):
        # its LDraw file names its number (in sets in white and clear); one names a print of another mould; one names none
        ask = [self.line("3062bp01", 15), self.line("3062bp01", 4), self.line("3062bp01", 14), self.line("3062bp02", 4), self.line("3626cp01", 15), self.line("3062b", 4)]
        for hard in (False, True):
            res = check.run(ask, "produced", self.ctx, hard=hard); ls = res["lines"]
            self.assertEqual(res["ok"], not hard)       # soft: a note, never a flag; hard: known, but in other colours, fails
            self.assertEqual([r["reasons"] for r in ls], [[], *[["print_other_colour"] if hard else []] * 2, [], [], []])   # the good twins: made in it; not known; plain
            self.assertEqual([r.get("print_itself", "no print") for r in ls], [True, False, False, None, None, "no print"])
        self.assertEqual([r.get("print_numbers") for r in ls[:5]], [["3062bpr0001"]] * 3 + [[], []])
        said = [l.strip() for l in check.report(res, self.ctx).splitlines() if "the print itself" in l]
        self.assertEqual(len(said), 5)      # one line each, none for the plain part
        self.assertIn("was in sets in this colour (3062bpr0001)", said[0])
        self.assertIn("was in sets only in", said[1])
        self.assertIn("White", said[1])
        self.assertIn("not in this colour; the plain mould 3062b was in sets in this colour", said[1])
        self.assertIn("not known", said[3])
        bad = check.run([self.line("3062bp01", 0)], "produced", self.ctx, hard=True)     # neither the plain mould nor the print
        self.assertEqual((bad["ok"], bad["lines"][0]["reasons"]), (False, ["not_in_sets", "print_other_colour"]))

    def test_a_print_in_another_colour_is_offered_in_its_own_colours(self):
        for code in (4, 0):     # red: the plain mould was made in it, the print not; black: neither
            hard = check.run([self.line("3062bp01", code)], "produced", self.ctx, hard=True)["lines"][0]
            self.assertEqual([o["colour"] for o in hard["offers"]], [15])       # made in white and in clear: for a solid colour the solid one
            for o in hard["offers"]:        # every offer passes the same check
                self.assertTrue(check.run([self.line(o["part"], o["colour"])], "produced", self.ctx, hard=True)["ok"])
        soft = check.run([self.line("3062bp01", 4)], "produced", self.ctx)["lines"][0]
        self.assertEqual((soft["ok"], soft["reasons"], soft["offers"]), (True, [], []))

    def test_the_colour_command_goes_on_after_an_unknown_name(self):
        import contextlib, io
        import partcolours as pc
        def run(names, *more):
            out, err = io.StringIO(), io.StringIO(); real = check.Context
            check.Context = lambda *a, **k: self.ctx
            try:
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = pc.main(["3062b", "--in", names, *more])
            finally:
                check.Context = real
            return code, out.getvalue()
        code, text = run("red,nosuchcolour,15")
        self.assertEqual(code, 0)
        self.assertIn("no colour of this name: nosuchcolour", text.splitlines()[0])
        self.assertIn("in sets: Red 4, White 15", text)
        self.assertEqual(run("red,15")[1], "\n".join(text.splitlines()[1:]) + "\n")       # the good twin: the same answer, no such line
        self.assertEqual(run("nosuchcolour")[0], 2)
        self.assertEqual(json.loads(run("red,nosuchcolour", "--json")[1])["unknown_colours"], ["nosuchcolour"])

    def library(self, **files):
        """A small LDraw folder: number=(title, more lines)."""
        root = tempfile.mkdtemp(dir=self.tmp); os.makedirs(os.path.join(root, "parts"))
        for n, (title, *more) in files.items():
            with open(os.path.join(root, "parts", n.lstrip("_") + ".dat"), "w") as f:
                f.write("\n".join(["0 " + title, "0 Name: %s.dat" % n.lstrip("_"), *more]) + "\n")
        return common.Library(root)

    def test_the_ldraw_file_names_the_number_with_its_letter(self):
        import copy
        import partcolours as pc
        ctx = copy.copy(self.ctx)
        ctx.lib = self.library(_3062=("Brick Round", "0 !KEYWORDS tower, Rebrickable 3062b"))
        self.assertTrue(check.run([self.line("3062", 4)], "produced", ctx, hard=True)["ok"])
        self.assertEqual((pc.ask(ctx, "3062")["matched_as"], pc.ask(ctx, "3062")["moulds"]), ("3062b", []))
        for words in ("tower", "Rebrickable 3062a, Rebrickable 3062b", "Rebrickable 3626c"):      # none, two, another number: no proof, still unknown
            ctx.lib = self.library(_3062=("Brick Round", "0 !KEYWORDS " + words))
            self.assertEqual(check.run([self.line("3062", 4)], "produced", ctx, hard=True)["lines"][0]["reasons"], ["unknown_part"], words)

    def test_a_number_without_set_data_names_its_twin(self):
        import copy
        import partcolours as pc
        ctx = copy.copy(self.ctx); point = "1 16 0 0 0 1 0 0 0 1 0 0 0 1 7001.dat"
        ctx.lib = self.library(_7001=("Brick Round",), _7002=("=Brick Round", point), _3062b=("=Brick Round", point), _7003=("Brick",))
        for n in ("7001", "7002"):          # the drawn part, and another "=" number of it
            self.assertEqual(pc.ask(ctx, n)["twins"], ["3062b"])
            self.assertIn("has the number 3062b, which the source has in sets: ask for that", pc.text(ctx, pc.ask(ctx, n), False))
            res = check.run([self.line(n, 4)], "produced", ctx, hard=True)
            self.assertEqual((res["ok"], res["lines"][0]["reasons"]), (False, ["unknown_part"]))      # named, never chosen
            self.assertIn("another number the source knows: 3062b (in sets in this colour)", check.report(res, ctx))
        self.assertEqual((pc.ask(ctx, "7003")["twins"], pc.ask(ctx, "3062b")["twins"]), ([], []))     # the good twins of this test

    def test_a_number_without_its_mould_letter_names_the_letters(self):
        import copy
        ctx = copy.copy(self.ctx); ctx.lib = None       # the library would lead 3062 to 3062b
        for hard in (False, True):
            res = check.run([self.line("3062", 14), self.line("nosuch", 4)], "produced", ctx, hard=hard); one, none = res["lines"]
            self.assertEqual((res["ok"], one["reasons"], none["reasons"]), (not hard, ["unknown_part"], ["unknown_part"]))     # none chosen
        self.assertEqual(one["moulds"], {"3062a": "plain", "3062b": None, "3062c": None})
        self.assertFalse(none.get("moulds") or none.get("mould_note"))
        text = check.report(res, ctx)
        self.assertEqual(text.count("name the one you mean"), 1)
        self.assertIn("the source has 3062a (in sets in this colour), 3062b (in no set in this colour)", text)

    def test_a_print_and_another_mould_together(self):
        magenta, clear, white, yellow = check.run([self.line("3062b", c) for c in (26, 47, 15, 14)], "produced", self.ctx)["lines"]
        # only the other mould, and it only printed: both are said, in one line
        self.assertEqual((magenta["passes_as"], magenta["printed_only"]), (["3062a"], True))
        # 3062b only printed, 3062a plain: the plain part is proven, through the other mould
        self.assertEqual(clear["passes_as"], ["3062a"])
        self.assertIn("3062b itself was only with a print", clear["notes"][0])
        # 3062b only printed, the same part under its second number plain: proven, nothing for the report
        self.assertEqual(white["notes"], ["matched as 3062c (LDraw alias)"])
        self.assertEqual(yellow["passes_as"], ["3062a"])
        for ln in (clear, white, yellow):
            self.assertNotIn("printed_only", ln)
        text = check.report(check.run([self.line("3062b", 26)], "produced", self.ctx), self.ctx)
        self.assertIn(": passes as 3062a, in sets only with a print in this colour; no set shows the plain part in it: check before buying", text)

    def test_asking_for_the_colours_of_a_part(self):
        import partcolours as pc
        r = pc.ask(self.ctx, "3062b")
        self.assertEqual((r["plain"], r["passes_as"], r["printed_only"]), ([4, 15], {"3062a": [14, 47]}, [26]))
        r = pc.ask(self.ctx, "3626c", [14, 15, 4, 72])       # only printed; plain; never; a colour the source does not have
        self.assertEqual((r["printed_only"], r["plain"], r["no"], r["not_known"]), ([14], [15], [4], [72]))
        self.assertEqual(pc.ask(self.ctx, "3626cp01", [14])["printed_only"], [14])      # a print: the answer is for the plain part
        lost = pc.ask(self.ctx, "nosuch", [4])
        self.assertEqual((lost["known"], lost["no"], lost["not_known"]), (False, [], [4]))
        self.assertIn("nosuch: not known", pc.text(self.ctx, lost, True))
        self.assertNotIn("in no set", pc.text(self.ctx, lost, True))
        self.assertEqual(lost["moulds"], [])
        bare = pc.ask(self.ctx, "3626", [14])                # the number without its mould letter: named, never chosen
        self.assertEqual((bare["known"], bare["moulds"], bare["plain"], bare["printed_only"]), (False, ["3626c"], [], []))
        self.assertIn("3626: not known as 3626; the source has 3626c: ask for that", pc.text(self.ctx, bare, True))
        idx = self.ctx.index
        self.assertEqual(pc.with_letter(idx, "3062"), ["3062a", "3062b", "3062c"])         # and not the prints 3062apr0001, 3062bpr0001
        self.assertIn("has 3062a, 3062b, 3062c: ask for one of them", pc.text(self.ctx, dict(bare, part="3062", moulds=pc.with_letter(idx, "3062")), True))
        self.assertEqual(pc.ask(self.ctx, "3062b")["moulds"], [])                          # the good twin: a number the source has
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(pc.main(["3626c", "--in", "white", "--ldraw", LDRAW, "--cache", self.cache]), 0)
        said = out.getvalue().strip().splitlines()
        self.assertIn("LDraw name, LDraw number", said[0])          # first of all: whose number it is
        self.assertIn("White 15", "\n".join(said[1:-1]))
        self.assertTrue(said[-1].endswith("In a set once, not: on sale today."))
        self.assertEqual([pc.colour_code(n) for n in ("light bluish gray", "Light_Bluish_Grey", "71", "no such")], [71, 71, 71, None])

    def test_a_flagged_line_never_passes_as(self):
        ln = check.run([self.line("3062b", 0)], "produced", self.ctx)["lines"][0]
        self.assertEqual((ln["reasons"], ln["produced"]), (["not_in_sets"], False))
        self.assertNotIn("passes_as", ln)
        self.assertNotIn("printed_only", ln)

    def test_ldraw_alias_and_moved(self):
        for p in ("3062", "3062c"):
            self.assertTrue(check.produced_has(self.ctx.index, p, 14, self.ctx.lib), p)

    def test_print_gives_colour_to_base_and_ldraw_print_resolves(self):
        self.assertTrue(check.produced_has(self.ctx.index, "3626c", 14, self.ctx.lib))
        self.assertTrue(check.produced_has(self.ctx.index, "3626cp01", 14, self.ctx.lib))

    def test_minifig_in_set_counts_alone_does_not(self):
        idx = self.ctx.index
        self.assertTrue(check.produced_has(idx, "973", 4, self.ctx.lib))
        self.assertTrue(check.produced_has(idx, "3820", 14, self.ctx.lib))   # yellow hands from the name
        self.assertFalse(check.produced_has(idx, "3001", 0, self.ctx.lib))   # only in a minifig in no set

    def test_element_only_pair_is_not_produced(self):
        # element 9000002 is 3001 in black, but no set inventory has it
        self.assertFalse(check.produced_has(self.ctx.index, "3001", 0, self.ctx.lib))

    def test_unknowns_are_unknown_not_not_produced(self):
        r = check.run([self.line("nosuch", 4), self.line("3001", 72), self.line("999999", 4)], "produced", self.ctx)
        a, b, c = r["lines"]
        self.assertEqual(a["reasons"], ["unknown_part"])
        self.assertEqual(b["reasons"], ["unknown_colour"])      # LDraw 72 has no Rebrickable colour in the fixture
        self.assertEqual(c["reasons"], ["not_in_sets"])         # known part, never in a set
        self.assertTrue(all(l["offers"] for l in r["lines"]))

    def test_unmapped_rebrickable_colour_reported(self):
        counts = self.ctx.index["meta"]["counts"]["unmapped_colour_pairs"]
        self.assertEqual(counts, {"1062": 1})

    def test_spare_counts(self):
        self.assertTrue(check.produced_has(self.ctx.index, "3003", 0, self.ctx.lib))

    def test_no_index_says_so(self):
        ctx = check.Context(LDRAW, os.path.join(self.tmp, "empty-cache"))
        r = check.run([self.line("3001", 4)], "produced", ctx)
        self.assertEqual(r["lines"][0]["reasons"], ["no_produced_data"])
        text = check.report(r, ctx)          # one answer, not a fault for each line: what is missing and the command for it
        self.assertIn("NOT CHECKED: 1 lines", text); self.assertIn("produced.py build   (downloads", text)
        self.assertNotIn("FAIL", text); self.assertNotIn("no_produced_data", text)


class TestNotRead(Base):
    def test_a_line_the_kit_leaves_out_never_passes(self):
        """Needs bricklayer-sdk, as the kit's own reader does; skipped without it."""
        import cli
        ok = "0 t\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n1 4 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
        for name, more, n in (("whole", "", 0), ("mirrored", "1 4 0 -48 0 -1 0 0 0 1 0 0 0 1 3001.dat\n", 1), ("short", "1 4 0 -48 0 1 0 0 0 1 3001.dat\n" * 2, 2)):
            path = os.path.join(self.tmp, name + ".ldr")
            with open(path, "w") as f:
                f.write(ok + more)
            if cli.not_read(path) is None:
                self.skipTest("bricklayer-sdk is not here")
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                code = cli.main([path, "--ldraw", LDRAW, "--cache", self.cache])
            last = said.getvalue().strip().splitlines()[-1]
            self.assertEqual(code, 1 if n else 0, last)
            self.assertEqual("%d line%s left out" % (n, "" if n == 1 else "s") in last, bool(n), last)


class TestNothingRead(Base):
    def test_no_part_or_no_file_never_passes(self):
        import cli
        for name, text, code, want in (("empty.ldr", "", 1, "no part was found"), ("words.ldr", "some words\n", 1, "no part was found"), ("empty.csv", "", 1, "no part was found"),
                                       ("words.csv", "some words\n", 1, "no part was found"), ("broken.xml", "<a><b>", 2, "cannot read"), ("missing.ldr", None, 2, "cannot open"),
                                       ("good.ldr", "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n", 0, "PASS")):
            path = os.path.join(self.tmp, name)
            if text is not None:
                with open(path, "w") as f:
                    f.write(text)
            said = io.StringIO()
            with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
                got = cli.main([path, "--ldraw", LDRAW, "--cache", self.cache])
            self.assertEqual(got, code, name + ": " + said.getvalue())
            self.assertIn(want, said.getvalue().strip().splitlines()[-1], name)


class TestHalves(unittest.TestCase):
    def test_two_halves_are_one_part(self):
        # sets list the flat hinge whole: two halves of one colour are one 73983, a half left over is said
        rows = [{"part": "2429", "colour": 4, "qty": 3}, {"part": "3001", "colour": 4, "qty": 1}, {"part": "19953", "colour": 4, "qty": 1}, {"part": "2430", "colour": 4, "qty": 1}, {"part": "2430", "colour": 1, "qty": 1}]
        got = [(l["part"], l["colour"], l["qty"], l.get("half_alone")) for l in check.whole_parts(rows)]
        self.assertEqual(got, [("73983", 4, 2, None), ("2429", 4, 1, "73983"), ("3001", 4, 1, None), ("2430", 1, 1, "73983")])
        self.assertEqual(sum(r["qty"] for r in rows), 7)  # the given lines stay as they are
        one = [{"part": "3001", "colour": 4, "qty": 1}]
        self.assertIs(check.whole_parts(one), one)
        self.assertEqual(check.resolve_produced({"_pairs": {"73983": {4}}, "_known": set()}, "2430")[0], "73983")


class TestReadyLines(unittest.TestCase):
    """A string, hose or tube with one number in LDraw and another in the source: the LDraw file must name it AND the lengths agree."""

    def test_two_proofs(self):
        titles = {"75924": ("String Braided 21L with End Studs", ["14226c21"]), "14661-f1": ("Technic Pneumatic Tube 39L", ["5102c38"]),
                  "76384": ("String Braided 11L with End Studs", []), "9999": ("Minifig Tool Fishing Rod 12L", ["2614"]), "73590b": ("Hose Flexible  8.5L with Tabs", ["73590c02a"])}

        class Lib:
            def __contains__(self, p): return p in titles
            def canonical(self, p): return p
            def header(self, p): return {"title": titles[p][0], "rebrickable": titles[p][1]}
        names = {"14226c21": "String with End Studs 21L Overall", "14226c11": "String with End Studs 11L Overall", "5102c38": "Hose, Pneumatic 4mm D. 38L / 30.4cm",
                 "2614": "Equipment Fishing Rod 12L, Vertical Line Hole", "73590c02a": "Flexible Hose 8.5L with Tabbed Ends"}
        idx = {"_pairs": {n: {0} for n in names}, "_known": set(names), "names": names}
        got = {p: check.resolve_produced(idx, p, Lib())[0] for p in titles}
        self.assertEqual(got, {"75924": "14226c21", "14661-f1": None, "76384": None, "9999": None, "73590b": "73590c02a"})
        self.assertIn("same length", check.resolve_produced(idx, "75924", Lib())[1])


class TestSourceable(Base):
    def test_unconfigured_refuses_and_does_not_fall_back(self):
        old = os.environ.get("MODEL_SKILLS_CONFIG")
        os.environ["MODEL_SKILLS_CONFIG"] = os.path.join(self.tmp, "no-config")
        try:
            r = check.run([self.line("3001", 4)], "sourceable", self.ctx)
        finally:
            if old is None:
                os.environ.pop("MODEL_SKILLS_CONFIG", None)
            else:
                os.environ["MODEL_SKILLS_CONFIG"] = old
        self.assertFalse(r["ok"])
        self.assertEqual(r["lines"][0]["reasons"], ["no_supply_check"])
        self.assertNotIn("snapshot", r)

    def test_old_spelling_is_still_taken(self):
        self.assertEqual(common.MODES, ("free", "produced", "sourceable"))
        self.assertEqual(common.DEFAULT_MODE, "produced")
        r = check.run([self.line("3001", 4)], "sourcable", check.Context(LDRAW, self.cache, supplier=self._cfg({"down": True})))
        self.assertEqual(r["mode"], "sourceable")
        self.assertRaises(ValueError, check.run, [self.line("3001", 4)], "sourcible", self.ctx)

    def test_report_says_that_supply_was_not_checked(self):
        ctx = check.Context(LDRAW, self.cache, supplier=self._cfg({"down": True}))
        text = check.report(check.run([self.line("3001", 4)], "sourceable", ctx), ctx)
        self.assertIn("SUPPLY WAS NOT CHECKED", text)
        self.assertNotIn("configured supplier", text)
        ctx = check.Context(LDRAW, self.cache, supplier=self._cfg({}))
        text = check.report(check.run([self.line("3001", 4, 2)], "sourceable", ctx), ctx)
        self.assertIn("source: configured supplier", text)

    def _cfg(self, options):
        d = os.path.join(self.tmp, "cfg-%d" % len(options))
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, "supplier.json")
        with open(p, "w") as f:
            json.dump({"name": "test-supplier", "plug": os.path.join(FIX, "plug_fixture.py"), "options": options}, f)
        return supply.configured(p)

    def test_configured_supplier(self):
        sup = self._cfg({})
        ctx = check.Context(LDRAW, self.cache, supplier=sup)
        r = check.run([self.line("3001", 4, 2), self.line("3003", 15, 3), self.line("3001", 4, 9)], "sourceable", ctx)
        a, b, c = r["lines"]
        self.assertEqual(a["reasons"], [])
        self.assertEqual(a["as_of"], "2000-01-01T00:00:00Z")
        self.assertEqual(b["reasons"], ["supply_unsure"])
        self.assertEqual(c["reasons"], ["supply_unsure"])        # sure, but only 5 of 9
        self.assertFalse(r["ok"])

    def test_supplier_down_refuses(self):
        sup = self._cfg({"down": True})
        ctx = check.Context(LDRAW, self.cache, supplier=sup)
        r = check.run([self.line("3001", 4)], "sourceable", ctx)
        self.assertEqual(r["lines"][0]["reasons"], ["no_supply_check"])


class TestTranslate(Base):
    def setUp(self):
        self.t = translate.Translator(LDRAW, self.cache, studio=False)

    def test_colour_systems(self):
        self.assertIsNone(self.t.colour(86, "bricklink"))               # BrickLink's numbers are not in the package
        self.assertIn("Color Guide", self.t.colour(71)["bricklink_note"])
        own = translate.Translator(LDRAW, self.cache, studio=studio_like(self))
        self.assertEqual((own.colour(86, "bricklink")["ldraw"], own.colour(71)["bricklink"]), (71, 86))
        self.assertEqual(self.t.colour(194, "lego")["ldraw"], 71)
        row = self.t.colour(71)
        self.assertEqual((row["bricklink"], row["lego"], row["ldraw_name"]), (None, 194, "Light_Bluish_Grey"))
        self.assertIn("LEGO 194, LDraw 71", row["label"])
        self.assertEqual(self.t.colour(4, "rebrickable")["ldraw"], 4)
        self.assertIsNone(self.t.colour(1062, "rebrickable")["ldraw"])
        self.assertEqual(self.t.colour("Light Bluish Gray", "name")["ldraw"], 71)
        self.assertEqual(self.t.colour("Trans-Clear", "name")["ldraw"], 47)

    def test_part_systems(self):
        r = self.t.part("9000001", "element")
        self.assertEqual((r["ldraw"], r["colour"]["ldraw"]), ("3001", 4))
        self.assertEqual(self.t.part("3003", "lego")["ldraw"], "3003")
        r = self.t.part("3062")
        self.assertEqual(r["ldraw_moved_or_alias_to"], "3062b")
        r = self.t.part("3001", "bricklink")
        self.assertFalse(r["bricklink_verified"])
        r = self.t.part("3626cpr0001", "rebrickable")
        self.assertEqual(r["rebrickable"], "3626cpr0001")


class TestPackageFiles(unittest.TestCase):
    def test_colours_free_rules(self):
        cs = {e["ldraw"]: e for e in common.load_free_colours()["colours"]}
        for code in (0, 15, 71, 383, 297, 80, 117, 21, 329, 360, 75):   # solid, chrome, pearl, metallic, glitter, glow, opal, speckle
            self.assertTrue(cs[code]["free"], code)
        for code in (16, 24, 30001, 256, 493, 10047, 20004, 332):       # internal, Modulex, rubber, magnet, sticker film, cloth, ink
            self.assertFalse(cs[code]["free"], code)

    def test_no_dash_no_address_no_bundled_data(self):
        pkg = os.path.abspath(os.path.join(HERE, "..", ".."))
        mine = [os.path.join(dp, f) for dp, _, fs in os.walk(HERE) for f in fs if "__pycache__" not in dp]
        for p in mine:
            with open(p, encoding="utf-8", errors="replace") as f:
                text = f.read()
            self.assertNotIn(chr(0x2014), text, p)
            if p.endswith("test_modes.py"):
                continue
            self.assertNotIn("/" + "mcp", text, p)
        for dp, _, fs in os.walk(pkg):
            for f in fs:
                self.assertFalse(f.endswith(".csv.gz") or f == produced.INDEX_NAME, os.path.join(dp, f))


if __name__ == "__main__":
    unittest.main(verbosity=2)
