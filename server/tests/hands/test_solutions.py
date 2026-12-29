"""The Solutions (kit/solutions): the data, the credit on every card, and sol.py in a Python that has nothing but itself."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from kit_path import KIT

AT = KIT / "solutions"
D = json.loads((AT / "data/cards.json").read_text(encoding="utf-8"))
CARDS, LDR = D["cards"], json.loads((AT / "data/ldr.json").read_text(encoding="utf-8"))
OUT = {"IB-016", "IB-025", "IB-035", "IB-043", "IB-086", "IB-165", "IB-171", "IB-208", "IB-221", "IB-248", "IB-289", "IB-290", "IB-356", "IB-374", "IB-383", "IB-425", "IB-444", "IB-491", "IB-501", "IB-503", "IB-529", "IB-538", "IB-611", "IB-615", "IB-616", "IB-652", "IB-717", "IB-719", "IB-745", "IB-746", "IB-760", "IB-768", "IB-824", "IB-850", "IB-877", "IB-958", "IB-998"}                     # left out, the licence is not clear
LICENCES = {"CC BY 2.0", "CC BY 4.0", "MIT, Copyright (c) 2023 Shin Kuboaki", "Public domain", "CC BY 4.0 for our drawing; the set design is the LEGO Group's"}


def sol(*args, cwd=None):
    r = subprocess.run([sys.executable, "-B", "-I", "-S", str(AT / "sol.py"), *map(str, args)], capture_output=True, text=True, cwd=cwd)
    assert "Traceback" not in r.stderr, r.stderr[-500:]
    return r


@pytest.fixture(scope="module")
def module():
    sys.path.insert(0, str(AT))
    try:
        import sol as m
    finally:
        sys.path.pop(0)
    return m


def test_the_number_of_cards_and_none_held_back():
    assert len(CARDS) == 984 and CARDS.keys() == LDR.keys() and not OUT & set(CARDS)
    assert all(f"{len(CARDS)} " in p.read_text(encoding="utf-8") for p in (AT / "START.md", AT / "SOURCES.md", KIT.parent / "collection.md"))


def test_every_card_is_whole():
    for ref, c in CARDS.items():
        assert c["ref"] == ref and c["name"] and c["trick"] and c["how"] and c["parts"] and c["use"] in D["uses"] and c["state"] in D["states"]
        assert c["tricks"] and set(c["tricks"]) <= set(D["tricks"]) and isinstance(c["doubt"], str), ref
        assert not {"img", "w", "h", "unit", "solo", "src", "seen", "sister"} & set(c), ref


def test_credit_on_every_card_and_every_text(module):
    listed = (AT / "SOURCES.md").read_text(encoding="utf-8")
    for ref, c in CARDS.items():
        s = c["source"]
        assert all(s[k] for k in ("title", "author", "licence", "link")) and s["licence"] in LICENCES and (s["link"].startswith("https://") or s["link"] == "none" and s["author"] in ("Our own model", "Our own drawing")), ref
        for text in (module.show(ref), module.ldr(ref)):
            ours = ["credit: Skridtvis, David Kokai, https://github.com/Skridtvis/skridtvis"] if s["author"].startswith("Our own") else []
            told = [x.removeprefix("0 // ").rstrip() for x in text.rstrip("\n").splitlines()]
            if "notice" in c:                                                                     # the licence text asks to go along: its own text ends the card
                assert told[-len(c["notice"]):] == c["notice"]
            end = told[:len(told) - len(c.get("notice", ()))][-5 - len(ours):]
            for line, k in zip(end, ("source: " + s["title"], "author: " + s["author"], "licence: " + s["licence"], "link: " + s["link"], *ours, "changed: "), strict=True):
                assert line.removeprefix("0 // ").startswith(k), (ref, line)
            assert ("doubt: " + (c["doubt"] or "none written down")) in text and module.state(c) in text
            assert c.get("changed", "") in end[-1] and c.get("confirmed", "") in text
        row = next(x for x in listed.splitlines() if x.startswith(f"| {ref} |"))
        assert all(s[k].replace("|", "/") in row for k in ("title", "author", "licence", "link")) and c.get("changed", "") in row, ref


def test_a_licence_that_asks_for_its_text_has_it_everywhere(module):
    asks = [r for r, c in CARDS.items() if c["source"]["licence"].startswith("MIT")]
    assert asks and asks == [r for r, c in CARDS.items() if "notice" in c]
    for ref in asks:
        for text in (module.show(ref), module.ldr(ref), (AT / "SOURCES.md").read_text(encoding="utf-8")):
            assert all(x in text for x in CARDS[ref]["notice"]) and "Permission is hereby granted" in text and "THE SOFTWARE IS PROVIDED" in text, ref


def test_nothing_is_called_tested_or_built_by_us(module):
    said = " ".join(D["states"].values()) + " ".join(c.get("confirmed", "") for c in CARDS.values())
    assert {c["confirmed"] for c in CARDS.values() if "confirmed" in c} == {"Hold confirmed by the judgment of David Kokai, builder at WE LOVE WHAT YOU BUILD; not proven by our program."}
    assert "Strength was not tested." in said and not re.search(r"\bis safe\b|\bwas built\b|\bwe tested\b|\bwe built\b", said, re.I)


def test_the_technique_named_on_a_card_is_there():
    cards = json.loads((KIT / "techniques/data/cards.json").read_text(encoding="utf-8"))
    assert {t for c in CARDS.values() for t in c.get("technique", ())} <= set(cards)


def test_every_part_number_is_in_the_library():
    lib = Path(os.environ.get("LDRAW_DIR") or Path.home() / "ldraw") / "parts"
    if not lib.is_dir():
        pytest.skip("needs the LDraw parts library")
    have = {p.name.lower() for p in lib.glob("*.dat")}
    drawn = {(ref, m) for ref, t in LDR.items() for m in re.findall(r"(\S+)\.dat$", t.lower(), re.M)}
    named = {(ref, p[1].lower()) for ref, c in CARDS.items() for p in c["parts"]}
    assert sorted((r, i) for r, i in drawn | named if i + ".dat" not in have) == [('IB-021', '1941'), ('IB-389', '75c06'), ('IB-405', '73590c02a'), ('IB-418', '92338'), ('IB-427', '73590c02a'), ('IB-435', '92338'), ('IB-455', '75c20'), ('IB-736', '73590c01a')]


def test_every_text_is_read_by_the_kit(module, tmp_path):
    import hands  # noqa: F401  it finds the kit
    from kit_read import read
    bad = {}
    for ref in CARDS:
        f = tmp_path / f"{ref}.ldr"
        f.write_text(module.ldr(ref), encoding="utf-8")
        m, lost = read(str(f))
        if lost or len(list(m.flattened_placements)) != len(re.findall(r"^1 ", LDR[ref], re.M)):
            bad[ref] = dict(lost)
    assert bad == {'IB-015': {"part the kit does not know: '50990bp02'": 1}, 'IB-021': {"part the kit does not know: '1941'": 1}, 'IB-250': {"part the kit does not know: '44375bp09'": 1}, 'IB-253': {"part the kit does not know: '7324'": 1}, 'IB-427': {"a matrix that is not a rotation, '755.dat'": 2, "a matrix that is not a rotation, '756.dat'": 96}, 'IB-455': {"a matrix that is not a rotation, '76279.dat'": 1}}


@pytest.mark.parametrize("args, says", [
    ([], "python3 kit/solutions/sol.py find"), (["kinds"], "U06"), (["find", "tap on a sink"], "IB-642"), (["find", "4599b"], "IB-"), (["find", "--use", "U05", "-n", "3"], "IB-"),
    (["find", "lamp", "--use", "lamps"], "IB-"), (["find", "hinge", "--trick", "T06"], "IB-"), (["find"], "Say what the thing is"), (["show", "642"], "IB-642"), (["show", "IB-1"], "IB-001"),
    (["ldr", "642"], "0 // licence: "), (["ldr", "642", "--zero", "1"], " 0 0 0 "), (["find", "zzgrblx"], "NO GOOD MATCH, and nothing near"), (["find", "--help"], "ONE sheet"), (["find", "лампа"], "Search in English"), (["find", "a café table"], "caf"),
    (["find", "saucepan"], "ONE PART may do it: 4529"), (["show", "21"], "not drawn: 1941 is not in the LDraw library"), (["ldr", "21"], "0 // not drawn: 1941"), (["show", "63"], "check: our own check sees"), (["find", "99999x"], "no solution here uses")])
def test_it_runs_in_a_bare_python(args, says):
    r = sol(*args)
    assert says in r.stdout and r.returncode == 0, r.stdout[:300] + r.stderr


@pytest.mark.parametrize("args, says", [(["show", "208"], "no solution"), (["show"], "needs a number"), (["ldr", "642", "--zero", "99"], "--zero"), (["find", "x", "--colour", "red"], "no option"),
                                        (["find", "x", "-n"], "needs a number"), (["build"], "no command"), (["see", "642"], "Take the kit's own: ~/.build-with-bricks/python"), (["ldr", "642", "/"], "is a folder"), (["ldr", "642", "/no/such/place/a.ldr"], "no folder"), (["find", "lamp", "--use", "zebra"], "no kind")])
def test_a_wrong_call_gets_one_plain_sentence(args, says):
    r = sol(*args)
    assert says in r.stderr + r.stdout and r.returncode == 1 and len((r.stderr + r.stdout).splitlines()) == 1


def test_a_file_is_written_once_and_never_over_another(tmp_path):
    f = tmp_path / "a.ldr"
    assert sol("ldr", 1, f).returncode == 0 and sol("ldr", 1, f).returncode == 0
    f.write_text("mine")
    r = sol("ldr", 1, f)
    assert r.returncode == 1 and "other content" in r.stderr + r.stdout and f.read_text() == "mine"


def test_a_card_goes_into_a_standing_model(module, tmp_path):
    """The way START.md shows: --zero, then include. The chosen part's zero lands where it was sent, and no part is lost."""
    import hands  # noqa: F401  it finds the kit
    from slicekit import Slice
    f = tmp_path / "gull.ldr"
    f.write_text(module.ldr(1, zero=1), encoding="utf-8")
    r = Slice("t")
    r.put("3031", "green", 0, 0, 0)
    r.include(str(f), 4, 2, 6)
    r.include(str(f), 4, 2, 6, hinge=((0, 0, 0), (0, 0, 1), 90))
    got = [p for p in r.m.flattened_placements if p.content.ldraw_id == "6019"]
    assert len(got) == 2 and len(list(r.m.flattened_placements)) == 1 + 2 * LDR["IB-001"].count(".dat")
    import slicekit
    for p in got:
        assert [round(float(v), 3) for v in slicekit._pos(p.pose.translation)] == [4, 2, 2]                 # studs, studs, bricks: 6 plates up


