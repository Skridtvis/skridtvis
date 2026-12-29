// The door on this machine, for tests: PORT, and the settings of door.js in the environment. RULES: the numbers, as JSON.
// The caller's address is this machine's, or what x-test-address says.
import http from "node:http";
import { handle } from "./door.js";
import { counters, store } from "./fakes.js";
const env = { CALLER_SALT: "local", ...process.env, COUNTER: counters(), RULES: store(JSON.parse(process.env.RULES || "null")) };
http.createServer(async (q, a) => {
  const parts = [];
  for await (const p of q) parts.push(p);
  const headers = { ...q.headers, "cf-connecting-ip": q.headers["x-test-address"] || "127.0.0.1" };
  const r = await handle(new Request(`http://door${q.url}`, { method: q.method, headers, body: parts.length ? Buffer.concat(parts) : undefined }), env);
  a.writeHead(r.status, Object.fromEntries(r.headers));
  a.end(Buffer.from(await r.arrayBuffer()));
}).listen(Number(process.env.PORT), "127.0.0.1");
