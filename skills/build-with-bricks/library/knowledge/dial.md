# A round dial: marks at equal distances on a ring

Picture: `gallery/dial.png`.
x, y = studs from the middle of a round plate of even width (the middle is a corner of the grid). Error = the largest miss from equal steps after the best turn of the ring; "stud" = half the spread of the distances from the middle.

| Disc | 12 marks | 10 marks | 8 marks |
|---|---|---|---|
| 4 | four 57585 on one cross axle, each a quarter turn on: 0 deg, fixed, 17 plates deep | fan 46667: 0 deg, fixed, blades not dots | clips 5264 on 75937: 0 deg, can slide 5.7; or jumpers, fixed, 5 across |
| 6 | jumpers: 1.0 deg, 0.03 stud | sprocket 57519: 0 deg, fixed, notches not dots | jumpers: 0 deg, 0.06 |
| 8 | jumpers: 1.0 deg, 0.04 | jumpers: 0.9 deg, 0.09 | jumpers: 0 deg, 0.02 |

**First choice: half-stud jumpers.** Flat, 3 plates deep, common parts, every mark fixed. The places, mirrored to all sides:
- **A clock: 12 on 8:** (3, 0), (0, 3) on 18674, (2.5, 1.5), (1.5, 2.5) on studs.
- 12 on 6: (2, .5), (.5, 2) on 15573, (1.5, 1.5) on studs. NO mark at the top (ring turned 15 degrees), the dots touch, jumper corners 0.16 out of the rim.
- 8 on 6: (2, 0), (0, 2) on 18674, (1.5, 1.5) on studs. 8 on 8: (3.5, 0), (0, 3.5) on 15573, (2.5, 2.5) on studs.
- 10 on 8, NOT mirrored, only turned by a half turn: (3.5, .5) (2.5, 2.5) (.5, 3.5) on studs, (-1.5, 3) (-3, 1.5) on 15573. No mark at the top (first mark at 8 degrees, best turn of the ring 9); four jumper corners 0.47 out of the rim.

**How.** Flat round (0, 0) in its own Slice `f`: disc (11213 for 6, 74611 for 8) at h 0; jumpers at h 1, 15573 rot 0 for a mark at a whole x, rot 1 at a whole y; a 6141 at h 1 under each mark on a stud; tiles at h 1 on the other studs (the middle 2x2 free if a pointer comes); marks 98138 at h 2.
**Stand it up:** 22885 at (-1, 0, H), studs to the front, then `r.include(f, dh=H + 2.5, hinge=((0, 0, 0), (1, 0, 0), 90))`. H at least 7 (disc of 6) or 10 (of 8) over a 1 plate base. Alone on its column the 22885 gives K-WEAK P1: a second column behind it, tied over the top (3022).

**A cross axle turns by quarters:** a hub of 3 arms (57585) four times, or of 6 (69984) twice, gives 12 at exactly 30 degrees, fixed. A 3941 behind the disc grips the axle; it may end flush with the top of a 4032, and still holds.

**Large dials: the plain grid may be good enough to the eye.** Try it from these sizes, and look: 8 marks 7 wide with the centre on a stud, else 10; 12 marks 11 wide, centre on a stud, even widths up to 16 never; 10 marks 15 wide.

**Dead ends:** 10 fixed dots on 6; 10 or 12 dots on 4 (no room); five 1x5 plates on one stud, two snowflakes 42409: exact on the screen, but they turn.
