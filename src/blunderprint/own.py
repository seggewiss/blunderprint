"""What you did with positions from your own games, apart from the Drill: played a won position out (playout.py), tapped
what hangs (hanging.py) and flagged where a game went wrong (spot.py). One table for the three, synced like the other
attempts; a game is named by its hash, so a row still fits when the game is imported again or on another device. No Qt
here."""
from __future__ import annotations

import datetime as dt
import json
import sqlite3

from . import db

PLAYOUT, HANGING, SPOT = "playout", "hanging", "spot"


def record(con: sqlite3.Connection, kind: str, game_hash: str, ply: int, success: bool | None, score: int = 0,
           total: int = 0, seconds: float | None = None, data: dict | None = None) -> int:
    """One answer; returns its row id. success None: not finished yet (a game you're still flagging)."""
    cur = con.execute("""INSERT INTO own_attempts(kind, game_hash, ply, date, time, success, score, total, seconds, data)
                         VALUES (?,?,?,?,?,?,?,?,?,?)""",
                      (kind, game_hash, ply, db.today(), dt.datetime.now().strftime("%H:%M:%S"),
                       None if success is None else int(success), score, total, seconds,
                       json.dumps(data) if data is not None else None))
    con.commit()
    return cur.lastrowid or 0


def attempts(con: sqlite3.Connection, kind: str) -> list[sqlite3.Row]:
    """The finished answers of a kind, oldest first."""
    return con.execute("""SELECT * FROM own_attempts WHERE kind=? AND success IS NOT NULL ORDER BY date, time, id""",
                       (kind,)).fetchall()


def log_minutes(con: sqlite3.Connection, area: str, title: str, seconds: float, note: str) -> str:
    """The time of a session on Today, at least a minute; returns a sentence. It ticks off no task: these have none in
    the week."""
    minutes = max(1, round(seconds / 60))
    con.execute("INSERT INTO training_log(date, area, minutes, task, note) VALUES (?,?,?,?,?)",
                (db.today(), area, minutes, title, note))
    con.commit()
    return f"{title}: {note}. {minutes} min logged for today."
