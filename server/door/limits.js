// Who calls, and how often they may. Every number is in one place: the entry "rules" in the store RULES, read again every
// `REREAD` ms, so a number is changed without a new version of the door. What is missing there is taken from USUAL.
// No address is kept: a caller is a keyed hash that is new every day, and its counter wipes itself when the day is over.

export const USUAL = {
  address: { minute: 60, day: 800 },        // somebody without a key, by internet address
  others_minute: 120,                       // of one caller: everything that is not a tool call (connecting, listing); not counted for the day
  products: {},                             // name: { key_sha256, minute: 10, day: 200, all_day: null }; minute and day are for one visitor of it
};
const VISITOR = { minute: 10, day: 200, all_day: null };
const REREAD = 30_000, DAY = 86_400_000, MINUTE = 60_000, DAYS_KEPT = 40;

const whole = (v, otherwise) => (Number.isInteger(v) && v >= 0 ? v : otherwise);

export function tidy(given) {
  const g = given && typeof given === "object" ? given : {}, products = {};
  for (const [name, p] of Object.entries(g.products ?? {})) {
    if (!/^[0-9a-f]{64}$/.test(p?.key_sha256 ?? "")) continue;      // a product without a proper key does not come in
    products[name] = { key_sha256: p.key_sha256, minute: whole(p.minute, VISITOR.minute), day: whole(p.day, VISITOR.day), all_day: whole(p.all_day, null) };
  }
  return { address: { minute: whole(g.address?.minute, USUAL.address.minute), day: whole(g.address?.day, USUAL.address.day) },
    others_minute: whole(g.others_minute, USUAL.others_minute), products };
}

let last = null;      // {at, rules}: of this copy of the door
export function forgetRules() { last = null; }

export async function rules(env, now = Date.now()) {
  if (last && now - last.at < REREAD) return last.rules;
  try {
    last = { at: now, rules: tidy(await env.RULES.get("rules", "json")) };
  } catch (e) {
    console.error("the rules could not be read", String(e));      // go on with the ones known, else the usual ones
    last = { at: now, rules: last?.rules ?? tidy(null) };
  }
  return last.rules;
}

export function network(address) {
  // an IPv6 user has 2^64 addresses of their own, so the first four groups count; an IPv4 address counts whole
  if (!address.includes(":")) return address;
  if (/^::ffff:\d+\.\d+\.\d+\.\d+$/i.test(address)) return address.slice(7);
  const [front, back] = address.toLowerCase().split("::");
  const a = front ? front.split(":") : [], b = back ? back.split(":") : [];
  const all = back === undefined ? a : [...a, ...Array(Math.max(0, 8 - a.length - b.length)).fill("0"), ...b];
  return all.slice(0, 4).map((x) => x.replace(/^0+(?=.)/, "")).join(":");
}

// Anthropic's own addresses, from which the chats of claude.ai call, all customers together:
// https://platform.claude.com/docs/en/api/ip-addresses
const CLAUDE = [["160.79.104.0", 21], ["153.61.208.0", 20]];
const number = (a) => a.split(".").reduce((n, x) => n * 256 + Number(x), 0);
export const isClaude = (address) => /^\d+(\.\d+){3}$/.test(address)
  && CLAUDE.some(([from, bits]) => Math.floor(number(address) / 2 ** (32 - bits)) === Math.floor(number(from) / 2 ** (32 - bits)));

const hex = (b) => [...new Uint8Array(b)].map((x) => x.toString(16).padStart(2, "0")).join("");
const bytes = (t) => new TextEncoder().encode(t);