ASKED = [("tap on a sink", "642 663"), ("exhaust pipe", "518 522 526 556 572 550 578 517 591 555 67 68 64"), ("palm tree", "22 237 240 257 275 286 287"), ("flower pot", "224 261 298 273 281"),
         ("snowflake", "887"), ("toilet", "76 649"), ("butterfly", "439"), ("coffee machine", "680 747"), ("wrought iron gate", "837 840"), ("candle holder", "307 319")]


@pytest.mark.parametrize("words, good", ASKED)
def test_an_everyday_question_finds_the_thing(module, words, good):
    first = [h[2] for h in module.rank(words)[0][:3]]
    assert {f"IB-{int(n):03d}" for n in good.split()} & set(first), first


def test_size_and_number_of_parts_stand_on_every_line_and_every_card(module):
    for q in ("tap on a sink", "office chair", "bread loaf"):
        rows = [x for x in module.find(q) if re.match(r"(\d+\.|-) IB-", x)]
        assert rows and all(re.search(r"\([\d.]+ x [\d.]+ x [\d.]+ studs, \d+ parts?(, off the grid)?; (needs: [a-z' ]+|stands by itself)\)", x) for x in rows)
    for ref, c in CARDS.items():
        n = LDR[ref].count(".dat")
        assert len(c["size"]) == 3 and all(v > 0 for v in c["size"]) and f"{n} part" in module.size(c) and f"size: {module.size(c)}" in module.show(ref)
        assert len(c["rows"]) == len(c["parts"]) and all(not k or len(k) == p[0] and max(k) <= n for k, p in zip(c["rows"], c["parts"])), ref
        assert c["view"][2] in (0, 90, 180, 270) and -45 <= c["view"][1] <= 45


