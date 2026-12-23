# Small classic cornice with console brackets

**At a small scale** (a whole building 6 to 14 studs wide, the console cornice below does not fit): a cornice is a row of small teeth 1 plate high, close together: 1x1 round tiles or 1x1 plates on every stud of a ledge 1 plate out. A roof balustrade: posts 2 plates high (two 1x1 round plates), every second stud, under a tile rail; posts 1 plate high read as a solid band. Big merlons (1x1 bricks with gaps between them) read as a castle.

For the top of a town house of three to five floors, seen from the street. Script:
`kit/examples/cornice_small.py [FRONT] [SIDE] [WALL COLOUR] [CORNICE COLOUR] [--wall-height PLATES] [--open-top]`: both front corners, the wall 2 studs deep.
h in plates from the foot of the cornice, out in studs from the wall.

| h | Course | Out |
|---|---|---|
| 0-3 | moulding: tiles on bricks with side studs (86876, 30414) | 0.4 |
| 3-8 | brackets, plain wall between | 1.6 |
| 8-9 | soffit: inverted tiles | 2 |
| 9-10 | front row tiles, plates behind | 2 |
| 10-11 | groove: plates set back | 1 |
| 11-12 | slab underside: inverted tiles | 3 |
| 12-13 | plates 6 long, 3 out and 3 in | 3 |
| 13-14 | tiles, or open top | 3 |

- The moulding tile stands from 0.5 to 3: half a plate of brick in the cornice colour shows under it.
- Courses from 8 up reach 1 stud past the inside of the wall.
- Open top: plates with studs from 1 stud behind the wall's face inwards, tiles in front. A parapet or roof stands there. From the
  street the slab hides a low parapet.
- Inverted tiles: 3395 and 11203 in white; 11203 alone where no set had 3395 in the colour. The script asks `made("3395", colour)`
  of `slicekit`; without the produced index it takes 11203.

**Bracket,** 1 wide, 5 plates tall. In the wall a 32952, side studs to the street; on both studs a 1x2 plate, upright: that is the
hold. On its upper stud a 1x1 plate, then the half roll 49307, ridge level; on its lower stud the slope 54200, thick end up.
It carries nothing.

**Corner.** The first bracket on each face stands 1 stud from the corner, so a gap of 1 + 1 folds round it. The front moulding strip
sits half a stud off the grid and covers the ends of the side strips. Soffit and slab have a 2x2 inverted tile there.

**Widths.** Bracket 1, gap 2. Gap centres lie at multiples of 3 studs from the corner: centre windows of even width there. Fronts in
multiples of 6 come out even; other even fronts (20, 22) get tight gaps of 1 at the ends, which the eye sees. Odd: no. Front from 12.
Sides: even, from 6. The odd stud at each side's cut end takes 35459 under the slab, 3070b and 3623 in the groove.
**Small building** (12 wide on a 16 plate): 2 studs out is enough. Leave the slab off: end `cornice()` after the groove with `r.cover("tiles", C, band(-1, 4), h + 2)` (12 x 8: 195 parts, 16 wide). Only up to 8 deep: at 10 deep one tile lies on no stud and falls off (a 3069b; on a 16 wide front a 2431), at 12 and 14 deep two.

**Mistakes**
- Brackets wider than the gaps read as battlements, and the wall's colour behind the gaps as holes: take narrow brackets and
  the cornice colour.
- A tall plain slope can read as a blank band: hence the groove.
- An upright 1x2 plate is easily laid across: the check is silent, look.
- A stud under an inverted tile collides.

**What the script makes,** for example: 24 x 8 white on tan (341 parts), 30 x 12 light bluish gray on dark red with open top (487), 18 x 10
tan on dark red (335); 12, 20, 22 and 48 wide in white on tan. The check lists P3 K-GAP rows for the gaps and
the groove: they are meant. Picture: `gallery/cornice-small.png`, 24 x 8 from below.

**Mind:** roll and slope hold by one stud each. The back corners are yours to solve. Check each new colour.
