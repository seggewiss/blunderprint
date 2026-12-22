"""Lichess puzzles in the app: the solving rules, what's stored, missed puzzles on a review schedule, sessions.

A puzzle counts as solved when every move was right on the first try (the Lichess rule). Any mating move is
accepted where the solution mates. Missed puzzles become drill cards on the same schedule as your own mistakes.
"""
from __future__ import annotations

import datetime as dt
import math
import re
import sqlite3
from dataclasses import dataclass, field

import chess

from . import db, lichess, plan, srs, stats

# Lichess tags that say how long a puzzle is, where in the game or how big the win, not what it's about
NOT_A_THEME = {"short", "long", "veryLong", "oneMove", "opening", "middlegame", "endgame", "advantage", "crushing",
               "equality", "master", "masterVsMaster", "superGM", "mix"}


def category(themes: str | None, angle: str | None = None) -> str:
    """What a puzzle is about, for its locked card: the theme it was fetched for, else its first tactical theme."""
    if angle and angle not in NOT_A_THEME:
        return lichess.theme_name(angle)
    for t in (themes or "").split():
        if t not in NOT_A_THEME:
            return lichess.theme_name(t)
    return ""


# ---------------------------------------------------------------------------------------------- words
# The Puzzles panel (ui/puzzles_tab.py) and the phone's puzzles (mobile_puzzles.py) say these, one copy.

NOTE_MISSED = "Lichess counts any other move as a miss. It comes back in the Drill tomorrow."
NOTE_SKIPPED = "Counted as missed. It comes back in the Drill tomorrow."
SKIP_NOTE = "One wrong move ends the puzzle, and so does Skip."
CHOOSE = "Choose a theme and press Start puzzles."
LOADING = "Loading puzzles from Lichess…"
NO_NEW = "No new puzzles"
NO_NEW_TEXT = ("Lichess sent only puzzles you've already played here. Choose another theme or difficulty and "
               "press Start puzzles.")
LOAD_FAILED = "Couldn't load puzzles"
TRY_AGAIN = "Press Start puzzles to try again."
SESSION_DONE = "Session done"
SESSION_ENDED = "Session ended"
AGAIN_TEXT = "Press Enter for the same again, or choose another theme above."
NEXT = "Next puzzle"
FINISH = "Finish session"
FOCUS_LABEL = "This week's focus"
SOLVED_TITLE = "✓ Solved"
MISSED_TITLE = "Missed"
SKIPPED_TITLE = "Skipped"


def focus_label(themes: list[str]) -> str:
    """'This week's focus: Hanging piece, Trapped piece': the first line of the theme list."""
    return f"{FOCUS_LABEL}: " + ", ".join(lichess.theme_name(t) for t in themes)


def puzzle_heading(n: int, count: int) -> str:
    return f"Puzzle {n} of {count}"


def more_label(count: int) -> str:
    return f"{count} more"


def rating_text(rating: int | None) -> str:
    """The puzzle's Lichess rating, as the locked puzzle shows it."""
    return f"Puzzle rating {rating or '?'}"


def solution_title(move: str) -> str:
    return f"The solution: {move}"


def result_title(kind: str, move: str = "") -> str:
    """'✓ Solved: 5.Nxe5', 'Missed: 5...h6' or 'Skipped' (kind: 'solved', 'missed' or 'skipped')."""
    title = {"solved": SOLVED_TITLE, "skipped": SKIPPED_TITLE}.get(kind, MISSED_TITLE)
    return f"{title}: {move}" if move else title


def session_label(s: Session, answered: bool) -> str:
    """The session bar: 'Puzzles · puzzle 3 of 10 · 2 solved', or 'Puzzles · 2 of 10 done · 2 solved' once locked."""
    solved = sum(1 for d in s.done if d[2])
    if answered:
        return f"{s.title} · {len(s.done)} of {s.count} done · {solved} solved"
    return f"{s.title} · puzzle {min(len(s.done) + 1, s.count)} of {s.count} · {solved} solved"


def session_summary(n: int, solved: int) -> str:
    return f"{n} puzzles, {solved} solved."


