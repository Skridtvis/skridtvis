"""find_parts: several searches in one call, how a part lies, equal words, plain parts before printed ones."""
import json
import re

import numpy as np
import pytest
from conftest import ROOT

import hands  # noqa: F401  (finds the kit)
import robot as kit
from bricklayer.ldraw import partdata
from bricklayer.parts.catalog import all_parts
from check import check
from hands.draft import Draft
from server import jobs, lies, tools, words
from server.settings import Settings

ids = lambda text: [l.split(" | ")[0] for l in text.splitlines() if " | " in l and not l.endswith(":")]  # noqa: E731


def same(text):
    """The kinds of joint come in no fixed order."""
    return [[sorted(f.split(", ")) for f in l.split(" | ")] for l in text.strip().splitlines()]


# ---------------------------------------------------------------- several searches
def test_ten_searches_in_one_call_each_under_its_own_line(server):
    ask = ["brick 2 x 4", "zzqq", "3001", "slope 45 2 x 1", "tile round 1 x 1", "plate 1 x 2 with clip", "cone", "door", "wing", "window"]
    text, bad, _ = server.call("find_parts", queries=ask, limit=5)
    assert not bad
    parts = re.split(r"^Search \d+: ", text, flags=re.M)[1:]
    assert [p.splitlines()[0] for p in parts] == ask
    assert "No part was found." in parts[1] and not ids(parts[1])
    for k, q in enumerate(ask):
        if k != 1:
            one = server.call("find_parts", query=q, limit=5)[0]
            assert same("\n".join(parts[k].splitlines()[1:])) == same(one), q


def test_one_bad_search_does_not_spoil_the_others(server):
    # past the client's own look at the schema: a bare request
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "find_parts", "arguments": {"queries": ["brick 2 x 4", "", 7, "x" * 300, "cone"], "limit": 3}}}
    status, answer = server.raw(json.dumps(body).encode(), {"mcp-protocol-version": "2025-11-25"})
    text = json.loads(answer[answer.index("{"):answer.rindex("}") + 1])["result"]["content"][0]["text"]
    assert status == 200 and "3001 |" in text and "Search 2\nThis search needs words" in text and "Search 3\nThis search must be text." in text
    assert "This search is too long" in text and re.search(r"^Search 5: cone\n.*\n\w+ \| Cone", text, re.M)


def test_more_than_ten_is_refused_and_so_are_both_and_neither(server):
    text, bad, _ = server.call("find_parts", queries=["brick"] * 11)
    assert bad and "11 searches" in text and "one call takes 10" in text
    assert server.call("find_parts", queries=[])[1] and server.call("find_parts")[1]
    text, bad, _ = server.call("find_parts", query="brick", queries=["plate"])
    assert bad and "not both" in text


def test_the_answer_to_ten_long_searches_is_bounded(server):
    text, bad, _ = server.call("find_parts", queries=["brick", "plate", "tile", "slope", "technic", "minifig", "window", "wheel", "plant", "panel"], limit=50)
    assert not bad and len(ids(text)) == tools.FOUND == 150 and len(text) < 60_000 and text.startswith("Each search returns 15 parts at most here")
    assert "ends here" not in text


def test_one_call_is_one_line_in_the_meter(server):
    before = len(server.metered())
    server.call("find_parts", queries=["brick", "plate", "tile"])
    assert len(server.metered()) == before + 1


# ---------------------------------------------------------------- equal words
def found(query, limit=15, plain=False):
    return jobs.find([query], limit, plain)[0]


@pytest.mark.parametrize("query, first", [
    ("slope 30 1 x 2", "85984"), ("slope 30 1x1", "54200"), ("slopes 30 1 x 2", "85984"), ("slope 30 degree 1 x 2", "85984"), ("macaroni tile 2 x 2", "27925")])
def test_the_word_people_use_finds_the_part(query, first):
    r = found(query)
    assert r["found"][0]["id"] == first and r["also"]


def test_a_wedge_plate_is_a_wing():
    assert {"50304", "50305"} <= {p["id"] for p in found("wedge plate 3 x 8")["found"]}
    r = found("wedge plate", limit=6)
    names = [p["name"] for p in r["found"]]
    assert any(n.startswith("Wing") for n in names[:2]) and any("Wedge" in n for n in names[:2])      # neither hides the other
    assert r["all_words"] and r["also"] == ["wing"]


def test_a_size_is_no_angle_and_other_words_stay():
    assert found("slope 1 x 30")["also"] == [] and found("brick 2 x 4")["also"] == [] and found("wedge 2 x 3")["also"] == [] and found("plate 1 x 2")["also"] == []


