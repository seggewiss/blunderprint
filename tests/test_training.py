"""Training's rules and words (training.py), shared by the desktop Drill and the phone: the words of the one try, the
cards the Drill shows (and the ones that wait for the PC), how a try is counted and its category, and the PGN."""
from __future__ import annotations

import sqlite3

import chess
import pytest

from blunderprint import analysis, db, pgnio, phone, puzzles, srs, training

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
    """Two due drill cards from one game: Black's 2...Nf6 (ply 3, the game's mistake, Bf5 wanted) and White's 3.b3
    (ply 4). Returns the game's id."""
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
    """A stored solution for the level (uci None: set aside, only an engine finds the fix)."""
    con.execute("""INSERT INTO drill_human(game_id, ply, level, uci, san, line, cp, game_cp, p, considered)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""", (gid, ply, level, uci, "Bf5" if uci else "", "2... Bf5", 20, -50,
                                                     0.3, "c8f5:30.0"))
    con.commit()


def _plies(shown: list[dict]) -> set[int]:
    return {c["ply"] for c in shown}


# ------------------------------------------------------------------ words

def test_days_and_dates() -> None:
    assert training.days_text(1) == "tomorrow" and training.days_text(3) == "in 3 days"
    assert training.date_text("2026-12-16") == "16 Dec 2026"
    assert training.date_text("not a date") == "not a date" and training.date_text(None) == ""


def test_result_titles() -> None:
    assert training.result_title("solved", "9.Nb5") == "✓ Solved: 9.Nb5"
    assert training.result_title("sound", "2...Nxd5") == "Sound, not the best: 2...Nxd5"
    assert training.result_title("missed", "") == "Missed"


def test_how_text_names_where_the_move_comes_from() -> None:
    assert "about 1800 would find" in training.how_text(1800) and "Maia" in training.how_text(1800)
    assert "Stockfish's first choice" in training.how_text(None) and "Maia" not in training.how_text(None)


def test_empty_words_for_the_desktop_and_the_phone() -> None:
    assert training.empty_words(0, 0) == (training.NONE_DUE, training.NONE_DUE_DESKTOP)
    assert training.empty_words(0, 0, phone=True) == (training.NONE_DUE, training.NONE_DUE_PHONE)
    title, text = training.empty_words(3, 8, phone=True)
    assert title == "That's today's 8 cards. Well done."
    assert text == ("The other 3 come back over the next days, so no day gets more than your limit "
                    "(Settings › Training on your PC).")
    assert training.empty_words(3, 8)[1].endswith("(Settings › Training).")


def test_waiting_and_session_words() -> None:
    assert training.waiting_text(0) == ""
    assert training.waiting_text(1) == ("1 card waits for your PC: it works out the move a player at your level would "
                                        "find.")
    assert training.waiting_text(2).startswith("2 cards wait for your PC")
    assert training.session_text("Train 10 min", 8, 0, False) == "Train 10 min · card 1 of 8 · about 6 min left"
    assert training.session_text("T", 4, 1, True) == "T · card 1 of 4 · about 2 min left"
    assert training.session_text("T", 4, 1, False) == "T · card 2 of 4 · about 2 min left"
    assert training.session_text("T", 4, 4, True) == "T · card 4 of 4"


def test_last_move_text() -> None:
    board = chess.Board()
    assert training.last_move_text(board) == training.NO_MOVES
    board.push_san("e4")
    assert training.last_move_text(board) == "1.e4"
    assert training.last_move_text(chess.Board(board.fen())) is None


def test_a_line_is_labelled_and_played_as_the_desktop_shows_it() -> None:
    line = [chess.Move.from_uci(u) for u in ("e2e4", "e7e5", "g1f3")]
    assert training.line_labels(chess.Board(), line) == ["1.e4", "e5", "2.Nf3"]
    e4 = chess.Move.from_uci("e2e4")
    assert training.playable(chess.Board(), [e4, e4]) == [e4]  # the second move isn't legal after it


# ------------------------------------------------------------------ the one try

def test_judge_uses_the_human_solution_and_the_solved_note(monkeypatch: pytest.MonkeyPatch) -> None:
    board = _after("Nf3", "d5", "d4")
    bf5 = chess.Move.from_uci("c8f5")
    seen: dict = {}

    def check(_engine, fen, move, game_uci, target_uci=None, before_cp=None, prev_cp=None):
        seen.update(target_uci=target_uci, game_uci=game_uci, before_cp=before_cp, prev_cp=prev_cp)
        return analysis.Attempt(ok=True, drop=0.0, verdict="best", cp_best=10, cp_played=10, best_pv=[bf5],
                                played_pv=[bf5], outcome=analysis.SOLVED, move_text="It develops.")
    monkeypatch.setattr(analysis, "check_attempt", check)
    card = {"fen_before": board.fen(), "uci": "g8f6", "best_uci": "c8f5", "best_san": "Bf5", "best_line": "",
            "human": {"uci": "c8f5", "san": "Bf5", "line": "2... Bf5"}, "eval_before": 20, "prev_eval": None}
    j = training.judge(None, card, bf5)  # type: ignore[arg-type]  # the check is stood in for
    assert seen == {"target_uci": "c8f5", "game_uci": "g8f6", "before_cp": -20, "prev_cp": None}
    assert j["outcome"] == analysis.SOLVED and j["note"] == training.SOLVED_NOTE
    assert j["move"] == "2...Bf5" and j["best_label"] == "2...Bf5" and j["yours"] == []
    assert training.solution(card) == ("c8f5", "Bf5", "2... Bf5")


