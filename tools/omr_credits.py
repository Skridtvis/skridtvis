# SPDX-License-Identifier: Apache-2.0
"""The credit list of the official set models the set-mining tools read: one entry per model file, its name, its
authors and its licence lines, as each block of the file states them.

    python3 tools/omr_credits.py OUT.json --fetched YYYY-MM-DD [--models DIR]

Input: a folder of official set model files (.mpd and .ldr, every file of the folder is read), from the LDraw
Official Model Repository, https://library.ldraw.org/omr. The folder is `--models`, else the environment variable
SKRIDTVIS_SET_MODELS. Output: one JSON file (`OUT.json`) with the source, the fetch date, a licence note and a `files`
list. Each entry has `file`, `name`, `author` (every distinct block author, joined with "; ", null only when no
block names one), `authors` (the same as a list), `licence` (the first licence line) and `licences` (every
distinct licence line).

Every `0 FILE` block is read, not only the first one. The author line is read in any letter case
(`0 Author:`, `0 author:`, `0 AUTHOR`), percent-encoded names are decoded, duplicates are dropped, e-mail addresses
are left out of a credit, and a licence line that has another meta line glued to its end (`... CAreadme.txt0 !HELP
...`) is cut back to the licence. The tool reads the files and writes only `OUT.json`. Stdlib only.
"""
import argparse
import json
import os
import re
import sys
import urllib.parse


EMAIL = re.compile(r"(?:mailto:)?[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_AUTHOR = re.compile(r"^0\s+author\b\s*:?\s*(.*)$", re.IGNORECASE)
_NAME = re.compile(r"^0\s+name\s*:\s*(.*)$", re.IGNORECASE)
_LICENCE = re.compile(r"^0\s+!licen[cs]e\b\s*(.*)$", re.IGNORECASE)
_GLUE = re.compile(r"(?<=\S)0\s+!")


def credit_name(author):
    """the author line as a credit: percent-encoding decoded, names and user names kept, any e-mail address
    dropped (with the brackets it leaves empty). Attribution needs the name, not the address."""
    if not author:
        return author
    s = urllib.parse.unquote(author)
    s = EMAIL.sub("", s)
    prev = None
    while prev != s:
        prev = s
        s = re.sub(r"[\[(<{]\s*[\])>}]", "", s)
    return re.sub(r"\s+", " ", s).strip(" ,;") or None


def clean_licence(text):
    """a licence line without whatever meta line is glued to its end"""
    return _GLUE.split(text, 1)[0].strip()


def read_blocks(path):
    """[(block name, name, [authors], [licences])] for every `0 FILE` block of the file (a file with no `0 FILE`
    line is one block). The name is read from the block's header; author and licence lines are read from the
    whole block, because a part file can carry connector data, with its own author and licence, after its shape."""
    blocks = []
    cur = None
    with open(path, encoding="utf-8", errors="replace") as f:
        for ln in f:
            s = ln.strip()
            if re.match(r"^0\s+FILE\b", s):
                cur = {"block": s[6:].strip(), "name": None, "authors": [], "licences": [], "open": True}
                blocks.append(cur)
                continue
            if cur is None:
                cur = {"block": "", "name": None, "authors": [], "licences": [], "open": True}
                blocks.append(cur)
            if re.match(r"^[1-5]\s", s):
                cur["open"] = None
            if cur["open"] is None and not (_AUTHOR.match(s) or _LICENCE.match(s)):
                continue
            m = _AUTHOR.match(s)
            if m:
                cur["authors"].append(m.group(1))
                continue
            m = _NAME.match(s)
            if m and cur["name"] is None:
                cur["name"] = m.group(1).strip()
                continue
            m = _LICENCE.match(s)
            if m:
                lic = clean_licence(m.group(1))
                if lic and lic not in cur["licences"]:
                    cur["licences"].append(lic)
    return [(b["block"], b["name"], b["authors"], b["licences"]) for b in blocks]


def credit_entry(path):
    """the credit entry of one model file: every block's author, deduplicated in file order"""
    name = None
    authors = []
    licences = []
    for _blk, nm, auths, lics in read_blocks(path):
        if name is None and nm:
            name = nm
        for a in auths:
            c = credit_name(a)
            if c and c not in authors:
                authors.append(c)
        for lic in lics:
            if lic not in licences:
                licences.append(lic)
    return name, authors, licences


def main(argv):
    ap = argparse.ArgumentParser(
        prog="omr_credits",
        description="Write the credit list (names, authors, licence lines) of a folder of official set model "
                    "files. Reads every .mpd and .ldr file of the folder, writes one JSON file.")
    ap.add_argument("out", help="the JSON file to write")
    ap.add_argument("--fetched", required=True, help="the date the model files were downloaded, YYYY-MM-DD")
    ap.add_argument("--models", help="the folder of set model files (default: the environment variable "
                                     "SKRIDTVIS_SET_MODELS)")
    a = ap.parse_args(argv)
    root = a.models or os.environ.get("SKRIDTVIS_SET_MODELS")
    if not root or not os.path.isdir(root):
        print("omr_credits: give --models or set SKRIDTVIS_SET_MODELS to a folder of official set model files "
              "(.mpd, .ldr) from https://library.ldraw.org/omr", file=sys.stderr)
        return 2
    files = []
    for fn in sorted(os.listdir(root)):
        if not fn.lower().endswith((".mpd", ".ldr")):
            continue
        name, authors, licences = credit_entry(os.path.join(root, fn))
        files.append({"file": re.sub(r"^\d+__", "", fn), "name": name,
                      "author": "; ".join(authors) if authors else None, "authors": authors,
                      "licence": licences[0] if licences else None, "licences": licences})
    out = {"source": "LDraw.org Official Model Repository, https://library.ldraw.org/omr",
           "fetched": a.fetched, "models": len(files),
           "licence_note": ("each model file carries its own licence line: CC BY 2.0 (\"Redistributable under CCAL "
                            "version 2.0\") or CC BY 4.0; credited here by its author lines"),
           "files": files}
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
        f.write("\n")
    print(f"omr_credits: {len(files)} model files into {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
