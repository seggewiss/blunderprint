"""The phone's Books (mobile_books): the Books list, a book, the scan of a page with its fix and save screens, and
solving a page's exercises. The reader and Stockfish are stood in for: diagrams.read_page gives Diagram objects built
here, and analysis.check_attempt / evaluate give canned verdicts."""
from __future__ import annotations

import datetime as dt
import json
import sqlite3

import chess
import numpy as np
import pytest

from blunderprint import analysis, board_svg, books, db, diagrams, mobile_books, mobile_plan, phone, puzzles, srs, training

FENS = ["6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1", "7k/5ppp/8/8/8/8/8/R5K1 w - - 0 1"]
MATE, MISSES_MATE, SOUND_MOVE = "a1a8", "a1a2", "a1b1"  # the solution; a move that lets the mate go; a sound move
OUTCOMES = {MATE: analysis.SOLVED, SOUND_MOVE: analysis.SOUND, MISSES_MATE: analysis.MISTAKE_OUTCOME}


def j(text: str) -> dict:
    return json.loads(text)


def fake_check(engine: object, fen: str, move: chess.Move, game_uci: str | None = None, limit: object = None,
               target_uci: str | None = None, before_cp: int | None = None, prev_cp: int | None = None) -> analysis.Attempt:
    """A verdict by the move: mate is solved, the sound move is sound, the other moves are mistakes."""
    outcome = OUTCOMES.get(move.uci(), analysis.MISTAKE_OUTCOME)
    return analysis.Attempt(ok=outcome == analysis.SOLVED, drop=0.0, verdict="best", best_pv=[chess.Move.from_uci(MATE)],
                            played_pv=[move], outcome=outcome, move_text="Ra8 mates: the king has no square.",
                            try_text="The mate is gone.")


@pytest.fixture(autouse=True)
def fresh(monkeypatch: pytest.MonkeyPatch) -> None:
    """No scan, no exercise and no model left from an earlier test; no Stockfish, no reader."""
    monkeypatch.setattr(mobile_books, "_scan", None)
    monkeypatch.setattr(mobile_books, "_ex", None)
    monkeypatch.setattr(mobile_books, "_model", None)
    monkeypatch.setattr(mobile_books, "_model_file", None)
    monkeypatch.setattr(phone, "engine", lambda: None)
    monkeypatch.setattr(analysis, "evaluate", lambda engine, board, limit: (30, [chess.Move.from_uci(MATE)]))
    monkeypatch.setattr(analysis, "check_attempt", fake_check)
    monkeypatch.setattr(diagrams, "load_image", lambda path: "image")
    monkeypatch.setattr(diagrams.SquareModel, "load", lambda path: "model")


def _symbols(fen: str) -> list[str]:
    board = chess.Board(fen)
    out = []
    for i in range(64):
        piece = board.piece_at(diagrams.square_at(i))
        out.append(piece.symbol() if piece else ".")
    return out


def _diagram(fen: str, unsure: dict[int, float] | None = None, black: bool = False) -> diagrams.Diagram:
    """The reader's diagram for this position: squares in `unsure` are the ones it's not sure of (how sure)."""
    unsure = unsure or {}
    return diagrams.Diagram(outline=np.zeros((4, 32, 2), np.float32), pieces=_symbols(fen),
                            confidence=[unsure.get(i, 1.0) for i in range(64)], unsure=sorted(unsure), problems=[],
                            black_to_move=black)


def _read(monkeypatch: pytest.MonkeyPatch, found: list[diagrams.Diagram]) -> dict:
    monkeypatch.setattr(diagrams, "read_page", lambda image, model, sure=0.97: found)
    return j(mobile_books.scan_read("photo.jpg"))


def _two_diagrams() -> list[diagrams.Diagram]:
    """Diagram 1 is read; diagram 2 has a black bishop on f8 the reader is 62 % sure of."""
    second = _diagram(FENS[1], unsure={5: 0.62})
    second.pieces[5] = "b"
    return [_diagram(FENS[0]), second]


def _book_with_page(con: sqlite3.Connection, name: str = "Stappen", number: int = 14, task: str = books.FIND,
                    task_text: str = "", fens: list[str] | None = None) -> tuple[str, str]:
    book = books.create(con, name)
    return book, books.save_page(con, book, number, fens or FENS, task, task_text)