def test_the_file_message_counts_parts_only(tmp_path):
    assert "a.ldr written: 15 parts." in sol("ldr", 10, tmp_path / "a.ldr").stdout          # its text has a head line too


def test_a_thing_that_is_only_our_idea_is_said_so_and_never_first(module):
    for q in ("teapot", "fireplace", "traffic light", "bread loaf", "waterfall", "stove"):
        out = module.find(q)
        head = [i for i, x in enumerate(out) if x.startswith("NO GOOD MATCH")]
        assert head and not any(re.match(r"\d+\. IB-", x) for x in out) and sum(x.startswith("- IB-") for x in out) <= 3 and all(i > head[0] for i, x in enumerate(out) if x.startswith("- IB-")), q
    assert any("[only our own idea: could also be " in x for x in module.find("bread loaf"))
    for q in ("umbrella", "seaweed", "telephone", "tap", "moustache"):
        ideas = [("only our own idea" in x) for x in module.find(q, 9) if re.match(r"\d+\. IB-", x)]
        assert ideas and not ideas[0] and ideas == sorted(ideas), q


@pytest.mark.parametrize("words, number", [("saucepan", "4529"), ("cat", "11602"), ("tap", "4599b"), ("apple", "33051"), ("wine glass", "33061"), ("teapot", "23986"), ("cooking pot", "98374"), ("bread loaf", ""), ("traffic light", ""), ("street lamp", "")])
def test_a_single_part_that_is_the_thing_is_named(module, words, number):
    said = [x for x in module.find(words) if x.startswith("ONE PART")]
    assert [x.split()[5] for x in said] == ([number] if number else []) or words == "bread loaf", said


