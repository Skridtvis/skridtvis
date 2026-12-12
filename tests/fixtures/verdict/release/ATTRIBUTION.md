# Attribution

This release is derived data, licensed under the Creative Commons
Attribution-ShareAlike 4.0 International licence (CC-BY-SA-4.0):
https://creativecommons.org/licenses/by-sa/4.0/legalcode
(summary: https://creativecommons.org/licenses/by-sa/4.0/). A copy or an
adaptation of this release is shared under the same licence, with this
attribution kept and the changes made stated.

## Licensor

- This release, and the project's own contribution to it (the corrections,
  the rows the engine derives, the rule text `rules.md`, the test vectors
  `vectors.json` and the manifest), is made by the skridtvis project.
  Copyright 2026 WLWYB Global Kft.
- It is licensed under CC BY-SA 4.0 by that holder for the project's own
  contribution, and passed on under the same licence for the material of the
  sources below, whose creators keep their own copyright.

## Disclaimer of warranties

This release, and the material of every source below, is offered as-is and
as-available, without warranties of any kind, as section 5 (Disclaimer of
Warranties and Limitation of Liability) of the CC BY-SA 4.0 legal code says
(https://creativecommons.org/licenses/by-sa/4.0/legalcode#s5); a copy of this
release keeps this notice. Its connector rows describe how parts are meant to
join; they are not a safety or strength assessment.

## Sources

## LDCad Shadow Library

- Creator: Roland Melkert and contributors. Copyright (c) Roland Melkert and
  contributors.
- Work: the LDCad Shadow Library, https://github.com/RolandMelkert/LDCadShadowLibrary
- Licence: CC BY-SA 4.0, https://creativecommons.org/licenses/by-sa/4.0/
- The copy this release was cut from: the manifest's `shadow_library` (a
  hash of its files' content, and its git commit when it was cut from a git
  checkout).
- Changes made: the library's `!LDCAD SNAP_*` meta lines (on a part's own
  shadow file or inherited through its LDraw subfile tree) are parsed and
  re-expressed in this release's own JSON schema, one shape per row; those
  rows carry `source` `shadow`. The engine's own rows listed under "What the
  engine derived itself" below are built beside them. A correction file may
  copy a shadow row, or write its row in a shadow row's values (its note
  says which); those rows carry `ldcad` true, whatever their `source`, and
  are the library's content too. No other content of the library is
  included.

## LDraw Parts Library

- Creator: LDraw.org and the part authors and contributors each part file
  names. They are credited by reference: each part file names its author on
  its `0 Author:` line and its later contributors on its `0 !HISTORY` lines,
  in the LDraw update the manifest's `ldraw_release` names, and this release
  names no one in their place. A copy of this release keeps this reference.
  The parts whose own geometry a row of this release was measured or derived
  from are the parts listed at the end of this file and the parts whose rows
  carry `source` `patch:hand`.
- Work: the LDraw.org Parts Library, https://library.ldraw.org/ (see also
  https://www.ldraw.org/).
