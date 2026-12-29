import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { beforeEach, test } from "node:test";
import { forget, handle, inOrder, read } from "./door.js";
import { counters, store } from "./fakes.js";
import { forgetRules } from "./limits.js";

const A = "https://a", B = "https://b", G = "https://g", WORD = "test-word";
const env = { LINUX: JSON.stringify([A]), GOOGLE: G, PASSWORD_SHA256: createHash("sha256").update(WORD).digest("hex"),
  LOOK_EVERY_MS: "40", LOOK_FOR_MS: "30", DOWN_FOR_MS: "1000", TALLY_EVERY_MS: "5",
  CALLER_SALT: "salt", COUNTER: counters(), RULES: store({ address: { minute: 1000, day: 10000 } }) };
const D = "d_" + "0".repeat(32);
beforeEach(() => { forget(); forgetRules(); });

const call = (name, args = {}, headers = {}) => new Request("https://door/mcp", { method: "POST",
  headers: { authorization: `Bearer ${WORD}`, "content-type": "application/json", "cf-connecting-ip": "192.0.2.1", ...headers },
  body: JSON.stringify({ jsonrpc: "2.0", id: 5, method: "tools/call", params: { name, arguments: args } }) });
const ok = (text) => () => new Response(JSON.stringify({ text }), { status: 200 });
const marked = (why) => (h) => new Response("{}", { status: 200, headers: h.get("x-elsewhere") === "1" ? { "x-not-done": why } : {} });

function world(does, health = {}) {
  const asked = [];
  const net = async (url, o = {}) => {
    const u = new URL(url);
    if (u.pathname === "/health") return (health[u.origin] ?? (() => new Response("", { status: 200 })))();
    asked.push(u.origin);
    return does[u.origin](new Headers(o.headers), o);
  };
  return { net, asked };
}

test("closed without the password, and when none is set", async () => {
  const w = world({ [A]: ok("a"), [G]: ok("g") });
  assert.equal((await handle(call("about", {}, { authorization: "Bearer no" }), env, w.net)).status, 401);
  assert.equal((await handle(call("about"), { ...env, PASSWORD_SHA256: "" }, w.net)).status, 401);
  assert.deepEqual(w.asked, []);
});
test("Linux first", async () => {
  const w = world({ [A]: ok("a"), [G]: ok("g") });
  const r = await handle(call("build", { draft: D, ops: [{}] }), env, w.net);
  assert.equal(r.headers.get("x-served-by"), "linux");
  assert.deepEqual(w.asked, [A]);
});
test("busy goes to Google, also a step on a draft", async () => {
  const w = world({ [A]: marked("busy"), [G]: ok("g") });
  const r = await handle(call("build", { draft: D, ops: [{}] }), env, w.net);
  assert.equal(r.headers.get("x-served-by"), "google");
  assert.deepEqual(w.asked, [A, G]);
});
test("both busy: back in line on Linux", async () => {
  const w = world({ [A]: marked("busy"), [G]: marked("busy") });
  const r = await handle(call("about"), env, w.net);
  assert.equal(r.headers.get("x-served-by"), "linux");
  assert.equal(r.headers.get("x-not-done"), null);
  assert.deepEqual(w.asked, [A, G, A]);
});
test("Google's money used up: work goes on at Linux", async () => {
  const w = world({ [A]: marked("busy"), [G]: marked("resting") });
  const r = await handle(call("about"), env, w.net);
  assert.equal(r.headers.get("x-served-by"), "linux");
  assert.deepEqual(w.asked, [A, G, A]);
});
test("Linux down: nothing is sent there, and it is left alone for a while", async () => {
  const w = world({ [A]: ok("a"), [G]: ok("g") }, { [A]: () => { throw new Error("no"); } });
  for (let i = 0; i < 2; i++) assert.equal((await handle(call("build", { draft: D, ops: [{}] }), env, w.net)).headers.get("x-served-by"), "google");
  assert.deepEqual(w.asked, [G, G]);
});
test("a step that broke off is never sent twice", async () => {
  for (const broken of [() => { throw new Error("cut"); }, () => new Response("", { status: 502 })]) {
    forget();
    const w = world({ [A]: broken, [G]: ok("g") });
    const r = await (await handle(call("build", { draft: D, ops: [{}] }), env, w.net)).json();
    assert.equal(r.id, 5);
    assert.ok(r.result.isError && r.result.content[0].text.includes("not certain"));
    assert.deepEqual(w.asked, [A]);
  }
});
test("what changes no draft is sent again elsewhere", async () => {
  for (const [name, args] of [["picture", { draft: D }], ["build", { ops: [{}] }], ["build", { draft: D }]]) {
    forget();
    const w = world({ [A]: () => { throw new Error("cut"); }, [G]: ok("g") });
    assert.equal((await handle(call(name, args), env, w.net)).headers.get("x-served-by"), "google");
  }
});
test("no connection at all is safe for a step too", async () => {
  const w = world({ [A]: () => new Response("", { status: 522 }), [G]: ok("g") });
  assert.equal((await handle(call("build", { draft: D, ops: [{}] }), env, w.net)).headers.get("x-served-by"), "google");
});
test("a machine that falls silent during a call is given up", async () => {
  let alive = true;
  const w = world({ [A]: () => { alive = false; return new Promise(() => {}); }, [G]: ok("g") },
    { [A]: () => { if (!alive) throw new Error("gone"); return new Response("", { status: 200 }); } });
  assert.equal((await handle(call("picture", { draft: D }), env, w.net)).headers.get("x-served-by"), "google");
});
test("a slow call on a living machine is waited for", async () => {
  const w = world({ [A]: async () => { await new Promise((r) => setTimeout(r, 300)); return ok("a")(); }, [G]: ok("g") });
  assert.equal((await handle(call("picture", { draft: D }), env, w.net)).headers.get("x-served-by"), "linux");
});
test("Google without a free copy: back to Linux", async () => {
  const w = world({ [A]: marked("busy"), [G]: () => new Response("Rate exceeded.", { status: 429 }) });
  assert.equal((await handle(call("build", { draft: D, ops: [{}] }), env, w.net)).headers.get("x-served-by"), "linux");
});
test("nobody there", async () => {
  const w = world({ [G]: () => { throw new Error("no"); } }, { [A]: () => new Response("", { status: 503 }) });
  const r = await handle(call("about"), env, w.net);
  assert.equal((await r.json()).result.structuredContent.refused, "busy");
});
test("one draft stays on one machine, new models are spread", () => {
  const many = [A, B, "https://c"];
  assert.deepEqual(inOrder(many, D), inOrder([...many].reverse(), D));
  const first = {};
  for (let i = 0; i < 3000; i++) { const f = inOrder(many, null)[0]; first[f] = (first[f] || 0) + 1; }
  for (const m of many) assert.ok(first[m] > 800, JSON.stringify(first));
});
test("what may be repeated", () => {
  const bytes = (x) => new TextEncoder().encode(JSON.stringify(x));
  assert.equal(read(bytes([{}])).mayRepeat, false);
  assert.equal(read(bytes({ method: "tools/call", params: { name: "new_tool" } })).mayRepeat, false);
  assert.equal(read(bytes({ method: "tools/call", params: { name: "build", arguments: { draft: D, undo: 1 } } })).mayRepeat, false);
  assert.equal(read(bytes({ method: "tools/list", id: 1 })).mayRepeat, true);
});

