# Lines and hung loads: ropes, stays, chains

For the look of a line: do not hang weight on it. Limp chains: `r.hang`, below.

**A ready line never changes its length: place the two lugs to fit the line.** dx studs across, dh plates up:
`sqrt(dx^2 + (0.4 * dh)^2)` = the length between its end studs. An end holds up to 0.01 stud off:
placed by one end, a miss of 0.02 loses the other, and `ok` stays True. A miss under 0.02: place the line by its middle
(`point=(0, 0, 0)`, halfway between the lugs), and both hold. `lugs(length)` lists what fits; K-END names a line held at one end only.

| Line | Between end studs | Fits (across, up) |
|---|---|---|
| chain 92338-f1 (6L) | 5 | 3, 10 |
| string 76384 (11L; black, dark tan, white) | 10 | 8, 15; 6, 20 |
| string 75924 (21L; black) | 20 | 16, 30; 12, 40 |

| Need | Way |
|---|---|
| Stay | string 75924 on the side studs of two 87087, both ends fixed; shorter: 76384 |
| Hung load | chain 92338-f1 from the boom tip to a crate, or to hook 15534 (reads as an anchor); a drop of 10 studs: string 76384 |
| Slack | a chain of links, `r.hang` below; ready made: 92338-f2, drawn sagging, between posts 5 apart and level (at a shared post the second end lies on the first, 1 plate up); or three 92338-f1 end to end, which sag with two corners |

Dead ends: a bar as a stay (a strut), cable 27965 (a rod), whips 2488, 61975, 88704 as rope (whip or hose), web 36083e as a net,
a fish on a bar (on a stick). A string is straight in the kit: never draw it slack.

## A limp chain or cable between two fixed ends: `r.hang`

A chain drawn by eye looks wrong.

    o = r.hang(a, b, "black", links=18)   # or sag=15: plates under the straight line between a and b
    # a, b = (x, y, h): the middle of the clips that hold the two end links

**Set the two clips, any direction:** (dx, dy), of length 1, points from the first clip stud to the second, the studs the clips sit on (not the posts' middles). At the second write (-dx, -dy) throughout: the clips face each other. On the stud with its middle at (cx, cy), its foot at h:

    r.pose("61252", "black", "up", (dx, dy, 0), (cx, cy, h), point=(0, 0, 0))   # its clip, so a or b: (cx + dx, cy + dy, h + 0.75)

Each clip reaches in by 1, so the clip studs stand 2 studs farther apart than a and b. 2 degrees off loses the ends.
**Post tops:** a 1x1 under the clip; a wider part hits the clip. One plate lower the post may be wide: take its corner stud that faces the other post. On the side to which the chain
hangs out (Ends, below) nothing may stand beyond that stud's own cell. Room between links and post: 0.25 stud (1x1 post, aslant) to 0.6. A K-WEAK row (P1 if the chain is most of the model) is expected, each clip holds by one stud: waive it.

The ends may lie level or not, any way on the plan, steep. It prints the sag, the lowest joint and the
sharpest bend; with `sag=` also the number of links and the sag of two more and two fewer. A chain too short is refused, with the least number.
`place=False` only returns the poses. Then `r.report()`.

- **The rule** (`kit/hanging.py`): equal links; the tangent of the slope grows by the same amount from link to link.
- **Links,** from joint to joint: 14696, 3711, 3249 and the treads 3873, 15379 0.8 stud (they join each other); 273 1.0;
  the wide treads 57518, 88323, 69910 1.5. `part=` for another link, `ends=None` when the end link is of the same kind.
- **Ends:** 3249 has a bar at one side: a clip takes it, its line level and across the chain. So the chain hangs 1.28 stud beside the two
  clips, to the right seen from a to b; `flip=True`: to the left.
- **Too close, too sharp:** two links turn about 100 degrees on each other, treads far less to the shoe side (3873: 22; `flip=True` turns the shoes out). Over that `r.hang` says what hits,
  tries one link fewer and one more, and names those that fit. Often none does where the ends are close and differ much in height (1 stud apart on the plan, 33 plates in height: 19 to 29 links all hit): move them apart (at 2 studs 19 to 28 fit).
- **Whole chains are rigid here:** 92338-f1 (straight), 92338-f2 (sagging), 30104, 60169.
- A chain holds nothing up, yet the checks count its joints as firm ones (K-WEAK, pieces) and no row says that it moves.
- **In the hand** friction can hold a real chain off its curve, above all a short or
  nearly taut one. If the end links turn freely in their clips, the true curve lies
  0.02 stud from the drawn one, up to 0.1 where an end hangs steeply.

## A chain round a wheel

A closed chain of links 14696, pitch 0.8, posed from joint to joint, round each
wheel on a circle of its radius + 0.25 + a clearance (0.06; 0.03 collides). The number of links is whole: solve the clearance for the distance
of the centres. Link 3249 has a side bar: a clip on it ties the loop, else loose, to the model. Reads as a chain, not a belt or rope. Straight bars behind the rim, run on to the point of tangency: a belt from the side only, cut ends from three-quarter.
Not shown by the kit: rubber belts shaped round wheels.

A whole example (15 parts):

    from slicekit import Slice, lugs
    print(lugs(10))  # string 76384: (6.0, 20, 53.1) and others: dx, dh, degrees
    r = Slice("lines"); V = (0, -1, 0)  # V: to the viewer, as the lugs' side studs
    r.put("3034", "tan", 0, 0, 0)
    for h in range(1, 19, 3): r.put("3005", "tan", 7, 0, h)
    r.put("3022", "tan", 6, 0, 19); r.put("3024", "tan", 7, 0, 20)
    r.put("87087", "tan", 1, 0, 1)  # foot lug; side stud at x + 0.5, y, h + 1.75
    r.put("87087", "tan", 7, 0, 21)  # mast lug: 6 across, 20 up
    r.pose("76384", "black", V, (0.4 * 20, 0, -6), (1.5, 0, 2.75), point=2)  # front: (0.4 * dh, 0, -dx)
    # lugs facing away: V = (0, 1, 0), front (-0.4 * dh, 0, dx), point=2
    r.put("30414", "tan", 7, 0, 24)  # boom
    r.pose("92338-f1", "black", V, (0, 0, 1), (10.5, 0, 25.75), point=4)  # down 5 studs = 12.5 plates; the same for any lug
    r.put("86876", "red", 9.5, 0, 11.5)  # the load
    r.report(); r.rules(only={"K-END"})
