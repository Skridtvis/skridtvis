import io
import os
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from conftest import CACHE, LDRAW, ROOT

os.environ["LDRAW_DIR"], os.environ["KIT_CACHE"] = LDRAW, CACHE
from kit_path import KIT  # noqa: E402
from pictures import MAX_BYTES, VIEWS, draw  # noqa: E402

BRICK = "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"


def image(p):
    return np.asarray(Image.open(io.BytesIO(p["data"])).convert("RGB")).astype(int)


def share(im, colour):
    """Which part of the picture is mostly red, green or blue."""
    k = "rgb".index(colour)
    other = np.delete(im, k, axis=2).max(axis=2)
    return (im[:, :, k] > other + 60).mean()


@pytest.mark.parametrize("view", VIEWS)
def test_every_view_shows_the_model(view):
    p = draw(BRICK, view, 400)
    im = image(p)
    assert im.shape == (400, 400, 3) and p["parts"] == 1
    assert share(im, "r") > 0.1


def test_front_back_left_right_top():
    # a red 2 x 4 in the middle; in kit words: green at the front (-y), blue at the right (+x), both low
    def side(view):
        im = image(draw(BRICK + "1 2 0 0 -40 1 0 0 0 1 0 0 0 1 3001.dat\n" + "1 1 80 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n", view, 300))
        xs = np.nonzero((im[:, :, 2] > im[:, :, 0] + 60).any(axis=0))[0]
        return share(im, "g"), (xs.mean() if len(xs) else None)
    front, back, top = side("front"), side("back"), side("top")
    assert front[0] > 3 * back[0]           # green stands in front
    assert front[1] > 150 > back[1]            # +x is on the right from the front
    assert top[1] > 150
    im = image(draw(BRICK + "1 2 0 0 -40 1 0 0 0 1 0 0 0 1 3001.dat\n", "top", 300))
    ys = np.nonzero((im[:, :, 1] > im[:, :, 0] + 60).any(axis=1))[0]
    assert ys.mean() > 150                     # the front is at the bottom of the top view


def test_submodels_and_the_colour_they_hand_down():
    text = "0 FILE main.ldr\n1 1 0 0 0 1 0 0 0 1 0 0 0 1 sub.ldr\n0 FILE sub.ldr\n1 16 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
    assert share(image(draw(text, "iso", 300)), "b") > 0.1


def test_a_direct_colour():
    assert share(image(draw(BRICK.replace("1 4 ", "1 0x2FF0000 "), "iso", 300)), "r") > 0.1


def test_parts_far_apart_do_not_ask_for_a_huge_picture():
    far = BRICK + "1 4 900000 0 900000 1 0 0 0 1 0 0 0 1 3001.dat\n"
    assert image(draw(far, "iso_left", 300)).shape == (300, 300, 3)
    with pytest.raises(ValueError, match="far apart"):
        draw(far, "iso", 300)


@pytest.mark.parametrize("bad", ["../../../../etc/passwd", "/etc/passwd", "a;touch x.dat", "$(id).dat", "nosuchpart.dat"])
def test_part_names_that_are_not_parts_are_left_out(bad):
    p = draw(BRICK + f"1 4 0 0 0 1 0 0 0 1 0 0 0 1 {bad}\n", "iso", 300)
    assert p["parts"] == 1 and p["left_out"] == 1


def test_nothing_to_draw():
    with pytest.raises(ValueError):
        draw("0 only a comment\n", "iso", 300)


def test_small_enough_to_send():
    text = (ROOT / "tests/check/models/rooster.ldr").read_text()
    p = draw(text, "iso", 1024)
    assert len(p["data"]) <= MAX_BYTES


