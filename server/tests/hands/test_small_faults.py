"""Faults a stranger met on his first model: a part in the middle of a single top stud, a part that reaches below the height given,
the kit's last line, and the name of a picture's file."""
import io
import json
import shutil
import subprocess
import sys

import pytest
from PIL import Image

from check import check
from hands import Draft
from kit_path import KIT

import robot as kit  # noqa: E402  (hands finds the kit)


# ---------------------------------------------------------------- stack in the middle
def stacked(part, on, **more):
    d = Draft()
    out = d.run([{"op": "put", "part": on, "at": [0, 0, 0], "name": "host"}, {"op": "stack", "part": part, "on": "host", "center": True, "name": "top", **more}])
    return d, out["results"][1]


def middle(d, name):
    p = d.r.m.named(name)
    return round(float(p.center.x), 3), round(float(p.center.y), 3)


# one stud in the middle of an even footprint; and an odd part under an even one, on the long side too
@pytest.mark.parametrize("part, on", [("4589", "98100"), ("6141", "3942c"), ("6141", "98100"), ("3062b", "3942c"), ("4589", "30151b"), ("3024", "87580"),
                                      ("3005", "3794b"), ("98100", "3960"), ("3024", "15573")])
def test_stack_in_the_middle_takes_the_stud_there(part, on):
    d, got = stacked(part, on)
    assert got["ok"], got
    assert middle(d, "top") == middle(d, "host")
    v = check(d.ldr())
    assert v["overlaps"] == 0 and v["groups"]["count"] == 1


@pytest.mark.parametrize("turns", [1, 2, 3])
def test_stack_in_the_middle_of_a_turned_host(turns):
    d = Draft()
    out = d.run([{"op": "put", "part": "3794b", "at": [2, 3, 0], "rot": turns, "name": "host"}, {"op": "stack", "part": "3024", "on": "host", "center": True, "rot": turns, "name": "top"}])
    assert out["ok"] and middle(d, "top") == middle(d, "host")


def test_attach_and_stack_give_the_same_place():
    d, _ = stacked("4589", "98100")
    e = Draft()
    assert e.run([{"op": "put", "part": "98100", "at": [0, 0, 0], "name": "host"}, {"op": "attach", "part": "4589", "on": "host", "near": [1, 1, 4.75], "aim": {"up": [0, 0, 1]}, "name": "top"}])["ok"]
    a, b = d.r.m.named("top"), e.r.m.named("top")
    assert all(abs(float(getattr(a.center, k)) - float(getattr(b.center, k))) < 1e-6 for k in "xyz")


@pytest.mark.parametrize("part, on, at", [("3005", "3001", (1.5, .5)), ("3024", "3022", (.5, .5)), ("3001", "3001", (2, 1)), ("3003", "3001", (2, 1)), ("3004", "3001", (2, .5))])
def test_where_no_stud_is_in_the_middle_it_is_as_before(part, on, at):
    d, got = stacked(part, on)
    assert got["ok"] and middle(d, "top") == at


def test_stack_in_the_middle_still_refuses_what_joins_nothing():
    d, got = stacked("3024", "3068b")
    assert not got["ok"] and "touches no connector" in got["error"] and list(d.r.m.names) == ["host"]
    d, got = stacked("4589", "98100", dx=1)
    assert not got["ok"] and list(d.r.m.names) == ["host"]


# ---------------------------------------------------------------- put: a part that reaches below the height given
@pytest.mark.parametrize("op", ["put", "base"])
def test_put_says_how_far_a_part_reaches_below(op):
    out = Draft().run([{"op": op, "part": "32803", "at": [0, 0, 3], "name": "a"}])
    assert out["ok"] and out["log"][0].endswith("; it reaches 1 plate below that, down to h 2")
    d = Draft()
    d.run([{"op": op, "part": "32803", "at": [0, 0, 3], "name": "a"}])
    assert abs(kit._kit(d.r.m.named("a").bounding_box[0])[2] - 2) < .02
    # its studs are on the grid at that height, so the place is right: a plate goes on the lower ones and on the upper ones
    assert sorted({kit._kit(c.position)[2] for c in d.r.m.named("a").connectors if c.type.name == "open_stud"}) == [3, 4]