def test_every_single_part_is_known_to_the_kit():
    import hands  # noqa: F401  it finds the kit
    from bricklayer.ldraw import partdata
    assert {p[0] for p in json.loads((AT / "data/single-parts.json").read_text(encoding="utf-8"))} <= set(partdata.part_ids())


# ---------------------------------------------------------------- the sheet
def drawing(*args, cwd=None, env=None):
    if not (Path(os.environ.get("LDRAW_DIR") or Path.home() / "ldraw") / "LDConfig.ldr").is_file():
        pytest.skip("needs the LDraw parts library")
    r = subprocess.run([sys.executable, "-B", str(AT / "sol.py"), "see", *map(str, args)], capture_output=True, text=True, cwd=cwd, env=env)
    assert "Traceback" not in r.stderr, r.stderr[-600:]
    return r


def test_see_draws_one_sheet_at_one_scale(tmp_path):
    from PIL import Image
    r = drawing("tap", "on", "a", "sink", cwd=tmp_path)
    assert r.returncode == 0 and "(6 drawn)" in r.stdout and [p.name for p in tmp_path.iterdir()] == ["solutions-tap-on-a-sink.png"], r.stdout + r.stderr
    im = Image.open(tmp_path / "solutions-tap-on-a-sink.png").convert("RGB")
    assert 700 <= im.width <= 1520 and im.height <= 1400 and len(im.getcolors(10 ** 7)) > 200
    r = drawing("642", "379", "-o", tmp_path / "two.png")
    assert "IB-642" in r.stdout and "IB-379" in r.stdout and "(2 drawn)" in r.stdout and (tmp_path / "two.png").is_file()


