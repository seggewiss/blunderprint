"""PGN import and engine analysis: who played which side, results, duplicates, and how mistakes are judged."""
from __future__ import annotations

import sqlite3

import chess.engine
import pytest

from blunderprint import analysis, db, explain, pgnio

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


def test_a_move_that_only_missed_the_chance_is_no_mistake_in_itself():
    # White was +0.8; Black's 8...Ne7 blunder made it +8.2 (9.Nb5 wins). 9.Re1 (+0.7) and 9.Na4 (-0.1) only let the
    # chance go; a move to -1.5 gives away more than the opponent had offered.
    assert analysis.only_missed(65, 817, 83) and analysis.only_missed(-7, 817, 83)
    assert not analysis.only_missed(-150, 817, 83)
    assert not analysis.only_missed(-analysis.MATE + 3, 817, 83)  # allows mate
    assert not analysis.only_missed(65, 817)  # no move before it: the chance was there all along
    # As stored: White's view, and for Black the other way round
    assert analysis.let_go("Missed tactic", chess.WHITE, 817, 65, 83)
    assert analysis.let_go("Missed tactic", chess.BLACK, -817, -65, -83)
    assert not analysis.let_go("Hung a piece", chess.WHITE, 817, 65, 83)  # loses something by itself
    assert not analysis.let_go("Missed tactic", chess.WHITE, None, 65, 83)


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


# ---------------------------------------------------------------------- a locked drill card: outcome and texts
# White to move: Black's queen on d5 hangs to Rxd5
HANGS = "4k3/8/8/3q4/8/8/3R4/4K3 w - - 0 1"


def _try(ok: bool, played: list[str], cp_played: int, cp_best: int = 900) -> analysis.Attempt:
    return analysis.Attempt(ok=ok, drop=0, verdict="", cp_played=cp_played, cp_best=cp_best,
                            played_pv=[chess.Move.from_uci(u) for u in played],
                            best_pv=[chess.Move.from_uci("d2d5")])


def test_outcome_sound_when_the_try_keeps_what_you_had_before_the_chance():
    board = chess.Board(HANGS)
    quiet = _try(False, ["d2c2", "e8d7"], 0)
    # Equal before Black's blunder: a quiet move that keeps equal only lets the chance go (Hard)
    assert analysis.outcome_of(board, quiet, before_cp=900, prev_cp=0) == analysis.SOUND
    # Winning before it too: then the same move throws a won position away
    assert analysis.outcome_of(board, quiet, before_cp=900) == analysis.MISTAKE_OUTCOME
    assert analysis.outcome_of(board, _try(True, ["d2d5"], 900), 900) == analysis.SOLVED
    # The 9.Na4 card: about equal (+0.83) before the chance, and the try's quick search says -0.50 one run, -0.02
    # the next: still about equal, so sound either way. A pawn and more below equal is a mistake
    assert analysis.outcome_of(board, _try(False, ["d2c2", "e8d7"], -50), 900, 83) == analysis.SOUND
    assert analysis.outcome_of(board, _try(False, ["d2c2", "e8d7"], -110), 900, 83) == analysis.MISTAKE_OUTCOME


def test_only_missed_keeps_what_you_had():
    assert analysis.only_missed(-50, 817, 83)       # 9.Na4: about equal before the chance, about equal after
    assert not analysis.only_missed(-115, 27, 14)   # 13.Qa3: equal before, worse after
    assert analysis.only_missed(250, 900, 300)      # better before, still better: within a mistake's worth
    assert not analysis.only_missed(0, 900, 300)    # better before (+3.0), only equal after: a mistake in itself
    assert not analysis.only_missed(-99999, 900, 0)  # allows mate


def test_outcome_a_try_that_loses_material_is_never_sound_or_solved():
    board = chess.Board(HANGS)
    hangs = ["d2d4", "d5d4"]  # Rd4?? Qxd4
    assert analysis.outcome_of(board, _try(False, hangs, -900), 900, -900) == analysis.MISTAKE_OUTCOME
    assert analysis.outcome_of(board, _try(True, hangs, -900), 900) == analysis.MISTAKE_OUTCOME


def test_locked_card_texts():
    board = chess.Board(HANGS)
    rxd5 = [board.parse_san("Rxd5")]
    quiet = [board.parse_san("Rc2"), chess.Move.from_uci("e8d7")]
    assert explain.move_reason(board, rxd5, 900, 900) == ("Rxd5 takes Black's queen on d5 for free. In that line you "
                                                          "win a queen (+9.0).")
    assert explain.try_reason(board, quiet, 0, "sound", 900) == ("It gives nothing away: afterwards it's about equal "
                                                                 "(+0.0). But it lets the chance go.")
    assert explain.try_reason(board, quiet, 0, "sound", game_move=True).startswith("That's your game move. ")
    assert explain.try_reason(board, quiet, 0, "solved", best=rxd5[0]).startswith("About as good as 1.Rxd5:")
    assert explain.try_reason(board, rxd5, 900, "solved", best=rxd5[0]) == ""
    hangs = [board.parse_san("Rd4"), chess.Move.from_uci("d5d4")]
    # What the move costs, in its own line; not 'Black answers ...: it takes your ...'
    assert explain.try_reason(board, hangs, -900, "mistake", 900) == "In that line you lose a rook (-9.0): 1... Qxd4."
    bare = chess.Board("4k3/8/8/8/8/8/8/4K3 w - - 0 1")
    assert explain.move_reason(bare, [bare.parse_san("Ke2")], 0, 0).startswith(
        "There's no tactic here: Ke2 is a quiet move.")
    assert explain.settled(board, [*rxd5, chess.Move.from_uci("e8e7"), chess.Move.from_uci("e1e2")]) == rxd5


def test_a_defence_is_explained_by_the_threat_it_stops():
    board = chess.Board(HANGS.replace(" w ", " b "))  # Black to move: White threatens 2.Rxd5
    them = board.copy()
    them.turn = chess.WHITE
    them.fullmove_number += 1
    threat = (them, [them.parse_san("Rxd5")], 900)
    assert explain.label(board, board.parse_san("Qh5")) == "1...Qh5"
    assert explain.threat_text(board, [board.parse_san("Qh5")], threat) == "White's threat 2. Rxd5, which wins " \
                                                                           "White a queen"
    # A line that loses the queen anyway doesn't stop it
    qd4 = board.parse_san("Qd4")
    assert explain.threat_text(board, [qd4, chess.Move.from_uci("d2d4")], threat) == ""


def test_puzzle_reason_says_what_the_solution_does():
    board = chess.Board("6k1/5ppp/8/8/8/8/5PPP/R2R2K1 w - - 0 1")
    assert explain.puzzle_reason(board, [board.parse_san("Ra8#")]) == "Ra8# is checkmate."
    hangs = chess.Board(HANGS)
    assert explain.puzzle_reason(hangs, [hangs.parse_san("Rxd5")]).endswith("In the puzzle's line you win a queen.")
