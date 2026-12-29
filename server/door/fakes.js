// Stand-ins for Cloudflare's two stores, in memory: for the tests and for local.js.
import { Counter } from "./limits.js";

class Storage {
  constructor() { this.kept = new Map(); this.at = null; }
  async get(k) { return structuredClone(this.kept.get(k)); }
  async put(k, v) { this.kept.set(k, structuredClone(v)); }
  async getAlarm() { return this.at; }
  async setAlarm(t) { this.at = t; }
  async deleteAll() { this.kept.clear(); this.at = null; }
}

export function counters() {
  const all = new Map();
  return { all, idFromName: (n) => n, get: (n) => {
    if (!all.has(n)) { const storage = new Storage(); all.set(n, { storage, counter: new Counter({ storage }), line: Promise.resolve() }); }
    const one = all.get(n);
    return { fetch: (url, o) => { const r = one.line.then(() => one.counter.fetch(new Request(url, o))); one.line = r.catch(() => {}); return r; } };
  } };
}

export const store = (rules) => ({ rules, get: async function () { return this.rules; } });