def test_a_card_that_cannot_be_drawn_gets_an_empty_field_with_the_reason(tmp_path):
    lib = tmp_path / "ldraw"                                                                 # a library without any part
    (lib / "parts").mkdir(parents=True)
    (lib / "LDConfig.ldr").write_text((Path(os.environ.get("LDRAW_DIR") or Path.home() / "ldraw") / "LDConfig.ldr").read_text(errors="replace"))
    r = drawing("480", "1", "-o", tmp_path / "a.png", env={**os.environ, "LDRAW_DIR": str(lib), "KIT_CACHE": str(tmp_path / "cache")})
    assert r.returncode == 0 and (tmp_path / "a.png").is_file() and "(0 drawn)" in r.stdout and r.stdout.count("NOT DRAWN IB-") == 2, r.stdout + r.stderr
    r = drawing("480", "-o", tmp_path / "b.png", env={**os.environ, "LDRAW_DIR": str(tmp_path / "nowhere")})
    assert r.returncode == 1 and len((r.stdout + r.stderr).splitlines()) == 1 and "no LDraw parts library" in r.stdout + r.stderr


def test_see_says_when_nothing_fits_and_never_takes_a_wrong_name(tmp_path):
    r = drawing("zzgrblx", cwd=tmp_path)
    assert "NO GOOD MATCH" in r.stdout and not list(tmp_path.iterdir())
    r = drawing("642", "-o", tmp_path / "a.txt")
    assert r.returncode == 1 and ".png" in r.stdout + r.stderr


def test_see_makes_the_folder_for_its_sheet(tmp_path):
    r = drawing("642", "-o", tmp_path / "new" / "deep" / "a.png")
    assert r.returncode == 0 and (tmp_path / "new/deep/a.png").is_file()
    (tmp_path / "file").write_text("x")
    r = drawing("642", "-o", tmp_path / "file" / "a.png")
    assert r.returncode == 1 and "cannot be made" in r.stdout + r.stderr and len((r.stdout + r.stderr).splitlines()) == 1


# ---------------------------------------------------------------- what it needs, off the grid, no joint
def test_what_a_card_needs_agrees_with_what_it_was_joined_to(module):
    """A card says "a stud below" only where a hole of its own met a stud, "a clip" only where its bar was joined, "not known" and "stands by itself" only where nothing is on record."""
    own = {"stud below": "stud hole", "studs below": "stud hole", "on a side face": "stud hole", "on a slant": "stud hole", "needs: a clip": "bar", "a hole for its bar": "bar", "needs: an axle hole": "axle", "pressed onto its": "stud"}
    for ref, c in CARDS.items():
        said = module.needs(c); held = {h[1] for h in c.get("hold", [])}
        assert said == "stands by itself" or said.startswith("needs: "), ref
        assert (said in ("stands by itself", "needs: not known")) == (not held), (ref, said, held)
        for words, joint in own.items():
            if words in said and not (joint == "axle" and "bar" in held) and not (joint == "stud hole" and "joint" in held):
                assert joint in held, (ref, said, held)
        assert said in module.show(ref).splitlines() or c["needs"] == "not known" and "needs: not known (the source does not say)" in module.show(ref)
    assert [CARDS[r]["needs"] for r in ("IB-077", "IB-250", "IB-642")] == ["studs below", "an axle hole", "a part pressed onto its side stud"]


