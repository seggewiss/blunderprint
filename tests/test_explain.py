"""The Drill's reasons in chess terms: hanging pieces, forks, mate threats, recaptures, what a line wins."""
from __future__ import annotations

import chess

from blunderprint import explain

# White to move; the black queen on e4 eyes e3 and g2, the black bishop on a5 is loose.
QUEEN_RAID = "rnb3nr/pppp1kpp/8/b7/3Pq3/2P1B3/PP3PPP/RN1QKB1R w KQ - 0 8"
SCHOLAR = "r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5Q2/PPPP1PPP/RNB1K1NR b KQkq - 3 3"


def line(board: chess.Board, sans: str) -> list[chess.Move]:
    b = board.copy()
    moves = []
    for san in sans.split():
        moves.append(b.push_san(san))
    return moves


def test_a_move_that_removes_a_defender_is_explained():
    board = chess.Board(QUEEN_RAID)
    pv = line(board, "f3 Qxe3+ Be2 d5 Nd2 Nc6 a4 a6")
    text = explain.why_miss(board, pv[0], pv, -863)
    assert text.startswith("f3 attacks Black's undefended queen on e4")
    assert "leaves your bishop on e3 without a defender (the pawn on f2 was guarding it)" in text
    assert "Black answers 8... Qxe3+: it takes your bishop on e3 for free and gives check." in text
    assert "you lose a bishop" in text and "%" not in text


def test_a_fork_is_named():
    board = chess.Board(QUEEN_RAID)
    pv = line(board, "Qh5+ Kf8 Qxa5 b6 Qa3+ Qe7 Be2 Bb7")
    text = explain.why_move(board, pv, 432)
    assert text.startswith("Qh5+ is a fork: it gives check and attacks Black's undefended bishop on a5")
    assert "you win a bishop" in text
    bd3 = line(board, "Bd3 Qxg2 Kd2 Nf6 Rg1 Qxh2")
    assert explain.hint(board, pv, 432, bd3, -115) == "There's a move here that wins a bishop. Start with your checks."


def test_a_check_and_a_pawn_is_no_fork():
    board = chess.Board(QUEEN_RAID)
    # Bc4+ only checks; the bishop isn't attacking anything else worth a fork
    assert explain.sentence(board, board.parse_san("Bc4+"), chess.WHITE).startswith("Bc4+ gives check, but it leaves")


def test_mate_threats_are_seen():
    board = chess.Board(SCHOLAR)
    assert "stops White's threat of mate with Qxf7#" in explain.sentence(board, board.parse_san("Nf6"), chess.BLACK)
    d6 = line(board, "d6 Qxf7#")
    text = explain.why_miss(board, d6[0], d6, -9999)
    assert "d6 allows mate: Qxf7#" in text and "White answers 4. Qxf7#, checkmate." in text
    assert text.endswith("You get mated in 1: 3... d6 4. Qxf7#.")
    assert explain.hint(board, [board.parse_san("Nf6")], 0, d6, -9999) == \
        "White threatens mate with Qxf7#. Find a move that stops it."


def test_a_missed_capture_is_named_only_with_the_solution():
    # Black's knight on e4 hangs to the d3 pawn; Bd5 lets it get away
    board = chess.Board("r4b1r/2p1kBpp/p1nq4/1p2p3/4n3/P2PBP2/QPP2P1P/R4RK1 w - - 0 16")
    pv = line(board, "Bd5 Nf6 Bf7")
    named = "Black's knight on e4 was undefended, and after Bd5 that chance is gone."
    assert named not in explain.why_miss(board, pv[0], pv, -310)  # while the card is open: no give-away
    assert named in explain.why_miss(board, pv[0], pv, -310, best=board.parse_san("dxe4"))
    # The Blackburne Shilling trap: the e5 pawn is undefended, but taking it isn't the solution, so it isn't named
    board = chess.Board("r1bqkbnr/pppp1ppp/8/4p3/2BnP3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4")
    pv = line(board, "O-O Nxf3+ Qxf3")
    assert "chance is gone" not in explain.why_miss(board, pv[0], pv, 0, best=board.parse_san("Nxd4"))


