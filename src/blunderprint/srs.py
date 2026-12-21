"""When a drill card comes back: an adaptive schedule worked out from a log of every answer.

The model is FSRS (Free Spaced Repetition Scheduler, version 5, with its published default weights): each card has a
stability, the number of days after which you'd still know it nine times out of ten, and a difficulty from 1 to 10.
Every answer is graded Again, Hard, Good or Easy and moves both. The next review is set for the day your chance of
still knowing the card drops to the recall target (90 % unless you change it in Settings). Hard cards come back
sooner, easy ones later, instead of the same 1-3-7-14-30-60 days for every card.

Every answer is written to drill_reviews. The due date and the model's numbers on drill and puzzle_drill are a cache
of that log, so an answer can be undone or regraded, and two devices can later merge their logs.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import sqlite3
from dataclasses import dataclass

from . import db

AGAIN, HARD, GOOD, EASY = 1, 2, 3, 4
GRADE_NAMES = {AGAIN: "Again", HARD: "Hard", GOOD: "Good", EASY: "Easy"}

# FSRS-5 default weights (open-spaced-repetition/fsrs-rs), fitted on millions of Anki reviews
W = (0.40255, 1.18385, 3.173, 15.69105, 7.1949, 0.5345, 1.4604, 0.0046, 1.54575, 0.1192, 1.01925, 1.9395, 0.11,
     0.29605, 2.2698, 0.2315, 2.9898, 0.51655, 0.6621)
DECAY = -0.5
FACTOR = 0.9 ** (1 / DECAY) - 1  # 19/81: with these two, a card's stability is the day recall falls to 90 %
MAX_INTERVAL = 365
RETENTION_RANGE = (0.75, 0.97)


@dataclass(frozen=True)
class State:
    stability: float   # days until the chance of recall falls to 90 %
    difficulty: float  # 1 (easy) .. 10 (hard)


@dataclass(frozen=True)
class Review:
    id: int
    grade: int
    interval: int  # days
    due: str       # ISO date
    state: State


# ------------------------------------------------------------------ the model

def _clamp_d(d: float) -> float:
    return min(10.0, max(1.0, d))


def recall(elapsed_days: float, stability: float) -> float:
    """The chance you still know a card `elapsed_days` after the last review."""
    return (1 + FACTOR * max(0.0, elapsed_days) / max(stability, 0.01)) ** DECAY


def interval_for(stability: float, retention: float = 0.9) -> int:
    """Days until recall falls to `retention`."""
    days = stability / FACTOR * (retention ** (1 / DECAY) - 1)
    return int(min(MAX_INTERVAL, max(1, round(days))))


def _init_difficulty(grade: int) -> float:
    return W[4] - math.exp(W[5] * (grade - 1)) + 1


def first_state(grade: int) -> State:
    return State(max(W[grade - 1], 0.1), _clamp_d(_init_difficulty(grade)))


def next_state(state: State | None, grade: int, elapsed_days: float) -> State:
    """The card's state after an answer, `elapsed_days` after the previous one (None: the first answer)."""
    if state is None:
        return first_state(grade)
    s, d = state.stability, state.difficulty
    delta = -W[6] * (grade - 3)
    d_new = d + delta * (10 - d) / 9                           # harder answers push difficulty up, less near 10
    d_new = _clamp_d(W[7] * _init_difficulty(EASY) + (1 - W[7]) * d_new)  # and it drifts back toward the mean
    if elapsed_days < 1:                                       # answered again the same day
        return State(max(0.1, s * math.exp(W[17] * (grade - 3 + W[18]))), d_new)
    r = recall(elapsed_days, s)
    if grade == AGAIN:
        s_new = W[11] * d ** -W[12] * ((s + 1) ** W[13] - 1) * math.exp(W[14] * (1 - r))
        return State(max(0.1, min(s_new, s)), d_new)
    bonus = (W[15] if grade == HARD else 1.0) * (W[16] if grade == EASY else 1.0)
    s_new = s * (1 + math.exp(W[8]) * (11 - d) * s ** -W[9] * (math.exp(W[10] * (1 - r)) - 1) * bonus)
    return State(s_new, d_new)


