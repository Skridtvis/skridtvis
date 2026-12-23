# Basin with an eight-sided rim, 14 studs wide

For a basin, well or planter. 74 parts; in tan with medium azure water all of them were made in their colour. Script: `kit/examples/basin.py [12|14|16]`; picture: `gallery/basin.png`.
The script lays the water tiles in another pattern than the table; both give 74 parts.
x, y in studs, h in plates, front is -y. C(part, start, h) = four corners, rot 3 front left, 0 front right, 1 back right, 2 back left;
the far ones start at 14 - start - the part's size.
"Sides" are always given as front, back (rot 0), left, right (rot 1).

| h | calls | does |
|---|---|---|
| 0 | C(48092, 3, 0) | foot, 8 across, round corners |
| 3 | 74611 at (3,3) | 8x8 round plate, ties the foot |
| 4 | C(6003, 1, 4) | lower deck, 12 across |
| 5 | C(48092, 1, 5); 3010 at (5,1) (5,12) (1,5) (12,5); 3003 at (6,6) | wall, prop in the middle |
| 8 | C(6003, 1, 8) | upper deck |
| 9 | C(80015, 1, 9); 3023b at (6,1) (6,12) (1,6) (12,6) | ring round the water |
| 9 | 25269: (4,2) (2,4) rot 3; (9,2) (11,4) rot 0; (9,11) (11,9) rot 1; (4,11) (2,9) rot 2. 2431: (5,2) (5,11) rot 0; (2,5) (11,5) rot 1. 87079 at x 3, 7 by y 3, 5, 7, 9 | water, medium azure |
| 10 | 3795 at (4,0) (4,12) (0,4) (12,4); C(2450, 1, 10) | rim, 14 across |
| 11 | 69729 as 3795; 3068b at (2,2) (10,2) (2,10) (10,10) | rim top |
| 11 | 35787: (2,0) (0,2) rot 2; (10,0) (12,2) rot 3; (10,12) (12,10) rot 0; (2,12) (0,10) rot 1 | cut corners |

**Water colour.** 87079 was not made in trans-light blue: `--hard` fails there.

**Why two decks.** The lower carries the wall 2 studs out over the foot. The upper ties wall to ring and lifts the water to 2 plates below the rim.
Deck seams lie above each other: 74611, 3003, wall and ring bridge them. Lay the water before the rim.

**What goes wrong.** 1x8 plates with 3022 corners as ring: ragged, take 80015. Square water tiles hit 80015: its inside is round, radius 3.
Lip corners 79491 or 27925 on round plate 11213 hold to nothing (no studs at its corners): use four 30357, tied by 60474.

**Sizes.** Corners stay, straights change.
- 14: the table. 12: 72 parts; decks 30565 + 3832 + 3020. 16: 92 parts; decks 6003 + 3034 + 3795, foot still 8.
- The script makes these three. Another size, or a higher wall (tower, well): work it out and check it.

**What it is not.** Only the rim is eight-sided; wall and foot are rounded squares. The opening is a stepped cross, not an octagon.
Under the cut sides open stud notches show. Each 35787 and 25269 holds by one stud.
