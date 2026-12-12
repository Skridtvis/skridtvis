# Changelog

## 0.1.0 (the first public version)

The first version published. Earlier version numbers were never public. A release's `version` defaults to the
package's version; the version marks in the rule text (for example "0.2.0" beside a section) date the rules from
before publication and are kept as the rules' own history, not as versions of this package.

- Connection data read from the LDCad Shadow Library, with this package's corrections (`skridtvis/conn_overrides/`, each
  row naming how it was made), and the rows the engine derives from LDraw geometry (tubes, hollow-stud bores).
- `python3 -m skridtvis conn release OUT`: the data as static, versioned JSON with join vectors, the rule text and the
  attribution, covered by a SHA-256 list; `conn release --check` and the reference reader `skridtvis/conn_ref_reader.py`.
- `python3 -m skridtvis verdict MODEL`: overlaps, floating and unheld parts, unproven contacts and tipping of a one-piece
  model; exit 0 ok, 1 not ok, 3 incomplete, 2 the command could not run. A part held by no connector is an error when
  no support is found for it and a warning when it rests on something; a model in loose pieces is incomplete, as
  its tipping is not read. What it could not read
  is said and keeps the verdict from `ok`: a part whose library files are missing, a type 1 line too short to place
  a part, an embedded block without a part header that draws faces, a part gridded coarser than 1 LDU or with no
  cell deep inside its solid, and a placement with a scaled or sheared matrix.
- `python3 -m skridtvis card PART`, `python3 -m skridtvis conn points PART`.
- Mining tools (`tools/`) that read model files you download and write tables of part-pair poses; no mined table
  ships.
