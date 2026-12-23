"""The milestones the app can count itself: how far along you are, and ticking one off once it's reached. The others are
ticked by hand. A milestone reached stays ticked, also when the number falls back later. No Qt here."""
from __future__ import annotations

import dataclasses
import sqlite3

from . import db, endgames, plan, stats

SLOW = ("rapid", "classical", "daily")
SLOW_GOAL = 30
LAST = 20  # the games the blunders are counted over


@dataclasses.dataclass(frozen=True)
class Count:
    """How far a milestone is. share: 0 to 1 for its bar."""
    line: str
    share: float
    reached: bool


def _slow_games(con: sqlite3.Connection) -> Count:
    n = sum(g["time_class"] in SLOW for g in stats.user_games(con, analyzed_only=True))
    return Count(f"{n} of {SLOW_GOAL} analysed", min(1.0, n / SLOW_GOAL), n >= SLOW_GOAL)


def _blunders(con: sqlite3.Connection) -> Count:
    games = stats.user_games(con, last=LAST, analyzed_only=True)
    if not games:
        return Count("No analysed game yet", 0.0, False)
    average = sum(g["n_blunders"] or 0 for g in games) / len(games)
    enough = len(games) == LAST
    line = f"{average:.1f} per game" + (f" over the last {LAST}" if enough else f" so far, {len(games)} of {LAST} games")
    return Count(line, len(games) / LAST, enough and average < 1)


def _endgame(topic: str):
    def count(con: sqlite3.Connection) -> Count:
        return Count(endgames.progress_text(con, topic), _endgame_share(con, topic), endgames.mastered(con, topic))
    return count


def _endgame_share(con: sqlite3.Connection, topic: str) -> float:
    if endgames.TOPIC[topic].random:
        return min(1.0, endgames.streak(con, topic) / endgames.MASTERY)
    return len(endgames.solved_cleanly(con, topic)) / max(1, len(endgames.positions(topic)))


COUNTED = {
    plan.SLOW_GAMES_MILESTONE: _slow_games,
    plan.BLUNDERS_MILESTONE: _blunders,
    **{t.milestone: _endgame(t.id) for t in endgames.TOPICS if t.milestone},
}


def count(con: sqlite3.Connection, title: str) -> Count | None:
    """How far a milestone is; None when it's one to tick by hand."""
    counter = COUNTED.get(title)
    return counter(con) if counter is not None else None


def set_done(con: sqlite3.Connection, milestone_id: int, done: bool) -> None:
    con.execute("UPDATE milestones SET done=?, done_date=? WHERE id=?",
                (int(done), db.today() if done else None, milestone_id))
    con.commit()


def tick_reached(con: sqlite3.Connection, phase: int) -> list[str]:
    """Tick off the milestones of this phase that are reached by now; returns their titles."""
    out = []
    for r in con.execute("SELECT id, title FROM milestones WHERE phase=? AND done=0 ORDER BY sort", (phase,)).fetchall():
        c = count(con, r["title"])
        if c is not None and c.reached:
            set_done(con, r["id"], True)
            out.append(r["title"])
    return out
