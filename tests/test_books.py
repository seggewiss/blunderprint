"""Exercise books (books.py): pages and their exercises, replacing a page, what an answer does to the Drill, the Drill's
book and Lichess filters, the Plan's line and the sync tables. No engine and no photos here."""
from __future__ import annotations

import datetime as dt
import json
import sqlite3

import chess

from blunderprint import books, db, mobile_plan, puzzles, srs, sync, training

FENS = ["6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1", "7k/5ppp/8/8/8/8/8/R5K1 w - - 0 1", "k7/8/1K6/8/8/8/8/Q7 w - - 0 1"]
TOMORROW = (dt.date.today() + dt.timedelta(days=1)).isoformat()


def _page(con: sqlite3.Connection, name: str = "Stappen", number: int = 14, fens: list[str] | None = None,
          task: str = books.FIND, task_text: str = "") -> tuple[str, str]:
    """A book with one page of exercises: (book uid, page uid)."""
    book = books.create(con, name)
    return book, books.save_page(con, book, number, list(fens or FENS[:2]), task, task_text)


def _ex(con: sqlite3.Connection, page: str, number: int) -> str:
    return con.execute("SELECT uid FROM book_exercises WHERE page_uid=? AND number=?", (page, number)).fetchone()[0]


def _drill_due(con: sqlite3.Connection, pid: str) -> sqlite3.Row:
    return con.execute("SELECT * FROM puzzle_drill WHERE puzzle_id=?", (pid,)).fetchone()


def test_a_page_keeps_its_exercises_in_order(con: sqlite3.Connection) -> None:
    book, page = _page(con)
    rows = books.exercises(con, page)
    assert [r["number"] for r in rows] == [1, 2]
    assert [r["fen"] for r in rows] == FENS[:2]
    assert all(r["status"] == "open" and r["solution"] == "" for r in rows)
    assert books.page_tally(con, page) == books.Tally(total=2, solved=0, redo=0, missed=0, skipped=0, open=2)
    assert books.book_tally(con, book).total == 2
    assert books.next_number(con, book) == 15
    assert books.page_uid(con, book, 14) == page and books.page_uid(con, book, 15) is None


def test_a_book_is_found_by_name_ignoring_case(con: sqlite3.Connection) -> None:
    book, _page_uid = _page(con, "Stappen")
    assert books.find_by_name(con, "stappen ") == book
    assert books.find_by_name(con, "Yusupov") is None


def test_replacing_a_page_keeps_the_answers_of_the_positions_that_stay(con: sqlite3.Connection) -> None:
    book, page = _page(con)
    kept = _ex(con, page, 1)
    books.answer(con, kept, books.SOLVED, tried="a1a8", solution="a1a8")
    assert books.save_page(con, book, 14, [FENS[0], FENS[2]]) == page  # the page keeps its uid
    rows = {r["fen"]: r for r in books.exercises(con, page)}
    assert rows[FENS[0]]["uid"] == kept and rows[FENS[0]]["status"] == "solved" and rows[FENS[0]]["number"] == 1
    assert rows[FENS[2]]["status"] == "open" and rows[FENS[2]]["number"] == 2
    assert FENS[1] not in rows and books.page_tally(con, page).total == 2


def test_counts_per_book(con: sqlite3.Connection) -> None:
    book, page = _page(con, fens=FENS)
    books.answer(con, _ex(con, page, 1), books.SOLVED, "a1a8", "a1a8")
    books.answer(con, _ex(con, page, 2), books.MISSED, "a1a2", "a1a8")
    t = books.book_tally(con, book)
    assert (t.total, t.solved, t.redo, t.missed, t.open) == (3, 1, 1, 1, 1)
    assert t.answered == 2


def test_a_missed_exercise_is_a_drill_puzzle_due_tomorrow(con: sqlite3.Connection) -> None:
    _book, page = _page(con)
    uid = _ex(con, page, 1)
    books.answer(con, uid, books.MISSED, tried="a1a2", solution="a1a8")
    pid = books.BOOK_PREFIX + uid
    puzzle = puzzles.get(con, pid)
    assert puzzle["fen"] == FENS[0] and puzzle["moves"] == "a1a8" and puzzle["setup"] == 0
    assert puzzle["themes"] == "book" and puzzle["url"] == ""
    assert _drill_due(con, pid)["due"] == TOMORROW
    row = con.execute("SELECT status, tried FROM book_exercises WHERE uid=?", (uid,)).fetchone()
    assert (row["status"], row["tried"]) == ("missed", "a1a2")
    assert puzzles.unsent(con) == []  # nothing rated: nothing goes to Lichess