def _uid(con: sqlite3.Connection, page: str, number: int) -> str:
    return con.execute("SELECT uid FROM book_exercises WHERE page_uid=? AND number=?", (page, number)).fetchone()[0]


# ---------------------------------------------------------------- the Books list and a book

def test_the_books_list_is_empty_until_a_book_is_made(con: sqlite3.Connection) -> None:
    screen = j(mobile_books.books_screen())
    assert screen == {"title": "Books", "scan": "Scan a page",
                      "empty": {"title": "No books yet",
                                "text": "Photograph a page of any book with diagrams. We find the positions; you check them.",
                                "button": "Scan a page"},
                      "redo": None, "books": []}


def test_the_books_list_shows_pages_and_counts(con: sqlite3.Connection) -> None:
    book, page = _book_with_page(con)
    row = j(mobile_books.books_screen())["books"][0]
    assert row == {"uid": book, "name": "Stappen", "line1": "1 page", "line2": "not started"}
    j(mobile_books.exercise_start(page))
    j(mobile_books.exercise_move(MATE))
    assert j(mobile_books.books_screen())["books"][0]["line2"] == "2 exercises · 1 solved · 1 open"


def test_the_redo_card_shows_when_a_missed_exercise_is_due(con: sqlite3.Connection) -> None:
    _book, page = _book_with_page(con, fens=FENS[:1])
    books.answer(con, _uid(con, page, 1), books.MISSED, MISSES_MATE, MATE)
    assert j(mobile_books.books_screen())["redo"] is None  # due tomorrow
    con.execute("UPDATE puzzle_drill SET due=? WHERE puzzle_id LIKE 'book:%'", (db.today(),))
    con.commit()
    assert j(mobile_books.books_screen())["redo"] == {"title": "1 exercise to redo",
                                                      "text": "The ones you missed, due today", "button": "Redo"}


def test_a_book_lists_its_pages_and_its_menu(con: sqlite3.Connection) -> None:
    book, page = _book_with_page(con)
    opened = j(mobile_books.book_open(book))
    assert opened["name"] == "Stappen"
    assert opened["pages"] == [{"uid": page, "title": "Page 14", "line": "not started"}]
    assert opened["menu"] == [{"id": "rename", "label": "Rename book"}, {"id": "delete", "label": "Delete book"}]
    assert opened["delete"] == {"title": "Delete Stappen?",
                                "text": "Its pages and exercises are deleted on all your devices. Cards already in your drill stay.",
                                "confirm": "Delete", "cancel": "Keep it"}


def test_a_book_is_renamed_and_deleted(con: sqlite3.Connection) -> None:
    book, _page = _book_with_page(con)
    assert j(mobile_books.book_rename(book, "Stappen 2"))["name"] == "Stappen 2"
    assert j(mobile_books.book_rename(book, "  "))["name"] == "Stappen 2"  # a blank name keeps the old one
    listed = j(mobile_books.book_delete(book))
    assert listed["books"] == [] and listed["empty"]["title"] == "No books yet"


def test_a_book_page_opens_at_its_first_open_exercise(con: sqlite3.Connection) -> None:
    _book, page = _book_with_page(con)
    books.answer(con, _uid(con, page, 1), books.SOLVED, MATE, MATE)
    view = j(mobile_books.exercise_start(page))
    assert view["title"] == "Exercise 2 of 2"
    assert view["uid"] == _uid(con, page, 2)  # the exercise's own uid, for mobile_setup


def test_each_exercise_view_carries_its_uid(con: sqlite3.Connection) -> None:
    _book, page = _book_with_page(con)
    first = j(mobile_books.exercise_start(page))
    assert first["uid"] == _uid(con, page, 1)
    after_move = j(mobile_books.exercise_move(MATE))
    assert after_move["uid"] == _uid(con, page, 1)
    assert j(mobile_books.exercise_next())["uid"] == _uid(con, page, 2)


def test_a_skipped_exercise_view_carries_the_next_uid(con: sqlite3.Connection) -> None:
    _book, page = _book_with_page(con, fens=FENS + ["7k/6pp/8/8/8/8/8/R5K1 w - - 0 1"])
    j(mobile_books.exercise_start(page))
    assert j(mobile_books.exercise_skip())["uid"] == _uid(con, page, 2)


# ---------------------------------------------------------------- scanning a page

