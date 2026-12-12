# SPDX-License-Identifier: Apache-2.0
"""The release checker's file-level checks: what a release folder must hold besides its vectors, and that its files
are the ones the cut wrote.

Run by `conn release --check` (`conn_release_check.check`) before the vectors. Stdlib only, reads JSON and text.
Every release is checked the same way; there is no lighter mode:

- the manifest parses and carries `version`, `index`, `licence`, `counts` and `sha256sums`;
- `rules.md`, `ATTRIBUTION.md` and `vectors.json` exist and are not empty, `ATTRIBUTION.md` gives the licence's
  address, names the release's licensor and carries the notice of the licence's disclaimer of warranties,
  `vectors.json` parses and holds at least one case;
- `SHA256SUMS` (one `<sha256>  <path>` line per file of the release but the manifest and itself, the format
  `sha256sum -c` reads) hashes to the manifest's `sha256sums`, lists every file in the folder, and every file
  matches its line: a part file edited, removed or added after the cut fails here;
- every file the index names exists inside the folder, every `parts/*.json` is named by the index, and an index
  entry's `snaps` is the length of its file's `snaps`;
- the counts the manifest states are recomputed from the part files and compared: `counts` (index entries, entries
  with a file, snaps by kind), `verified_counts`, `verified_kinds`, `verified_words` and `counts_by_word` where the
  manifest carries them;
- every shape carries a `source` and a `licence` equal to the release's;
- `omr-models.json`, the credit list of the models the `sets` rows were read from, is required exactly when a part file holds a shape
  whose `source` is `sets` (decided by reading the part files, never by a manifest flag), and then
  `ATTRIBUTION.md` must credit those models.
"""
import hashlib
import json
import os

LICENCE_URL = "https://creativecommons.org/licenses/by-sa/4.0/"
SUMS = "SHA256SUMS"
REQUIRED = ("rules.md", "ATTRIBUTION.md", "vectors.json")
OMR_CREDITS = "omr-models.json"
SETS_HEADING = "## LDraw Official Model Repository"
# what every release's attribution must carry besides the licence's address: who licenses the release, and the notice
# that refers to the licence's disclaimer of warranties (CC BY-SA 4.0, section 3(a)(1)(A))
ATTRIBUTION_HEADINGS = (("## Licensor", "name the release's licensor"),
                        ("## Disclaimer of warranties", "carry the notice of the licence's disclaimer of warranties"))


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 16), b""):
            h.update(block)
    return h.hexdigest()


def release_files(release_dir):
    """Every file of the release folder but the manifest and the sums file, as sorted '/'-separated paths."""
    out = []
    for dirpath, dirs, files in os.walk(release_dir):
        dirs.sort()
        for fn in files:
            rel = os.path.relpath(os.path.join(dirpath, fn), release_dir).replace(os.sep, "/")
            if rel not in ("manifest.json", SUMS):
                out.append(rel)
    return sorted(out)


def write_sums(release_dir):
    """Write SHA256SUMS over every file of the folder but the manifest and itself; return its own sha256."""
    lines = [f"{sha256_file(os.path.join(release_dir, rel))}  {rel}\n" for rel in release_files(release_dir)]
    with open(os.path.join(release_dir, SUMS), "w", encoding="utf-8", newline="\n") as f:
        f.write("".join(lines))
    return sha256_file(os.path.join(release_dir, SUMS))