const settle = () => new Promise((r) => setTimeout(r, 40));
const tallied = async (e) => (await handle(new Request("https://door/tally", { headers: { authorization: `Bearer ${WORD}` } }), e)).json();
test("how calls end is counted by day, Claude's addresses apart, and names nobody", async () => {
  const w = world({ [A]: ok("a"), [G]: ok("g") });
  const e = { ...env, COUNTER: counters(), RULES: store({ address: { minute: 2, day: 100 } }) };
  for (let i = 0; i < 5; i++) await handle(call("about", {}, { "cf-connecting-ip": "160.79.106.7" }), e, w.net);
  for (let i = 0; i < 3; i++) await handle(call("about"), e, w.net);
  await settle();
  const days = await tallied(e);
  assert.deepEqual(Object.values(days), [{ "claude served": 2, "claude refused minute": 3, "others served": 2, "others refused minute": 1 }]);
  assert.ok(!/160\.79|192\.0/.test(JSON.stringify([...e.COUNTER.all.get("tally").storage.kept])));
});
test("the day's and the money's refusals are counted, connecting is not a call", async () => {
  const w = world({ [G]: (h) => new Response(JSON.stringify({ error: { message: "used up" } }), { status: 200, headers: { "content-type": "application/json", "x-not-done": "resting" } }) });
  const e = { ...env, LINUX: "[]", COUNTER: counters(), RULES: store({ address: { minute: 100, day: 1 } }) };
  await handle(call("about"), e, w.net);          // the server says so
  await handle(call("about"), e, w.net);          // the door remembers it
  await settle();
  forget();
  const fine = { ...e, COUNTER: e.COUNTER }, v = world({ [G]: ok("g") });
  await handle(call("about"), fine, v.net);
  await handle(call("about"), fine, v.net);
  await settle();
  const [day] = Object.values(await tallied(e));
  assert.deepEqual(day, { "others refused money": 2, "others served": 1, "others refused day": 1 });
});
test("the tally needs the password, also with the door open, and its failure stops no call", async () => {
  const e = { ...env, OPEN: "yes", COUNTER: counters() }, w = world({ [A]: ok("a"), [G]: ok("g") });
  assert.equal((await handle(new Request("https://door/tally"), e)).status, 401);
  const real = e.COUNTER.get;
  e.COUNTER = { ...e.COUNTER, get: (n) => (n === "tally" ? { fetch: async () => { throw new Error("down"); } } : real(n)) };
  assert.equal((await handle(call("about"), e, w.net)).status, 200);
  await settle();
});