@pytest.mark.parametrize("part", ["3001", "3024", "3068b", "3040b", "3665", "87087", "98100", "11203"])
def test_put_says_nothing_of_a_part_that_stands_at_the_height_given(part):
    out = Draft().run([{"op": "put", "part": part, "at": [0, 0, 3], "name": "a"}, {"op": "put", "part": part, "at": [9.5, 0, 3], "name": "b"}])
    assert out["ok"] and not any("below" in l for l in out["log"])


# ---------------------------------------------------------------- the last line of checks.py
def checks(tmp_path, text, *more):
    f = tmp_path / "m.ldr"
    f.write_text(text)
    r = subprocess.run([sys.executable, str(KIT / "tools/checks.py"), str(f), "--skip", "K-SEE,K-GAP", *more], capture_output=True, text=True)
    return r.returncode, r.stdout.rstrip().splitlines()


def line(part, x=0, y=0, z=0):
    return f"1 4 {x} {y} {z} 1 0 0 0 1 0 0 0 1 {part}.dat\n"


SOUND = line("3001") + line("3001", 0, -24) + line("6141", -30, -32, -10) + line("3005", 30, -48, 10)


def test_the_last_line_of_a_sound_model_says_pass(tmp_path):
    code, out = checks(tmp_path, SOUND)
    assert code == 0 and out[-1].startswith("PASS: ") and "to look at" in out[-1]
    assert not any("findings open" in l for l in out)


def test_the_last_line_of_a_bad_model_says_fail_and_which(tmp_path):
    code, out = checks(tmp_path, SOUND + line("3001", 5, -24))
    assert code == 1 and out[-1].startswith("FAIL: ")
    named = [w for w in out[-1].replace(",", " ").replace(".", " ").split() if w[0] == "F" and w[1:].isdigit()]
    rows = [l.split() for l in out if l.split()[:1] and l.split()[0] in named]
    assert named and all(r[1] in ("P0", "P1") for r in rows) and " 0 " not in out[-1]


def test_the_last_line_of_a_file_without_parts_and_of_a_part_of_the_rules(tmp_path):
    code, out = checks(tmp_path, "0 nothing\n")
    assert code == 1 and out[-1].startswith("FAIL: ") and "Nothing was checked" in out[-1]
    r = subprocess.run([sys.executable, str(KIT / "tools/checks.py"), str(tmp_path / "none.ldr")], capture_output=True, text=True)
    assert r.returncode == 2 and r.stdout == "" and r.stderr.startswith("FAIL: cannot open ") and "Nothing was checked" in r.stderr
    code, out = checks(tmp_path, SOUND + line("3001", 400), "--only", "K-COLLIDE")
    assert code == 0 and out[-1].startswith("PASS: ") and "only some of the rules" in out[-1]
    code, out = checks(tmp_path, SOUND, "--brought")
    assert code == 0 and out[-1].startswith("PASS: ")


@pytest.mark.parametrize("text", [SOUND, SOUND + line("3001", 5, -24), SOUND + line("3001", 400), "0 nothing\n", line("3001") + line("nosuchpart", 0, -24)])
def test_the_last_line_and_the_exit_code_say_the_same(tmp_path, text):
    for more in ((), ("--brought",), ("--full",)):
        code, out = checks(tmp_path, text, *more)
        assert out[-1].startswith("FAIL: " if code else "PASS: "), out[-1]