async function tag(env, text) {
  const key = await crypto.subtle.importKey("raw", bytes(env.CALLER_SALT), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return hex(await crypto.subtle.sign("HMAC", key, bytes(text)));
}

export async function who(request, env, r, now = Date.now()) {
  // {counts: [[name of the counter, minute, day, what it is]], caller} | {unknown: sentence}
  if (!env.CALLER_SALT) throw new Error("CALLER_SALT is not set");
  const day = new Date(now).toISOString().slice(0, 10), key = request.headers.get("x-hands-key");
  if (key === null) {
    const address = request.headers.get("cf-connecting-ip");
    if (!address) throw new Error("no address came with the request");
    const caller = await tag(env, `${day} address ${network(address)}`);
    return { caller, from: isClaude(network(address)) ? "claude" : "others", counts: [[caller, r.address.minute, r.address.day, "address"]] };
  }
  const hash = hex(await crypto.subtle.digest("SHA-256", bytes(key.trim())));
  const [name, p] = Object.entries(r.products).find(([, x]) => x.key_sha256 === hash) ?? [];
  if (!p) return { unknown: "The key in x-hands-key is not known. Leave the header out to call without a key." };
  const visitor = request.headers.get("x-hands-visitor") ?? "";
  if (!/^[\w-]{8,100}$/.test(visitor)) return { unknown: "With a key, x-hands-visitor must carry the visitor's anonymous number: 8 to 100 letters, digits, - or _." };
  const caller = await tag(env, `${day} visitor ${name} ${visitor}`);
  const counts = [[caller, p.minute, p.day, "visitor"]];
  if (p.all_day !== null) counts.push([await tag(env, `${day} product ${name}`), null, p.all_day, "product"]);
  return { caller, from: "keys", counts };
}

export function count(state, now, minute, day) {
  // The whole rule, on plain data: {used, recent}. A refused call is not counted, neither for the minute nor for the day.
  const recent = state.recent.filter((t) => now - t < MINUTE);
  if (day !== null && state.used >= day) return { state: { ...state, recent }, no: "day", opens: (Math.floor(now / DAY) + 1) * DAY };
  if (minute !== null && recent.length >= minute) {
    const free = minute ? recent[recent.length - minute] + MINUTE : now + MINUTE;
    return { state: { ...state, recent }, no: "minute", wait: Math.max(1, Math.ceil((free - now) / 1000)) };
  }
  return { state: { used: state.used + (day !== null ? 1 : 0), recent: minute !== null ? [...recent, now] : [] } };
}

export class Counter {
  // One for each caller and day (a Durable Object). Its calls come one after the other, so nothing is counted wrong.
  constructor(ctx) { this.store = ctx.storage; }

  async fetch(request) {
    const { what, minute, day, now = Date.now(), at, add } = await request.json();
    if (what === "saw" || what === "health") return Response.json(await this.watch(what, at, now));
    if (what === "tally" || what === "tallied") return Response.json(await this.tally(add, now));
    const kind = what === "others" ? "others" : "calls";
    const state = (await this.store.get(kind)) ?? { used: 0, recent: [] };
    if (what === "back") {
      await this.store.put(kind, { ...state, used: Math.max(0, state.used - 1) });
      return Response.json({});
    }
    if ((await this.store.getAlarm()) === null) await this.store.setAlarm((Math.floor(now / DAY) + 1) * DAY + 5 * MINUTE);
    const { state: next, ...answer } = count(state, now, minute, day);
    if (!answer.no) await this.store.put(kind, next);
    return Response.json(answer);
  }

  async watch(what, at, now) {
    // the one called "watch": when a server last answered, and when none did
    const seen = (await this.store.get("watch")) ?? { good: 0, bad: 0 };
    if (what === "saw") { seen[at] = now; await this.store.put("watch", seen); }
    return seen;
  }

  async tally(add, now) {
    // the one called "tally": how the calls of each day ended, in plain numbers. Nothing in it says who called.
    const days = (await this.store.get("days")) ?? {};
    if (!add) return days;
    const day = (days[new Date(now).toISOString().slice(0, 10)] ??= {});
    for (const [name, n] of Object.entries(add)) day[name] = (day[name] ?? 0) + n;
    for (const old of Object.keys(days).sort().slice(0, -DAYS_KEPT)) delete days[old];
    await this.store.put("days", days);
    return days;
  }

  async alarm() { await this.store.deleteAll(); }
}

export async function ask(env, name, message) {
  const r = await env.COUNTER.get(env.COUNTER.idFromName(name)).fetch("https://counter/", { method: "POST", body: JSON.stringify(message) });
  if (!r.ok) throw new Error(`the counter said ${r.status}`);
  return r.json();
}

export async function take(env, caller, isCall, r) {
  // null: go on. Otherwise what stands in the way.
  if (!isCall) {
    const a = await ask(env, caller.caller, { what: "others", minute: r.others_minute, day: null });
    return a.no ? { ...a, of: "others", most: r.others_minute } : null;
  }
  const done = [];
  for (const [name, minute, day, of] of caller.counts) {
    const a = await ask(env, name, { what: "call", minute, day });
    if (a.no) {
      await Promise.all(done.map((n) => ask(env, n, { what: "back" })));
      return { ...a, of, most: a.no === "day" ? day : minute };
    }
    done.push(name);
  }
  return null;
}

export const giveBack = (env, caller) => Promise.all(caller.counts.map(([name]) => ask(env, name, { what: "back" })));
