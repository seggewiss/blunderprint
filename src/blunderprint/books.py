"""Exercise books: the books, their pages and exercises, and what an answer does to the Drill. No Qt here.

A page is photographed and read on the phone (mobile_books); each diagram that stays in becomes an exercise with its
position. An answer that misses, or is only sound, or a wrong answer from the answer booklet, makes a drill puzzle
with the id 'book:<exercise uid>', so it comes back in the Drill like a missed Lichess puzzle and syncs like one.
Nothing sends these puzzles to Lichess: they have no puzzle attempts of the kind Lichess takes.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import sqlite3

from . import db, srs

BOOK_PREFIX = "book:"  # a drill puzzle of an exercise: 'book:' and the exercise's uid
FIND, OTHER, POSITIONS = "find", "other", "positions"  # what a page asks
TASKS = (FIND, OTHER, POSITIONS)
OPEN, SKIPPED, SOLVED, RIGHT, MISSED, SOUND, WRONG = "open", "skipped", "solved", "right", "missed", "sound", "wrong"
SOLVED_STATUSES = (SOLVED, RIGHT)
REDO_STATUSES = (MISSED, SOUND, WRONG)  # to do again: they are in the Drill
MISS_STATUSES = (MISSED, WRONG)         # counted as misses
ATTEMPT_SOURCE = "book"                 # puzzle_attempts.source of a book's answer: not a Lichess puzzle's 'new'


@dataclasses.dataclass(frozen=True)
class Tally:
    """How a book or a page stands: exercises in all, solved, to redo, missed, skipped and open (skipped counted in open)."""
    total: int
    solved: int
    redo: int
    missed: int
    skipped: int
    open: int

    @property
    def answered(self) -> int:
        return self.solved + self.redo + self.skipped


def tally(statuses: list[str]) -> Tally:
    return Tally(total=len(statuses), solved=sum(s in SOLVED_STATUSES for s in statuses),
                 redo=sum(s in REDO_STATUSES for s in statuses), missed=sum(s in MISS_STATUSES for s in statuses),
                 skipped=statuses.count(SKIPPED), open=sum(s in (OPEN, SKIPPED) for s in statuses))


def is_book_card(puzzle_id: str) -> bool:
    """Whether a drill puzzle came from a book's exercise."""
    return puzzle_id.startswith(BOOK_PREFIX)


def card_source(con: sqlite3.Connection, puzzle_id: str) -> str:
    """Where a book's drill puzzle comes from: 'Stappen, page 14, exercise 2' ('' when its exercise is gone)."""
    row = con.execute("""SELECT b.name, p.number AS page, e.number FROM book_exercises e
                         JOIN book_pages p ON p.uid = e.page_uid JOIN books b ON b.uid = p.book_uid
                         WHERE e.uid=?""", (puzzle_id.removeprefix(BOOK_PREFIX),)).fetchone()
    return f"{row['name']}, page {row['page']}, exercise {row['number']}" if row else ""


def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


# ---------------------------------------------------------------- books

def create(con: sqlite3.Connection, name: str) -> str:
    """A new book; its uid."""
    uid = db.new_uid()
    con.execute("INSERT INTO books(uid, name, created) VALUES (?,?,?)", (uid, name.strip(), _now()))
    con.commit()
    return uid


def rename(con: sqlite3.Connection, uid: str, name: str) -> None:
    con.execute("UPDATE books SET name=? WHERE uid=?", (name.strip(), uid))
    con.commit()


def delete(con: sqlite3.Connection, uid: str) -> None:
    """The book with its pages and exercises. The drill puzzles of its exercises stay in the Drill."""
    con.execute("DELETE FROM book_exercises WHERE page_uid IN (SELECT uid FROM book_pages WHERE book_uid=?)", (uid,))
    con.execute("DELETE FROM book_pages WHERE book_uid=?", (uid,))
    con.execute("DELETE FROM books WHERE uid=?", (uid,))
    con.commit()


def books(con: sqlite3.Connection) -> list[sqlite3.Row]:
    return con.execute("SELECT * FROM books ORDER BY name COLLATE NOCASE, id").fetchall()


def book(con: sqlite3.Connection, uid: str) -> sqlite3.Row | None:
    return con.execute("SELECT * FROM books WHERE uid=?", (uid,)).fetchone()


