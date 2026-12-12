# skridtvis

Status: experimental. Package version 0.1.0, the first public cut. The Python package is `skridtvis`, so
`python3 -m skridtvis ...` below; the environment variables start with `SKRIDTVIS_`.

This project is not affiliated with, sponsored or endorsed by the LEGO Group, LDraw.org, or the author of LDCad and
the LDCad Shadow Library.

## What it is

Python tools for the connections between LDraw parts:

- **Connection data.** The LDraw library (update 2026-11, the library these counts were made on) has 33,603 part
  files in the index this package builds; 20,566 of them carry at least one connector. For each connector: where
  it is, which way it points, what it mates with, and how a joined part may turn. The data is read from the LDCad
  Shadow Library and corrected where this package measured it wrong or silent (`skridtvis/conn_overrides/`: rows
  measured from the LDraw geometry, each row naming how it was made in its `from` field).
- **A release builder.** `python3 -m skridtvis conn release OUT` writes the whole data as static, versioned JSON files (one
  per part, a manifest, test vectors, the rule text `rules.md`, the attribution) that a program in any language can
  read, every file but `manifest.json` covered by its `SHA256SUMS` (the manifest holds the hash of `SHA256SUMS`
  instead), and `conn release --check` checks a release: the files against the
  sums, the manifest's counts against the files, and every vector. `skridtvis/conn_ref_reader.py` is a small
  second reader of the files alone (see "What the checks show" for what it does and does not cover).