def test_studs_are_plain():
    """No lettering on a stud, whatever drawing of the stud a file names; a print on a part stays."""
    from pictures.draw import renderer
    r = renderer()
    assert [r.plain(n) for n in ("stud.dat", "stud-logo4.dat", "STUD2-logo.dat", "stu22-logo3.dat", "logo4.dat", "logo.dat", "logo-police-text-01.dat", "3001.dat")] == [
        "stud.dat", "stud.dat", "stud2.dat", "stu22.dat", None, None, "logo-police-text-01.dat", "3001.dat"]
    brick, logo, bare = [], [], []
    r.walk("3001.dat", [1, 0, 0, 0, 1, 0, 0, 0, 1], (0, 0, 0), brick)
    r.walk("stud-logo4.dat", [1, 0, 0, 0, 1, 0, 0, 0, 1], (0, 0, 0), logo)
    r.walk("stud.dat", [1, 0, 0, 0, 1, 0, 0, 0, 1], (0, 0, 0), bare)
    assert brick and logo == bare and len(bare) < 100
    lettered = {n.lower() for n in os.listdir(os.path.join(LDRAW, "p")) if "logo" in n.lower() and n.lower().startswith("stu")}
    assert not any(n in r._files for n in (os.path.join(LDRAW, "p", x) for x in lettered))


def test_renderer_is_the_kits_own():
    """One kit: the renderer is read from kit/render and lies nowhere else."""
    from pictures.draw import renderer
    assert Path(renderer().__file__).resolve() == (KIT / "render/render.py").resolve()
    assert not [f for f in ("render.py", "rast_name.py", "rast.c") if (ROOT / "pictures" / f).exists()]


def test_left_and_right_are_seen_from_the_front():
    """Blue stands at the right (+x), green at the left (-x): each side view shows its own colour in front."""
    text = (BRICK + "1 1 80 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n" + "1 2 -80 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n")
    left, right = image(draw(text, "left", 300)), image(draw(text, "right", 300))
    assert share(right, "b") > 3 * share(right, "g")
    assert share(left, "g") > 3 * share(left, "b")
    iso_left, iso = image(draw(text, "iso_left", 300)), image(draw(text, "iso", 300))
    assert share(iso_left, "b") > share(iso_left, "g") and share(iso, "g") > share(iso, "b")


def test_too_many_different_parts():
    with pytest.raises(ValueError, match="different parts"):
        draw(BRICK + "1 4 100 0 0 1 0 0 0 1 0 0 0 1 3003.dat\n", "iso", 200, kinds=1)


OTHERS = ["3002", "3003", "3004", "3010", "3020", "3021", "3022", "3023", "3024", "3005"]


