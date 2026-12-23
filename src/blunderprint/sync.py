"""Sync with the player's own backend: the change log, a sync round, the inbox of fetched games, the daily copies.

The design is in docs/sync.md. No Qt here: the phone runs this module too.
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
import os
import re
import socket
import sqlite3
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import backup, db, pgnio, secret, srs

API = "v1"
CHUNK = 200            # rows a push carries; the Worker takes at most MAX_PUSH (250)
PAGE = 1000            # rows a pull page asks for
DELETED = "_deleted"   # the column that marks a deleted row on the wire
INBOX = "inbox"        # the backend's table of fetched games

# Settings on this device only (never synced): where the backend is, this device's id and its token, the day of the
# last copy and when the last round finished
ADDRESS, DEVICE, TOKEN, LAST_COPY, LAST_SYNC = "sync_address", "sync_device", "sync_token", "sync_copy_day", "sync_last"

# The settings that describe the player rather than this device. Tokens, keys, paths, engine settings and the
# electronic board stay on each device.
SYNCED_SETTINGS = (
    "usernames", "chesscom_user", "lichess_user", "sync_months", "use_chesscom", "use_lichess", "use_otb", "scope",
    "human_level", "drill_retention", "drill_daily_limit", "week_goal", "coach_about", "phase",
    "puzzle_difficulty", "puzzle_rated", "play_minutes", "play_increment", "play_opponent", "play_friend",
    "play_level", "play_color", "play_rated",
)

GAME_KEY = ("game_id", "ply")  # on the wire: '<game hash>/<ply>'


@dataclass(frozen=True)
class Table:
    name: str
    key: tuple[str, ...]                     # the columns of the row's id on every device
    uid: str | None = None                   # how a new row is named: 'random' or 'milestone' (tables keyed by uid)
    local: frozenset[str] = frozenset({"id"})  # never sent: this device's row ids
    refs: tuple[tuple[str, str], ...] = ()   # (column, table): a local id here, that row's key on the wire
    adopt: bool = False                      # a device joining a library takes the backend's rows, not its own
    only: tuple[str, ...] = ()               # settings: the keys that sync


# Parents before the rows that point at them: rows are applied in this order.
TABLES = (
    Table("settings", ("key",), local=frozenset(), only=SYNCED_SETTINGS),
    Table("games", ("hash",)),
    Table("puzzles", ("id",), local=frozenset()),
    Table("plan_tasks", ("uid",), uid="random", adopt=True),
    Table("milestones", ("uid",), uid="milestone", adopt=True),
    Table("resources", ("uid",), uid="random"),
    Table("coach_reviews", ("uid",), uid="random"),
    Table("coach_chats", ("uid",), uid="random"),
    Table("moves", GAME_KEY, local=frozenset()),
    Table("drill", GAME_KEY, local=frozenset()),
    Table("drill_human", GAME_KEY, local=frozenset()),
    Table("drill_reviews", ("uid",)),
    Table("puzzle_drill", ("puzzle_id",), local=frozenset()),
    Table("puzzle_attempts", ("uid",), uid="random"),
    Table("training_log", ("uid",), uid="random", refs=(("plan_task", "plan_tasks"),)),
    Table("endgame_attempts", ("uid",), uid="random"),
    Table("books", ("uid",), uid="random"),
    Table("book_pages", ("uid",), uid="random"),        # book_uid: the book's uid, as text
    Table("book_exercises", ("uid",), uid="random"),    # page_uid: the page's uid, as text
    Table("own_attempts", ("uid",), uid="random"),      # game_hash: the game's hash, as text
)
BY_NAME = {t.name: t for t in TABLES}

META = """
CREATE TABLE IF NOT EXISTS sync_outbox (
    id    INTEGER PRIMARY KEY AUTOINCREMENT,
    tbl   TEXT NOT NULL,
    key   TEXT NOT NULL,
    cols  TEXT NOT NULL,   -- '*' inserted, '-' deleted, else ',col,col' changed
    stamp INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS sync_meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);
