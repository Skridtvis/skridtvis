# Where you are, and the building tools

| Where you are | These pages | The building tools | The kit (`kit/`) |
|---|---|---|---|
| **on a computer**, as Claude Code or Codex | yes | once connected | yes, after `kit/INSTALL.md` |
| **a chat app with the tools connected** | yes, if the skill is added | yes: they place, check and draw | seldom: often no compiler, no parts library, no internet. If you can run code, `python3 kit/tools/doctor.py --quick` says what is missing |
| **a chat app without them** | yes | no | the same |

With pages only you can talk, choose, plan and explain. You may write a model file by hand; then say "not checked, and no picture was made".

## The five tools

They are a service on the internet, at one address, free, without a password, a key or an account. You can also run them yourself (last section). Whether it is open, only its answer says: these pages cannot know. Your app may put a name in front of theirs (`skridtvis`, `mcp__skridtvis__build`). If they are not in your list of tools, you are not connected.

1. **`about`**, once, before you build: the coordinates and how each step is written.
2. **`find_parts`** for every part you are not sure of. Do not guess numbers. Send up to ten searches in one call (`queries`).
3. **`build`** places parts. The first answer names the draft (`d_...`); send that id with every later call. Send a known run of steps together, **at most 200 a call**. A refused step placed nothing, the others stand: mend that one and send only that one. `undo` takes the last steps back.
4. **`picture`** after every stage, from more than one side. Look at it before you go on.
5. **`check_model`** on the finished model, as text or by its draft. For a model the person brings, send the text with `"brought": true` (`check.md`); never for one you built.

**The first test**, when someone asks whether it works: one brick 2 x 4 and a picture of it. `build` with `[{"op": "put", "part": "3001", "colour": "red", "at": [0, 0, 0]}]`, then `picture` with the draft. Show the picture.

**Save the file at every stage.** A draft lives 24 hours at most after its last change. Ask for the text (`"text": true` in `build`, or `check_model` with the draft and `text_from` 1, and on until nothing follows), save it as `NAME.ldr`, give it to the person. Keep your steps too: a file can be checked and drawn, but a lost draft is only built again from its steps.

**The limits of the public address:**

| What | How much |
|---|---|
| calls | 60 a minute and 800 a day, counted by internet address: everybody behind the same one shares them, in a chat app perhaps the app's other users too |
| one call | 200 steps, 2.5 MB; it may work for a minute |
| one model | 3,000 parts and 6,000 steps |
| one picture | 3,000 parts of 130 different kinds, 1,024 pixels |
| a draft | can be opened up to 24 hours after its last change, less when the room is needed |
| the whole service | a sum of money for each day and each month; when it is used up, everybody waits |

No hoses, no chains.

**Not looked at:** strength, balance, likeness, and colours. Whether a part was ever made in its colour, only the kit can say (`choose.md`, three modes). Someone who asks for colours they can buy is asking for the kit. Without it, write "colours not checked".

## When the tools do not answer

| It says, or you see | Do |
|---|---|
| busy, starting up, too many requests, "No server can be reached at the moment" | nothing was done. Wait as long as it says, else some seconds; send it again, three times at most (`hands.py` does the waiting itself) |
| the connection broke during `build` | look first: `build` with the draft and no steps says how many parts and steps it has. Then send only what is missing |
| no room for new drafts | drafts that exist go on; a model as text is still checked and drawn. For a new one use the kit |
| your calls for the day are used up | stop asking until the time it names. Go on with the kit, or with a server of your own (below). No second address, no detour |
| its money for the day or the month is used up | the same; it says when it goes on |
| the draft is unknown | it ran out: send all steps again, without a draft |
| too many steps, too many parts | fewer steps a call; past 3,000 parts build in sections, or with the kit |
| nothing answers, or you were never connected | go on with the kit. No kit either: go on with the pages, and say in one line "not checked: the building tools did not answer" |

**Never write that a check ran when it did not.** What you saw yourself and what a check said are two sentences.

## What is behind the address

An MCP server (Streamable HTTP). Every request stands alone and gets plain JSON back, so a single POST from a script works too. It knows the studs, tubes, clips, bars, pins and holes of each part. `put`, `turn` and `pose` set a part exactly where you say; `stack`, `attach` and the other steps look for a real joint and refuse a place where there is none, or where something is in the way. After every `build` the whole model is checked: overlaps, loose groups, unknown parts. Pictures are drawn from the LDraw parts library.