def test_a_wrong_answer_from_the_booklet_is_a_drill_puzzle_due_tomorrow(con: sqlite3.Connection) -> None:
    _book, page = _page(con)
    uid = _ex(con, page, 2)
    books.answer(con, uid, books.WRONG, tried="", solution="a1a8")
    assert _drill_due(con, books.BOOK_PREFIX + uid)["due"] == TOMORROW


def test_a_sound_move_is_graded_hard_as_the_drill_grades_it(con: sqlite3.Connection) -> None:
    _book, page = _page(con)
    uid = _ex(con, page, 1)
    hard = srs.intervals(None, 0, srs.retention(con))[srs.HARD]  # a first answer graded Hard, as in the Drill
    assert books.answer(con, uid, books.SOUND, tried="a1b1", solution="a1a8") == hard
    pid = books.BOOK_PREFIX + uid
    row = _drill_due(con, pid)
    assert row["due"] == (dt.date.today() + dt.timedelta(days=hard)).isoformat() and row["interval"] == hard
    grade = con.execute("SELECT grade FROM drill_reviews WHERE puzzle_id=?", (pid,)).fetchone()[0]
    assert grade == srs.HARD == srs.grade_for("sound")
    srs.replay(con, "puzzle", pid)  # a sync works the schedule out again from the log: the same day
    assert tuple(_drill_due(con, pid)) == tuple(row)
    attempt = con.execute("SELECT rated, synced, win, source FROM puzzle_attempts WHERE puzzle_id=?", (pid,)).fetchone()
    assert tuple(attempt) == (0, None, 1, "book")
    assert puzzles.unsent(con) == []


def test_a_solved_exercise_makes_no_card(con: sqlite3.Connection) -> None:
    _book, page = _page(con)
    uid = _ex(con, page, 1)
    books.answer(con, uid, books.SOLVED, tried="a1a8", solution="a1a8")
    assert puzzles.get(con, books.BOOK_PREFIX + uid) is None
    assert con.execute("SELECT COUNT(*) FROM puzzle_drill").fetchone()[0] == 0


def test_skipped_exercises_come_after_the_open_ones_and_make_no_card(con: sqlite3.Connection) -> None:
    _book, page = _page(con, fens=FENS)
    first = _ex(con, page, 1)
    books.skip(con, first)
    assert [r["number"] for r in books.queue(con, page)] == [2, 3, 1]
    assert books.page_tally(con, page).skipped == 1
    assert puzzles.get(con, books.BOOK_PREFIX + first) is None


def test_deleting_a_book_takes_its_pages_and_exercises_but_not_the_drill_cards(con: sqlite3.Connection) -> None:
    book, page = _page(con)
    uid = _ex(con, page, 1)
    books.answer(con, uid, books.MISSED, tried="a1a2", solution="a1a8")
    books.delete(con, book)
    assert books.book(con, book) is None
    assert books.pages(con, book) == []
    assert con.execute("SELECT COUNT(*) FROM book_exercises").fetchone()[0] == 0
    assert puzzles.get(con, books.BOOK_PREFIX + uid) is not None


def test_rename_keeps_the_pages(con: sqlite3.Connection) -> None:
    book, page = _page(con)
    books.rename(con, book, "  Yusupov ")
    renamed, kept = books.book(con, book), books.page(con, page)
    assert renamed is not None and kept is not None
    assert renamed["name"] == "Yusupov"
    assert kept["number"] == 14


def _lichess_miss(con: sqlite3.Connection, pid: str = "abc12") -> None:
    """A missed Lichess puzzle, due today."""
    puzzles.store(con, {"id": pid, "fen": FENS[2], "moves": "a1a8", "setup": 1, "rating": 1400,
                        "themes": "mateIn1 mate", "url": "", "game_url": ""})
    puzzles.record(con, pid, "", win=False, rated=False, seconds=None)
    con.execute("UPDATE puzzle_drill SET due=? WHERE puzzle_id=?", (db.today(), pid))
    con.commit()


