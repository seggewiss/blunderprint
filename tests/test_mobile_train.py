"""The phone's Train screen and Drill (mobile_train.py) on a throwaway database: the cards the phone shows and the ones
that wait for the PC, one try and its verdict, the solution's line, Skip, Train 10 min's end, puzzles in the Drill, and
that the phone never touches another level's solutions. The Stockfish check is stood in for, except in the engine test."""
from __future__ import annotations

import json
import sqlite3

import chess
import pytest

from blunderprint import analysis, db, human, mobile_train, pgnio, phone, puzzles, training

PGN = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.12.10"]
[White "OpponentOne"]
[Black "TestPlayer"]
[Result "0-1"]

1. Nf3 d5 2. d4 Nf6 3. b3 e6 4. c4 Bb4+ 0-1
"""


def _after(*sans: str) -> chess.Board:
    board = chess.Board()
    for san in sans:
        board.push_san(san)
    return board


@pytest.fixture
def cards(con: sqlite3.Connection) -> int:
    """Two due game cards: Black's 2...Nf6 (ply 3: the game's mistake, Bf5 wanted) and White's 3.b3 (ply 4)."""
    gid = pgnio.import_text(con, PGN, ["TestPlayer"])[0][0]
    con.execute("""INSERT INTO moves(game_id, ply, color, san, uci, fen_before, eval_before, eval_after, best_uci,
                                     best_san, best_line, reply_line, judgement, category)
                   VALUES (?, 3, 'black', 'Nf6', 'g8f6', ?, 20, 150, 'c8f5', 'Bf5', '2... Bf5 3. c4', '3. c4 e6',
                           'mistake', 'Hung a piece')""", (gid, _after("Nf3", "d5", "d4").fen()))
    con.execute("""INSERT INTO moves(game_id, ply, color, san, uci, fen_before, best_uci, best_san, best_line,
                                     judgement, category)
                   VALUES (?, 4, 'white', 'b3', 'b2b3', ?, 'b2b3', 'b3', '4. b3', 'mistake', 'Opening')""",
                (gid, _after("Nf3", "d5", "d4", "Nf6").fen()))
    for ply in (3, 4):
        con.execute("INSERT INTO drill(game_id, ply, due) VALUES (?, ?, ?)", (gid, ply, db.today()))
    con.commit()
    return gid


def _human_row(con: sqlite3.Connection, gid: int, ply: int, level: int, uci: str | None) -> None:
    con.execute("""INSERT INTO drill_human(game_id, ply, level, uci, san, line, cp, game_cp, p, considered)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""", (gid, ply, level, uci, "Bf5" if uci else "", "2... Bf5", 20, -50,
                                                     0.3, "c8f5:30.0"))
    con.commit()


