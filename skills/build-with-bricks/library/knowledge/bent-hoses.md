# Bent hoses, soft axles and cables: `r.bend`

A hose bent along a curve, counted as ONE part with its real number.

## The call (slicekit)

```python
r.bend("71551", "white", centre=(8, -1.5, 20.5), radius=3.5)            # an arc: half round, seen from the front, rest straight at both ends
                                                                         # (y -1.5: 0.1 stud in front of a band face at y -1.2)
r.bend("76270", "white", centre=(5, -1, 10), radius=5.25, degrees=180, face="front", middle="up", tails=(.25, .25))
r.bend("71175", "black", path=["clipA", "clipB"], bow="up")              # from holder to holder
r.bend("71192", "black", path=["c1", ("c2", 3), (6, 2, 14, "right"), "c3"], tails=(None, None))
```

- **Arc**: `centre` (x, y, h), `radius` studs, `degrees` (default 180), `face` = the side it is seen from, `middle` = the way from the centre to the middle of the arc.
  What is left of the length goes straight on at both ends; `tails=(a, b)` sets them, `None` takes the rest.
- **Path**: holders in order. A name of a placed part takes its free clip (a hose, soft axle, cable), pin or axle (ribbed hose) or stud (8.5L hose);
  `("name", n)` a connector by its number in `part(id)`; `(x, y, h[, way])` a place. The curve between is the one an even rod of that length rests in,
  bending least. `tails` = studs beyond the first and last holder (default: half a stud past a clip); `bow` = the side it bulges to when nothing else decides.
- Prints one line `BEND`: length drawn and real, tightest radius, what holds it and where. A line with `!!` is a fault, also found by the check K-BEND.
- Refused (ValueError): a part it cannot bend; a curve that needs a longer part (the line names one that fits); a bend tighter than the smallest radius below.
- A clip already placed that the curve passes through is gripped exactly; one that just misses is named.

## What it bends, and how tight

| Kind | Parts | Held by | Refused under / warned under (radius, studs) |
|---|---|---|---|
| Flex-System hose, a stiff 3 mm tube (BrickLink "rigid hose") | 76263 3L to 22296 53L: 76324 9L, 71192 16L, 76270 17L, 71582 18L | clips anywhere along it; its ends as a bar's | 1.0 / 2.2 |
| Soft axle | 32580, 32199, 32200, 32201, 32202, 32235 | the 1 stud tips: clips, holes; the middle is a cross axle | 1.4 / 3.8 |
| Ribbed hose, 7 mm | 72504 2L to 22678 31L | pushed over a pin or axle at each end, 1 stud deep | 0.7 / 1.0 |
| Hose with a bar at each end | 27328 10L, 14301 11.5L, 57539 19L | clips on the end bars; its middle is thicker than a bar: a clip there hits it | 0.85 / 1.5 |
| 8.5L hose | 73590a, 73590b | studs at the ends | 0.45 / 0.75 |
| Cable | 27965 | clips on the bars beside the rings | 0.8 / 1.0 |

The radii are the tightest and the lower quarter of the bends drawn in recorded sets: drawings after real sets, not measurements of parts.
For the 10L to 19L hoses take them as a rough guess. Try a tight bend by hand.
A grip excuses an overlap only within 0.5 stud of the clip and where the part turns 20 degrees or less within 0.6 stud on each side; the holder's body inside a tight bend is a collision.
A clip holds only within 0.25 LDU and 0.6 degrees of the curve, and not with the tip in its middle (tails 0); a hollow stud (85861) from tails 0.2. An end not held, or a holder the part also hits, is no hold: `r.bend` says so.
A soft axle through a pin hole or axle hole (3700, 32064) in the middle of a bend is held from radius 1.72, as in a clip, if the bend's sagitta over the hole stays within the room left plus 1.85 LDU, a drawing allowance (axle and hole are both drawn at radius 6), not a real hole's play: 32064 1.5 past at 1.72, yes; 59443 (2 studs) 2.7 at r 4, no. An axle's cross turned over 6 degrees is no hold. A hole further along is a second hold only where the part runs within 1.6 LDU of its axis.
A ribbed hose is straight 1 stud deep: a longer pin (6558) hits its bend, 3673 fits. A part that would pass through itself (a full circle, tails that cross) is refused; from a file, K-BEND P1.

## A rib on a ring

A raised line on an arch band of two 24599 (radius 3 to 5) turned to the front. The band's middle is radius 4: a 71192 (16L) in white goes round it and leaves
tails for clips; a 71551 (13L) at 3.5 sits near the inner edge. The band's face lies at the y you turn it at: a hose centre 0.2 stud in front lies on it, 0.3 stands
0.1 off. Hold the hose at its ends only, under the springing (clips 60897, or 15712 on a jumper), ends straight down and hidden: no clip fits on the band.
Held at its ends only, it may spring off: ask for one try by hand.

## In the file

A sub-file of its own (`0 FILE 71551-bent-xxxxxx.dat`, unofficial part), placed once in its colour, holding short lengths of the part's own LDraw shape in
colour 16: the layout recorded sets use for bent hoses. Any LDraw program draws it; the parts list counts one 71551. The curve stands in `0 // BENT` lines,
from which the kit reads it back as the same part. The editing lines of LDCad are left out.

## What the kit does not say

Whether a bend keeps its shape, springs back or sags; how strong a clip holds; the twist of a hose; ribbed hoses over an axle that turns. A hose held at its
two ends only, as round an arch, would push outward: put a clip at its crown or let it rest on what is under it.
