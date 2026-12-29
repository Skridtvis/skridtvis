# Subject guide: vehicles

Cars and small vehicles at the size of an 8-wide sports-car set. Part numbers are LDraw ids. These are starting
points, not ready layouts: place one, look at it, then go on.

A boat or a crane with a stay, rope, chain or hung load: `../lines.md`, before you place mast or boom; the two lugs must fit the line.

A body rounded at its corners seen from above, or a post or arm that thins upward or flares at its foot: `../../../geometry.md`. A body with smooth, flush walls, no studs showing: `../box-skin.md`.

Exhausts, lamps, mirrors, grilles, engine parts made of a few parts: `~/.build-with-bricks/python kit/solutions/sol.py see "exhaust pipe"`, from the skill's folder.

## 1. The order

- **Name the standard** ("an official 8-wide sports-car set", "a 6-wide town car") and attach one picture of that
  standard (reference only, its source recorded). A part range alone is easily read as a ceiling, and the car comes out in
  plain bricks and plates where the standard uses curved slopes, SNOT sides and wedges.
- **Width sets the scale.** 8 studs wide for a car about 1.8 m wide: 1 stud is about 22 cm. Then length, wheelbase
  and roof height follow from the photographs; from words (a named car), from the car's published sizes with
  their source.
- **Say whether a minifigure sits inside.** It fixes the roof height (section 4).
- **Ask for a true side view.** The side profile is the signature of almost every car, and it is easily lost.

## 2. Chassis

- A full plate layer about 5 plates up, lying over the sill, bumper and axle bricks; a 2-wide spine (plates 2x12 2445
  and 2x6 3795) running across both axle stations; two plate belts round the whole body higher up.
  For a car that is lifted by the roof, tie roof and chassis through many studs, about 30 per side.
- Every course overlaps the one below on many studs. Never a body on 2 studs.

## 3. Wheel station

| Need | Parts | Note |
|---|---|---|
| Axle that turns | Technic axle 6 (3706) through four Technic bricks 1x2 with hole (3700) | an axle 8 (3707) collides: the rim's hub is closed, the axle must end inside it |
| Wheels 24 mm | rim 18976 with tyre 18977 | 3 studs across: axle centre 3.75 plates above the ground |
| Wheel arch | car mudguard 18974 (4x2.5x2.333) on the outer Technic brick plus two 1x1 bricks | arch inner top about 1 plate over the tyre top |
| Smaller, older style | plate 2x2 with wheel pins 4600 or 6157; rims 4624; tyres 3641; mudguards 98282, 50745 | try the fit on one wheel first |

Both wheels go on one axle by `r.attach(rim, ..., on=axle, host_types=["axle"], src=["axle_hole"], near=...)`: an axle stays free for a second part.

Set the wheels flush with the arch face. Wheels set a quarter stud in, under arches set half a stud in, look small
from the front three-quarter.

## 4. Seated minifigure

A seated minifigure needs about **9.5 plates** from the bottom of the seat part to the top of the head (an
estimate; torso 4 plates, head 3). Seats (4079) on a pan one plate lower than the chassis plate keep the roof at 15 to
17 plates; the steering wheel (30663) sits on a 1x2 column.
Standing, a minifigure is about 12 plates to the head top.

## 5. Body: the idiom of the standard

| Feature | Way |
|---|---|
| Round roof and falling roof line | curved slopes (11477, 15068, 93606) along the roof edges and the rear; not a flat plate to the end, which looks like a van |
| Bonnet in one sweep | curved slopes from nose to windscreen; no plate step behind the nose |
| Windscreen, rear window | 92583 (3x6x2), 4176 (2x6x2); 3823 (2x4x2) can read as a hollow on a 6-wide rear |
| Glass flush with the side | dark transparent bricks and plates in the window band |
| Headlights swept into the wing | 11211 with a transparent clear 1x2 tile (3069b) on its side studs, a transparent clear 11477 above |
| Chrome grille bar | 1x2 grille tiles (2412b) on a 1x4 brick with side studs (30414) |
| Mirrors | 87087 with a 1x1 tile (3070b): 0.4 stud out |
| Round bumper corners in plan | try corner-round tiles and bricks (27925, 25269, 3063b) |
| Sides | SNOT panels: side-stud bricks (30414, 11211) with tiles, so the side can carry curves and stripes |

## 6. Judging

- Render a second copy in a light colour when the car is dark: the shape of a black car is hard to judge
  otherwise.
- Compare the side view first, then the front three-quarter. A stranger must name the type of car from the side.