@pytest.fixture
def canned(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stands in for Stockfish: a try at 2...e6 is a mistake that loses a pawn, and the solution is 2...Bf5 3.e3."""
    def check(_engine, fen, move, game_uci, target_uci=None, before_cp=None, prev_cp=None):
        tried, reply = chess.Move.from_uci("e7e6"), chess.Move.from_uci("c2c4")
        bf5, e3 = chess.Move.from_uci("c8f5"), chess.Move.from_uci("e2e3")
        return analysis.Attempt(ok=False, drop=20.0, verdict="mistake", cp_played=-300, played_pv=[tried, reply],
                                best_pv=[bf5, e3], outcome=analysis.MISTAKE_OUTCOME, move_text="Bf5 develops the bishop.",
                                try_text="In that line you lose a pawn: 3. c4.")
    monkeypatch.setattr(analysis, "check_attempt", check)
    monkeypatch.setattr(phone, "engine", lambda: None)


def _puzzle(con: sqlite3.Connection, pid: str, fen: str, moves: str, setup: int) -> None:
    puzzles.store(con, {"id": pid, "fen": fen, "moves": moves, "setup": setup, "rating": 1400, "themes": "opening",
                        "url": "", "game_url": ""})
    puzzles.record(con, pid, "", win=False, rated=False, seconds=None)
    con.execute("UPDATE puzzle_drill SET due=? WHERE puzzle_id=?", (db.today(), pid))
    con.commit()


# ------------------------------------------------------------------ the Train screen and the cards

def test_train_screen_lines(con: sqlite3.Connection, cards: int) -> None:
    screen = json.loads(mobile_train.train_screen())
    assert screen["drill_line"] == "2 due today · 0 of today's 30 done"
    assert screen["puzzles_line"].startswith("Lichess puzzles · this week's focus: ")
    assert ": " in screen["endgames_line"] and screen["waiting_line"] == ""


def test_a_card_without_the_stored_level_is_not_shown_but_waits_for_the_pc(con: sqlite3.Connection, cards: int) -> None:
    _human_row(con, cards, 3, 1500, "c8f5")  # the PC worked out 2...Bf5 for level 1500; 3.b3 waits
    view = json.loads(mobile_train.drill_start(False))
    assert view["state"] == "card" and view["result"] is None and view["solution"] is None
    assert view["board"]["fen"] == _after("Nf3", "d5", "d4").fen()
    assert view["turn"] == {"color": "black", "text": "Black to play", "last": "2.d4"}
    assert "c8f5" in view["board"]["legal"]
    assert json.loads(mobile_train.train_screen())["waiting_line"] == training.waiting_text(1)


def test_the_phone_never_deletes_or_works_out_solutions(con: sqlite3.Connection, cards: int,
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args, **_kwargs):
        raise AssertionError("the phone called the PC's Maia work")
    monkeypatch.setattr(human, "forget_other_levels", refuse)
    monkeypatch.setattr(human, "prepare", refuse)
    _human_row(con, cards, 3, 1500, "c8f5")
    _human_row(con, cards, 4, 1800, "b2b3")
    json.loads(mobile_train.drill_start(False))
    json.loads(mobile_train.drill_view())
    json.loads(mobile_train.train_screen())
    assert [r[0] for r in con.execute("SELECT level FROM drill_human ORDER BY game_id, ply")] == [1500, 1800]


def test_train_10_min_without_cards_goes_to_the_puzzles() -> None:
    assert json.loads(mobile_train.drill_start(True)) == {"next": "puzzles"}


# ------------------------------------------------------------------ one try

def test_the_card_shows_no_verdict_before_the_try(con: sqlite3.Connection, cards: int) -> None:
    _human_row(con, cards, 3, 1500, "c8f5")
    view = json.loads(mobile_train.drill_view())
    assert view["state"] == "card" and view["result"] is None and view["category"] is None
    assert view["board"]["legal"] and view["board"]["promotion"] == "queen"  # a game card doesn't ask
    assert [w["id"] for w in view["wrong"]] == ["not_human", "suspend"]  # no category before the try


def test_a_try_locks_the_card_with_its_verdict_solution_and_category(con: sqlite3.Connection, cards: int,
                                                                     canned: None) -> None:
    _human_row(con, cards, 3, 1500, "c8f5")
    json.loads(mobile_train.drill_start(False))
    view = json.loads(mobile_train.drill_move("e7e6"))
    assert view["state"] == "locked" and view["board"]["legal"] == []
    assert view["result"]["kind"] == "mistake" and view["result"]["title"] == "Mistake: 2...e6"
    assert view["result"]["note"] == "In that line you lose a pawn: 3. c4."
    assert view["result"]["grade"][1] == ["critical b", "Again"]
    solution = view["solution"]
    assert solution["title"] == "The move: 2...Bf5" and solution["reason"] == "Bf5 develops the bishop."
    assert solution["moves"] == ["2...Bf5", "3.e3"] and solution["at"] == 0 and solution["yours"] is True
    assert solution["showing"] == "move"
    assert view["category"]["pill"] == "Hung a piece"
    assert view["category"]["line"][0] == ["", "In the game you played "] and view["category"]["line"][1] == ["b", "2...Nf6?"]
    assert view["next_label"] == "Next card"
    assert [tuple(r) for r in con.execute("SELECT grade FROM drill_reviews")] == [(1,)]  # AGAIN
    assert view["board"]["legal"] == []


def test_the_solution_shows_its_line_and_yours_after_a_mistake(con: sqlite3.Connection, cards: int, canned: None) -> None:
    _human_row(con, cards, 3, 1500, "c8f5")
    json.loads(mobile_train.drill_start(False))
    json.loads(mobile_train.drill_move("e7e6"))
    yours = json.loads(mobile_train.drill_show("yours"))["solution"]
    assert yours["showing"] == "yours" and yours["moves"] == ["2...e6", "3.c4"] and yours["at"] == 0
    assert json.loads(mobile_train.drill_step(1))["solution"]["at"] == 1
    assert json.loads(mobile_train.drill_step(5))["solution"]["at"] == 2  # no further than the line
    assert json.loads(mobile_train.drill_show("move"))["solution"]["at"] == 0


def test_a_move_the_engine_cannot_check_does_not_count(con: sqlite3.Connection, cards: int,
                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    def no_engine():
        raise RuntimeError("No chess engine found.")
    monkeypatch.setattr(phone, "engine", no_engine)
    _human_row(con, cards, 3, 1500, "c8f5")
    json.loads(mobile_train.drill_start(False))
    view = json.loads(mobile_train.drill_move("e7e6"))
    assert view["error"] == "Couldn't check the move: No chess engine found." and view["state"] == "card"
    assert con.execute("SELECT COUNT(*) FROM drill_reviews").fetchone()[0] == 0


def test_an_illegal_move_is_refused(con: sqlite3.Connection, cards: int, canned: None) -> None:
    _human_row(con, cards, 3, 1500, "c8f5")
    json.loads(mobile_train.drill_start(False))
    view = json.loads(mobile_train.drill_move("e2e4"))  # not a move in this position
    assert view["state"] == "card" and "error" in view


def test_skip_counts_as_missed_and_train_10_min_ends_with_its_summary(con: sqlite3.Connection, cards: int) -> None:
    _human_row(con, cards, 3, 1500, "c8f5")
    start = json.loads(mobile_train.drill_start(True))
    assert start["session"] and start["top"].startswith("Train 10 min · card 1 of 1")
    end = json.loads(mobile_train.drill_skip())
    assert end["next"] == "puzzles" and end["summary"] == "1 card, 0 solved"
    assert end["toast"] == "Skipped: counted as missed, back tomorrow." and "logged" in end
    assert [tuple(r) for r in con.execute("SELECT grade FROM drill_reviews")] == [(1,)]  # AGAIN


def test_next_after_a_session_card_logs_it_and_ends(con: sqlite3.Connection, cards: int, canned: None) -> None:
    _human_row(con, cards, 3, 1500, "c8f5")
    json.loads(mobile_train.drill_start(True))
    locked = json.loads(mobile_train.drill_move("e7e6"))
    assert locked["next_label"] == "Finish" and locked["top"].startswith("Train 10 min · card 1 of 1")
    end = json.loads(mobile_train.drill_next())
    assert end["next"] == "puzzles" and end["summary"] == "1 card, 0 solved"
    assert "drill logged for today." in end["logged"] or "is ticked off." in end["logged"]
    assert json.loads(mobile_train.drill_leave()) == {"message": ""}  # nothing left to log


def test_a_card_taken_out_comes_back_with_undo(con: sqlite3.Connection, cards: int) -> None:
    _human_row(con, cards, 3, 1500, "c8f5")
    json.loads(mobile_train.drill_start(False))
    out = json.loads(mobile_train.drill_wrong("suspend"))
    assert out["toast"] == "Card taken out: suspended." and out["undo"] is True and out["state"] == "empty"
    assert con.execute("SELECT suspended FROM drill WHERE ply=3").fetchone()[0] == "suspended"
    back = json.loads(mobile_train.drill_undo())
    assert back["state"] == "card" and con.execute("SELECT suspended FROM drill WHERE ply=3").fetchone()[0] is None


def test_the_category_changes_with_undo(con: sqlite3.Connection, cards: int, canned: None) -> None:
    _human_row(con, cards, 3, 1500, "c8f5")
    json.loads(mobile_train.drill_start(False))
    json.loads(mobile_train.drill_move("e7e6"))
    cats = json.loads(mobile_train.drill_categories())
    assert cats["current"] == "Hung a piece" and "Opening" in cats["categories"]
    changed = json.loads(mobile_train.drill_set_category("Opening"))
    assert changed["toast"] == "Category changed to 'Opening'." and changed["category"]["pill"] == "Opening"
    assert json.loads(mobile_train.drill_undo())["category"]["pill"] == "Hung a piece"


def test_the_pgn_of_a_locked_card(con: sqlite3.Connection, cards: int, canned: None) -> None:
    _human_row(con, cards, 3, 1500, "c8f5")
    json.loads(mobile_train.drill_start(False))
    assert json.loads(mobile_train.drill_pgn()) == {"pgn": "", "name": ""}  # nothing before the try
    json.loads(mobile_train.drill_move("e7e6"))
    out = json.loads(mobile_train.drill_pgn())
    assert '[FEN "' in out["pgn"] and out["name"].endswith(".pgn")


def test_a_locked_card_with_no_card_left_ends_the_free_drill_on_empty(con: sqlite3.Connection, cards: int,
                                                                      canned: None) -> None:
    _human_row(con, cards, 3, 1500, "c8f5")
    json.loads(mobile_train.drill_start(False))
    json.loads(mobile_train.drill_move("e7e6"))
    nxt = json.loads(mobile_train.drill_next())
    assert nxt["state"] == "empty" and nxt["empty"]["title"] == training.NONE_DUE


# ------------------------------------------------------------------ missed puzzles in the drill

def test_a_missed_puzzle_is_locked_with_its_solution_and_one_line_note(con: sqlite3.Connection) -> None:
    _puzzle(con, "abc12", chess.STARTING_FEN, "e2e4 e7e5", 0)
    view = json.loads(mobile_train.drill_start(False))
    assert view["board"]["promotion"] == "ask" and view["turn"]["text"] == "White to play"
    locked = json.loads(mobile_train.drill_move("d2d4"))
    assert locked["state"] == "locked" and locked["result"]["kind"] == "missed"
    assert locked["result"]["title"] == "Missed: 1.d4"
    assert locked["result"]["note"] == training.NOT_ONE_LINE
    assert locked["solution"]["title"] == "The solution: 1.e4" and locked["solution"]["moves"] == ["1.e4", "e5"]
    assert locked["category"]["detail"].startswith("Puzzle rating 1400")
    assert con.execute("SELECT COUNT(*) FROM puzzle_attempts WHERE source='repeat'").fetchone()[0] == 1


def test_a_solved_puzzle_waits_for_the_opponents_answer(con: sqlite3.Connection) -> None:
    _puzzle(con, "abc12", chess.STARTING_FEN, "e2e4 e7e5", 0)
    json.loads(mobile_train.drill_start(False))
    right = json.loads(mobile_train.drill_move("e2e4"))
    assert right["state"] == "card" and right["then"] == "continue" and right["delay_ms"] == 400
    assert right["toast"] == "e4 is right. Keep going."
    done = json.loads(mobile_train.drill_continue())
    assert done["state"] == "locked" and done["result"]["kind"] == "solved"
    assert done["result"]["title"] == "✓ Solved: 1.e4" and done["solution"] is None


def test_a_puzzle_whose_first_move_is_the_opponents_plays_after_a_delay(con: sqlite3.Connection) -> None:
    _puzzle(con, "abc12", chess.STARTING_FEN, "e2e4 e7e5", 1)  # White's e4 starts it, Black answers e5
    view = json.loads(mobile_train.drill_start(False))
    assert view["then"] == "continue" and view["delay_ms"] == 600 and view["turn"]["text"] == "White moves first…"
    assert view["board"]["promotion"] == "ask" and view["board"]["legal"] == []
    played = json.loads(mobile_train.drill_continue())
    assert played["turn"] == {"color": "black", "text": "Black to play", "last": "1.e4"}
    done = json.loads(mobile_train.drill_move("e7e5"))
    assert done["result"]["kind"] == "solved" and done["result"]["title"] == "✓ Solved: 1...e5"


# ------------------------------------------------------------------ with Stockfish

@pytest.mark.engine
def test_a_real_try_is_judged_by_stockfish(con: sqlite3.Connection, cards: int, engine_path: str,
                                           monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(phone, "_engine_path", engine_path)
    _human_row(con, cards, 3, 1500, "c8f5")
    json.loads(mobile_train.drill_start(False))
    try:
        view = json.loads(mobile_train.drill_move("e7e6"))
    finally:
        phone.close_engine()
    assert view["state"] == "locked" and view["result"]["kind"] in {"solved", "sound", "mistake"}
    assert view["solution"] is not None and view["solution"]["title"].startswith("The move: ")
