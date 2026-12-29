// The door: one address in front of several building servers. Linux machines first, Google for what they cannot take.
// It keeps nothing. The one rule: a call that may have changed a draft is never sent twice (see `mayRepeat`).

// In front of all that it counts: see limits.js. Without OPEN=yes it is closed by a password, and counts all the same.
import { ask, Counter, giveBack, rules, take, who } from "./limits.js";
export { Counter };

const PATH = "/mcp";
const LARGEST = 2_500_000;          // bytes, as in the server's settings
const READS = new Set(["about", "find_parts", "check_model", "picture"]);
// Cloudflare's own answers when no connection to the server came about, so the call never got there
const NEVER_ARRIVED = new Set([521, 522, 523, 525, 526, 530]);
// answers that do not come from the building server itself
const BROKEN = new Set([500, 502, 504, 520, 524]);
const UNSURE = "The server broke off during this call, so it is not certain whether its steps were kept. Before sending them again, "
  + "look at the draft: build with the draft's id and no ops says how many parts and steps it has.";
const NOBODY = "No server can be reached at the moment. Nothing was done; send the same call again in 60 seconds.";
const LOOK_AGAIN = 60_000;          // ms; after "the money is used up" nothing is sent on for so long
const QUIET = 3_600_000;            // ms; when nobody has called for so long, /health asks a server itself
const AGAIN = 120_000;              // ms; the same after a failure, so that "down" does not outlast the fault

export function settings(env) {
  return {
    linux: JSON.parse(env.LINUX || "[]"),      // ["https://one.example", ...]; a further machine is one more entry here
    google: env.GOOGLE || "",
    open: env.OPEN === "yes",
    password: env.PASSWORD_SHA256 || "",
    word: env.SERVER_WORD || "",               // what the door shows the servers: they answer nobody else
    lookEvery: Number(env.LOOK_EVERY_MS || 5000),   // a server not heard of for so long is asked for its health first
    lookFor: Number(env.LOOK_FOR_MS || 1500),
    downFor: Number(env.DOWN_FOR_MS || 15000),
  };
}

let resting = null;          // {until, message, opens}: the money is used up, as last heard
let told = 0;                // when this copy last wrote down that a server answers
const servers = new Map();   // address: {heard, down}; what this copy of the door has seen, forgotten with it

function seen(address) {
  if (!servers.has(address)) servers.set(address, { heard: 0, down: 0 });
  return servers.get(address);
}

let ends = {}, writing = false;   // how calls ended, not yet written down: see `tally`

export function forget() { servers.clear(); resting = null; told = 0; ends = {}; writing = false; }

function tally(env, later, from, how) {
  // One writing for all the calls of some seconds, so that a flood of refusals does not cost a writing each. What this copy
  // holds when Cloudflare ends it is lost, and a count that fails never stops a call.
  ends[`${from} ${how}`] = (ends[`${from} ${how}`] ?? 0) + 1;
  if (writing) return;
  writing = true;
  later((async () => {
    await new Promise((r) => setTimeout(r, Number(env.TALLY_EVERY_MS || 15_000)));
    const add = ends;
    ends = {}; writing = false;
    await ask(env, "tally", { what: "tally", add });
  })());
}

