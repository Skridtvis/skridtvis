import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { beforeEach, test } from "node:test";
import { forget, handle } from "./door.js";
import { counters, store } from "./fakes.js";
import { count, forgetRules, network, rules, tidy, USUAL, who } from "./limits.js";

const G = "https://g", KEY = "a-products-key", hash = (t) => createHash("sha256").update(t).digest("hex");
const RULES = { address: { minute: 5, day: 8 }, others_minute: 3, products: { shop: { key_sha256: hash(KEY), minute: 2, day: 3, all_day: null } } };
let env, sent, answer;
const net = async (url, o = {}) => {
  sent.push(new Headers(o.headers));
  return answer();
};
const good = () => Response.json({ jsonrpc: "2.0", id: 5, result: { content: [{ type: "text", text: "fine" }], isError: false } });
beforeEach(() => {
  forget(); forgetRules(); sent = []; answer = good;
  env = { OPEN: "yes", LINUX: "[]", GOOGLE: G, SERVER_WORD: "inner", TALLY_EVERY_MS: "5", CALLER_SALT: "salt", COUNTER: counters(), RULES: store(RULES) };
});
const ask = async (headers = {}, message = { method: "tools/call", params: { name: "about", arguments: {} } }) => {
  const r = await handle(new Request("https://door/mcp", { method: "POST", headers: { "cf-connecting-ip": "192.0.2.1", ...headers },
    body: JSON.stringify(Array.isArray(message) ? message : { jsonrpc: "2.0", id: 5, ...message }) }), env, net);
  return { status: r.status, retry: r.headers.get("retry-after"), ...(await r.json()) };
};
const refusal = (r) => r.result?.structuredContent?.refused;
const calls = async (n, h) => { const out = []; for (let i = 0; i < n; i++) out.push(refusal(await ask(h)) ?? "ok"); return out; };
const later = (ms) => { const real = Date.now; Date.now = () => real() + ms; return () => { Date.now = real; }; };

