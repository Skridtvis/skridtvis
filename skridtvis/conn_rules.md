# rules.md: when two snaps meet, and what freedom is left

*This text is licensed CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/), like the release it describes.*

Release rule, normative for the engine and for every consumer of the release. Written from the
engine (`skridtvis/conn.py`) at the commit named in the manifest. The release checker
(`skridtvis/conn_release_check.py`) and the reference reader (`skridtvis/conn_ref_reader.py`) implement this text and are
written by the same project, so their agreeing with the engine is a second implementation, not an independent audit.
Order of authority: `vectors.json` first, then this text, then the code. Where this text and either
implementation disagree, the vectors decide; a wrong vector or a wrong sentence here is fixed in the
source and shipped as a new version. Constants are defined in section 0; a few that belong to one
rule only are defined where that rule is written (`FOUR_TOL` in 1.9).

Sections marked *unverified in v0.x* describe what the code does; a consumer may read them but must
not snap on them.

## 0. Frame, units, constants

- LDU, LDraw part frame, -Y up. A snap is `(shape, pos, ori)`; its **axis is the snap's local -Y**,
  i.e. `axis = -(ori column 2)` for a row-major `ori` (the second column, negated): the normalised
  vector `(-ori[1], -ori[4], -ori[7])`.
- A shape's `secs` is a list of `[variant, radius, length]` laid end to end along the axis,
  starting at `pos` and running in the axis direction, or centred on `pos` when `center` is true.
  `variant`: `R` round, `S` square, `A` axle; `_L` and `L_` are read as `R`.
- World placement: `world_pos = part.rot * pos + part.pos`, `world_ori = part.rot * ori` (rot
  row-major, as on an LDraw type-1 line; a submodel's parts use their composed world transform).
- Every `ori` in the release is a proper rotation (orthonormal, determinant +1). Where the LDraw
  chain gives a reflection, the release negates the snap's local X column; nothing in this rule
  reads the sign of that column (section 1.1 step 6 reads it modulo 90 degrees). A placement may
  still be a reflection (a mirrored part); the rule reads only axes and positions from it.
- The **roll reference** of a placed snap is `(ori[0], ori[3], ori[6])` (its local-X column)
  projected perpendicular to the shared axis and normalised; if that projection is shorter than
  1e-6, `(ori[2], ori[5], ori[8])` (its local-Z column) is used instead.

| constant | value | meaning |
|---|---|---|
| `OVERLAP_MIN` | 1.0 LDU | minimum overlap along the axis; exactly 1.0 meets |
| `ACROSS_TOL` | 0.5 LDU | maximum distance between the two axes (or two centres for gen/sph) |
| `AXIS_COS` | 0.99 | `abs(dot(axis_a, axis_b))` must be at least this (about 8 degrees) |
| `RADIUS_TOL` | 1.0 LDU | "equal radius" for cylinders and ball sizes |
| `CLIP_RADIUS_TOL` | 1.5 LDU | radius window of a clip |
| `FGR_TOUCH` | 0.01 LDU | float allowance for hinge teeth touching |
| `CENTRE_SOCKET_R` | 16.0 LDU, exact within `EXACT_TOL` | the one female `S` radius that is the 2x2 centre kind (not "above" any radius; see 1.2) |
| `JUMPER_STUD_R` | 6.0 LDU | the male radius the centre socket additionally admits (a stud or an axle) |
| `EXACT_TOL` | 0.01 LDU | what "exactly" means: the centre socket's own radius, and every provenance item of the verified rule (1.7) |
| `STUD_PRIM_R` / `STUD_PRIM_LEN` | 6.0 / 4.0 LDU | the hand-declared stud's exact section, `R 6 4`, item 4 of the verified rule (1.7) |
| `COAXIAL_TOL` | 2.0 LDU | two female snaps of one part count as one contact (section 2) |
| `EPS_LEN` | 1e-6 LDU | float allowance on a length or radius comparison |
| `EPS_COS` | 1e-9 | float allowance on a cosine comparison |

Every comparison above (and every one below that reads "at least", "at most" or "equal") carries
one of these two epsilons, always in the permissive direction: a length or radius test reads
`ov >= OVERLAP_MIN - EPS_LEN`, `across <= ACROSS_TOL + EPS_LEN`, `|r_m - r_f| <= RADIUS_TOL +
EPS_LEN`; a cosine test reads `|dot| >= AXIS_COS - EPS_COS`. Without it, two readers of one rule
disagree at every integer threshold: a placement built from trigonometry (a 90-degree turn has
`cos = 6.123233995736766e-17`) lands a physical overlap of exactly 1.0 at `0.9999999999999996` or
`1.0000000000000004` depending on the stud. `EXACT_TOL` is a different, wider tolerance for a
value the rule states as "exactly" some number (the centre socket's radius, and every provenance
number in 1.7); it is never substituted for `EPS_LEN` or vice versa.

## 1. Do two placed snaps meet?

`meets(a, b)` is true when all of the following hold for the pair, by kind:

### 1.1 Cylinder with cylinder (studs, anti-studs, pins, holes, axles, bars in holes)

1. Genders are opposite: one `M`, one `F`. Call them `male` and `fem`.
2. Groups are equal (`male.group == fem.group`; two absent groups, both unset, count as equal).
3. Axes aligned: `abs(dot(axis_male, axis_fem)) >= AXIS_COS - EPS_COS`. Parallel and antiparallel
   are both allowed. **The direction of entry is not checked**, and `caps` plays no part: whether
   the male could physically reach the socket without passing through other geometry is collision,
   which is a consumer's own geometry, not this rule's.
4. Across: the distance from `male.pos` to the line through `fem.pos` along `axis_fem` is at most
   `ACROSS_TOL + EPS_LEN`.
5. Sections: project every section of both shapes onto `fem`'s axis as an interval (mapped by the
   *sign* of the dot product between the shape's own axis and `fem`'s axis only, never scaled by
   its magnitude: a section's length is carried across unchanged, whichever way its own axis
   points along the shared line). For every pair (female section `f`, male section `m`) that
   **fits** (1.2), compute `overlap = min(f.hi, m.hi) - max(f.lo, m.lo)`. The pair meets when the
   largest such overlap is at least `OVERLAP_MIN - EPS_LEN`. Touching end to end (overlap 0) never
   meets; `slide` does not change this. The **winning section pair** is the fitting pair with the
   largest overlap, found by taking the pairs in order, female sections in their `secs` order and,
   for each, male sections in theirs, and keeping a later pair only when its overlap is greater
   than the one kept so far by more than `EPS_LEN`: on a tie within `EPS_LEN` the first pair in
   that order wins (two equal overlaps computed under a turned frame differ by rounding, and the
   noise must not pick the family).
   Step 6 and section 3 read their families from it. (2825's boss hole, `[A 6 10, R 6 10]`, takes
   an axle through both sections with overlap 10 each: the `A` section wins, so the axle is
   `step90` and a 45-degree roll does not meet; 4589's `[R 6 6, A 6 6, R 4 16]` wins the other way
   for an axle through its first two sections, `R`, so it is free.)
