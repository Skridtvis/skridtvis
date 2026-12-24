# Checking, strangers, and the hands

Three questions, three different tools. None answers for another.

| Question | Who answers |
|---|---|
| Does it hold together? | the check |
| Does it read? | someone who did not build it |
| Is it what was agreed? | the direction's own test, and the person |

## The check

    ~/.build-with-bricks/python kit/tools/checks.py MODEL.ldr                                  any LDraw file, ours or not
    ~/.build-with-bricks/python kit/tools/checks.py MODEL.ldr --brought                        a model the person brings, never one you built
    ~/.build-with-bricks/python kit/modes/cli.py MODEL.ldr --hard                              were these parts ever made in these colours?
    ~/.build-with-bricks/python kit/modes/partcolours.py 85984 --in white,tan                  the same, for one part
    ~/.build-with-bricks/python kit/tools/part.py NUMBER --full                                where a part really grips
    ~/.build-with-bricks/python kit/tools/doctor.py --quick                                    what is missing on this machine
    ~/.build-with-bricks/python kit/tools/opens.py MODEL.ldr --open WITHOUT-LID.ldr --lift up  does a lid come off without touching?
    ~/.build-with-bricks/python kit/tools/opens.py MODEL.ldr --parts 272-382 --turn 360        the same for a wing, a door, a wheel
    ~/.build-with-bricks/python kit/tools/seams.py MODEL.ldr --box x0,x1,y0,y1,h0,h1           one long beam: how many parts pass over each line

**Before the first use:** `kit/INSTALL.md` says what the machine needs. Two things are easy to miss: the colour data is fetched once with `~/.build-with-bricks/python kit/modes/produced.py build` (needs the internet), and `KIT_CACHE` should name a folder outside this one, or pictures and caches are written into the skill.

**Read the last line and the exit code.** The last line says PASS or FAIL. Exit code 1: something is to put right, or the file holds no parts. 2: the file could not be opened, and nothing was checked.

**Take `--hard` for the colours** (produced mode, the usual one; free and sourceable: `choose.md`, three modes). Without it a colour that was never made is only mentioned, and the last line still says PASS.

**A builder who says "all attached, no overlaps" is often wrong.** Checks of one's own easily take a part for a box. So run one that is not yours.

| Finding | Worth your time |
|---|---|
| overlaps, loose parts, lines that were not read (K-COLLIDE, K-FLOAT, K-READ) | after every stage, and on the final file. Mend, or say why it is sound. A line that was not read is missing from every other finding too; the colour check fails until it is read |
| a large part of the model on one or two joints (K-WEAK) | whenever you hang a head, a tail, a tilted group. A turntable is one joint, whatever its size |
| a lid, door or wing on its way (`opens.py`) | whenever something opens or turns, along the way a hand would take. Closed and open can both be clean while the way between is not |
| a line where all layers of a long beam end (`seams.py`) | only for a beam, bridge or mast, named alone. On a whole model it misses the fault. A seam is a place to look at, not always a fault; a line where nothing holds always is one. The check above says nothing about seams |
| parts that can turn, holes, slits (K-TURN, K-SEE, K-GAP) | once near the end, as a list of places to look at. Most are harmless |
| colours (`cli.py`) | on the first patch in real parts, after a recolour, and as the last check before you hand in. Before that, while choosing: `choose.md`, question 6 |

**What it cannot see:** whether it looks like the thing; a curve turned the wrong way; seams where two skins meet; how strong a joint is; whether the model tips over; whether a part can still be bought. For balance, compare the centre of weight with the outline of the feet. For strength, count the studs on both sides of a neck and say the number.

**A refusal is a place to look, not a verdict.** A sound model can be refused as well: it only stands on its ground plate, a clip was posed by eye, or the check does not know the joint. Many such joints are in its list, and an overlap let pass there is named by K-KNOWN; the list is not complete. Look, and say which it is.

**A model the person brings:** take `--brought`, or `"brought": true` in `check_model`. Small overlaps (K-LOOK), weak joints and loose parts are then places to look at, and the model passes. Three kinds of overlap still fail: deeper than 1 mm, more than a fifth of the smaller part, and the same part twice in one place. Where it asks "Nothing holds this. Is it meant to lie loose?", ask the person: a load in a truck is. If parts were not read, it names them, and the model does not pass. Tell the person which places you would look at. Never use it for a model you built.

