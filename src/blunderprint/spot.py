"""Where did it go wrong?: step through your own game without the engine, flag the moves you think were mistakes, then see
what Stockfish found (the phone's Train and its game screen). From the stored analysis: no engine. No Qt here.

The flags are kept as you set them, so a game you leave halfway goes on where you were, on every device."""
from __future__ import annotations

import dataclasses
import json
import sqlite3

from . import db, own, stats

ERRORS = ("mistake", "blunder")
CAUGHT, MISSED, SMALL, FINE = "caught", "missed", "small", "fine"


@dataclasses.dataclass(frozen=True)
class Found:
    """One move of the comparison. what: a mistake you flagged or missed, or a flagged move that was only inaccurate, or
    fine. row: its row of moves."""
    what: str
    row: sqlite3.Row


def games(con: sqlite3.Connection) -> list[sqlite3.Row]:
    """The games to go through, newest first."""
    return [g for g in reversed(stats.user_games(con, analyzed_only=True)) if g["user_color"]]


def attempt(con: sqlite3.Connection, game_hash: str) -> sqlite3.Row | None:
    """The last time you went through this game, finished or not."""
    return con.execute("SELECT * FROM own_attempts WHERE kind=? AND game_hash=? ORDER BY date DESC, time DESC, id DESC LIMIT 1",
                       (own.SPOT, game_hash)).fetchone()


def flags(row: sqlite3.Row | None) -> set[int]:
    try:
        return {int(p) for p in json.loads(row["data"] or "{}").get("flags", [])} if row is not None else set()
    except (ValueError, TypeError, AttributeError):
        return set()


def keep(con: sqlite3.Connection, game_hash: str, flagged: set[int], at: int) -> None:
    """Keep the flags of a game you haven't compared yet."""
    data = json.dumps({"flags": sorted(flagged)})
    row = attempt(con, game_hash)
    if row is not None and row["success"] is None:
        con.execute("UPDATE own_attempts SET ply=?, data=? WHERE id=?", (at, data, row["id"]))
        con.commit()
    else:
        own.record(con, own.SPOT, game_hash, at, None, data={"flags": sorted(flagged)})


def compare(con: sqlite3.Connection, g: sqlite3.Row, flagged: set[int]) -> list[Found]:
    """Your flags against the analysis, in the order of the game."""
    out = []
    for r in con.execute("SELECT * FROM moves WHERE game_id=? AND color=? ORDER BY ply", (g["id"], g["user_color"])):
        if r["judgement"] in ERRORS:
            out.append(Found(CAUGHT if r["ply"] in flagged else MISSED, r))
        elif r["ply"] in flagged:
            out.append(Found(SMALL if r["judgement"] else FINE, r))
    return out


def finish(con: sqlite3.Connection, g: sqlite3.Row, flagged: set[int], found: list[Found], seconds: float) -> None:
    """The comparison is made: the attempt counts. Right is every mistake caught and no good move flagged."""
    keep(con, g["hash"], flagged, 0)
    caught, errors = sum(f.what == CAUGHT for f in found), sum(f.what in (CAUGHT, MISSED) for f in found)
    right = caught == errors and all(f.what != FINE for f in found)
    row = attempt(con, g["hash"])
    assert row is not None
    # the day it was finished, also when it was started the day before
    con.execute("UPDATE own_attempts SET success=?, score=?, total=?, seconds=?, date=? WHERE id=?",
                (int(right), caught, errors, seconds, db.today(), row["id"]))
    con.commit()