-- Games deleted on purpose: the inbox doesn't bring them back
CREATE TABLE IF NOT EXISTS sync_gone (
    hash TEXT PRIMARY KEY
);
"""

# Milliseconds since 1970, but never less than one more than the newest stamp this device has seen (a hybrid clock)
STAMP = ("MAX(CAST((julianday('now') - 2440587.5) * 86400000 AS INTEGER), "
         "COALESCE((SELECT CAST(value AS INTEGER) FROM sync_meta WHERE key = 'hlc'), 0) + 1)")


class SyncError(Exception):
    """kind: 'offline' (no network here), 'unreachable' (the backend doesn't answer), 'address' (no Blunderprint
    backend there), 'code' (the setup code doesn't work), 'auth' (this device was removed), 'limit' (Cloudflare's
    free daily limit is used up), 'bad' or 'error'."""

    def __init__(self, kind: str, message: str = "") -> None:
        super().__init__(message or kind)
        self.kind = kind


# ------------------------------------------------------------------ the backend

def normalize(address: str) -> str:
    a = address.strip().rstrip("/")
    if a and not a.startswith(("http://", "https://")):
        a = "https://" + a
    return a


def _offline() -> bool:
    """No network on this device at all, rather than a backend that doesn't answer."""
    try:
        socket.getaddrinfo("one.one.one.one", 443)
    except OSError:
        return True
    return False


class Backend:
    """The player's Worker (backend/src/index.ts)."""

    def __init__(self, address: str, token: str = "", timeout: float = 30) -> None:
        self.address = normalize(address)
        self.token = token
        self.timeout = timeout

    def _call(self, method: str, path: str, body: Any = None, raw: bytes | None = None) -> Any:
        headers = {"User-Agent": pgnio.USER_AGENT, "Accept": "application/json"}
        data = raw
        if body is not None:
            data = json.dumps(body, separators=(",", ":")).encode()
            headers["Content-Type"] = "application/json"
        elif raw is not None:
            headers["Content-Type"] = "application/octet-stream"
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        req = urllib.request.Request(f"{self.address}/{API}/{path}", data=data, method=method, headers=headers)
        try:
            with pgnio.urlopen(req, timeout=self.timeout) as resp:
                payload = resp.read()
                kind = resp.headers.get("Content-Type", "")
        except urllib.error.HTTPError as exc:
            raise http_error(exc.code, exc.read()) from exc
        except (urllib.error.URLError, OSError) as exc:
            raise SyncError("offline" if _offline() else "unreachable", str(exc)) from exc
        if "application/json" not in kind:
            return payload
        try:
            return json.loads(payload)
        except ValueError as exc:
            raise SyncError("address", "The answer isn't from a Blunderprint backend.") from exc

    def hello(self) -> dict:
        answer = self._call("GET", "hello")
        if not isinstance(answer, dict) or answer.get("app") != "blunderprint":
            raise SyncError("address", "No Blunderprint backend answers at this address.")
        return answer

    def register(self, code: str, name: str, platform: str) -> dict:
        return self._call("POST", "register", {"code": code, "name": name, "platform": platform})

    def status(self) -> dict:
        return self._call("GET", "status")

    def push(self, rows: list[dict]) -> dict:
        return self._call("POST", "push", {"rows": rows})

    def pull(self, after: int, limit: int = PAGE, count: bool = False) -> dict:
        extra = "&count=1" if count else ""  # the answer then has "total": the rows changed after `after`
        return self._call("GET", f"pull?after={after}&limit={limit}{extra}")

    def fetch(self) -> dict:
        """Ask the backend to fetch new games now."""
        return self._call("POST", "fetch", {})

    def copies(self) -> list[dict]:
        return self._call("GET", "copies")["copies"]

    def put_copy(self, name: str, data: bytes) -> dict:
        return self._call("PUT", f"copies/{name}", raw=data)

    def get_copy(self, name: str) -> bytes:
        return self._call("GET", f"copies/{name}")

    def leave(self) -> None:
        self._call("DELETE", "devices/self")

    def make_code(self) -> dict:
        """A setup code for another device ({"code", "expires"}), made by this connected one."""
        return self._call("POST", "codes", {})

    def devices(self) -> list[dict]:
        return self._call("GET", "devices")["devices"]

    def remove(self, device_id: str) -> None:
        self._call("DELETE", f"devices/{urllib.parse.quote(device_id, safe='')}")


def http_error(status: int, body: bytes) -> SyncError:
    try:
        answer = json.loads(body)
    except ValueError:
        answer = None
    if not isinstance(answer, dict) or "error" not in answer:  # not the Worker speaking
        if status == 429:  # Cloudflare itself: the free plan's requests for today are used up
            return SyncError("limit", "HTTP 429")
        return SyncError("address" if status in (404, 405) else "unreachable", f"HTTP {status}")
    kind = str(answer["error"])
    known = {"auth", "code", "limit", "bad", "error"}
    return SyncError(kind if kind in known else "error", str(answer.get("message") or ""))


