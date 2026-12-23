"""The daily game: a slow game a day and its analysis, as tasks of the weekly plan (the phone's Today and Plan). The switch
in Plan puts them on the days that have none, and they tick themselves: the game once a slow one of that day is in the
library, the analysis once you went through it in Where did it go wrong? (spot.py). No Qt here."""
from __future__ import annotations

import dataclasses
import datetime as dt
import sqlite3

from . import own, plan, praise, scope, spot

GAME = "Daily game (15+10)"           # the titles the switch adds, and takes away again
REVIEW = "Analyse the daily game"
GAME_MINUTES, REVIEW_MINUTES = 30, 15
REVIEW_DETAIL = ("Go through your game in Where did it go wrong?: flag your own mistakes first, then compare with "
                 "Stockfish.")
SLOW_BASE, SLOW_TOTAL = 15 * 60, 15 * 60 + 40 * 10  # 15+10 or longer, counted over 40 moves
LEFTOVER = 2   # a game you didn't analyse can still be picked up for this many days
RESULT = {"win": "won", "loss": "lost", "draw": "drew"}
GAME_LOG, REVIEW_LOG = "Lichess game", "Where did it go wrong?"  # what play.py and mobile_own.py log without a task


def slow(g: sqlite3.Row) -> bool:
    """15+10 or longer. Over the board counts with any clock, as in Games that count."""
    if (g["origin"] or "otb") == "otb":
        return True
    from .pgnio import base_and_inc
    if (g["time_control"] or "").startswith("1/"):
        return False  # a daily game: days per move
    base, inc = base_and_inc(g["time_control"] or "")
    return base is not None and base >= SLOW_BASE and base + 40 * (inc or 0) >= SLOW_TOTAL


def _games(con: sqlite3.Connection, first: dt.date, last: dt.date) -> list[sqlite3.Row]:
    """Your slow games of these days, newest first. Every source that's on, also one that doesn't count for Progress."""
    cond, params = scope.Scope.load(con).visible()
    rows = con.execute(f"""SELECT g.* FROM games g WHERE {cond} AND g.user_color IS NOT NULL AND g.date BETWEEN ? AND ?
                           ORDER BY g.date DESC, g.end_time DESC, g.id DESC""",
                       (*params, first.isoformat(), last.isoformat()))
    return [g for g in rows if slow(g)]


def played(con: sqlite3.Connection, day: dt.date) -> sqlite3.Row | None:
    """The slow game of the day (the last one)."""
    return next(iter(_games(con, day, day)), None)


@dataclasses.dataclass(frozen=True)
class Review:
    """The game to analyse. row: your finished attempt, when it was made on the day asked for."""
    game: sqlite3.Row
    row: sqlite3.Row | None


def review(con: sqlite3.Connection, day: dt.date) -> Review | None:
    """The day's game to go through: the one done already that day, else the day's game, else one left over from the days
    before."""
    games = _games(con, day - dt.timedelta(days=LEFTOVER), day)
    tried = {g["id"]: spot.attempt(con, g["hash"]) for g in games}
    done = {i: r for i, r in tried.items() if r is not None and r["success"] is not None}
    for g in games:
        if g["id"] in done and done[g["id"]]["date"] == day.isoformat():
            return Review(g, done[g["id"]])
    return next((Review(g, None) for g in games if g["id"] not in done), None)


# ------------------------------------------------------------------ the tasks

def _first(con: sqlite3.Connection, day: dt.date, area: str) -> sqlite3.Row | None:
    return con.execute("SELECT * FROM plan_tasks WHERE weekday=? AND area=? ORDER BY sort, id LIMIT 1",
                       (day.weekday(), area)).fetchone()


def _tick(con: sqlite3.Connection, day: dt.date, task: sqlite3.Row, logged: str, note: str) -> bool:
    """Tick a task off. The time already logged for it without a task becomes the task's, so it isn't counted twice."""
    if con.execute("SELECT 1 FROM training_log WHERE date=? AND plan_task=?", (day.isoformat(), task["id"])).fetchone():
        return False
    row = con.execute("""SELECT id FROM training_log WHERE date=? AND plan_task IS NULL AND area=? AND task=?
                         AND COALESCE(note, '') LIKE ? ORDER BY id DESC LIMIT 1""",
                      (day.isoformat(), task["area"], logged, note)).fetchone()
    if row is not None:
        con.execute("UPDATE training_log SET plan_task=?, task=? WHERE id=?", (task["id"], task["title"], row["id"]))
    else:
        con.execute("INSERT INTO training_log(date, area, minutes, task, plan_task) VALUES (?,?,?,?,?)",
                    (day.isoformat(), task["area"], task["minutes"], task["title"], task["id"]))
    return True


