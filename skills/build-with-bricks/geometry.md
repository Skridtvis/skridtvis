# Exact geometry

Numbers that make a turned, leaning or sideways part sit exactly.

## Units

1 stud = 2.5 plates = 8 mm. 1 brick = 3 plates. In LDraw units: stud 20, plate 8, brick 24.

- **5 plates = 2 studs. 5 bricks = 6 studs.** Here sideways parts meet the normal grid again. An odd number of studs never equals whole plates: it needs one half-plate part (a bracket's leaf, a headlight brick's recess).
- **Bracket leaf + plate + tile = exactly 1 stud.** Plate + tile on a side-stud brick = 0.8 stud. Never both in one face.
- A skin on top runs in whole plates, so it can never equal a 1-stud skin on the side.

## Where the side stud sits

Its centre above the underside of the brick, or above the lower edge of the bracket's leaf, in plates:

| Part | Height |
|---|---|
| 87087, 11211, 30414, headlight 4070 | 1.75 |
| 22885, 32952 | 1.25 and 3.75 |
| 99206; brackets 99780, 99781 | 1.25 |
| brackets 44728, 99207 | 1.25 and 3.75 |

22885 is 5 plates high, so rings of it repeat every 2 studs: a ready core for anything with a skin all round.

## Lean on two studs, no hinge

Put a part on two studs that lie *k* along and 1 across. Let the part's own two holes lie *k* along and 1 across to the *other* side. It leans by an exact angle and cannot turn.

| k | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
|---|---|---|---|---|---|---|---|---|
| degrees | 53.13 | 36.87 | 28.07 | 22.62 | 18.92 | 16.26 | 14.25 | 12.68 |

Under the part go two round 1x1 plates as spacers, so that its corners clear the studs around it. In use: `recipes/hair-lock.md`. On a head turned sideways by 36.87, the lean with k = 3 hangs plumb again.

## Turn a head or a wall on the grid

| Angle | Shares, on an 8 x 8 field | Nearest second shared stud | Along a wall, studs meet again every |
|---|---|---|---|
| 36.87 | 13 studs | 2.24 studs away | 5 |
| 22.62 | 5 | 3.61 | 13 |
| 28.07 | 4 | 4.12 | 17 |
| 16.26 | 4 | 5.00 | 25 |
| 12.68 | 2 | 6.40 | 41 |

Turn about a stud. The studs between the shared ones collide: leave them out, or cover them with tiles.

**45, 22.5, 30 and 15 degrees do not exist on the grid.** Near fits: for 45, a part 8.5 studs long over 6 and 6 misses by 0.015 stud. For 22.5, use 22.62: over 10 studs the two are 0.02 stud apart. A free angle wants a hinge.

## A free angle

Hinge, click hinge (steps of 22.5), bar in a clip, ball. One of them alone swings, and so do two on the same line. **Always add a second hold off the axis.**

## Slanting up a wall, and stays

Exact lengths between two studs or pins:

| Studs across | Plates up | Length in studs | Angle from the level |
|---|---|---|---|
| 1.5 | 5 | 2.5 | 53.13 |
| 3 | 10 | 5 | 53.13 |
| 2.5 | 15 | 6.5 | 67.38 |
| 7.5 | 10 | 8.5 | 28.07 |
| 8 | 15 | 10 | 36.87 |
| 6 | 20 | 10 | 53.13 |
| 16 | 30 | 20 | 36.87 |

## Slopes, wedges, rings

- Wedge plates: 1 in 2 = 26.57 degrees, 1 in 3 = 18.43, 1 in 4 = 14.04, 1 in 6 = 9.46.
- Across the flats: an octagon with side 5 measures 12.07 studs, with side 12, 28.97. A hexagon with side 7: 12.12.
- A 1x1 turned on its stud needs 0.71 stud all round.

## Curved slopes: what is under the thick end

Seen from below, the thick end is a step. Without plates under it, it holds nothing.

| Part | Plates needed, from the thin end to the thick end |
|---|---|
| 11477 (2x1), 15068 (2x2) | 0, 1 |
| 50950 (3x1), 24309 (3x2) | 0, 0, 1 |
| 61678 (4x1), 93606 (4x2) | 0, 0, 1, 2 |
| 80177, 80178 (3x2, one corner cut) | 0, 1, 2 on the full side; the thick row needs 2 on both |

Ask for any other part before you use it forty times: `~/.build-with-bricks/python kit/tools/part.py NUMBER --full`.
