# Releasing

A release of this package is a tagged commit on the main branch whose tests pass, and, optionally, a connection data
release cut from it.

1. Set the version in `skridtvis/__init__.py` and add its section, with the date, to `CHANGELOG.md`.
2. Run the whole test suite with both libraries set (README, "Tests"), on the oldest and the newest supported Python.
   This includes the full-library check, `python3 -m unittest tests.test_conn_release_library`, which builds the whole
   release once and checks it with both readers. It does not run on every push, for memory: the build needs about
   7.5 GB in one process, more than a hosted Linux runner leaves for the tests without swap. The tests workflow runs
   it once a week and on demand, in its own job with a swap file added first: before each release, run the workflow
   by hand from the Actions tab on the commit to be tagged and wait for that job to pass. The release lines run in CI
   on Python 3.13 only (they need a swap file, which the 3.9 container cannot add): run
   `python3 -m unittest tests.test_conn_release` on 3.9 locally before each release.
3. Cut a connection release into an empty folder and check it with both readers:

       python3 -m skridtvis conn release OUT/VERSION
       python3 -m skridtvis conn release --check OUT/VERSION
       python3 skridtvis/conn_ref_reader.py OUT/VERSION

   Every check must pass and none may report zero cases.
4. Commit with a sign-off, tag `vVERSION`, and publish the release folder (zipped, with its SHA-256) beside the tag.

## The two library pins, and moving them

The tests workflow (`.github/workflows/tests.yml`) runs on two pinned inputs, the ones the README's counts are stated
for: the LDraw complete library, pinned by the SHA-256 of `complete.zip`, and the LDCad Shadow Library, pinned by a
full commit.

**The LDraw pin fails on every LDraw update, by design.** LDraw serves the complete library at one address that moves
with every update and keeps no versioned copy of it, so the day LDraw publishes an update the download no longer
matches the pinned hash, and the workflow stops at that step, saying so. Nothing is wrong with the code; the pin has to
be moved. To move it:

1. Download `https://library.ldraw.org/library/updates/complete.zip`, unzip it, and note the update it holds (the
   `!LDRAW_ORG ... UPDATE` line of `ldraw/LDConfig.ldr`, and the newest part update a release cut names in its
   manifest's `ldraw_release`).
2. Run the whole test suite on it (README, "Tests"). The tests that pin counts skip, naming the update they expect:
   rerun them with `PINNED_LDRAW_UPDATE` in `tests/test_conn_release.py` set to the new update, and replace each pinned
   count with the new library's figure, saying in the test's comment what it was before.
3. Cut a release and check it (above), and rerun the sample (`tools/verdict_sample.py`, README "What the checks
   show"). Replace every count the README states, and the update and shadow commit named beside them.
4. Put the new SHA-256 of `complete.zip` in `LDRAW_COMPLETE_SHA256` and the update's name in the comment above it,
   and commit all of it together, so the counts, the tests and the pin always name the same inputs.

The shadow library pin moves the same way: a new full commit in both `checkout -q` lines of the workflow, the suite
and a cut rerun on it, and the README's counts and its named commit replaced together.