def find_by_name(con: sqlite3.Connection, name: str) -> str | None:
    """The uid of the book with this name (ignoring case), or None."""
    row = con.execute("SELECT uid FROM books WHERE name=? COLLATE NOCASE", (name.strip(),)).fetchone()
    return row[0] if row else None


def pages(con: sqlite3.Connection, book_uid: str) -> list[sqlite3.Row]:
    return con.execute("SELECT * FROM book_pages WHERE book_uid=? ORDER BY number", (book_uid,)).fetchall()


def page(con: sqlite3.Connection, page_uid: str) -> sqlite3.Row | None:
    return con.execute("SELECT * FROM book_pages WHERE uid=?", (page_uid,)).fetchone()


def page_uid(con: sqlite3.Connection, book_uid: str, number: int) -> str | None:
    """The uid of the book's page with this number, or None."""
    row = con.execute("SELECT uid FROM book_pages WHERE book_uid=? AND number=?", (book_uid, number)).fetchone()
    return row[0] if row else None


def next_number(con: sqlite3.Connection, book_uid: str) -> int:
    """The number after the book's highest saved page (1 for a book with no pages)."""
    row = con.execute("SELECT MAX(number) FROM book_pages WHERE book_uid=?", (book_uid,)).fetchone()
    return (row[0] or 0) + 1


def book_tally(con: sqlite3.Connection, book_uid: str) -> Tally:
    rows = con.execute("""SELECT e.status FROM book_exercises e JOIN book_pages p ON p.uid = e.page_uid
                          WHERE p.book_uid=?""", (book_uid,)).fetchall()
    return tally([r[0] for r in rows])


def next_line(con: sqlite3.Connection) -> str:
    """The Plan's line: the next page of the book saved last, or '' when there are no books."""
    row = con.execute("SELECT book_uid FROM book_pages ORDER BY saved DESC, id DESC LIMIT 1").fetchone()
    if row is None:
        newest = con.execute("SELECT uid FROM books ORDER BY created DESC, id DESC LIMIT 1").fetchone()
        if newest is None:
            return ""
        row = newest
    found = book(con, row[0])
    if found is None:
        return ""
    return f"Next in your books: {found['name']}, page {next_number(con, found['uid'])}."


# ---------------------------------------------------------------- pages and exercises

def save_page(con: sqlite3.Connection, book_uid: str, number: int, fens: list[str], task: str = FIND,
              task_text: str = "") -> str:
    """Save a page with its exercises (one per FEN, in order). A page already there is replaced: an exercise whose FEN
    is still on the page keeps its uid, answer and status; the others are taken off. Returns the page's uid."""
    if task not in TASKS:
        raise ValueError(f"A page asks one of {', '.join(TASKS)}, not {task}.")
    now = _now()
    found = page_uid(con, book_uid, number)
    if found is None:
        found = db.new_uid()
        con.execute("INSERT INTO book_pages(uid, book_uid, number, task, task_text, saved) VALUES (?,?,?,?,?,?)",
                    (found, book_uid, number, task, task_text, now))
    else:
        con.execute("UPDATE book_pages SET task=?, task_text=?, saved=? WHERE uid=?", (task, task_text, now, found))
    old = con.execute("SELECT uid, fen FROM book_exercises WHERE page_uid=? ORDER BY number, id", (found,)).fetchall()
    by_fen: dict[str, list[str]] = {}
    for row in old:
        by_fen.setdefault(row["fen"], []).append(row["uid"])
    kept: set[str] = set()
    for i, fen in enumerate(fens, start=1):
        if by_fen.get(fen):
            uid = by_fen[fen].pop(0)
            con.execute("UPDATE book_exercises SET number=? WHERE uid=?", (i, uid))
            kept.add(uid)
        else:
            con.execute("""INSERT INTO book_exercises(uid, page_uid, number, fen, solution, status, answered, tried)
                           VALUES (?,?,?,?,'',?,'','')""", (db.new_uid(), found, i, fen, OPEN))
    for row in old:
        if row["uid"] not in kept:
            con.execute("DELETE FROM book_exercises WHERE uid=?", (row["uid"],))
    con.commit()
    return found


