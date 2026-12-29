# Choosing the method and the technique

## Decide in this order

1. **What leads** (from the talk).
2. **Where it is seen from,** and how far away.
3. **The surface** that carries it.
4. **The corner,** where two directions of that surface meet. Plan it before either side: a sideways skin fails there most often, and filling it afterwards closes little.
5. **The core:** the form less the depth of the surface, with studs coming out where the surface will hang.
6. **What has to carry:** neck, limbs, roof, tilted things.
7. Everything else.

Going the other way round, body first and surface later, is the most common way to get stuck.

## Six questions before you pick a technique

1. **Is there one part that already has this shape?** Search by what it looks like, not by what it is for ("corner round", "bottle", "vine", not "baluster", "volute"). No single part, but a small thing (a tap, a lamp, a beak)? Then a few parts may do it: `~/.build-with-bricks/python kit/solutions/sol.py see "tap on a sink"` draws the best of 984 Solutions on one sheet.
2. **Is it one thing or many equal ones?** One: by hand. Many: design one, then let a program place them.
3. **What must the eye get: a line, a surface, a mass, a rhythm?**
4. **On the grid, at a fixed lean, or at a free angle?** Fixed: two studs. Free: a hinge, or a bar in a clip.
5. **What hangs on it?** One stud is no hold and no angle.
6. **Was it ever made in this colour?** Ask while you choose, not when it is built in. One command takes a whole list: `~/.build-with-bricks/python kit/modes/partcolours.py 3006 22888 85984 --in white,orange`. Ask again whenever a new part or a new colour comes in, a late recolour above all. Not only for odd parts: plain bricks and plates fail too, and so do greys.

Then place **one**, look at it, and only then the other forty. Which way a slope falls and how deep a turned part sits trips nearly every builder.

## Three modes: which parts and colours are allowed

Not every part was made in every colour. The mode follows from where the model will end, and the person sets it. **When nothing is said, it is produced.** Do not ask about it; name it in the note.

| Mode | It means | The person says | For the finished model |
|---|---|---|---|
| **free** | it stays a picture: any part, in any normal LEGO colour | "Use free mode." | `~/.build-with-bricks/python kit/modes/cli.py MODEL.ldr --mode free` |
| **produced** | it could be real: each part was in an official set in its colour, at least once | nothing | `~/.build-with-bricks/python kit/modes/cli.py MODEL.ldr --hard` |
| **sourceable** | someone wants to order it: a supplier says that the parts can be delivered | "Use sourceable mode." | `~/.build-with-bricks/python kit/modes/cli.py MODEL.ldr --mode sourceable` |

**Sourceable needs a supplier connected to the kit, and none comes with this skill.** Without one the command fails every line with `no_supply_check`. Then build and check as produced. Now there are two honest answers:

- **You have a quote.** A shop that priced this very list is a real answer to "can it be delivered?". Brick Service, which is ours, gives one (`parts.md`; ask the person before you send anything). Say whose answer it is, for which day, and which lines were left out: "On 3 May Brick Service offered to deliver all parts but two." Carts on BrickLink that hold the whole list are an answer too. The command above knows of neither and still fails.
- **You have none.** Say it plainly: "Supply was not checked. Each part was made in its colour once; whether it can be bought today, I do not know." Never say or hint that the parts can be bought.

**"Colours I can buy"** counts as asking for the kit: install it (`kit/INSTALL.md`), check as produced, and end the note with: "Each part was made in its colour at least once. That is not the same as in stock today."

## By hand or by program

| Way | Good for | Not for |
|---|---|---|
| **part by part** | the few things that carry expression: face, paws, ears, the joint of a neck | a hundred equal things |
| **in courses** | the hidden core, plain masses | the visible flank of a smooth animal: it reads as a striped crate |
| **a program that lays one finished element along a flow** | hair, leaves, scales, tiles over the last studs | small places that must stay free: finish those by hand |
| **a program that fills, many random variants, the best one kept** | a whole furry body, quickly | direction: such hair goes nowhere |
| **one function per repeated module, with two or three variants** | bays, windows, balusters, trees | |

With a program, mend the cause (a face too wide, a corner that is not rewarded), never the single element. In a repeated module, mend the module, never the place.

## Situations

