"""Picked for you, on the phone's Today: which one of Play it out, What's hanging? and Where did it go wrong? to do today.

Each gets need × rest, and the highest wins. Need is what your games and answers show: how often you hang a piece and how
well you spot it, how many won games got away, how many of your own mistakes you miss. Rest grows with the days since you
last did that exercise, so the three take turns, the needed one more often. A position you failed to win waits longer
after each try. The day's pick only looks at the days before, so it stays the same all day; once you've started one of
the three, that one is the day's pick. No Qt here."""
from __future__ import annotations

import dataclasses
import datetime as dt
import sqlite3

from . import daily, own, playout, praise, spot, stats, swings

POSITIONS = 5             # a What's hanging? round
GAMES = 10                # how far back hung pieces are counted
ANSWERS = 20              # …and your answers
NEVER = 2.0               # rest of an exercise you haven't done yet
FULL_AFTER, REST_PER = 6, 3.0   # days: rest is days / 3, and stops growing after 6
WAIT = (2, 4, 8, 16)      # days before a position you didn't win comes back, by how often you tried
LEAST = 0.2               # nothing's need falls under this: it still comes round
TITLES = {own.PLAYOUT: "Play it out", own.HANGING: "What's hanging?", own.SPOT: "Where did it go wrong?"}
MINUTES = {own.PLAYOUT: 10, own.HANGING: 5, own.SPOT: 10}


@dataclasses.dataclass(frozen=True)
class Pick:
    kind: str
    score: float
    why: str
    game_id: int = 0   # the game it opens, 0 when it doesn't start from one


def _s(n: int) -> str:
    return "" if n == 1 else "s"


def _before(con: sqlite3.Connection, kind: str, day: dt.date) -> list[sqlite3.Row]:
    return [r for r in own.attempts(con, kind) if r["date"] < day.isoformat()]


def rest(rows: list[sqlite3.Row], day: dt.date) -> float:
    if not rows:
        return NEVER
    days = (day - dt.date.fromisoformat(rows[-1]["date"])).days
    return min(days, FULL_AFTER) / REST_PER


def _hung(con: sqlite3.Connection, games: list[sqlite3.Row]) -> int:
    """How many pieces you hung in these games."""
    marks = ",".join("?" * len(games))
    return con.execute(f"""SELECT COUNT(*) FROM moves m JOIN games g ON g.id = m.game_id
                           WHERE m.game_id IN ({marks}) AND m.color = g.user_color AND m.judgement IN ('mistake','blunder')
                           AND COALESCE(m.user_category, m.category) = 'Hung a piece'""",
                       [g["id"] for g in games]).fetchone()[0]


def _hanging(con: sqlite3.Connection, day: dt.date, games: list[sqlite3.Row]) -> Pick | None:
    last = games[-GAMES:]
    if not last:
        return None
    rows = _before(con, own.HANGING, day)
    recent = rows[-ANSWERS:]
    right = (sum(bool(r["success"]) for r in recent) + 2) / (len(recent) + 4)  # starts at a half, moves with your answers
    hung = _hung(con, last)
    need = max(LEAST, min(1.0, hung / len(last)) * (1.2 - right))
    why = (f"You hung {hung} piece{_s(hung)} in your last {len(last)} game{_s(len(last))}." if hung else
           "No hung pieces in your last games. Keep the eye sharp.")
    return Pick(own.HANGING, need * rest(rows, day), why)


