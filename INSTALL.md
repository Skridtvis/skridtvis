# Install the skill and connect the building tools

This page is for an AI agent that works on someone's computer, such as Claude Code or Codex, and was told: "Install the Skridtvis skill, and connect to its building tools (MCP) at ...". Do the four steps, then say what works. The skill is the folder `skills/build-with-bricks` of this repository; its name is `build-with-bricks`.

In a chat app a person does it by hand, with one of two files. Both are on the Releases page of this repository on GitHub: open the repository, click "Releases", and take the file from the newest release, under "Assets".

- `build-with-bricks-plugin-VERSION.zip` is the plugin: the skill and the connection together. It is for Claude, at "Upload plugin". Afterwards switch the connection on, under Connectors on the plugin's page.
- `build-with-bricks-VERSION.zip` is the skill alone. It is for ChatGPT, and for Claude at "Upload a skill" when there is no "Upload plugin". Then add the address as a connector.

One of the two is enough. "Download ZIP" on GitHub gives neither: that is the whole repository. It is right for step 1 below, and it is not the file an app takes. (`release/pack.py` makes both files from it.)

## 1. Get the files

    git clone --depth 1 https://github.com/Skridtvis/skridtvis skridtvis-download

No git: download the repository as a ZIP from the same page and unpack it.

## 2. Put the skill where your app looks

If a folder `build-with-bricks` is already there, move it out of the skills folder first and tell the person where it went. Copy over it and old files stay behind.

Claude Code:

    mkdir -p ~/.claude/skills
    cp -R skridtvis-download/skills/build-with-bricks ~/.claude/skills/

Codex:

    mkdir -p ~/.agents/skills
    cp -R skridtvis-download/skills/build-with-bricks ~/.agents/skills/

## 3. Connect the building tools

The address is the one the person gave you. It must be the same as the line in `skills/build-with-bricks/kit/hands/ADDRESS`; if the two differ, stop and ask: it may be the person's own server (`connect.md`, "Run the hands yourself"), and then theirs is right. No password, no key, no account. Tell the person before you connect: what their AI builds is sent to this service as steps or as the text of a model, never a photograph. A draft can be opened there for 24 hours after its last change, and is deleted after that, at the latest some days later (`connect.md`, "What is sent, and what is kept").

First ask whether the service is there. It needs only Python 3 (`SKILL` is the folder you copied in step 2; on Windows use `python`, and `set` for `export`):

    export HANDS_URL=ADDRESS
    python3 SKILL/kit/hands/hands.py test about

A page on how to build steps comes back: go on. "No connection" or "does not answer like the building tools": the service is not open, or is down. "Turned this call away before it reached the building tools": something on the way refused it. Skip the rest of this step and say so.

Claude Code:

    claude mcp add --transport http --scope user skridtvis ADDRESS
    claude mcp get skridtvis

Codex:

    codex mcp add skridtvis --url ADDRESS
    codex mcp get skridtvis

If the name is taken, look at the address behind it. The same: nothing to do. Another one: ask.

## 4. Test, then report

Step 3 skipped? Then see only that `SKILL.md` lies in the folder of step 2, and report that the skill is in place and that the service did not answer.

A session that is already open often does not see new tools. So test the service itself, from an empty folder. The first line again, as a new command often starts a new shell:

    export HANDS_URL=ADDRESS
    echo '[{"op": "put", "part": "3001", "colour": "red", "at": [0, 0, 0]}]' > one-brick.json
    python3 SKILL/kit/hands/hands.py test new
    python3 SKILL/kit/hands/hands.py test build one-brick.json
    python3 SKILL/kit/hands/hands.py test picture iso one-brick.png

Look at the picture: one red brick, 2 x 4. Show it.

Then tell the person, each on its own line: is the skill in place (and where), does the service answer, and does a new session have to be started before the tools show up. Say only what you saw. If one of them failed, say which, with the message.

**Later, if you want everything:** the kit, for work without the service, needs more: `skills/build-with-bricks/kit/INSTALL.md`. Do not install it unasked. Someone who asks for colours they can buy has asked for it: only the kit can check colours.
