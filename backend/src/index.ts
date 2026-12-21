// Blunderprint's sync backend: a Cloudflare Worker with a D1 database and a KV namespace in the player's own
// account. The API and the merge rule are in docs/sync.md.

import { fetchGames, LICHESS_PAUSE } from "./games.ts";
import { type Change, merge, newest, type Rank, type Stored } from "./merge.ts";

interface Env {
  DB: D1Database;
  COPIES: KVNamespace;
}

// Only the default export may leave this file: workerd takes every named export of it for an entry point.
const VERSION = 1;
const MAX_PUSH = 250; // rows a push may carry (sync.CHUNK sends 200)
const MAX_BODY = 5 * 1024 * 1024;
const MAX_COPY = 25 * 1024 * 1024; // KV's largest value
const PAGE = 1000;
const KEEP_COPIES = 14;
const HOUR = 3_600_000;
const DAY = 24 * HOUR;
const INBOX_DAYS = 60;
const BAD_CODES_A_DAY = 20;
const COPY_NAME = /^\d{4}-\d{2}-\d{2}\.db\.gz$/;
const TABLE_NAME = /^[a-z_]{1,40}$/;
const KEYS_A_QUERY = 90; // D1 binds at most 100 values a query
const OPEN_CODES = 5; // setup codes not used yet, at most
const CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"; // no 0/O or 1/I to mix up (backend/setup.mjs uses the same)
const SEEN_EVERY = 5 * 60_000; // how stale a device's "seen" may get (each update is a row written)

class Fail extends Error {
  status: number;
  kind: string;

  constructor(status: number, kind: string, message: string) {
    super(message);
    this.status = status;
    this.kind = kind;
  }
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json; charset=utf-8" } });
}

function day(now: number): string {
  return new Date(now).toISOString().slice(0, 10);
}