def _playout(con: sqlite3.Connection, day: dt.date, games: list[sqlite3.Row]) -> Pick | None:
    rows = _before(con, own.PLAYOUT, day)
    tries: dict[str, list[sqlite3.Row]] = {}
    for r in rows:
        tries.setdefault(r["game_hash"], []).append(r)
    for p in playout.positions(con):
        tried = tries.get(p.game["hash"], [])
        if p.game["date"] >= day.isoformat() or any(r["success"] for r in tried):
            continue
        if tried:
            since = (day - dt.date.fromisoformat(tried[-1]["date"])).days
            if since < WAIT[min(len(tried), len(WAIT)) - 1]:
                continue
        won = swings.find(con, games, swings.WINNING)
        kept = sum(swings.kept(swings.WINNING, s.game) for s in won)
        need = max(LEAST, 1 - kept / len(won)) if won else LEAST
        versus = f" against {p.game['opponent']}" if p.game["opponent"] else ""
        why = (f"You stood {p.score / 100:+.1f}{versus} on {praise.day_text(p.game['date'])} and didn't win. "
               + ("Win it this time." if not tried else "Try it again."))
        return Pick(own.PLAYOUT, need * rest(rows, day), why, p.game["id"])
    return None


def _spot(con: sqlite3.Connection, day: dt.date) -> Pick | None:
    """An older game: the newest ones are the daily analysis' (daily.py)."""
    until = (day - dt.timedelta(days=daily.LEFTOVER)).isoformat()
    for g in spot.games(con):
        kept = spot.attempt(con, g["hash"])
        if g["date"] >= until or (kept is not None and kept["success"] is not None):
            continue
        rows = _before(con, own.SPOT, day)
        recent = rows[-ANSWERS:]
        caught, total = sum(r["score"] for r in recent), sum(r["total"] for r in recent)
        need = max(LEAST, 1 - (caught + 1) / (total + 2))
        versus = f" against {g['opponent']}" if g["opponent"] else ""
        why = f"You haven't gone through your game{versus} of {praise.day_text(g['date'])} yet."
        return Pick(own.SPOT, need * rest(rows, day), why, g["id"])
    return None


def ranked(con: sqlite3.Connection, day: dt.date) -> list[Pick]:
    """What could be done today, the most useful first."""
    games = [g for g in stats.user_games(con, analyzed_only=True) if g["date"] < day.isoformat()]
    found = [p for p in (_hanging(con, day, games), _playout(con, day, games), _spot(con, day)) if p is not None]
    return sorted(found, key=lambda p: -p.score)


def _today(con: sqlite3.Connection, day: dt.date) -> dict | None:
    """The exercise you did today, as the card shows it. The daily game's analysis isn't one: it has its task."""
    iso = day.isoformat()
    seen = daily.review(con, day)
    mine = seen.game["hash"] if seen is not None else ""
    done = {k: [r for r in own.attempts(con, k) if r["date"] == iso and not (k == own.SPOT and r["game_hash"] == mine)]
            for k in TITLES}
    if rows := done[own.PLAYOUT]:
        return _card(own.PLAYOUT, "You won it." if any(r["success"] for r in rows) else
                     "Not won yet. The position comes back in a few days.", done=True)
    if rows := done[own.SPOT]:
        caught, total = sum(r["score"] for r in rows), sum(r["total"] for r in rows)
        return _card(own.SPOT, f"You caught {caught} of {total}." if total else "No mistakes to catch.", done=True)
    if rows := done[own.HANGING]:
        right = sum(bool(r["success"]) for r in rows)
        finished = len(rows) >= POSITIONS
        line = f"{right} of {len(rows)} right." if finished else f"{len(rows)} of {POSITIONS} positions done."
        return _card(own.HANGING, line, done=finished, button="Go on")
    return None


def _card(kind: str, line: str, done: bool = False, button: str = "Start", game_id: int = 0) -> dict:
    return {"kind": kind, "title": TITLES[kind], "line": line, "minutes_text": "Done" if done else f"{MINUTES[kind]} min",
            "button": "" if done else button, "game_id": game_id, "done": done}


def card(con: sqlite3.Connection, day: dt.date) -> dict | None:
    """Today's card, None without an analysed game."""
    started = _today(con, day)
    if started is not None:
        return started
    best = next(iter(ranked(con, day)), None)
    if best is None:
        return None
    line = best.why + (f" {POSITIONS} positions." if best.kind == own.HANGING else "")
    return _card(best.kind, line, game_id=best.game_id)