def test_off_the_grid_is_said_in_find_and_show(module):
    off = [r for r, c in CARDS.items() if not c["base"]]
    assert len(off) == 219 and all(("off the grid" in module.size(c)) == (r in off) for r, c in CARDS.items())
    assert any("off the grid; " in x for x in module.find("door handle"))


def test_find_ends_with_see_for_exactly_these_hits(module):
    for q in ("tap on a sink", "teapot", "4599", "garden hose"):
        out = module.find(q)
        assert out[-1].endswith(" kit/solutions/sol.py see " + " ".join(m[1].lstrip("0") for x in out if (m := re.match(r"(?:\d+\.|-) IB-(\d+)", x)))) and "Do not judge them by these words" in out[-1], q
    assert "see " in module.find(use="U05")[-1]


def test_a_ready_part_without_a_joint_is_said(module):
    import checks  # noqa: F401  it brings the kit's own joints
    from bricklayer import Color, Element
    from known_joints import known
    parts = json.loads((AT / "data/single-parts.json").read_text(encoding="utf-8"))
    assert all((bool(list(Element(p[0], Color.WHITE).connectors)) or known.holds(p[0])) == bool(p[3]) for p in parts) and sum(not p[3] for p in parts) > 20
    for q, none in (("apple", True), ("teapot", False), ("saucepan", False)):
        assert ("knows no joint" in next(x for x in module.find(q) if x.startswith("ONE PART"))) == none, q
    r = subprocess.run([sys.executable, "-B", str(AT.parent / "tools/part.py"), "33051", "23986"], capture_output=True, text=True)
    a, b = r.stdout.splitlines()
    assert "the kit knows no joint for it" in a and "no joint" not in b
    r = subprocess.run([sys.executable, "-B", str(AT.parent / "tools/part.py"), "apple"], capture_output=True, text=True)
    assert any("33051:" in x and "the kit knows no joint for it" in x for x in r.stdout.splitlines())


# ---------------------------------------------------------------- place
@pytest.fixture()
def model():
    import hands  # noqa: F401  it finds the kit
    from slicekit import Slice
    return Slice("t")


@pytest.mark.parametrize("quarter", range(4))
def test_every_card_is_placed_exactly_as_its_text_has_it(module, quarter):
    """All cards, one facing each run: the text turned by quarter turns and moved, nothing else; the corner of the part it stands by at `at`; the side the sheet shows looks the way asked."""
    import math
    import hands  # noqa: F401  it finds the kit
    import numpy as np
    import robot
    import slicekit as sk
    facing = module.FACING[quarter]
    bad = []
    for ref, c in CARDS.items():
        r = sk.Slice("t")
        names = module.place(r, ref, at=(4, -3, 5), facing=facing, quiet=True)
        kept = [x.split() for k, x in enumerate(module._rows(c), 1) if str(k) not in c.get("unread", {})]
        want = np.array([[float(v) for v in t[2:14]] for t in kept])
        got = np.array([[float(v) for v in robot._line(r.m.named(x)).split()[2:14]] for x in names])
        a = math.radians(c["view"][2] + 90 * quarter)
        co, si = round(math.cos(a)), round(math.sin(a))
        S = np.array([[co, 0, -si], [0, 1, 0], [si, 0, co]], float)                          # LDraw: x, y down, z away
        look = S @ np.array([-math.sin(math.radians(c["view"][2])), 0, -math.cos(math.radians(c["view"][2]))])
        ok = len(want) == len(got) and np.abs((got[:, :3] - got[0, :3]) - (want[:, :3] - want[0, :3]) @ S.T).max() < .04 and np.abs(got[:, 3:].reshape(-1, 3, 3) - S @ want[:, 3:].reshape(-1, 3, 3)).max() < 5e-4
        ok = ok and np.abs(look - {"front": (0, 0, -1), "right": (1, 0, 0), "back": (0, 0, 1), "left": (-1, 0, 0)}[facing]).max() < 1e-6
        if ok and c["base"] and c["base"][1] == "stands":
            p = r.m.named(f"{ref}.{c['base'][0]}")
            if float(p.content.alignment_box[1].z) - float(p.content.alignment_box[0].z) > .1:
                corner = np.array(sk._corner([[float(v) for v in w] for w in p.pose.rotation.entries], sk.body(p.content))) + np.array(sk._pos(p.pose.translation))
                ok = np.abs(corner - (4, -3, 2)).max() < .01
        if not ok:
            bad.append(ref)
    assert not bad