# ------------------------------------------------------------------ keys and columns

def _meta(con: sqlite3.Connection, key: str, default: str = "") -> str:
    row = con.execute("SELECT value FROM sync_meta WHERE key=?", (key,)).fetchone()
    return row[0] if row and row[0] is not None else default


def _set_meta(con: sqlite3.Connection, key: str, value: object) -> None:
    con.execute("INSERT INTO sync_meta(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, str(value)))


def _bump_hlc(con: sqlite3.Connection, stamp: int) -> None:
    if stamp > int(_meta(con, "hlc", "0") or 0):
        _set_meta(con, "hlc", stamp)


def _q(column: str) -> str:
    return f'"{column}"'


def data_columns(con: sqlite3.Connection, t: Table) -> list[str]:
    """The columns that travel: all but the key and this device's row ids."""
    return [r[1] for r in con.execute(f"PRAGMA table_info({t.name})") if r[1] not in t.local and r[1] not in t.key]


def _key_sql(t: Table, ref: str) -> str:
    if t.key == GAME_KEY:
        return f"(SELECT hash FROM games WHERE id = {ref}.game_id) || '/' || {ref}.ply"
    return f'{ref}."{t.key[0]}"'


def _uid_sql(t: Table) -> str:
    if t.uid == "milestone":  # the same on every device; a second milestone of the same name gets its row id too
        name = "NEW.phase || ':' || NEW.title"
        return (f"CASE WHEN EXISTS (SELECT 1 FROM milestones m WHERE m.uid = {name}) "
                f"THEN {name} || ':' || NEW.rowid ELSE {name} END")
    return "lower(hex(randomblob(16)))"


def _log_sql(t: Table, key: str, cols: str) -> str:
    return (f"INSERT INTO sync_outbox(tbl, key, cols, stamp) SELECT '{t.name}', k, {cols}, {STAMP} "
            f"FROM (SELECT {key} AS k) WHERE k IS NOT NULL;")


def triggers(con: sqlite3.Connection, t: Table) -> list[str]:
    """The three triggers that write a table's changes to the log."""
    cols = data_columns(con, t)
    only = ", ".join(f"'{k}'" for k in t.only)
    when_new = f"NEW.key IN ({only})" if t.only else ""
    when_old = f"OLD.key IN ({only})" if t.only else ""
    insert = ""
    key_inserted = _key_sql(t, "NEW")
    if t.uid:
        insert = f"UPDATE {t.name} SET uid = {_uid_sql(t)} WHERE rowid = NEW.rowid AND uid IS NULL; "
        key_inserted = f"(SELECT uid FROM {t.name} WHERE rowid = NEW.rowid)"
    insert += _log_sql(t, key_inserted, "'*'")
    changed = " OR ".join(f'OLD."{c}" IS NOT NEW."{c}"' for c in cols)
    listed = " || ".join(f"""(CASE WHEN OLD."{c}" IS NOT NEW."{c}" THEN ',{c}' ELSE '' END)""" for c in cols)
    updated = _log_sql(t, _key_sql(t, "NEW"), listed)
    deleted = _log_sql(t, _key_sql(t, "OLD"), "'-'")
    return [
        f"CREATE TRIGGER sync_{t.name}_ins AFTER INSERT ON {t.name} {'WHEN ' + when_new if when_new else ''} "
        f"BEGIN {insert} END",
        f"CREATE TRIGGER sync_{t.name}_upd AFTER UPDATE OF {', '.join(map(_q, cols))} ON {t.name} "
        f"WHEN {'(' + when_new + ') AND ' if when_new else ''}({changed}) BEGIN {updated} END",
        f"CREATE TRIGGER sync_{t.name}_del AFTER DELETE ON {t.name} {'WHEN ' + when_old if when_old else ''} "
        f"BEGIN {deleted} END",
    ]


def backfill_uids(con: sqlite3.Connection) -> int:
    """Name the rows written while this device wasn't syncing."""
    n = 0
    for t in TABLES:
        if t.uid is None:
            continue
        for row in con.execute(f"SELECT rowid AS rid, * FROM {t.name} WHERE uid IS NULL ORDER BY rowid").fetchall():
            uid = os.urandom(16).hex()
            if t.uid == "milestone":
                uid = f"{row['phase']}:{row['title']}"
                if con.execute("SELECT 1 FROM milestones WHERE uid=?", (uid,)).fetchone():
                    uid += f":{row['rid']}"
            con.execute(f"UPDATE {t.name} SET uid=? WHERE rowid=?", (uid, row["rid"]))
            n += 1
    return n


def install(con: sqlite3.Connection) -> None:
    """Start logging changes: name every row, then (re)create the triggers for the tables as they are now."""
    con.executescript(META)
    backfill_uids(con)
    for t in TABLES:
        for kind in ("ins", "upd", "del"):
            con.execute(f"DROP TRIGGER IF EXISTS sync_{t.name}_{kind}")
        for sql in triggers(con, t):
            con.execute(sql)
    con.commit()


def uninstall(con: sqlite3.Connection) -> None:
    """Stop logging changes and forget where this device stood."""
    for t in TABLES:
        for kind in ("ins", "upd", "del"):
            con.execute(f"DROP TRIGGER IF EXISTS sync_{t.name}_{kind}")
    con.executescript("DROP TABLE IF EXISTS sync_outbox; DROP TABLE IF EXISTS sync_meta; DROP TABLE IF EXISTS sync_gone;")
    con.commit()


def installed(con: sqlite3.Connection) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='trigger' AND name='sync_games_ins'").fetchone() is not None


def _select(t: Table) -> str:
    if t.key == GAME_KEY:
        return f"SELECT x.*, g.hash AS _hash FROM {t.name} x JOIN games g ON g.id = x.game_id"
    return f"SELECT * FROM {t.name} x"


def _where(t: Table, key: str) -> tuple[str, tuple]:
    if t.key == GAME_KEY:
        game, ply = key.rsplit("/", 1)
        return "game_id = (SELECT id FROM games WHERE hash = ?) AND ply = ?", (game, int(ply))
    return f'"{t.key[0]}" = ?', (key,)


def wire_key(t: Table, row: sqlite3.Row) -> str:
    if t.key == GAME_KEY:
        return f"{row['_hash']}/{row['ply']}"
    return str(row[t.key[0]])


def _find(con: sqlite3.Connection, t: Table, key: str) -> sqlite3.Row | None:
    if t.key == GAME_KEY:
        game, ply = key.rsplit("/", 1)
        return con.execute(_select(t) + " WHERE g.hash = ? AND x.ply = ?", (game, int(ply))).fetchone()
    where, params = _where(t, key)
    return con.execute(f"{_select(t)} WHERE {where}", params).fetchone()


def _to_wire(con: sqlite3.Connection, t: Table, col: str, value: object) -> object:
    for ref, table in t.refs:
        if col == ref and value is not None:
            row = con.execute(f"SELECT uid FROM {table} WHERE id=?", (value,)).fetchone()
            return row[0] if row else None
    return value


def _from_wire(con: sqlite3.Connection, t: Table, col: str, value: object) -> object:
    for ref, table in t.refs:
        if col == ref and value is not None:
            row = con.execute(f"SELECT id FROM {table} WHERE uid=?", (value,)).fetchone()
            return row[0] if row else None
    return value


# ------------------------------------------------------------------ what goes out

def _logged(con: sqlite3.Connection, upto: int | None = None) -> dict[tuple[str, str], dict[str, int]]:
    """The log, per row: the newest stamp of each changed column; '*' for every column, DELETED for a delete."""
    sql = "SELECT tbl, key, cols, stamp FROM sync_outbox" + (" WHERE id <= ?" if upto is not None else "") + " ORDER BY id"
    out: dict[tuple[str, str], dict[str, int]] = {}
    for tbl, key, cols, stamp in con.execute(sql, (upto,) if upto is not None else ()):
        stamps = out.setdefault((tbl, key), {})
        names = ["*"] if cols == "*" else [DELETED] if cols == "-" else [c for c in cols.split(",") if c]
        for name in names:
            stamps[name] = max(stamps.get(name, 0), stamp)
    return out


def changes(con: sqlite3.Connection, upto: int) -> list[dict]:
    """The log up to entry `upto`, as rows for the backend: each changed row once, with its values as they are now."""
    cols: dict[str, list[str]] = {}
    out = []
    for (tbl, key), stamps in _logged(con, upto).items():
        t = BY_NAME.get(tbl)
        if t is None:
            continue
        row = _find(con, t, key)
        if row is None:
            out.append({"t": tbl, "k": key, "d": {DELETED: 1}, "s": {DELETED: max(stamps.values())}})
            continue
        if tbl not in cols:
            cols[tbl] = data_columns(con, t)
        d: dict[str, object] = {}
        s: dict[str, int] = {}
        whole = stamps.get("*", 0)
        for c in cols[tbl]:
            stamp = max(stamps.get(c, 0), whole)
            if stamp:
                d[c], s[c] = _to_wire(con, t, c, row[c]), stamp
        if whole:
            d[DELETED], s[DELETED] = 0, whole
        if d:
            out.append({"t": tbl, "k": key, "d": d, "s": s})
    order = {t.name: i for i, t in enumerate(TABLES)}
    out.sort(key=lambda r: order.get(r["t"], len(order)))
    return out


def snapshot(con: sqlite3.Connection, adopting: bool = False) -> list[dict]:
    """Every synced row, stamped 0: wherever the backend already has a value, the backend's stays."""
    out = []
    for t in TABLES:
        if adopting and t.adopt:
            continue
        cols = data_columns(con, t)
        sql = _select(t)
        params: tuple = ()
        if t.only:
            sql += f" WHERE x.key IN ({', '.join('?' * len(t.only))})"
            params = t.only
        for row in con.execute(sql, params).fetchall():
            d = {c: _to_wire(con, t, c, row[c]) for c in cols}
            d[DELETED] = 0
            out.append({"t": t.name, "k": wire_key(t, row), "d": d, "s": dict.fromkeys(d, 0)})
    return out


# ------------------------------------------------------------------ what comes in

@dataclass
class Applied:
    rows: int = 0
    inbox: list[dict] = field(default_factory=list)
    replayed: int = 0


def apply(con: sqlite3.Connection, rows: list[dict], cursor: int | None = None, hlc: int = 0,
          adopting: bool = False) -> Applied:
    """Apply rows from the backend in one transaction. Columns changed here since the last push keep this device's
    value (they go out next round); the log entries the apply itself makes are dropped."""
    out = Applied()
    if con.in_transaction:
        con.commit()
    con.execute("BEGIN IMMEDIATE")
    try:
        mine = _logged(con)      # read under the write lock: nothing changes it meanwhile
        floor = con.execute("SELECT COALESCE(MAX(id), 0) FROM sync_outbox").fetchone()[0]
        by_table: dict[str, list[dict]] = {}
        for r in rows:
            by_table.setdefault(r["t"], []).append(r)
        out.inbox = by_table.pop(INBOX, [])
        replay: set[tuple[str, object]] = set()
        for t in TABLES:
            cols = set(data_columns(con, t))
            got = set()
            for r in by_table.get(t.name, []):
                got.add(r["k"])
                out.rows += _apply_row(con, t, r, cols, mine.get((t.name, r["k"]), {}), replay)
            if adopting and t.adopt and got:
                for row in con.execute(_select(t)).fetchall():
                    if wire_key(t, row) not in got:
                        where, params = _where(t, wire_key(t, row))
                        con.execute(f"DELETE FROM {t.name} WHERE {where}", params)
        con.execute("DELETE FROM sync_outbox WHERE id > ?", (floor,))
        if cursor is not None:
            _set_meta(con, "cursor", cursor)
        _bump_hlc(con, hlc)
        for kind, key in replay:  # after the cut: the worked-out schedules go out next round
            srs.replay(con, kind, key)
        out.replayed = len(replay)
        con.commit()
    except BaseException:
        con.rollback()
        raise
    return out


def _apply_row(con: sqlite3.Connection, t: Table, r: dict, cols: set[str], mine: dict[str, int],
               replay: set[tuple[str, object]]) -> int:
    key, data = r["k"], r.get("d") or {}
    if (t.only and key not in t.only) or "*" in mine or DELETED in mine:
        return 0  # a key that doesn't sync, or a row inserted or deleted here since the push: that goes out first
    where, params = _where(t, key)
    exists = con.execute(f"SELECT 1 FROM {t.name} WHERE {where}", params).fetchone() is not None
    if data.get(DELETED):
        if t.name == "games":
            con.execute("INSERT OR IGNORE INTO sync_gone(hash) VALUES (?)", (key,))
        if exists:
            con.execute(f"DELETE FROM {t.name} WHERE {where}", params)
            return 1
        return 0
    values = {c: _from_wire(con, t, c, v) for c, v in data.items() if c in cols and c not in mine}
    if exists:
        if not values:
            return 0
        con.execute(f"UPDATE {t.name} SET {', '.join(f'{_q(c)} = ?' for c in values)} WHERE {where}",
                    (*values.values(), *params))
        return 1
    if t.key == GAME_KEY:
        game, ply = key.rsplit("/", 1)
        found = con.execute("SELECT id FROM games WHERE hash=?", (game,)).fetchone()
        if found is None:
            return 0  # its game isn't here (deleted, or never arrived): nothing to hang it on
        values.update(game_id=found[0], ply=int(ply))
    else:
        values[t.key[0]] = key
    if t.name == "drill_reviews":
        _note_late_answer(con, values, replay)
    try:
        con.execute(f"INSERT INTO {t.name}({', '.join(map(_q, values))}) VALUES ({', '.join('?' * len(values))})",
                    tuple(values.values()))
    except sqlite3.IntegrityError:
        return 0  # an incomplete row (from a newer or older app version): the next full row brings it
    return 1


def _note_late_answer(con: sqlite3.Connection, review: dict, replay: set[tuple[str, object]]) -> None:
    """An answer older than one this device has for the same card: the card's schedule must be worked out again."""
    if review.get("kind") == "puzzle":
        later = con.execute("SELECT 1 FROM drill_reviews WHERE kind='puzzle' AND puzzle_id=? AND at >= ?",
                            (review.get("puzzle_id"), review.get("at"))).fetchone()
        if later:
            replay.add(("puzzle", review.get("puzzle_id")))
        return
    later = con.execute("SELECT 1 FROM drill_reviews WHERE kind='game' AND game_hash=? AND ply=? AND at >= ?",
                        (review.get("game_hash"), review.get("ply"), review.get("at"))).fetchone()
    game = con.execute("SELECT id FROM games WHERE hash=?", (review.get("game_hash"),)).fetchone()
    if later and game:
        replay.add(("game", (game[0], review.get("ply"))))


def import_inbox(con: sqlite3.Connection, items: Iterable[dict]) -> list[int]:
    """Import the games the backend fetched, as Sync games does; not those deleted on purpose. Returns new game ids."""
    return _import_inbox(con, items)[0]


def _import_inbox(con: sqlite3.Connection, items: Iterable[dict]) -> tuple[list[int], int]:
    """The new game ids, and how many of the games were here already."""
    names = db.usernames(con)
    gone = {r[0] for r in con.execute("SELECT hash FROM sync_gone")}
    new: list[int] = []
    known = 0
    for item in items:
        d = item.get("d") or {}
        if d.get(DELETED) or not d.get("pgn"):
            continue
        parsed = pgnio.read_games(d["pgn"])
        if not parsed or parsed[0].headers.get("Variant", "Standard") != "Standard":
            continue
        user = d.get("user") or ""
        rec = pgnio.record(parsed[0], names + ([user] if user else []), d.get("source") or "pgn", url=d.get("url"),
                           time_class=d.get("time_class"))
        if rec["hash"] in gone:
            continue
        gid = pgnio.store(con, rec)
        if gid:
            new.append(gid)
        else:
            known += 1
    con.commit()
    return new, known


# ------------------------------------------------------------------ a round

@dataclass
class Round:
    pushed: int = 0
    pulled: int = 0
    new_games: list[int] = field(default_factory=list)
    known: int = 0  # fetched games that were here already


def pending(con: sqlite3.Connection) -> int:
    """The rows changed on this device that wait to go out (0 while not syncing)."""
    if not installed(con):
        return 0
    return con.execute("SELECT COUNT(*) FROM (SELECT DISTINCT tbl, key FROM sync_outbox)").fetchone()[0]


def run(con: sqlite3.Connection, remote: Backend, progress: Callable[[int, int], None] | None = None,
        pulled: Callable[[int, int], None] | None = None) -> Round:
    """Push this device's changes, pull everyone else's, import new games. Raises SyncError; whatever wasn't sent
    stays in the log for the next round. `pulled` gets the rows pulled so far and the rows to pull in all (the first
    page asks the backend to count them)."""
    out = Round()
    first, adopting = _meta(con, "full") == "1", _meta(con, "join") == "1"
    # The first round sends the library at stamp 0, then what changed since connecting at its real time
    out.pushed = _push(con, remote, snapshot(con, adopting) if first else [], progress)
    _set_meta(con, "full", 0)
    con.commit()

    after = int(_meta(con, "cursor", "0") or 0)
    rows: list[dict] = []
    hlc, total, counted = 0, 0, False
    while True:
        ask_count = pulled is not None and not counted
        page = remote.pull(after, count=True) if ask_count else remote.pull(after)
        if ask_count:
            total, counted = int(page.get("total") or 0), True
        rows += page.get("rows") or []
        after = max(after, int(page.get("last") or 0))
        hlc = max(hlc, int(page.get("hlc") or 0))
        if pulled is not None:
            pulled(len(rows), max(total, len(rows)))
        if not page.get("more"):
            break
    out.pulled = len(rows)
    applied = apply(con, rows, after, hlc, adopting)
    if adopting:
        _set_meta(con, "join", 0)
        con.commit()
    if applied.replayed:  # schedules worked out again from answers that met: out now, not in five minutes
        out.pushed += _push(con, remote)
    out.new_games, out.known = _import_inbox(con, applied.inbox)
    db.put(LAST_SYNC, dt.datetime.now().isoformat(timespec="seconds"), con)
    return out


def _push(con: sqlite3.Connection, remote: Backend, first: list[dict] | None = None,
          progress: Callable[[int, int], None] | None = None) -> int:
    """Send `first`, then the log; drop the log entries sent. Returns the rows sent."""
    upto = con.execute("SELECT COALESCE(MAX(id), 0) FROM sync_outbox").fetchone()[0]
    rows = (first or []) + changes(con, upto)
    for i in range(0, len(rows), CHUNK):
        remote.push(rows[i:i + CHUNK])
        if progress:
            progress(min(i + CHUNK, len(rows)), len(rows))
    con.execute("DELETE FROM sync_outbox WHERE id <= ?", (upto,))
    _bump_hlc(con, max((s for r in rows for s in r["s"].values()), default=0))
    con.commit()
    return len(rows)


# ------------------------------------------------------------------ connecting

JOIN_LINK = "blunderprint://join"  # what a device's QR code carries: the backend's address and a setup code


def clean_code(code: str) -> str:
    return code.strip().replace("-", "").replace(" ", "").upper()


def shown_code(code: str) -> str:
    """'ABCD2345' as it's written down: 'ABCD-2345'."""
    c = clean_code(code)
    return f"{c[:4]}-{c[4:]}" if len(c) == 8 else c


def join_link(address: str, code: str) -> str:
    return f"{JOIN_LINK}?address={urllib.parse.quote(normalize(address), safe='')}&code={clean_code(code)}"


def parse_join_link(text: str) -> tuple[str, str] | None:
    """What the phone scanned: (address, setup code) from a join link, or None for anything else."""
    try:
        link = urllib.parse.urlparse(text.strip())
        if link.scheme != "blunderprint" or link.netloc != "join":
            return None
        query = urllib.parse.parse_qs(link.query)
        address = normalize((query.get("address") or [""])[0])
        code = clean_code((query.get("code") or [""])[0])
    except Exception:
        return None
    if not address.startswith(("http://", "https://")) or not re.fullmatch(r"[A-Z0-9]{8}", code):
        return None
    return address, code


def platform_name() -> str:
    if os.name == "nt":
        return "Windows"
    return {"darwin": "macOS"}.get(sys.platform, sys.platform.capitalize())


def connected(con: sqlite3.Connection) -> bool:
    return bool(db.get(TOKEN, con))


def backend(con: sqlite3.Connection) -> Backend | None:
    """The backend this device syncs with, or None."""
    token = db.get(TOKEN, con)
    if not token:
        return None
    return Backend(db.get(ADDRESS, con), secret.unprotect(token))


def connect(con: sqlite3.Connection, address: str, code: str, name: str | None = None,
            platform: str | None = None, make: Callable[[str], Backend] | None = None) -> Backend:
    """Register this device with a setup code and start logging changes. The first round then sends the library."""
    remote = (make or Backend)(normalize(address))
    remote.hello()
    answer = remote.register(clean_code(code), name or socket.gethostname(), platform or platform_name())
    remote.token = answer["token"]
    library = bool(remote.status().get("library"))
    install(con)
    _set_meta(con, "cursor", 0)
    _set_meta(con, "full", 1)
    _set_meta(con, "join", int(library))  # a library is there already: take its plan instead of adding ours
    db.put(ADDRESS, remote.address, con)
    db.put(DEVICE, answer["device"], con)
    db.put(TOKEN, secret.protect(remote.token), con)
    return remote


def resume(con: sqlite3.Connection) -> None:
    """At start, while connected: the triggers again, for tables an update may have changed."""
    if connected(con):
        install(con)


def disconnect(con: sqlite3.Connection, remote: Backend | None = None) -> None:
    """Stop syncing on this device. Its token stops working; the backend keeps the library."""
    remote = remote or backend(con)
    if remote is not None:
        try:
            remote.leave()
        except SyncError:
            pass  # offline or already removed: the token is forgotten here either way
    uninstall(con)
    db.put(TOKEN, "", con)
    db.put(DEVICE, "", con)


# ------------------------------------------------------------------ restoring a backup while syncing

@dataclass
class Kept:
    """What a restore keeps of this device's sync: who it is to the backend, the newest stamp it has seen, and the ids
    its rows have (a backup made before this device synced has none)."""
    settings: dict[str, str]
    hlc: int
    uids: dict[str, dict[int, str]]


def keep_for_restore(con: sqlite3.Connection) -> Kept | None:
    """Before Restore a backup: what after_restore needs. None while not syncing."""
    if not connected(con):
        return None
    settings = {k: db.get(k, con) for k in (ADDRESS, DEVICE, TOKEN, LAST_COPY, LAST_SYNC)}
    uids = {t.name: {r[0]: r[1] for r in con.execute(f"SELECT rowid, uid FROM {t.name} WHERE uid IS NOT NULL")}
            for t in TABLES if t.uid}
    return Kept(settings, int(_meta(con, "hlc", "0") or 0), uids)


def after_restore(con: sqlite3.Connection, kept: Kept) -> int:
    """After a backup replaced the database: this device stays connected, and every row of the backup goes out as the
    newest change, so the backup's values win on every device. Rows added after the backup stay: the next round pulls
    everything again and brings them back. Returns the rows waiting to go out."""
    for key, value in kept.settings.items():
        db.put(key, value, con)
    con.executescript(META)
    for table, ids in kept.uids.items():  # the backup's rows keep the ids the backend knows them by
        taken = {r[0] for r in con.execute(f"SELECT uid FROM {table} WHERE uid IS NOT NULL")}
        for rowid, uid in ids.items():
            if uid not in taken and con.execute(f"UPDATE {table} SET uid=? WHERE rowid=? AND uid IS NULL",
                                                (uid, rowid)).rowcount:
                taken.add(uid)
    install(con)  # names the rows still without an id, and the triggers for the tables as they are now
    con.execute("DELETE FROM sync_outbox")
    hlc = max(kept.hlc, int(_meta(con, "hlc", "0") or 0))
    for key, value in (("cursor", 0), ("full", 0), ("join", 0), ("hlc", hlc)):
        _set_meta(con, key, value)
    stamp = max(int(dt.datetime.now().timestamp() * 1000), hlc + 1)
    con.executemany("INSERT INTO sync_outbox(tbl, key, cols, stamp) VALUES (?, ?, '*', ?)",
                    [(r["t"], r["k"], stamp) for r in snapshot(con)])
    con.commit()
    return pending(con)


# ------------------------------------------------------------------ the daily copy

def copy_due(con: sqlite3.Connection, today: dt.date | None = None) -> bool:
    return db.get(LAST_COPY, con) != (today or dt.date.today()).isoformat()


def make_copy(con: sqlite3.Connection) -> bytes:
    """The database as a gzipped file, read with SQLite's backup API while the app keeps running. A copy may be up to
    25 MB (Cloudflare KV's largest value); a library compresses to about a third."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "copy.db"
        dst = sqlite3.connect(path)
        try:
            con.backup(dst)
        finally:
            dst.close()
        return gzip.compress(path.read_bytes(), mtime=0)


def upload_copy(con: sqlite3.Connection, remote: Backend, today: dt.date | None = None) -> str:
    day = today or dt.date.today()
    name = f"{day.isoformat()}.db.gz"
    remote.put_copy(name, make_copy(con))
    db.put(LAST_COPY, day.isoformat(), con)
    return name


def download_copy(remote: Backend, copy: dict, where: Path | None = None) -> Path:
    """Save a copy in the backups folder, named like a backup from when it was made, so Restore a backup lists it."""
    where = where or backup.folder()
    made = dt.datetime.fromisoformat(str(copy["uploaded"]).replace("Z", "+00:00")).astimezone().replace(tzinfo=None)
    path = where / f"{backup.PREFIX}{made:%Y-%m-%d_%H%M%S}{backup.SUFFIX}"
    while path.exists():
        made += dt.timedelta(seconds=1)
        path = where / f"{backup.PREFIX}{made:%Y-%m-%d_%H%M%S}{backup.SUFFIX}"
    path.write_bytes(gzip.decompress(remote.get_copy(copy["name"])))
    return path