- **A headless model check, `verdict`.** A `.ldr` or `.mpd` file in, a list of problems out: parts that overlap (read
  on a voxel model of the parts' meshes, not on boxes; its limits are below), parts that float or are not held by any
  connector (an error when no support is found for them, a warning when they rest on something), contacts the data cannot prove (where
  connector faces meet and nothing joins them), and a one-piece model that would tip over.

What this package adds is narrow, and others have done parts of it (below): a written, versioned meet rule
(`skridtvis/conn_rules.md`) with test vectors and a second small reader of the release files; a per-connector `verified`
flag for stud-system connectors decided by a written rule (rules.md 1.7); and hollow-stud bores measured against the
part's own mesh (the declared and derived ones; a bore a correction row writes is not measured, see "Known gaps").
The base data, the connector model and the idea of a headless check are other people's work.

## Coverage and trust

Only part of the data is **verified**: a stud-system connector that passes one of the five items of rules.md 1.7, and
is pinned by vectors. Four items tie the connector to the LDraw geometry (it sits on a stud or open-tube primitive of
the part's own tree, or carries the id such a primitive declares); the fifth verifies a single-section anti-stud
(`R 6`, `S 6` or `S 16`, `caps=one`, no slide, no group, not centred) by its shape alone, with no check against the
primitives and no look at which layer the row came from, so a correction row of that shape is verified like a shadow
row. Everything else is the shadow library's data as read, checked by this package's engine and its vectors but not
verified. In a cut of this package on LDraw update 2026-11 and the shadow library at commit
9b1131fb1991f8c0bfc072325e4e12f6271aba35, the two inputs the tests workflow pins (a newer library gives other
counts; every release's manifest carries its own, and `RELEASING.md` says how the README's counts and the pins move
together):

| connector word | connectors | verified |
|---|---|---|
| stud (studs, anti-studs, tubes) | 300,245 | 297,929 |
| bar | 37,927 | 26,068 (hollow-stud bores and plate underside pins, which are stud-system) |
| pin | 20,420 | 4 (stud-system) |
| axle | 2,197 | 0 |
| clip | 2,765 | 0 |
| hinge | 1,193 | 0 |
| ball | 903 | 0 |
| other (tyre and glass fits, large pegs) | 5,012 | 0 |

A consumer snaps only when both connectors of a pair are verified. **So for a consumer that follows that rule, only
the stud system is supported: pins, axles, clips, hinges and ball joints have (almost) no verified rows, and a
model held by them reads as loose.** Duplo, Scala and Quatro parts are left out of a release; the live commands
(`card`, `conn points`, `verdict`) still read their shadow rows. Every release's manifest carries these counts for
itself (`counts_by_word`, `verified_counts`).

## What the checks show, and what they do not

- **The vectors** in a release are the engine's own answers, captured when the release is cut: they pin the engine's
  behaviour so that a reader in another language can match it, and they catch drift between the engine and a
  reader. They do not show that the rule is right about real bricks.
- **The two readers** (`conn release --check` and `skridtvis/conn_ref_reader.py`) are written by the same project. The
  reference reader runs every vector of the three kinds a release carries, join, pair and model vectors: for each it
  compares the edges, and for a join vector also the turn rule's name and `held`; it does not compare the freedom
  (rotate, slide). It prints this coverage on every run, and checks the files against `SHA256SUMS`. It is a second
  implementation, not an independent audit.
- **`verdict` on real models.** Exit 1 means the check found an error, which on real models is most often a gap in
  the connector data rather than a fault of the model (a joint by a kind the data lacks or has unverified: minifig
  arms, hinge fingers, hoses). The table below is a run of `tools/verdict_sample.py` on the sample it names
  (`tools/verdict-sample.txt`, 102 public model files of the LDraw Official Model Repository, which you download
  yourself). **These figures were made before the last changes to `verdict`**, on LDraw update 2026-10 and the
  shadow library whose `p/` and `parts/` are those of commit 9b1131fb1991f8c0bfc072325e4e12f6271aba35; this version
  reads a model in pieces as `incomplete` rather than `ok`, so they move, and they are to be measured again on the
  pinned inputs named under "Coverage and trust". Run the command below to get the figures of the copy you hold:

  | status | models | share |
  |---|---|---|
  | ok | 31 | 30.4 percent |
  | not ok (exit 1) | 67 | 65.7 percent |
  | incomplete (exit 3) | 4 | 3.9 percent |

  | error code | issues | models with one | issues naming a part without any connector row |
  |---|---|---|---|
  | OVERLAP | 574 | 40 | 310 |
  | NOT_HELD | 447 | 48 | 186 |
  | FLOATING | 164 | 40 | 0 |
  | TIPS | 1 | 1 | 0 |

  An error naming a part without any connector row is most likely a gap in the data (a lower bound: a part may
  have rows and still lack the one its joint needs). Run it again with
  `python3 tools/verdict_sample.py tools/verdict-sample.txt FOLDER --jobs 4`, where FOLDER holds the downloaded
  models; about 7 minutes with four processes.

- **The overlap method.** Overlaps are read on a voxel model of each part's mesh (1 LDU cells, a finer pass near the
  contact), with the cells next to the surface eroded so that faces in contact do not count: an interpenetration
  shallower than about 1 to 2 LDU, and a wall thinner than about 3 cells, are not seen. A part too large for 64
  million cells at 1 LDU is gridded at 2 or 4 LDU; a part whose solid has no cell deep inside it reads no overlap
  at all. Both are named under "this run:" when such a part is read, and the verdict is then not `ok`. A scaled or
  sheared placement is read through its matrix's true inverse and named too. The finer pass is skipped when both
  parts sit on the grid. Axle and pin holes the connector data declares (its female `axlehole` and `pinhole` rows)
  are carved out of the solid before overlap is read, so a wrong connector row can hide an overlap. Every verdict
  lists these limits in its `limits`.

## What it is not

- Not a model editor, a renderer for users, or a building instruction generator.
- Not a stability or strength analysis. `verdict` reads the model as one rigid body standing on its lowest points; it
  knows nothing of clutch, friction or loads. Do not rely on it for anything that matters physically: it says what
  the connector data and the geometry show, and every verdict lists what it did not check (`limits`).
- It reads LDraw text (`.ldr`, `.mpd`) only. It does not read or write any editor's own container format, and it
  uses no data from any closed editor.
- It does not include the LDraw parts library or the LDCad shadow library. You download both yourself (below).
- "Held" means "joined by a connector pair the data knows". A friction fit the data does not describe reads as not
  held. Parts embedded in a model file are not checked (the verdict counts them and says incomplete). An embedded
  block without a part header is read as a submodel; faces it draws itself (a flexible hose or rubber band drawn
  as geometry, a custom part without its header) are not read, and the verdict says so (`NOT_READ`, incomplete),
  as it does for a type 1 line too short to place a part.
- It is not a static type-checked or linted code base: the modules are large and written for one engine.

## Known gaps

Seven gaps are known and left open in this first cut, each for its own later change:

- Clip, finger, generic and sphere snaps reached through a mirrored reference are not inherited unless the meta
  states its mirror attribute (LDCad's documented default); 443 parts carry fewer such rows than with a `cor` default. These
  rows ship `verified: false` either way.

- On real models `verdict` says `not ok` far more often than the model is at fault: on the sample above about two
  thirds of the official models read `not ok`. Most of those errors are gaps in the connector data (a joint by a
  kind the data lacks or has unverified), not parts that are really loose. An error of `NOT_HELD` or `FLOATING` says
  what was found, that no support was found for the part or group, not why: read it as "the data shows nothing
  holding this up", never as proof that the part is in the air.
- A hollow-stud bore that a correction row writes (`source` `override` or `patch:...`) is not measured against the
  part's mesh: the measurement runs on the shadow library's declared bores and the engine's derived ones, before the
  corrections are applied, so such a row is verified on its declared position, axis and `caps` alone, without the
  through-bore rule (rules.md 1.7, item 3, says so). The measured bores named above are those two kinds only. A
  consumer that wants measured bores only can leave correction rows out by their `source`.

- A model in loose pieces is not an error. A part or a group that no connector holds but that rests on another part
  or on the floor is a warning (`NOT_HELD`, `FLOATING`), not an error. Such a model is never `ok`: tipping is read on
  one piece only, so for a model in pieces it is not read, `limits` says so under "this run:", and the verdict is
  `incomplete` (exit 3), not `not ok`. Whether a model in pieces should be `not ok` is left open for a future change
  of the exit contract.

- The JSON output of `verdict` (`skridtvis.verdict/2`) has no JSON Schema yet, and the release manifest's
  `contract_revision` is not explained in the release itself. The verdict's fields are documented in the module and
  in this README.
- The package keeps module state and does work when it is imported (it reads the library folders and keeps caches
  per process). It is not thread-safe: read models from one thread, with one library setting per process.
- There is no lint configuration and there are no type hints, and the large modules stay large.

## Relation to the LDCad Shadow Library

The shadow library, by Roland Melkert and contributors, is the source of almost all of this data, and it is an active
project with its own contribution route (https://github.com/RolandMelkert/LDCadShadowLibrary). This package reads it
at run time; it does not ship a copy. Its corrections are kept apart from the shadow library's own rows: every
connector in a release names its `source` (`shadow`, `derived`, `override`, `patch:hand`, `patch:scan`, `sets`) and
whether LDCad data is under it (`ldcad`), so a consumer who wants the shadow library's data alone can keep only the
`shadow` rows. The shadow library takes corrections through its own repository (its `CONTRIBUTING.md`); this package
keeps its corrections as a separate layer, so each can be judged and offered on its own. None of them has been
offered upstream yet. When a newer shadow library adds a row a correction also adds, the release refuses or reports
the duplicate when it is cut.

## Related work

- LDCad and its snap metadata (https://www.melkert.net/LDCad/tech/meta): the connector model this package uses.
- ldrawjs-utils (https://github.com/ldrawjs/ldrawjs-utils): per-part connector JSON exported from the same shadow
  library.
- BrickNet (Kulits and Schmid, https://arxiv.org/abs/2604.22984): its own connector annotation of LDraw parts, mesh
  collision and connectivity validity.
- BriConstrain (https://arxiv.org/abs/2611.33135), BrickFlow (https://arxiv.org/abs/2611.17321), BrickBench
  (https://arxiv.org/abs/2610.12452), LTRON (https://github.com/aaronwalsman/ltron): research that reads LDraw
  connectivity, snapping tolerances or physical validity.
- Emmet (https://github.com/barrymortenson/emmet): a connection model from the same shadow library's primitives,
  tolerances, and a `broken-*` golden test project per rule; the nearest neighbour of `verdict`.
- lug-layout (https://github.com/SirajChokshi/lug-layout): marks connectors measured from geometry as inferred and
  infers hollow-stud bores, the nearest neighbour of this package's `verified` flag and measured bores.
- The LDraw Part Snapping Language Extension (https://wiki.ldraw.org/wiki/Part_Snapping_Language_Extension), an
  unofficial specification of snap metadata.
- ldraw-verify (https://github.com/MagicIndustries/ldraw-verify, which publishes an audit on a sample of official
  models), Brickyard (https://github.com/ReillyBova/brickyard), LDInspector, BrickSim, BrickGPT, JBrickBuilder's
  connection model, SR 3D Builder, and the model checks built into closed editors: rule checkers, collision and
  floating-part checks, and connectors derived from LDraw primitives.
- For real stability analysis of brick structures see the literature, for example Legolization (Luo and others, 2015)
  and StableLego (https://arxiv.org/abs/2402.10711).

## Install

It uses the Python standard library only. Python 3.9 or newer (the shipped tests were run on 3.9.6 and 3.15.2).

    pip install .            # or run from this folder: python3 -m skridtvis ...

## What you must download, and the variables you must set

1. **The LDraw parts library** (complete library, a zip of about 137 MB):
   https://library.ldraw.org/library/updates/complete.zip . Unzip it; the folder named `ldraw` holds `parts/` and
   `p/`. Set `SKRIDTVIS_LDRAW` to that folder. Its CAreadme.txt carries the library's licence. The tests and every count here
   were run on the library of update 2026-11, the file the tests workflow pins by its SHA-256; the complete zip moves with every update, so the tests that pin counts skip
   themselves on another update, naming the one they expect. A library with files missing (a partial copy, a failed
   unzip) is caught part by part: `verdict` reads a part whose shape references a file the library lacks as
   `NOT_READ`, naming the files, and the verdict is incomplete.
2. **The LDCad Shadow Library**, the connector data (CC BY-SA 4.0, by Roland Melkert and contributors):
   https://github.com/RolandMelkert/LDCadShadowLibrary (clone or download it). Set `SKRIDTVIS_SHADOW` to the folder that
   holds its `p/` and `parts/`. A folder is checked at start against the shadow library of 2026-12 and refused when
   it falls short: it must hold both folders and the stud, axle and pin primitives with their snap lines, and its
   non-empty part files and primitives are counted against reference counts (3,349 and 87) with a stated tolerance
   of 10 percent, so at least 3,015 part files and 79 primitives. Half a library is refused; a library at most 10
   percent short of the reference passes, so a copy that lacks a few files is not caught by this check. The tests
   and every count here were run on commit 9b1131fb1991f8c0bfc072325e4e12f6271aba35, the commit the tests workflow
   pins. A release built from a git checkout records the commit in its manifest.

A command that needs a library folder and finds the variable unset, or set to a folder without `parts/` and `p/`,
stops with exit code 2 and a message saying what to set.

Other variables, all optional: `SKRIDTVIS_SOLID_CACHE` and `SKRIDTVIS_MASS_CACHE` (cache folders, default beside the LDraw
folder, so its parent must be writable), `SKRIDTVIS_IO_CACHE` (where parts embedded in a model file are unpacked, default
`~/.cache/skridtvis/embedded-parts`). The caches (`skridtvis-partinfo-cache.*.json`, `skridtvis-solid-cache.*`,
`skridtvis-mass-cache.*`) are keyed on the code that writes them and on a stamp of both libraries' files (every
file's name, size and time); an older key
is not read again and may be deleted freely. `SKRIDTVIS_CONN_LEARNED` is not supported by this package: every command
that reads connector data stops at once with exit 2 and a message when it is set.

    export SKRIDTVIS_LDRAW=$HOME/ldraw
    export SKRIDTVIS_SHADOW=$HOME/LDCadShadowLibrary

## Use

Check a model (try it on the fixtures in a checkout of the repository, not in an installed wheel:
`tests/fixtures/verdict/clean-stud.ldr`, `broken-overlap.ldr`):

    python3 -m skridtvis verdict model.ldr
    python3 -m skridtvis verdict model.mpd --json            # the schema is skridtvis.verdict/2
    python3 -m skridtvis verdict model.mpd --json --schema 1 # the earlier output, every contact an unproven joint
    python3 -m skridtvis verdict model.ldr --release DIR     # joints from a release folder instead of the live data

The exit code is 0 when the check is ok, 1 when it found an error (an overlap; a part or a group of parts that no
connector holds and for which no support was found, neither the floor nor a part that is held up; a one-piece model
that tips over; on real models often a gap
in the data, see above), 3 when the check is
incomplete (parts it could not read or check, or a pass that was cut), 2 when the command could not run or
refused its input. The JSON says the same in `status` (`ok`, `not ok`, `incomplete`). Error codes: `OVERLAP`,
`FLOATING` and `NOT_HELD` with no support found ("no support was found for it: ..."), `TIPS`. A part or a group
that no connector holds but that stands on the floor or rests on or against another part is a warning only
(`NOT_HELD`, `FLOATING`); a model in several loose pieces is then `incomplete`, exit 3, because tipping is not read
for it (`limits` says so), never `ok` (see "Known gaps"). A balance reading that was skipped or cut short is named
in `limits` the same way. Warnings include `UNPROVEN_JOINT`, `FAINT_OVERLAP` (an interpenetration only the fine pass sees),
`UNKNOWN_PART` and `NOT_READ` (a part, pair, line or pass the check could not read, with its cause; it makes the
verdict incomplete). Each verdict's `limits` lists the
method's blind spots and, under "this run:", what this run did not read.

With `--release DIR` the joints are read from the release's part files, but the command still needs both library
folders: part geometry, the contact classifier and the seated allowance read the live data.

The package keeps module state (the library folders are read when it is imported, and caches are kept per process):
read models from one thread, with one library setting per process.

A part's connectors in plain words:

    python3 -m skridtvis card 3001
    python3 -m skridtvis conn points 3001

Cut a connection release and check it:

    python3 -m skridtvis conn release /some/empty/place/0.1.0     # --version V, default the package's version
    python3 -m skridtvis conn release --check /some/empty/place/0.1.0
    python3 skridtvis/conn_ref_reader.py /some/empty/place/0.1.0

A full cut reads every part in the library: about 12 minutes on one core of a recent laptop, single process. A wrong or
missing library folder stops it at the start, not at the end. A
`verdict` on a model of a few hundred parts takes seconds once the caches are warm.

## Words

- **verdict**: the model check's answer. **card**: a part's connectors in plain words.
- **release**, **cut**: one versioned folder of the connection data.
- **verified**: a stud-system connector that passes rules.md 1.7 (by its place on a primitive, or, for a single
  anti-stud, by its shape alone). **held**: joined by a connector pair.
- **four**: a stud-sized round part gripped between four studs (rules.md 1.9).
- **LDU**: the LDraw unit (studs sit 20 LDU apart, a stud is 12 LDU across, a plate is 8 LDU high).

## Mining tools

`tools/` holds tools that read model files you download yourself (for example from the LDraw Official Model
Repository) and write tables of part-pair poses: `omr_mine.py` (reads the models), `omr_pairs.py` (the poses of part
pairs), `omr_agg.py` (aggregates),
`omr_credits.py` (the credit list of the models read), and the tools named `conn_*_from_sets.py`, which turn the
aggregates into correction rows of provenance `sets`. This package ships none of those tables and no such row.
Rows you make this way are derived from the models you read: credit them under their licences, which
`omr_credits.py` lists. Each tool's own `--help` says what it reads and writes.

## Layout

Every file and folder at the top of this repository and in the package folder `skridtvis/` (a test keeps this list equal
to those two levels; a folder below them, such as `tests/fixtures/`, is named by its parent only):

- `skridtvis/__init__.py`: the version. `skridtvis/__main__.py`: the commands. `skridtvis/verdict.py`: the model check;
  `skridtvis/verdict_release.py`: its joints read from a release folder instead.
- `skridtvis/conn.py`: reading the shadow library, the corrections, the derived rows, and the meet rule.
  `skridtvis/conn_kinds.py`: the connector kinds and their turn rules. `skridtvis/conn_contact.py`: what a contact that no
  connector joins means.
- `skridtvis/conn_release.py`, `skridtvis/conn_release_files.py`, `skridtvis/conn_release_check.py`, `skridtvis/conn_vectors.py`,
  `skridtvis/conn_vectors_kinds.py`, `skridtvis/conn_ref_reader.py`: cutting, checking and reading a release.
  `skridtvis/schemas/`: the release's JSON Schemas and their validator.
- `skridtvis/ldraw.py`, `skridtvis/ldr_io.py`, `skridtvis/mesh.py`, `skridtvis/solid.py`, `skridtvis/trueshape.py`: reading LDraw files,
  parts' meshes and their solids. `skridtvis/touch.py`: where two meshes touch. `skridtvis/mass.py`, `skridtvis/stand.py`: weight
  and standing.
- `skridtvis/joint.py`, `skridtvis/lattice.py`: joining a part to another by their connectors, and the stud-up grid.
- `skridtvis/mined.py`: loaders for the tables the mining tools build. `skridtvis/provenance.py`: what code made an output.
- `skridtvis/conn_overrides/`: the corrections (format in its README). `skridtvis/conn_rules.md`: the rule text.
- `tools/`: the mining tools and the sample run. `tests/`: the tests and their fixtures.
- `LICENSE`, `LICENSE-DATA`, `NOTICE`: the licences. `pyproject.toml`, `MANIFEST.in`: the package's build.
  `CHANGELOG.md`, `RELEASING.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `README.md`, `.github/`:
  the project's own files.

## Tests

From this folder, with the two variables set:

    python3 -m unittest tests.test_verdict tests.test_verdict_read tests.test_conn tests.test_conn_words \
        tests.test_conn_contact tests.test_main tests.test_cache_keys tests.test_conn_guards \
        tests.test_tools                                    # about a minute
    python3 -m unittest discover -s tests -p "test_release_*.py"   # the release text
    python3 -m unittest discover -s tests -p "test_input_*.py"     # reading input
    python3 -m unittest discover -s tests -p "test_bounds_*.py"    # work bounds and caches
    python3 -m unittest tests.test_conn_release            # builds small releases
    python3 -m unittest tests.test_conn_release_library    # builds the whole release once

Without the two variables the tests that need a library skip, saying which variable is missing.
`.github/workflows/tests.yml` runs every line on the pinned downloads of both libraries: the LDraw update and the
shadow library commit named under "Coverage and trust", the inputs every count in this README is stated for; the
input and bounds tests run once more without the variables, and the last two lines run in jobs of their own: the
small releases on Linux with Python 3.13 on every push, the whole release only weekly and on demand, on Linux
with a swap file added, for memory (`RELEASING.md` asks for it, green on the commit, before each release). The whole-release build runs in one
process by default and needs about 7.5 GB of memory and about 11 minutes; `SKRIDTVIS_TEST_WORKERS` sets a number of worker
processes (at most one per core) that warm its caches first, a little faster and with more memory in all (about
9.2 GB with two). The small releases need about 5 GB. When LDraw publishes a new update the LDraw pin fails by design
until it is moved (`RELEASING.md`).

## Licences

Code: Apache-2.0 (`LICENSE`). Connection data, the rule text and every release cut with it: CC-BY-SA-4.0
(`LICENSE-DATA`). A copy or adaptation of the data is shared under CC-BY-SA-4.0 with its attribution kept. Whether a
program that reads a release at run time is itself an adaptation depends on what it copies out of the data; a
program that copies a substantial part of it into its own output shares that output under CC-BY-SA-4.0 (this is not
legal advice). Credits,
trademark notices and what comes from where: `NOTICE`.
