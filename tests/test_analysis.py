"""PGN import and engine analysis: who played which side, results, duplicates, and how mistakes are judged."""
from __future__ import annotations

import sqlite3

import chess.engine
import pytest

from blunderprint import analysis, db, pgnio

# Black mates on f2 after White's rook wanders off (11.Ra2? 12.Rc2??).
PGN = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.12.10"]
[White "OpponentOne"]
[Black "TestPlayer"]
[Result "0-1"]
[TimeControl "600"]
[WhiteElo "1200"]
[BlackElo "1250"]
[Termination "TestPlayer won by checkmate"]
[ECO "D02"]
[Link "https://www.chess.com/game/live/1"]

1. Nf3 d5 2. d4 Nf6 3. b3 e6 4. c4 Bb4+ 5. Nfd2 dxc4 6. bxc4 O-O 7. a3 Be7 8. d5
exd5 9. cxd5 Qxd5 10. e4 Qd4 11. Ra2 Bc5 12. Rc2 Qxf2# 0-1
"""


def test_import_detects_the_players_side(con: sqlite3.Connection):
    new, dupes, unmatched = pgnio.import_text(con, PGN, ["testplayer"])
    assert len(new) == 1 and dupes == 0 and unmatched == 0
    g = con.execute("SELECT * FROM games WHERE id=?", (new[0],)).fetchone()
    assert g["user_color"] == "black"
    assert g["user_result"] == "win"
    assert g["opponent"] == "OpponentOne"
    assert g["time_class"] == "rapid"


def test_import_twice_is_a_duplicate(con: sqlite3.Connection):
    pgnio.import_text(con, PGN, ["TestPlayer"])
    new, dupes, _ = pgnio.import_text(con, PGN, ["TestPlayer"])
    assert new == [] and dupes == 1


def test_import_without_a_matching_name(con: sqlite3.Connection):
    new, _, unmatched = pgnio.import_text(con, PGN, ["someone-else"])
    assert len(new) == 1 and unmatched == 1


def test_changing_the_side_recomputes_the_result(con: sqlite3.Connection):
    new, _, _ = pgnio.import_text(con, PGN, ["TestPlayer"])
    pgnio.update_color(con, new[0], "white")
    g = con.execute("SELECT user_color, user_result FROM games WHERE id=?", (new[0],)).fetchone()
    assert (g["user_color"], g["user_result"]) == ("white", "loss")


def test_read_games_skips_garbage():
    assert len(pgnio.read_games("not a game at all")) == 0
    assert len(pgnio.read_games("﻿" + PGN + "\n\n" + PGN)) == 2


def test_win_chances_are_symmetric_and_bounded():
    assert analysis.win_pct(0) == pytest.approx(50.0)
    assert analysis.win_pct(300) + analysis.win_pct(-300) == pytest.approx(100.0)
    assert analysis.win_pct(-analysis.MATE) == pytest.approx(0.0)
    assert analysis.win_pct(analysis.MATE) == pytest.approx(100.0)


@pytest.mark.engine
def test_engine_analysis_finds_the_blunder_that_allowed_mate(con: sqlite3.Connection, engine_path: str):
    db.put("depth", "10")
    new, _, _ = pgnio.import_text(con, PGN, ["OpponentOne"])  # judge White's moves
    engine = analysis.open_engine(engine_path, threads=1)
    try:
        result = analysis.analyse_and_store(con, engine, new[0], chess.engine.Limit(depth=10))
    finally:
        engine.quit()
    assert result.accuracy is not None and 0 <= result.accuracy <= 100
    blunders = [r for r in result.rows if r["color"] == "white" and r["judgement"] == "blunder"]
    assert any(r["san"] == "Rc2" and r["category"] == "Allowed mate" for r in blunders), [
        (r["san"], r["judgement"], r["category"]) for r in result.rows if r["color"] == "white"]
    cards = con.execute("SELECT COUNT(*) FROM drill WHERE game_id=?", (new[0],)).fetchone()[0]
    assert cards >= 1


@pytest.fixture
def engine(engine_path: str):
    e = analysis.open_engine(engine_path, threads=1)
    yield e
    e.quit()


LIMIT = chess.engine.Limit(depth=12)


def attempt(engine, fen: str, san: str, game_san: str | None = None) -> analysis.Attempt:
    board = chess.Board(fen)
    game = board.parse_san(game_san).uci() if game_san else None
    return analysis.check_attempt(engine, fen, board.parse_san(san), game, LIMIT)


@pytest.mark.engine
def test_drill_accepts_a_good_move_that_isnt_the_engines(engine):
    a = attempt(engine, chess.STARTING_FEN, "Nc3")
    assert a.ok and a.verdict in ("best", "good"), (a.verdict, a.drop)


@pytest.mark.engine
def test_drill_good_move_explains_the_engines_choice(engine):
    # Ruy Lopez: 3.Bc4 is a fine move, not Stockfish's first choice.
    a = attempt(engine, "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3", "Bc4")
    assert a.ok
    if a.verdict == "good":
        assert a.best_san and a.best_san in a.why and "Bc4" in a.why


@pytest.mark.engine
def test_drill_refuses_the_game_move(engine):
    a = attempt(engine, chess.STARTING_FEN, "Nc3", game_san="Nc3")
    assert not a.ok and a.verdict == "game move"


@pytest.mark.engine
def test_drill_refuses_a_missed_mate_even_when_still_winning(engine):
    fen = "6k1/5ppp/8/8/8/8/1Q6/R5K1 w - - 0 1"  # a queen and a rook up, mate in one
    a = attempt(engine, fen, "Kf2")
    assert not a.ok and a.verdict == "missed mate"
    assert attempt(engine, fen, "Ra8#").ok


@pytest.mark.engine
def test_drill_refuses_leaving_a_free_queen(engine):
    a = attempt(engine, "4k3/8/8/3q4/8/8/8/3RK3 w - - 0 1", "Ke2")
    assert not a.ok and a.verdict in ("mistake", "missed tactic")


@pytest.mark.engine
def test_drill_miss_says_why_in_chess_terms(engine):
    # Black's queen on e4: 8.f3? takes away the bishop's only defender
    a = attempt(engine, "rnb3nr/pppp1kpp/8/b7/3Pq3/2P1B3/PP3PPP/RN1QKB1R w KQ - 0 8", "f3")
    assert not a.ok
    assert "leaves your bishop on e3 without a defender" in a.why and "Qxe3+" in a.why
    assert a.hint.startswith("There's a move here that wins")
