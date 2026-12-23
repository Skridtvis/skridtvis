"""Every text gets an answer in plain words; nothing crashes."""
import json

import pytest

from check import check

I = "1 0 0 0 1 0 0 0 1"


def codes(result):
    return [r["code"] for r in result["reasons"]]


def test_the_answer_says_what_was_not_checked():
    r = check(f"1 4 0 0 0 {I} 3001.dat\n")
    assert r["ok"] and r["parts"] == 1 and r["reasons"] == []
    assert "strength" in r["not_checked"].lower() and "tip" in r["not_checked"].lower()
    json.dumps(r)


def test_no_ground_plate_and_no_bounds():
    assert check(f"1 4 9000 5000 -7000 {I} 3001.dat\n")["ok"]


@pytest.mark.parametrize("text", [None, 5, b"1 4", [], "", "\n\n", "0 only a comment\n"])
def test_nothing_to_check(text):
    r = check(text)
    assert not r["ok"] and r["reasons"]


@pytest.mark.parametrize("line", [
    "1 4 0 0 0 1 0 0", "1 4 a 0 0 1 0 0 0 1 0 0 0 1 3001.dat", "1 4 nan 0 0 1 0 0 0 1 0 0 0 1 3001.dat",
    "1 4 1e300 0 0 1 0 0 0 1 0 0 0 1 3001.dat", "1 4 0 0 0 2 0 0 0 1 0 0 0 1 3001.dat",
    "1 4 0 0 0 -1 0 0 0 1 0 0 0 1 3001.dat", "1 4 0 0 0 0 0 0 0 0 0 0 0 0 3001.dat",
    "1 4 0 0 0 1 0.5 0 0 1 0 0 0 1 3001.dat", "hello", "9 9", "1 red 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat",
    f"1 4 0 0 0 {I}", f"1 4 0 0 0 {I} 3001", f"1 4 0 0 0 {I} missing.ldr", "3 4 0 0 0 1 1 1 2 2 2", "1 " + "9" * 5000,
])
def test_a_bad_line_is_named(line):
    r = check(f"0 title\n{line}\n1 4 0 0 0 {I} 3001.dat\n")
    assert not r["ok"]
    assert r["reasons"][0]["lines"] == [2]
    assert "line 2" in r["reasons"][0]["detail"].lower()


def test_unknown_part_is_named_once_with_all_its_lines():
    r = check(f"1 4 0 0 0 {I} nosuch.dat\n1 4 0 0 0 {I} 3001.dat\n1 4 99 0 0 {I} NoSuch.DAT\n1 4 0 0 0 {I} ../../etc/passwd.dat\n")
    assert r["unknown_parts"] == [{"part": "nosuch.dat", "lines": [1, 3]}, {"part": "../../etc/passwd.dat", "lines": [4]}]
    assert not r["ok"] and "unknown_part" in codes(r)
    assert r["parts"] == 1


def test_rounded_matrix_is_accepted():
    assert check("1 4 0 0 0 0.707 0 0.707 0 1 0 -0.707 0 0.707 3001.dat\n")["ok"]


def test_separate_groups_are_listed():
    r = check(f"1 4 0 0 0 {I} 3001.dat\n1 4 0 -24 0 {I} 3001.dat\n1 4 500 0 0 {I} 3005.dat\n")
    assert r["groups"]["count"] == 2
    assert r["groups"]["sizes"] == [2, 1]
    assert [g["lines"] for g in r["groups"]["list"]] == [[1, 2], [3]]
    assert codes(r) == ["separate_groups"]


def test_touching_is_not_holding():
    r = check(f"1 4 0 0 0 {I} 3001.dat\n1 4 80 0 0 {I} 3001.dat\n")
    assert codes(r) == ["separate_groups"] and r["verdict"] == "failed"


def test_submodels():
    text = ("0 FILE main.ldr\n1 4 0 0 0 {i} 3001.dat\n1 16 0 -24 0 {i} Sub Model.ldr\n1 16 0 -24 0 {i} sub model.ldr\n0 NOFILE\n"
            "0 FILE sub model.ldr\n1 16 0 0 0 {i} 3001.dat\n0 NOFILE\n").format(i=I)
    r = check(text)
    assert r["parts"] == 3
    (o,) = [x for x in r["reasons"] if x["code"] == "overlap"]
    assert o["lines"] == [7, 7]
    assert "line 3" in o["detail"] and "line 4" in o["detail"]


def test_submodel_bombs_and_loops_are_refused_quickly():
    levels = "".join(f"0 FILE m{k}.ldr\n" + f"1 4 0 0 0 {I} m{k + 1}.ldr\n" * 50 for k in range(30))
    assert codes(check(levels + f"0 FILE m30.ldr\n1 4 0 0 0 {I} 3001.dat\n")) == ["too_many_parts"]
    assert "nothing_to_check" in codes(check(levels + "0 FILE m30.ldr\n0 empty\n"))
    loop = f"0 FILE a.ldr\n1 4 0 0 0 {I} b.ldr\n0 FILE b.ldr\n1 4 0 0 0 {I} a.ldr\n1 4 0 0 0 {I} 3001.dat\n"
    r = check(loop)
    assert not r["ok"] and "unread_line" in codes(r)
    deep = "".join(f"0 FILE d{k}.ldr\n1 4 0 0 0 {I} d{k + 1}.ldr\n" for k in range(5000)) + f"0 FILE d5000.ldr\n1 4 0 0 0 {I} 3001.dat\n"
    assert not check(deep)["ok"] or check(deep)["parts"] == 1


def test_a_part_drawn_inside_the_file_is_unknown():
    r = check(f"0 FILE m.ldr\n1 4 0 0 0 {I} mine.dat\n0 FILE mine.dat\n3 16 0 0 0 1 0 0 0 1 0\n1 16 0 0 0 {I} stud.dat\n")
    assert r["unknown_parts"] == [{"part": "mine.dat", "lines": [2]}]


def test_limits_are_settings():
    three = "".join(f"1 4 {100 * k} 0 0 {I} 3005.dat\n" for k in range(3))
    assert codes(check(three, {"parts": 2})) == ["too_many_parts"]
    assert codes(check(three, {"bytes": 20})) == ["too_large"]
    assert check(three, {"parts": 3})["parts"] == 3
    assert check(three, {"parts": None, "bytes": None})["parts"] == 3
    with pytest.raises(ValueError):
        check(three, {"part": 2})


def test_long_lists_are_cut_and_say_so():
    many = f"1 4 0 0 0 {I} 3005.dat\n" * 12
    r = check(many, {"reasons": 5})
    assert codes(r) == ["overlap"] * 5 + ["separate_groups", "more"]
    assert r["overlaps"] == 66


def test_windows_line_ends_and_byte_order_mark():
    assert check(f"﻿0 x\r\n1 4 0 0 0 {I} 3001.DAT\r\n")["ok"]


def test_the_same_text_gives_the_same_answer():
    text = "".join(f"1 4 {10 * k} 0 0 {I} 3005.dat\n" for k in range(6))
    a, b = check(text), check(text)
    a.pop("timing_ms"), b.pop("timing_ms")
    assert a == b


def test_wording_is_plain():
    r = check(f"1 4 0 0 0 {I} 3001.dat\n1 4 10 0 0 {I} 3001.dat\n1 4 500 0 0 {I} zzz.dat\nhm\n")
    text = json.dumps(r, ensure_ascii=False)
    assert "\u2014" not in text
    assert "pieces" not in text
