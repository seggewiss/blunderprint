// New games from Chess.com and Lichess into the inbox (docs/sync.md), fetched the way src/blunderprint/pgnio.py
// fetches them: a game's id is its URL, so a game fetched here and on a device is one game. The PGN is kept as it
// came; the devices import it with pgnio. No chess logic here.

export const USER_AGENT = "Blunderprint-sync/1 (personal training app; +https://github.com/seggewiss/blunderprint)";
const DAY = 86_400_000;
const OVERLAP = 6 * 3_600_000; // a game started before the last fetch and finished after it
const LICHESS_PERFS = "ultraBullet,bullet,blitz,rapid,classical,correspondence";
const BATCH = 200;

export interface Sources {
  chesscom: string;
  lichess: string;
  useChesscom: boolean;
  useLichess: boolean;
  months: number;
}

export interface Fetched {
  key: string;
  source: "chess.com" | "lichess";
  url: string;
  time_class: string | null;
  user: string;
  pgn: string;
}

export interface FetchResult {
  at: number;
  added: number;
  error: string;
}

interface ChessComGame {
  url?: string;
  pgn?: string;
  rules?: string;
  time_class?: string;
  end_time?: number;
}

/** As pgnio.record: the URL without its query and trailing slashes. */
export function normalizeUrl(url: string): string {
  return url.split("?")[0].replace(/\/+$/, "");
}