6. Rotation step: when the winning section pair (step 5) is `A` in `A`, or a male `S` in a female
   `S`, take the signed angle between the two roll references about the female's axis, modulo 90
   degrees, and reduce it to its distance from the nearer of 0 or 90 (`off`). It meets this step
   exactly when `cos(off) >= cos(acos(AXIS_COS)) - EPS_COS`, the same comparison the axis check
   uses, about 8.11 degrees of slack. An axle turned 45 degrees in an axle hole does not meet. If
   either side's own roll reference is degenerate (an axis-aligned local frame with no readable
   roll on either its local X or local Z column), the step passes: refusing a real match on
   missing data would be worse than not checking at all.

### 1.2 Section fit, keyed on the female's variant

- Female `A` (axle hole): only a male `A`, and only at its own radius too:
  `abs(r_m - r_f) <= RADIUS_TOL + EPS_LEN`. A Technic axle does not fit a driving ring's wider
  axle hole, and a Maxifig oar's `A 4` shaft does not fit a Technic `A 6` axle hole, or vice versa.
- Female `R` (round hole or tube): a male `R`, `S` or `A` with `abs(r_m - r_f) <= RADIUS_TOL +
  EPS_LEN`. (An axle turns freely in a round hole of its size.)
- Female `S` (square socket): a male of any variant with `abs(r_m - r_f) <= RADIUS_TOL + EPS_LEN`;
  and only when `r_f` is *exactly* `CENTRE_SOCKET_R` (16, within `EXACT_TOL`, never merely "large":
  a Duplo `S 12`, a Quatro `S 24`, or a container socket `S 26` to `S 40` fits nothing but an
  equal-radius male), additionally a male `R` or `A` with `abs(r_m - JUMPER_STUD_R) <= RADIUS_TOL +
  EPS_LEN` (a stud, a jumper's stud or an axle). A male `S` of radius 6 does not fit it. Whether
  the pair is *verified* is still decided by 1.7, not by this fit.

### 1.3 Cylinder into clip (bar in a clip) *(unverified in v0.x)*

The clip side is read as the female whatever its declared gender; the cylinder must be `M`.
Groups are equal (the cylinder's and the clip's; two absent groups are equal), the same as 1.1.
Axes aligned and across as 1.1 (measured on the clip's axis); sections as 1.1 step 5, except that
a male section fits the clip when `abs(r_m - r_clip) <= CLIP_RADIUS_TOL + EPS_LEN`, whatever its
variant. No rotation step.

### 1.4 Fingers (hinges) *(unverified in v0.x)*

Same `group` (two absent groups are equal). Axes aligned, across as 1.1 (measured on the first
snap's axis, at `ACROSS_TOL + EPS_LEN`). Each side's fingers are laid out **centred on its `pos`**
regardless of its own `center` flag, widths from `seq`, genders alternating starting from the
snap's own declared gender. Project one side's segments onto the shared axis as offsets from the
other's `pos` (by sign of the axis dot product, unscaled, same as 1.1 step 5); a segment pair that
overlaps by `FGR_TOUCH` (0.01 LDU) or less, allowing `EPS_LEN`, is ignored entirely (real
interleaving teeth commonly land exactly boundary to boundary; a measured reading of 0.0001 to 0.007
LDU there is float noise from the composed transform chain, not a real touch). Above that
allowance: any pair of segments of the **same** gender (`M` against `M`, or `F` against `F`)
overlapping refuses the whole pair outright, a physical collision; otherwise the combs meet when
the segment pairs of **opposite** gender that overlap sum to at least `OVERLAP_MIN - EPS_LEN`
along the axis. (A single overlap threshold shared with 1.1 is an open v1.0 question.)

### 1.5 Generic (ball joints and other shaped connectors) *(unverified in v0.x)*

Same `group` (two absent groups are equal); opposite genders; centres within `ACROSS_TOL +
EPS_LEN`; when either side has `match = size` and **both** sides give a `bounding` sphere, the two
radii are within `RADIUS_TOL + EPS_LEN` (if either bounding is missing or not a sphere, size is
not checked in v0.x). No axis check.

### 1.6 Sphere *(unverified in v0.x; no data in this library)*

Opposite genders, centres within `ACROSS_TOL + EPS_LEN`.

### 1.7 Stud-system, and what `verified` means in v0.x

A shape is **stud-system**, and ships `verified: true`, by where it comes from, never by its radius
alone (a Technic pin is `R 6` too, and is not a stud), and only for kind `cyl`. Every radius and
length named below is checked *exact*, within `EXACT_TOL` (0.01 LDU), never `RADIUS_TOL`. A snap
is verified when:

1. It is a snap the engine derives itself (`source = derived`; the parts carrying one are named in
   ATTRIBUTION.md), of either kind the engine derives: the underside-tube female of an open-tube
   primitive (`stud4.dat`, `stud4a.dat`, `stud18a.dat`), or a fallback stud or anti-stud of a part
   for which the shadow library and inheritance give nothing at all (a male on a System top-stud
   primitive, a female on one of those three open-tube primitives only). A derived **female** is
   derived only on a primitive of System size: its X and Z scale equal within 2 percent, and the
   bore radius, 6 times that scale, 6 within `RADIUS_TOL + EPS_LEN`; it is then derived at the
   nominal `R 6`. A tube scaled across (98220's Duplo bore, radius 12; Duplo is not in this release, and no
   other part of the library has one) derives nothing, and a
   male pin primitive (`stud3.dat`, `stud3a.dat`) never derives a female. A derived male (a
   fallback stud) is not scale-checked: it is derived at `R 6` on every upward-facing top-stud
   primitive, and in this library every one of them sits unscaled in X and Z.
   Since 0.1.1, three more derived kinds, each read off the geometry that states it:
   - **The bore of an open hollow stud** (`stud2a.dat`). The shadow library declares the bore of
     `stud2.dat` (`F R 4 4` at the stud's tip, pointing into the stud, id `studO`; item 2) and
     leaves the bore of `stud2a.dat`, the same stud without base edges, to each part. The engine derives
     it where `stud2.dat` declares its own: `F R 4` at the tip, pointing in, its stated length 4
     times the reference's Y scale (the stud's walled length). Only at a `stud2a.dat` placement of
     System size (X and Z scale 1 within 2 percent) whose stud is a verified male **the part itself
     states** (items 2 to 4: the part kept or redeclared it as a stud; a stud the engine derives, a
     fallback stud or the composite stud below, never counts), found as a male on the stud's axis
     line (across within `EXACT_TOL`), pointing the same way as the stud (the dot of the two axes at
     least `AXIS_COS`), its `pos` within the primitive's own span (from the primitive's origin to
     its tip, within `EXACT_TOL`); whose bore no male section of radius 5 or less of the part lies
     in (a bar, a whip; on the bore's axis line within 2 LDU, its span overlapping the bore's by
     more than `EPS_LEN`); whose bore the part's own geometry leaves clear at least `OVERLAP_MIN`
     deep (see **How a bore is measured**, below: 189c01's metal contact tubes and 30346's lens
     fill theirs, and derive nothing); and which no female of the part already covers (on the
     bore's axis line within 2 LDU, spans overlapping; where one does, item 3's second paragraph
     decides). The derived bore ships its measured depth and measured `caps`.
   - **The stud of a two-section composite male.** A male of exactly two sections, not `center`,
     whose second section is `R 6` (exact) spanning exactly a stud-family primitive placement of
     radius 6 and height 4 (the placements of item 4), from its base to its tip, where no verified
     male of the part sits yet: the engine derives the stud there, `M R 6 4`, `caps=one`, as its own
     snap, with the composite's orientation. 6141 (Plate 1 x 1 Round, `[R 10 3, R 6 4]` on its
     `stud.dat`) and the parts that include it. A centred composite (a Technic pin) and a profile
     of three or more sections are never read this way. The derived stud also satisfies item 4.
   - **A named composite female's anti-stud section.** Composites are never verified (items 3 and
     5), and one hand-checked composite has an end section that is a System anti-stud at its own
     mouth: 4070 (Brick 1 x 1 with Headlight), `[R 4 8, S 6 12]`, `center`, `slide`,
     `caps=none`, whose `S 6 12` is the brick's back opening (12 x 12, open at the back face,
     12 deep), which takes a stud. The engine derives that section as its own female, from the mouth
     inward, `caps=one`, no `slide`, and lists it immediately before the composite, so a stud
     meeting both forms its edge with the derived snap (section 2's tie-break, the lower snap id);
     the composite moves one id later. The list lives in `conn.SECTION_TWINS` and is keyed by
     **part**, never by profile: its one entry applies only to the eight files checked by hand,
     4070, its obsolete colour variants 407026 and 4211044, and its sticker variants 4070d01 to
     4070d04 and 4070dy0 (each a type-1 line of 4070.dat plus stickers on its faces); another part
     declaring the same profile gets no twin. Nothing enters it but by a hand check. The front
     hollow stud's bore (the composite's `R 4 8`) is not derived: that composite covers it (see
     the known limitations).