def intervals(state: State | None, elapsed_days: float, retention: float = 0.9) -> dict[int, int]:
    """Days until the next review for each grade, in order: Again 1 day, then Hard < Good < Easy."""
    out = {AGAIN: 1}
    hard, good, easy = (interval_for(next_state(state, g, elapsed_days).stability, retention)
                        for g in (HARD, GOOD, EASY))
    hard = min(hard, good)
    good = max(good, hard + 1)
    easy = max(easy, good + 1)
    out.update({HARD: hard, GOOD: good, EASY: easy})
    return out


def spread(ideal: int, load: dict[int, int]) -> int:
    """Move an interval a little so no day piles up: of the days near `ideal`, the one with the fewest cards due
    (ties: the closest to ideal, then the earlier). `load` maps days from today to cards already due then."""
    if ideal < 3:
        return ideal
    reach = max(1, min(7, round(ideal * 0.1)))
    days = range(max(2, ideal - reach), ideal + reach + 1)
    return min(days, key=lambda day: (load.get(day, 0), abs(day - ideal), day))


# ------------------------------------------------------------------ the database

def retention(con: sqlite3.Connection | None = None) -> float:
    try:
        value = float(db.get("drill_retention", con) or 0.9)
    except ValueError:
        value = 0.9
    return min(RETENTION_RANGE[1], max(RETENTION_RANGE[0], value))


def daily_limit(con: sqlite3.Connection | None = None) -> int:
    """Most cards on one day (0: no limit)."""
    try:
        return max(0, int(db.get("drill_daily_limit", con) or 0))
    except ValueError:
        return 0


def reviewed_on(con: sqlite3.Connection, day: str | None = None) -> int:
    return con.execute("SELECT COUNT(*) FROM drill_reviews WHERE substr(at, 1, 10) = ?",
                       (day or db.today(),)).fetchone()[0]


def left_today(con: sqlite3.Connection) -> int | None:
    """How many more cards today's limit allows (None: no limit)."""
    limit = daily_limit(con)
    return None if not limit else max(0, limit - reviewed_on(con))


def _table(kind: str) -> tuple[str, str]:
    return ("drill", "game_id=? AND ply=?") if kind == "game" else ("puzzle_drill", "puzzle_id=?")


def _params(kind: str, key) -> tuple:
    return tuple(key) if kind == "game" else (key,)


def card_state(row) -> State | None:
    """The model's state from a card's cached row, for cards scheduled before the log existed too."""
    if row["stability"] is not None and row["difficulty"] is not None:
        return State(row["stability"], row["difficulty"])
    if not row["attempts"]:
        return None
    if row["interval"]:  # the old fixed steps: last answer right, back after `interval` days
        return State(float(row["interval"]), 5.0)
    return first_state(AGAIN)


def _load(con: sqlite3.Connection, today: dt.date, horizon: int) -> dict[int, int]:
    end = (today + dt.timedelta(days=horizon)).isoformat()
    load: dict[int, int] = {}
    for table in ("drill", "puzzle_drill"):
        for due, n in con.execute(f"SELECT due, COUNT(*) FROM {table} WHERE suspended IS NULL AND due > ? "
                                  f"AND due <= ? GROUP BY due", (today.isoformat(), end)):
            day = (dt.date.fromisoformat(due) - today).days
            load[day] = load.get(day, 0) + n
    return load


def preview(con: sqlite3.Connection, kind: str, key, today: dt.date | None = None) -> dict[int, int]:
    """Days until the card comes back for each grade, before it's answered."""
    today = today or dt.date.today()
    table, where = _table(kind)
    row = con.execute(f"SELECT * FROM {table} WHERE {where}", _params(kind, key)).fetchone()
    if row is None:
        return intervals(None, 0, retention(con))
    elapsed = (today - dt.date.fromisoformat(row["last_seen"])).days if row["last_seen"] else 0
    return intervals(card_state(row), elapsed, retention(con))


