# Techniques: creatures, figures, cloth

Part numbers are LDraw ids. These are ways to build a shape, with their limits. They do not say that a joint is
strong, nor that a part was made in your colour: look at both yourself.

Units as in the kit: x, y in studs, h in plates, -y is the front.

Eyes, beaks, ears, paws, tails made of a few parts: `~/.build-with-bricks/python kit/solutions/sol.py see "floppy ears"`, from the skill's folder.

## Contents

1. Lines that bend at a free angle
2. Limbs of animals
3. Small things at odd angles (ears, wings, eyes, beaks)
4. Ball-joint chains (tails, abdomens, pincers)
5. A figure on a ball skeleton
6. A figure from shared anatomy sub-assemblies
7. Small figures (under about 11 studs)
8. Heads
9. Mass for a robed figure
10. Folds and pleats on single studs
11. Cloaks and hanging panels
12. Cloth from large curved panels
13. Covering studs, shadow
14. Both sides: mirroring
15. Dead ends (do not repeat)
16. Expert pack: fans, fins, round bodies, scales, strands

Vehicles: `knowledge/subjects/vehicles.md`. Exact numbers for sideways parts and curves: `../geometry.md`.

## 1. Lines that bend at a free angle

**The three-joint bend.** A clip on a bar always sits square to that bar, so a chain of bar-with-clip parts
(48729b) only zigzags at 90 degrees. A bend at a free angle needs three joints in a row:

1. 61252 (1x1 plate with clip) clipped on the bar and turned about the bar so that its stud faces sideways;
2. 15712 (1x1 tile with clip) on that single stud, turned in 15 degree steps (`step=15`);
3. the next bar (87994 3L, 30374 4L, or a 48729b by its bar) in the 15712's clip, slid to its grip point.

The next bar stands at any 15 degree angle to the last, in the plane of the bend. Where the bar's own clip
connector is taken, put a 4081b on the bar's END (`src=["open_stud"], host_types=["post"], step=15`), then 15712,
then the next bar. 85861 on a bottom end does the same for a foot.

Cost: every bend is a 1x1 plate and a 1x1 tile, a knuckle thicker than the bars, and each joint shifts the next
bar about 0.7 stud sideways. A neck of two bends leans in the front view. It reads as "rod and knuckles".

`r.chain([("61252", c), ("15712", c), ("87994", c)], on=..., near=..., aim=...)` searches such a chain by itself.
It is a beam search and may miss; check "off target".

**One straight thing at an angle** is the case where free angles work best: a pole leaning 20 degrees stands in a
block as a chain of bars with a real connection at its foot. See the architecture file for poles.

**A line that must curve does not work this way.** Three straight runs at free angles give a polygon with open
corners, and a clip is thicker than the bar it holds. Use curved parts.

## 2. Limbs of animals

**Never: an animal with a body 2 studs wide on four legs of stacked 1 x 1 round bricks or plates.** Instead: a ready-made LEGO animal if one fits; else slim legs close to the body, or the animal sitting or lying down.

**Bar-and-clip leg on a hip handle.** Hip: 2540 (1x2 plate with handle) under the body, handle pointing out.
Thigh: 48729b clipped on the handle. Shin: a second 48729b clipped on the first one's bar. Every link is square
to the one before, so a third 48729b always comes out level: a three-segment leg needs an in-line part.

**In-line sock.** 23443 (bar tube with handle) slid coaxially onto the thigh's bar (`slides=(0, 0.3, 0.4, 0.5)`,
`tries=200`), then 15712 on its bottom bar as the paw. Three joints, all at free angles; thighs 0 to 30 degrees
off the vertical. 11090 (bar tube with clip) as an in-line foot does not work: the kit's `attach` always
takes its side clip.

**Leg on a turned round plate.** 26047 (1x1 round plate with handle) held by ONE stud under the deck, turned on
that stud toward the leg (`src=["stud"], host_types=["tube", "antistud"], step=15`); 48729b thigh on the handle,
up and out; 48729b shin on the thigh's bar, down and out. Under a bare plate the 26047 does not turn past 15
degrees; with a 4073 (1x1 round plate) between deck and 26047 it turns to 45 and more. Limits: front legs cannot point forward (the hip turn hits the shoulder plates); from
the front, six such legs are a dark cluster.

## 3. Small things at odd angles

- **Ear, three joints:** 26047 on the head top, turned outward; 61252 on its handle, turned about 60 degrees so
  it leans about 30 degrees from the vertical; 49668 (1x1 plate with tooth) on its stud, tooth up. A black clip
  plate reads as the dark back of the ear.