# ---------------------------------------------------------------- hands.py picture
FAKE = '''
import base64, json
class HandsError(Exception): pass
class Hands:
    def __init__(self, *a, **k): self.draft, self.steps, self.parts = "d_x", 1, 1
    def steps_now(self): return self.steps
    def look(self, tool, args):
        open("asked", "a").write(tool + "\\n")
        return "ok", "1 part.", open("picture-here", "rb").read()
'''


@pytest.fixture
def command(tmp_path):
    """hands.py beside a client that answers every picture with the bytes of one file."""
    shutil.copy(KIT / "hands" / "hands.py", tmp_path)
    (tmp_path / "hands_client.py").write_text(FAKE)
    (tmp_path / "m.hands.json").write_text(json.dumps({"draft": "d_x", "steps": 1, "parts": 1, "sent": False}))

    def run(kind, name, pillow=True):
        b = io.BytesIO()
        Image.new("RGB", (8, 8), "red").save(b, kind)
        (tmp_path / "picture-here").write_bytes(b.getvalue())
        block = "" if pillow else "import sys; sys.modules['PIL'] = None; "
        code = f"{block}import sys, runpy; sys.argv = ['hands.py', 'm', 'picture', 'iso', {name!r}]; sys.path.insert(0, '.'); runpy.run_path('hands.py', run_name='__main__')"
        r = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, capture_output=True, text=True)
        there = {p.name for p in tmp_path.glob("x*")}
        for p in tmp_path.glob("x*"):
            kept = Image.open(p).format
            p.unlink()
        return r.returncode, r.stdout + r.stderr, {n: kept for n in there}
    run.asked = tmp_path / "asked"
    return run


@pytest.mark.parametrize("sent", ["PNG", "JPEG"])
@pytest.mark.parametrize("name, kind", [("x.png", "PNG"), ("x.PNG", "PNG"), ("x.jpg", "JPEG"), ("x.jpeg", "JPEG")])
def test_a_picture_gets_the_name_and_the_kind_that_were_asked(command, sent, name, kind):
    code, said, there = command(sent, name)
    assert code == 0 and there == {name: kind} and name in said


@pytest.mark.parametrize("sent, name, other", [("JPEG", "x.png", "x.jpg"), ("PNG", "x.jpg", "x.png")])
def test_without_pillow_a_name_it_cannot_keep_is_refused_in_words(command, sent, name, other):
    code, said, there = command(sent, name, pillow=False)
    assert code == 1 and there == {} and other in said and "Nothing was written" in said and "Traceback" not in said
    assert command(sent, other, pillow=False)[::2] == (0, {other: sent})


def test_a_name_without_an_ending_gets_the_one_that_fits_and_another_ending_is_refused_before_the_call(command):
    code, said, there = command("JPEG", "x")
    assert code == 0 and there == {"x.jpg": "JPEG"} and "x.jpg" in said
    asked = command.asked.read_text()
    code, said, there = command("JPEG", "x.gif")
    assert code == 1 and there == {} and ".png or .jpg" in said and command.asked.read_text() == asked


# ---------------------------------------------------------------- one form for every command
def test_every_command_in_the_kit_names_a_python_that_is_there():
    """A Mac may have no `python`. What needs the install is started with ~/.build-with-bricks/python, the three that need none with python3; of tech.py
    `code` needs it, of sol.py `see`. INSTALL.md says what holds before the install and by hand. In the package the skill's own pages are read too."""
    import re
    plain, told = [], []
    pages = [p for p in KIT.parent.rglob("*.md") if KIT not in p.parents] if (KIT.parent / "SKILL.md").is_file() else []
    for f in sorted([*KIT.rglob("*"), *pages]):
        if f.suffix not in (".py", ".md", ".json") or f.name in ("INSTALL.md", "ORIGIN.md"):
            continue
        for n, l in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            plain += [f"{f.relative_to(KIT.parent)}:{n}" for _ in re.finditer(r"(?<![\w./-])python (?=\S*(?:\.py|%s))", l)]
            told += [(m[1], m[2], m[3], f.name) for m in re.finditer(r"(\S*python3?) (?:\S*/)?(\w+\.py)\b(?: (\w+))?", l) if m[1].lstrip("'`(\"") in ("python3", "~/.build-with-bricks/python")]
    assert plain == [] and len(told) > 50
    free = {"hands.py", "acard.py", "tech.py", "sol.py", "install.py"}
    before = {("doctor.py", "connect.md")}                          # a chat app without the install asks what is missing
    wrong = [t for t in told if ("python3" in t[0]) != (t[1] in free and t[1:3] not in (("tech.py", "code"), ("sol.py", "see"))) and t[1:4:2] not in before]
    assert wrong == [] and {t[0] for t in told if t[1:3] == ("tech.py", "code")} == {"~/.build-with-bricks/python"}