# ---------------------------------------------------------------- plain before printed
@pytest.mark.parametrize("query", ["tile 2 x 2", "slope 31", "minifig head", "tile round 1 x 1", "brick 1 x 1", "wedge plate"])
def test_plain_parts_come_first(query):
    marks = [jobs.printed(p["id"], p["name"]) for p in found(query, 50)["found"]]
    assert marks == sorted(marks) and not marks[0]


def test_only_plain():
    r = found("slope 31 1 x 1", 50, plain=True)
    assert [p["id"] for p in r["found"]][:1] == ["54200"] and not any(jobs.printed(p["id"], p["name"]) for p in r["found"]) and r["left_out"] > 5


def test_a_print_is_still_found_by_its_name_and_its_number(server):
    pid, name = next((s.ldraw_id, s.name) for s in all_parts() if s.ldraw_id == "54200p01")
    assert pid in [p["id"] for p in found(name)["found"]] and found(pid)["found"][0]["id"] == pid and found(pid, plain=True)["found"][0]["id"] == pid
    assert jobs.printed(found("tile 2 x 2 pattern")["found"][0]["id"], found("tile 2 x 2 pattern")["found"][0]["name"])
    text, bad, _ = server.call("find_parts", query="tile paw print", plain=True)
    assert not bad and "No plain part was found." in text and "leave plain out" in text


def test_what_counts_as_printed():
    name = {s.ldraw_id: s.name for s in all_parts()}
    for pid, yes in (("3068bp01", True), ("3068b", False), ("85984pc1", True), ("3149dc01", False), ("3005-4", True), ("3024", False), ("3626b", False), ("1006030", False)):
        assert jobs.printed(pid, name.get(pid, "")) == yes, pid


# ---------------------------------------------------------------- how it lies
def shape(pid):
    """The part as put() lays it at rot 0, from the model text: its triangles in x (right), y (back), h (up), in LDU. Nothing here is the kit's measuring."""
    d = Draft()
    assert d.run([{"op": "put", "part": pid, "at": [0, 0, 0]}])["ok"]
    v = [float(x) for x in next(l for l in d.ldr().splitlines() if l.startswith("1 ")).split()[2:14]]
    mesh = partdata.record(pid).collision_mesh
    p = mesh.vertices @ np.array(v[3:]).reshape(3, 3).T + np.array(v[:3])
    return np.stack([p[:, 0], p[:, 2], -p[:, 1]], 1)[mesh.faces]


def top(tri, x, y):
    """The height of the top at (x, y), or None beside the part."""
    a, b, c = (tri[:, k] for k in range(3))
    n = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    ok = abs(n) > 1e-6
    a, b, c, n = a[ok], b[ok], c[ok], n[ok]
    u = ((x - a[:, 0]) * (c[:, 1] - a[:, 1]) - (y - a[:, 1]) * (c[:, 0] - a[:, 0])) / n
    w = ((b[:, 0] - a[:, 0]) * (y - a[:, 1]) - (b[:, 1] - a[:, 1]) * (x - a[:, 0])) / n
    hit = (u >= 0) & (w >= 0) & (u + w <= 1)
    return float((a[:, 2] + u * (b[:, 2] - a[:, 2]) + w * (c[:, 2] - a[:, 2]))[hit].max()) if hit.any() else None


def edge(tri, side, deep=1.5):
    """The mean height of the top along one side, away from the corners."""
    lo, hi = tri.reshape(-1, 3).min(0), tri.reshape(-1, 3).max(0)
    k, end = {"left": (0, 0), "right": (0, 1), "front": (1, 0), "back": (1, 1)}[side]
    got = []
    for f in np.linspace(.15, .85, 8):
        p = [0., 0.]
        p[k] = hi[k] - deep if end else lo[k] + deep
        p[1 - k] = lo[1 - k] + f * (hi - lo)[1 - k]
        got.append(top(tri, *p))
    return float(np.mean([g if g is not None else lo[2] for g in got]))


FALLS = "3040b 3039 3038 3037 54200 85984 11477 15068 3678b 4286 3298 4161 50950 61678 60477 3684a 4460b 30363 61409".split()
RISES = {"3665": "front", "3660b": "front", "3747b": "front", "4287b": "front", "2449": "front", "42023": "front", "13547": "front", "24201": "front", "67440": "front", "41761": "front",
         "3676": "front right", "41764": "front left", "41765": "front right", "4856": "back", "70681": "back"}