A draft is kept under an id nobody can guess; whoever has the id can open and change it. A model you send as text is checked and not kept.

## What is sent, and what is kept

This is about the public address. Tell the person when they ask, and before you send a model that is theirs.

- **What is sent:** only what you put into a call: search words, steps, the names you give to parts, the text of a model. No photograph: none of the tools takes one. Not your talk with the person either. Both stay with your app, under its own terms. So put no person's name, address or anything else private into a part's name or a model.
- **A model sent as text** is checked or drawn, and not kept.
- **A draft** is kept in our storage: the parts, their places and colours, and the names you gave them. From 24 hours after its last change nobody can open it any more. It is deleted after that, at the latest some days later. Until then whoever has the id can open and change it; nobody can guess an id.
- **The internet address** a call comes from is the person's own, or in a chat app often the app's. Our service does not store it. To count the calls we keep a scrambled mark made from it, new every day and wiped soon after midnight UTC; the server gets a part of that mark, so that callers take turns. Plain daily totals, without any mark, are kept for 40 days. Cloudflare, which carries the calls, sees the address too, and keeps it for calls its own protection has blocked, for up to 31 days.
- **The log** has one line for each call: which tool, when, how long, how large, how it ended. Nothing about who called or what was built. When something breaks, an error message is written too, and it can repeat a few words of the call. These lines are kept for 30 days.
- **Who works for us here:** Cloudflare takes the calls; Google Cloud runs the server and keeps the drafts, in Finland. What you send passes through both. Cloudflare's network is worldwide, and Google does not tie the log lines to one country. We do not pass the internet address on to Google.

None of this is wanted? Run the hands yourself: last section.

## Connect

The address stands in one file, `kit/hands/ADDRESS`. Ask it first: `about`, from your app or with `hands.py` as below. If nothing answers, the service is not open or is down: say so and use the kit. "Turned this call away before it reached the building tools": something on the way is in between; say that instead.

    claude mcp add --transport http --scope user skridtvis ADDRESS
    codex mcp add skridtvis --url ADDRESS

In a chat app the person does it: a custom connector (an MCP server), name Skridtvis, that address, no sign-in. New tools often show only in a new chat or session.

From scripts, or while your app does not show the tools yet: `export HANDS_URL=ADDRESS`, then `python3 kit/hands/hands.py` as in `check.md`. It needs no install, only Python.

## Run the hands yourself

Anyone may run the server themselves, without our limits. Worth it for models over 3,000 parts, for many builds a day, or when a model shall not leave your computer.

It needs macOS or Linux, Python 3.14, a C compiler, about 260 MB for its packages, and for the pictures the LDraw parts library (`kit/INSTALL.md`, step 2). In the folder `server` of the repository, https://github.com/Skridtvis/skridtvis:

    python3.14 -m venv venv && venv/bin/pip install -r requirements.txt

    LDRAW_DIR=/path/to/ldraw KIT_CACHE=/path/to/a/cache MCP_STORE=folder:/path/to/drafts \
    MCP_STOP_USD=0 MCP_STOP_DAY_USD=0 \
    MCP_OPS_PER_CALL=2000 MCP_DRAFT_PARTS=20000 MCP_DRAFT_OPS=40000 \
    MCP_PICTURE_PARTS=20000 MCP_PICTURE_KINDS=1000 MCP_DRAFT_HOURS=720 \
    venv/bin/python -m server

It answers at `http://127.0.0.1:8080/mcp`; `http://127.0.0.1:8080/health` says when it is ready. Use that address wherever this page says ADDRESS, or `export HANDS_URL=http://127.0.0.1:8080/mcp` for `hands.py`. Ctrl-C stops it.

- **The two money settings at 0** switch off the count of cloud costs, which means nothing on your own machine. The numbers are examples: take your own. The 60 calls a minute and 800 a day belong to our public address; yours counts nobody.
- **Very large models** need more time: `MCP_CALL_SECONDS` (60) and `MCP_PICTURE_SECONDS` (40).
- **Every other limit** has its name and its meaning in `server/settings.py`.
- **What stays:** no hoses, no chains, pictures of at most 1,024 pixels, and no word on strength, colours or likeness.
- **For other people too?** By itself it answers only your own computer. Before you open it, set `MCP_HOST`, `MCP_ALLOWED_HOSTS` and a password (`MCP_PASSWORD_SHA256`), and put https in front. An app then sends the password along: `claude mcp add --transport http --scope user my-hands ADDRESS --header "Authorization: Bearer PASSWORD"`. `hands.py` sends none.