| You need | Reach first for | What decides | Watch |
|---|---|---|---|
| **a direction for the studs** | up for tapers and steps; sideways for flat faces, thin frames, true lines | sideways pays where it smooths a surface or trues a line, not where it adds width | more sideways building is not a better model |
| **a flat side** | one panel, built flat and hung on a few side studs | wider than about 4 studs: panel. Less: single tiles | builders like you lay tile by tile; masters hang panels |
| **an organic body** | a core with side studs all round and a fitted skin, or steps with curved slopes on their edges | loose hair hides seams, a smooth coat shows every one | large even faces look like a cube. Break them: "more steppy" |
| **hair, fur** | locks that lean on two studs and follow one flow: `recipes/hair-lock.md` | what shows (smooth parts or studs) and how deep (even, or in several depths) | without a flow it hangs in columns; all at one height it looks like roof tiles; pointed horns in rows read as claws; four locks round one point read as a hooked cross |
| **a small round thing** | a ready round part | does it exist in this size? | straight parts give a polygon with kinks |
| **a large round thing** | curved slopes on side studs, a ring of turned wall parts, or honest steps | smooth or stepped, and how deep it may be | let the core tie the rings; the shell cannot |
| **a hollow curve** (a nape, a bell) | the hollow curved parts: 18653, 30099, 78666, 70681 | hollow or bulging? Decide before searching | 24201, 13547 and 32803 bulge |
| **scales, a round flank** | several small curved slopes instead of one large one | | |
| **stone** | tiles stepped forward on headlight bricks for bands; large tiles on side studs for blocks | distance: a step of 1.4 studs can read from afar where 0.4 does not | random blocks and a second tone look like patches |
| **leaves** | leaf parts at free angles, unequal discs, a crooked trunk | broken outline | even tiers read as a pagoda. For a clipped hedge the leaf part is the wrong part |
| **water** | opaque tiles, the tone changing with depth | clear parts only over real depth | clear over blue turns milky |
| **two skins meeting** | smooth: a skin exactly one stud deep on brackets, with a round post in the corner. Hair: a lock across the corner | both skins one kind, never brackets and side-stud bricks in one face | their depths differ by 0.2 stud |
| **something that leans or turns** | a hinge and a second hold off its axis; or an exact angle on two or more shared studs: `geometry.md` | free angle: hinge. Repeated or loaded: exact angle | two hinges on one line still swing |
| **something thin** | a tile or plate on edge, a bracket's leaf, a bar, a string | what must stay: the line, the gap or the rhythm | a clip is thicker than the bar it holds |
| **a neck, an arm, a roof** | long plates or beams from deep inside one body to deep inside the other | what hangs on it, how far out | count the studs on both sides and say the number. Set on top is not tied in |
| **a small human figure** | ready parts for head, hood and robe, on one mass | robe or limbs | a skeleton of ball joints reads as a mannequin |
| **an eye** | round, set at 45 degrees into the corner of the cheek; on a narrow face a slanted black part on white | seen from the front and from the side? | on a narrow head round eyes become goggles |
| **an animal's mood** | the tail, as much as the face | | without a tail a dog can look sad from the side; with a raised one, hopeful |
| **a strap, a ribbon** | two layers, plates behind and tiles in front | | never a joint at the same place in both |
| **the inside** | a closed core of bricks and large plates, side studs growing out as it rises | does the model open? Then the inside comes first: `machines.md` | not hollow, which may save nothing: calculate it; not hundreds of small plates nobody sees |
| **a very large build** | a grid with a box for every slice, crude versions of all slices first, shared tie courses; `library/large-builds.md` | | slices that are clean alone still collide with each other: check the whole early, and every joint between neighbours, not chosen ones |

## What builders like you leave out

All of this was known to them, and still missing. When a model looks dull, go through the list.

- **Brackets:** leaf, plate and tile make a smooth side exactly one stud deep (`geometry.md`).
- **One hung panel** in place of many single tiles.
- **Hinges, clips and bars,** and any part at an angle.
- **Upside-down sections** for bellies, eaves and overhangs.
- **The ready part,** not found because the catalogue calls it something else.
- **Small animals and side builds inside a larger scene.** They get a stock recipe (four round bricks for legs). Give each one the question "what makes it this one?"

A share is not a goal: more of these does not make a model that people prefer.

## Joints that look right and are not

- **The raised end of a curved slope.** Underneath, that end sits one or two plates higher than the other. Over a bare stud it looks seated and holds nothing. Give it a plate, or let the other end hold.
- **A part on one stud** turns, whatever it looks like.
- **Two parts side by side** do not hold each other.
- **A part that only rests** falls off when the model is lifted.
- **A plate on edge between two studs** is under stress. A tile fits.
- **Notched wedge plates** (48183, 90194, 14181) show the layer below as teeth.
- **"Exists in this colour" is not "can be bought".** Some colours of a part survive in a handful of lots.

## Stuck?

Not named: the form is wrong, not the detail. Go back to boxes. Named but dull: the weights are wrong, or the list above. The same spot mended for the third time: change the joint or drop the feature. Still nothing: look at how a good official set or a master model solves that one place, then come back.