2. It carries the `id` a real stud-family primitive declares it under, with a single section:
   `studC` or `studO` (`stud.dat`, `stud2.dat`, `stud2a.dat`, `stud17a.dat`, and the parts that
   include them), family `R`, radius 6 (either gender) or radius 4 (a hollow stud's inner bore,
   since 0.1.1 measured like every bore, **How a bore is measured** below);
   `stud3` or `stud3a` (the underside single-post pin primitive), male, family `R`, radius 4; or
   `aStud` (`stud4o.dat`, `stud4od.dat`, `stud16.dat`, the open-tube primitives' own declared
   anti-stud; no part file declares this id itself, parts only reference it), female, family `R`,
   radius 6.
3. It is a female whose profile is `R 6`, optionally followed by `R 4` (never a profile with an
   `A` section, another radius, or a third section), not `center` (so never a Technic hole:
   3709a's vertical holes, `R 6 24` centred, pass through a `stud4a` tube and still ship
   unverified), lying in the cavity of a real open-tube
   primitive (`stud4.dat`, `stud4a.dat`, `stud18a.dat`) somewhere in the part's own subfile tree
   (85861's own bore, `secs=[R 6 5, R 4 7]`).
   Since 0.1.1, the same reading for a part's own declared hollow-stud bore: a female of exactly
   one section, `R 4` (exact), not `center`, whose `pos` is at the mouth of an open `stud2a.dat`
   bore (item 1's conditions: System size, a stud the part states, no male in the bore), within
   `EXACT_TOL`, and whose axis points into the stud (dot at least `AXIS_COS`): the part declares
   `stud2.dat`'s own bore, only of its own depth (87087's side stud, `F R 4 20` at its tip). It is
   measured like every bore (below) and verified when it passes, whatever `caps` it was declared
   with. Where such a declaration exists the engine derives no second bore, and a declared bore there
   that fails ships as declared, unverified, with no bore derived beside it. A declared bore
   placed anywhere else is not read as the bore and ships unverified: one declared from the
   stud's base outward (the 3665 family) sits at the position of the part's own stud, the phantom
   socket the paragraph below refuses; one declared from below the stud, a through-hole running
   up into it, was not established here.
   **Not measured: a bore a correction row writes.** The measurement reads the part's declared bores before the
   correction rows (`source` `override` or `patch:<tag>`) are applied, so a correction row of that shape is not
   measured: it is verified on its declared position, axis and `caps` alone, without the measured depth and without
   the through-bore rule below. 85861's correction row `F R 4 7`, `caps=one`, is one: it runs 3 LDU past the open
   bore it sits in, which the through-bore rule would refuse. Such a row names its `source`, so a consumer that wants
   only measured bores can leave correction rows out.
4. It is a male of exactly one section, `R 6 4`, with `caps=one`, `slide` false, no `group`, not
   `center`, sitting on a stud-family primitive placement of the part's own tree (`stud.dat`,
   `stud2.dat`, `stud2a.dat`, `stud6.dat`, `stud6a.dat`, `stud10.dat`, `stud15.dat`, `studa.dat`,
   the logo studs, `stud17.dat`, `stud17a.dat`, `stud26.dat`): same axis direction, on that
   primitive's own axis line, primitive radius 6, the snap's own span inside the primitive's span.
   A composite profile is never verified this way (6141's own composite, `[R 10 3, R 6 4]`, ships
   unverified even though its second section is exactly `R 6 4`: `verified` is one flag per shape,
   not per section, and the rest of such a profile is not a stud in its own right; 6141 also
   carries `slide=true` on that shape, whose freedom this rule leaves unverified in section 3.
   A per-section flag is a later, v1.0 format question). Since 0.1.1 the stud itself is a
   separate derived snap (item 1), verified, beside the unverified composite.
