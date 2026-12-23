# Gable of wedges on edge, for a row of windows

A small pediment, 4, 6, 8 or 10 studs wide. Script: `kit/examples/gable_row.py [4|6|8|10] [quiet]`. One large window: `gable-large.md`. Open, two bars and no field: "Open truss" at the end.

**Principle.** A left and a right wedge stand on edge; their cut edges are the slopes. 4 to 8 wide the moulding covers the studs of the wedge plates.

**y 0 is the wall's face**: the wall stands at y 0 to 1, the 87087 in it; minus y is toward the viewer.

**Heights** are in plates from **B = underside of the course of 87087 that holds the moulding**, as in `gable-large.md`. 87087: B to B+3. Moulding: B+0.5 to B+3. Top: B+5.5 (4, 6, 8 wide), B+7.9 (10 wide; the gable alone is 4.9).

**The rule, 4, 6, 8 wide** (W = width, x = left end, b = B+0.5; every plate, tile and wedge: `turn(part,"white","front",F,x,y,b)`)
1. One 87087 per stud of width, side studs out.
2. Plate, F "up", y -0.4 and -0.8.
3. Left wedge, F "left", at x; right wedge, F "right", at x + W/2; y -1.2 and -1.6.
4. Tile, F "up", y -2.0.

| W | Wedges | Angle | Plate | Tile |
|---|---|---|---|---|
| 4 | 24307, 24299 | 26.6 | 3710 | 2431 |
| 6 | 43722a, 43723a | 18.4 | 3666 | 6636 |
| 8 | 41769a, 41770a | 14.0 | 3460 | 4162 |

Order without the letter a.

**10 wide.** Wedges 3505, 3504: a brick thick, no studs, standing on the moulding, 18.4 degrees. Not made in tan: check the colour. Step 1 as above, then plates and tiles with the same `turn`, F "up", at b:
- y -0.4: 3023b at x, 3795 at x+2, 3023b at x+8
- y -0.8: 3623 at x, 3020 at x+3, 3623 at x+7
- y -1.2, -1.6: 4477 at x
- y -2.0: 3069b, 6636, 3069b at x, x+2, x+8
- `pose("3505","white","front","left",(x+2.5,-.4,b+3.75),point=(.5,-.5,0))`
- `pose("3504","white","front","right",(x+7.5,-.4,b+3.75),point=(-.5,-.5,0))`

Three studs hold each wedge. Flaws: bevelled face; blunt point, 0.3 stud flat; slopes end 0.3 stud above the moulding.

**Tiles in a row** where none spans: long one in the middle, so no seam meets the wedges' joint; whole plates behind the seams.

**In a brick wall.** Put B on a course line. The moulding's top is level with the top of the 87087, so whole courses go on at once behind the gable. Half a plate of the 87087 shows below the moulding: white over the window's surround, the wall's colour where the moulding reaches past it.

**Over the opening** the 87087 carry nothing sideways. Under them a plate that rests on both jambs, its top at B (for example opening 4, 3460 with 2 studs on each jamb; opening 6, jambs 1, 3034; window frames below it); behind and above, long bricks across their joints.

**Beside a large pediment:** `gable-large.md`, the paragraph "Side by side".

**Notches.** Moulded into all these wedges, in the rear half of the thickness. Hidden straight from the front and from below; at 35 degrees, 18 up, they already break the outline against the wall. Expect to see them there. Pictures: `gallery/gable-row.png` (10 wide), `gallery/gable-row-notches.png`. Quieter, 4 to 8 wide: one wedge layer at the wall (y -0.4), three plates in front: one row of notches, but the gable lies 1.2 behind the moulding. Flat, 4 to 8 wide: wedge y -0.4, plate -0.8, tile -1.2. Over a surround one tile thick it may look a little better than the 2.0 deep one: try both.

**What the script makes:** 4, 6, 8 in all three layouts (plain, `quiet`, `flat`), and 10. No way here for odd widths, for 12 (78444 / 78443 leave a stud in view) or for a deep field.

## Open truss, 8 wide: the second form, beside the closed wedges

An open pediment over a window or door: two bars on the wall, no field. Here: white bars on a light nougat wall.

- **Bars.** Each bar is plates on edge against the wall, 1 stud wide, three layers, 1.2 studs deep (back, middle, tile in front). Hole span L 4 from the foot hole to the apex hole; feet 7 apart (D 3.5 each side of the middle): slope 29.0 degrees, cos = D / L. Outline 8.4 wide, peak 3.2 studs over the ledge.
- **Holds, three, all hidden.** Foot: the bar's back plate's first hole on the side stud of one 87087 in the wall course just above the ledge, flush, in the wall's colour (side stud 10 LDU from the cell's middle). Apex: the two bars share one stud, the right back 35480's last stud in the left middle 35480, under a round tile 98138. 35480's round ends keep both apex ends inside the outline (square ends poke 0.19 stud above the other bar). The foot's lower corner rests on the ledge: contact, not a joint.
- **Seen from** the front, 35 degrees both sides and from below: no hold, no stud. Nothing stands above the bar line.
- **Not at 6 wide:** L 3, D 2.5 gives 33.6 degrees and the bar ends stand 0.19 past a 6 wide ledge. A flatter truss needs feet 9 apart.
- **Weak:** the pediment hangs on the two foot studs (K-WEAK P2; try by hand); 87087 is rare in light nougat (common in white: check the wall colour with `made()`); the round peak reads as rolled logs. Bars one plate thinner may look a little better: try it.
- For an open pediment over a window, try this one before the closed wedge triangle, and compare the two.