def recount(index, part_files):
    """The figures a manifest states, recomputed from the index and the part files ({file: part dict}). The cut
    writes these and the checker compares them, so both read one definition."""
    by_kind, verified = {}, {"M": 0, "F": 0}
    by_word, parts_by_word, by_source, verified_by_word, turn_rules = {}, {}, {}, {}, {}
    ldcad = {"true": 0, "false": 0}
    verified_kinds = set()
    for part in part_files.values():
        seen = set()
        for snap in part["snaps"]:
            sh = part["shapes"][snap[0]]
            w = sh.get("word", "other")
            by_kind[sh["kind"]] = by_kind.get(sh["kind"], 0) + 1
            by_word[w] = by_word.get(w, 0) + 1
            seen.add(w)
            src = sh.get("source", "?")
            by_source[src] = by_source.get(src, 0) + 1
            ldcad["true" if sh.get("ldcad", True) else "false"] += 1
            r = (sh.get("turn") or {}).get("rule", "?")
            turn_rules.setdefault(w, {})
            turn_rules[w][r] = turn_rules[w].get(r, 0) + 1
            if sh.get("verified"):
                verified_by_word[w] = verified_by_word.get(w, 0) + 1
                verified_kinds.add(sh["kind"])
                if sh.get("gender") in verified:
                    verified[sh["gender"]] += 1
        for w in seen:
            parts_by_word[w] = parts_by_word.get(w, 0) + 1
    return {
        "counts": {"parts": len(index), "with_snaps": sum(1 for e in index.values() if (e or {}).get("file")),
                   "by_kind": by_kind},
        "verified_counts": verified,
        "verified_kinds": sorted(verified_kinds),
        "verified_words": sorted(verified_by_word),
        "counts_by_word": {"snaps_by_word": by_word, "parts_by_word": parts_by_word,
                           "snaps_by_source": dict(sorted(by_source.items())), "snaps_ldcad": ldcad,
                           "verified_snaps_by_word": verified_by_word, "turn_rules_by_word": turn_rules},
    }


def _nonzero(d):
    """a count table with its zero rows dropped (a manifest may list every word, the recount only those present)"""
    return {k: v for k, v in (d or {}).items() if v}


def has_sets(part_files):
    return any(sh.get("source") == "sets" for p in part_files.values() for sh in p.get("shapes", ()))


def _safe_rel(fn):
    n = fn.replace("\\", "/")
    return bool(n) and not n.startswith("/") and ":" not in n and ".." not in n.split("/")


