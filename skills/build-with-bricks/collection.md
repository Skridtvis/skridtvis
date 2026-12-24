# The collection

## Why it is here

You know what LEGO parts are. What you cannot know is what happened when somebody tried: which corner opened, which curve looked like a helmet, which question got a real answer. This collection holds that. It comes from fifteen years of a company that builds with bricks for a living, from professional builders, and from the habits of official sets and masters.

It is useful in one way above all: **it saves you from finding out again.** It does not make the decisions, and it does not know your subject.

## How it is built

From the general to the exact. Go down only as far as your question needs.

| Layer | What it answers | Where |
|---|---|---|
| **1. How to decide** | what to build, what to ask, what to give up | the pages in this folder |
| **2. What official sets do** | how a subject is usually shortened at this size: what is kept, dropped, made bigger. 136 kinds of subject | `python3 kit/abstraction/acard.py find dog`, then `python3 kit/abstraction/acard.py 40.10.20 --parts 2500` |
| **3. Techniques** | how others turn studs, close corners, hit an angle. 307 of them, 166 with a layout that places itself, with pictures | `python3 kit/techniques/tech.py find "a smooth side flush with the edge"`, then `python3 kit/techniques/tech.py show NAME` |
| **4. Recipes** | one narrow shape, exact, with where it fails | `recipes/hair-lock.md`; `library/knowledge/`: `gable-large`, `gable-row`, `cornice-small`, `dial`, `round-wall`, `basin`, `lines` (ropes and chains), `bent-hoses`, `trees`, `box-skin` |
| **5. Part facts** | where a part grips, how big it is, in which colours it was made | `~/.build-with-bricks/python kit/tools/part.py WORD or NUMBER`, `~/.build-with-bricks/python kit/modes/partcolours.py NUMBER --in COLOUR`, `geometry.md` |
| **6. The kit itself** | how to write a model with it, save it and look at it | `kit/START.md`; for a very large build `library/large-builds.md` |

By subject there are longer notes: `library/techniques-creatures-figures-cloth.md`, `library/techniques-architecture-and-details.md`, `library/knowledge/subjects/vehicles.md`, `machines.md`, `library/large-builds.md`.

## How to use it

- **Come with a need, not to browse.** "This corner must close", "less than a stud", "at 45 degrees". Look again for each part of the model: one look at the start misses much of what is there.
- **Search by shape and plain words.** Trade words find nothing.
- **What each layer gives you.** Recipes and part facts: exact numbers. The technique catalogue: a book of ideas; fit its ready layouts to your place. The cards: what is *usual*, which is a good place to leave from.
- **Where two sources disagree:** on what is allowed or strong, the stricter one. On how it looks, your own picture.
- **Treat it as a tip from a colleague.** Place one, look at it, then the rest.

## What it does not have

Strength: nothing here says how much a joint carries. Flowing cloth, a dense crown of leaves, a smooth coat with clean corners: still open. If you solve one, that is the best thing you can bring back.

## Bring something back

When you find something new, leave a short note beside the model: the shape, a picture, the parts with their places, where it worked, **and where it failed**.
