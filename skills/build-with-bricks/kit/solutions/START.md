# Solutions: what a small thing can be made of

984 small things, each a few parts that already do the job: a gull with a fish, a tap on a sink, a turbofan, a leaning mushroom. Each was cut out of a real model: official sets, our own models, models that builders gave free, and the collection brick.camp.

**Look here** whenever the model needs a small thing that must read at once: a face, a paw, a flower, a lamp, a handle, a pipe, a railing, a chair, food, a tool, a sign, a flame. Once for each such thing, before you design it yourself. Nobody reads the whole list.

**Techniques or Solutions?** A technique (`../techniques/START.md`) says how to turn, shift or close something. A solution says what a small thing can be made of.

## The road: see, look, place

**1. See.** One command draws the best six on one sheet, all at one scale, each from the side that shows it best, with number, size and what it needs to hold on to:

    ~/.build-with-bricks/python kit/solutions/sol.py see "tap on a sink"
    ~/.build-with-bricks/python kit/solutions/sol.py see 642 379 320        the same for cards you name; -n 9 more; -o FILE.png where to

**2. Look at the sheet.** The last lines give its path. A hit is judged by its picture, never by its words. Does it read as the thing? Is it the right size for your place? The size is wide x deep x high in studs. Does your model have what it needs, a stud below, a stud on a side face, a bar? "Not known": the source does not say. "Off the grid": it stands turned, and so do its studs. Then read the one you like: `python3 kit/solutions/sol.py show 642` has the steps, the parts, the doubt.

**3. Place.** In your build script, `r` is your Slice or Robot:

    sys.path.insert(0, "/path/to/build-with-bricks/kit/solutions"); import sol
    sol.place(r, 642, at=(4, 2, 3), facing="front")                        # front, right, back, left: where its best side looks
    sol.place(r, 358, at=(9, 2, 3), col={"lime": "red"}, skip=[5])         # other colours, parts left out; the numbers stand in show

`at` is the corner of one part of the card, as in `put`: smallest x and y, and its underside; `show` says which part, and what the whole takes up from there. When a part would hit one of yours, nothing is placed and the answer says what hits what. 765 cards sit square to the grid; the others are placed as they are, and the answer says so.

**When nothing fits** the answer begins with NO GOOD MATCH; what follows is only near. ONE PART names a single LDraw part that is the thing already: often the better answer. Where the kit knows no joint for that part, the line says so. `[only our own idea: ...]` is a card that is something else and might become it.

Say the thing first, then where it is: "eyes for an owl", not "owl with eyes". Nothing good? Say what it looks like: "small dish on a stalk".

## Without the kit

These run in any Python from 3.9 on:

    python3 kit/solutions/sol.py find "tap on a sink"       the best few in words, with their size
    python3 kit/solutions/sol.py find 4599                  what uses this part
    python3 kit/solutions/sol.py find lamp --use U05        inside one kind of use, or --trick T04, or --part 4599; kinds lists them; see takes them too
    python3 kit/solutions/sol.py show 642                   the trick, the steps, the size, the parts, the doubt, the source
    python3 kit/solutions/sol.py ldr 642 basin.ldr          its parts as a model file; --zero 1 puts the first part's own zero at 0, 0, 0

## What a card says, and what it does not

- **state** is what a program saw on the drawn shapes: joints and overlaps. Strength, friction and tight fits were not tried. For this collection nobody built a card in real bricks.
- **check**: the kit's own `checks.py` asks for more. On 41 of the cards that say "Checked by program" it sees a part without a joint, or two that overlap; those cards say which. "The source sees" goes on with the joint as it was measured on the drawing when the card was made. Run it once the parts stand in your model.
- **doubt** is what we know against it. Read it before you use the card.
- **confirmed** (22 cards) is the judgment of David Kokai, builder at WE LOVE WHAT YOU BUILD, no test build and no proof.
- **needs** is what the card was joined to in the model it was cut from, in one phrase: a program chose it, the lowest support first.
- **joined to the rest of its model** names the studs, holes and bars where the card met the model it was cut from. Give it the same in yours.
- **could also be** are our own ideas. Nobody has built them.
- **Colours** are those of the source. For yours ask `../modes/partcolours.py`.
- A few part numbers differ between the list and the text on purpose: the list names the part you can buy where the drawing uses a bent or stretched one.
- Expect errors: of 72 cards drawn at random, fresh readers found 8 with a small error and 2 wrong. Those are mended; others will be left.

## Pass the credit on

Every card and every text ends with source, author, licence, link and what was changed. If you hand on a model with these parts in it, name the source of each: `python3 kit/solutions/sol.py ldr 642` ends with the lines for that. `SOURCES.md` lists them all. Where the author is "Our own model" or "Our own drawing", name Skridtvis, David Kokai, as `NOTICE.md` says.
