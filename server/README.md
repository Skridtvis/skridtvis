# The hands: a server that builds, checks and draws models

One server an AI app connects to. It places LEGO parts step by step, checks whether they fit and hold together, and draws pictures.
Strength and tipping are not checked. Everything stays on your computer: nobody signs in, and it calls nobody.

## What it needs

- macOS or Linux, Python 3.14 and a C compiler (macOS: `xcode-select --install`; Linux: `gcc`). Not tried on Windows.
- The whole repository. The server has no kit of its own: it reads the skill's, in `skills/build-with-bricks/kit`, so the two cannot say
  different things. If the kit lies elsewhere, name the folder in `KIT_DIR`.
- About 260 MB for its packages. For pictures also the LDraw parts library: https://library.ldraw.org/library/updates/complete.zip,
  137 MB, unpacked about 600. Without it everything but `picture` works, and one habit of old files is not read (see "Limits").
- Memory: up to 3 GB with the two workers it starts by itself.

## Start it

In this folder:

    python3.14 -m venv venv && venv/bin/pip install -r requirements.txt
    LDRAW_DIR=/path/to/ldraw KIT_CACHE=/path/to/a/cache MCP_STORE=folder:/path/to/drafts venv/bin/python -m server

It answers at `http://127.0.0.1:8080/mcp`. `http://127.0.0.1:8080/health` says how many workers are ready, and answers 503 until there is
one. Ctrl-C stops it. Without `KIT_CACHE` and `MCP_STORE` both go into the system's temporary folder, which is emptied now and then.

    claude mcp add --transport http building http://127.0.0.1:8080/mcp
    codex mcp add building --url http://127.0.0.1:8080/mcp

Five tools: `build` places parts and keeps the model as a draft, `check_model` checks a model, `picture` draws it, `find_parts` searches
the parts (one search, or up to ten in one call), `about` explains it all with examples. The first picture takes some seconds longer: the renderer is compiled then.

## Settings

Every limit has its name and its meaning in `server/settings.py`. Each is an environment variable: `MCP_` and the name in capitals,
besides `PORT`, `LDRAW_DIR`, `KIT_CACHE` and `KIT_DIR`. The ones you may want:

| Setting | By itself | What |
|---|---|---|
| `MCP_WORKERS` | 2 | calls worked on at once, each in a process of its own. One for each core is a good number |
| `MCP_WORKERS_MB` | 2600 | memory of all workers together; about 1300 for each |
| `MCP_CALL_SECONDS`, `MCP_PICTURE_SECONDS` | 60, 40 | then the work is stopped. Raise them for very large models |
| `MCP_OPS_PER_CALL`, `MCP_DRAFT_PARTS`, `MCP_DRAFT_OPS` | 200, 3000, 6000 | steps in a call, parts and steps in a draft |
| `MCP_PICTURE_PARTS`, `MCP_PICTURE_KINDS` | 3000, 130 | parts and different parts in a picture |
| `MCP_DRAFT_HOURS` | 24 | how long a draft is kept after its last change |

## Letting other people in

By itself the server listens to this computer only. For others:

- `MCP_HOST=0.0.0.0`, and `MCP_ALLOWED_HOSTS` with the name they use, for example `bricks.example.com` (`*` lets every name in).
- `MCP_PASSWORD_SHA256`: the SHA-256 of one password, which everybody then sends as `Authorization: Bearer ...`. Without it, whoever
  finds the address can use it.
- Something in front that speaks HTTPS; the server itself does not. The longest call takes 140 s, so let it wait longer than that.
- Whoever has the id of a draft can read and change it. Ids cannot be guessed.
- One gate counts all callers together: 300 requests a second, 40 at once. It does not tell one from another, so somebody who means
  harm can keep others out. Only let in people you trust, or put something in front that counts each one: `door/` is what stands before ours.
- Where you pay by use, `MCP_STOP_USD` and `MCP_STOP_DAY_USD` end the work, by the server's own estimate. They do not end the bill:
  set a limit with your provider too. By itself nothing is counted. `MCP_ALERT_USD`, for example `20,40,60`, writes a line with `"alert": true` to
  the log at these sums of the month; it needs one of the two stops.

## What it keeps

- **Drafts,** in the folder `MCP_STORE`: the parts, their places and colours, and the names given to them. After `MCP_DRAFT_HOURS` a draft cannot be opened any more; once an hour, while the server runs, such drafts are deleted. A model sent as text is not kept.
- **The log,** on the terminal: one line for each call with the tool, the time, the size and how it ended. Nothing about who called or what was built. After a fault also an error message, which can repeat a few words of the call.

If you let other people in, you are the one who answers for what they send. Tell them what is kept.

## In a container

    bash context.sh /tmp/building && docker build -t building /tmp/building
    docker run --rm -p 8080:8080 -v drafts:/data building

`context.sh` puts the server and the parts of the kit it needs into one new folder. The build downloads the LDraw library release
this was tested with (update 2026-11, `complete-2611.zip`) and checks its sum. A newer LDraw release does not stop the build, and is
not taken into the container by itself: to move to one, change the address and the sum in the `Dockerfile`, and test. Do not hand
on the built container without the terms of all that is in it (`NOTICE`, `PACKAGES.md`).

## Limits

- The check sees overlaps and joints. It does not know every joint: such models are called doubtful, not wrong.
- `"brought": true` in `check_model` is the milder answer for a model that somebody brings. Some old files give a part a set number in
  front (`42044 - 3003.dat`) with a drawing of it. It is read as the known part if the two drawings agree, which needs `LDRAW_DIR`.
- `"structured": true` in `check_model`, for programs: the answer also comes as data, each reason with its code, its line numbers and whether it is sure.
  With `brought` also the places to look at, the questions, and how much was not measured.
- When a check runs out of time, the pairs it did not measure are named, and the model is not passed.
- Pictures and checks of pasted models share half the workers. A long one makes the others wait.
- `python -m pictures.prepare`, with the same `LDRAW_DIR` and `KIT_CACHE`, makes the shapes of the common parts ahead, once, so the first
  pictures are quicker.

## What is where

| Folder | What |
|---|---|
| `hands/` | places the parts, keeps drafts. `hands/OPS.md`: the format of every step |
| `check/` | overlaps, groups, unknown parts |
| `pictures/` | draws, with the kit's own renderer |
| `server/` | the MCP server: tools, workers, limits |
| `door/` | for a server open to strangers: counts each caller and says no. Not needed by the server; runs at Cloudflare. `door/README.md` |
| `kit_path.py` | finds the kit |
| `tests/` | one folder for each |

## Tests

    venv/bin/pip install -r requirements-dev.txt
    LDRAW_DIR=/path/to/ldraw KIT_CACHE=/path/to/a/cache venv/bin/python -m pytest tests/check
    LDRAW_DIR=/path/to/ldraw KIT_CACHE=/path/to/a/cache venv/bin/python -m pytest tests/hands
    LDRAW_DIR=/path/to/ldraw KIT_CACHE=/path/to/a/cache venv/bin/python -m pytest tests/server

The tests of the door need Node and are skipped without it; its own: `node --test`, in `door/`. Those of the server start real servers on this computer. Some have time limits and fail on a busy one: run them again alone.

## Licences

The programs: Apache License 2.0, the file `LICENSE` at the top of the repository. The texts and the data: CC BY 4.0, the file `LICENSE-DATA` there. `NOTICE` names what the server is made of and what stays under the terms of others.