- **Wing, two joints:** 26047 on a side stud, turned in 15 degree steps; 63868 (1x2 plate with clip on the end)
  on its handle, turned about the bar; a 1x6 tile on top. The turn of the round plate times the clip angle gives
  sweep AND raise; the twist about the wing's length is then fixed.
- **Eyes:** 98138p07 (round 1x1 tile with eye print) on a side stud of 87087, 4733 or 47905. Turning a 1x1 eye
  brick by 15 to 30 degrees to look forward collides in a head 2 studs wide.
- **Bent beak:** 85861 (1x1 round plate with open stud) on the front stud, 87747 (curved blade) in its hole.
- **Tail on one clip at 30 degrees:** 60470b (1x2 plate with two clips) on a 2540 handle, a 2x4 plate along it,
  15068 curved slopes on top, 24201 inverted curves under it for bulk. The 2540 sits on a 3794b jumper, so the
  clips centre on the body.
- **Perch:** 60897 (1x1 plate with vertical clip) under the body clamps a 30374 reed near its top; the reed's
  lower end stands in the hollow stud of a 3062b.

- **A long part at a free angle IN THE PLANE THE VIEWER SEES** (tail feathers, a crest, fins, horns, flames;
  the basic joint of any model judged from one side): a brick with a side stud toward the viewer (87087) in
  the body course; ONE round 1x1 plate on it as a spacer (`r.standoff`, n=1; three can hit the part in
  front); a 15712 (1x1 tile with clip) on the spacer, turned in 15 degree steps (`step=5` for an angle between them) with
  `aim={"up": viewer, "back": d}` and `must={"back": d}`, where d is the direction the part shall point; the
  part's bar in the clip with `must={"up": d}`, its roll set by a second aim key, `w_aim=10`, `radius` 6 to 8.
  Needs one stud clear of its neighbours in front. It suits parts 5 to 9 studs long
  (11091, 18395).

Below about 5 studs a ready-shaped part beats any such assembly: see section 7 and the architecture file,
section "Ready-shaped parts".

## 4. Ball-joint chains

Parts: 14417 (plate with ball), 22890 (1x2 plate with ball on the end), 14419 (1x2 plate with socket and ball),
14418 (1x2 plate with socket), 14704 (socket plate), 22484 (2L bar with ball). A socket goes on with
`src=["towball_socket"], host_types=["towball"]`.

- **Tail curling over:** 14417 on the rear, three 14419, one 14418, aimed along an arc (for example 70, 110,
  150 and 205 degrees), `swings` from -60 to 60 in steps of 15, `tries=300`. On each segment a 35480 under and a
  1126 on top for bulbous links. Sting: 53451 (horn) on the last segment.
- **Gentle curve:** 22890, 14419, 14418 with swings of about 10 degrees through two joints.
- **Pincer arm:** ball, ball, turned stud, clip on bar: 14417 under the front edge; 14419 upper arm swung 45
  degrees out; 14418 hand rolled 90 degrees; under it a 2540 held by one stud and turned (the elbow); two 16770
  claws on its handle, one flipped. Give it `tries=500`.

Facts: the ball's axis is the parent plate's up, so a socket plate stays within about 40 degrees of the parent's
plane by default and cannot hang straight down from a ball. Default swings are -40 to 40 in steps of 20 and the
default twist step is 45: open them (`swings=range(-90, 91, 10)`, `step=15`) when a pose is not found, at the
price of run time (about 70 s per build for a full figure).

## 5. A figure on a ball skeleton

A way to carry a gesture. Its limits stand below.

1. **Gesture table.** Read about 15 joint points off the photograph in pixels and scale them to studs (one
   number: studs per pixel). Check the table by drawing the points back onto the photo. (From words: the points
   come from the plan and are drawn onto the mass picture.)
2. **One segment** = 14418 socket on the previous segment's ball, a bone plate 1 or 2 studs wide on its studs,
   a 22890 ball at the far end (on top for a bone 3 long, underneath for 4 and longer). Bones: 3023b, 3623,
   3710, 3666 (1 wide); 3022, 3021, 3020, 3795 (2 wide).
3. **Aim each segment** from the REAL position of the previous ball to the next joint point, and search the
   roll about that axis in eight steps (0, 45, -45, 90, -90, 135, -135, 180) with `dry=True`, keeping the best.
