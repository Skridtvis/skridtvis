# Large builds: one model, one or many designers

> **Alone, up to a few thousand parts:** read sections 2 (the grid), 3 (beds and tie courses) and 12 (what went wrong), and check the whole early and often; you are lead and
> designer in one. No slice orders, no waves, no publishing.

For a model of more than a few hundred parts with distinct elements: a whole facade, a street, a tower. One LEAD cuts the model into SLICES on a master grid and steers from the picture of the whole. Each
DESIGNER builds one slice in its own folder and publishes it. A tool puts the published slices together and
checks the whole as one model.

The grid does the work: with it, designers who never speak to each other can come out as one connected model.
This is one way to do it, not the only one. Bend it where your model asks for it.

**One designer can carry a large build.** The grid, the slices and the whole check work just as well with ONE
designer who builds the slices one after another. "Many designers" below means "as many as
you have": with one, that designer is also the lead, and the lead's loop (section 7) runs between slices. Choose many
when the clock is short or the model is very large (tens of thousands of parts); one is enough for a few thousand.

The levels (boxes, then body and surface: `../SKILL.md`, the rundown) run through the WHOLE model: every slice in plain mass first, then the next level; what the person is shown is the whole.

Run the toy first: `kit/examples/two-slices/` (two slices, 34 parts, every tool once). In a copy of that folder:

    export BUILD_WORKSPACE=$PWD PYTHONPATH=/path/to/build-with-bricks/kit
    ~/.build-with-bricks/python make_grid.py
    (cd slices/wall && ~/.build-with-bricks/python build.py) && (cd slices/post && ~/.build-with-bricks/python build.py)
    ~/.build-with-bricks/python /path/to/build-with-bricks/kit/tools/fullcheck.py      # placed 34 parts, collisions: 0, pieces: 1

## Contents

1. The workspace
2. The grid
3. Beds and tie courses
4. The common rules every designer gets
5. A slice order
6. The designer's loop
7. The lead's loop
8. Correction waves
9. Shared code between designers
10. Repeats and variants
11. Two designers on the hardest element
12. What went wrong, and the guard for each
13. What the check does not say

## 1. The workspace

    WORKSPACE/
      GRID.json            the contract: every slice's box and where it is placed (written by make_grid.py)
      make_grid.py         the lead's script that writes GRID.json
      docs/COMMON.md       the rules for all designers
      docs/orders/<slice>.md
      slices/<slice>/      one designer's folder: build.py, NOTE.md, out/
      published/           <slice>.ldr (the latest) and <slice>-vNNN.ldr (every version, never overwritten)
      state/               assembly.ldr, picture.ldr, CHANGES.txt (one line per publish)

The tools find the workspace by the nearest `GRID.json` at or above the current folder, or by the environment
variable `BUILD_WORKSPACE`.

## 2. The grid

One frame for the whole model: x in studs from the viewer's left edge (0) to the right, y in studs (negative
toward the viewer, positive into the model), h in plates. Everything that carries something stays on whole
studs in x and y, so slices meet.

`GRID.json`:

    {"title": "my-model",
     "slices": {"<name>": {"box": [x0, x1, y0, y1, h0, h1],   the hard limit of the slice
                            "places": [0, 23, 46],             x offsets where it is placed; [] = not placed
                            "mass": [[x0, x1, y0, y1, h0, h1]],  placeholder boxes for the picture
                            "col": 15}}}                        placeholder LDraw colour

- A slice that repeats (a bay, a column) is drawn once in LOCAL x (0 = its left edge) and placed many times.
- **The grid is made before any brick.** With `mass` boxes the first picture of the whole exists before any
  designer has published: proportions can be judged and changed while a change is still free.
- Give every part of the model to exactly one slice. A strip that belongs to nobody shows bare studs.
- Say who owns the space in front: "everything in front of y = 0 up to h 82 is yours; behind it is theirs."

## 3. Beds and tie courses

- **Beds:** the fixed planes where slices stand on each other (for example h 6, 120, 303, 329, 357, 377). At
  its bottom plane a slice offers normal undersides to the studs below. At its top plane it leaves plain studs
  exactly where the order says the next slice stands, and tiles everything else that shows. At least 8 studs
  of contact per bed.
