"""Sync (docs/sync.md): the change log, rounds between two devices through a stand-in for the Worker, the inbox and
the daily copy."""
from __future__ import annotations

import datetime as dt
import gzip
import json
import sqlite3
from collections.abc import Callable
from pathlib import Path

import pytest

from blunderprint import backup, db, pgnio, secret, srs, sync

CASES = Path(__file__).resolve().parents[1] / "backend" / "test" / "merge-cases.json"
CODE = "ABCD2345"
NAMES = ["me"]


def game_pgn(game_id: str, date: str = "2026.12.20") -> str:
    return f"""[Event "Rated blitz game"]
[Site "https://lichess.org/{game_id}"]
[Date "{date}"]
[White "me"]
[Black "opp"]
[Result "1-0"]
[TimeControl "300+3"]

1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 1-0
"""


def merge(before: dict | None, change: dict, device: str) -> tuple[dict, bool]:
    """The Worker's merge (backend/src/merge.ts): per column, the highest (stamp, device) wins."""
    d = dict(before["d"]) if before else {}
    s = dict(before["s"]) if before else {}
    changed = before is None
    for col, value in change["d"].items():
        rank = [change["s"].get(col, 0), device]
        if col not in s or rank > s[col]:
            d[col], s[col] = value, rank
            changed = True
    return {"d": d, "s": s}, changed


class FakeServer:
    """The Worker's contract, in memory."""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], dict] = {}
        self.seq = 0
        self.hlc = 0
        self.devices: dict[str, str] = {}

    def put(self, table: str, key: str, change: dict, device: str) -> None:
        after, changed = merge(self.rows.get((table, key)), change, device)
        if changed:
            self.seq += 1
            self.rows[(table, key)] = {**after, "q": self.seq}
        self.hlc = max([self.hlc, *change["s"].values()])

    def add_inbox(self, key: str, pgn: str, source: str = "lichess", url: str | None = None) -> None:
        self.put(sync.INBOX, key, {"d": {"source": source, "url": url, "pgn": pgn, "user": "me"}, "s": {}}, "backend")

    def pull(self, after: int, limit: int) -> dict:
        found = sorted((r for r in self.rows.items() if r[1]["q"] > after), key=lambda r: r[1]["q"])
        page = found[:limit]
        rows = [{"t": t, "k": k, "d": r["d"], "q": r["q"]} for (t, k), r in page]
        return {"rows": rows, "last": rows[-1]["q"] if rows else after, "more": len(found) > limit, "hlc": self.hlc}


class FakeRemote(sync.Backend):
    def __init__(self, server: FakeServer, device: str) -> None:
        super().__init__("https://sync.example.workers.dev")
        self.server = server
        self.device = device
        self.before_pull: Callable[[], None] | None = None
        self.pushes: list[list[dict]] = []
        self.left = False

    def hello(self) -> dict:
        return {"app": "blunderprint", "version": 1}

    def register(self, code: str, name: str, platform: str) -> dict:
        if code != CODE:
            raise sync.SyncError("code")
        self.server.devices[self.device] = name
        return {"device": self.device, "token": f"token-{self.device}"}

    def status(self) -> dict:
        return {"library": any(t == "games" for t, _ in self.server.rows)}

    def push(self, rows: list[dict]) -> dict:
        assert len(rows) <= sync.CHUNK
        self.pushes.append(rows)
        for r in rows:
            self.server.put(r["t"], r["k"], r, self.device)
        return {"ok": True}

    def pull(self, after: int, limit: int = sync.PAGE, count: bool = False) -> dict:
        if self.before_pull:
            self.before_pull()
        return self.server.pull(after, limit)

    def leave(self) -> None:
        self.left = True


@pytest.fixture(autouse=True)
def plain_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tokens stored as they are: no DPAPI or keyring in tests."""
    monkeypatch.setattr(secret, "protect", lambda text: "plain:" + text)
    monkeypatch.setattr(secret, "unprotect", lambda token: token.removeprefix("plain:"))


@pytest.fixture
def server() -> FakeServer:
    return FakeServer()


def device(folder: Path, name: str) -> sqlite3.Connection:
    """A device's own database, as the app opens it."""
    con = sqlite3.connect(folder / f"{name}.db")
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    db.init(con)
    return con


