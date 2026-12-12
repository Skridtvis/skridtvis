# Security

## Supported versions

Only the newest release of this package (and the main branch) gets security fixes. Older releases do not.

## Reporting a problem

Report a security problem privately, never in a public issue, by one of these routes:

- GitHub's private vulnerability reporting for this repository, https://github.com/Skridtvis/skridtvis (the
  repository's security tab, then "Report a vulnerability");
- e-mail to opensource@skridtvis.com, or, if that address does not answer within a week, to wlwyb@wlwyb.com.

Both reach the maintainers only. This route is for security problems; a conduct report goes by e-mail as
`CODE_OF_CONDUCT.md` says, not through the vulnerability form.

## What this package does with untrusted input

Model files are untrusted input. What this package does with them:

- A part reference that is absolute, names a drive (`C:/x.dat`, `c:x.dat`) or a network share, or climbs out with
  `..` is never read (it reads as an unknown part); a backslash is read as a folder separator, as LDraw writes
  `s\3001s01.dat`. Parts embedded in a model file are unpacked only under names that stay inside the cache folder.
  This is tested on macOS and Linux; Windows device names (`CON`, `NUL`) are not refused by name.
- Embedded parts are unpacked into the user's own cache folder (`~/.cache/skridtvis/embedded-parts`, readable by the user
  only), not a shared temporary folder.
- Expanding submodels is counted before it is done, and the work a file can cause is bounded before it is done: a
  file is refused at once, with a message (exit 2), when it would place more than 200,000 parts once its submodels
  are expanded, or more than 10,000 parts and more than 100 times the placement lines it holds (the 1,836 models
  of the LDraw Official Model Repository place at most about 10,800 parts, at most 3 per line written), or when the
  pair checks would do more work than a cap counted before any of it is done: more than 2,000,000 grid cells filled
  by the parts' boxes (a part placed at a huge scale), more than 4,000,000 pairs of parts sharing a cell, more than
  30,000,000 overlap samples, or more than 100,000,000 candidate connector pairs (those models reach about 63,000,
  1.2 million, 6.4 million and 45 million). A file over a cap is not read: it is refused with a message, exit 2.
  Within those bounds the work follows the file: the largest models take from seconds to about three minutes, and a
  file just under every cap can take longer.
- No cache is a pickle: caches are JSON or a JSON header with compressed cells, and nothing read from them is run.
  The mining tools write JSON only.
- Exit codes: 0 ok, 1 the model has an error, 3 the check is incomplete (parts it could not check, or a pass that was
  cut), 2 the command could not run or refused its input, including any internal failure. A traceback is never the
  answer to bad input: the release checker and the reference reader exit 2 with a message on a missing or unreadable
  release.