def exercises(con: sqlite3.Connection, page_uid_: str) -> list[sqlite3.Row]:
    return con.execute("SELECT * FROM book_exercises WHERE page_uid=? ORDER BY number, id", (page_uid_,)).fetchall()


def queue(con: sqlite3.Connection, page_uid_: str) -> list[sqlite3.Row]:
    """The exercises still to do: the open ones in order, then the skipped ones."""
    rows = exercises(con, page_uid_)
    return [r for r in rows if r["status"] == OPEN] + [r for r in rows if r["status"] == SKIPPED]


def page_tally(con: sqlite3.Connection, page_uid_: str) -> Tally:
    return tally([r["status"] for r in exercises(con, page_uid_)])


def answer(con: sqlite3.Connection, uid: str, status: str, tried: str = "", solution: str = "") -> int | None:
    """Record an exercise's one try. solved and right stay as they are; missed, wrong and sound make a drill card
    (missed and wrong come back tomorrow, sound graded Hard as the Drill grades a sound move). solution: the uci of the
    best move, kept for the card (the stored one when empty). Returns the days until the card comes back (None: no
    card)."""
    row = con.execute("SELECT fen, solution FROM book_exercises WHERE uid=?", (uid,)).fetchone()
    if row is None:
        raise KeyError(f"no exercise {uid}")
    solution = solution or row["solution"]
    con.execute("UPDATE book_exercises SET status=?, answered=?, tried=?, solution=? WHERE uid=?",
                (status, _now(), tried, solution, uid))
    days = None
    if status in (*MISS_STATUSES, SOUND) and solution:
        days = _drill(con, uid, row["fen"], solution, status)
    con.commit()
    return days


def skip(con: sqlite3.Connection, uid: str) -> None:
    """Skipped: not solved, no drill card; it stays in the page's queue after the open exercises."""
    con.execute("UPDATE book_exercises SET status=?, answered=?, tried='' WHERE uid=?", (SKIPPED, _now(), uid))
    con.commit()


def _drill(con: sqlite3.Connection, uid: str, fen: str, solution: str, status: str) -> int:
    """The exercise as a drill puzzle: 'book:<uid>', its position and the solution's move, stored as a Lichess puzzle
    drill card is. The answer is logged as a puzzle attempt that stays here (rated 0, synced NULL: nothing sends it to
    Lichess). A missed or wrong one is due tomorrow, as a missed Lichess puzzle is (puzzles.record); a sound one is
    graded Hard through srs.review, as the Drill grades a sound move, so it comes back when the schedule says and a
    sync's srs.replay works out the same day. Returns the days until the card comes back."""
    pid = BOOK_PREFIX + uid
    now = dt.datetime.now()
    today = now.date()
    con.execute("""INSERT OR IGNORE INTO puzzles(id, fen, moves, setup, rating, themes, url, game_url, added)
                   VALUES (?, ?, ?, 0, NULL, 'book', '', '', ?)""", (pid, fen, solution, today.isoformat()))
    con.execute("""INSERT INTO puzzle_attempts(puzzle_id, date, time, angle, win, rated, seconds, source, synced)
                   VALUES (?, ?, ?, '', ?, 0, NULL, ?, NULL)""",
                (pid, today.isoformat(), now.strftime("%H:%M:%S"), int(status == SOUND), ATTEMPT_SOURCE))
    if status == SOUND:
        con.execute("INSERT OR IGNORE INTO puzzle_drill(puzzle_id, due, interval) VALUES (?, ?, 0)",
                    (pid, today.isoformat()))
        return srs.review(con, "puzzle", pid, srs.grade_for(SOUND), at=now).interval
    con.execute("INSERT OR IGNORE INTO puzzle_drill(puzzle_id, due, interval) VALUES (?, ?, 0)",
                (pid, (today + dt.timedelta(days=1)).isoformat()))
    due = con.execute("SELECT due FROM puzzle_drill WHERE puzzle_id=?", (pid,)).fetchone()[0]
    return max(1, (dt.date.fromisoformat(due) - today).days)


def due_redo(con: sqlite3.Connection) -> int:
    """Book exercises in the Drill that are due today."""
    return con.execute("""SELECT COUNT(*) FROM puzzle_drill WHERE puzzle_id LIKE 'book:%' AND due <= ?
                          AND suspended IS NULL""", (db.today(),)).fetchone()[0]