def join(con: sqlite3.Connection, server: FakeServer, name: str) -> FakeRemote:
    remote = FakeRemote(server, name)
    sync.connect(con, "sync.example.workers.dev", "abcd-2345", name=name, make=lambda _address: remote)
    return remote


def add_game(con: sqlite3.Connection, game_id: str = "AbCdEf12", cards: tuple[int, ...] = (6,)) -> int:
    new, _, _ = pgnio.import_text(con, game_pgn(game_id), NAMES, source="lichess")
    gid = new[0]
    for ply in range(1, 9):
        con.execute("INSERT INTO moves(game_id, ply, san, judgement) VALUES (?,?,?,?)",
                    (gid, ply, f"m{ply}", "blunder" if ply in cards else None))
    for ply in cards:
        con.execute("INSERT INTO drill(game_id, ply, due) VALUES (?,?,?)", (gid, ply, "2026-12-20"))
    con.execute("UPDATE games SET analyzed=1, depth=16, accuracy=91.5 WHERE id=?", (gid,))
    con.commit()
    return gid


def outbox(con: sqlite3.Connection) -> list[tuple[str, str, str]]:
    return [(r["tbl"], r["key"], r["cols"]) for r in con.execute("SELECT * FROM sync_outbox ORDER BY id")]


def task(con: sqlite3.Connection, uid: str) -> sqlite3.Row:
    return con.execute("SELECT * FROM plan_tasks WHERE uid=?", (uid,)).fetchone()


# ------------------------------------------------------------------ the merge rule and the wire

def test_merge_cases_are_the_workers() -> None:
    for case in json.loads(CASES.read_text(encoding="utf-8"))["cases"]:
        after, changed = merge(case["before"], case["change"], case["device"])
        assert after == case["after"], case["name"]
        assert changed == case["changed"], case["name"]


def test_errors_from_the_backend_have_kinds() -> None:
    assert sync.http_error(401, b'{"error": "auth", "message": "removed"}').kind == "auth"
    assert sync.http_error(403, b'{"error": "code"}').kind == "code"
    assert sync.http_error(429, b'{"error": "limit"}').kind == "limit"
    assert sync.http_error(429, b"<html>Error 1027</html>").kind == "limit"
    assert sync.http_error(404, b"<html>Not found</html>").kind == "address"
    assert sync.http_error(502, b"Bad gateway").kind == "unreachable"
    assert sync.http_error(500, b'{"error": "boom"}').kind == "error"


def test_addresses_are_normalized() -> None:
    assert sync.normalize(" blunderprint-sync.me.workers.dev/ ") == "https://blunderprint-sync.me.workers.dev"
    assert sync.normalize("http://127.0.0.1:8787") == "http://127.0.0.1:8787"


# ------------------------------------------------------------------ the change log