def review(con: sqlite3.Connection, kind: str, key, grade: int, *, hints: int = 0, seconds: float | None = None,
           at: dt.datetime | None = None, auto: bool = True) -> Review:
    """Log an answer and work out when the card comes back. kind 'game' with key (game_id, ply), or 'puzzle' with
    the Lichess puzzle id."""
    at = at or dt.datetime.now()
    today = at.date()
    table, where = _table(kind)
    params = _params(kind, key)
    row = con.execute(f"SELECT * FROM {table} WHERE {where}", params).fetchone()
    if row is None:
        raise KeyError(f"no drill card {kind} {key}")
    elapsed = (today - dt.date.fromisoformat(row["last_seen"])).days if row["last_seen"] else 0
    before = card_state(row)
    state = next_state(before, grade, elapsed)
    days = intervals(before, elapsed, retention(con))[grade]
    if grade != AGAIN:
        days = spread(days, _load(con, today, days + 8))
    due = (today + dt.timedelta(days=days)).isoformat()
    prev = {k: row[k] for k in ("due", "interval", "attempts", "successes", "last_seen", "stability", "difficulty")}
    game_hash = None
    if kind == "game":
        game_hash = con.execute("SELECT hash FROM games WHERE id=?", (key[0],)).fetchone()[0]
    cur = con.execute(
        """INSERT INTO drill_reviews(uid, kind, game_hash, ply, puzzle_id, at, grade, auto, hints, seconds, elapsed,
                                     interval, stability, difficulty, prev)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (db.new_uid(), kind, game_hash, key[1] if kind == "game" else None, key if kind == "puzzle" else None,
         at.isoformat(timespec="seconds"), grade, int(auto), hints, seconds, elapsed, days, state.stability,
         state.difficulty, json.dumps(prev)))
    con.execute(f"""UPDATE {table} SET due=?, interval=?, attempts=attempts+1, successes=successes+?, last_seen=?,
                    stability=?, difficulty=? WHERE {where}""",
                (due, days, int(grade != AGAIN), today.isoformat(), state.stability, state.difficulty, *params))
    con.commit()
    return Review(cur.lastrowid or 0, grade, days, due, state)


def _key_of(con: sqlite3.Connection, r) -> tuple[str, object] | None:
    if r["kind"] == "puzzle":
        return "puzzle", r["puzzle_id"]
    g = con.execute("SELECT id FROM games WHERE hash=?", (r["game_hash"],)).fetchone()
    return ("game", (g[0], r["ply"])) if g else None


def undo(con: sqlite3.Connection, review_id: int) -> dict | None:
    """Take an answer back: the card is scheduled as it was before. Returns the removed log entry."""
    r = con.execute("SELECT * FROM drill_reviews WHERE id=?", (review_id,)).fetchone()
    if r is None:
        return None
    found = _key_of(con, r)
    if found is not None and r["prev"]:
        kind, key = found
        table, where = _table(kind)
        prev = json.loads(r["prev"])
        cols = ", ".join(f"{k}=?" for k in prev)
        con.execute(f"UPDATE {table} SET {cols} WHERE {where}", (*prev.values(), *_params(kind, key)))
    con.execute("DELETE FROM drill_reviews WHERE id=?", (review_id,))
    con.commit()
    return dict(r)


def regrade(con: sqlite3.Connection, review_id: int, grade: int) -> Review | None:
    """Change an answer's grade ('Too easy', 'Felt hard'): the same answer, scheduled with the player's grade."""
    r = con.execute("SELECT * FROM drill_reviews WHERE id=?", (review_id,)).fetchone()
    if r is None:
        return None
    found = _key_of(con, r)
    if found is None:
        return None
    undo(con, review_id)
    kind, key = found
    return review(con, kind, key, grade, hints=r["hints"], seconds=r["seconds"],
                  at=dt.datetime.fromisoformat(r["at"]), auto=False)


def replay(con: sqlite3.Connection, kind: str, key) -> None:
    """Work a card's schedule out again from all its answers in time order, as when answers given on two devices
    meet (sync.py). The first answer's `prev` is where the card stood before the log. The caller commits."""
    table, where = _table(kind)
    params = _params(kind, key)
    if con.execute(f"SELECT 1 FROM {table} WHERE {where}", params).fetchone() is None:
        return
    if kind == "game":
        game = con.execute("SELECT hash FROM games WHERE id=?", (key[0],)).fetchone()
        reviews = con.execute("SELECT * FROM drill_reviews WHERE kind='game' AND game_hash=? AND ply=? ORDER BY at, uid",
                              (game[0], key[1])).fetchall()
    else:
        reviews = con.execute("SELECT * FROM drill_reviews WHERE kind='puzzle' AND puzzle_id=? ORDER BY at, uid",
                              (key,)).fetchall()
    if not reviews:
        return
    prev = json.loads(reviews[0]["prev"] or "{}")
    state = card_state({k: prev.get(k) for k in ("stability", "difficulty", "attempts", "interval")})
    attempts, successes, last = prev.get("attempts") or 0, prev.get("successes") or 0, prev.get("last_seen")
    keep = retention(con)
    days = 0
    for r in reviews:
        day = dt.datetime.fromisoformat(r["at"]).date()
        elapsed = (day - dt.date.fromisoformat(last)).days if last else 0
        days = intervals(state, elapsed, keep)[r["grade"]]
        state = next_state(state, r["grade"], elapsed)
        attempts += 1
        successes += int(r["grade"] != AGAIN)
        last = day.isoformat()
    assert state is not None and last is not None  # there was an answer
    due = (dt.date.fromisoformat(last) + dt.timedelta(days=days)).isoformat()
    con.execute(f"""UPDATE {table} SET due=?, interval=?, attempts=?, successes=?, last_seen=?, stability=?, difficulty=?
                    WHERE {where}""",
                (due, days, attempts, successes, last, state.stability, state.difficulty, *params))


def grade_for(outcome: str) -> int:
    """The automatic grade of one try (analysis.SOLVED / SOUND / MISTAKE_OUTCOME): solved counts as Good; a sound
    move that isn't the best as Hard, so the card comes back until you find the move; a mistake, a missed puzzle or
    Skip as Again."""
    return {"solved": GOOD, "sound": HARD}.get(outcome, AGAIN)


def log_session(con: sqlite3.Connection, cards: int, solved: int, minutes: float, title: str = "Drill") -> str:
    """Log a drill session on Today: it ticks off today's Drill task if there is one still open, else its minutes are
    logged. Returns a sentence for the player."""
    if not cards:
        return ""
    today = dt.date.today()
    task = con.execute("""SELECT * FROM plan_tasks t WHERE weekday=? AND area='Drill' AND NOT EXISTS
                          (SELECT 1 FROM training_log l WHERE l.date=? AND l.plan_task=t.id) ORDER BY sort LIMIT 1""",
                       (today.weekday(), today.isoformat())).fetchone()
    note = f"{cards} drill cards, {solved} right"
    if task is not None:
        con.execute("INSERT INTO training_log(date, area, minutes, task, note, plan_task) VALUES (?,?,?,?,?,?)",
                    (today.isoformat(), "Drill", task["minutes"], task["title"], note, task["id"]))
        con.commit()
        return f"'{task['title']}' is ticked off."
    m = max(1, round(minutes))
    con.execute("INSERT INTO training_log(date, area, minutes, task, note) VALUES (?,?,?,?,?)",
                (today.isoformat(), "Drill", m, title, note))
    con.commit()
    return f"{m} min of drill logged for today."


def suspend(con: sqlite3.Connection, kind: str, key, reason: str | None) -> None:
    """Take a card out of the drill (reason 'not human' or 'suspended'), or back in (None)."""
    table, where = _table(kind)
    con.execute(f"UPDATE {table} SET suspended=? WHERE {where}", (reason, *_params(kind, key)))
    con.commit()


def suspended_count(con: sqlite3.Connection) -> int:
    return sum(con.execute(f"SELECT COUNT(*) FROM {t} WHERE suspended IS NOT NULL").fetchone()[0]
               for t in ("drill", "puzzle_drill"))


def unsuspend_all(con: sqlite3.Connection) -> int:
    n = 0
    for t in ("drill", "puzzle_drill"):
        n += con.execute(f"UPDATE {t} SET suspended=NULL WHERE suspended IS NOT NULL").rowcount
    con.commit()
    return n