def bare(cwd, script, *args, **env):
    """A program of the kit in a Python that has nothing but itself: no numpy, no SDK, no Pillow."""
    import os
    return subprocess.run([sys.executable, "-B", "-I", "-S", str(KIT / script), *args], capture_output=True, text=True, cwd=cwd, env={**os.environ, **env})


NAME = "bracket-leaf-half-plate"


@pytest.mark.parametrize("script, args, says", [
    ("techniques/tech.py", [], "python3 tech.py show"), ("techniques/tech.py", ["intents"], ","),
    *(("techniques/tech.py", ["find", "a door that stands open", *o], "<-") for o in ([], ["--part", "4070"], ["--ldu", "4"], ["--scale", "micro"], ["--placeable"], ["-n", "3"])),
    *(("techniques/tech.py", ["show", NAME, *o], NAME) for o in ([], ["--at", "1", "2", "3"], ["--turn", "1"], ["--up", "front"], ["--up", "down", "--front", "left"], ["--mirror"], ["--all"],
                                                                 ["--at", "1", "2", "3", "--up", "right", "--front", "up", "--mirror", "--all"])),
    ("techniques/tech.py", ["show", "4070"], "4070"),
    ("abstraction/acard.py", ["help"], "acard.py find WORDS"), ("abstraction/acard.py", ["find", "dog"], "Dogs"), ("abstraction/acard.py", ["tree"], "40"),
    ("abstraction/acard.py", ["tree", "40"], "40"), ("abstraction/acard.py", ["limits"], "catalogue"),
    *(("abstraction/acard.py", ["40.10.20", *o], "Dogs") for o in (["--parts", "2500"], ["--size", "150 to 499", "--kind", "k2"], ["--parts", "320", "--full"], ["--parts", "320", "--more", "--json"])),
    ("hands/hands.py", [], "python3 hands.py NAME new")])
def test_what_needs_no_install_runs_in_a_bare_python(tmp_path, script, args, says):
    r = bare(tmp_path, script, *args)
    assert says in r.stdout + r.stderr and "Traceback" not in r.stderr, r.stderr[-300:]


def test_code_in_a_python_without_the_kit_says_which_python_to_take(tmp_path):
    r = bare(tmp_path, "techniques/tech.py", "code", NAME)
    said = (r.stdout + r.stderr).strip()
    assert r.returncode == 1 and "Traceback" not in said and len(said.splitlines()) == 1 and "~/.build-with-bricks/python tech.py code" in said and "numpy" in said


def test_show_turns_a_layout_as_the_kit_does():
    import slicekit
    sys.path.insert(0, str(KIT / "techniques"))
    try:
        import tech
    finally:
        sys.path.pop(0)
    ways = [*slicekit.DIRS, (1, 2, 3), (0, -.5, .2), (0, 0, 0)]

    def answer(fn, *a):
        try:
            return fn(*a)
        except ValueError as e:
            return str(e)
    assert tech.DIRS == slicekit.DIRS and all(answer(tech._rot_from, u, f) == answer(slicekit.rot_from, u, f) for u in ways for f in ways)