test("over the minute: told how long to wait, and others go on", async () => {
  assert.deepEqual(await calls(6), ["ok", "ok", "ok", "ok", "ok", "busy"]);
  const r = await ask();
  assert.equal(r.status, 200);
  assert.ok(r.result.isError);
  const s = r.result.structuredContent.retry_after_seconds;
  assert.ok(s >= 55 && s <= 60 && r.result.content[0].text.includes(`in ${s} seconds`) && r.result.content[0].text.includes("is busy") && r.retry === String(s));
  assert.deepEqual(await calls(2, { "cf-connecting-ip": "192.0.2.2" }), ["ok", "ok"]);
  assert.equal(sent.length, 7);                                  // a refused call never reaches the server
});
test("the minute passes, the day does not; refused calls are not counted", async () => {
  await calls(7);
  const undo = later(61_000);
  try {
    assert.deepEqual(await calls(4), ["ok", "ok", "ok", "caller_day"]);
    const r = await ask();
    assert.match(r.result.structuredContent.opens_at, /T00:00:00\.000Z$/);
    assert.match(r.result.content[0].text, /^Your calls for the day are used up: 8 a day.*UTC/);
  } finally { undo(); }
});
test("a new day begins at nothing", async () => {
  await calls(5);
  const undo = later(86_400_000);
  try { assert.deepEqual(await calls(5), Array(5).fill("ok")); } finally { undo(); }
});
test("a product: each visitor counts alone, its address does not count", async () => {
  const h = (v) => ({ "x-hands-key": KEY, "x-hands-visitor": v });
  assert.deepEqual(await calls(3, h("visitor-1")), ["ok", "ok", "busy"]);
  assert.deepEqual(await calls(2, h("visitor-2")), ["ok", "ok"]);
  assert.deepEqual(await calls(5), Array(5).fill("ok"));
  assert.equal(sent[0].get("x-hands-key"), null);                // the key and the number stay at the door
  assert.equal(sent[0].get("x-hands-visitor"), null);
});
test("a product's own cap, when it has one", async () => {
  env.RULES.rules = tidy({ ...RULES, products: { shop: { ...RULES.products.shop, all_day: 2 } } });
  const h = (v) => ({ "x-hands-key": KEY, "x-hands-visitor": v });
  assert.deepEqual([...await calls(1, h("visitor-1")), ...await calls(1, h("visitor-2")), ...await calls(1, h("visitor-3"))], ["ok", "ok", "total"]);
});
test("a wrong key or no visitor number is said, not counted as an address", async () => {
  assert.equal((await ask({ "x-hands-key": "guess" })).status, 401);
  assert.equal((await ask({ "x-hands-key": KEY })).status, 401);
  assert.equal(sent.length, 0);
});
test("the money is used up: said with its end, not asked again for a minute, not counted", async () => {
  const opens = Math.floor(Date.now() / 1000) + 7200;
  answer = () => new Response(JSON.stringify({ jsonrpc: "2.0", id: 5, error: { code: -32000, message: "The money for today is used up." } }),
    { headers: { "content-type": "application/json", "x-not-done": "resting", "x-opens-at": String(opens) } });
  const r = await ask();
  assert.equal(refusal(r), "total");
  assert.equal(r.result.content[0].text, "The money for today is used up.");
  assert.equal(new Date(r.result.structuredContent.opens_at).getTime(), opens * 1000);
  assert.deepEqual(await calls(3, { "cf-connecting-ip": "192.0.2.9" }), ["total", "total", "total"]);
  assert.equal(sent.length, 1);
  answer = good;
  const undo = later(61_000);
  try { assert.deepEqual(await calls(5), Array(5).fill("ok")); } finally { undo(); }
});
test("busy at the server does not cost a call of the day", async () => {
  answer = () => new Response(JSON.stringify({ id: 5, result: { content: [{ type: "text", text: "The server is busy." }] } }),
    { headers: { "content-type": "application/json", "x-not-done": "busy" } });
  assert.deepEqual(await calls(4), Array(4).fill("busy"));
  const undo = later(61_000);
  answer = good;
  try { assert.deepEqual(await calls(5), Array(5).fill("ok")); } finally { undo(); }
  assert.equal(sent.length, 9);                                  // one server: asked once each, no second try
});
test("several messages in one request are refused: they would count as one", async () => {
  assert.equal((await ask({}, [{ id: 1, method: "tools/call" }, { id: 2, method: "tools/call" }])).status, 400);
});
test("connecting and listing has a limit of its own and costs no call", async () => {
  const list = { method: "tools/list" };
  for (let i = 0; i < 3; i++) assert.equal((await ask({}, list)).status, 200);
  const r = await ask({}, list);
  assert.equal(r.status, 429);
  assert.equal(r.error.data.refused, "busy");
  assert.deepEqual(await calls(5), Array(5).fill("ok"));
});
test("when nothing can be counted, nothing is done", async () => {
  env.COUNTER = { idFromName: (n) => n, get: () => ({ fetch: async () => { throw new Error("down"); } }) };
  assert.equal(refusal(await ask()), "busy");
  delete env.CALLER_SALT;
  assert.equal(refusal(await ask()), "busy");
  assert.equal(sent.length, 0);
});
test("the server sees the door's own word and a number for the caller, never the address", async () => {
  await ask({ authorization: "Bearer something of the caller", "x-caller": "forged" });
  assert.equal(sent[0].get("authorization"), "Bearer inner");
  assert.match(sent[0].get("x-caller"), /^[0-9a-f]{16}$/);
  assert.ok(![...sent[0]].join().includes("192.0.2.1"));
});
test("without OPEN it is closed", async () => {
  delete env.OPEN;
  assert.equal((await ask()).status, 401);
});
test("nothing kept names the address, and it is wiped", async () => {
  await calls(2);
  const kept = [...env.COUNTER.all].map(([n, c]) => n + JSON.stringify([...c.storage.kept])).join();
  assert.ok(!kept.includes("192.0.2"));
  const [, one] = [...env.COUNTER.all].find(([n]) => n !== "watch");
  assert.ok(one.storage.at > Date.now() && one.storage.at < Date.now() + 86_400_000 + 600_000);
  await one.counter.alarm();
  assert.equal(one.storage.kept.size, 0);
});
test("numbers change without a new door, and bad ones do no harm", async () => {
  assert.equal((await rules(env)).address.day, 8);
  env.RULES.rules = { address: { minute: "many", day: 9 }, products: { bad: { key_sha256: "short" } } };
  assert.equal((await rules(env)).address.day, 8);                       // known for half a minute
  const r = await rules(env, Date.now() + 31_000);
  assert.deepEqual([r.address.day, r.address.minute, Object.keys(r.products).length], [9, USUAL.address.minute, 0]);
});
test("IPv6: one home is one caller", async () => {
  assert.equal(network("2001:db8:1:2:aaaa::1"), network("2001:0db8:1:2::9"));
  assert.notEqual(network("2001:db8:1:2::1"), network("2001:db8:1:3::1"));
  assert.equal(network("::ffff:192.0.2.1"), "192.0.2.1");
  const w = (a) => who(new Request("https://d", { headers: { "cf-connecting-ip": a } }), env, tidy(RULES));
  assert.equal((await w("2001:db8::1")).caller, (await w("2001:db8::2")).caller);
});
test("the minute slides", () => {
  let s = { used: 0, recent: [] };
  for (const t of [0, 10_000, 20_000]) s = count(s, t, 3, 100).state;
  assert.equal(count(s, 30_000, 3, 100).wait, 30);
  assert.equal(count(s, 60_000, 3, 100).no, undefined);
});
test("health: the last real call decides, after a quiet hour a server is asked", async () => {
  const health = async () => (await handle(new Request("https://door/health"), env, net)).status;
  assert.equal(await health(), 200);
  await new Promise((r) => setTimeout(r, 5));                     // or good and bad carry the same millisecond
  answer = () => { throw new Error("gone"); };
  await ask();
  await new Promise((r) => setTimeout(r, 10));
  assert.equal(await health(), 503);
  const undo = later(121_000);                                   // it is back, and nobody has called: seen after two minutes
  const before = sent.length;
  answer = () => (sent.length < before + 2 ? new Response("", { status: 503 }) : good());      // just woken: the second call finds it
  try { assert.equal(await health(), 200); assert.equal(sent.length, before + 2); assert.equal(await health(), 200); assert.equal(sent.length, before + 2); } finally { undo(); }
});
test("health: out of money is not out of order", async () => {
  answer = () => Response.json({ id: 1, result: { isError: true, content: [{ type: "text", text: "The server has used up its money for today, so it takes no new work." }] } });
  assert.equal((await handle(new Request("https://door/health"), env, net)).status, 200);
});

test("which addresses are Anthropic's, to the edges of the ranges", async () => {
  const { isClaude } = await import("./limits.js");
  for (const a of ["160.79.104.0", "160.79.111.255", "153.61.208.0", "153.61.223.255"]) assert.equal(isClaude(a), true, a);
  for (const a of ["160.79.103.255", "160.79.112.0", "153.61.207.255", "153.61.224.0", "2001:db8:1:2", "1.2.3", ""]) assert.equal(isClaude(a), false, a);
});
test("the tally keeps 40 days", async () => {
  const { ask } = await import("./limits.js"), { counters } = await import("./fakes.js");
  const e = { COUNTER: counters() };
  for (let i = 0; i < 45; i++) await ask(e, "tally", { what: "tally", add: { "others served": 1 }, now: i * 86_400_000 });
  const days = Object.keys(await ask(e, "tally", { what: "tallied" }));
  assert.deepEqual([days.length, days[0]], [40, "1970-01-06"]);
});
