# Build with bricks

A skill that helps an AI design, build and check LEGO models. You say what you want in your own words, or show a photograph. The AI asks what matters, chooses how to build it, places the parts and gives you a model file and pictures.

**This is a beta.** Errors and bugs are possible: in the programs, in the cards, and in what an AI makes of them. Any feedback is appreciated, large or small: [open an issue](https://github.com/Skridtvis/skridtvis/issues). A weak point in the security goes a private way: [`SECURITY.md`](SECURITY.md).

![A sitting red fox made of LEGO bricks](pictures/fox.png)

*Our own model, drawn by the kit: 2,862 parts. An AI designed and built it through the hands alone, without reading the skill's pages. Our check finds no overlap and nothing loose. It has not been built in real bricks, and one part would be hard to get: the brick 1 x 8, 331 times, was in no set in this orange that we know of. The file is [`pictures/fox.ldr`](pictures/fox.ldr).*

## What is in it

- **The skill,** in [`skills/build-with-bricks`](skills/build-with-bricks): pages an AI reads when it needs them. How to decide, what to ask you, which technique fits, how to look at its own model with fresh eyes. With them come 307 building techniques, 984 Solutions (small things made of a few parts: a tap, an owl's eyes, a turbofan) and notes on how official sets treat 136 kinds of subject.
- **The kit,** inside the skill: programs that place parts, check a model and draw it on your own computer.
- **The hands,** in [`server`](server): the same work as a service, so that an AI in a chat app can build too. We run one for everybody; you can also run your own.

## What it can do

- Design a model from a sentence, a description, photographs or drawings, or improve one you have.
- Find parts, and join them where they really connect.
- Find parts that share the same space, parts that nothing holds, and parts it does not know.
- With the kit: say whether a part was ever made in a colour.
- Draw the model from any side, and save it as an LDraw file (`.ldr`), which many LEGO programs open.
- Help you choose where to buy the parts.

## What it cannot do

- **It does not test strength or balance.** A model that passes the check can still be weak or tip over.
- **It does not know whether the model looks right.** You do.
- **We have not yet built one of its models in real bricks.** If you do, tell us what held and what broke.
- The check does not know every joint. A sound model can be refused; then it is a place to look at.
- It makes no building steps. The hands build no hoses and no chains, and no model of more than 3,000 parts at our address.
- An AI makes mistakes. Look at the pictures before you buy anything.

We made and tested it on a Mac. The hands also run on Linux. Windows was not tried.

## Install it: three ways

**1. In a chat app, with one file.** On the "Releases" page of this repository, under "Assets":

- Claude: `build-with-bricks-plugin-VERSION.zip`, at "Upload plugin". It brings the skill and the connection to the hands; switch the connection on under Connectors.
- ChatGPT, or Claude without "Upload plugin": `build-with-bricks-VERSION.zip`, the skill alone. Then add the address of the hands as a connector, without a sign-in.

The green button "Download ZIP" gives another file, which an app does not take.

**2. Let your AI do it.** In Claude Code or Codex, say: "Install the Skridtvis skill from https://github.com/Skridtvis/skridtvis, and connect to its building tools (MCP) at https://hands.skridtvis.com/mcp". It follows [`INSTALL.md`](INSTALL.md).

**3. By hand.** Copy the folder into the place where your app looks for skills; here for Claude Code, for Codex it is `~/.agents/skills`:

    git clone --depth 1 https://github.com/Skridtvis/skridtvis skridtvis-download
    mkdir -p ~/.claude/skills
    cp -R skridtvis-download/skills/build-with-bricks ~/.claude/skills/
    claude mcp add --transport http --scope user skridtvis https://hands.skridtvis.com/mcp

Then open a new chat and try: "Use the Skridtvis tools. Build one brick 2 x 4 and show me a picture of it."

The kit needs more: Python, a C compiler and the LDraw parts library. [`skills/build-with-bricks/kit/INSTALL.md`](skills/build-with-bricks/kit/INSTALL.md) has it in one command.

## The hands

Our address is free, without a key or an account. It takes 60 calls a minute and 800 a day from one internet address. If it does not answer, it is not open or is down; the pages and the kit work without it.

What your AI builds is sent there: search words, steps, or the text of a model. Never a photograph, never your talk with the AI. What is kept, and for how long, stands in [`skills/build-with-bricks/connect.md`](skills/build-with-bricks/connect.md), "What is sent, and what is kept".

**You can run them yourself,** on a Mac or on Linux, with limits of your own; then nothing leaves your computer. [`server/README.md`](server/README.md) says how.

## Bring something back

A way to build, a small idea, a nickname for a part, a correction, or a model you built by hand: send it as an issue, with one of our five forms. What failed helps us most. [`CONTRIBUTING.md`](CONTRIBUTING.md) says what happens then. For a weak point in the security: [`SECURITY.md`](SECURITY.md).

## Licences

- The programs: Apache License 2.0 ([`LICENSE`](LICENSE)).
- The texts, data, models and pictures: CC BY 4.0 ([`LICENSE-DATA`](LICENSE-DATA)).
- The Solutions: our words CC BY 4.0; the parts of each stay under the licence of the model they were cut from, CC BY 2.0, CC BY 4.0, MIT or public domain. [The list](skills/build-with-bricks/kit/solutions/SOURCES.md) names author, source and licence of all 984.
- 60 of the building techniques: CC BY-SA 4.0, because their sources are. [The list of sources](skills/build-with-bricks/kit/techniques/SOURCES.md) marks them.
- Some of it rests on the work of others and stays under their terms: [`NOTICE.md`](NOTICE.md). The people we learned from: [`CREDITS.md`](CREDITS.md).

To credit us, name Skridtvis, David Kokai, link https://github.com/Skridtvis/skridtvis, name the licence with its address, and say whether you changed anything.

## Who we are

Skridtvis is made by WE LOVE WHAT YOU BUILD, a small studio in Budapest. We make custom kits and sell parts; the shop Brick Service, which the skill names beside BrickLink, is ours.

LEGO is a trademark of the LEGO Group, which does not sponsor, authorize or endorse this project.