async function sha256(text: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function randomText(bytes: number, alphabet = ""): string {
  const raw = crypto.getRandomValues(new Uint8Array(bytes));
  if (alphabet) return [...raw].map((b) => alphabet[b % alphabet.length]).join("");
  return [...raw].map((b) => b.toString(16).padStart(2, "0")).join("");
}

async function readJson(request: Request): Promise<Record<string, unknown>> {
  if (Number(request.headers.get("Content-Length") ?? 0) > MAX_BODY) throw new Fail(413, "bad", "The request is too big.");
  try {
    const body: unknown = await request.json();
    if (body && typeof body === "object" && !Array.isArray(body)) return body as Record<string, unknown>;
  } catch {
    // falls through
  }
  throw new Fail(400, "bad", "The request isn't valid JSON.");
}

const setMeta = "INSERT INTO meta(key, value) VALUES (?1, ?2) ON CONFLICT(key) DO UPDATE SET value = excluded.value";
const addMeta = "INSERT INTO meta(key, value) VALUES (?1, ?2) "
  + "ON CONFLICT(key) DO UPDATE SET value = CAST(value AS INTEGER) + CAST(excluded.value AS INTEGER)";
const maxMeta = "INSERT INTO meta(key, value) VALUES (?1, ?2) "
  + "ON CONFLICT(key) DO UPDATE SET value = MAX(CAST(value AS INTEGER), CAST(excluded.value AS INTEGER))";

// ------------------------------------------------------------------ devices

interface Device {
  id: string;
  seen: number;
}

async function signedIn(request: Request, env: Env, now: number): Promise<Device> {
  const auth = request.headers.get("Authorization") ?? "";
  const token = auth.startsWith("Bearer ") ? auth.slice(7).trim() : "";
  if (!token) throw new Fail(401, "auth", "This device isn't connected to your backend.");
  const found = await env.DB.prepare("SELECT id, seen FROM devices WHERE token = ?").bind(await sha256(token))
    .first<Device>();
  if (!found) throw new Fail(401, "auth", "This device was removed from your backend. Connect it again with a new setup code.");
  if (now - found.seen > SEEN_EVERY) await env.DB.prepare("UPDATE devices SET seen = ? WHERE id = ?").bind(now, found.id).run();
  return found;
}

async function register(request: Request, env: Env, now: number): Promise<Response> {
  const body = await readJson(request);
  const code = String(body.code ?? "").toUpperCase().replace(/[^A-Z0-9]/g, "");
  const bad = await env.DB.prepare("SELECT value FROM meta WHERE key = ?").bind(`bad:${day(now)}`).first<{ value: string }>();
  if (Number(bad?.value ?? 0) >= BAD_CODES_A_DAY) {
    throw new Fail(403, "code", "Too many wrong setup codes today. Make a new one tomorrow.");
  }
  const hash = await sha256(code);
  const found = await env.DB.prepare("SELECT expires FROM codes WHERE hash = ?").bind(hash).first<{ expires: number }>();
  if (!code || !found || found.expires < now) {
    await env.DB.prepare(addMeta).bind(`bad:${day(now)}`, "1").run();
    throw new Fail(403, "code", "This setup code doesn't work: it's mistyped, or it was used already.");
  }
  const id = randomText(8);
  const token = randomText(32);
  await env.DB.batch([
    env.DB.prepare("DELETE FROM codes WHERE hash = ?").bind(hash),
    env.DB.prepare("INSERT INTO devices(id, name, platform, token, created, seen) VALUES (?, ?, ?, ?, ?, ?)")
      .bind(id, String(body.name ?? "A device").slice(0, 60), String(body.platform ?? "").slice(0, 30), await sha256(token),
        now, now),
  ]);
  return json({ device: id, token });
}

async function makeCode(env: Env, now: number): Promise<Response> {
  const open = await env.DB.prepare("SELECT COUNT(*) AS n FROM codes WHERE expires >= ?").bind(now).first<{ n: number }>();
  if (Number(open?.n ?? 0) >= OPEN_CODES) {
    throw new Fail(403, "code", `${OPEN_CODES} setup codes wait to be used already. Use one of them, or try again tomorrow.`);
  }
  const code = randomText(8, CODE_ALPHABET); // 256 is a multiple of 32: every letter is as likely
  await env.DB.prepare("INSERT INTO codes(hash, expires) VALUES (?, ?)").bind(await sha256(code), now + DAY).run();
  return json({ code, expires: now + DAY });
}

async function deviceList(env: Env, me: Device): Promise<Record<string, unknown>[]> {
  const found = await env.DB.prepare("SELECT id, name, platform, created, seen FROM devices ORDER BY created").all<{ id: string }>();
  return found.results.map((d) => ({ ...d, you: d.id === me.id }));
}

// ------------------------------------------------------------------ rows

interface Pushed extends Change {
  t: string;
  k: string;
}

function valid(row: unknown): row is Pushed {
  if (!row || typeof row !== "object") return false;
  const r = row as Record<string, unknown>;
  const stamps = r.s ?? {};
  return typeof r.t === "string" && TABLE_NAME.test(r.t) && r.t !== "inbox"
    && typeof r.k === "string" && r.k.length > 0 && r.k.length <= 1000
    && !!r.d && typeof r.d === "object" && !Array.isArray(r.d)
    && typeof stamps === "object" && !Array.isArray(stamps)
    && Object.values(stamps as Record<string, unknown>).every((v) => Number.isSafeInteger(v) && (v as number) >= 0);
}

async function push(request: Request, env: Env, me: Device, now: number): Promise<Response> {
  const rows = (await readJson(request)).rows;
  if (!Array.isArray(rows) || rows.length > MAX_PUSH || !rows.every(valid)) {
    throw new Fail(400, "bad", `A push carries at most ${MAX_PUSH} rows of {t, k, d, s}.`);
  }
  if (rows.length === 0) return json({ ok: true, changed: 0 });

  const keys = new Map<string, Set<string>>();
  for (const r of rows) (keys.get(r.t) ?? keys.set(r.t, new Set()).get(r.t)!).add(r.k);
  const reads: D1PreparedStatement[] = [];
  for (const [t, set] of keys) {
    const all = [...set];
    for (let i = 0; i < all.length; i += KEYS_A_QUERY) {
      const part = all.slice(i, i + KEYS_A_QUERY);
      reads.push(env.DB.prepare(`SELECT t, k, d, s FROM rows WHERE t = ? AND k IN (${part.map(() => "?").join(", ")})`)
        .bind(t, ...part));
    }
  }
  const stored = new Map<string, Stored>();
  for (const result of await env.DB.batch<{ t: string; k: string; d: string; s: string }>(reads)) {
    for (const r of result.results) {
      stored.set(`${r.t}\u0000${r.k}`, { d: JSON.parse(r.d), s: JSON.parse(r.s) as Record<string, Rank> });
    }
  }

  const changed = new Map<string, Pushed>();
  let hlc = 0;
  for (const r of rows) {
    const id = `${r.t}\u0000${r.k}`;
    const { after, changed: did } = merge(stored.get(id) ?? null, r, me.id);
    hlc = Math.max(hlc, newest(r));
    if (did) {
      stored.set(id, after);
      changed.set(id, r);
    }
  }
  const upsert = env.DB.prepare(
    "INSERT INTO rows(t, k, d, s, q) VALUES (?1, ?2, ?3, ?4, (SELECT COALESCE(MAX(q), 0) + 1 FROM rows)) "
      + "ON CONFLICT(t, k) DO UPDATE SET d = excluded.d, s = excluded.s, q = excluded.q",
  );
  const writes = [...changed].map(([id, r]) => {
    const row = stored.get(id)!;
    return upsert.bind(r.t, r.k, JSON.stringify(row.d), JSON.stringify(row.s));
  });
  writes.push(env.DB.prepare(maxMeta).bind("hlc", String(hlc)));
  let written = 0;
  for (const result of await env.DB.batch(writes)) written += result.meta.rows_written ?? 0;
  await env.DB.prepare(addMeta).bind(`written:${day(now)}`, String(written + 1)).run();
  return json({ ok: true, changed: changed.size, hlc });
}

async function pull(url: URL, env: Env): Promise<Response> {
  const after = Math.max(0, Number.parseInt(url.searchParams.get("after") ?? "0", 10) || 0);
  const limit = Math.min(PAGE, Math.max(1, Number.parseInt(url.searchParams.get("limit") ?? String(PAGE), 10) || PAGE));
  const count = url.searchParams.get("count") === "1";
  const statements = [
    env.DB.prepare("SELECT t, k, d, q FROM rows WHERE q > ? ORDER BY q LIMIT ?").bind(after, limit + 1),
    env.DB.prepare("SELECT value FROM meta WHERE key = 'hlc'"),
  ];
  if (count) statements.push(env.DB.prepare("SELECT COUNT(*) AS n FROM rows WHERE q > ?").bind(after));
  const [found, clock, tally] = await env.DB.batch<Record<string, unknown>>(statements);
  const rows = found.results as { t: string; k: string; d: string; q: number }[];
  const page = rows.slice(0, limit);
  const last = page.length ? page[page.length - 1].q : after;
  const hlc = Number((clock.results[0] as { value?: string } | undefined)?.value ?? 0);
  const total = count ? `,"total":${Number((tally.results[0] as { n?: number }).n ?? 0)}` : "";
  // d is JSON already: written into the answer as it is, without parsing it again
  const body = `{"rows":[${page.map((r) => `{"t":${JSON.stringify(r.t)},"k":${JSON.stringify(r.k)},"d":${r.d},"q":${r.q}}`)
    .join(",")}],"last":${last},"more":${rows.length > limit},"hlc":${hlc}${total}}`;
  return new Response(body, { headers: { "Content-Type": "application/json; charset=utf-8" } });
}

// ------------------------------------------------------------------ status, fetch, copies

interface Copy {
  name: string;
  size: number;
  uploaded: string;
}

async function copies(env: Env): Promise<Copy[]> {
  const list = await env.COPIES.list<{ size: number; uploaded: string }>({ prefix: "copy:" });
  return list.keys
    .map((k) => ({ name: k.name.slice(5), size: k.metadata?.size ?? 0, uploaded: k.metadata?.uploaded ?? "" }))
    .sort((a, b) => (a.name < b.name ? 1 : -1));
}

async function status(env: Env, me: Device, now: number): Promise<Response> {
  const [library, meta] = await env.DB.batch<Record<string, unknown>>([
    env.DB.prepare("SELECT 1 AS found FROM rows WHERE t = 'games' LIMIT 1"),
    env.DB.prepare("SELECT key, value FROM meta WHERE key IN (?, 'fetch', 'hlc')").bind(`written:${day(now)}`),
  ]);
  const m = Object.fromEntries((meta.results as { key: string; value: string }[]).map((r) => [r.key, r.value]));
  return json({
    device: me.id,
    devices: await deviceList(env, me),
    library: library.results.length > 0,
    written_today: Number(m[`written:${day(now)}`] ?? 0),
    fetch: m.fetch ? JSON.parse(m.fetch) : null,
    copies: await copies(env),
    hlc: Number(m.hlc ?? 0),
  });
}

async function fetchNow(env: Env, now: number): Promise<Response> {
  const last = await env.DB.prepare("SELECT value FROM meta WHERE key = 'fetch'").first<{ value: string }>();
  const before = last ? JSON.parse(last.value) as { at: number } : null;
  if (before && now - before.at < 20_000) return json(before); // pressed twice: the fetch that just ran
  return json(await fetchGames(env.DB, now));
}

async function putCopy(request: Request, env: Env, name: string, now: number): Promise<Response> {
  if (!COPY_NAME.test(name)) throw new Fail(400, "bad", "A copy is named YYYY-MM-DD.db.gz.");
  const data = await request.arrayBuffer();
  if (data.byteLength === 0 || data.byteLength > MAX_COPY) throw new Fail(413, "bad", "A copy must be 1 byte to 25 MB.");
  await env.COPIES.put(`copy:${name}`, data, { metadata: { size: data.byteLength, uploaded: new Date(now).toISOString() } });
  const all = await copies(env);
  for (const old of all.slice(KEEP_COPIES)) await env.COPIES.delete(`copy:${old.name}`);
  return json({ ok: true, name, size: data.byteLength, kept: Math.min(all.length, KEEP_COPIES) });
}

async function getCopy(env: Env, name: string): Promise<Response> {
  const data = COPY_NAME.test(name) ? await env.COPIES.get(`copy:${name}`, "arrayBuffer") : null;
  if (!data) throw new Fail(404, "bad", "There's no copy of that name.");
  return new Response(data, { headers: { "Content-Type": "application/octet-stream" } });
}

// ------------------------------------------------------------------ the hourly job

async function hourly(env: Env, now: number): Promise<void> {
  await fetchGames(env.DB, now, fetch, [LICHESS_PAUSE]); // nobody waits on this one: worth a minute for Lichess
  if (new Date(now).getUTCHours() !== 3) return;
  const old = day(now - 30 * DAY);
  await env.DB.batch([
    env.DB.prepare("DELETE FROM rows WHERE t = 'inbox' AND json_extract(d, '$.at') < ?").bind(now - INBOX_DAYS * DAY),
    env.DB.prepare("DELETE FROM meta WHERE (key LIKE 'written:%' AND key < ?) OR (key LIKE 'bad:%' AND key < ?)")
      .bind(`written:${old}`, `bad:${old}`),
    env.DB.prepare("DELETE FROM codes WHERE expires < ?").bind(now),
  ]);
}

// ------------------------------------------------------------------ routes

async function route(request: Request, env: Env, now: number): Promise<Response> {
  const url = new URL(request.url);
  const path = url.pathname.replace(/\/+$/, "");
  const method = request.method;
  if (path === "" && method === "GET") {
    return new Response("Blunderprint's sync backend. Connect to it in Blunderprint: Settings › Sync and devices.\n");
  }
  if (path === "/v1/hello" && method === "GET") return json({ app: "blunderprint", version: VERSION });
  if (path === "/v1/register" && method === "POST") return register(request, env, now);
  if (!path.startsWith("/v1/")) throw new Fail(404, "bad", "There's no such request.");

  const me = await signedIn(request, env, now);
  if (path === "/v1/status" && method === "GET") return status(env, me, now);
  if (path === "/v1/push" && method === "POST") return push(request, env, me, now);
  if (path === "/v1/pull" && method === "GET") return pull(url, env);
  if (path === "/v1/fetch" && method === "POST") return fetchNow(env, now);
  if (path === "/v1/copies" && method === "GET") return json({ copies: await copies(env) });
  if (path === "/v1/codes" && method === "POST") return makeCode(env, now);
  const copy = /^\/v1\/copies\/([^/]+)$/.exec(path);
  if (copy && method === "PUT") return putCopy(request, env, copy[1], now);
  if (copy && method === "GET") return getCopy(env, copy[1]);
  if (path === "/v1/devices" && method === "GET") return json({ devices: await deviceList(env, me) });
  const device = /^\/v1\/devices\/([^/]+)$/.exec(path);
  if (device && method === "DELETE") {
    await env.DB.prepare("DELETE FROM devices WHERE id = ?").bind(device[1] === "self" ? me.id : device[1]).run();
    return json({ ok: true });
  }
  throw new Fail(404, "bad", "There's no such request.");
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    try {
      return await route(request, env, Date.now());
    } catch (e) {
      if (e instanceof Fail) return json({ error: e.kind, message: e.message }, e.status);
      const message = e instanceof Error ? e.message : String(e);
      if (/exceeded|limit|quota/i.test(message)) {
        return json({ error: "limit", message: "Cloudflare's free daily limit is used up until midnight UTC." }, 429);
      }
      return json({ error: "error", message }, 500);
    }
  },

  async scheduled(controller: ScheduledController, env: Env, ctx: ExecutionContext): Promise<void> {
    ctx.waitUntil(hourly(env, controller.scheduledTime));
  },
} satisfies ExportedHandler<Env>;