async function sha256(text) {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

async function known(request, s) {
  if (!s.password) return false;               // a door without a password stays shut
  const m = /^bearer +(.+)$/i.exec(request.headers.get("authorization") || "");
  return !!m && (await sha256(m[1].trim())) === s.password;
}

function refuse(status, why, id = null) {
  return new Response(JSON.stringify({ jsonrpc: "2.0", id, error: { code: -32000, message: why } }),
    { status, headers: { "content-type": "application/json", ...(status === 503 ? { "retry-after": "5" } : {}) } });
}

function said(why, id, facts) {
  return new Response(JSON.stringify({ jsonrpc: "2.0", id, result: { content: [{ type: "text", text: why }], ...(facts ? { structuredContent: { ...facts, message: why } } : {}), isError: true } }),
    { status: 200, headers: { "content-type": "application/json", ...(facts?.retry_after_seconds ? { "retry-after": String(facts.retry_after_seconds) } : {}) } });
}

const clock = (ms) => `${new Date(ms).toISOString().slice(0, 16).replace("T", " ")} UTC`;

// The words "is busy" and "No server can be reached" are what the kit's hands.py waits on: keep them.
// The three ways to say no. `refused` is for programs, the sentence for an assistant: busy (come back in some seconds),
// caller_day (this caller's day is used up), total (the service as a whole has reached its limit).
export function no(call, a) {
  let facts, why;
  if (a.no === "day" && a.of !== "product") {
    facts = { refused: "caller_day", opens_at: new Date(a.opens).toISOString() };
    why = `Your calls for the day are used up: ${a.most} a day for one ${a.of === "visitor" ? "visitor" : "internet address, shared by everybody behind it"}. `
      + `Nothing was done. Stop calling until ${clock(a.opens)}; then it goes on.`;
  } else if (a.no === "day") {
    facts = { refused: "total", opens_at: new Date(a.opens).toISOString() };
    why = `This product's calls for the day are used up. Nothing was done. It goes on at ${clock(a.opens)}.`;
  } else if (a.no === "money") {
    facts = { refused: "total", ...(a.opens ? { opens_at: new Date(a.opens).toISOString() } : {}) };
    why = a.message;
  } else {
    facts = { refused: "busy", retry_after_seconds: a.wait };
    why = a.no === "minute"
      ? `The service is busy for you, too many requests: ${a.most} a minute for one ${a.of === "visitor" ? "visitor" : "internet address"}. Nothing was done; send the same call again in ${a.wait} seconds.`
      : a.message ?? `The service is busy. Nothing was done; send the same call again in ${a.wait} seconds.`;
  }
  if (call.tool) return said(why, call.id, facts);        // an assistant sees the answer of a tool, not the number of an error
  return new Response(JSON.stringify({ jsonrpc: "2.0", id: call.id, error: { code: -32000, message: why, data: facts } }),
    { status: facts.refused === "total" ? 503 : 429, headers: { "content-type": "application/json", "retry-after": String(facts.retry_after_seconds ?? 3600) } });
}

export function read(body) {
  // {id, draft, mayRepeat}
  let m;
  try { m = JSON.parse(new TextDecoder().decode(body)); } catch { return { id: null, draft: null, mayRepeat: true, broken: true }; }
  if (Array.isArray(m) || m === null || typeof m !== "object") return { id: null, draft: null, mayRepeat: false, broken: true };   // several in one would count as one
  const id = typeof m.id === "string" || typeof m.id === "number" ? m.id : null;
  if (m.method !== "tools/call") return { id, draft: null, mayRepeat: true };
  const args = m.params?.arguments ?? {};
  const draft = typeof args.draft === "string" ? args.draft : null;
  const looksOnly = m.params?.name === "build" && draft && !args.undo && (!args.ops || args.ops.length === 0);
  // a new model sent twice leaves at worst a draft nobody knows of, which the sweep takes away
  return { id, draft, tool: true, mayRepeat: READS.has(m.params?.name) || looksOnly || (m.params?.name === "build" && !draft) };
}

function weight(text) {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
  h = Math.imul(h ^ (h >>> 16), 2246822507);
  h = Math.imul(h ^ (h >>> 13), 3266489909);
  return (h ^ (h >>> 16)) >>> 0;
}

export function inOrder(linux, draft) {
  // the calls for one draft go to the same machine, where they wait for each other; new models are spread evenly
  const key = draft || crypto.randomUUID();
  return [...linux].sort((a, b) => weight(key + b) - weight(key + a));
}

async function healthy(address, s, net) {
  try {
    const r = await net(address + "/health", { signal: AbortSignal.timeout(s.lookFor) });
    await r.body?.cancel();
    return r.status === 200;
  } catch { return false; }
}

async function up(address, s, net) {
  const a = seen(address), now = Date.now();
  if (now < a.down) return false;
  if (now - a.heard < s.lookEvery) return true;
  if (await healthy(address, s, net)) { a.heard = Date.now(); return true; }
  a.down = Date.now() + s.downFor;
  return false;
}

async function send(address, path, request, body, s, net, elsewhere, watched, caller) {
  // {response} | {never: true} | {broke: true}
  const headers = new Headers(request.headers);
  for (const h of [...headers.keys()]) if (h === "host" || h === "origin" || h === "content-length" || h.startsWith("cf-") || h.startsWith("x-")) headers.delete(h);
  headers.set("x-elsewhere", elsewhere ? "1" : "0");      // both: say why nothing was done; 1: and do not wait long
  if (caller) headers.set("x-caller", caller.slice(0, 16));   // for taking turns; nobody can tell from it who it is
  if (s.word) headers.set("authorization", `Bearer ${s.word}`);
  else if (s.open) headers.delete("authorization");
  const stop = new AbortController();
  let over = false;
  const answer = (async () => {
    try {
      const r = await net(address + path, { method: request.method, headers, body: body ?? undefined, signal: stop.signal, redirect: "manual" });
      if (NEVER_ARRIVED.has(r.status)) return { never: true };
      // the server's own refusals are JSON; anything else with these numbers is from whoever stands before it
      if (!(r.headers.get("content-type") || "").includes("json")) {
        if (r.status === 429) return { never: true };       // Google has no free copy
        if (r.status === 503) return { broke: true };
      }
      if (BROKEN.has(r.status)) return { broke: true };
      const whole = await r.arrayBuffer();      // whole, so that an answer that breaks off is not passed on as one
      const out = new Headers(r.headers);
      for (const h of ["content-encoding", "content-length", "transfer-encoding", "connection"]) out.delete(h);
      const none = r.status === 204 || r.status === 304;
      return { why: r.headers.get("x-not-done"), opens: Number(r.headers.get("x-opens-at")) * 1000 || null, text: whole, response: new Response(none ? null : whole, { status: r.status, headers: out }) };
    } catch { return { broke: true }; } finally { over = true; }
  })();
  if (!watched) return answer;
  // A machine that is switched off does not say goodbye: while the answer is awaited, look whether it still lives.
  const watch = (async () => {
    let missed = 0;
    while (!over) {
      await new Promise((r) => setTimeout(r, s.lookEvery));
      if (over) break;
      missed = await healthy(address, s, net) ? 0 : missed + 1;
      if (missed >= 3) { stop.abort(); return { broke: true }; }
    }
    return answer;
  })();
  return Promise.race([answer, watch]);
}

async function works(address, s, net) {
  // One small real call. Not its /health: a sleeping copy at Google gets processor time only while a request is open, so
  // short questions never wake it.
  try {
    const r = await net(address + PATH, { method: "POST", signal: AbortSignal.timeout(40_000),
      headers: { "content-type": "application/json", accept: "application/json, text/event-stream", ...(s.word ? { authorization: `Bearer ${s.word}` } : {}) },
      body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/call", params: { name: "find_parts", arguments: { query: "3001", limit: 1 } } }) });
    const m = await r.json();
    return m.result?.isError === false || /used up its money/.test(m.result?.content?.[0]?.text ?? m.error?.message ?? "");   // resting is not down
  } catch { return false; }
}

async function health(env, s, net) {
  // for the alarm: whether the last real call found a server; after a quiet hour, or soon after a failure, one is asked
  const now = Date.now();
  try {
    const seen = await ask(env, "watch", { what: "health" });
    const fine = seen.good >= seen.bad;
    if (now - Math.max(seen.good, seen.bad) < (fine ? QUIET : AGAIN)) return fine;
    let good = false;
    for (let i = 0; i < 3 && !good; i++) for (const a of [...s.linux, ...(s.google ? [s.google] : [])]) good ||= await works(a, s, net);
    await ask(env, "watch", { what: "saw", at: good ? "good" : "bad" });
    return good;
  } catch (e) { console.error("health", String(e)); return false; }
}

function sentence(whole) {
  // what the server said, from the answer of a tool or from an error
  try {
    const m = JSON.parse(new TextDecoder().decode(whole));
    return m.result?.content?.[0]?.text ?? m.error?.message;
  } catch { return undefined; }
}

export async function handle(request, env, net = fetch, later = (p) => p.catch(() => {})) {
  const s = settings(env), url = new URL(request.url);
  if (url.pathname === "/health" && request.method === "GET") {
    const ok = await health(env, s, net);
    return Response.json({ ok }, { status: ok ? 200 : 503 });
  }
  if (url.pathname === "/tally" && request.method === "GET") {
    if (!(await known(request, s))) return refuse(401, "Only with the password.");      // also when the door is open
    return Response.json(await ask(env, "tally", { what: "tallied" }));
  }
  if (url.pathname.replace(/\/+$/, "") !== PATH) return refuse(404, "There is nothing here.");
  if (!s.open && !(await known(request, s))) return refuse(401, "This server is closed: it takes calls only with its password, as Authorization: Bearer.");
  if (request.method !== "POST") return new Response(null, { status: 405, headers: { allow: "POST" } });
  if (Number(request.headers.get("content-length") || 0) > LARGEST) return refuse(413, `The request is too large: at most ${LARGEST} bytes.`);
  const body = await request.arrayBuffer();
  if (body.byteLength > LARGEST) return refuse(413, `The request is too large: at most ${LARGEST} bytes.`);
  const call = read(body);
  if (call.broken) return refuse(400, "Send one JSON-RPC message in each request.");

  let caller;
  try {
    const r = await rules(env);
    caller = await who(request, env, r);
    if (caller.unknown) return refuse(401, caller.unknown, call.id);
    const against = await take(env, caller, call.tool, r);
    if (against) {
      tally(env, later, caller.from, against.of === "others" ? "refused connecting" : `refused ${against.no}`);
      return no(call, against);
    }
  } catch (e) {
    console.error("counting failed", String(e));       // no count, no work: otherwise nothing would hold the cost
    return no(call, { no: "busy", wait: 10 });
  }
  const ended = (how) => { if (call.tool) tally(env, later, caller.from, how); };
  const back = () => { if (call.tool) later(giveBack(env, caller)); };   // nothing was done, so it does not count for the day
  if (resting && Date.now() < resting.until) { back(); ended("refused money"); return no(call, { no: "money", ...resting }); }

  const all = [...inOrder(s.linux, call.draft).map((a) => [a, "linux"]), ...(s.google ? [[s.google, "google"]] : [])];
  const full = [];                      // alive, but busy
  let rest = null;                      // the answer "the money is used up"
  const pass = (r, kind, address) => {
    seen(address).heard = Date.now();
    r.response.headers.delete("x-not-done");
    r.response.headers.set("x-served-by", kind);
    return r.response;
  };
  const attempt = async ([address, kind], elsewhere) => {
    // Google starts a copy when a call comes, which takes some 10 s: no look at its health, no watch
    const linux = kind === "linux";
    if (linux && !(await up(address, s, net))) return null;
    const r = await send(address, PATH, request, body, s, net, elsewhere, linux, caller.caller);
    if (r.response) {
      if (Date.now() - told > 60_000) { told = Date.now(); later(ask(env, "watch", { what: "saw", at: "good" })); }
      if (r.why === "busy") {
        seen(address).heard = Date.now();
        if (elsewhere) { full.push([address, kind]); return null; }
        back(); ended("refused full");
        return no(call, { no: "busy", wait: 5, message: sentence(r.text) });
      }
      if (r.why === "resting") { rest = r; return null; }
      ended("served");
      return pass(r, kind, address);
    }
    if (linux) seen(address).down = Date.now() + s.downFor;
    if (r.broke && !call.mayRepeat) { ended("broke off"); return said(UNSURE, call.id); }
    return null;
  };

  for (const one of all) {
    const r = await attempt(one, all.length > 1);      // with one server there is nowhere else to go: wait in line at once
    if (r) return r;
  }
  // Everybody was busy: now wait in line like any caller, where it began.
  for (const one of full) {
    const r = await attempt(one, false);
    if (r) return r;
  }
  back();
  if (rest) {
    resting = { message: sentence(rest.text) ?? "The service has used up its money for now. Nothing was done.", opens: rest.opens,
      until: Math.min(Date.now() + LOOK_AGAIN, rest.opens ?? Infinity) };
    ended("refused money");
    return no(call, { no: "money", ...resting });
  }
  ended("nobody there");
  told = 0;
  later(ask(env, "watch", { what: "saw", at: "bad" }));
  return no(call, { no: "busy", wait: 60, message: NOBODY });
}

export default { fetch: (request, env, ctx) => handle(request, env, fetch, (p) => ctx.waitUntil(p.catch((e) => console.error(String(e))))) };