def test_judge_shows_your_line_after_a_mistake(monkeypatch: pytest.MonkeyPatch) -> None:
    board = _after("Nf3", "d5", "d4")
    tried, reply, bf5 = chess.Move.from_uci("e7e6"), chess.Move.from_uci("c2c4"), chess.Move.from_uci("c8f5")
    seen: dict = {}

    def check(_engine, fen, move, game_uci, target_uci=None, before_cp=None, prev_cp=None):
        seen["target_uci"] = target_uci
        return analysis.Attempt(ok=False, drop=20.0, verdict="mistake", cp_played=-300, played_pv=[tried, reply],
                                best_pv=[bf5], outcome=analysis.MISTAKE_OUTCOME, try_text="You lose a pawn.")
    monkeypatch.setattr(analysis, "check_attempt", check)
    card = {"fen_before": board.fen(), "uci": "g8f6", "best_uci": "c8f5", "best_san": "Bf5", "best_line": "",
            "human": None, "eval_before": None, "prev_eval": None}
    j = training.judge(None, card, tried)  # type: ignore[arg-type]  # the check is stood in for
    assert seen["target_uci"] is None  # no human solution: the engine's first choice
    assert j["note"] == "You lose a pawn." and j["yours"] == [tried, reply] and j["best"] == bf5


def test_grade_words_and_the_sound_tail() -> None:
    review = srs.Review(id=1, grade=srs.HARD, interval=1, due="2026-12-22", state=srs.State(1.0, 5.0))
    spans = training.grade_spans(analysis.SOUND, review)
    assert phone.plain(spans) == "Counted as Hard · back tomorrow, until you find the move"
    assert spans[1][0] == "warning b"
    good = training.grade_spans(analysis.SOLVED, srs.Review(1, srs.GOOD, 3, "2026-12-24", srs.State(1.0, 5.0)))
    assert phone.plain(good) == "Counted as Good · back in 3 days" and good[1][0] == "good b"


def test_category_of_a_game_card(cards: int) -> None:
    card = next(c for c in training.due_cards(db.db(), None)[0] if c["ply"] == 3)
    pill, detail, line = training.category_parts(card, analysis.MISTAKE_OUTCOME, [])
    assert pill == "Hung a piece" and "vs " in detail and "10 Dec 2026" in detail
    text = phone.plain(line)
    assert text.startswith("In the game you played 2...Nf6?") and "mistake" in text
    assert line[1][0] == "b"


def test_category_of_a_puzzle_card_has_no_line() -> None:
    card = {"kind": "puzzle", "attempts": 2, "rating": 1412, "themes": "fork"}
    pill, detail, line = training.category_parts(card, "missed", [])
    assert detail == "Puzzle rating 1412 · 3 times in the Drill" and line == [] and pill != ""


def test_wrong_actions_by_card_and_state() -> None:
    def ids(card: dict, answered: bool, level: int | None) -> list[str]:
        return [a[0] for a in training.wrong_actions(card, answered, level)]
    game, puzzle = {"kind": "game"}, {"kind": "puzzle"}
    assert ids(game, False, 1500) == ["not_human", "suspend"]
    assert ids(game, True, 1500) == ["not_human", "category", "suspend"]
    assert ids(game, True, None) == ["category", "suspend"]
    assert ids(puzzle, True, 1500) == ["suspend"]
    phone_text = training.wrong_actions(game, False, 1500)[1][2]
    assert phone_text == "Takes the card out of the drill. Settings › Training on your PC brings it back."
    desk = training.wrong_actions(game, False, 1500, back=training.BRINGS_BACK_DESKTOP)[1][2]
    assert desk.endswith("Settings › Training brings it back.")


def test_taken_out_words() -> None:
    assert training.taken_out_text("not human") == "Card taken out: not a human move."
    assert training.taken_out_text("suspended") == "Card taken out: suspended."


# ------------------------------------------------------------------ the cards (the database)