**Your own checks:** plant a fault first. A check that has never found one proves nothing. Count the lines of the file against the parts that were read.

## Looking

- **All sides on one sheet:** eight views round, one from above. Large, at least 1,000 pixels for the whole model. The exact side and the back fail most often.
- Dark models hide their shape. Make a second set with the body in a light colour.
- Look at least every third change. Name the worst thing before you touch anything.
- **Give the direction's test a number where you can, from the first draft on.** On a shaggy dog, count the studs still in sight, and where they sit: half of them may be on the paws. What never gets a number, such as straight seams, easily stays.

    ~/.build-with-bricks/python kit/render/render.py MODEL.ldr out.png --pps 40 --az 30 --el 15

The picture tool needs the LDraw parts library; `LDRAW_DIR` says where it is.

## A stranger's eyes

A stranger is a person, or a fresh agent without your conversation. Never you. Give them one picture and these words:

**What is it?** (at the boxes, at the face, and at the end)

    Look only at this picture. 1. What is it? First impression, a few words. 2. What else could it be?
    3. What made you say so? What did you not understand?

**What does it feel?** (when the model should be alive)

    Look only at this picture. 1. What is it? 2. What is it feeling, in one or two words?
    3. What happened a second ago, and what does it want next?
    4. Which details told you so, strongest first?
    5. What confuses or weakens the reading, or looks wrong or unfinished?

**What is wrong?** (near the end; then one round of mending)

    What is it? The two best things? The mistakes you see, at most five, worst first?

- **A neutral file name in a neutral folder.** A folder called "bobtail" gives the answer away. Check that the picture exists.
- **A new reader for every picture;** two are worth more than one. Show the front *and* the side: a dog can be hopeful from the front and sad from the side.
- **Ask the same about the older version,** or you only prove that readers are kind.
- Question 5 is your work list. "Something else" at question 1 means: change the form, not the detail.
- **A stranger is not the client.** Agents can rank models almost in the opposite order to the person who ordered them. They are good at what something is and what is broken, not at what will be loved.
- Nobody to ask? Say "no stranger has seen it", and list the five weakest places yourself, from the pictures.

## Mending

Write the keep-list first: what the person and the strangers liked. Mend the cause. Before a big repair, change only the picture: move the group, let it float or overlap, and show two strangers. The builder's own explanation of a fault can be wrong, and five minutes of this can save a neck. When the form itself is wrong, build it again rather than patch it, with the keep-list and the size in hand. Then put old and new side by side, detail by detail, and take the better of each. A mended model can lose what had made it good.

## The hands (optional)

A service that places parts by their real joints and checks the whole model after every call. It nearly always agrees with the check above, and both read the same list of joints; a bar that stands a little off in its clip is where the two can differ. Use it when nothing can be installed, for a doubtful joint or an odd angle, or as a last independent look at the finished file. If your app shows the tools, use them there: `connect.md` has their names, the order and what to do when they do not answer. From the command line the way is an address in `HANDS_URL`, or a connection that whoever started you has set up (`hands.sock`). Neither: use the kit, and say so in one line.

    python3 kit/hands/hands.py build/NAME about                               connected? how is a step written?
    ~/.build-with-bricks/python kit/hands/ldr_ops.py MODEL.ldr STEPS.json p_  turns a finished file into steps
    python3 kit/hands/hands.py build/NAME build STEPS.json                    at most 200 steps a call
    python3 kit/hands/hands.py build/NAME text OUT.ldr                        save it: a draft lives 24 hours at most

- Run `hands.py` from your own build folder, with the full path to the script: it keeps its draft where you stand, and without `HANDS_URL` it looks for `hands.sock` there.
- A refused step was not placed, the others were. Mend that one and send only that one.
- Never send the same steps twice yourself. The command repairs broken answers.
- It does not do hoses, chains or turned groups. Build those with the kit and send them as steps; a hose cannot go through at all.