- Licence: each part file carries its own licence line, CC BY 2.0
  (https://creativecommons.org/licenses/by/2.0/) or CC BY 4.0
  (https://creativecommons.org/licenses/by/4.0/).
- The library update this release was cut from: the manifest's
  `ldraw_release`.
- Used for: the part index (every ref under `parts/` and `parts/s/`), a
  part's own subfile tree (to inherit a child's shadow-declared snaps up
  through scale/mirror-aware transforms), moved-to redirects (`~Moved to`
  titles) and alias files (`=` titles, `Part Alias` / `Shortcut Alias`), the
  primitive placements the derivations below read, and a part's own geometry
  where a row is measured or read from it (the clear depth of a hollow-stud
  bore, and the rows a hand correction wrote from the meshes, `source`
  `patch:hand`).
- Changes made: the rows whose `source` is `derived`, and the measured rows
  above, are derived from the part files' content, so they are a
  modification of it; they are measurements and positions, never a copy of a
  part file, a mesh or a triangle, none of which is included.

## Trademarks

LDraw(TM) is a trademark owned and licensed by the Estate of James Jessiman.
LEGO(R) is a trademark of the LEGO Group of companies which does not sponsor,
authorize or endorse this project. DUPLO, TECHNIC, QUATRO, SCALA and the
other LEGO Group names used to describe parts are trademarks of the LEGO
Group. Hubelino is a trademark of its owner. This project is not affiliated
with, sponsored or endorsed by the LEGO Group, LDraw.org, or the author of
LDCad and the LDCad Shadow Library.

## What the engine derived itself

Five derivations produce snaps that no Shadow Library meta line states.
Each shape in the per-part JSON names its own `source` (rules.md
section 6): `derived` marks these, `shadow` the Shadow Library's own rows,
and `override`, `patch:<tag>` and `sets` the corrections. The parts that
carry at least one derived snap are also listed at the end of this file.

1. **Underside tubes**. The open-tube
   primitives `stud4.dat`, `stud4a.dat` and `stud18a.dat` carry no female
   snap of their own in the Shadow Library: `stud4.dat`'s own `SNAP_CYL`
   is commented out there (its note: "Needs multi matching feature to
   prevent unwanted snapping when combined with e.g. plates"),
   `stud4a.dat` has no snap meta, and `stud18a.dat` states only a live
   MALE, `SNAP_CYL [gender=M] [caps=one] [secs=R 7 2 _L 8 2]` (the tube's
   outside). Where no existing female already covers the cavity, the engine
   derives one female `cyl` snap, `R 6`, per tube instance, its length the
   primitive's 4 LDU scaled by the Y scale of its own reference chain.
   A tube scaled across (its X and Z scale unequal beyond 2 percent, or
   its bore not of radius 6 within 1.0 LDU; the only ones in the LDraw
   library are in Duplo parts, which are not in this release) is not an
   anti-stud and derives nothing.
   Other tube primitives do carry a live female in the Shadow Library and
   are not derived: `stud4o.dat`, `stud4od.dat` and `stud16.dat` declare
   `SNAP_CYL [ID=aStud] [gender=F] [caps=A] [secs=R 6 4]`.
2. **Fallback studs and anti-studs** (the geometric fallback). A part for
   which the Shadow Library and inheritance give nothing at all gets one
   `R 6` snap per upward-facing stud primitive (male, the System top-stud
   primitives `stud.dat`, `stud2.dat`, `stud2a.dat` and their family) or
   open-tube primitive (female: `stud4.dat`, `stud4a.dat`, `stud18a.dat`
   only) found in its tree, its length the primitive's 4 LDU scaled by
   the Y scale of its reference chain; a female only where the tube is of
   System size, as in item 1.
3. **Hollow-stud bores**. The Shadow Library declares the bore of
   `stud2.dat` (`SNAP_CYL [ID=studO] [gender=F] [caps=one] [secs=R 4 4]
   [pos=0 -4 0] [ori=1 0 0 0 -1 0 0 0 -1]`) and, by its own note, leaves
   the bore of `stud2a.dat` to each part. At every `stud2a.dat` placement of
   System size whose stud the part itself keeps as a stud, whose bore holds
   none of the part's own males, which the part's own geometry (every
   triangle and quad of its subfile tree) leaves clear at least 1.0 LDU
   deep, and which no female of the part already covers, the engine derives that
   same bore: one female `cyl` snap, `R 4`, at the stud's tip, pointing in,
   its length the measured clear depth, never more than the primitive's
   4 LDU scaled by the Y scale of its reference chain, `caps=none` when it
   is open at its far end (rules.md 1.7, how a bore is measured).
   The same measurement decides whether a hollow-stud
   bore the Shadow Library declares is verified, at what depth and with
   which `caps`; that is a reading of declared data, not a derivation.
4. **The stud of a two-section composite male**. Where a part's
   own shadow declares a stud together with the body under it as one shape
   (6141's `[R 10 3, R 6 4]`) and the stud section spans a stud primitive's
   placement exactly, the engine derives the stud as its own male snap, `R 6 4`.
5. **A named composite's anti-stud section**. For the one
   composite shape the engine has checked by hand (4070's `[R 4 8, S 6 12]`),
   the `S 6 12` end section, the brick's back opening, is derived as its
   own female snap from the mouth inward, in the eight files of the 4070
   family only (keyed by part, never by profile).

Nothing else in this release is the engine's own invention.

## Generated

version verdict-fixtures, 2026-12-11T08:42:17Z

## Parts carrying engine-derived snaps

3 part files (release names):

```
3001, 3795, 3832
```