def test_the_cards_and_the_ones_that_wait_for_the_pc(con: sqlite3.Connection, cards: int) -> None:
    assert _plies(training.due_cards(con, None)[0]) == {3, 4}
    assert training.due_cards(con, 1500)[0] == []  # no solutions for 1500 yet: both cards wait for the PC
    _human_row(con, cards, 3, 1500, "c8f5")
    assert _plies(training.due_cards(con, 1500)[0]) == {3}  # 3.b3 has no solution for 1500: it waits
    assert _plies(training.due_cards(con, 1500, waiting_ok=True)[0]) == {3, 4}  # the desktop works it out
    assert training.waiting_count(con, 1500) == 1 and training.waiting_count(con, None) == 0
    assert training.stored_level(con) == 1500


def test_a_set_aside_card_is_left_out_and_not_waiting(con: sqlite3.Connection, cards: int) -> None:
    _human_row(con, cards, 3, 1500, "c8f5")
    _human_row(con, cards, 4, 1500, None)  # only an engine finds the fix
    assert _plies(training.due_cards(con, 1500, waiting_ok=True)[0]) == {3}
    assert training.waiting_count(con, 1500) == 0
    assert training.counter_text(con, 1500).endswith("1 set aside (only an engine finds the fix)")


def test_stored_level_is_the_one_with_the_most_solutions(con: sqlite3.Connection, cards: int) -> None:
    assert training.stored_level(con) is None
    _human_row(con, cards, 3, 1500, "c8f5")
    _human_row(con, cards, 4, 1800, "b2b3")
    assert training.stored_level(con) == 1800  # a tie: the higher level


def test_held_back_cards_past_todays_limit(con: sqlite3.Connection, cards: int) -> None:
    db.put("drill_daily_limit", "1", con)
    shown, held = training.due_cards(con, None)
    assert len(shown) == 1 and held == 1
    assert training.counter_text(con, None) == "2 due today · 0 of today's 1 done"


def test_counter_words_with_nothing_due(con: sqlite3.Connection) -> None:
    assert training.counter_text(con, None) == "0 due today · 0 of today's 30 done"


def test_take_out_and_put_back(con: sqlite3.Connection, cards: int) -> None:
    card = next(c for c in training.due_cards(con, None)[0] if c["ply"] == 3)
    training.take_out(con, card, "not human")
    assert con.execute("SELECT suspended FROM drill WHERE ply=3").fetchone()[0] == "not human"
    training.put_back(con, card)
    assert con.execute("SELECT suspended FROM drill WHERE ply=3").fetchone()[0] is None


def test_set_category_and_its_undo(con: sqlite3.Connection, cards: int) -> None:
    card = next(c for c in training.due_cards(con, None)[0] if c["ply"] == 3)
    before = training.set_category(con, card, "Opening")
    assert card["cat"] == "Opening" and before == ("Hung a piece", None)
    assert con.execute("SELECT user_category FROM moves WHERE game_id=? AND ply=3", (cards,)).fetchone()[0] == "Opening"
    training.restore_category(con, card, before)
    assert card["cat"] == "Hung a piece"
    assert con.execute("SELECT user_category FROM moves WHERE game_id=? AND ply=3", (cards,)).fetchone()[0] is None


def test_lock_counts_the_try_and_pgn_opens_at_the_card(con: sqlite3.Connection, cards: int) -> None:
    card = next(c for c in training.due_cards(con, None)[0] if c["ply"] == 3)
    review = training.lock(con, card, analysis.SOLVED, 4.0)
    assert review.grade == srs.GOOD
    assert con.execute("SELECT grade FROM drill_reviews").fetchall()[0][0] == srs.GOOD
    start = chess.Board(card["fen_before"])
    text, name = training.pgn(con, card, start, [chess.Move.from_uci("g8f6")], analysis.MISTAKE_OUTCOME, "",
                              ([chess.Move.from_uci("c8f5")], "It develops.", 0))
    assert f'[FEN "{start.fen()}"]' in text and name.endswith(".pgn") and "Bf5" in text
    assert training.pgn(con, card, None, [], "missed", "", ([], "", 0)) == ("", "")


def test_a_missed_puzzle_is_answered_again_as_a_repeat(con: sqlite3.Connection) -> None:
    puzzles.store(con, {"id": "abc12", "fen": chess.STARTING_FEN, "moves": "e2e4 e7e5", "setup": 0, "rating": 1400,
                        "themes": "opening", "url": "", "game_url": ""})
    puzzles.record(con, "abc12", "", win=False, rated=False, seconds=None)
    con.execute("UPDATE puzzle_drill SET due=?", (db.today(),))
    con.commit()
    card = training.due_cards(con, None, category=training.PUZZLE_FILTER)[0][0]
    assert card["kind"] == "puzzle"
    training.lock(con, card, "missed", 2.0)
    assert con.execute("SELECT COUNT(*) FROM puzzle_attempts WHERE source='repeat'").fetchone()[0] == 1
    assert con.execute("SELECT grade FROM drill_reviews").fetchone()[0] == srs.AGAIN
