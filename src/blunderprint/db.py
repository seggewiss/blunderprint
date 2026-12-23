"""SQLite storage: games, analysed moves, drill cards, training log, plan."""
from __future__ import annotations

import datetime as dt
import os
import shutil
import sqlite3
import sys
import time
import uuid
from pathlib import Path

APP_NAME = "Blunderprint"
LEGACY_APP_NAME = "ChessTrainer"  # the app's name before it was published; its data folder is imported once
DB_FILE = "trainer.db"


def package_dir() -> Path:
    return Path(__file__).resolve().parent


def app_dir() -> Path:
    """The folder that holds the package: the portable app's root, or `src` in a source checkout."""
    return package_dir().parent


def asset(name: str) -> Path:
    return package_dir() / "assets" / name


def engine_dirs() -> list[Path]:
    """Where a bundled or downloaded Stockfish may live, most specific first."""
    return [app_dir() / "engines", app_dir().parent / "engines", data_dir() / "engines"]


def _base_data_dir() -> Path:
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


_data_dir: Path | None = None


def data_dir() -> Path:
    global _data_dir
    env = os.environ.get("BLUNDERPRINT_DATA")
    if env:
        p = Path(env)
        p.mkdir(parents=True, exist_ok=True)
        return p
    if _data_dir is None:
        p = _base_data_dir() / APP_NAME
        p.mkdir(parents=True, exist_ok=True)
        import_legacy_data(_base_data_dir() / LEGACY_APP_NAME, p)
        _data_dir = p
    return _data_dir


def import_legacy_data(old: Path, new: Path) -> bool:
    """Copy the data of a Chess Trainer installation into a new, empty Blunderprint data folder.

    The old folder is left as it was, so an old copy of the app keeps working. The database is copied with
    SQLite's backup API, which includes changes still waiting in the write-ahead log.
    """
    old_db, new_db = old / DB_FILE, new / DB_FILE
    if new_db.exists() or not old_db.is_file():
        return False
    src = sqlite3.connect(f"file:{old_db}?mode=ro", uri=True, timeout=30)
    dst = sqlite3.connect(new_db)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
    if (old / "engines").is_dir() and not (new / "engines").exists():
        shutil.copytree(old / "engines", new / "engines")
    return True


def db_path() -> Path:
    return data_dir() / DB_FILE


SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS games (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    hash         TEXT UNIQUE NOT NULL,
    source       TEXT,
    url          TEXT,
    date         TEXT,
    end_time     TEXT,
    white        TEXT,
    black        TEXT,
    user_color   TEXT,
    result       TEXT,
    user_result  TEXT,
    user_elo     INTEGER,
    opp_elo      INTEGER,
    opponent     TEXT,
    time_control TEXT,
    time_class   TEXT,
    eco          TEXT,
    opening      TEXT,
    termination  TEXT,
    plies        INTEGER,
    pgn          TEXT NOT NULL,
    imported_at  TEXT,
    analyzed     INTEGER DEFAULT 0,
    depth        INTEGER,
    accuracy     REAL,
    acpl         REAL,
    n_inacc      INTEGER,
    n_mistakes   INTEGER,
    n_blunders   INTEGER,
    notes        TEXT
);
CREATE INDEX IF NOT EXISTS games_date ON games(date, end_time);
CREATE TABLE IF NOT EXISTS moves (
    game_id     INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    ply         INTEGER NOT NULL,
    color       TEXT,
    san         TEXT,
    uci         TEXT,
    fen_before  TEXT,
    eval_before INTEGER,
    eval_after  INTEGER,
    win_before  REAL,
    win_after   REAL,
    best_uci    TEXT,
    best_san    TEXT,
    best_line   TEXT,
    reply_line  TEXT,
    win_drop    REAL,
    cp_loss     INTEGER,
    accuracy    REAL,
    judgement   TEXT,
    clock       REAL,
    phase       TEXT,
    category    TEXT,
    tags        TEXT,
    user_category TEXT,
    PRIMARY KEY (game_id, ply)
);
CREATE TABLE IF NOT EXISTS drill (
    game_id   INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    ply       INTEGER NOT NULL,
    due       TEXT,
    interval  INTEGER DEFAULT 0,
    attempts  INTEGER DEFAULT 0,
    successes INTEGER DEFAULT 0,
    last_seen TEXT,
    PRIMARY KEY (game_id, ply)
);
-- A drill card's human-best move (human.py) for one Maia level; uci NULL: only an engine finds the fix
CREATE TABLE IF NOT EXISTS drill_human (
    game_id    INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    ply        INTEGER NOT NULL,
    level      INTEGER NOT NULL,
    uci        TEXT,
    san        TEXT,
    line       TEXT,
    cp         INTEGER,
    game_cp    INTEGER,
    p          REAL,
    considered TEXT,
    PRIMARY KEY (game_id, ply)
);
CREATE TABLE IF NOT EXISTS training_log (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    date      TEXT NOT NULL,
    area      TEXT NOT NULL,
    minutes   INTEGER NOT NULL,
    task      TEXT,
    note      TEXT,
    plan_task INTEGER
);
CREATE INDEX IF NOT EXISTS log_date ON training_log(date);
CREATE TABLE IF NOT EXISTS plan_tasks (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    weekday INTEGER NOT NULL,
    sort    INTEGER NOT NULL,
    area    TEXT NOT NULL,
    minutes INTEGER NOT NULL,
    title   TEXT NOT NULL,
    detail  TEXT
);
CREATE TABLE IF NOT EXISTS milestones (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    phase     INTEGER NOT NULL,
    sort      INTEGER NOT NULL,
    title     TEXT NOT NULL,
    done      INTEGER DEFAULT 0,
    done_date TEXT
);
CREATE TABLE IF NOT EXISTS coach_reviews (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    created        TEXT NOT NULL,
    model          TEXT,
    games_analysed INTEGER,
    review         TEXT NOT NULL,
    applied        TEXT,
    cost           REAL
);
CREATE TABLE IF NOT EXISTS coach_chats (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    started  TEXT NOT NULL,
    snapshot TEXT NOT NULL,
    messages TEXT NOT NULL,
    cost     REAL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS puzzles (
    id       TEXT PRIMARY KEY,
    fen      TEXT NOT NULL,
    moves    TEXT NOT NULL,
    setup    INTEGER DEFAULT 1,
    rating   INTEGER,
    themes   TEXT,
    url      TEXT,
    game_url TEXT,
    added    TEXT
);
CREATE TABLE IF NOT EXISTS puzzle_attempts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    puzzle_id    TEXT NOT NULL,
    date         TEXT NOT NULL,
    time         TEXT,
    angle        TEXT,
    win          INTEGER NOT NULL,
    rated        INTEGER DEFAULT 0,
    seconds      REAL,
    source       TEXT,
    synced       INTEGER,
    rating_diff  INTEGER,
    rating_after INTEGER
);
CREATE INDEX IF NOT EXISTS puzzle_attempts_date ON puzzle_attempts(date);
CREATE TABLE IF NOT EXISTS resources (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    sort     INTEGER NOT NULL,
    title    TEXT NOT NULL,
    author   TEXT,
    kind     TEXT NOT NULL,
    status   TEXT NOT NULL,
    progress TEXT
);
CREATE TABLE IF NOT EXISTS puzzle_drill (
    puzzle_id TEXT PRIMARY KEY REFERENCES puzzles(id) ON DELETE CASCADE,
    due       TEXT,
    interval  INTEGER DEFAULT 0,
    attempts  INTEGER DEFAULT 0,
    successes INTEGER DEFAULT 0,
    last_seen TEXT
);
-- Every answer in the Drill (srs.py). The log is the record of what happened; the due date, interval, stability and
-- difficulty on drill and puzzle_drill are a cache worked out from it. A game card is named by the game's hash and
-- the ply rather than its row id, so the log still fits when the game is imported again or on another device.
CREATE TABLE IF NOT EXISTS drill_reviews (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    uid        TEXT UNIQUE NOT NULL,
    kind       TEXT NOT NULL,
    game_hash  TEXT,
    ply        INTEGER,
    puzzle_id  TEXT,
    at         TEXT NOT NULL,
    grade      INTEGER NOT NULL,
    auto       INTEGER NOT NULL DEFAULT 1,
    hints      INTEGER NOT NULL DEFAULT 0,
    seconds    REAL,
    elapsed    INTEGER,
    interval   INTEGER,
    stability  REAL,
    difficulty REAL,
    prev       TEXT
);
CREATE INDEX IF NOT EXISTS drill_reviews_at ON drill_reviews(at);
-- Exercise books (books.py): a book's pages and their exercises. Rows point at each other by uid, not by row id.
CREATE TABLE IF NOT EXISTS books (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    uid     TEXT UNIQUE NOT NULL,
    name    TEXT NOT NULL,
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS book_pages (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    uid       TEXT UNIQUE NOT NULL,
    book_uid  TEXT NOT NULL,
    number    INTEGER NOT NULL,
    task      TEXT NOT NULL DEFAULT 'find',   -- 'find' | 'other' | 'positions'
    task_text TEXT,
    saved     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS book_pages_book ON book_pages(book_uid, number);
CREATE TABLE IF NOT EXISTS book_exercises (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    uid      TEXT UNIQUE NOT NULL,
    page_uid TEXT NOT NULL,
    number   INTEGER NOT NULL,
    fen      TEXT NOT NULL,
    solution TEXT NOT NULL DEFAULT '',       -- uci, '' until judged
    status   TEXT NOT NULL DEFAULT 'open',   -- open, solved, missed, sound, right, wrong, skipped
    answered TEXT,
    tried    TEXT
);
CREATE INDEX IF NOT EXISTS book_exercises_page ON book_exercises(page_uid, number);
-- Answers on positions of your own games outside the Drill (own.py). A game is named by its hash, as in drill_reviews.
CREATE TABLE IF NOT EXISTS own_attempts (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    uid       TEXT UNIQUE,
    kind      TEXT NOT NULL,                 -- 'playout' | 'hanging' | 'spot'
    game_hash TEXT NOT NULL,
    ply       INTEGER NOT NULL,
    date      TEXT NOT NULL,
    time      TEXT,
    success   INTEGER,                       -- NULL: not finished yet
    score     INTEGER,
    total     INTEGER,
    seconds   REAL,
    data      TEXT                           -- json: what was tapped, flagged or played
);
CREATE INDEX IF NOT EXISTS own_attempts_kind ON own_attempts(kind, date);
"""

# Columns added after a table was first released: (table, column, type). _migrate adds the ones a database lacks.
ADDED_COLUMNS = [
    ("drill", "stability", "REAL"),
    ("drill", "difficulty", "REAL"),
    ("drill", "suspended", "TEXT"),        # NULL: in the drill; else why it's out ('not human', 'suspended')
    ("puzzle_drill", "stability", "REAL"),
    ("puzzle_drill", "difficulty", "REAL"),
    ("puzzle_drill", "suspended", "TEXT"),
    ("games", "excluded", "INTEGER"),      # 1: you left the game out of training (scope.py)
    ("games", "origin", "TEXT"),           # chess.com, lichess or otb (scope.origin_of)
    ("games", "clock", "TEXT"),            # the clock as players say it: 15+10 (scope.clock_label)
    # A row's id on every device (docs/sync.md); set by sync.py once the device syncs, NULL until then
    *((table, "uid", "TEXT") for table in ("training_log", "plan_tasks", "milestones", "resources", "coach_reviews",
                                           "coach_chats", "puzzle_attempts", "endgame_attempts")),
]


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(db_path(), timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    return con


_main: sqlite3.Connection | None = None


def db() -> sqlite3.Connection:
    """Connection for the GUI thread."""
    global _main
    if _main is None:
        _main = connect()
        init(_main)
    return _main


def init(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA)
    from . import plan  # local import: plan imports nothing from db at module level

    if con.execute("SELECT COUNT(*) FROM plan_tasks").fetchone()[0] == 0:
        reset_plan(con)
    if con.execute("SELECT COUNT(*) FROM milestones").fetchone()[0] == 0:
        for phase, items in plan.MILESTONES.items():
            for i, title in enumerate(items):
                con.execute(
                    "INSERT INTO milestones(phase, sort, title) VALUES (?,?,?)",
                    (phase, i, title),
                )
    _migrate(con, plan)
    con.commit()
    from . import sync  # local import: sync imports db
    sync.resume(con)  # while syncing: the change log's triggers for the tables as they are now


def _migrate(con: sqlite3.Connection, plan) -> None:
    """Bring older databases up to date without touching what the player changed themselves."""
    from . import endgames, scope
    endgames.init(con)  # its table first: it gets an added column too
    for table, column, kind in ADDED_COLUMNS:
        if column not in {r[1] for r in con.execute(f"PRAGMA table_info({table})")}:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        if column == "uid":
            con.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS {table}_uid ON {table}(uid)")
    # 1.3: the puzzle tasks now run in the app's Puzzles tab
    con.execute("UPDATE plan_tasks SET detail=? WHERE detail=?", (plan._PUZZLES, plan.PUZZLES_V1))
    con.execute("UPDATE plan_tasks SET title=? WHERE title=? AND detail=?",
                (plan.DRILL_TITLE, plan.DRILL_TITLE_V1, plan.DRILL_V1))
    con.execute("UPDATE plan_tasks SET detail=? WHERE detail=?", (plan._DRILL, plan.DRILL_V1))
    # 1.4: games are played in the app's Play tab
    for old, new in ((plan.PLAY_V1, plan._PLAY), (plan.PLAY_V1 + " " + plan._CLUB, plan._PLAY + " " + plan._CLUB),
                     (plan.ANALYSIS_V1, plan._ANALYSIS)):
        con.execute("UPDATE plan_tasks SET detail=? WHERE detail=?", (new, old))
    # 1.6: endgames are trained in the app's Endgames tab
    con.execute("UPDATE plan_tasks SET detail=? WHERE detail=?", (plan._ENDGAME, plan.ENDGAME_V1))
    for old, new in plan.MILESTONE_RENAMES:
        con.execute("UPDATE milestones SET title=? WHERE title=?", (new, old))
    # Blunderprint 1.0: neutral area names (a player's own task titles and details stay as they wrote them)
    for old, new in plan.LEGACY_AREAS.items():
        con.execute("UPDATE plan_tasks SET area=? WHERE area=?", (new, old))
        con.execute("UPDATE training_log SET area=? WHERE area=?", (new, old))
    scope.backfill(con)  # games imported before origins and clocks were stored
    # 1.3: Yusupov's series goes by colour (1s, then 2s, then 3s), not by title
    for phase, old, new in plan.MILESTONE_FIXES:
        row = con.execute("SELECT id, sort FROM milestones WHERE phase=? AND title=?", (phase, old)).fetchone()
        if row is None:
            continue
        con.execute("UPDATE milestones SET title=? WHERE id=?", (new[0], row["id"]))
        for k, extra in enumerate(new[1:], start=1):
            at = row["sort"] + k
            con.execute("UPDATE milestones SET sort=sort+1 WHERE phase=? AND sort>=?", (phase, at))
            con.execute("INSERT INTO milestones(phase, sort, title) VALUES (?,?,?)", (phase, at, extra))


def reset_plan(con: sqlite3.Connection) -> None:
    from . import plan

    con.execute("DELETE FROM plan_tasks")
    for weekday, tasks in plan.DEFAULT_WEEK.items():
        for i, (area, minutes, title, detail) in enumerate(tasks):
            con.execute(
                "INSERT INTO plan_tasks(weekday, sort, area, minutes, title, detail) VALUES (?,?,?,?,?,?)",
                (weekday, i, area, minutes, title, detail),
            )
    con.commit()


# ---------------------------------------------------------------- settings

DEFAULTS = {
    "usernames": "",
    "chesscom_user": "",
    "lichess_user": "",
    "engine_path": "",
    "depth": "16",
    "movetime": "1.0",
    "threads": "",
    "auto_analyze": "1",
    "human_level": "auto",  # the drill's solutions: a Maia level (1100..1900), or auto = your rating + 200
    "sync_months": "3",
    "sync_on_start": "0",       # Sync games when the app starts
    "use_chesscom": "1",        # sources on in Settings (scope.py); off: not synced, games hidden
    "use_lichess": "1",
    "use_otb": "1",
    "coach_auto": "0",  # opt-in: an automatic review spends the player's API credit or Claude plan usage
    "drill_retention": "0.9",   # the chance you still know a card when it comes back (srs.py)
    "drill_daily_limit": "30",  # most drill cards on one day; 0 = no limit
    "week_goal": "",            # minutes per week; empty = what the weekly plan adds up to
    "backup_keep": "14",        # daily backups kept (backup.py)
    "keep_awake": "1",          # Settings › Screen lock: keep the screen on while the app is open (awake.py)
}


def get(key: str, con: sqlite3.Connection | None = None) -> str:
    con = con or db()
    row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    if row is None or row[0] is None:
        if key == "coach_about":
            from .coach import ABOUT_DEFAULT
            return ABOUT_DEFAULT
        return DEFAULTS.get(key, "")
    return row[0]


def put(key: str, value: str, con: sqlite3.Connection | None = None) -> None:
    con = con or db()
    con.execute(
        "INSERT INTO settings(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )
    con.commit()


def usernames(con: sqlite3.Connection | None = None) -> list[str]:
    names = [n.strip() for n in get("usernames", con).split(",") if n.strip()]
    for k in ("chesscom_user", "lichess_user"):
        v = get(k, con).strip()
        if v and v.lower() not in {n.lower() for n in names}:
            names.append(v)
    return names


def today() -> str:
    return dt.date.today().isoformat()


def take_rows(con: sqlite3.Connection, table: str, where: str, params) -> list[dict]:
    """Copies of rows, so a deletion can be undone with put_rows."""
    return [dict(r) for r in con.execute(f"SELECT * FROM {table} WHERE {where}", tuple(params))]


def put_rows(con: sqlite3.Connection, table: str, rows: list[dict]) -> None:
    for r in rows:
        cols = list(r)
        con.execute(f"INSERT OR REPLACE INTO {table}({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                    [r[c] for c in cols])
    con.commit()


GAME_TABLES = ["games", "moves", "drill", "drill_human"]  # a game and what hangs off it, in insert order


def delete_games(con: sqlite3.Connection, ids: list[int]) -> dict[str, list[dict]]:
    """Delete games with their analysis and drill cards; returns what was deleted, for restore_games."""
    marks = ",".join("?" * len(ids))
    saved = {t: take_rows(con, t, f"{'id' if t == 'games' else 'game_id'} IN ({marks})", ids) for t in GAME_TABLES}
    con.execute(f"DELETE FROM games WHERE id IN ({marks})", ids)
    con.commit()
    return saved


def restore_games(con: sqlite3.Connection, saved: dict[str, list[dict]]) -> None:
    for t in GAME_TABLES:
        put_rows(con, t, saved.get(t, []))


def new_uid() -> str:
    """A UUID version 7: unique on every device, and sorts by creation time (RFC 9562)."""
    ms = int(time.time() * 1000) & ((1 << 48) - 1)
    rand = int.from_bytes(os.urandom(10), "big")
    rand_a, rand_b = (rand >> 68) & 0xFFF, rand & ((1 << 62) - 1)
    value = (ms << 80) | (0x7 << 76) | (rand_a << 64) | (0b10 << 62) | rand_b
    return str(uuid.UUID(int=value))