@pytest.fixture
def small_cache(tmp_path, monkeypatch):
    """The renderer in a process of its own, with an empty cache."""
    import subprocess
    import sys

    def go(code):
        env = {**os.environ, "KIT_CACHE": str(tmp_path / "cache"), "LDRAW_DIR": LDRAW, "PYTHONPATH": str(ROOT)}
        r = subprocess.run([sys.executable, "-c", "from pictures import draw\nfrom pictures import cache\n"
                            "B = '1 4 0 0 0 1 0 0 0 1 0 0 0 1 %s.dat\\n'\n" + code], env=env, cwd=ROOT, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        return r.stdout
    go.shapes = lambda: {f.name[:-8]: f for f in (tmp_path / "cache" / "tricache-plain1").glob("*.dat.tri")}
    go.folder = tmp_path / "cache"
    return go


def test_the_cache_stays_small_and_drops_the_oldest(small_cache):
    import time
    small_cache(f"for p in {OTHERS[:5]!r}: draw(B % p, 'iso', 200)")
    files = small_cache.shapes()
    assert set(files) == set(OTHERS[:5])
    total = sum(f.stat().st_size for f in files.values())
    now = time.time()
    for k, p in enumerate(OTHERS[:5]):
        os.utime(files[p], (now - 90_000 + k, now - 90_000 + k))
    (small_cache.folder / "tricache-plain1" / "9999.dat.tri.77.tmp").write_bytes(b"left by a worker that was stopped")
    # 3002 is drawn again, so it is no longer the oldest; then new ones come and the limit is reached
    small_cache(f"draw(B % '3002', 'iso', 200, cache_bytes={total})\nfor p in {OTHERS[5:]!r}: draw(B % p, 'iso', 200, cache_bytes={total})")
    files = small_cache.shapes()
    assert sum(f.stat().st_size for f in files.values()) <= total
    assert "3003" not in files and OTHERS[-1] in files
    assert not list((small_cache.folder / "tricache-plain1").glob("*.tmp"))


def test_shapes_made_ahead_are_never_dropped(small_cache):
    small_cache("from pictures.draw import renderer\nrenderer().ensure('3001.dat')\ncache.keep()")
    small_cache("draw(B % '3003', 'iso', 200)\ncache.trim(0)")
    assert set(small_cache.shapes()) == {"3001"}


def test_shapes_left_by_a_stopped_worker_are_trimmed_before_more_are_made(small_cache):
    small_cache("draw(B % '3003', 'iso', 200)")
    small_cache("import os, sys\nd = sys.modules['pictures.draw']\nd._rendered = lambda *a: os._exit(0)\n"
                "draw(B % '3004', 'iso', 200)")                     # ends as if killed
    assert len(small_cache.shapes()) == 2
    small_cache("try: draw(B % '3005', 'iso', 200, cache_bytes=1)\nexcept ValueError: pass")
    assert not small_cache.shapes()


def test_the_folder_never_holds_more_than_its_limit(small_cache):
    """Also not for a moment while shapes are made: in a container they are memory. Room is made before each one."""
    out = small_cache(f"""
import os
from pathlib import Path
from pictures.draw import renderer
mod, seen = renderer(), []
replace = os.replace
def folder(): return sum(e.stat().st_size for e in os.scandir(mod.TRI))
def watched(a, b): seen.append(folder()); replace(a, b); seen.append(folder())     # the last moment of a half-written shape too
mod.os.replace = watched
ids = {OTHERS!r} + ['3001', '3008', '3009', '3006']
sizes = [cache.size_of(mod, p + '.dat') for p in ids]
limit = 5 * max(sizes) // 2
assert sum(sizes) > 1.5 * limit
for p in ids: draw(B % p, 'iso', 200, cache_bytes=limit)
draw(B % ids[0], 'iso', 200, cache_bytes=limit)
assert len(seen) >= 2 * len(ids), len(seen)
print(max(seen), limit)
""")
    highest, limit = map(int, out.split())
    assert limit / 2 < highest <= limit


def test_the_size_of_a_shape_is_known_before_it_is_made(small_cache):
    small_cache("""
import os
from pathlib import Path
from pictures.draw import renderer
mod = renderer()
for p in ['3001.dat', '3811.dat', '3065.dat', '2555.dat', '4599b.dat', '30374.dat', '3626c.dat', 'nosuchpart.dat']:
    size = cache.size_of(mod, p)
    mod.ensure(p)
    assert size == os.path.getsize(os.path.join(mod.TRI, p + '.tri')), p
""")


def test_one_picture_cannot_fill_the_cache(small_cache):
    small_cache("try: draw(B % '3001' + B % '3003', 'iso', 200, cache_bytes=1000)\n"
                "except ValueError as e: assert 'detail' in str(e), e\nelse: raise SystemExit('drawn')")


def test_several_drawing_at_once_while_the_cache_is_trimmed(small_cache):
    small_cache("import subprocess, sys\n"
                f"c = \"import sys; from pictures import draw\\nfor k in range(3):\\n  for p in {OTHERS!r}: draw('1 4 0 0 0 1 0 0 0 1 0 0 0 1 ' + p + '.dat', 'iso', 200, cache_bytes=1_000_000)\"\n"
                "ps = [subprocess.Popen([sys.executable, '-c', c]) for _ in range(3)]\n"
                "assert [p.wait() for p in ps] == [0, 0, 0]")


def test_many_new_shapes_are_made_over_several_calls(small_cache):
    """The time for new shapes is limited; the refusal says how far it got, and the next call goes on from there."""
    out = small_cache(f"""
text, said = ''.join(B % p for p in {OTHERS!r}), []
for k in range(40):
    try:
        print(len(said), draw(text, 'iso', 200, make_seconds=0.0)['parts'])
        break
    except ValueError as e:
        said.append(str(e))
assert 'Send the same call again' in said[0] and 'of its 10 different parts are ready' in said[0], said
""")
    tries, parts = map(int, out.split())
    assert 2 <= tries <= 10 and parts == 10


# ------------------------------------------------------------------ a fresh server, with the shapes its image holds
@pytest.fixture(scope="module")
def image_cache(tmp_path_factory):
    """What the Dockerfile's `python -m pictures.prepare` leaves."""
    import subprocess
    import sys
    folder = tmp_path_factory.mktemp("image")
    env = {**os.environ, "KIT_CACHE": str(folder), "LDRAW_DIR": LDRAW, "PYTHONDONTWRITEBYTECODE": "1"}
    subprocess.run([sys.executable, "-m", "pictures.prepare"], env=env, cwd=ROOT, check=True, capture_output=True)
    return folder


def test_a_fresh_server_draws_and_checks_the_48_x_48_baseplate(start, image_cache):
    """2,304 studs: its shape must stay small enough for a worker."""
    s = start(MCP_WORKERS=1, KIT_CACHE=image_cache)
    plate = "1 2 0 0 0 1 0 0 0 1 0 0 0 1 4186.dat\n" + BRICK.replace("0 0 0", "0 -24 0", 1)
    text, bad, images = s.call("picture", model=plate)
    assert not bad and len(images) == 1, text
    text, bad, _ = s.call("check_model", model=plate)
    assert not bad and "Check: passed" in text
    assert [m["outcome"] for m in s.metered() if m["tool"] == "picture"] == ["ok"]
    assert not [f for f in os.listdir(image_cache / "tricache-plain1") if f.endswith(".tmp")]


def test_the_number_of_different_parts_is_a_setting(start, image_cache):
    from check.ldraw import known
    ids = [w for line in (ROOT / "pictures/warm_parts.txt").read_text().splitlines() if not line.startswith("#") for w in line.split()]
    ids = [i for i in dict.fromkeys(ids) if i != "4186" and known(i)][:131]
    assert len(ids) == 131
    model = "".join(f"1 4 {100 * (k % 12)} 0 {100 * (k // 12)} 1 0 0 0 1 0 0 0 1 {i}.dat\n" for k, i in enumerate(ids))
    s = start(MCP_WORKERS=1, KIT_CACHE=image_cache)
    text, bad, _ = s.call("picture", model=model)
    assert bad and "131 different parts; a picture can show at most 130" in text
    s = start(MCP_WORKERS=1, KIT_CACHE=image_cache, MCP_PICTURE_KINDS=400)
    text, bad, images = s.call("picture", model=model)
    assert not bad and len(images) == 1, text
    assert "of 400 different kinds in a picture" in s.call("about")[0]


@pytest.mark.parametrize("reach, size", [(800, 1024), (1300, 1024), (300, 512)])
def test_a_white_stud_on_white_is_seen_in_a_large_model(reach, size):
    """Studs that point at the viewer have the same white as the wall they stand on: only their shadow shows them, however small the model is drawn."""
    wall = "1 15 0 0 0 1 0 0 0 0 -1 0 1 0 3001.dat\n"           # its studs to the front
    far = "".join(f"1 15 {x} {y} 60 1 0 0 0 1 0 0 0 1 3001.dat\n" for x in (-reach // 2, reach // 2) for y in (-reach // 2, reach // 2))
    im = image(draw(wall + far, "front", size)).min(axis=2)
    c, s = size // 2, im.shape[0] / (reach * 1.04 + 160)
    inside = im[int(c - 12 * s):int(c + 14 * s), int(c - 34 * s):int(c + 34 * s)]       # within the wall's own edges
    assert inside.max() > 235 and (inside < 215).sum() >= 8 * s, (s, inside.min(), (inside < 215).sum())