def rating_change(diffs: list[int]) -> str:
    """' Lichess rating +12.' for a session's rated puzzles, '' when there are none."""
    return f" Lichess rating {sum(diffs):+d}." if diffs else ""


# ---------------------------------------------------------------------------------------------- solving

class Solver:
    """Plays one puzzle: `moves` alternate opponent/player when `setup`, else player/opponent."""

    def __init__(self, fen: str, moves: str | list[str], setup: bool):
        self.start = chess.Board(fen)
        self.moves = [chess.Move.from_uci(m) for m in (moves.split() if isinstance(moves, str) else moves)]
        self.setup = bool(setup)
        self.board = self.start.copy()
        self.i = 0
        self.player = (not self.start.turn) if self.setup else self.start.turn
        self.missed = False

    def setup_move(self) -> chess.Move | None:
        """The opponent's move that starts the puzzle (played once, before the player moves)."""
        if self.setup and self.i == 0:
            return self._push()
        return None

    def _push(self) -> chess.Move:
        move = self.moves[self.i]
        self.board.push(move)
        self.i += 1
        return move

    @property
    def done(self) -> bool:
        return self.i >= len(self.moves)

    def try_move(self, move: chess.Move) -> str:
        """'wrong', 'correct' (the opponent answers next) or 'solved'."""
        expected = self.moves[self.i]
        after = self.board.copy(stack=False)
        after.push(move)
        if move != expected and not after.is_checkmate():
            self.missed = True
            return "wrong"
        self.board.push(move)
        self.i += 1
        if after.is_checkmate():
            self.i = len(self.moves)
        return "solved" if self.done else "correct"

    def reply(self) -> chess.Move | None:
        return None if self.done else self._push()

    def rest_san(self) -> str:
        """The rest of the solution from the current position, in SAN with move numbers."""
        board = self.board.copy()
        return board.variation_san(self.moves[self.i:]) if not self.done else ""


# ---------------------------------------------------------------------------------------------- storage