def test_a_recapture_is_not_called_free():
    board = chess.Board("3q1rk1/3bbppp/ppn2n2/1p1Bp3/4P3/2P2N1P/PPQN1PP1/2KR3R b - - 1 14")
    pv = line(board, "Nxd5 exd5 Na5 Nxe5 Be8 Rhe1 Qxd5 b4")
    text = explain.why_miss(board, pv[0], pv, -463)
    assert "White answers 15. exd5: it takes back on d5 and attacks your knight on c6." in text
    assert "can be taken" not in text  # taking a bishop with a knight is a trade
    assert "you lose a knight and a pawn for a bishop" in text


def test_taking_a_pushed_pawn_is_no_recapture():
    board = chess.Board("2kr3r/ppp1n1pp/5p2/3Pp3/8/2N3P1/PP3P1P/R1KR4 b - - 4 17")
    pv = line(board, "c6 dxc6 Nxc6")
    assert "White answers 18. dxc6: it takes your pawn on c6." in explain.why_miss(board, pv[0], pv, 290)


def test_material_is_only_named_when_the_score_agrees():
    board = chess.Board(SCHOLAR)
    gambit = line(board, "Nf6 Ne2 d5 exd5 Bg4 Qd3 Bxe2 Qxe2")
    assert explain.material_story(board, gambit[:4], chess.BLACK) == "you lose a pawn"
    text = explain.outcome(board, gambit[:4], 10)
    assert "lose" not in text and "it's about equal" in text


def test_a_correct_move_in_a_worse_position_says_so():
    # White lost a knight for two pawns earlier; Nc3 is the best there is, and the position stays worse
    board = chess.Board("r1bqkb1r/pppp2p1/5n2/4p1B1/1nB1P3/3P4/PPP2PPP/RN1QK2R w KQ - 1 9")
    assert explain.balance(board, chess.WHITE) == "you're a knight down for two pawns"
    assert explain.balance(board, chess.BLACK) == "you're a knight up for two pawns"
    assert explain.before_move(board, -190) == \
        "You were already worse before your move (-1.9): you're a knight down for two pawns."
    pv = line(board, "Nc3 Be7 Qd2 c6")
    text = explain.why_move(board, pv, -190, before=-170)
    assert text.startswith("Nc3 develops the knight: there's no tactic, it brings another piece into play")
    assert "Afterwards you're still worse (-1.9)" in text
    # A piece already hanging, with the score before the move: both reasons still work
    hanging = chess.Board("rnb1k1nr/pppp1ppp/8/4p3/1bB1P2q/2PP4/PP3PPP/RNBQK1NR b KQkq - 0 4")
    nf6 = line(hanging, "Nf6 cxb4 O-O Nf3 Qh5")
    text = explain.why_miss(hanging, nf6[0], nf6, -760, before=-90)
    assert "It doesn't help your bishop on b4 (undefended)." in text and "you lose a bishop (-7.6)" in text
    # Queens traded on the way: the queen isn't taken 'for free'
    qg4 = line(board, "Qg4 Nxg4 Bxd8 Kxd8")
    text = explain.why_miss(board, qg4[0], qg4, -930)
    assert "Black answers 9... Nxg4: it takes your queen on g4 and" in text and "you lose a bishop" in text
    # Down material but winning: the score and the material are explained together
    raid = chess.Board(QUEEN_RAID)
    assert explain.before_move(raid, 450) == ("You were winning before your move (+4.5): you're a knight down for a "
                                              "pawn, but there's a tactic or an attack that makes up for it.")
    assert explain.balance(chess.Board(), chess.WHITE) == "material is level"
    assert explain.before_move(chess.Board(), 20) == "It was about equal before your move (+0.2): material is level."


def test_loose_pieces():
    board = chess.Board(QUEEN_RAID)
    assert explain.loose(board, chess.BLACK) == {}  # the queen and the bishop on a5 aren't attacked yet
    assert explain.loose(board, chess.WHITE) == {}  # e3 and g2 are defended
    board.push_san("f3")
    assert explain.loose(board, chess.WHITE) == {chess.E3: "undefended"}