RISES_BOTH = {"2341": "front back", "4871": "front back", "30183": "front back", "4854": "front back", "11301": "left right", "5117": "left right"}
CORNERS = {"43722a": "front left", "43723a": "front right", "41769": "front left", "41770": "front right", "24299": "front right", "24307": "front left", "54383": "front left",
           "54384": "front right", "50304": "front left", "50305": "front right", "25269": "front right", "27925": "front right", "85080": "front right", "2577": "front right",
           "30357": "back right", "2450": "front right", "2420": "back right", "14719": "back right", "6564": "front left", "6565": "front right"}
STUDS = "87087 11211 4070 99781 99780 44728 99207 2436b 30414 47905 4733 32952 99206".split()
WAYS = {"front": (0, -1), "back": (0, 1), "left": (-1, 0), "right": (1, 0)}
REACH = {"2540": "front", "48336": "front", "60478": "right", "60897": "front", "61252": "front", "11476": "front", "49668": "front"}


@pytest.mark.parametrize("pid", FALLS)
def test_a_slope_falls_to_the_side_it_says(pid):
    said = re.search(r"the top falls to the (\w+)(?: and (\w+))?", lies.lies(pid))
    tri = shape(pid)
    other = {"front": "back", "back": "front", "left": "right", "right": "left"}
    for side in filter(None, said.groups()):
        assert edge(tri, side) < edge(tri, other[side]) - 2, (pid, lies.lies(pid))


@pytest.mark.parametrize("pid", [*RISES, *RISES_BOTH])
def test_an_inverted_slope_rises_to_the_side_it_says(pid):
    """The underside, looked at as a top by turning the part's own shape over: at a side it names it is higher up than across, or than at the other two sides."""
    said = re.search(r"its underside rises to the (\w+)(?: and (?:to the )?(\w+))?", lies.lies(pid))
    assert said, (pid, lies.lies(pid))
    both, named = pid in RISES_BOTH, [s for s in said.groups() if s]
    assert sorted(named) == sorted((RISES | RISES_BOTH)[pid].split())
    over = shape(pid) * [1, 1, -1]
    other = {"front": "left", "back": "right", "left": "front", "right": "back"} if both else {"front": "back", "back": "front", "left": "right", "right": "left"}
    for side in named:
        assert edge(over, side) < edge(over, other[side]) - 2, (pid, side)


def test_no_word_for_an_inverted_part_whose_two_measures_do_not_agree():
    for pid in ("2634", "2634c01", "2634c02", "89648", "89648c01", "89648c02", "89648c03", "30373", "3049b", "4089", "4190", "45410", "87619", "965"):
        assert "underside" not in lies.lies(pid), pid


@pytest.mark.parametrize("pid", CORNERS)
def test_the_corner_it_names_is_not_there(pid):
    said = lies.lies(pid)
    assert said.startswith(CORNERS[pid] + " corner "), (pid, said)
    tri = shape(pid)
    lo, hi = tri.reshape(-1, 3).min(0), tri.reshape(-1, 3).max(0)
    corner = lambda n: (hi[0] - 1 if "right" in n else lo[0] + 1, hi[1] - 1 if "back" in n else lo[1] + 1)  # noqa: E731
    assert top(tri, *corner(CORNERS[pid])) is None
    across = CORNERS[pid].replace("front", "F").replace("back", "front").replace("F", "back").replace("left", "L").replace("right", "left").replace("L", "right")
    if "cut into" not in said:
        assert top(tri, *corner(across)) is not None


@pytest.mark.parametrize("pid", STUDS)
def test_side_studs_point_where_it_says(pid):
    """A plate can be hung on each side it names, its top that way, outside the part, and the check finds the two joined; on the other sides none can."""
    said = lies.lies(pid)
    sides = set(WAYS) if "all four" in said else set(re.findall(r"to the (\w+)", said.split(";")[0]))
    assert "side studs" in said and sides
    p = shape(pid).reshape(-1, 3) / np.array([20, 20, 8])
    mid = (p.min(0) + p.max(0)) / 2
    for side, way in WAYS.items():
        k = 0 if way[0] else 1
        near = mid.copy()
        near[k] = p[:, k].max() if sum(way) > 0 else p[:, k].min()
        d = Draft()
        out = d.run([{"op": "put", "part": pid, "at": [0, 0, 0], "name": "a"},
                     {"op": "attach", "part": "3024", "on": "a", "near": near.tolist(), "must": {"up": [*way, 0]}, "must_deg": 5, "aim": {"up": [*way, 0]}, "host_types": ["stud", "open_stud"], "name": "b"}])
        assert out["results"][1]["ok"] == (side in sides), (pid, side, said)
        if side in sides:
            assert check(d.ldr())["ok"], (pid, side)