def test_a_photo_with_no_diagrams_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _read(monkeypatch, []) == {"ok": True}
    view = j(mobile_books.scan_view())
    assert view["state"] == "none" and view["title"] == "Scan a page"  # the error card says the title
    assert view["error"]["title"] == "No diagrams on this photo"
    assert view["text"] == "Hold the phone flat over the page, with all four corners in the picture and good light."
    assert view["error"]["buttons"] == [{"id": "retake", "label": "Retake"}, {"id": "cancel", "label": "Cancel"}]


def test_a_photo_that_cannot_be_read_is_no_diagrams(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(image: object, model: object, sure: float = 0.97) -> list[diagrams.Diagram]:
        raise ValueError("not a picture")
    monkeypatch.setattr(diagrams, "read_page", broken)
    assert j(mobile_books.scan_read("photo.heic")) == {"ok": False}
    assert j(mobile_books.scan_view())["state"] == "none"


def test_the_read_page_lists_the_diagrams_to_check(monkeypatch: pytest.MonkeyPatch) -> None:
    _read(monkeypatch, _two_diagrams())
    view = j(mobile_books.scan_view())
    assert view["state"] == "read" and view["error"] is None
    assert view["title"] == "2 diagrams found"
    assert view["text"] == "1 read. 1 to check: 2."
    assert [d["status"] for d in view["diagrams"]] == ["read", "check"]
    assert view["turn_line"] == "White on all 2"
    assert view["primary"] == {"id": "check", "label": "Check 1 diagram"}
    assert view["problem"] == "Check 1 diagram first."
    assert view["book_uid"] == "" and view["new_book"] == "" and view["page"] is None and view["task"] == "find"
    assert view["tasks"][0] == {"id": "find", "title": "Find the move", "text": "We check your answer with Stockfish."}
    assert view["retake"] == "Retake"


def test_the_read_page_says_when_all_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    _read(monkeypatch, [_diagram(FENS[0]), _diagram(FENS[1], black=True)])
    view = j(mobile_books.scan_view())
    assert view["text"] == "All 2 read."
    assert view["primary"] == {"id": "save", "label": "Save page"}
    assert view["turn_line"] == "White on 1, Black on 1"
    assert view["diagrams"][1]["turn"] == "black"


def test_a_blurry_page_asks_to_retake_or_check_by_hand(monkeypatch: pytest.MonkeyPatch) -> None:
    _read(monkeypatch, [_diagram(FENS[0], unsure=dict.fromkeys(range(20), 0.5))])
    view = j(mobile_books.scan_view())
    assert view["state"] == "blurry"
    assert view["error"] == {"title": "1 diagram found, 1 too blurry to read",
                             "text": "Retake the photo, or check those squares by hand.",
                             "buttons": [{"id": "retake", "label": "Retake"}, {"id": "check", "label": "Check by hand"}]}
    assert j(mobile_books.scan_by_hand())["state"] == "read"


def test_a_diagram_opens_with_its_square_to_check(monkeypatch: pytest.MonkeyPatch) -> None:
    _read(monkeypatch, _two_diagrams())
    fix = j(mobile_books.scan_diagram(2))
    assert fix["title"] == "Diagram 2 of 2" and fix["sub"] == "1 square to check"
    assert fix["square"] == "f8"
    assert fix["text"] == "f8: we read a black bishop, 62 % sure."
    assert fix["ask"] == "Tap the piece that stands there in the book."
    assert fix["board"]["fen"] == chess.Board("5b1k/5ppp/8/8/8/8/8/R5K1 w - - 0 1").fen()
    assert fix["leave"] == "Leave it out" and fix["turn"] == "white"
    assert fix["turns"] == [{"id": "white", "label": "White to move"}, {"id": "black", "label": "Black to move"}]
    assert fix["next"] == {"id": "done", "label": "Done"} and fix["problem"] is None
    assert [p["id"] for p in fix["pieces"]][-1] == "." and fix["pieces"][-1]["label"] == "Empty square"
    assert fix["pieces"][0] == {"id": "P", "label": "White pawn"}


def test_a_piece_set_on_the_fix_screen_makes_the_page_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    _read(monkeypatch, _two_diagrams())
    j(mobile_books.scan_diagram(2))
    fix = j(mobile_books.scan_piece("b"))
    assert fix["sub"] == "Looks right"
    assert j(mobile_books.scan_view())["text"] == "All 2 read."


def test_another_square_can_be_picked_and_set(monkeypatch: pytest.MonkeyPatch) -> None:
    _read(monkeypatch, _two_diagrams())
    j(mobile_books.scan_diagram(2))
    fix = j(mobile_books.scan_square("h8"))
    assert fix["square"] == "h8" and fix["text"] == "h8: we read a black king, 100 % sure."
    fix = j(mobile_books.scan_piece("."))  # the king goes: an empty square
    assert fix["sub"] == "1 square to check"  # f8 is still to check: h8 was never unsure
    assert fix["board"]["fen"] == chess.Board("5b2/5ppp/8/8/8/8/8/R5K1 w - - 0 1").fen()


def test_an_impossible_position_says_why_and_blocks_the_save(monkeypatch: pytest.MonkeyPatch) -> None:
    first = _diagram(FENS[0])
    first.pieces[60] = "K"  # a second white king on e1
    _read(monkeypatch, [first])
    view = j(mobile_books.scan_view())
    assert view["diagrams"][0]["status"] == "impossible"
    assert view["problem"] == "Diagram 1 can't be right: White has two kings"
    assert view["primary"] == {"id": "check", "label": "Check 1 diagram"}
    fix = j(mobile_books.scan_diagram(1))
    assert fix["problem"] == {"title": "Diagram 1 can't be right: White has two kings",
                              "text": "Check the marked squares. The page can't be saved until it's fixed or left out."}
    assert j(mobile_books.scan_save())["problem"] == "Diagram 1 can't be right: White has two kings"


def test_a_black_king_missing_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    first = _diagram(FENS[0])
    first.pieces[6] = "."  # the black king on g8 is gone
    _read(monkeypatch, [first])
    assert j(mobile_books.scan_view())["problem"] == "Diagram 1 can't be right: Black has no king"


def test_a_diagram_left_out_is_not_saved_and_can_be_put_back(monkeypatch: pytest.MonkeyPatch) -> None:
    _read(monkeypatch, _two_diagrams())
    fix = j(mobile_books.scan_leave(1))
    assert fix["leave"] == "Put it back"
    assert j(mobile_books.scan_view())["diagrams"][0]["status"] == "out"
    assert j(mobile_books.scan_leave(1))["leave"] == "Leave it out"


def test_the_side_to_move_is_set_from_the_grid(monkeypatch: pytest.MonkeyPatch) -> None:
    _read(monkeypatch, _two_diagrams())
    view = j(mobile_books.scan_turn(2, "black", from_grid=True))
    assert view["turn_line"] == "White on 1, Black on 1"
    assert view["diagrams"][1]["turn"] == "black"
    fix = j(mobile_books.scan_turn(1, "black"))
    assert fix["turn"] == "black" and fix["title"] == "Diagram 1 of 2"


def test_next_goes_to_the_next_square_or_diagram_then_done(monkeypatch: pytest.MonkeyPatch) -> None:
    unsure = {5: 0.62, 6: 0.5}
    second = _diagram(FENS[1], unsure=unsure)
    _read(monkeypatch, [_diagram(FENS[0]), second])
    fix = j(mobile_books.scan_diagram(2))
    assert fix["sub"] == "2 squares to check" and fix["next"] == {"id": "square", "label": "Next: g8"}
    fix = j(mobile_books.scan_next())
    assert fix["square"] == "g8"
    assert fix["next"] == {"id": "square", "label": "Next: f8"}
    fix = j(mobile_books.scan_next())
    assert fix["square"] == "f8" and fix["sub"] == "2 squares to check"  # f8 is still marked: nothing set yet


def test_the_square_to_check_is_highlighted_where_it_is(monkeypatch: pytest.MonkeyPatch) -> None:
    """c7 (the reader's index 10, counted from a8) is the square lit on the board, not its mirror c2."""
    first = _diagram(FENS[0], unsure={10: 0.5})
    _read(monkeypatch, [first])
    fix = j(mobile_books.scan_diagram(1))
    assert fix["square"] == "c7" and fix["text"] == "c7: we read an empty square, 50 % sure."
    assert fix["board"]["svg"] == board_svg.svg(chess.Board(FENS[0]), fill={chess.C7: board_svg.SELECTED_FILL})


def test_a_left_out_diagram_offers_no_square_and_the_read_counts_it(monkeypatch: pytest.MonkeyPatch) -> None:
    _read(monkeypatch, _two_diagrams())
    j(mobile_books.scan_diagram(2))
    fix = j(mobile_books.scan_leave(2))
    assert fix["next"] == {"id": "done", "label": "Done"}
    assert fix["sub"] == "Left out"
    view = j(mobile_books.scan_view())
    assert view["text"] == "1 read. 1 left out."
    assert view["primary"] == {"id": "save", "label": "Save page"}  # left out: nothing to check


def test_the_line_after_a_fix_names_the_new_piece(monkeypatch: pytest.MonkeyPatch) -> None:
    _read(monkeypatch, _two_diagrams())
    j(mobile_books.scan_diagram(2))
    fix = j(mobile_books.scan_piece("b"))
    assert fix["text"] == "f8: now a black bishop."
    fix = j(mobile_books.scan_piece("."))
    assert fix["text"] == "f8: now an empty square."


def test_the_save_blockers_show_on_the_scan_view(monkeypatch: pytest.MonkeyPatch) -> None:
    _read(monkeypatch, _two_diagrams())
    j(mobile_books.scan_diagram(2))
    j(mobile_books.scan_piece("b"))
    assert j(mobile_books.scan_view())["problem"] == "Choose a book or type a name."
    j(mobile_books.scan_set("new_book", "Stappen"))
    assert j(mobile_books.scan_view())["problem"] == "Type the page number."
    j(mobile_books.scan_set("page", ""))
    assert j(mobile_books.scan_view())["problem"] == "Type the page number."
    j(mobile_books.scan_set("page", "14"))
    assert j(mobile_books.scan_view())["problem"] == ""


def test_the_book_and_page_are_chosen_or_typed(monkeypatch: pytest.MonkeyPatch, con: sqlite3.Connection) -> None:
    book, _page = _book_with_page(con)
    _read(monkeypatch, _two_diagrams())
    view = j(mobile_books.scan_set("book_uid", book))
    assert view["books"] == [{"uid": book, "name": "Stappen"}] and view["book_uid"] == book
    view = j(mobile_books.scan_set("new_book", "Yusupov"))
    assert view["new_book"] == "Yusupov" and view["book_uid"] == ""
    assert j(mobile_books.scan_set("page", "15"))["page"] == 15
    assert j(mobile_books.scan_set("page", ""))["page"] is None
    assert j(mobile_books.scan_set("task", "other"))["task"] == "other"
    assert j(mobile_books.scan_set("task_text", "Mate in one"))["task_text"] == "Mate in one"


def test_save_asks_for_a_book_and_a_page(monkeypatch: pytest.MonkeyPatch) -> None:
    _read(monkeypatch, _two_diagrams())
    j(mobile_books.scan_diagram(2))
    j(mobile_books.scan_piece("b"))
    assert j(mobile_books.scan_save())["problem"] == "Choose a book or type a name."
    j(mobile_books.scan_set("new_book", "Stappen"))
    assert j(mobile_books.scan_save())["problem"] == "Type the page number."


def test_a_page_is_saved_with_its_exercises_and_the_photo_is_forgotten(monkeypatch: pytest.MonkeyPatch,
                                                                       con: sqlite3.Connection) -> None:
    _read(monkeypatch, _two_diagrams())
    j(mobile_books.scan_diagram(2))
    j(mobile_books.scan_piece("b"))
    j(mobile_books.scan_set("new_book", "Stappen"))
    j(mobile_books.scan_set("page", 14))
    saved = j(mobile_books.scan_save())
    assert saved["saved"] is True and saved["exists"] is None
    assert saved["title"] == "Page 14 saved: 2 exercises"
    assert saved["text"] == "The photo is deleted from this phone."
    assert saved["buttons"] == [{"id": "solve", "label": "Solve exercise 1"}, {"id": "later", "label": "Later"}]
    assert saved["page_uid"] and saved["problem"] == ""
    book = books.find_by_name(con, "Stappen")
    assert book is not None and books.page_uid(con, book, 14) == saved["page_uid"]
    assert "error" in j(mobile_books.scan_view())  # nothing of the photo is kept


def test_a_page_already_in_the_book_asks_to_replace_it(monkeypatch: pytest.MonkeyPatch, con: sqlite3.Connection) -> None:
    book, page = _book_with_page(con, fens=FENS[:1])
    _read(monkeypatch, [_diagram(FENS[0])])
    j(mobile_books.scan_set("book_uid", book))
    j(mobile_books.scan_set("page", 14))
    asked = j(mobile_books.scan_save())
    assert asked["saved"] is False
    assert asked["exists"] == {"title": "Page 14 is already in Stappen",
                               "text": "Scanning it again replaces the positions. Your answers stay.",
                               "replace": "Replace", "cancel": "Cancel"}
    replaced = j(mobile_books.scan_save(replace=True))
    assert replaced["saved"] is True and replaced["page_uid"] == page


def test_cancel_drops_the_read_page(monkeypatch: pytest.MonkeyPatch) -> None:
    _read(monkeypatch, _two_diagrams())
    assert j(mobile_books.scan_cancel()) == {"cancelled": True}
    assert "error" in j(mobile_books.scan_view())


# ---------------------------------------------------------------- solving a page

def test_an_exercise_opens_with_its_position_and_one_try(con: sqlite3.Connection) -> None:
    book, page = _book_with_page(con)
    view = j(mobile_books.exercise_start(page))
    assert view["title"] == "Exercise 1 of 2" and view["sub"] == "Stappen · page 14"
    assert view["prompt"] == "White to move." and view["hint"] == "Make your move on the screen. One try."
    assert view["answered"] is False and view["kind"] == "find" and view["result"] is None
    assert view["buttons"] == [{"id": "skip", "label": "Skip"}]
    assert view["board"]["fen"] == FENS[0] and MATE in view["board"]["legal"]
    assert view["page_uid"] == page and view["book_uid"] == book


def test_an_illegal_move_is_refused_and_the_exercise_stays_open(con: sqlite3.Connection) -> None:
    _book, page = _book_with_page(con)
    j(mobile_books.exercise_start(page))
    view = j(mobile_books.exercise_move("a2a3"))
    assert view["error"] == "That move isn't legal here." and view["answered"] is False


def test_a_solved_exercise_shows_the_move_and_its_reason(con: sqlite3.Connection) -> None:
    _book, page = _book_with_page(con, task_text="Mate in one")
    j(mobile_books.exercise_start(page))
    view = j(mobile_books.exercise_move(MATE))
    result = view["result"]
    assert result["kind"] == "solved" and result["title"] == "Solved" and result["grade"] is None
    text = phone.plain(result["spans"])
    assert "is the move." in text and "Ra8 mates: the king has no square." in text
    assert result["book"] == "From the book: Mate in one"
    assert view["answered"] is True and view["buttons"] == [{"id": "next", "label": "Next exercise"}]
    assert view["line"]["pos"] == 1 and len(view["line"]["labels"]) == 1
    assert puzzles.get(con, books.BOOK_PREFIX + _uid(con, page, 1)) is None  # a solved exercise makes no card


def test_a_missed_exercise_shows_the_solution_and_comes_back_in_the_drill(con: sqlite3.Connection) -> None:
    _book, page = _book_with_page(con)
    j(mobile_books.exercise_start(page))
    view = j(mobile_books.exercise_move(MISSES_MATE))
    result = view["result"]
    assert result["kind"] == "missed" and result["title"] == "Missed"
    assert phone.plain(result["grade"]) == "Comes back in your drill tomorrow."
    assert phone.plain(result["spans"]) == "You played 1.Ra2. The mate is gone. 1.Ra8# was the move."
    assert view["line"]["pos"] == 0 and view["line"]["labels"]
    pid = books.BOOK_PREFIX + _uid(con, page, 1)
    assert puzzles.get(con, pid)["moves"] == MATE


def test_a_sound_move_is_shown_beside_the_best_and_counts_as_hard(con: sqlite3.Connection) -> None:
    _book, page = _book_with_page(con)
    j(mobile_books.exercise_start(page))
    result = j(mobile_books.exercise_move(SOUND_MOVE))["result"]
    assert result["kind"] == "sound" and result["title"] == "Sound, not the best"
    hard = srs.intervals(None, 0, srs.retention(con))[srs.HARD]  # as the Drill schedules a first answer graded Hard
    assert phone.plain(result["grade"]) == f"Counts as Hard: back {training.days_text(hard)}."
    assert "wins more: it's shown beside yours on the board, with its line." in phone.plain(result["spans"])
    due = con.execute("SELECT due FROM puzzle_drill WHERE puzzle_id=?", (books.BOOK_PREFIX + _uid(con, page, 1),))
    assert due.fetchone()[0] == (dt.date.today() + dt.timedelta(days=hard)).isoformat()


def test_an_answer_booklet_exercise_shows_its_mark_and_is_marked(con: sqlite3.Connection) -> None:
    _book, page = _book_with_page(con, task=books.OTHER, task_text="Find the mate")
    j(mobile_books.exercise_start(page))
    view = j(mobile_books.exercise_move(MISSES_MATE))
    assert view["result"] is None and view["answered"] is False and view["buttons"] == []
    assert view["mark"] == {"title": "Exercise 1: check the answer booklet", "task": "From the book: Find the mate",
                            "text": "Wrong ones stay on the page, to redo.", "right": "Right", "wrong": "Wrong"}
    view = j(mobile_books.exercise_mark(False))
    assert view["result"]["kind"] == "wrong" and view["result"]["title"] == "Wrong"
    assert phone.plain(view["result"]["grade"]) == "Wrong ones stay on the page, to redo."
    # no engine for an answer-booklet page, so no solution to put on a card (see the report: a gap, not a choice)
    assert puzzles.get(con, books.BOOK_PREFIX + _uid(con, page, 1)) is None


def test_an_answer_booklet_page_takes_no_engine(monkeypatch: pytest.MonkeyPatch, con: sqlite3.Connection) -> None:
    def engine_died(*args: object, **kwargs: object) -> None:
        raise RuntimeError("engine process died")
    monkeypatch.setattr(analysis, "evaluate", engine_died)
    monkeypatch.setattr(analysis, "check_attempt", engine_died)
    _book, page = _book_with_page(con, task=books.OTHER, task_text="Mate in two")
    j(mobile_books.exercise_start(page))
    view = j(mobile_books.exercise_move(MATE))
    assert view.get("error") is None and view["mark"]["task"] == "From the book: Mate in two"
    _book2, page2 = _book_with_page(con, name="Yusupov", number=3, task=books.OTHER)
    j(mobile_books.exercise_start(page2))
    view = j(mobile_books.exercise_show())
    assert view.get("error") is None and view["mark"] is not None and view["mark"]["task"] == ""


def test_a_page_saved_as_another_task_keeps_its_kind_and_task_text(monkeypatch: pytest.MonkeyPatch,
                                                                    con: sqlite3.Connection) -> None:
    _read(monkeypatch, _two_diagrams())
    j(mobile_books.scan_diagram(2))
    j(mobile_books.scan_piece("b"))
    j(mobile_books.scan_set("new_book", "Stappen"))
    j(mobile_books.scan_set("page", 14))
    j(mobile_books.scan_set("task", "other"))
    j(mobile_books.scan_set("task_text", "  Mate in two  "))
    assert j(mobile_books.scan_save())["saved"] is True
    book = books.find_by_name(con, "Stappen")
    assert book is not None
    page = books.page_uid(con, book, 14)
    assert page is not None
    row = con.execute("SELECT task, task_text FROM book_pages WHERE uid=?", (page,)).fetchone()
    assert tuple(row) == ("other", "Mate in two")
    assert j(mobile_books.exercise_start(page))["kind"] == "other"


def test_show_the_answer_then_right_keeps_it_out_of_the_drill(con: sqlite3.Connection) -> None:
    _book, page = _book_with_page(con, task=books.OTHER)
    j(mobile_books.exercise_start(page))
    view = j(mobile_books.exercise_show())
    assert view["mark"] is not None
    view = j(mobile_books.exercise_mark(True))
    assert view["result"] == {"kind": "right", "title": "Right", "spans": [], "book": "", "grade": None}
    assert puzzles.get(con, books.BOOK_PREFIX + _uid(con, page, 1)) is None


def test_an_answer_booklet_page_done_says_the_wrong_ones_stay_on_the_page(con: sqlite3.Connection) -> None:
    _book, page = _book_with_page(con, task=books.OTHER)
    j(mobile_books.exercise_start(page))
    j(mobile_books.exercise_show())
    j(mobile_books.exercise_mark(False))
    j(mobile_books.exercise_next())
    j(mobile_books.exercise_show())
    j(mobile_books.exercise_mark(True))
    done = j(mobile_books.exercise_next())["done"]
    assert done["title"] == "Page 14 done: 1 of 2 solved"
    assert done["text"] == "The one marked wrong stays on the page, to redo. Next in this book: page 15."


def test_skip_sets_the_exercise_aside_and_the_next_one_shows(con: sqlite3.Connection) -> None:
    _book, page = _book_with_page(con)
    j(mobile_books.exercise_start(page))
    view = j(mobile_books.exercise_skip())
    assert view["title"] == "Exercise 2 of 2"
    assert books.page_tally(con, page).skipped == 1


def test_the_solution_line_steps_back_and_forth(con: sqlite3.Connection) -> None:
    _book, page = _book_with_page(con)
    j(mobile_books.exercise_start(page))
    j(mobile_books.exercise_move(MISSES_MATE))
    assert j(mobile_books.exercise_step(1))["line"]["pos"] == 1
    assert j(mobile_books.exercise_step(1))["line"]["pos"] == 1  # the line ends here
    assert j(mobile_books.exercise_step(-1))["line"]["pos"] == 0


def test_the_next_exercise_then_the_page_done_view(con: sqlite3.Connection) -> None:
    _book, page = _book_with_page(con)
    j(mobile_books.exercise_start(page))
    j(mobile_books.exercise_move(MATE))
    view = j(mobile_books.exercise_next())
    assert view["title"] == "Exercise 2 of 2"
    j(mobile_books.exercise_move(MISSES_MATE))
    done = j(mobile_books.exercise_next())["done"]
    assert done == {"title": "Page 14 done: 1 of 2 solved",
                    "text": "The one you missed comes back in your drill. Next in this book: page 15.",
                    "next_page": 15,
                    "buttons": [{"id": "scan", "label": "Scan page 15"}, {"id": "books", "label": "Back to Books"}]}


def test_the_page_done_view_counts_the_misses_and_says_none_when_all_are_solved(con: sqlite3.Connection) -> None:
    _book, page = _book_with_page(con)
    j(mobile_books.exercise_start(page))
    j(mobile_books.exercise_move(MISSES_MATE))
    j(mobile_books.exercise_next())
    j(mobile_books.exercise_move(MISSES_MATE))
    done = j(mobile_books.exercise_next())["done"]
    assert done["title"] == "Page 14 done: 0 of 2 solved"
    assert done["text"] == "The 2 you missed come back in your drill. Next in this book: page 15."
    _book2, page2 = _book_with_page(con, name="Yusupov", number=3)
    j(mobile_books.exercise_start(page2))
    j(mobile_books.exercise_move(MATE))
    j(mobile_books.exercise_next())
    j(mobile_books.exercise_move(MATE))
    done = j(mobile_books.exercise_next())["done"]
    assert done["title"] == "Page 3 done: 2 of 2 solved" and done["text"] == "Next in this book: page 4."


def test_a_positions_page_takes_free_moves_and_scores_nothing(con: sqlite3.Connection) -> None:
    _book, page = _book_with_page(con, task=books.POSITIONS)
    view = j(mobile_books.exercise_start(page))
    assert view["title"] == "Position 1 of 2"
    assert view["sub"] == "Play it out: moves are free here, nothing is scored."
    assert view["buttons"] == [{"id": "next", "label": "Next position"}] and view["result"] is None
    view = j(mobile_books.exercise_move("a1a2"))  # a free move: the board goes on from it
    assert view["prompt"] == "Black to move." and view["answered"] is False
    assert j(mobile_books.exercise_move("a2a1"))["error"] == "That move isn't legal here."
    assert j(mobile_books.exercise_next())["title"] == "Position 2 of 2"
    done = j(mobile_books.exercise_next())["done"]
    assert done["title"] == "Page 14 done" and done["text"] == "Next in this book: page 15."
    assert books.page_tally(con, page).open == 2  # nothing scored


def test_the_plan_shows_the_next_page_of_the_book_saved_last(con: sqlite3.Connection) -> None:
    assert j(mobile_plan.plan_screen())["books_line"] == ""
    _book_with_page(con)
    assert j(mobile_plan.plan_screen())["books_line"] == "Next in your books: Stappen, page 15."


def test_the_book_card_is_not_sent_to_lichess(con: sqlite3.Connection) -> None:
    _book, page = _book_with_page(con)
    j(mobile_books.exercise_start(page))
    j(mobile_books.exercise_move(MISSES_MATE))
    pid = books.BOOK_PREFIX + _uid(con, page, 1)
    assert puzzles.get(con, pid) is not None  # the card is in the Drill
    attempt = con.execute("SELECT rated, synced, win, source FROM puzzle_attempts WHERE puzzle_id=?", (pid,)).fetchone()
    assert tuple(attempt) == (0, None, 0, "book")  # the answer stays here
    assert puzzles.unsent(con) == []  # and no Lichess puzzle attempt waits to be sent
