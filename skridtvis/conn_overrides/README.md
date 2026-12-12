# conn_overrides

Corrections to the connection rows the engine reads from the LDCad shadow library and derives from LDraw
geometry. Data, licensed CC BY-SA 4.0 like every release (see NOTICE). Two kinds of file, one per part, named
by the part's canonical name (a `/` in a subfile's own name, e.g. `s/3001s01`, is written `s_3001s01`):

## Patch files, `<part>.patch.json` (the usual kind)

A patch corrects a part's computed rows without replacing them (`skridtvis/conn.py`, `_apply_patch`):

- `drop`: rows to remove, each matched by `gender`, `kind` and `pos` (within 0.5 LDU); a field left out matches
  any value.
- `add`: rows to append, written like a connection row of the release (`kind`, `gender`, `pos`, `R`, `secs`,
  and where needed `caps`, `id`, `group`, `slide`, `match`, `seat`, `turns`).
- `from`, on every `add` and `drop` row (and on every row of a full override): how the row was made, one of
  `hand`, `scan` or `sets` (below). Required: the loader refuses a row without it.
- `_note` (and `_note_<topic>` for a second correction on the same part): what the rows correct and how they
  were measured, in words. Every file carries at least one; a test refuses a file without it.

A patch merges with the part's other rows: what it does not drop stays.

How a row was made is read from its `from` field, never from the note, and shipped per row as `source`
(`skridtvis/conn_kinds.py`):

- `patch:hand` (`from: hand`): written by hand. The file's `_note` says from what: the LDraw meshes, measured or read (the
  part's own, or the part placed against other LDraw parts; a reading where the mesh shows a feature but gives no
  number), or a row of the shadow library
  copied or used as the template (those files are named in `conn_kinds.COPIED_FROM_SHADOW`, and their rows ship
  `ldcad` true);
- `patch:scan` (`from: scan`): written by `tools/conn_gap_scan.py` from the part's mesh;
- `sets` (`from: sets`): written by a mining tool in `tools/` from the poses built models put the parts in.
  This package ships no such row: the mining tools ship, and a user builds those rows from models whose licence
  allows it.

## Full overrides, `<part>.json` (rare)

`{"_note": ..., "conns": [...]}`. A full override replaces every other source for that part; it does not
merge. It is kept for a part with no shadow data anywhere in its subfile tree and no geometry the engine can
derive from. Shipped as `source: "override"`.

## Underside tubes

Not an override: every part's underside open tube gets a derived female row in code (`skridtvis/conn.py`,
`_derive_tube_conns`), because `stud4.dat`'s own snap is commented out in the shadow library and an
override would replace the rest of the part's rows rather than add to them.

## Attribution

Positions, radii and profile shapes follow the conventions of the LDCad Shadow Library, which the engine
reads from your own copy (`$SKRIDTVIS_SHADOW`, not included here):
Copyright (c) Roland Melkert and contributors, LDCad Shadow Library, licensed CC BY-SA 4.0,
https://github.com/RolandMelkert/LDCadShadowLibrary (more at https://www.melkert.net/LDCad/).