export function splitPgn(text: string): string[] {
  return text
    .replace(/\r\n/g, "\n")
    .split(/\n\s*\n(?=\[Event )/)
    .map((g) => g.trim())
    .filter((g) => g.startsWith("["));
}

export function header(pgn: string, name: string): string | null {
  const m = new RegExp(`^\\[${name} "([^"]*)"\\]`, "m").exec(pgn);
  return m ? m[1] : null;
}

/** Lichess's game export (application/x-chess-pgn): standard chess only, as pgnio.import_lichess. */
export function lichessGames(text: string, user: string): Fetched[] {
  const out: Fetched[] = [];
  for (const pgn of splitPgn(text)) {
    const site = header(pgn, "Site") ?? "";
    if ((header(pgn, "Variant") ?? "Standard") !== "Standard" || !site.startsWith("http")) continue;
    const url = normalizeUrl(site);
    out.push({ key: url, source: "lichess", url, time_class: null, user, pgn: pgn + "\n" });
  }
  return out;
}

/** The monthly archives (URLs ending in /YYYY/MM) from the month of `since` on. */
export function archivesFrom(archives: string[], since: number): string[] {
  const d = new Date(since);
  const from = d.getUTCFullYear() * 100 + d.getUTCMonth() + 1;
  return archives.filter((a) => {
    const m = /\/(\d{4})\/(\d{2})$/.exec(a);
    return m !== null && Number(m[1]) * 100 + Number(m[2]) >= from;
  });
}

/** A Chess.com monthly archive: chess games (no variants) that ended after `since`, as pgnio.fetch_chesscom. */
export function chesscomGames(archive: { games?: ChessComGame[] }, user: string, since: number): Fetched[] {
  const out: Fetched[] = [];
  for (const g of archive.games ?? []) {
    if (g.rules !== "chess" || !g.pgn || !g.url || (g.end_time ?? 0) * 1000 < since) continue;
    const url = normalizeUrl(g.url);
    out.push({ key: url, source: "chess.com", url, time_class: g.time_class ?? null, user, pgn: g.pgn });
  }
  return out;
}

/** The player's sources, from the settings the devices sync. */
export async function sources(db: D1Database): Promise<Sources> {
  const keys = ["chesscom_user", "lichess_user", "use_chesscom", "use_lichess", "sync_months"];
  const { results } = await db
    .prepare(`SELECT k, d FROM rows WHERE t = 'settings' AND k IN (${keys.map(() => "?").join(", ")})`)
    .bind(...keys)
    .all<{ k: string; d: string }>();
  const v: Record<string, string> = {};
  for (const r of results) {
    const d = JSON.parse(r.d) as { value?: unknown; _deleted?: number };
    if (!d._deleted && d.value !== null && d.value !== undefined) v[r.k] = String(d.value);
  }
  const months = Number.parseInt(v.sync_months ?? "3", 10);
  return {
    chesscom: (v.chesscom_user ?? "").trim(),
    lichess: (v.lichess_user ?? "").trim(),
    useChesscom: v.use_chesscom !== "0",
    useLichess: v.use_lichess !== "0",
    months: Number.isFinite(months) && months > 0 ? Math.min(months, 24) : 3,
  };
}

type Get = (url: string, init?: RequestInit) => Promise<Response>;

/** Lichess runs two game downloads at a time per IP address, and a Worker shares its address with other people's
 * Workers: a 429 from Lichess is mostly someone else's download. Lichess asks for a full minute before the next try. */
export const LICHESS_PAUSE = 61_000;

const wait = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

/** GET that answers or throws the reason in words. After a 429, each pause in `pauses` buys one more try. */
export async function getOk(get: Get, url: string, accept: string, pauses: readonly number[] = [],
  sleep: (ms: number) => Promise<void> = wait): Promise<Response> {
  for (let tries = 0; ; tries++) {
    const res = await get(url, { headers: { Accept: accept, "User-Agent": USER_AGENT } });
    if (res.status === 429 && tries < pauses.length) {
      await res.body?.cancel();
      await sleep(pauses[tries]);
      continue;
    }
    if (res.status === 404) throw new Error("this user wasn't found");
    if (res.status === 429) throw new Error("too many requests; trying again next hour");
    if (!res.ok) throw new Error(`answered ${res.status}`);
    return res;
  }
}

/** Fetch both sources and add the new games to the inbox. A source that fails keeps its cursor for next time.
 * lichessPauses: the waits before trying Lichess again after a 429 (the hourly job; Sync games doesn't wait, the
 * device fetches directly instead). */
export async function fetchGames(db: D1Database, now: number = Date.now(), get: Get = fetch,
  lichessPauses: readonly number[] = []): Promise<FetchResult> {
  const src = await sources(db);
  const { results } = await db
    .prepare("SELECT key, value FROM meta WHERE key IN ('fetch:lichess', 'fetch:chesscom')")
    .all<{ key: string; value: string }>();
  const cursor = Object.fromEntries(results.map((r) => [r.key, Number(r.value)]));
  const since = (key: string) => (cursor[key] ? cursor[key] - OVERLAP : now - src.months * 31 * DAY);
  const found: Fetched[] = [];
  const errors: string[] = [];
  const done: string[] = [];

  if (src.useLichess && src.lichess) {
    try {
      const url = `https://lichess.org/api/games/user/${encodeURIComponent(src.lichess)}?since=${since("fetch:lichess")}`
        + `&clocks=true&opening=true&perfType=${LICHESS_PERFS}`;
      const res = await getOk(get, url, "application/x-chess-pgn", lichessPauses);
      found.push(...lichessGames(await res.text(), src.lichess));
      done.push("fetch:lichess");
    } catch (e) {
      errors.push(`Lichess: ${e instanceof Error ? e.message : String(e)}`);
    }
  }
  if (src.useChesscom && src.chesscom) {
    try {
      const user = encodeURIComponent(src.chesscom.toLowerCase());
      const from = since("fetch:chesscom");
      const list = (await (await getOk(get, `https://api.chess.com/pub/player/${user}/games/archives`, "application/json"))
        .json()) as { archives?: string[] };
      for (const archive of archivesFrom(list.archives ?? [], from)) {
        const month = (await (await getOk(get, archive, "application/json")).json()) as { games?: ChessComGame[] };
        found.push(...chesscomGames(month, src.chesscom, from));
      }
      done.push("fetch:chesscom");
    } catch (e) {
      errors.push(`Chess.com: ${e instanceof Error ? e.message : String(e)}`);
    }
  }

  let added = 0;
  const insert = db.prepare(
    "INSERT INTO rows(t, k, d, s, q) VALUES ('inbox', ?1, ?2, ?3, (SELECT COALESCE(MAX(q), 0) + 1 FROM rows)) "
      + "ON CONFLICT(t, k) DO NOTHING",
  );
  for (let i = 0; i < found.length; i += BATCH) {
    const statements = found.slice(i, i + BATCH).map((g) => {
      const d = { source: g.source, url: g.url, time_class: g.time_class, user: g.user, pgn: g.pgn, at: now };
      const s = Object.fromEntries(Object.keys(d).map((c) => [c, [now, "backend"]]));
      return insert.bind(g.key, JSON.stringify(d), JSON.stringify(s));
    });
    for (const r of await db.batch(statements)) added += r.meta.changes ?? 0;
  }
  const result: FetchResult = { at: now, added, error: errors.join(" ") };
  const meta = db.prepare("INSERT INTO meta(key, value) VALUES (?1, ?2) ON CONFLICT(key) DO UPDATE SET value = excluded.value");
  const written = db.prepare("INSERT INTO meta(key, value) VALUES (?1, ?2) "
    + "ON CONFLICT(key) DO UPDATE SET value = CAST(value AS INTEGER) + CAST(excluded.value AS INTEGER)");
  await db.batch([
    ...done.map((k) => meta.bind(k, String(now))),
    meta.bind("fetch", JSON.stringify(result)),
    written.bind(`written:${new Date(now).toISOString().slice(0, 10)}`, String(added + done.length + 1)),
  ]);
  return result;
}