4. **Order:** the figure hangs from the near foot: floor, foot, shin, thigh, hip, torso, arms, head. The far
   leg is built up from its own foot. Both feet stand on the floor by real studs, so the model is one connected whole
   through the floor.
5. **Foot:** 3023b riser on the floor, 22890 ball on it pointing forward, 54200 as the toe.
6. **Flesh:** on a 1 wide bone a 3024 on the free stud, a 3024 under the far end, one curved 3x1 (50950) over
   plate and ball plate; on a 2 wide bone a 24309 (3x2 curved slope).
7. **Skin pass:** a tile on every bare stud (section 13). It can take a third of all parts.

Known faults of this technique:

- A bone 3 long puts its far ball 2 plates off the bone's line, toward its stud side. Long chains bow, and arms
  rise instead of hanging. Aim each point 2 plates low.
- Every joint shows a ball and a gap of about half a stud. The figure looks like a jointed mannequin.
- Limbs are 1 or 2 studs deep and read as plates in a three-quarter view.
- Ready layouts make a figure of their own size: our rib cage is 6 studs long, a bone 3. At 28 plates tall
  the smallest skeleton is already as big as the subject, and the layout sets the size of the figure, not the
  order.
- In a skeleton of ball joints, poses shift by 1 to 2.5 studs when an unrelated line of the script changes. Fix
  every pose that works with `must` and `max_err` and keep stage copies. Left open,
  this costs many rounds.
- A hand holds a rod only in the hand plate's plane or along its normal.

## 6. A figure from shared anatomy sub-assemblies

For a group of figures, let one designer write a small library of anatomy sub-assemblies and
the other figure designers import it.

- Sub-assemblies as functions with named joints: trunk seen from the back, from the side, from the front; near and far
  thigh, calf, foot, upper arm, forearm, hand, head; `mirror()` for the other side; a whole seated child.
- Place the trunk first, then each limb `on` a named joint of the sub-assembly before it.
- One hidden side stud carries each trunk; limbs hang off it at any angle.
- A wedge trunk with the shoulder on its two top studs makes the arm read. Limbs taper. A fist is 35480 and
  24246 on one wrist stud.
- All heads of one group at one size (about 3 studs).
- Test sub-assemblies as whole figures beside the photograph before others use them.
- **Freeze the library before others build on it** (a numbered copy, for example `bodies_v6.py`). A live import
  breaks a finished slice when the library changes under it.
- Composition first: sizes, overlaps and the lines of the gesture as simple masses, compared with the photo at
  equal size; then anatomy; then cloth.

Weak this way: faces, hands, feet, the hem. Poses and grouping can read beside a photograph.

## 7. Small figures (under about 11 studs)

At a scale where a person is about 8 studs tall:

- a figure of 11 studs on a ball skeleton is a mannequin;
- a figure of 5 studs hardly reads as a child; nearest come parts that already
  say it: minifigure legs and torso, a 2 stud ball (20953) as the head on a neck bracket;
- **a robed figure** reads when it is made around two ready-shaped parts: a minifigure
  head with a minifigure hood (30381) and a half cone (38317) as the front of the dress. A robed figure
  is a mass with a surface, not a skeleton.

Try in this order: ready-shaped parts first, carved mass second, tiny joints at
free angles last. At this size a clip is as big as a limb.

A width without the height it belongs to is half a number. "6 studs wide", meant for hem and shoulders
and taken for the body, gives a box. Read the waist (about 2 studs) off the photograph as well.

## 8. Heads

Measure the head on the photograph and write it into the table as a number (for a standing adult about 1/7.5 of
the height). A statue can fail on this alone: a head of 1/11 of the height, or a ready head at half the needed
size.

| Head | Parts | How it looks |
|---|---|---|
| Egg head | 24947 (inverted ovoid dome) on a 15573 jumper; cap band of four round plates under a 553 dome, so head and cap are one shape | looks good; the clip parts of wings on it read as hardware |
| Sphere and cap | 20953 sphere, 47905 band, 553 dome | reads as a snowman: two separate blocks |
| Round brick face | 3941 face, 4733 temple, 553 cap | reads as a helmet or a robot |
| Minifigure head and hood | minifigure head, 30381 hood | reads at 2 studs |
| Scarf | 43898 (3x3 dish) behind a small face | reads |
| Anatomy head | about 3 to 3.6 studs with jaw, nose and hair cap | hair cap looks like a helmet, neck pinches |

