"""Why a stored mistake was one, in words: what the move left loose, what answers it and what that costs, and the point of
the better move. Read off the board and the stored engine lines (explain.py), so no engine runs. No Qt here."""
from __future__ import annotations

import dataclasses
import sqlite3

import chess

from . import analysis, explain


@dataclasses.dataclass(frozen=True)
class Reason:
    why: str      # what the move did wrong, the answer to it and what it costs
    better: str   # '14.Nd5', '' when nothing better is stored
    point: str    # why the better move is better
    line: str     # its line, '14. Nd5 Qd8 15. Nxf6+'
    human: str    # the move the PC's drill card asks for, when it isn't Stockfish's: '14.Qe2'


def _uci(board: chess.Board, uci: str | None) -> chess.Move | None:
    try:
        move = chess.Move.from_uci(uci or "")
    except ValueError:
        return None
    return move if move in board.legal_moves else None


def mistake(con: sqlite3.Connection, r: sqlite3.Row) -> Reason | None:
    """The reason behind a row of moves; None when its analysis lacks what that needs."""
    if not r["fen_before"] or r["eval_after"] is None or r["eval_before"] is None:
        return None
    board = chess.Board(r["fen_before"])
    move = _uci(board, r["uci"])
    if move is None:
        return None
    best = _uci(board, r["best_uci"])
    after = board.copy(stack=False)
    after.push(move)
    before_cp, after_cp = analysis.pov(r["eval_before"], board.turn), analysis.pov(r["eval_after"], board.turn)
    why = explain.why_miss(board, move, [move, *explain.read_line(after, r["reply_line"])], after_cp, best, before_cp)
    if best is None or best == move:
        return Reason(why, "", "", "", "")
    line = explain.read_line(board, r["best_line"])
    if not line or line[0] != best:
        line = [best]
    human = con.execute("SELECT uci FROM drill_human WHERE game_id=? AND ply=?", (r["game_id"], r["ply"])).fetchone()
    found = _uci(board, human["uci"]) if human is not None else None
    return Reason(why, explain.label(board, best), explain.move_reason(board, line, before_cp),
                  board.variation_san(line[:8]), explain.label(board, found) if found not in (None, best) else "")