def _proven(con: sqlite3.Connection, day: dt.date) -> list[tuple[sqlite3.Row, str, str]]:
    """The day's tasks the library shows are done: (task, the log's title, the log's note)."""
    out = []
    task, game = _first(con, day, "Play"), played(con, day)
    if task is not None and game is not None:
        out.append((task, GAME_LOG, f"Lichess {game['clock'] or ''} vs %"))
    task, seen = _first(con, day, "Analysis"), review(con, day)
    if task is not None and seen is not None and seen.row is not None:
        out.append((task, REVIEW_LOG, "%"))
    return out


def settle(con: sqlite3.Connection, day: dt.date) -> None:
    """Tick off what the library shows is done."""
    ticked = [_tick(con, day, *found) for found in _proven(con, day)]
    if any(ticked):
        con.commit()


def counted(con: sqlite3.Connection, task_id: int, day: dt.date) -> bool:
    """Whether this task ticked itself that day: such a tick can't be taken back by hand."""
    return any(task["id"] == task_id for task, _log, _note in _proven(con, day))


def _versus(g: sqlite3.Row) -> str:
    return f"against {g['opponent']}" if g["opponent"] else f"of {praise.day_text(g['date'])}"


def details(con: sqlite3.Connection, day: dt.date) -> dict[int, dict]:
    """What Today adds to the day's game and analysis, by task id: a line, and the action that starts it (or None)."""
    out: dict[int, dict] = {}
    task = _first(con, day, "Play")
    if task is not None:
        g = played(con, day)
        if g is None:
            out[task["id"]] = {"line": "15+10 or longer. Ticks itself when the game is here.",
                               "action": {"kind": "play", "label": "Play", "game_id": 0}}
        else:
            words = (g["clock"] or "", _versus(g), RESULT.get(g["user_result"], ""))
            out[task["id"]] = {"line": " · ".join(w for w in words if w), "action": None}
    task = _first(con, day, "Analysis")
    if task is not None:
        out[task["id"]] = _review_details(review(con, day), day)
    return out


def _review_details(found: Review | None, day: dt.date) -> dict:
    if found is None:
        return {"line": "Comes after your game.", "action": None}
    g, row = found.game, found.row
    if row is not None:
        caught = f"you caught {row['score']} of {row['total']}" if row["total"] else "no mistakes in it"
        game = _versus(g)
        return {"line": f"Your game {game} · {caught}", "action": None}
    which = "Today's game" if g["date"] == day.isoformat() else f"Still open from {praise.day_text(g['date'])}: the game"
    if g["opponent"]:
        which += f" against {g['opponent']}"
    if not g["analyzed"]:
        return {"line": f"{which}. Tap Analyse now in it first.",
                "action": {"kind": "game", "label": "Open", "game_id": g["id"]}}
    return {"line": f"{which}. Find your mistakes, then compare.",
            "action": {"kind": own.SPOT, "label": "Start", "game_id": g["id"]}}


# ------------------------------------------------------------------ the switch in Plan

def _missing(con: sqlite3.Connection) -> list[tuple[int, str]]:
    have = {(r[0], r[1]) for r in con.execute("SELECT DISTINCT weekday, area FROM plan_tasks")}
    return [(d, area) for d in range(7) for area in ("Play", "Analysis") if (d, area) not in have]


def _added(con: sqlite3.Connection) -> int:
    return con.execute("SELECT COUNT(*) FROM plan_tasks WHERE title IN (?, ?)", (GAME, REVIEW)).fetchone()[0]


def switch(con: sqlite3.Connection) -> dict | None:
    """The switch as Plan shows it; None when the week has a game and its analysis every day without it."""
    missing, added = _missing(con), _added(con)
    if not missing and not added:
        return None
    days = len({d for d, _area in missing})
    text = ("Every day has a slow game and its analysis. Both tick themselves." if not missing else
            f"Adds a slow game and its analysis to the {days} day{'s' if days != 1 else ''} without one.")
    return {"title": "A 15+10 game every day", "text": text, "on": not missing}


def set_every_day(con: sqlite3.Connection, on: bool) -> None:
    """On: a slow game and its analysis on every day that lacks them. Off: the ones the switch added go again."""
    if on:
        for day, area in _missing(con):
            sort = con.execute("SELECT COALESCE(MAX(sort), -1) + 1 FROM plan_tasks WHERE weekday=?", (day,)).fetchone()[0]
            title, minutes, detail = ((GAME, GAME_MINUTES, plan._PLAY) if area == "Play" else
                                      (REVIEW, REVIEW_MINUTES, REVIEW_DETAIL))
            con.execute("INSERT INTO plan_tasks(weekday, sort, area, minutes, title, detail) VALUES (?,?,?,?,?,?)",
                        (day, sort, area, minutes, title, detail))
    else:
        con.execute("DELETE FROM plan_tasks WHERE title IN (?, ?)", (GAME, REVIEW))
    con.commit()