- Each order names the exact stud field of its bed and of its top: "TOP at h 303: studs at least over x 3..9,
  y 3..9".
- **Tie courses:** the lead owns two crossed layers of plates at a few of the beds, running through all the
  slices and across their joints. They are what makes the whole one connected model. Slices that pass a tie course
  leave a slot for it.
- Nothing of a slice may reach past its bed. (Flowers of a capital that poke 2 plates into the tie course above
  are a collision on every column.)

## 4. The common rules every designer gets

One file, read first. It holds:

- the frame, the scale module, the colours and what each is for;
- the beds, and "the grid is the contract";
- the rhythm: **publish a complete simple version within about 10 minutes, then keep improving.** A plain
  box that stands where it should, on its bed, is worth more to the whole than a fine fragment;
- the limits: work only in your own folder; one build process at a time; a round budget;
- "if your order conflicts with the grid: decide, build, and say so in your note";
- the technique files;
- what to hand in and the final message (at most 12 to 15 lines: what is published, what carries
  it, what is weak, what the neighbours must know).

## 5. A slice order

Short, about 2 KB. It names:

- the slice name(s), how often placed, the global x range; the box; the centre line;
- which reference pictures to look at, and which earlier builds of the same kind of thing;
- the bed it stands on and the top it must leave, as stud fields;
- the content as a short profile from below, with heights, depths and COUNTS ("37 brackets on a 5 stud pitch
  from x 17 to 202, one on the centre line");
- what must read from the main view; a technique hint where one is known;
- structural demands ("the cornice stands out 7 to 9 studs: long plates front to back, held down behind");
- what it must share ("write your bracket unit down in five lines: the pediment wants the same one").

Check the order on the grid on three axes. Figure boxes and free heights given by formula easily
go wrong: see section 12.

## 6. The designer's loop

    import sys; sys.path.insert(0, ".../kit")
    from slicekit import Slice
    r = Slice("post")                      # the name is the key in GRID.json
    r.put("3003", "white", 0, 0, 9)        # exact placing on the grid; the calls: the texts in kit/slicekit.py
    ...
    rep = r.report()                       # names what collides and what is loose
    r.look("out/front.png", az=0, el=8)
    if rep["ok"]: r.publish("first complete version: plain post with two eyes")

`publish` refuses unless the slice is connected in one, has no collision and lies inside its box. On success it writes
the numbered copy, replaces the latest, and adds a line to `state/CHANGES.txt`.

To test against a neighbour, include its published file in a scratch slice and run `report()`:

    t = Slice("scratch"); t.include(".../published/pediment.ldr"); t.include(my_slice); t.report()

Check EVERY neighbour, not the handy one. What you miss here, the check of the whole has to find.

## 7. The lead's loop

| Step | Tool | Reads |
|---|---|---|
| Put the model together | `~/.build-with-bricks/python kit/tools/assemble.py` | published slices, boxes for the rest |
| Check the whole as ONE model | `~/.build-with-bricks/python kit/tools/fullcheck.py` | collisions by pair of slices, loose parts |
| A picture of the whole | `~/.build-with-bricks/python kit/tools/picture.py state/now.png` | front and three-quarter |
| Close-ups | `~/.build-with-bricks/python kit/render/render.py state/picture.ldr X.png --pps 18 --el -12 --crop ...` | one region |

- **Check the whole early and often.** Slices that are clean alone still collide with their neighbours, often in many
  places at the first check of the whole. Late changes, such as new mouldings, bring collisions back.
- **Steer from the picture of the whole.** Patchy stone tone, relief that looked stuck on, bays that repeated
  like wallpaper and a weak centre figure show only there.
- For sculpture: photograph and model at the same size, one above the other.
- Even at 70,000 parts a check takes about 15 seconds, a picture of the whole under a minute.
- Keep a log of your decisions with the time. Tell every designer a decision that changes the kit, the grid or
  a shared rule: they must re-read what changed.

## 8. Correction waves

Resume the SAME designer (it knows its slice) with a short message, in this form:

    Lead to <slice>: v7 is very good, the palmettes carry the line. Last wave, about 6 rounds:
    (1) shots/c5.png shows sky through a thin wedge at the right foot (about x 190..200, h 378..384):
        close it from behind.
    (2) ...
    (3) ...
    Then publish and stop.

One line saying what works. A budget in rounds. Three to six numbered points, each with a place in
coordinates, the picture that shows it, and the target. A clear end. Ask for 6 to 15 rounds,
not 30.

For long runs:

- **A clock time, not a duration.** Told a number of minutes, designers tend to stop early. Give the time of day
  to work to, and a numbered **reserve list** of further passes: with only a deadline they may stop early and watch. Add "never wait for a timer; re-check after your own publishes only".
- **Fresh designers for very large contexts.** Resume the same designer while its context is moderate; from about
  300,000 to 350,000 tokens, start a fresh designer on the slice with its order and a short handover note.
- **A fresh art-director review between waves.** A reviewer who did not build anything is shown the whole beside the
  photographs at the same height and gives the five most visible weaknesses of the whole, what must be kept, and an
  order per slice. The next wave goes from those orders.
- **The signature gate per slice:** a slice with a known miss and clock left keeps building.

## 9. Shared code between designers

- A shared library (one anatomy for all the figures) makes the group look like one hand. Give it a
  designer of its own.
- **Freeze it.** If the library's designer saves work in progress into the file others import, their slices
  stop building. So: numbered copies (`bodies_v6.py`,
  `bodies_v7.py`); others import a number, never the working file.
- A README with the names and the joint points before anyone is told to use it.
- **The slice that owns a limit publishes it as data.** A formula for the free height under a
  sloping roof easily forgets the brackets under it. Let the roof's designer write a table of the
  exact free height at each x, and keep the figures 2 plates under it.
- A shared floor: what stands on it goes first; the floor's owner leaves those cells open and closes the floor
  last, from the published files.

## 10. Repeats and variants

A bay placed seven times reads as wallpaper. Make variants from ONE function with a flag, publish each under
its own slice name with the same box, and spread them over the places (three window bays, two door bays, a
railing with a hole for a flag's foot). Vary what the real building varies. Random variation (blocks standing
proud at random, a second stone tone on random stones) reads as boxes stuck on and as patches: leave it out.

## 11. Two designers on the hardest element

Give the hardest element to two designers who do not see each other's work ("do not copy the other
construction"), let both publish, look at both in place from the main view and from 20 degrees, and choose.
The second may find a different principle (large curved panels as cloth, one bent tapered brick as a whole arm).
The other stays published with `places: []`.

## 12. What went wrong, and the guard for each

| What happened | Guard |
|---|---|
| The worst seam: set-back side parts against the returns of the centre part | draw the plan of every seam into both orders; name the y where each stops |
| A slice reached past its bed into the tie course | check top and bottom h in `report()` against the box |
| Free height given as a formula, wrong | the owner of the limit publishes a table |
| A strip between two slices belonged to nobody | every cell of the plan has one owner |
| A live shared library broke the slices that used it | freeze numbered versions |
| A designer ran a shared tool by accident and rewrote the assembly | shared tools are the lead's; say so |
| Designers read a picture from before the build had finished | check the picture's time against the run |
| Sizes drifted between slices (heads of 2.4, 3 and 3.6 studs; dentil spacing three ways) | one number in the common rules; one shared unit |
| A wrong claim in a report ("2 plates clear": it was 0 to 2) | the lead re-checks claims that matter |
| An idea of the lead's own was wrong and cost waves | try a new idea on ONE slice before telling all |
| Records disagreed at the end (common rules, orders and grid said different things) | when a decision changes, change the file that states it, the same minute |

## 13. What the check does not say

Say in the note what you did not look at:

- whether it would stand: figures on one stud, raking cornices on two pairs of hinges, flags on a hinge of 2 studs
  all pass the check;
- the order a person would build it in: a whole wall can hang from the course above. Record the building order and
  the sub-assemblies;
- whether each part exists in its colour: that is the colour check, `kit/modes/cli.py`;
- the price and a parts list; whether it opens in other software;
- what is hidden inside and could be left out.
