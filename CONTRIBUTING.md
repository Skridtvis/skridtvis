# Contributing

Issues and pull requests are welcome at https://github.com/Skridtvis/skridtvis.

- **A wrong connector.** Say which part, which connector, and what the LDraw geometry shows. If the error is in the
  LDCad Shadow Library itself, it is best fixed there first (https://github.com/RolandMelkert/LDCadShadowLibrary);
  this package keeps its own corrections in `skridtvis/conn_overrides/` (the format is in that folder's README). Every
  correction row carries its provenance in its `from` field.
- **The rule text.** `skridtvis/conn_rules.md` is normative and versioned. A change to it comes with vectors that pin it
  (`skridtvis/conn_vectors.py`) and must pass the release checker (`conn release --check`) and the reference reader
  (`skridtvis/conn_ref_reader.py`). Both are written by the same project: they catch a reader that drifts from the
  vectors, not a rule that is wrong.
- **Code.** Standard library only, Python 3.9 or newer. Run the tests in the README before sending a change.
- **Data.** Never copy data from a closed editor or from any source whose licence does not allow it. Rows measured
  from built models with the mining tools in `tools/` are not part of this package's data; do not send them here.

## Licences and sign-off

Code you contribute is licensed Apache-2.0; data and rule text CC-BY-SA-4.0 (see `NOTICE`, which also names the
copyright holder). Contributions are accepted under the Developer Certificate of Origin 1.1
(https://developercertificate.org/): by adding a `Signed-off-by: Your Name <address>` line to each commit message
(`git commit -s`) you certify that you wrote the change or otherwise have the right to submit it under these
licences. A pull request whose commits are not signed off is not merged.

## Conduct

See `CODE_OF_CONDUCT.md`.
