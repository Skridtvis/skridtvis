# The door: who may call, and how often

`door.js` and `limits.js` are a Cloudflare Worker, one address in front of your building servers. It counts each caller, sends the call to a server that is free, and says no in words an assistant understands. The server needs none of it. It is for whoever opens the hands to people they do not know.

It is the door that stands before our own server, as it ran on 2026-12-24. Our addresses, keys and accounts are not in it. Written for our own case; look at it before you trust it with yours.

## What it does

| What | How |
|---|---|
| Who calls | the internet address (IPv6: its first 64 bits), or with a product's key (`x-hands-key`) the visitor's anonymous number (`x-hands-visitor`) |
| What is counted | tool calls. Refused ones, and those answered "busy, nothing was done", do not count for the day. Connecting and listing have a limit a minute of their own |
| The day | from midnight to midnight UTC |
| What is kept | a keyed hash that is new every day, a count, the times of the last minute. Wiped five minutes after the day. No address |
| The daily totals | `GET /tally`, only with the password: how many calls were served, refused or broke off, from Claude's own addresses, from products and from others. Plain numbers for 40 days, nothing about who |
| When counting fails | nothing is let through: "busy" |
| `GET /health` | whether the last real call found a server; after an hour without calls it asks one itself |

A call that may have changed a draft is never sent twice.

## Settings

| Name | What |
|---|---|
| `LINUX` | a JSON list of the addresses of your servers |
| `GOOGLE` | one more server that starts when it is called, for what the others cannot take. May stay empty |
| `SERVER_WORD` | a password that the door shows the servers; give them its SHA-256 as `MCP_PASSWORD_SHA256`, and they answer nobody else |
| `OPEN` | `yes` lets everybody in. Without it the door wants a password |
| `PASSWORD_SHA256` | the SHA-256 of that password, which also opens `/tally` |
| `CALLER_SALT` | a long random secret for the hashes. Without it nothing is let through |
| `RULES` (a KV store), entry `rules` | the numbers, in the shape of `rules.json`. Read again every 30 seconds |
| `COUNTER` (a Durable Object) | the counts; `public.toml` declares it |

The first six are secrets or settings of the Worker. Put none of them into a file here.

## Try it and test it

It needs Node, nothing to install:

    node --test                                                          # in this folder
    PORT=8081 OPEN=yes GOOGLE=http://127.0.0.1:8080 node local.js        # the door on this computer, before a server on 8080

`tests/server/test_door.py` and `tests/server/test_public_door.py` try it with real servers behind it, one of them killed in the middle of a build.
