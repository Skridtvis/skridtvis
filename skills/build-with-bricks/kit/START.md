# Your first model with the kit

What the machine needs: `INSTALL.md`. Make a folder for your model **outside the skill** and stand in it: everything you build stays there. Save this as `first.py`, put in the full path of the kit's folder, run it.

```python
import sys; sys.path.insert(0, "/path/to/build-with-bricks/kit")
from slicekit import Slice
r = Slice("first")                                    # the name of the saved files
r.put("3031", "green", 0, 0, 0)                       # plate 4x4: its corner at x 0, y 0, height 0
r.put("87087", "white", 1, 1, 1, name="core")         # brick 1x1 with a stud on its front, one plate up
r.put("3005", "white", 2, 1, 1)
r.put("3004", "white", 1, 2, 1)
r.stack("3022", "red", on="core")                     # plate 2x2 on top: height counted for you
r.attach("3070b", "yellow", on="core", near=(1.5, 0.8, 2.5), aim={"up": (0, -1, 0)})   # tile on the side stud
r.report()                                            # hits, loose parts, size
r.save("out")                                         # a FOLDER: out/first.ldr and the pictures
```

Then, with the same path:

    ~/.build-with-bricks/python /path/to/build-with-bricks/kit/tools/checks.py out/first.ldr

Look at `out/first-sheet.png`. (Pictures called `first-light-...` are the same views in light colours, drawn when a model is mostly dark.) One connected group and no collision says that it holds together, not that it looks right.

**Numbers:** x and y in studs, height in plates (a brick is 3), the front is -y. Colours by LDraw name, parts by LDraw number. `near` in `attach` and `r.where(name)["center"]` mean the middle of a part, h in plates too; the bare `.center` of a placed part counts z in bricks: times 3 for plates.

## The calls you need most

| You want | Call |
|---|---|
| a part by its words, or what one is like | `kit/tools/part.py corner round`, `part.py 87087 --full` |
| a part upright, on its side, at any angle | `r.put`; `r.turn("3070b", "white", "front", "up", 4, 2, 6)`: where its own top looks, where its front looks, smallest x, y and h; `r.pose` |
| a part on a certain stud, clip or bar | `r.attach` |
| the second half of a hinge | `r.swing` |
| the turntable 61485 on its base 60474 | `r.put`, or `r.attach` with `src="turntable_ring_in"` |
| the control stick 4593 in its base 4592 | `r.attach`; leaning: `r.swing`, down to flat (90), no further |
| to fill a rectangle, any shape, a wall | `r.fill`, `r.cover`, `r.wall` |
| to bring in another model | `r.include("other.ldr", 4, 2, 6)`: moved by x and y in studs, h in plates; `hinge=((0, 0, 0), (0, 0, 1), 90)` turns it first, here a quarter about the upright line |
| a small thing others have solved: a lamp, a tap, a chair | `solutions/sol.py see "street lamp"`, look at the sheet, then `sol.place(r, 335, at=(4, 2, 1), facing="front")` |
| one quick picture | `r.look("look.png", az=30, el=15)` |

`put`, `turn` and `pose` do not refuse a bad place: `report()` tells you. `stack`, `attach` and `swing` refuse, with a reason.

**More:** the text under each call in `slicekit.py` and `robot.py`; sideways fronts, frames and angles ready to place: `techniques/START.md`; small things made of a few parts: `solutions/START.md`; the checks: `../check.md`; large models in parts: `../library/large-builds.md`; whole small scripts: `examples/`.