def store(con: sqlite3.Connection, p: dict) -> None:
    con.execute("""INSERT OR IGNORE INTO puzzles(id, fen, moves, setup, rating, themes, url, game_url, added)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (p["id"], p["fen"], p["moves"], p["setup"], p.get("rating"), p.get("themes", ""), p.get("url", ""),
                 p.get("game_url", ""), db.today()))
    con.commit()


def record(con: sqlite3.Connection, puzzle_id: str, angle: str, win: bool, rated: bool, seconds: float | None,
           source: str = "new") -> int:
    now = dt.datetime.now()
    cur = con.execute("""INSERT INTO puzzle_attempts(puzzle_id, date, time, angle, win, rated, seconds, source, synced)
                         VALUES (?,?,?,?,?,?,?,?,?)""",
                      (puzzle_id, now.date().isoformat(), now.strftime("%H:%M:%S"), angle, int(win), int(rated),
                       None if seconds is None else round(seconds, 1), source, 0 if rated else None))
    if not win and source == "new":
        con.execute("INSERT OR IGNORE INTO puzzle_drill(puzzle_id, due, interval) VALUES (?,?,0)",
                    (puzzle_id, (dt.date.today() + dt.timedelta(days=1)).isoformat()))
    con.commit()
    return cur.lastrowid


def unsent(con: sqlite3.Connection) -> list[sqlite3.Row]:
    return con.execute("""SELECT id, puzzle_id, angle, win FROM puzzle_attempts
                          WHERE rated=1 AND synced=0 ORDER BY id""").fetchall()


def mark_sent(con: sqlite3.Connection, attempt_ids: list[int], diffs: dict[str, int], rating: int | None) -> None:
    for aid in attempt_ids:
        pid = con.execute("SELECT puzzle_id FROM puzzle_attempts WHERE id=?", (aid,)).fetchone()[0]
        con.execute("UPDATE puzzle_attempts SET synced=1, rating_diff=?, rating_after=? WHERE id=?",
                    (diffs.get(pid), rating, aid))
    if rating:
        db.put("lichess_puzzle_rating", str(int(rating)), con)
    con.commit()


def mark_local(con: sqlite3.Connection, attempt_ids: list[int]) -> None:
    """Lichess refused these results for good (not a network problem): keep them here only."""
    con.executemany("UPDATE puzzle_attempts SET synced=-1 WHERE id=?", [(a,) for a in attempt_ids])
    con.commit()


def seen_ids(con: sqlite3.Connection) -> set[str]:
    return {r[0] for r in con.execute("SELECT DISTINCT puzzle_id FROM puzzle_attempts")}


def get(con: sqlite3.Connection, puzzle_id: str):
    return con.execute("SELECT * FROM puzzles WHERE id=?", (puzzle_id,)).fetchone()


# ---------------------------------------------------------------------------------------------- missed puzzles

def due_cards(con: sqlite3.Connection, include_all: bool = False) -> list[sqlite3.Row]:
    q = """SELECT d.*, p.fen, p.moves, p.setup, p.rating, p.themes, p.url, p.game_url
           FROM puzzle_drill d JOIN puzzles p ON p.id = d.puzzle_id WHERE d.suspended IS NULL"""
    params: list = []
    if not include_all:
        q += " AND d.due <= ?"
        params.append(db.today())
    return con.execute(q + " ORDER BY d.due, d.interval, d.puzzle_id", params).fetchall()


def due_count(con: sqlite3.Connection) -> int:
    return con.execute("SELECT COUNT(*) FROM puzzle_drill WHERE due <= ? AND suspended IS NULL",
                       (db.today(),)).fetchone()[0]


def repeat(con: sqlite3.Connection, puzzle_id: str, grade: int, hints: int = 0,
           seconds: float | None = None) -> srs.Review:
    """A missed puzzle answered again in the Drill: logged as a review (srs.py) and as a puzzle attempt."""
    r = srs.review(con, "puzzle", puzzle_id, grade, hints=hints, seconds=seconds)
    con.execute("""INSERT INTO puzzle_attempts(puzzle_id, date, time, angle, win, rated, source, synced)
                   VALUES (?,?,?,?,?,0,'repeat',NULL)""",
                (puzzle_id, db.today(), dt.datetime.now().strftime("%H:%M:%S"), "", int(grade != srs.AGAIN)))
    con.commit()
    return r


def undo_repeat(con: sqlite3.Connection, review_id: int) -> None:
    """Take back a repeat: the review and the attempt it logged."""
    r = srs.undo(con, review_id)
    if r is not None and r["puzzle_id"]:
        con.execute("""DELETE FROM puzzle_attempts WHERE id = (SELECT MAX(id) FROM puzzle_attempts
                       WHERE puzzle_id=? AND source='repeat')""", (r["puzzle_id"],))
        con.commit()


def schedule(con: sqlite3.Connection, puzzle_id: str, success: bool) -> str:
    return repeat(con, puzzle_id, srs.GOOD if success else srs.AGAIN).due


# ---------------------------------------------------------------------------------------------- sessions

@dataclass
class Session:
    themes: list[str]
    count: int
    why: str = ""                 # where the themes come from, shown to the player
    task_id: int | None = None    # the plan task this session ticks off when it's done
    title: str = "Puzzles"
    started: float = 0.0
    done: list[tuple[str, str, bool]] = field(default_factory=list)  # (puzzle id, theme, solved)

    def describe(self) -> str:
        return f"{self.count} puzzles: " + ", ".join(lichess.theme_name(t) for t in self.themes)


def focus_themes(con: sqlite3.Connection) -> tuple[list[str], str]:
    """This week's themes: the coach's latest review, else the top mistake category, else hanging pieces."""
    from . import coach
    _row, rv = coach.latest_review(con)
    if rv:
        found = lichess.themes_in(rv.get("puzzle_theme", ""))
        if found:
            return found, "this week's focus (coach review)"
    f = stats.focus(con)
    cat = f[0] if f else "Hung a piece"
    found = lichess.themes_in(plan.FOCUS[cat][2])
    return (found or ["mix"]), ("this week's focus" if f else "the starting focus")


def count_in(text: str, minutes: int) -> int:
    m = re.search(r"(\d+)\s*(?:lichess\s+)?puzzles?", text or "", re.I)
    if m:
        return max(1, min(100, int(m.group(1))))
    return max(5, min(100, int(minutes or 10)))


def session_for_task(con: sqlite3.Connection, task) -> Session:
    text = f"{task['title']}. {task['detail'] or ''}"
    named = lichess.themes_in(text)
    if named:
        themes, why = named, "named in the task"
    else:
        themes, why = focus_themes(con)
    return Session(themes=themes, count=count_in(text, task["minutes"]), why=why, task_id=task["id"],
                   title=task["title"])


def is_puzzle_task(task) -> bool:
    return task["area"] == "Puzzles"


def per_theme_batch(count: int, n_themes: int) -> int:
    return max(3, min(50, math.ceil(count / max(1, n_themes)) + 2))


def finish_session(con: sqlite3.Connection, s: Session, elapsed_min: float) -> str:
    """Log the session: tick off its plan task, or log the minutes it took. Returns a sentence for the player."""
    n, solved = len(s.done), sum(1 for d in s.done if d[2])
    if not n:
        return ""
    today = db.today()
    if s.task_id is not None and n >= s.count:
        task = con.execute("SELECT * FROM plan_tasks WHERE id=?", (s.task_id,)).fetchone()
        if task is not None:
            ticked = con.execute("SELECT 1 FROM training_log WHERE date=? AND plan_task=?",
                                 (today, s.task_id)).fetchone()
            if not ticked:
                con.execute("INSERT INTO training_log(date, area, minutes, task, note, plan_task) VALUES (?,?,?,?,?,?)",
                            (today, task["area"], task["minutes"], task["title"],
                             f"{n} Lichess puzzles, {solved} solved", s.task_id))
                con.commit()
            return f"'{task['title']}' is ticked off on Today."
    minutes = max(1, round(elapsed_min))
    con.execute("INSERT INTO training_log(date, area, minutes, task, note) VALUES (?,?,?,?,?)",
                (today, "Puzzles", minutes, "Lichess puzzles", f"{n} puzzles, {solved} solved"))
    con.commit()
    return f"{minutes} min of puzzles logged for today."


def summary(con: sqlite3.Connection, days: int = 30) -> dict:
    """New puzzles (not repeats) of the last `days` days: totals and per theme, for the tab and the coach."""
    since = (dt.date.today() - dt.timedelta(days=days - 1)).isoformat()
    rows = con.execute("""SELECT a.*, p.themes, p.rating FROM puzzle_attempts a JOIN puzzles p ON p.id = a.puzzle_id
                          WHERE a.source='new' AND a.date >= ? ORDER BY a.id""", (since,)).fetchall()
    per: dict[str, list[int]] = {}
    for r in rows:
        for t in set((r["themes"] or "").split()) | ({r["angle"]} if r["angle"] and r["angle"] != "mix" else set()):
            if t in ("short", "long", "veryLong", "oneMove", "crushing", "advantage", "middlegame", "master",
                     "masterVsMaster", "superGM", "equality", "mate"):
                continue  # too general to say anything about a weakness
            acc = per.setdefault(t, [0, 0])
            acc[0] += 1
            acc[1] += r["win"]
    secs = [r["seconds"] for r in rows if r["seconds"]]
    rated = [r["rating_after"] for r in rows if r["rating_after"]]
    repeats = con.execute("SELECT COUNT(*), COALESCE(SUM(win), 0) FROM puzzle_attempts WHERE source='repeat' AND date >= ?",
                          (since,)).fetchone()
    return {
        "days": days, "n": len(rows), "solved": sum(r["win"] for r in rows),
        "avg_rating": round(sum(r["rating"] for r in rows if r["rating"]) / max(1, sum(1 for r in rows if r["rating"])))
        if rows else None,
        "avg_seconds": round(sum(secs) / len(secs)) if secs else None,
        "rating_first": rated[0] if rated else None, "rating_last": rated[-1] if rated else None,
        "themes": sorted(per.items(), key=lambda kv: -kv[1][0]),
        "repeats": repeats[0], "repeats_solved": repeats[1],
        "days_played": len({r["date"] for r in rows}),
    }
