"""Human moves (Maia): reading lc0's move probabilities, choosing the drill's solution, setting cards aside."""
from __future__ import annotations

import sqlite3

import chess
import chess.engine
import pytest

from blunderprint import analysis, human, pgnio, stats

PGN = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.12.10"]
[White "OpponentOne"]
[Black "TestPlayer"]
[Result "0-1"]
[TimeControl "600"]
[WhiteElo "1200"]
[BlackElo "1250"]

1. Nf3 d5 2. d4 Nf6 3. b3 e6 4. c4 Bb4+ 0-1
"""
RUY ="r1bqkbnr/pppp1ppp/2n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3"


def test_policy_is_read_from_verbose_move_stats():
    board = chess.Board("r3k2r/pppppppp/8/8/8/8/PPPPPPPP/R3K2R w KQkq - 0 1")
    lines = [
        "e1h1  (100 ) N:       0 (+ 0) (P: 30.00%) (WL:  -.-----) (D: -.---) (M:  -.-) (Q: -0.1) (U: 0.1) (S: 0.1) (V:  -.----) ",
        "a2a3  (200 ) N:       0 (+ 0) (P: 10.00%) (WL:  -.-----) (D: -.---) (M:  -.-) (Q: -0.1) (U: 0.1) (S: 0.1) (V:  -.----) ",
        "node  (  33) N:       1 (+ 0) (P:  0.00%) (WL: -0.18295) (D: 0.040) (M:  0.0) (Q: -0.18295) (V: -0.1824)",
        "not a move line",
    ]
    policy = human.parse_policy(board, lines)
    assert set(policy) == {chess.Move.from_uci("e1g1"), chess.Move.from_uci("a2a3")}  # lc0's castling notation
    assert policy[chess.Move.from_uci("e1g1")] == pytest.approx(0.75)
    assert sum(policy.values()) == pytest.approx(1.0)


def _policy(board: chess.Board, **probs: float) -> dict[chess.Move, float]:
    return {board.parse_san(san): p for san, p in probs.items()}


def test_candidates_are_moves_humans_consider_plus_forcing_engine_moves():
    board = chess.Board(RUY)
    policy = _policy(board, Nf6=0.40, a6=0.30, d6=0.15, Bc5=0.10, Qe7=0.04, f5=0.01)
    game = board.parse_san("a6")
    picks = human.candidates(board, policy, board.parse_san("Qe7"), game)
    assert [board.san(m) for m in picks] == ["Nf6", "d6", "Bc5"]  # never the game move; Qe7 is quiet and rare
    # A check or capture from Stockfish is always looked at, however rare
    board2 = chess.Board("4k3/8/8/3q4/8/8/8/3RK3 w - - 0 1")
    policy2 = _policy(board2, Ke2=0.6, Kf2=0.38, Rxd5=0.02)
    picks2 = human.candidates(board2, policy2, board2.parse_san("Rxd5"), board2.parse_san("Kf2"))
    assert [board2.san(m) for m in picks2] == ["Ke2", "Rxd5"]


def test_candidates_never_come_up_empty():
    board = chess.Board(RUY)
    spread = {m: 1 / board.legal_moves.count() for m in board.legal_moves}  # nothing reaches MIN_P
    assert len(human.candidates(board, spread, None, None)) == 1


class FakeMaia:
    level = 1300

    def __init__(self, policy):
        self._policy = policy

    def policy(self, board):
        return self._policy


def _solve(monkeypatch, board, policy, scores, game_san, engine_san):
    def search_moves(_engine, b, moves, _limit):
        return {m: (scores[b.san(m)], [m]) for m in moves}

    monkeypatch.setattr(analysis, "search_moves", search_moves)
    return human.solve(None, FakeMaia(policy), board, board.parse_san(game_san), board.parse_san(engine_san))  # pyright: ignore[reportArgumentType]


def test_the_solution_is_the_best_human_move_not_the_engines(monkeypatch):
    board = chess.Board(RUY)
    policy = _policy(board, Nf6=0.5, d6=0.3, a6=0.2)
    sol = _solve(monkeypatch, board, policy, {"Nf6": 30, "d6": -20, "a6": -10, "Qe7": -150, "Ke7": -400},
                 game_san="Qe7", engine_san="Ke7")
    assert sol.san == "Nf6" and sol.move is not None and sol.p == pytest.approx(0.5)
    assert sol.considered.startswith("g8f6:50.0,")


def test_a_card_only_an_engine_solves_is_set_aside(monkeypatch):
    board = chess.Board(RUY)
    policy = _policy(board, Nf6=0.5, d6=0.3, a6=0.2)
    # Stockfish's quiet Qe7 would be much better, but the moves humans play are about as good as the game move
    sol = _solve(monkeypatch, board, policy, {"Nf6": 0, "d6": -10, "a6": -20, "Bc5": -40, "Qe7": 300},
                 game_san="Bc5", engine_san="Qe7")
    assert sol.move is None and sol.san == "Nf6" and sol.gap < human.TEACH_GAP
    # ...but not when Stockfish's own move is one humans consider: then it's the old card
    sol = _solve(monkeypatch, board, policy, {"Nf6": 0, "d6": -10, "a6": -20, "Bc5": -40},
                 game_san="Bc5", engine_san="Nf6")
    assert sol.move is not None


def test_card_board_rebuilds_the_moves_before_the_card():
    game_board = chess.Board()
    for san in ("Nf3", "d5", "d4", "Nf6"):
        game_board.push_san(san)
    board = human.card_board(PGN, 4, game_board.fen())
    assert len(board.move_stack) == 4 and board.fen() == game_board.fen()
    assert human.card_board(PGN, 4, chess.STARTING_FEN).move_stack == []  # the FEN wins when they disagree


def _installed(monkeypatch, levels=human.LEVELS):
    monkeypatch.setattr(human, "installed_levels", lambda: list(levels))
    monkeypatch.setattr(human, "find_lc0", lambda: "lc0")


def test_level_follows_the_rating_or_the_setting(con: sqlite3.Connection, monkeypatch):
    monkeypatch.setattr(human, "find_lc0", lambda: None)
    assert human.level_for(con) is None  # no lc0: the drill uses Stockfish's first choice
    _installed(monkeypatch)
    assert human.level_for(con) == 1500  # no games yet
    pgnio.import_text(con, PGN, ["TestPlayer"])  # rated 1250
    assert human.player_rating(con) == 1250
    assert human.level_for(con) == 1400  # 1250 + 200, the nearest network
    assert human.level_for(con, "1900") == 1900
    _installed(monkeypatch, [1100, 1900])
    assert human.level_for(con) == 1100


def test_set_aside_cards_are_not_due(con: sqlite3.Connection, monkeypatch):
    _installed(monkeypatch)
    new, _, _ = pgnio.import_text(con, PGN, ["TestPlayer"])
    for ply in (1, 3):
        con.execute("INSERT INTO drill(game_id, ply, due) VALUES (?,?,date('now','-1 day'))", (new[0], ply))
    con.commit()
    assert stats.drill_due(con) == 2
    human.store(con, new[0], 1, human.Solution(level=1400, move=None, san="Nf6"))
    assert human.set_aside_count(con) == 1 and stats.drill_due(con) == 1
    assert human.unprepared(con, 1400) == [(new[0], 3)]
    human.forget_other_levels(con, 1500)
    assert human.set_aside_count(con) == 0 and stats.drill_due(con) == 2


# ------------------------------------------------------------------ with lc0 and Maia installed

@pytest.fixture
def maia():
    if not human.available():
        pytest.skip("lc0 or the Maia networks aren't installed (run tools/fetch_maia.py)")
    m = human.Maia(1500)
    yield m
    m.quit()


@pytest.mark.engine
def test_maia_gives_human_opening_moves(maia):
    policy = maia.policy(chess.Board())
    assert sum(policy.values()) == pytest.approx(1.0, abs=0.01)
    assert len(policy) == 20
    top = [m.uci() for m, _p in sorted(policy.items(), key=lambda kv: -kv[1])[:2]]
    assert set(top) <= {"e2e4", "d2d4", "c2c4", "g1f3"}


@pytest.mark.engine
def test_solve_finds_the_capture_a_human_finds(maia, engine_path):
    sf = analysis.open_engine(engine_path, threads=1)
    try:
        board = chess.Board("4k3/8/8/3q4/8/8/8/3RK3 w - - 0 1")
        sol = human.solve(sf, maia, board, board.parse_san("Ke2"), board.parse_san("Rxd5"),
                          chess.engine.Limit(depth=10))
    finally:
        sf.quit()
    assert sol.san == "Rxd5" and sol.move is not None and sol.gap > human.TEACH_GAP


@pytest.mark.engine
def test_drill_judges_against_the_human_solution(engine_path):
    sf = analysis.open_engine(engine_path, threads=1)
    try:
        board = chess.Board()
        a = analysis.check_attempt(sf, board.fen(), board.parse_san("d4"), None, chess.engine.Limit(depth=10),
                                   target_uci="e2e4")
        assert a.ok and a.human and a.best_san == "e4"
        b = analysis.check_attempt(sf, board.fen(), board.parse_san("e4"), None, chess.engine.Limit(depth=10),
                                   target_uci="e2e4")
        assert b.ok and b.verdict == "best"
    finally:
        sf.quit()