A wing on a cap: 87087 held sideways on a side stud and turned on that one stud, a 35787 (2x2 triangular tile)
on it. Two single-stud turns in a row make it read from the front. Smaller:
4081b on a bar, 15712 on it, 88964 (bar with curved leaf) in the clip.

## 9. Mass for a robed figure

Never hang surface on a bare stick or a square column. With flat parts on a square column inside, the model passes the
check and still does not read as a robed woman.

- **Side-stud core:** alternating courses. Course A: two 30414 (1x4 brick with side studs), one facing front,
  one back. Course B: 87087 at the front corners, 26604 (studs on two adjacent sides) at the back corners, round
  a 3003. Front and back studs on every course, side studs every second one. 26604 at the front corners blocks the outer robe columns; use 87087 there.
- **Stepped bell:** ten layers round the core, each given as (height, half-width, front y), narrowing from a
  half-width of 6 at the hem to 3 at the waist; front rows of side-stud bricks so that folds have studs to stand
  on; side rows of 2 wide bricks. It can take 40 percent of all parts.
- **Ready-shaped mass:** a half cone as the whole dress front at small size; big single parts as body
  lines at large size: 87559 as a bent back, 35161 as a skirt, 47753 as a sack.
- Split a gray core into white above the waist where it can show.

## 10. Folds and pleats on single studs

**The core move.** A stack of 1 to 4 round 1x1 plates (4073 or 6141) on one side stud, then the surface part on
the top stud, turned freely (`step=15`, or `step=5`). The spacer lifts the part clear of the neighbouring studs
(a tile laid straight on one side stud collides with the studs beside it). `r.standoff(on, near, n)` builds the
stack.

- Try the thinnest stack first and go one plate deeper on a collision. Different stack depths between
  neighbouring folds are what make the folds.
- Long curved slopes upright as folds: 42022 (6x1) and 61678 (4x1), thick end down for a robe, thick end up for
  a bodice (bust at the top, thin at the waist). Leans of 1 to 7.5 degrees outward at the hem give a bell.
- Stagger the heights of neighbouring lines so seams never line up.
- Lean must be forced: pass `must={"up": out}` with a small `must_deg` and `max_err=0.04`. Without them it
  can take lean 0 and only report "off target".
- A curved slope facing the front reads as a flat rectangle in the front view. The outline comes from slopes
  seen in profile at the sides and from the edges of leaning front folds; leaning folds show gray side faces
  that read as fold lines.
- A row of pleats: one part per stud on round plates, leans within 4 degrees of each other, placed from the middle
  out. In tiers down a bell, for example 12, 10, 8 and 6 pleats. The same way makes the flutes of a column shaft
  and the ribs of a bracket.
- Hang the outer pair of pleats one belt row higher, so the square corners do not meet.

Cost: spacers are a quarter to a third of all parts.

At half size the same layouts fail: the pleat row gives a few planks standing far out, the standoff panel one chip.
Only the cover tiles still work. A layout carries its scale with it.

## 11. Cloaks and hanging panels

- **Hanger from an arm:** 2540 under the arm segment, handle to the back (`must={"front": (0, 1, 0)},
  must_deg=40`); a 4081b on the handle, stud to the front; a long plate (60479 1x12 or 91988 2x14) on that
  SINGLE stud by its end antistud, so it turns in its own plane to any lean; surface parts on the plate's
  studs.
- **Frame behind the figure:** columns of 22885 (1x2 brick with side studs) behind each flank; tiles hang on
  them on 1 or 2 spacers, leaning 2 to 13 degrees; inner folds gray as shadow.
- **Hinged panel:** hinge brick 3937 with 3938 tips a panel out of the frame 0 to 90 degrees.
- **From a bar:** one clip per stripe on the pole, like curtain rings. The sheet layouts made for a face with
  studs do not transfer to a bar.

With all of these the outline can be right, but the cloth reads as boards.

## 12. Cloth from large curved panels

This can read as cloth:

- curved Technic panels hung like cloth on single studs, each from one turned 1x1 brick with hole (6541);
- 67361 as a whole curved arm on a jumper;
- a gray sheet further back for deep shadow between cloak and robe;
- cloth as tapered panels, each pinned at its own angle and depth over a white core;
- a skirt from two wedge plates with folds over a smooth tile layer, on one pin.

Still simplified: big smooth sheets where marble has many folds, hinge ends visible at the hem.

A flag: stripe rows shifted one stud each, 45 degree cut tiles, 50950 as folds, the pole at 45 degrees to the
stripe rows.