@pytest.mark.parametrize("pid", REACH)
def test_a_handle_reaches_to_the_side_it_says(pid):
    assert f"reaches to the {REACH[pid]}" in lies.lies(pid)
    p = shape(pid).reshape(-1, 3)
    n = [float(re.findall(r"\d+", next(s.name for s in all_parts() if s.ldraw_id == pid))[k]) * 20 for k in (0, 1)]        # "Plate 1 x 2": 20 deep, 40 wide
    out = {"front": -p[:, 1].min(), "back": p[:, 1].max() - n[0], "left": -p[:, 0].min(), "right": p[:, 0].max() - n[1]}
    assert max(out, key=out.get) == REACH[pid] and out[REACH[pid]] > 5, out


@pytest.mark.parametrize("pid, side", [("60623", "left"), ("60616a", "left"), ("3644", "front"), ("3856", "back"), ("40241", "left"), ("7930", "left")])
def test_a_door_hangs_on_the_side_it_says(pid, side):
    assert f"its hinge is at the {side}" in lies.lies(pid)
    d = Draft()
    d.run([{"op": "put", "part": pid, "at": [0, 0, 0], "name": "a"}])
    pin = next(c for c in d.r.m.named("a").connectors if kit._hinge(c.type.name))
    p = shape(pid).reshape(-1, 3) / 20
    k = 0 if side in ("left", "right") else 1
    at = (float((pin.position.x, pin.position.y)[k]) - p[:, k].min()) / (p[:, k].max() - p[:, k].min())
    assert at < .25 if side in ("left", "front") else at > .75


def test_nothing_is_said_where_the_kit_does_not_know(server):
    for pid in ("3001", "3024", "3068b", "3062b", "3626b", "30373"):
        assert lies.lies(pid) == ""
    text = server.call("find_parts", query="3001")[0]
    assert "rot 0" not in text and len(text.splitlines()[1].split(" | ")) == 4
    text = server.call("find_parts", query="3040b")[0]
    assert "how it lies at rot 0" in text and text.splitlines()[1].endswith(" | the top falls to the front")


def test_the_words_on_file_are_what_the_kit_measures_today():
    """Every 60th part, measured anew. When this fails, write server/lies.json again (server/lies.py says how)."""
    for pid in sorted(s.ldraw_id for s in all_parts())[::60]:
        assert lies.lies(pid) == lies.measure(pid), pid


# ---------------------------------------------------------------- the words of the server
def test_the_approved_sentences():
    ops = (ROOT / "hands" / "OPS.md").read_text()
    for said in ("`at` is the corner with the smallest x and y of the grid cells its studs stand in, and the underside; a wider part reaches past it.",
                 "A picture or a check of a whole model sent as text is one call, so a shape can be tried that way before it is built as a draft."):
        assert said in words.ABOUT and said in ops
    t = next(t for t in tools.listed(Settings()) if t.name == "find_parts")
    assert set(t.input_schema["properties"]) == {"query", "queries", "limit", "plain"} and t.input_schema["properties"]["queries"]["maxItems"] == 10
    assert "20,40,60" in (ROOT / "README.md").read_text()


# ---------------------------------------------------------------- railings
def test_a_railing_is_a_fence_or_a_plate_with_posts():
    r = found("railing", 50)
    got = [p["id"] for p in r["found"]]
    assert {"47993", "3633", "3185", "33303", "98284"} <= set(got) and "98284" in got[:5] and got[0] == "47993"
    assert len(got) < 40 and r["all_words"] and r["also"]                       # the fences, not a flood
    assert {p["id"] for p in found("railings", 50)["found"]} == set(got)
    assert {p["id"] for p in found("railing 1 x 4", 50)["found"]} <= {p["id"] for p in found("fence 1 x 4", 50)["found"]}
    assert found("fence", 50)["also"] == [] and found("rail", 50)["also"] == []


# ---------------------------------------------------------------- a part that reaches below the height given
def test_build_says_that_a_part_reaches_below(server):
    text, bad, _ = server.call("build", ops=[{"op": "put", "part": "3001", "at": [0, 0, 0], "name": "core"}, {"op": "put", "part": "32803", "at": [0, 0, 3], "name": "curve"}])
    assert not bad and "curve: put at (0, 0, 3); it reaches 1 plate below that, down to h 2" in text
    assert "core: put" not in text
    about = server.call("about")[0]
    assert "goes below h" in about