5. It is a female of exactly one section, `R 6`, `S 6` or `S 16`, with `caps=one`, `slide` false,
   no `group`, not `center` (the shadow library's own hand-declared per-part anti-stud). A Technic
   hole (which carries `slide`, is `center`, and has `caps=none` or a multi-section profile), a
   grouped socket (crane arms, gear rack housings, masts), a Duplo, Quatro or container socket
   (`S` radius above 8 but not exactly 16), or an `R 5` / `R 7` arm or animal socket, is never
   stud-system by this item.

**How a bore is measured**. Every hollow-stud bore the items above read, the engine's
derived bore (item 1), `stud2.dat`'s own `studO`/`studC` bore of radius 4 (item 2) and a bore
declared at the mouth of a `stud2a.dat` bore (item 3), is measured against the part's own full
geometry before it is verified:

- The geometry is every triangle and quad (LDraw line types 3 and 4; a quad as two triangles) of
  the part's whole subfile tree, every primitive and subpart at any depth, **whether or not it
  carries a snap** (30346's lens is a `4-8sphe.dat` with none), transformed into the part frame.
  Lines (types 2 and 5) are edges, not surfaces, and are not read.
- **Whose geometry**. A part that is not a Shortcut is one piece: all its geometry
  is its own. A Shortcut (its `!LDRAW_ORG` line says `Shortcut`) is read as its leaf parts: every
  file it places, descending through any Shortcut it places in turn, each with its composed
  placement. The leaf a bore **belongs to** is the leaf whose own snaps hold that female (same
  position within `EXACT_TOL`, same first-section radius); if none does, the leaf with a surface
  within 4.4 LDU of the axis between 0.01 and 1 LDU deep (the bore's wall); if none, every leaf.
  Its geometry is the bore's **own**; every other leaf's is **another part's**.
- The bore is its mouth (the snap's `pos`), its axis (pointing in) and its stated length `L`. Its
  **blocked depth** is the smallest distance `t` from the mouth along the axis at which a surface
  has a point strictly within **3.6 LDU** of the axis: over `-0.01 <= t <= L + 6` for the bore's
  own geometry, the mouth's own plane included (t1116's own `4-4disc.dat` lies in its stud's tip
  plane and closes the bore), and over `0.01 <= t <= L + 6` for another part's (a hat's disc on a
  head's stud, the occupied-joint class below, does not); there is none when no surface does.
  (3.6 sits inside every polygonal wall this library draws for an `R 4` bore, whose facets reach in
  to 3.923 for 16 segments and 3.696 for 8, and outside anything a bar or pin could pass: 11203's
  stopper ring, inner radius 3.5, comes inside it.)
- The **shipped depth** is `L` when there is no blocked depth or it is at least `L - EXACT_TOL`;
  otherwise the blocked depth rounded down to 0.01 LDU, `floor((t + 1e-6) * 100) / 100`. It is
  never more than `L` (11203's declared `R 4 8` ships `R 4 4`, its stopper ring's depth; 2336's
  `R 4 23` and `R 4 60` ship `R 4 19.45`, where its underside tubes' walls cross the bore).
  A blocked depth within `EXACT_TOL` (0.01 LDU) of `L` is `L`: the 2885 family (2885, 2891,
  `s__2891s01`, 74781-f1, 74781-f2; 5 bores) ships `R 4 4` although a surface comes within 3.6
  of the axis at depth 3.994, 0.006 short of 4, inside that tolerance.
- **`caps` tells the truth**, derived or declared: `none` (open at its far end) when there is no
  blocked depth, that is nothing within 3.6 LDU of the axis for 6 LDU past `L`; `one` otherwise.
  A shortened bore is therefore always `one`. `caps` plays no part in whether two snaps meet
  (1.1 step 3).
- A bore is verified only when its shipped depth is at least `OVERLAP_MIN - EPS_LEN`, the least
  any contact needs (189c01's contact tubes, 30346's and 32341's lens, 32104's light discs fill
  theirs), and the through-bore rule holds.
- **The through-bore rule**, one rule for derived and declared bores alike: a bore open at its far
  end is verified only when its shipped depth is at most its stud's walled length plus
  `EXACT_TOL` (4 times the Y scale of the `stud2a.dat` placement it sits in; for `stud2.dat`'s own
  bore, its own length). Its whole verified span is then the hollow stud, and whatever meets it,
  from the mouth or from the far end, sits in that stud's bore (whether a male could reach the far
  end is collision, 1.1 step 3). A through-bore that runs on past its stud continues into some
  other hole (89678's `R 4 24` through a Technic pin's core, 3661's `R 4 7`) and ships
  unverified. A blind bore (`caps=one`) is verified at its shipped depth however long (87087's
  `R 4 20` ends at the brick's far wall). A derived bore is never longer than its stud, so every
  derived bore that is deep enough is verified, open or blind.
- A verified bore ships its shipped depth and its measured `caps`. A declared bore that fails ships
  exactly as declared, `verified: false`; a derived bore that fails is not derived.
  What the measurement changed between two releases is counted by `tools/conn_release_diff.py`
  in this package (snaps matched by kind, gender, position and axis); with `--through-bores`
  it gives the derived bores open at the far end per part file (829 against v0.1.0), where the
  manifest's `hollow_stud_bores_measured.derived_caps_none` counts them per distinct part (817).
- Item 3's composite bore (`[R 6, R 4]`, 85861) cannot be shortened section by section: it is
  verified only when no surface comes strictly within 3.6 LDU of its axis anywhere from its mouth
  (its own plane for the bore's own geometry, 0.01 past it for another part's) to 0.01 short of its
  far end; otherwise it ships as declared, `verified: false`
  (23986's teapot, a disc across its channel; 4588, an axle hole from depth 4; two palm tree
  shortcuts whose next segment sits in the channel).

A male snap matching none of (1) to (4) is never verified, whatever its radius: a Technic pin's
own multi-section friction-ridge profile has no stud-family id and does not coincide with any tube
primitive, so it reads `false` whatever radius one of its own interior sections carries, and item
(5) never applies to a male at all. One worked negative control: a SNOT stud (87087) seated in
2351 crane arm centre's own Technic hole (`F R 6 16`, centred, `slide`) is a real meet under this
rule (both snaps do meet, section 1.1); the hole itself is not stud-system by any of (1) to (5)
(it is centred and carries `slide`, so item 5 refuses it too), so it ships `verified: false`, and a
consumer that snaps verified pairs only does not snap it.

**The verified rule, stated once.** A shape ships `verified: true` when, and only when, one of these holds:

- (a) it is stud-system by items (1) to (5) above, a bore by the bore measurement, or a `derived` row the engine
  makes itself (item 1);
- (b) it is a seated `gen` row of 1.10 or 1.11, or a Technic pin or axle row of 1.12, and every pair its seat or
  its row names is pinned by join vectors in the release.

Everything else ships `verified: false`: Technic pins and holes, axles, bars, clips, fingers, ball joints, any
other `gen` row. No shape is verified by its name, its group or its radius alone. Sections 1.10 to 1.12 state the
conditions of (b) and refer here. The manifest's `verified_rule` and `verified_kinds` say the same, and its
`limits` name what is never verified.
A release cut from this package's own data holds no shape of (b): those rows come only from the mining tools.
A consumer snaps only when **both** snaps of a pair are `verified`.

**Duplo and Scala are not in the release** (a scope decision: both are out of scope). No part whose LDraw title names Duplo or Scala as itself, no part of another
maker (title beginning `|`) whose `!KEYWORDS` name Duplo or Scala (the Hubelino marble run: Duplo
scale, so Duplo for the engine), no subpart (`s\`) every
user of which is out (a subpart any kept part uses stays, whatever its title: `s__61898s01`, the
System sheets' "Duplo Hole", and `s__6196s01`; a subpart nothing uses goes by its own title), and
no redirect or alias to one has an index key or a part file; a
placement of such a ref is refused like any other ref absent from the index (section 4). The
manifest's `known_limitations.out_of_scope` counts what was left out. A title that names Scala only
after "with" is a System part's print or base, not a Scala part: 4150pf1, 4150pf2 (and its subpart
`s__4150pf2s01`) and 33286 stay in the release, and each of their snaps ships `verified: false`,
whatever items 1 to 5 say (the plain-substring hold of v0.1.0, the safe direction, kept until
a later version decides otherwise); the manifest names them under `title_match_holds_system_parts`.
Two clauses of this rule were pinned by vectors on Duplo parts. The axle-radius clause (1.2) holds
for System parts too and its vector moved to one (`thin_shaft_in_technic_bush_axle_hole_refused`).
The clause that a tube primitive scaled across derives no anti-stud (1.7 item 1) has no instance
outside Duplo in this library; its vector left with Duplo, and the clause stays as written.

**No phantom socket inside a part's own stud.** A release is refused if any part has a verified
female at the same position as a male of the same part, verified or not: the two snap positions
within `ACROSS_TOL + EPS_LEN` (0.5 LDU) of each other, whatever their axes and sections. Shortcut
assemblies (the part file's `!LDRAW_ORG` line says `Shortcut`) are exempt, because there one
sub-part's stud really does sit in another's socket. So are the named parts below, each checked by
hand; in every one the coinciding male ships unverified, so no verified-to-verified pair can form
inside the part, and the build refuses the exemption the day one of those males is verified.

- `3048b` (its shadow declares a male `S 6 4` at the underside, inherited from 3048a) and its
  obsolete colour variants `304826` and `4195004`; `27261` (a male `R 6 5` and a female `S 6 4`
  at each of its two underside positions, the same pattern).
- A socket inside the part's own outside profile, declared from the same base point: antenna bases
  `2569`, `30322`, `3144`, `s__3144s01`, `3957b`; the hourglass `23945`, `23945p01`,
  `s__23945s01`; the saucer `38799`, `s__38799s01`; the telescope `64644`; the bottle `95228`,
  `95228p01`, `s__95228s01`. The male there is the part's body read as a bar for clips.
- A snap stud's `R 6` bore inside its own tube wall (`stud18a.dat`'s male `[R 7 2, _L 8 2]`, or
  60474's `[L_ 7.5 2, R 7 2]`): `35443`, `60474`, `72024`, `74611`, `89523`.
- The centre pin hole of an odd-length Technic beam, at the midpoint of the beam's own body read as
  a slide rail (a male `S 10` the length of the beam, in its rail group, declared from the beam's
  middle and running across the hole at a right angle): `32316`, `32524`, `32525`, `40490`,
  `41239`, `32278`. The hole is a real hole and its row is verified under 1.12; the rail is not a
  stud, has no section a pin could seat in, ships unverified, and mates only within its own group.
  Found when 1.12 first verified these holes; each was read by hand.

(This list is the rule as the code applies it, and the vectors pin it. Before it was written down
the check also required the same axis direction and a section of the same family and radius, and
27261 passed.)

**Occupied joints in shortcut assemblies, a known v0.x class** (named and counted,
decided in 0.1.2). Inside a Shortcut, a verified snap can sit at a joint another sub-part of the
same assembly already occupies: a head's stud and its bore under a hat, a 6141's stud pressed
against a blaster's trigger, a palm tree's trunk joints. The assembly is read as its leaf parts, through nested Shortcuts
(30187c03's head and helmet sit inside 30187c02). They ship verified, as every snap of a
shortcut did in v0.1.0; the manifest's `known_limitations.occupied_joints_in_shortcuts` states how
they are counted and how many there are.

### 1.8 Generic rows with a seat or turns *(0.2.0; unverified in v0.x)*

Since 0.2.0 a `gen` shape may carry two fields, written only on correction rows whose provenance is `sets`
(measured from built models with a mining tool): a tyre on its rim, a pane in its frame.

- `seat`: `{partner: [lo, hi]}`, keyed by the partner part's release name (the part file's own `ref` in lower case, without
  `.dat`, with `\` and `/` written `__`: the form of the manifest's index keys). When one of the two rows has a `seat` naming the
  other row's part, 1.5's "centres within `ACROSS_TOL + EPS_LEN`" is replaced by: the other row's
  centre lies within `ACROSS_TOL + EPS_LEN` of the seated row's axis line, and its signed distance
  along that axis (positive along the row's own local -Y) lies in `[lo - ACROSS_TOL - EPS_LEN,
  hi + ACROSS_TOL + EPS_LEN]`. A partner not named, or no seat: 1.5 as written.
- `turns`: a list of 9-number row-major rotations. When either row carries `turns`, the other row's
  orientation read in that row's frame (`R_s` transposed times `R_o`) must be one of them within the
  axis tolerance: `(trace(T^T Q) - 1) / 2 >= AXIS_COS - EPS_COS`. Otherwise the pair does not meet.

### 1.9 Between four studs (`four`) *(0.2.0; unverified in v0.x)*

Built models do this (a 1 x 1 round plate in the middle of a 2 x 2 round plate, the dish
3960 centred on four studs). After section 2 has kept its edges: a female `cyl` whose first section is
`R` or `S` of radius 6 (within 0.6) that is in no edge, and four or more male stud-like snaps of ONE
other part (kind `cyl`, every `R` section radius 6 within 0.6, the `R` lengths summing to at most 5)
with axes aligned to it, each pointing into its mouth (axis dot product not negative), each at most
`FOUR_TOL` = 0.75 LDU along the female's axis from its `pos` and `10 sqrt 2` LDU across it within
`FOUR_TOL`, their mean position within `FOUR_TOL` of the female's `pos`: the two parts are joined by
an edge of kind `four`, unless they already share an edge. The edge is written (the female, the
**lowest snap id** of those studs). Whether the guest fits there is geometry, not this rule.

### 1.10 Tyre seats (`tyreseat`)

A tyre on its rim is a `gen` pair in the group `tyreseat`: on the rim a male row on the wheel's axis carrying a
`seat` (1.8) that names the tyres it takes, with the range of each tyre's centre along the axis; on the tyre a female
row at its centre on its axis. Both carry `bounding` `["cyl", radius, width]`: on the rim the seat radius (the rim's
surface between its flanges), on the tyre the bore radius (its smallest radius about its axis). Both say
`match: "size"`. Such rows are measured from built models with the mining tools in `tools/`; the data of this
package carries none.

In the group `tyreseat`, 1.5 and 1.8 apply as written, and two more conditions must hold:

- the two axes line up, either way round: `|dot| >= AXIS_COS - EPS_COS` (rotation about the axis is free, and
  `turns` is never written on these rows);
- the two radii agree: `|r_rim - r_tyre| <= RADIUS_TOL + EPS_LEN`. A row whose `bounding` is not `cyl` does not
  seat.

The first condition holds for every other tyre row too: a `gen` pair in the group `tyre` or in a group whose name
starts with `rim` (LDCad's `rim8_6`, `rim42_31`, ...) meets only with its axes in line.

Under 1.7 (b), the vectors that pin a `tyreseat` pair are in `vectors.json`
(names starting `tyre_seat_`): each end of the seat range joins; the tyre 2 LDU past the range end, turned 90
degrees off the axis, a tyre of another bore at the seat, and the tyre beside the rim do not. Where LDraw's meshes
of a seated pair overlap, an allowance may be given for that pair only, while it is joined by its seat.

### 1.11 Wheel mounts (`wheelmount`)

A rim, wheel or hub on what carries it (an axle, a Technic pin, a wheel holder's pin) is a `gen` pair in the group
`wheelmount`: on the carrier a male row on the axis of its pin or axle carrying a `seat` (1.8) that names the rims
it takes, with the range along that axis at which each rim's centre sits; on the rim a female row at the rim's
centre on its axis. Both carry `bounding` `["cyl", radius, length]`: on the carrier the radius of the section the
rim sits on, on the rim its bore radius. A cross-shaped bore and an axle carry a fourth item, `"A"` (keyed). Both
say `match: "size"`. Such rows are measured with the mining tools; the data of this package carries none.

In the group `wheelmount`, 1.5 and 1.8 apply as written, and three more conditions must hold: the two axes line up,
either way round; the two radii agree within `RADIUS_TOL + EPS_LEN`; a keyed bore takes only a keyed carrier, at
the quarter turns its `turns` (1.8) name. A carrier row's `seat` entry for one rim may carry a third item, after the
range: how far off the carrier's axis that rim may sit and still mount (LDU), for that rim on that carrier only, in
place of `ACROSS_TOL` across the axis, never more than 1.42. The word of a mount row is the joint's: `axle` when
keyed, `bar` at radius 4, `pin` otherwise. Under 1.7 (b), the vectors that pin a `wheelmount` pair
are named starting `wheel_mount_`, as 1.10's.

### 1.12 Technic pins and axles

A Technic pin in a pin hole, an axle in an axle hole and an axle in a round hole are `cyl` pairs, and 1.1 and 1.2 are
their rule, unchanged: a round pin meets a round hole and turns freely; an axle meets an axle hole only at a quarter
turn (section 3: `step90`); an axle in a round hole meets and turns freely; a round pin in an axle hole does not fit.

The engine can verify pin and axle rows one by one from a table of rows measured with the mining tools; between two
such verified rows one more condition, the **stop**, applies: no male section may lie inside a female section
narrower than itself by more than `RADIUS_TOL` (`r_m > r_f + RADIUS_TOL + EPS_LEN`) by more than `STOP_TOL` = 0.5
LDU along the axis. The data of this package carries no such table, so every pin and axle row of a release cut
from it ships `verified: false` and the stop is not read.

## 2. Edges: one contact, one edge

Within a model, the graph is every meeting pair, then one reduction that applies only to `cyl`-`cyl`
and `cyl`-`clip` pairs (for a `cyl`-`clip` pair, the cylinder is always the male; nothing else, a
finger/gen/sph pair, is ever reduced this way). Pairs are grouped by (the two parts, the male
snap's own identity): within one group, the female snaps are taken in snap-id order (the order
they appear within their own part), and each one joins the **first** existing cluster whose
**first (lowest-id) member** has an axis with `|dot| >= AXIS_COS - EPS_COS` against it, lies within
`COAXIAL_TOL + EPS_LEN` of that member's axis line (across-axis distance), and has a section span,
projected onto that member's own axis and laid out from that member's own position (both by sign
of the axis dot product, unscaled), overlapping one of the member's own spans by more than
`EPS_LEN`. Membership is tested against each cluster's first member only, never transitively
against a later member, and never re-tested once a female is placed. A female that fits no
existing cluster starts a new one of its own. This is what lets a round 1x1 brick's duplicate
socket declarations (near-duplicate female snaps that differ in `secs` length or axis direction,
not merely 0.01 LDU apart in `pos`, so raw point distance cannot be the test) give one edge, not
several, while two clips 60 LDU apart on one long bar, whose own spans around their own `pos`
never overlap, stay two edges.

Within each cluster with more than one member, only the pair with the greatest along-axis overlap
against the male (recomputed the same way the meet check itself computed it) is kept; a tie within
`EPS_LEN` goes to the lower snap id, whatever order the matches themselves arrived in. Every other
meeting snap pair, and every pair of a kind other than `cyl`/`cyl` or `cyl`/`clip`, is its own edge
unreduced, so one part pair may hold several (a 2x4 on a 2x4 holds eight). Model vectors list edges
as `[[part, snap], [part, snap]]` with the lower part index first.

## 3. What freedom is left once a pair meets

For one meeting pair, from the meeting sections (the winning section pair of 1.1 step 5):

- rotation about the shared axis: `step90` exactly when the rotation step of 1.1 step 6 applies
  (`A` in `A`, male `S` in female `S`); otherwise `free` (a stud in an anti-stud, an axle in a
  round hole). A clip pair is `free`.
- slide along the axis: `null` unless either shape has `slide = true`; then `[-r, r]` with
  `r = max(0, o - OVERLAP_MIN)`, where `o` is the winning overlap, so the range is clamped at 0
  and never inverted (a pair meeting at `o` just under 1.0 within `EPS_LEN` reads `[0, 0]`)
  *(unverified in v0.x; a v1.0 item)*.
- any other kind pair (fingers, gen, sph): `locked` in v0.x *(unverified)*.

For a part pair (all its edges), a single edge takes that edge's own answer straight. With several
edges, the reference is the **first edge's own snap on the lower-indexed part** (whichever gender
it is), edges taken in that part's own snap-id order (the order the graph found them in, which for
one part pair is always snap-id order of the lower-indexed part's own snaps). The pair reads
`locked`, slide `null`, the moment any *other* edge's lower-part snap has an axis with `|dot| <
AXIS_COS - EPS_COS` against the reference, or sits more than `ACROSS_TOL + EPS_LEN` from the
reference's own axis line. Otherwise, the part pair's answer is the **most constrained** of the
single-edge answers taken over every edge, not the first edge's own: `rotate` ranks `locked` over
`step90` over `free`; `slide` is `null` if any edge's own is `null`, otherwise the intersection of
the ranges. `locked` always carries slide `null`. So one stud on one stud is `free`, and a 2x4 on a
2x4 (whose eight edges share no one axis line) is `locked`.

In v0.1.0 this section is verified for stud-system pairs only.

## 4. Reading a release

A placement whose part `ref` is not a key of the release's own manifest index is refused outright:
a reader must stop and report it, never run the case as though that part had no snaps. A `ref`
that *is* in the index but whose entry carries `file: null` is known and legitimately has no
snaps; only an entry absent from the index at all is the refusal case. This governs how any
reader, any consumer's included, resolves a design's own placements against the release before it ever
reaches the meet rule above.

**Redirects.** An index entry with `moved_to` or `alias_of` names its target, and its `file` is the target's: the
redirect's placement is identity, so the target's snaps are the old name's as they stand. A `~Moved to` file whose
one placement turns or shifts its target (30028 is 30028b turned a quarter about y and 5 LDU over) is not written as a
redirect: its entry has no `moved_to`, and its own part file holds its target's snaps placed by that move (`pos`
`R p + d`, `ori` `R ori`, the move's `R` and `d` composed down a chain of moves). A reader places such a ref like any
other part.

**Agreeing with a vector.** A reader passes a vector when it finds exactly the vector's edges
(snap pairs) and exactly its `rotate`, and every number it computes agrees with the vector's
within `EPS_LEN`: a `slide` range matches when both are `null`, or when each end differs from the
vector's by at most `EPS_LEN`. The vector's floats are one order of arithmetic; a correct reader
may differ from them in the last bits and is still correct. A `slide` range is never inverted
(its low end is never above its high end, section 3's clamp); a reader that returns an inverted
range fails.

## 5. What this rule does not decide

Collision, stability, and whether a meeting pair is a good build are all outside it. Collision and
stability are a consumer's own reading of geometry; this package's `verdict` command reads overlap,
unheld parts and tipping on the true meshes, outside this rule.

## 6. The connector words, provenance and licence per shape *(0.2.0)*

Every shape carries, besides section 1's fields:

- `word`: `stud`, `bar`, `clip`, `pin`, `axle`, `hinge`, `ball`, or `other` for what is none of the
  seven. The eight words are this rule text's own vocabulary, defined here by the `role` each covers; they are
  not taken from any editor (a tyre or glass `gen` fit, a large peg or hole). `role` is the engine's card word, finer: `stud`,
  `antistud`, `tube` are the word `stud`; `bar`, `barhole` are `bar`; `pin`, `pinhole` are `pin`;
  `axle`, `axlehole` (any connector with an `A` section) are `axle`; `ball`, `socket` are `ball`;
  `gen`, `peg`, `hole` are `other`. A reader may filter by `word` without knowing LDCad's kinds. The
  word names the connector, not the pair: a bar in an antistud is a `bar` row meeting a `stud` row.
- `source`: `shadow` (the LDCad shadow library), `derived` (the engine's rows derived at the part:
  tubes, bores, twins), `override` (a full hand override), `patch:<tag>` (a hand correction,
  `<tag>` is `hand` or `scan`, how it was made), `sets` (a correction a mining tool measured from built models).
  A part with a correction file names it in its own `patch` block (file, tags, rows added and
  dropped, the evidence note).
- `ldcad`: true when LDCad data is under the row; `licence`: always `CC-BY-SA-4.0` (the manifest's
  `licence_rows` says why a row without LDCad data carries it too).

None of these change section 1: two snaps meet or not whatever their word or source.

## 7. How the joined part may turn *(0.2.0)*

Section 3's `freedom` is the meet rule's own answer and stays as it was (finger, gen and ball pairs
read `locked` there). What a builder needs is how the JOIN lets the part turn about it, which the engine's
join op uses; every shape carries its own rule in `turn`, and the pair's rule is:

1. No edge: none. Two or more edges between the two parts not all on one line (every snap of every
   edge with its axis parallel to the first edge's first snap within 1e-3 of the cosine, and within
   `ACROSS_TOL + EPS_LEN` of that snap's axis line): `{"rule": "fixed"}`.
2. Only a `four` edge: `{"rule": "free", "about": "axis"}`.
3. `cyl` with `cyl`: `steps` of 90 when, for any edge, section 3 gives `step90`, or the female has an
   `A` section and the male an `A` section overlapping it along the axis by at least `OVERLAP_MIN -
   EPS_LEN` (a hole round over part of its depth and cross over the rest holds an axle by the cross);
   otherwise `free`. (An axle in a round pin hole turns freely.)
4. `cyl` with `clip`: `free`.
5. `finger` with `finger`: `free`, or, when either part's file carries `"click": true` (its LDraw title
   says Locking or Click), `{"rule": "detents", "step": 22.5, "held_within": 1.0}`. The detent spacing is
   an assumption, not in any snap data and not measured by this package. A click hinge is **held** when the turn from the first
   finger row's local X axis to the second's, right-handed about the first row's axis, both projected
   on the plane across it, is within `held_within` degrees of a multiple of `step`.
6. A ball (`sph`, or `gen` with a `bounding` sphere) on either side: `{"rule": "ball", "about":
   "point"}`, turning every way about the shared centre.
7. `gen` with `gen` otherwise: `{"rule": "turns", "turns": [...]}` with the row's `turns` (1.8) when
   either row has them, else `free` (a gen fit holds at any turn about its axis; geometry decides).

A shape's own `turn` is the rule it brings to a pair: `steps` 90 for any connector with an `A`
section, `detents` for a click hinge's fingers, `ball`, `turns`, else `free`. The pair's rule above is
the normative one; the per-shape value is for filtering.

The vectors' `joins` (0.2.0) carry, per word, placements the engine joins and placements it
refuses, with `pairs`, `freedom` (section 3), `turn` (this section), and `held` for click hinges. They
also carry `holds`: the engine's solid test on the true LDraw meshes. A refusal with edges and
`holds: false` meets by this rule and is refused by geometry the release does not carry; a reader
checks the rest and reports it as not checkable.