def test_the_new_ids_are_migrated(con: sqlite3.Connection) -> None:
    for table in ("training_log", "plan_tasks", "milestones", "resources", "coach_reviews", "coach_chats",
                  "puzzle_attempts", "endgame_attempts"):
        assert "uid" in {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
        assert con.execute("SELECT 1 FROM sqlite_master WHERE name=?", (f"{table}_uid",)).fetchone()
    assert not sync.installed(con)  # nothing is logged until the device connects


def test_connecting_names_rows_and_logs_changes(tmp_path: Path, server: FakeServer) -> None:
    con = device(tmp_path, "a")
    con.execute("INSERT INTO training_log(date, area, minutes) VALUES ('2026-12-20', 'Tactics', 20)")
    con.commit()
    join(con, server, "aa")
    assert sync.installed(con)
    assert con.execute("SELECT COUNT(*) FROM training_log WHERE uid IS NULL").fetchone()[0] == 0
    assert con.execute("SELECT uid FROM milestones WHERE phase=1 ORDER BY sort").fetchone()[0].startswith("1:")
    assert db.get(sync.TOKEN, con) == "plain:token-aa"

    cur = con.execute("INSERT INTO training_log(date, area, minutes) VALUES ('2026-12-21', 'Drill', 15)")
    uid = con.execute("SELECT uid FROM training_log WHERE id=?", (cur.lastrowid,)).fetchone()[0]
    assert uid and len(uid) == 32
    con.execute("UPDATE training_log SET minutes=25, note='good' WHERE uid=?", (uid,))
    con.execute("UPDATE training_log SET minutes=25 WHERE uid=?", (uid,))  # no change: not logged
    con.execute("DELETE FROM training_log WHERE uid=?", (uid,))
    db.put("lichess_user", "me", con)
    db.put("engine_path", r"C:\engines\sf.exe", con)  # this device's own: not synced
    gid = add_game(con)
    con.commit()
    log = outbox(con)
    assert log[:3] == [("training_log", uid, "*"), ("training_log", uid, ",minutes,note"), ("training_log", uid, "-")]
    assert ("settings", "lichess_user", "*") in log
    assert not [e for e in log if e[1] == "engine_path"]
    url = con.execute("SELECT hash FROM games WHERE id=?", (gid,)).fetchone()[0]
    assert url == "https://lichess.org/AbCdEf12"
    assert ("moves", f"{url}/3", "*") in log
    assert ("drill", f"{url}/6", "*") in log
    stamps = [r[0] for r in con.execute("SELECT stamp FROM sync_outbox")]
    assert stamps == sorted(stamps) and stamps[0] > 1_700_000_000_000


def test_a_wrong_code_changes_nothing(tmp_path: Path, server: FakeServer) -> None:
    con = device(tmp_path, "a")
    remote = FakeRemote(server, "aa")
    with pytest.raises(sync.SyncError) as err:
        sync.connect(con, "sync.example.workers.dev", "WRONG123", make=lambda _address: remote)
    assert err.value.kind == "code"
    assert not sync.installed(con) and not sync.connected(con)


# ------------------------------------------------------------------ two devices

def test_a_second_device_gets_the_library_and_adopts_the_plan(tmp_path: Path, server: FakeServer) -> None:
    a = device(tmp_path, "a")
    ra = join(a, server, "aa")
    gid = add_game(a)
    first_task = a.execute("SELECT id, uid FROM plan_tasks ORDER BY weekday, sort").fetchone()
    a.execute("INSERT INTO training_log(date, area, minutes, task, plan_task) VALUES ('2026-12-20', 'Tactics', 30, "
              "'Puzzles', ?)", (first_task["id"],))
    db.put("lichess_user", "me", a)
    a.commit()
    assert sync.run(a, ra).pushed > 20
    assert a.execute("SELECT COUNT(*) FROM sync_outbox").fetchone()[0] == 0
    assert ("games", "https://lichess.org/AbCdEf12") in server.rows
    assert sync.run(a, ra).pushed == 0  # nothing echoes back

    b = device(tmp_path, "b")
    b_tasks_before = {r[0] for r in b.execute("SELECT uid FROM plan_tasks")}
    rb = join(b, server, "bb")
    assert sync.run(b, rb).new_games == []
    url = a.execute("SELECT hash FROM games WHERE id=?", (gid,)).fetchone()[0]
    game = b.execute("SELECT * FROM games WHERE hash=?", (url,)).fetchone()
    assert game["accuracy"] == 91.5 and game["depth"] == 16
    assert b.execute("SELECT COUNT(*) FROM moves WHERE game_id=?", (game["id"],)).fetchone()[0] == 8
    assert b.execute("SELECT ply FROM drill WHERE game_id=?", (game["id"],)).fetchone()[0] == 6
    a_tasks = {r[0] for r in a.execute("SELECT uid FROM plan_tasks")}
    assert {r[0] for r in b.execute("SELECT uid FROM plan_tasks")} == a_tasks  # the plan once, not twice
    assert not b_tasks_before & a_tasks
    assert b.execute("SELECT COUNT(*) FROM milestones").fetchone()[0] == a.execute(
        "SELECT COUNT(*) FROM milestones").fetchone()[0]
    log = b.execute("SELECT * FROM training_log").fetchone()
    assert log["plan_task"] == b.execute("SELECT id FROM plan_tasks WHERE uid=?", (first_task["uid"],)).fetchone()[0]
    assert db.get("lichess_user", b) == "me"
    assert b.execute("SELECT COUNT(*) FROM sync_outbox").fetchone()[0] == 0
    assert sync.run(b, rb).pushed == 0


def test_changes_to_different_columns_both_apply(tmp_path: Path, server: FakeServer) -> None:
    a, b = device(tmp_path, "a"), device(tmp_path, "b")
    ra = join(a, server, "aa")
    add_game(a)
    sync.run(a, ra)
    rb = join(b, server, "bb")
    sync.run(b, rb)
    uid = a.execute("SELECT uid FROM plan_tasks ORDER BY weekday, sort").fetchone()[0]
    a.execute("UPDATE plan_tasks SET minutes=50 WHERE uid=?", (uid,))
    a.commit()
    b.execute("UPDATE plan_tasks SET title='Calculation' WHERE uid=?", (uid,))
    b.commit()
    for con, remote in ((a, ra), (b, rb), (a, ra)):
        sync.run(con, remote)
    for con in (a, b):
        assert (task(con, uid)["minutes"], task(con, uid)["title"]) == (50, "Calculation")


def test_a_delete_reaches_the_other_device_and_a_game_stays_gone(tmp_path: Path, server: FakeServer) -> None:
    a, b = device(tmp_path, "a"), device(tmp_path, "b")
    ra = join(a, server, "aa")
    gid = add_game(a)
    sync.run(a, ra)
    rb = join(b, server, "bb")
    sync.run(b, rb)
    url = "https://lichess.org/AbCdEf12"
    db.delete_games(a, [gid])
    sync.run(a, ra)
    sync.run(b, rb)
    assert b.execute("SELECT COUNT(*) FROM games").fetchone()[0] == 0
    assert b.execute("SELECT COUNT(*) FROM moves").fetchone()[0] == 0
    server.add_inbox(url, game_pgn("AbCdEf12"))  # the backend brings it again: it stays deleted
    assert sync.run(b, rb).new_games == []
    assert b.execute("SELECT COUNT(*) FROM games").fetchone()[0] == 0


def test_a_change_made_during_a_round_is_kept(tmp_path: Path, server: FakeServer) -> None:
    a, b = device(tmp_path, "a"), device(tmp_path, "b")
    ra = join(a, server, "aa")
    add_game(a)
    sync.run(a, ra)
    rb = join(b, server, "bb")
    sync.run(b, rb)
    uid = a.execute("SELECT uid FROM plan_tasks ORDER BY weekday, sort").fetchone()[0]
    a.execute("UPDATE plan_tasks SET title='From A' WHERE uid=?", (uid,))
    a.commit()
    sync.run(a, ra)

    def edit_on_b() -> None:
        b.execute("UPDATE plan_tasks SET title='From B, later' WHERE uid=?", (uid,))
        b.commit()

    rb.before_pull = edit_on_b
    sync.run(b, rb)
    rb.before_pull = None
    assert task(b, uid)["title"] == "From B, later"
    assert ("plan_tasks", uid, ",title") in outbox(b)
    sync.run(b, rb)
    sync.run(a, ra)
    assert task(a, uid)["title"] == "From B, later"


def test_the_first_upload_keeps_the_backends_values(tmp_path: Path, server: FakeServer) -> None:
    a, b = device(tmp_path, "a"), device(tmp_path, "b")
    ra = join(a, server, "aa")
    add_game(a)
    db.put("lichess_user", "me", a)
    sync.run(a, ra)
    db.put("lichess_user", "someone-else", b)  # before b connects
    db.put("week_goal", "300", b)               # a value the backend doesn't have yet
    rb = join(b, server, "bb")
    sync.run(b, rb)
    assert db.get("lichess_user", b) == "me"
    sync.run(a, ra)
    assert db.get("week_goal", a) == "300"


def test_rows_of_unknown_games_and_tables_are_skipped(tmp_path: Path, server: FakeServer) -> None:
    a = device(tmp_path, "a")
    ra = join(a, server, "aa")
    server.put("moves", "https://lichess.org/unknown/3", {"d": {"san": "e4", "_deleted": 0}, "s": {"san": 5}}, "bb")
    server.put("books", "stappen-1", {"d": {"title": "Stappen 1"}, "s": {"title": 5}}, "bb")
    sync.run(a, ra)
    assert a.execute("SELECT COUNT(*) FROM moves").fetchone()[0] == 0
    assert a.execute("SELECT value FROM sync_meta WHERE key='cursor'").fetchone()[0] == str(server.seq)


def test_pull_pages_follow_each_other(tmp_path: Path, server: FakeServer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sync, "PAGE", 3)
    a, b = device(tmp_path, "a"), device(tmp_path, "b")
    ra = join(a, server, "aa")
    add_game(a)
    sync.run(a, ra)
    rb = join(b, server, "bb")
    rb.pull = lambda after, limit=3: server.pull(after, 3)  # type: ignore[method-assign]
    sync.run(b, rb)
    assert b.execute("SELECT COUNT(*) FROM moves").fetchone()[0] == 8


# ------------------------------------------------------------------ answers from two devices

def test_answers_given_apart_count_in_time_order(tmp_path: Path, server: FakeServer) -> None:
    a, b = device(tmp_path, "a"), device(tmp_path, "b")
    ra = join(a, server, "aa")
    add_game(a)
    sync.run(a, ra)
    rb = join(b, server, "bb")
    sync.run(b, rb)
    url = "https://lichess.org/AbCdEf12"
    ga = a.execute("SELECT id FROM games WHERE hash=?", (url,)).fetchone()[0]
    gb = b.execute("SELECT id FROM games WHERE hash=?", (url,)).fetchone()[0]
    srs.review(b, "game", (gb, 6), srs.AGAIN, at=dt.datetime(2026, 12, 21, 9, 0))   # b, offline, first
    srs.review(a, "game", (ga, 6), srs.GOOD, at=dt.datetime(2026, 12, 22, 9, 0))    # a, a day later
    for con, remote in ((a, ra), (b, rb), (a, ra), (b, rb)):
        sync.run(con, remote)
    cols = "due, interval, attempts, successes, last_seen, stability, difficulty"
    card_a = a.execute(f"SELECT {cols} FROM drill WHERE game_id=? AND ply=6", (ga,)).fetchone()
    card_b = b.execute(f"SELECT {cols} FROM drill WHERE game_id=? AND ply=6", (gb,)).fetchone()
    assert tuple(card_a) == tuple(card_b)
    assert (card_a["attempts"], card_a["successes"], card_a["last_seen"]) == (2, 1, "2026-12-22")
    assert a.execute("SELECT COUNT(*) FROM drill_reviews").fetchone()[0] == 2


def test_replay_matches_answering_in_order(con: sqlite3.Connection) -> None:
    gid = add_game(con)
    srs.review(con, "game", (gid, 6), srs.AGAIN, at=dt.datetime(2026, 12, 1, 9, 0))
    srs.review(con, "game", (gid, 6), srs.GOOD, at=dt.datetime(2026, 12, 2, 9, 0))
    cols = "interval, attempts, successes, last_seen, stability, difficulty"
    answered = tuple(con.execute(f"SELECT {cols} FROM drill WHERE game_id=? AND ply=6", (gid,)).fetchone())
    con.execute("UPDATE drill SET interval=0, attempts=0, successes=0, stability=NULL, difficulty=NULL WHERE game_id=?",
                (gid,))
    srs.replay(con, "game", (gid, 6))
    assert tuple(con.execute(f"SELECT {cols} FROM drill WHERE game_id=? AND ply=6", (gid,)).fetchone()) == answered


# ------------------------------------------------------------------ the inbox

def test_fetched_games_are_imported_once(tmp_path: Path, server: FakeServer) -> None:
    a = device(tmp_path, "a")
    ra = join(a, server, "aa")
    server.add_inbox("https://lichess.org/Zz9Yy8Xx", game_pgn("Zz9Yy8Xx"))
    server.add_inbox("https://www.chess.com/game/live/123", game_pgn("ignored").replace(
        '[Site "https://lichess.org/ignored"]', '[Site "Chess.com"]'), source="chess.com",
        url="https://www.chess.com/game/live/123")
    new = sync.run(a, ra).new_games
    assert len(new) == 2
    hashes = {r[0] for r in a.execute("SELECT hash FROM games")}
    assert hashes == {"https://lichess.org/Zz9Yy8Xx", "https://www.chess.com/game/live/123"}
    assert a.execute("SELECT user_color FROM games WHERE hash LIKE '%chess.com%'").fetchone()[0] == "white"
    assert sync.run(a, ra).new_games == []
    pgnio.import_text(a, game_pgn("Zz9Yy8Xx"), NAMES, source="lichess")  # Sync games' own fetch: the same game
    assert a.execute("SELECT COUNT(*) FROM games").fetchone()[0] == 2


def test_changes_waiting_and_games_already_here(tmp_path: Path, server: FakeServer) -> None:
    a = device(tmp_path, "a")
    assert sync.pending(a) == 0  # not syncing: no log at all
    ra = join(a, server, "aa")
    sync.run(a, ra)
    assert sync.pending(a) == 0
    first = a.execute("SELECT id FROM plan_tasks ORDER BY id LIMIT 1").fetchone()[0]
    a.execute("UPDATE plan_tasks SET minutes = minutes + 5 WHERE id=?", (first,))
    a.execute("UPDATE plan_tasks SET title = 'Read' WHERE id=?", (first,))  # the same row: one change
    add_game(a)
    a.commit()
    assert sync.pending(a) == 1 + 1 + 8 + 1  # the task; the game, its 8 moves and its drill card
    pgnio.import_text(a, game_pgn("Zz9Yy8Xx"), NAMES, source="lichess")  # fetched here before the backend did
    server.add_inbox("https://lichess.org/Zz9Yy8Xx", game_pgn("Zz9Yy8Xx"))
    server.add_inbox("https://lichess.org/Qq1Ww2Ee", game_pgn("Qq1Ww2Ee"))
    done = sync.run(a, ra)
    assert (len(done.new_games), done.known) == (1, 1)
    assert sync.pending(a) == 1  # the game the inbox brought goes out as a game next round


# ------------------------------------------------------------------ restoring a backup while syncing

def test_a_restore_wins_everywhere_and_keeps_what_came_since(tmp_path: Path, server: FakeServer) -> None:
    a, b = device(tmp_path, "a"), device(tmp_path, "b")
    ra = join(a, server, "aa")
    add_game(a)
    sync.run(a, ra)
    rb = join(b, server, "bb")
    sync.run(b, rb)
    saved = backup.make(a, where=tmp_path / "saved")
    uid = a.execute("SELECT uid FROM plan_tasks ORDER BY id LIMIT 1").fetchone()[0]
    before = task(a, uid)["title"]
    a.execute("UPDATE plan_tasks SET title='Renamed after the backup' WHERE uid=?", (uid,))
    a.execute("UPDATE games SET notes='A note after the backup'")
    a.commit()
    new_game = add_game(a, "Later123")
    sync.run(a, ra)
    sync.run(b, rb)
    assert task(b, uid)["title"] == "Renamed after the backup"

    kept = sync.keep_for_restore(a)
    assert kept is not None
    backup.restore(a, saved)
    waiting = sync.after_restore(a, kept)
    assert sync.connected(a) and waiting == sync.pending(a) > 0
    assert task(a, uid)["title"] == before and a.execute("SELECT COUNT(*) FROM games").fetchone()[0] == 1
    sync.run(a, ra)
    sync.run(b, rb)
    for con in (a, b):  # the backup's values on every device; the game added since back on this one too
        assert task(con, uid)["title"] == before
        assert con.execute("SELECT notes FROM games WHERE hash='https://lichess.org/AbCdEf12'").fetchone()[0] is None
        assert con.execute("SELECT COUNT(*) FROM games").fetchone()[0] == 2
        assert con.execute("SELECT COUNT(*) FROM moves WHERE game_id=(SELECT id FROM games WHERE hash LIKE "
                           "'%Later123')").fetchone()[0] == 8
    assert new_game and sync.pending(a) == 0


def test_a_backup_from_before_syncing_keeps_the_rows_ids(tmp_path: Path, server: FakeServer) -> None:
    a = device(tmp_path, "a")
    a.execute("INSERT INTO training_log(date, area, minutes) VALUES ('2026-12-20', 'Drill', 15)")
    a.commit()
    saved = backup.make(a, where=tmp_path / "saved")  # no ids in it yet
    ra = join(a, server, "aa")
    sync.run(a, ra)
    uid = a.execute("SELECT uid FROM training_log").fetchone()[0]
    tasks = sum(1 for t, _k in server.rows if t == "plan_tasks")

    kept = sync.keep_for_restore(a)
    assert kept is not None
    backup.restore(a, saved)
    sync.after_restore(a, kept)
    assert a.execute("SELECT uid FROM training_log").fetchone()[0] == uid
    sync.run(a, ra)
    assert sum(1 for t, _k in server.rows if t == "training_log") == 1  # the same row, not a second one
    assert sum(1 for t, _k in server.rows if t == "plan_tasks") == tasks
    assert a.execute("SELECT COUNT(*) FROM training_log").fetchone()[0] == 1
    assert db.get(sync.DEVICE, a) == "aa" and sync.installed(a)


def test_nothing_is_kept_for_a_restore_while_not_syncing(con: sqlite3.Connection) -> None:
    assert sync.keep_for_restore(con) is None


# ------------------------------------------------------------------ stopping, the copy

def test_stopping_drops_the_log_and_the_token(tmp_path: Path, server: FakeServer) -> None:
    a = device(tmp_path, "a")
    ra = join(a, server, "aa")
    sync.disconnect(a, ra)
    assert ra.left
    assert not sync.installed(a) and not sync.connected(a)
    assert db.get(sync.ADDRESS, a) == "https://sync.example.workers.dev"  # shown when connecting again
    a.execute("INSERT INTO training_log(date, area, minutes) VALUES ('2026-12-21', 'Drill', 15)")
    a.commit()
    assert a.execute("SELECT uid FROM training_log").fetchone()[0] is None


def test_the_triggers_follow_the_tables_at_start(tmp_path: Path, server: FakeServer) -> None:
    a = device(tmp_path, "a")
    join(a, server, "aa")
    a.execute("DROP TRIGGER sync_games_upd")
    a.commit()
    a.close()
    a = device(tmp_path, "a")  # db.init puts them back
    assert a.execute("SELECT 1 FROM sqlite_master WHERE name='sync_games_upd'").fetchone()


def test_a_copy_is_the_database_and_lands_among_the_backups(con: sqlite3.Connection, data_dir: Path) -> None:
    add_game(con)
    data = sync.make_copy(con)
    assert gzip.decompress(data).startswith(b"SQLite format 3")
    assert len(data) < len(gzip.decompress(data)) / 2

    class Copies(sync.Backend):
        def get_copy(self, name: str) -> bytes:
            assert name == "2026-12-21.db.gz"
            return data

    path = sync.download_copy(Copies("x"), {"name": "2026-12-21.db.gz", "uploaded": "2026-12-21T13:05:00Z"})
    assert path.parent == backup.folder() and backup.taken(path) is not None
    assert path in backup.backups()
    copy = sqlite3.connect(path)
    assert copy.execute("SELECT COUNT(*) FROM games").fetchone()[0] == 1
    copy.close()
    assert sync.copy_due(con, dt.date(2026, 12, 21))
