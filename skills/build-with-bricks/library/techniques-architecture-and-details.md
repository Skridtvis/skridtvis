# Techniques: architecture, ornament, small details

Part numbers are LDraw ids. These are ways to build a shape, with their limits. They do not say that a joint is
strong, nor that a part was made in your colour: look at both yourself.

All sizes in this file are at one scale: the lower diameter of a facade column is 8 studs, so 1 stud
is about 21 cm of building and a person is about 8 studs tall. A technique carries its scale with it.

Lamps, railings, finials, signs, pots made of a few parts: `~/.build-with-bricks/python kit/solutions/sol.py see "street lamp"`, from the skill's folder.

14 sections, `grep '^## '`. More: exact numbers for sideways parts and curves in `../geometry.md`, single recipes and the vehicle guide in `knowledge/`.

## 1. Ready-shaped parts: search before you build

`find("leaf")` searches the names of about 17,000 parts by keyword. Do it for every shape before any joint:
ornament AND plain geometry (arch, corner round, dome, cone, sphere, fence, grille, wing, hood, flag).
Below about 5 studs a part that already has the shape beats any assembly.

It is easy to build a round arch from tiles at free angles and miss the ready arch bricks for that radius.

**The search knows the catalogue's words, not an architect's.** Words that find nothing, or nothing of use: baluster,
volute, swag, garland, rosette, rooster, masonry ("console" finds printed tiles). Words that do:

| You want | Search for | First hits |
|---|---|---|
| quarter ring, "macaroni" | `"brick", "corner", "round"`; `"corner round"` for tiles | 3063b, 85080, 48092 (bricks); 25269, 27925, 79393 (tiles) |
| arch | `"arch"` | 3659 (1x4), 4490 (1x3), 3455 (1x6), 92950 |
| baluster, vase | `"bottle"`, `"cone"`, `"brick", "round"` | 95228 (minifigure bottle), 4589 (cone 1x1), 3062b (round brick 1x1) |
| bracket under a slab, scroll | `"slope", "curved", "inverted"` | 24201 (2x1), 32803 (2x2), 13547 (4x1); 20310 is a 1x1 brick with a scroll |
| a curve on top | `"slope", "curved"` | 11477 (2x1), 50950 (3x1), 15068 (2x2) |
| leaves, plants | `"plant"`, `"leaves"`, `"leaf"`, `"vine"` | 2423, 2417, 2682a, 6148, 1997 (curled vine), 16981 |
| flower, rosette | `"flower"` | 3742, 4727, 4728 |
| railing, grating | `"fence"`, `"lattice"`, `"grille"` | 3633, 3185, 30055, 33303; 2412b (grille tile) |
| ball, dome, bowl | `"sphere"`, `"dome"`, `"hemisphere"`, `"dish"` | 20953, 33176; 15395, 24947; 2654a, 4740 |
| a stud on the side of a brick | `"stud", "side"`; `"studs", "on", "side"`; `"headlight"` | 87087, 11211, 30414, 22885; 4070 |
| the L-shaped connector | `"bracket"` (in the catalogue a bracket is this, not a console) | 44728, 99780, 99207 |
| horn, claw | `"horn"`, `"claw"`; `"plate", "tooth"` ("tooth" alone: gear wheels first) | 64847, 13564; 16770, 92220; 49668, 15208 |
| feather, plume | `"flame"`, `"wing"` ("feather" finds printed parts) | 6126b, 64647; 51739, 24307 |
| cloth as a panel | `"technic", "panel"` | 64782, 15458, 71709 |

Then `part("id")` for the connectors.