## 13. Covering studs, shadow

- **Skin pass.** Loop over the free studs (`r.free(None, ["stud", "open_stud"])`), skip the hosts that must stay
  open, and put a 3070b (or 98138) on each along the stud's own axis: `near` = stud position plus 0.2 along its
  axis, `aim={"up": axis}`, `src=["antistud", "tube"]`, `radius=0.6`, `max_err=0.8`. It removes the saw-tooth
  look of bare studs.
- **Shadow hollow.** A light bluish gray surface set 2 plates back between two white forms separates them
  better than any edge. On white marble it does much of the carved look.
- White on white reads only through relief and shadow, and a renderer with soft even light shows less of it
  than a photograph does.

## 14. Both sides: mirroring

`r.attach_pair(...)` places the left part, then the right one as the mirror of the pose the left one really got
(plane x = `axis_x`), and takes the left one off again if the right one fails. For parts that are not
symmetric left to right it still needs help. Two helpers worth writing yourself:

- a pair helper that mirrors `near` about the axis and negates the x of every aim vector, with a switch for
  handed parts;
- a group mirror: for every left part of a group, attach the same id (or its handed partner: 54383/54384,
  24299/24307, 43722/43723, 41769/41770) on the renamed host at (-x, y, h), with `radius` = 1.5 + half the
  part's diagonal (a radius of 4 is too small for a 12 long plate whose centre is 7 studs from its stud),
  `max_err=0.4`.

For plain architecture take the simplest way: write one half and mirror the list.

## 15. Dead ends (do not repeat)

| Way | Result |
|---|---|
| Flat tiles as drapery | planks or louvres, not cloth |
| Curved slopes laid level at the corners | radiator ribs |
| Fanning curved-slope pleats | 3 plates thick, collide, fan only partly; tile pleats fan fully |
| A ball joint hidden under skin | the bone over the ball always hits the previous ball plate |
| A plate hung by its underside from a level clip | always collides |
| A ball joint as a cloak hanger | the socket plate cannot hang straight down |
| 2x3 wing plates as a winged cap | the undersides face the viewer |
| A mane of tooth plates at 3 studs | a tooth plate is 1.5 studs long; reads as a crown of leaves |
| A skeleton of clips and bars for a 5 stud figure | a clip is as big as a limb |
| Dense overlapping leaves | each leaf needs its own stud and the kit's `attach` refuses neighbours that touch; comes out sparse |
| A garland from two bars | a stiff V |
| A sack, a load, flesh | stiff separate parts; there is no way here for a large soft mass |

## 16. Expert pack: fans, fins, round bodies, scales, strands

Wedge-plate tapers are in `../geometry.md`.

- **Wedge-plate fan**: one wedge plate per ray, side by side, narrow end at the hub; the plate's own taper
  (9.5, 14, 18.4 or 26.6 degrees) is the step between rays. A jumper (15573) gives a node that falls between studs.
  Rays turned on one stud, one layer deeper, fill the gaps. A model judged from one side may be built in its own
  tilted frame, held on a stand by two clips on bars at a fixed lean.
- **Two-sheet fin**: two layers of wedge plates with their undersides to each other, studs outward. Any ray
  may lie over any other at any angle without hitting studs, and the far side is finished. Cost: half a plate of
  air between the sheets, seen edge on.
- **Round body from curved slopes**: a 2-wide plate along the middle of a flat studded skin, one plate
  higher; curved slopes (11477) from each edge up onto it. The section becomes an octagon and the body reads round.
  Plain slopes alone make scales but not a round body. A pointed head: two 22391 back to back with small slopes
  following the outline.
- **Scale pattern**: a curved slope and a rounded-end tile (24246) change sides stud by stud, like a chess
  board, so neither reads as a band. Many small slopes for scales beat one large curve. Grille tiles as thin rays
  read worse than plain tiles to a builder's eye.
- **Rounding a flat skin**: as the round body above: raise the middle row, let curves fall to back and
  belly, put scales between.
- **Flowing strands: still open.** A leaning, twisting band built from upright layers of plates, each edge cut by
  wedge plates along one shared chain of leans, holds the outline without stairs, but reads as straight runs
  with corners; curved wedge slopes (80177, 80178) as its skin look like scales. No technique in this package
  gives a smooth flowing strand yet.
- **One stud is not a hold.** Rays and fins on a single stud turn by hand. Give each a second stud where the fan
  allows, and list the rest in the note.