def check_files(release_dir):
    """(ok, [line]) for the folder `release_dir`."""
    problems = []
    try:
        with open(os.path.join(release_dir, "manifest.json"), encoding="utf-8") as f:
            man = json.load(f)
        if not isinstance(man, dict):
            raise ValueError("not a JSON object")
    except (OSError, ValueError) as e:
        return False, [f"  [FAIL] release files: manifest.json unreadable ({e})"]
    for k in ("version", "index", "licence", "counts", "sha256sums"):
        if not man.get(k):
            problems.append(f"manifest has no `{k}`")
    licence = man.get("licence")

    for fn in REQUIRED:
        p = os.path.join(release_dir, fn)
        if not os.path.isfile(p):
            problems.append(f"{fn} is missing")
        elif os.path.getsize(p) == 0:
            problems.append(f"{fn} is empty")
    try:
        with open(os.path.join(release_dir, "ATTRIBUTION.md"), encoding="utf-8") as f:
            att = f.read()
        if LICENCE_URL not in att:
            problems.append(f"ATTRIBUTION.md does not give the licence's address ({LICENCE_URL})")
        for heading, what in ATTRIBUTION_HEADINGS:
            if heading not in att:
                problems.append(f"ATTRIBUTION.md does not {what} (no `{heading}` section)")
    except (OSError, ValueError):
        att = ""
    try:
        with open(os.path.join(release_dir, "vectors.json"), encoding="utf-8") as f:
            vec = json.load(f)
        if not isinstance(vec, dict) or not any(vec.get(k) for k in ("pairs", "joins", "models")):
            problems.append("vectors.json holds no case")
    except (OSError, ValueError):
        problems.append("vectors.json unreadable")

    # the sums: the sums file is the manifest's, and every file is the sums file's
    sums_path = os.path.join(release_dir, SUMS)
    listed = {}
    if not os.path.isfile(sums_path):
        problems.append(f"{SUMS} is missing")
    else:
        if man.get("sha256sums") and sha256_file(sums_path) != man.get("sha256sums"):
            problems.append(f"{SUMS} does not hash to the manifest's sha256sums")
        with open(sums_path, encoding="utf-8") as f:
            for n, ln in enumerate(f, 1):
                parts = ln.rstrip("\n").split("  ", 1)
                if len(parts) != 2 or len(parts[0]) != 64:
                    problems.append(f"{SUMS} line {n} is malformed")
                    continue
                listed[parts[1]] = parts[0]
        on_disk = release_files(release_dir)
        for rel in on_disk:
            if rel not in listed:
                problems.append(f"{rel} is not listed in {SUMS}")
            elif sha256_file(os.path.join(release_dir, rel)) != listed[rel]:
                problems.append(f"{rel} differs from the file the cut wrote (sha256)")
        for rel in sorted(set(listed) - set(on_disk)):
            problems.append(f"{rel} is listed in {SUMS} and missing")

    # the index and the part files
    index = man.get("index") if isinstance(man.get("index"), dict) else {}
    part_files = {}
    for key, entry in index.items():
        fn = entry.get("file") if isinstance(entry, dict) else None
        if not fn:
            continue
        if not _safe_rel(fn):
            problems.append(f"index entry {key} names {fn}, outside the release folder")
            continue
        if fn not in part_files:
            try:
                with open(os.path.join(release_dir, fn), encoding="utf-8") as f:
                    part_files[fn] = json.load(f)
            except OSError:
                problems.append(f"index entry {key} names {fn}, which is missing")
                continue
            except ValueError:
                problems.append(f"{fn} is not valid JSON")
                continue
        if entry.get("snaps") != len(part_files[fn].get("snaps", ())):
            problems.append(f"index entry {key} says {entry.get('snaps')} snaps, {fn} holds "
                            f"{len(part_files[fn].get('snaps', ()))}")
    named = {os.path.normpath(fn) for fn in part_files}
    pdir = os.path.join(release_dir, "parts")
    if os.path.isdir(pdir):
        for fn in sorted(os.listdir(pdir)):
            if fn.endswith(".json") and os.path.normpath(os.path.join("parts", fn)) not in named:
                problems.append(f"parts/{fn} is named by no index entry")

    # every shape carries its provenance and the release's licence
    unlabelled = [fn for fn, p in sorted(part_files.items())
                  if any(not sh.get("source") or sh.get("licence") != licence for sh in p.get("shapes", ()))]
    if unlabelled:
        problems.append(f"{len(unlabelled)} part file(s) hold a shape without `source` or with a `licence` other "
                        f"than the release's: {', '.join(unlabelled[:5])}")

    # the counts, recomputed
    try:
        got = recount(index, part_files)
    except (KeyError, IndexError, TypeError, AttributeError) as e:
        problems.append(f"the part files cannot be counted ({type(e).__name__}: {e})")
        got = None
    if got is not None:
        if man.get("counts") != got["counts"]:
            problems.append(f"manifest counts {man.get('counts')} differ from the part files' {got['counts']}")
        for k in ("verified_counts", "verified_kinds", "verified_words"):
            if k in man and man[k] != got[k]:
                problems.append(f"manifest {k} {man[k]} differs from the part files' {got[k]}")
        if "counts_by_word" in man:
            mine = man["counts_by_word"]
            for k, v in got["counts_by_word"].items():
                a, b = mine.get(k), v
                if k in ("snaps_by_word", "parts_by_word", "verified_snaps_by_word", "snaps_by_source"):
                    a, b = _nonzero(a), _nonzero(b)
                if a != b:
                    problems.append(f"manifest counts_by_word.{k} differs from the part files' ({a} against {b})")

    # the set-model credit list: required exactly when set material ships
    if has_sets(part_files):
        p = os.path.join(release_dir, OMR_CREDITS)
        if not os.path.isfile(p) or os.path.getsize(p) == 0:
            problems.append(f"shapes whose source is `sets` ship, and {OMR_CREDITS} (their credit list) is missing")
        if SETS_HEADING not in att:
            problems.append("shapes whose source is `sets` ship, and ATTRIBUTION.md does not credit the models they were read from")

    if problems:
        lines = [f"  [FAIL] release files: {len(problems)} problem(s)"]
        lines += [f"    {p}" for p in problems[:30]]
        if len(problems) > 30:
            lines.append(f"    ... and {len(problems) - 30} more")
    else:
        lines = [f"  [PASS] release files: {len(listed)} files match {SUMS}, counts recomputed"]
    return not problems, lines