def test_place_refuses_what_hits_and_leaves_nothing_behind(module, model, capsys):
    model.put("3031", "green", 0, 0, 0, name="floor")
    model.put("3005", "red", 1, 1, 1, name="post")
    before = set(model.m.names)
    with pytest.raises(ValueError, match=r"IB-358 does not fit at \(1, 1, 1\), facing front: part \d+ \(\w+\) hits your post.*Nothing placed"):
        module.place(model, 358, at=(1, 1, 1))
    assert set(model.m.names) == before
    names = module.place(model, 358, at=(2, 2, 1), facing="left")
    said = capsys.readouterr().out
    assert len(names) == 5 and "It holds to your model" in said and "was joined to it by: part 3's stud hole" in said
    again = module.place(model, 358, at=(9, 9, 1), quiet=True)
    assert not set(names) & set(again)


def test_place_changes_colours_and_leaves_parts_out(module, model):
    names = module.place(model, 358, at=(0, 0, 0), col={"lime": "red", 3: "blue"}, skip=[5], quiet=True)
    tones = {n.rsplit(".", 1)[1]: model.m.named(n).content.color.name.lower() for n in names}
    assert "5" not in tones and tones["3"] == "blue" and "lime" not in tones.values() and "red" in {**tones, "x": "red"}.values()
    for wrong in (dict(skip=[99]), dict(col={"pink": "red"}), dict(facing="up"), dict(at=(1, 2))):
        with pytest.raises(ValueError):
            module.place(model, 358, **{"at": (20, 0, 0), **wrong})
    assert len(model.m.names) == len(names)


def test_place_names_what_the_kit_cannot_read_and_what_is_off_the_grid(module, model, capsys):
    module.place(model, 21)
    assert "NOT PLACED, the kit cannot read it: part" in capsys.readouterr().out
    off = next(r for r, c in CARDS.items() if not c["base"])
    module.place(model, off, at=(50, 0, 0))
    assert "does not sit on the grid" in capsys.readouterr().out


# ---------------------------------------------------------------- what our own check says
def test_the_check_line_says_what_the_kits_own_check_finds(module, tmp_path):
    """The cards that have the line, and as many that do not: the line is there exactly where checks.py finds a loose part or an overlap on a card that says "checked"."""
    import random
    import hands  # noqa: F401  it finds the kit
    import checks
    with_, without = [r for r, c in CARDS.items() if "check" in c], [r for r, c in CARDS.items() if "check" not in c and c["state"] == "checked"]
    assert len(with_) == 41 and all(CARDS[r]["state"] == "checked" for r in with_) and "may still find something" in D["states"]["checked"]
    wrong = []
    for ref in with_ + random.Random(7).sample(without, 90):
        f = tmp_path / "a.ldr"
        f.write_text(module.ldr(ref), encoding="utf-8")
        found = any(x["rule"] in ("K-FLOAT", "K-REST", "K-COLLIDE") for x in checks.run(str(f))[0])
        if found != ("check" in CARDS[ref]) or found and f"check: {CARDS[ref]['check']}" not in module.show(ref):
            wrong.append(ref)
    assert not wrong, wrong
    assert all(re.search(r"^our own check .*; the source sees: \S", CARDS[r]["check"]) for r in with_)     # each has a joint the source named, or what it found where two parts meet