def test_the_drill_filters_keep_book_cards_apart_from_lichess_puzzles(con: sqlite3.Connection) -> None:
    _lichess_miss(con)
    _book, page = _page(con, fens=[FENS[0]])
    pid = books.BOOK_PREFIX + _ex(con, page, 1)
    books.answer(con, _ex(con, page, 1), books.MISSED, "a1a2", "a1a8")
    con.execute("UPDATE puzzle_drill SET due=? WHERE puzzle_id=?", (db.today(), pid))
    con.commit()

    def ids(category: str | None) -> list[str]:
        return sorted(c["puzzle_id"] for c in training.due_cards(con, None, category=category)[0])

    assert training.BOOK_FILTER == "book"
    assert ids(None) == sorted(["abc12", pid])
    assert ids(training.BOOK_FILTER) == [pid]
    assert ids(training.PUZZLE_FILTER) == ["abc12"]


def test_the_drill_counts_book_cards_with_the_puzzles(con: sqlite3.Connection) -> None:
    _book, page = _page(con, fens=[FENS[0]])
    books.answer(con, _ex(con, page, 1), books.MISSED, "a1a2", "a1a8")
    con.execute("UPDATE puzzle_drill SET due=? WHERE puzzle_id LIKE 'book:%'", (db.today(),))
    con.commit()
    assert books.due_redo(con) == 1
    assert training.counter_text(con, None).startswith("1 due today")
    assert [c["puzzle_id"] for c in training.due_cards(con, None)[0]] == [books.BOOK_PREFIX + _ex(con, page, 1)]


def test_a_book_card_says_where_it_comes_from(con: sqlite3.Connection) -> None:
    card = {"kind": "puzzle", "puzzle_id": "book:x", "attempts": 0, "rating": None, "themes": "book"}
    assert training.category_parts(card, "missed", []) == ("From your book", "first time in the Drill", [])


def test_a_book_card_as_pgn_names_its_book_not_lichess(con: sqlite3.Connection) -> None:
    book, page = _page(con, fens=[FENS[0]])
    uid = _ex(con, page, 1)
    books.answer(con, uid, books.MISSED, "a1a2", "a1a8")
    con.execute("UPDATE puzzle_drill SET due=?", (db.today(),))
    con.commit()
    card = training.due_cards(con, None, category=training.BOOK_FILTER)[0][0]
    start = chess.Board(FENS[0])
    sol = ([chess.Move.from_uci("a1a8")], "", 0)
    text, name = training.pgn(con, card, start, [chess.Move.from_uci("a1a2")], "missed", "", sol)
    assert '[Event "From your book: Stappen, page 14, exercise 1"]' in text and "Lichess" not in text
    assert name.endswith(".pgn") and "Lichess" not in name and "Stappen" in name
    books.delete(con, book)  # the card stays; its book is gone
    text, name = training.pgn(con, card, start, [], "missed", "", sol)
    assert '[Event "From your book"]' in text and name == "From your book.pgn"


def test_the_plan_line_names_the_next_page_of_the_book_saved_last(con: sqlite3.Connection) -> None:
    assert books.next_line(con) == ""
    _page(con, "Stappen", 14)
    assert books.next_line(con) == "Next in your books: Stappen, page 15."
    _page(con, "Yusupov", 3)
    assert books.next_line(con) == "Next in your books: Yusupov, page 4."
    assert json.loads(mobile_plan.plan_screen())["books_line"] == "Next in your books: Yusupov, page 4."


def test_the_books_are_synced_as_rows_keyed_by_uid(con: sqlite3.Connection) -> None:
    names = [t.name for t in sync.TABLES]
    assert names.index("books") < names.index("book_pages") < names.index("book_exercises")
    for name in ("books", "book_pages", "book_exercises"):
        assert sync.BY_NAME[name].uid == "random" and sync.BY_NAME[name].key == ("uid",)
    book, _page_uid = _page(con)
    rows = [r for r in sync.snapshot(con) if r["t"] == "books"]
    assert rows and rows[0]["k"] == book and rows[0]["d"]["name"] == "Stappen"
    assert any(r["t"] == "book_exercises" for r in sync.snapshot(con))
