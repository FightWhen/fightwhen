// FightWhen "Who wins?" vote counter.
// GET  /counts?fids=id1,id2   -> {"id1": {"a": 12, "b": 7}, ...}
// POST /pick {fid, side, device} -> {"ok": true, "counts": {"a": .., "b": ..}}
//
// Honest-count rules:
// - one pick per fight per device (a fan can change their pick until the fight starts)
// - at most RATE picks per hour from one connection, so nobody can stuff the count
// - voting closes when the fight starts; fights must exist in FightWhen's own schedule
// - no names, emails or raw IP addresses are stored (connections are kept only as a salted hash)

const RATE = 40;
const FIGHTS_URL = "https://fightwhen.com/data/fights.json";
const ORIGINS = ["https://fightwhen.com", "https://www.fightwhen.com", "http://localhost:8765"];

let fightsCache = { at: 0, byId: {} };

function cors(req) {
  const o = req.headers.get("Origin") || "";
  return {
    "Access-Control-Allow-Origin": ORIGINS.includes(o) ? o : ORIGINS[0],
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
    "Vary": "Origin",
  };
}

function json(req, data, status = 200, extra = {}) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json", ...cors(req), ...extra },
  });
}

async function fights(env) {
  if (Date.now() - fightsCache.at < 10 * 60 * 1000) return fightsCache.byId;
  const r = await fetch(env.FIGHTS_URL || FIGHTS_URL, { cf: { cacheTtl: 600 } });
  if (!r.ok) return fightsCache.byId;
  const byId = {};
  for (const f of await r.json()) byId[f.id] = f;
  fightsCache = { at: Date.now(), byId };
  return byId;
}

function startsAt(f) {
  // Exact time when known; for date-only cards, voting closes at noon UTC on fight day.
  return Date.parse(f.utc || `${f.d}T12:00:00Z`);
}

async function salt(env) {
  const row = await env.DB.prepare("SELECT v FROM meta WHERE k = 'salt'").first();
  if (row) return row.v;
  const v = crypto.randomUUID() + crypto.randomUUID();
  await env.DB.prepare("INSERT OR IGNORE INTO meta (k, v) VALUES ('salt', ?)").bind(v).run();
  return (await env.DB.prepare("SELECT v FROM meta WHERE k = 'salt'").first()).v;
}

async function sha(text) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(buf)].map(b => b.toString(16).padStart(2, "0")).join("");
}

async function counts(env, fids) {
  const out = {};
  for (const fid of fids) out[fid] = { a: 0, b: 0 };
  if (!fids.length) return out;
  const q = `SELECT fid, side, COUNT(*) AS n FROM picks WHERE fid IN (${fids.map(() => "?").join(",")}) GROUP BY fid, side`;
  const { results } = await env.DB.prepare(q).bind(...fids).all();
  for (const r of results) if (out[r.fid] && (r.side === "a" || r.side === "b")) out[r.fid][r.side] = r.n;
  return out;
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (req.method === "OPTIONS") return new Response(null, { headers: cors(req) });

    if (req.method === "GET" && url.pathname === "/counts") {
      const fids = (url.searchParams.get("fids") || "").split(",").filter(Boolean).slice(0, 40);
      return json(req, await counts(env, fids), 200, { "Cache-Control": "public, max-age=30" });
    }

    if (req.method === "POST" && url.pathname === "/pick") {
      let body;
      try { body = await req.json(); } catch { return json(req, { error: "bad request" }, 400); }
      const { fid, side, device } = body || {};
      if (typeof fid !== "string" || !["a", "b"].includes(side) || typeof device !== "string" || !/^[\w-]{16,64}$/.test(device))
        return json(req, { error: "bad request" }, 400);

      const f = (await fights(env))[fid];
      if (!f) return json(req, { error: "unknown fight" }, 404);
      if (Date.now() >= startsAt(f)) return json(req, { error: "picks are closed" }, 409);

      // Rate limit per connection (hashed, never stored raw).
      const ip = req.headers.get("CF-Connecting-IP") || "local";
      const hour = Math.floor(Date.now() / 3600000);
      const key = await sha(`${await salt(env)}|${ip}|${hour}`);
      await env.DB.prepare("INSERT INTO hits (k, hour, n) VALUES (?, ?, 1) ON CONFLICT(k) DO UPDATE SET n = n + 1")
        .bind(key, hour).run();
      const hit = await env.DB.prepare("SELECT n FROM hits WHERE k = ?").bind(key).first();
      if (hit && hit.n > RATE) return json(req, { error: "too many picks, try later" }, 429);
      await env.DB.prepare("DELETE FROM hits WHERE hour < ?").bind(hour - 2).run();

      const dev = await sha(`${await salt(env)}|dev|${device}`);
      await env.DB.prepare(
        "INSERT INTO picks (fid, device, side, ts) VALUES (?, ?, ?, ?) ON CONFLICT(fid, device) DO UPDATE SET side = excluded.side, ts = excluded.ts"
      ).bind(fid, dev, side, Date.now()).run();
      return json(req, { ok: true, counts: (await counts(env, [fid]))[fid] });
    }

    return json(req, { error: "not found" }, 404);
  },
};