| Shape | Part |
|---|---|
| Acanthus leaf | 2682a (plant leaf) on one stud, turned in 15 degree steps; its built-in lean gives the curl |
| Big leaf | three 2682a on one stalk: two low side lobes, the middle one above |
| Volute, scroll | 1997 (curled vine) in a hollow stud, or in a 61252 clip plate turned on a side stud |
| Small scroll | 20310 (scroll brick) hung under a slab |
| Flower, fleuron | 4728 (2x2 flower) on a bracket's side stud |
| Small frond | 88964 (bar with curved leaf) in a clip |
| Lion face | 30274 (brick 2x3x3 with lion's head carving) set in as the middle of the block; it has real features |
| Lion head, larger | 53457 (wolf head) between two inward side studs, tooth plates as the mane |
| Head, 2 studs | minifigure head with hood 30381; or 20953 (2x2 sphere) |
| Robe front | 38317 (half cone) |
| Scarf | 43898 (3x3 dish) behind a small face |
| Ears | 49668 (tooth plates) |
| Sack | 47753 |
| Shell, fluted bell | 92947 (round grille brick) with a 553 dome, as a keystone; reads as a fluted bell, not a scallop |
| Fat ring, torus | four 24599 (brick 5x5x1 corner round with curved top) |
| Swag, festoon | 3063b (brick 2x2 corner round); or two 27925 (tile 2x2 corner round) on side studs, round corners down and outward: a U 4 studs wide |
| Baluster | 95228 (minifigure bottle) in a stack |
| Wreath | 11833 (ring plate) |
| Running vine | 79393 (tile 3x3 corner round) for the wave, 27925 (tile 2x2 corner round) for the spiral round each flower |
| Bead line | one round 1x1 plate per stud; or 49307 in a row |
| Bolt, clamp | 33291 (round plate with tabs) |
| Pole collar | 4589 (1x1 cone) |
| Bent back, skirt | 87559, 35161 |

Some parts have no usable connectors in the kit's data and cannot be placed by a connection: 4x4 domes 24132
and 30208, maxifigure hair, sails, cloth skirts. Check with `part("id")` before you plan on a part.

## 2. Walls, openings, stone

- **Wall with an opening:** full courses as bricks in running bond, plates round the opening, a face layer 1
  stud deep and a back layer 2 deep, tied by alternating depths. The opening is a black back layer 1 stud behind
  the face, its reveal steps gray. "Depth gives the dark, not paint." 130 parts for 16 x 5 studs x 39 plates.
- **Dressed stone skin:** bricks with side studs (22885, 32952) one stud deep, large tiles on their fronts as
  blocks 6 studs long and 5 plates high, staggered. `Slice.ashlar` in `slicekit.py` does this.
- **Breaking a large plain surface:** use the order the building has: corner stones (quoins) 3 and 2 studs
  long in turn, one plate proud, every second course; sunk stepped panels with a fine bead (49307) on the inner
  edge; mouldings. Random blocks standing one plate proud look like boxes stuck on the wall. A second stone
  tone looks patchy.
- **Jamb edge:** a column of 32952, a 1x6 tile and a 1x1 tile on their side studs.
- **Sunk panel:** a gray 1x2 tile flat on the middle side stud, white 1x2 tiles 2 plates proud either side.
  Reads as a sunk panel.
- **Lit window:** a warm coloured plate pressed into the glass from behind.
- **Half-stud position:** a row of jumper plates (3794b, 15573). The kit's `base` refuses half-stud positions:
  reach them by `attach` on a jumper. A stud into the tube of a wide plate gives the same half-stud offset in
  both axes.

## 3. Mouldings, cornices, soffits

A cornice is seen from below. Judge it from below (`--el -25`): in a level front view it is a flat face with a
shadow band.

- **Ready, for a town house:** a small cornice with brackets, 3 studs out, both front corners: `knowledge/cornice-small.md`, with a script.
- **Section table.** A cornice is built straight from a table of courses with height and projection each: "eight
  courses with heights and projections are a section drawing". Without it the photos, steep from below, do not
  show the crown at all, and a soffit and a face are hard to tell apart (a coffer is easily read as an upright
  panel).
- **Smooth underside:** the lowest layer of every overhang is inverted tiles, studs up, smooth face down: 11203
  (2x2), or 3395 (2x4) and 83496 (4x8) where they fit, rather than 35459 (1x3, its hole shows as a dot from below).
  3395 and 83496 exist in few colours (3395 not in tan or light bluish gray, 83496 not in tan): there 11203 stands in. Straddle them across the parts of the
  course above so that each is held, or bind them with tiles laid across.
- **Block (modillion) with smooth faces, lying bricks:** a root brick with side studs (11211) in the band;
  three 11211 lying on their backs stacked outward (`aim={"up": (0, -1, 0), "front": (0, 0, -1)}`), each 1.2
  studs deep; their side studs face down and take 3069b tiles; a tile closes the front.
- **Moulding round three faces of a block:** two 26604 (studs on two adjacent sides, one of each hand) at the
  cap course, a 1x2 tile on the two front studs, a 1x1 tile on each side stud: a band 0.4 stud proud with a
  shadow line under it. Or door-rail plates 32028, rail outward, hung under the soffit.
- **Coffer:** a 2x2 hole through two soffit layers with a gray 2x2 plate as its ceiling, 2 plates up. "A
  ceiling recess is depth, not paint."
- **Hollow crown curve:** 32803 (2x2 inverted curved slopes) hung under the fillet, a tile row below.
- **Mitred corner:** 3676 with 3660b and 3665.
- **Half round edge round an outer corner:** 3563 (1x2, 2 plates high, no studs) along the sides, 79757 (2x2) at the corner, same h, flush: `put` with
  rot 0 front left, 1 front right, 2 back right, 3 back left.
- **Sloping cornice of a gable:** on a hinge rhythm of 4 : 3, with a straight slab on the grid at both ends.
- **Half and whole projections cannot share one grid.** A table with 0.5, 1.5, 5.5 and 0, 1, 6 moves
  courses out by half a stud. Put the grid on the majority and hang the odd course on jumpers.

A long cantilever (7 to 9 studs) needs long plates front to back and a counterweight behind. The kit does not
measure strength.

## 4. Dentils and other detail finer than a stud

Say the building has 5 dentils in 4 studs. Three solutions:

| Technique | How | Result |
|---|---|---|
| Sideways comb | an 87087 anchor at each end; 1x2 jumper plates (3794b) stacked sideways on each other's centre stud, white ones reaching forward, gray ones shifted back half a stud | pitch 0.8 stud = exactly 5 in 4 studs; slender; held only at the anchors |
| Clip tooth row | stacks of three 60897 (1x1 plate with vertical clip), clips to the front, on the grid | 4 per 4 studs; a narrow white tooth with a dark gap; clips show as U shapes from below |
| Comb on an anchor brick | a dentil whose anchor brick carries the next three teeth, strung along x | 5 in 4 studs over a whole facade |

Not for dentils: round-plate stacks (beads), tooth plates (triangles), square 1x1 plates (a wall
with seams), tiles at alternating depth (no gap).

A clip used as a shape, not as a joint, is a legitimate move.

## 5. Columns, drums, capitals

- **Fluted shaft on a square core:** core courses of bricks with side studs; one 1x3 tile (63864) per stud on
  round-plate spacers at alternating depth and colour (white 2 deep, gray 1 deep); 16 strips = 8 flutes. Reads
  as stripes more than channels.
- **Reeded drum:** round 1x1 bricks (3062b) on all 20 perimeter studs of an 8x8 round plate (74611), a gray
  core behind, a round plate every few courses as a tie. Reads as a ring of reeds more than as concave flutes.
- **Fluted shaft, stave cage:** 12 clip arms per drum on one spine carry 24 fins on clips: 24 flutes at 8 studs
  across. It cannot taper, and it hangs on a spine one stud thick.
- **Torus (fat ring) 10 across:** four 24599 round an empty centre; a gray cross of bricks through the hole
  carries the plate above. A 10x10 inverted dish reads as a flat disc, and its rim in flush contact counts as a
  collision.
- **Capital:** 74611 as the ring under the leaves; leaves 2682a on single studs in two tiers, pairs opening as
  a V; corner volutes 1997 on stalks; abacus from plates with 2x2 horns, tiled; a 4728 flower on a bracket at
  the centre of each side. It reads as a Corinthian capital. Fault: sparse. A real one is a dense
  mass of leaves; here each leaf needs its own stud and the kit's `attach` refuses neighbours that touch.
- **Abacus at an angle:** smooth slabs swung 28 degrees on one stud, the corner closed by a round post on a
  35480 turned 45 degrees.

## 6. Balusters, railings, poles

- **Turned baluster, 7 plates at pitch 1:** 3024, 4073, 4589 (cone), 4073, 98138, each on the one before. The
  rail rests on the round tiles without a stud, so the row may sit off the rail's grid. Ten of them between two
  piers read as a balustrade. Weak: cone-shaped pawns. On a whole facade: at a pitch of 1.5 studs.
- **A straight pole at a free lean on a plain block:** 26047 turned on one stud (sets the plane of the lean),
  11090 (bar tube with clip) on its handle (`step=5`, sets the lean), a 6L bar 63965 in the tube (`tries=900`),
  a 4589 cone on the bar (`src=["axle_hole"], host_types=["bar"]`), the next bar's end in the cone's open stud,
  and so on. For example 21.5 studs long at 20 degrees. The cones read as collars. Not with an axle joiner (59443): the kit knows one connector for both its ends, so nothing fits after the first part.
- **Simpler pole:** a bar in the open stud of a hinge brick.
- **Bowed railing: not solved.** Three straight runs turned to 45, 0 and -45 degrees on single studs, bars in
  open studs, clip plates gripping the tops. It reads as a bent fence with gaps of 1.6 studs at the corners; a
  clip is thicker than the bar it holds. Ironwork with bars half a stud apart is finer than the parts.
- **A row of elbows:** 35464 on the side studs of 4733.

## 7. Arches and curves

Straight things at free angles work. Curves made of three straight parts do not: they are polygons with kinks.

- **First choice:** a curved part: arch bricks, macaroni bricks facing the viewer, round corners, curved
  slopes, dishes; four nested curves on jumpers.
- **Tangent tiles (second choice):** 1x2 tiles turned on single side studs along the tangent (`step=2.5`,
  `max_err=0.6`), three a side plus the jamb, in two depth layers so that neighbours overlap like arch stones;
  carrier bricks searched so that each pivot lies within 0.1 stud of the tile's centre. It reads round from the
  front, kinks at the springing, and from below the crown reads square because the opening behind is stepped.

## 8. Brackets, keystones, panels

- **Scroll bracket (console):** a 2x2 block under the slab, two 13547 (inverted 4x1 curves) hung under it
  toward the wall, a hanging 1x2 shaft, two 24201 as the curled foot, ribs from 61678 thick end down. It has the
  S in the side view only. In the straight front it is a white block on a white wall. A thing whose
  character is its side profile needs a side picture and its depth at the waist as a number.
- **Bracket head that reads from the front AND the side:** a core of side-stud bricks 3 wide (22885 and 32952,
  two courses, 10 plates), three 61678 curved slopes standing on its side studs, high end up, the middle one on
  one round-plate spacer: flutes in the front view, the curve in the side view. Foot: 11477, high end down.
  Reads as a fluted corbel; the head is flat-fronted, not a rolled volute.
- **Scroll console round a core one stud wide.**
- **Keystone:** see the shell in section 1. Carving of about 6 studs reads only as "an ornament", be it a lion, a child
  or a garland. The photograph of such a thing is too soft to count its flutes, and it cannot be
  said in parts: both ends fail at the same size.
- **Interlocking palmettes** from two sizes of scallop parts.

## 9. Leaves, scrolls, manes

- Leaf on one stud: `src=["tube"], host_types=["stud"], step=15`, `aim={"up": (0, 0, 1), "back": outward}`.
- Flaring leaf: `r.standoff` on a side stud, then the leaf with its up pointing outward and its back up.
- Leafy stalk: leaves with round feet threaded on one stack, any height, any angle.
- A round mane at 3 studs: 25269 (corner-round tiles) on the corner side studs and 24246 (rounded-end tiles) on
  the edge ones, round edge out. Reads as a round mane, a sun mask. Second to the carved part.
- A turned 1x1 square base sweeps 0.71 stud: tooth plates on neighbouring studs can both turn only when their
  spacer stacks differ by 2 plates or more.
- A tree: 30033 frame plates with leaves clipped on by 61252. A Christmas tree: `knowledge/trees.md`.

## 10. Lettering

Roman capitals 5 to 6 studs high on a frieze: main strokes are gold tiles 1 stud wide in
front; hairlines are bars 0.4 stud thick behind them; serifs are threaded on the bar ends. Letters with
diagonals (W as two open V shapes, outer strokes at 25 degrees, inner ones at 17; Y as a fork; R with a bowl of
one open ring) take the most work. Aim for gaps of 2 studs between letters and 5 to 6 between words. Weak
spots: small clip corners show beside W and K; some letters have no serifs.

## 11. Flags and glass

- **Flag from a pole, "curtain rings":** one 61252 per stripe on the pole bar; a stack of 1 to 3 round plates;
  a 1x12 plate (60479) turned on that single stud to the slant; tiles on top. Folds = depths of 3, 2, 1 plates
  per group of three stripes. Limits: the smallest clip spacing is 1/sin(slant); a clip slides only about 2
  studs either way on a 6L bar, so three stripes per bar; no taper. A stranger names it at once, "then made of
  sticks".
- **Flag as cloth:** stripe rows shifted one stud each, 45 degree cut tiles at the edge, 50950 as folds, the
  pole at 45 degrees to the stripe rows.
- Colour carries identity for free: a leaning pole with red and white stripes and a blue corner is named by
  anyone. White marble never gets that help.

## 12. Colour, tone, shadow

- White on white reads only through relief and shadow. Light bluish gray set back between white forms is the
  cheapest depth cue: a gray column one stud behind a limb, a gray band flush at a waist, a gray core between
  white leaves.
- A gray band set back one stud vanishes in the view from below. Keep such a band flush.
- A second stone tone across a wall reads as patches (very light bluish gray) or as yellow (pearl white). Use one
  stone colour and let relief do the work.
- The renderer's light is soft and even; a photograph's brackets read through deep shadow and staining that the
  render does not have. Part of "it does not read" on white subjects is the picture.

## 13. Repeating things

- A thing that repeats round an axis is a loop with sines: put each copy on a real stud, turned in free steps.
  Write that loop once per build, as a helper.
- A bay that repeats along a facade must not repeat exactly: build two or three variants from one function with
  quiet differences (not a patchwork), and place them in turn.
- Repeated simple things survive being small (a row of 1 stud balusters reads). Single organic things do not.
- Write one half and mirror it.

## 14. Expert pack: window frames, banded stone, pointed windows

Offsets in `../geometry.md`.

- **Window frames 1 plate or tile wide, sideways**: a sill tile 1 plate high in the face row; a lintel
  1 plate high; jamb tiles 1 plate thick stood sideways on bricks with a side stud (87087, or 47905 where two
  windows share a column). Glaze with window frames (60593 1x2x3, 60592 1x2x2) in the frame colour with dark glass:
  two frames side by side give the mullion, two stacked give the transom. A window 1 stud wide has room for sill and
  lintel only. Which pane fits (`r.attach("60601", "trans_clear", on=frame)`): 1x2x2 60592 takes the glass 60601 or the lattice 38320;
  1x2x3 60593 the glass 60602; 1x3x3 51239 the glass 51266; 1x4x6 60596 the glass 57895 or the lattice 92589. A black block flush with the wall reads as a hole in a box; this reads as a window.
- **Banded stone (rustication) as tiles on headlight bricks**: leave the face row empty for each whole
  course; fill it with headlight bricks (4070) side by side and lay tiles flat on their front studs (3069b 1x2;
  1x1, 1x3, 1x4 where the width needs it; start every other course with a 1x1 for a stone bond). The half-plate
  gap between two courses is the joint. **The headlight's stud is set back half a plate:** the tile face stands
  only half a plate proud. Placed as if on an 87087, it sits half a plate too far forward.
  Hidden headlights can be any cheap colour that does not show at the joints.
- **Brick texture**: bricks with embossed bricks (98283) in the face of brick courses; plate courses stay
  plain.
- **Pointed windows: if the scale allows, make the opening 4 studs wide.** 13965 is a HALF arch: one leg, the curve reaches 2 studs past it.
  Two of them tip to tip, one brick bridging the seam at the crown, are a smooth pointed arch, from the side too.
  Opening from x to x + 4, the legs standing on height h (`r` a `Slice`):
  `for dx, rot in ((-1, 3), (2, 1)): r.put("13965", col, x + dx, y, h, rot)`, then `r.put("3004", col, x + 1, y, h + 9)`.
  Two 88292 the same way (brick at h + 6): low, Tudor rather than Gothic. For openings of 2 and 6 studs there is no such way here. Dead ends:
  24201 and 13547 (a tent), two 3665a (a pentagon), half arches crossed in two rows (broken from the side), 3846 for 2 studs
  (falls apart from the side), the panel 35565 (reads as loose).
- **Say the detail level per scale.** At 1 stud = 36 cm a sill, a mullion and a console are each a part.
