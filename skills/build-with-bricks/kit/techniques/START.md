# Building techniques: find one, place it

307 ways to turn studs sideways or upside down, shift by less than a stud, build at an angle or round, letter and texture a face.
166 have a ready layout that `tech.place` sets into your model. The rest are ideas or warnings. Where each comes from, and under which licence: `SOURCES.md`.

**Good for:** smooth fronts, sideways panels, openings, small offsets, frames, letters. **Weak for:** round towers, aircraft, landscape:
there read the package's own pages first (list below), then take single joints from here.

**Look it up: `find` before you plan each zone;** `CATALOGUE.md`, one line each, only when `find` settles nothing. Come back when you write "these studs must face sideways", "flush with the edge",
"half a plate left", "at 45 degrees", "a thin stripe", "a word on it"; when you are about to push a part where no stud, clip or pin
takes it; when the same corner has failed three times. Not needed for studs-up walls.

**The kit's check sees hits and joints, not shape: a curve turned the wrong way passes. Look at your picture.**

What a small thing can be made of (a lamp, a beak, a tap) is another list: `../solutions/START.md`.

## Commands

    python3 tech.py show <name> --at X Y H --turn Q      limits, where it holds, what must be smooth, parts, in your model's numbers
    python3 tech.py show 4070                            techniques that use this part
    python3 tech.py find "a door that stands open"       the first door
    ~/.build-with-bricks/python tech.py code <name> --at X Y H --turn Q      the same as plain put, turn and pose calls (needs the kit's install)

`show` and `code` also take `--up W --front W --mirror`. `find` prints after `<-` which of your words it met.

## In your build script

    import sys; sys.path.insert(0, "<this folder>"); import tech
    names = tech.place(r, "bracket-plate-tile-one-stud", at=(4, 2, 3), turn=1, col="white")

- `r` is your Slice or Robot. x, y in studs, h in plates, front is -y: the kit's own frame.
- `at`: smallest x and y, after turning, and underside of the part the card names. `turn`: quarter turns counterclockwise from above.
- `up="front", front="up"` lays the whole module over; `mirror=True` exchanges left and right.
- `col="white"` or `col={3: "white", "3069b": "black"}`: number on the card or part id. Without it: the sample's bright colours.
- `skip=[3]` leaves parts out; `swap={3: "2412b"}` puts in another part of the same size.
- On the card: mount = skip it where your wall does that job; sample = what it carries, yours to choose; "stands for YOUR model" =
  not placed, your model must have that there. `leave=("your model", "sample")` drops the samples too.
- What does not fit is refused: nothing is placed, the error says which part hits what. `quiet=True` prints nothing.

## On a model that stands already

    names, call = tech.place_on(r, "bracket-plate-tile-one-stud", stud=(4, -0.6, 3), facing="front")
    rows = tech.parts("bracket-plate-tile-one-stud", at=(4, 2, 3), turn=1)

- `place_on` takes a stud of YOUR model and the way it faces (up, down, front, back, left, right). It snaps to the nearest free stud
  facing that way, tries every way to lay the module and each of its hold points, and keeps the first that fits with no hit and no loose
  part. It returns the names and the plain `tech.place(...)` call it used: copy that into your script.
- `parts` gives the module's parts as rows in your model's numbers (id, colour, role, which way up and front, corner, a `put` line),
  for when you want to place them yourself.
- `up=` alone on a side face: front defaults to "up".

## Not covered here

Go there instead (paths from the skill's folder; robot.find is the kit's).

- A smooth underside: inverted tiles, ordinary parts: library/techniques-architecture-and-details.md, section 3, Smooth underside; round its corner: 24201, 32803
- A round tower that gets narrower: nothing ready in either; straight round walls: library/knowledge/round-wall.md
- A stripe that winds round a tower: nothing ready in either
- Domes, half balls, quarter domes: library/techniques-architecture-and-details.md, section 1, the search words; sizes that fit a ring: show macaroni-ring-curves
- Railings, fences, balusters: library/techniques-architecture-and-details.md, section 6; robot.find("fence")
- A balcony, a floor that stands out: library/techniques-architecture-and-details.md, sections 3, 8
- Stairs, steps to walk on: nothing ready in either; ordinary plates; robot.find("ladder")
- Natural rock, cliffs: nothing ready in either; the idea snot-rockwork; robot.find("rock")
- A glazed round room, a lamp room: library/knowledge/round-wall.md, ready parts; robot.find("panel")
- Doors or windows in a round wall: nothing ready in either; the openings here are for flat walls
- Dials, clock faces, pointers: library/knowledge/dial.md
- A box smooth on all sides, a radio or speaker body: library/knowledge/box-skin.md
- Wings, tails, fins of an aircraft: geometry.md, Slopes, wedges, rings
- Struts, poles and legs at a lean, held at both ends: library/techniques-architecture-and-details.md, section 6, straight pole at a free lean
- Propellers, rotors, things that spin: robot.find("propeller")
- Teeth or brackets under a cornice: library/techniques-architecture-and-details.md, section 4; library/knowledge/cornice-small.md
- A cornice on one face only, or round a corner: library/knowledge/cornice-small.md; library/techniques-architecture-and-details.md, section 3
- Tying two walls where they meet: nothing ready in either; let the courses overlap
- Closing the edge and the corner where two skins meet: skin-whole-stud-bracket, corner-post-under-lid, lid-lip-over-thin-skin, seam-filler-1x1
- An ear, horn or fin on a head: ear-hinge-brick-tilt, ear-click-hinge-tilt, ear-wings-double-post
- A wall corner rounder than 2 studs, the edge of a top: library/techniques-architecture-and-details.md, section 3, Half round edge
- A large disc or dish on side studs, a big eye: library/knowledge/dial.md, for a disc stood up
- Feathers, scales, fur: library/techniques-creatures-figures-cloth.md, section 16, Scale pattern
- Beaks, ears, horns, animal wings and tails: library/techniques-creatures-figures-cloth.md, section 3
- An egg, a ball on another core than 4 x 4 x 4: nothing ready; lowell-sphere gives the rule
- Wheels, axles, arches, windscreens, bonnets, lamps: library/knowledge/subjects/vehicles.md; robot.find("windscreen")
- Ordinary doors, windows, glass: robot.find("door"); standing open: hinge-plate-angled-walls
- Gables, pediments: library/knowledge/gable-row.md, gable-large.md
- A plain smooth roof, top or floor: r.cover in kit/slicekit.py

## Marks

No mark: a ready layout of ordinary joints. [care]: only within the CARE line. [disputed], [unclear if allowed]: take another if you
can; `place` wants `accept=True`. [idea]: no ready layout, try it beside your model first. NOT ALLOWED: `needs/not-allowed.md` names
the legal way. The kit counts joints, not strength: the STRENGTH line is a guide, do not promise more than it says.
