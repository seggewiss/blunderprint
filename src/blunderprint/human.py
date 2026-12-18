"""Human moves: which move a player a bit stronger than you would find, so the Drill never asks for engine moves.

Maia (CSSLab, University of Toronto, https://maiachess.com) is a family of neural networks trained on millions of
Lichess games, one per rating band from 1100 to 1900. Run in Leela Chess Zero (lc0) at a single node, it returns
the network's raw move probabilities with no search: how likely a player of that rating is to play each move.

A drill card's solution is the human-best move: of the moves a player of the card's level would consider (Maia
gives them at least MIN_P), plus Stockfish's first choice when it is a check or a capture (those you should always
look at), the one Stockfish rates highest. All of them, and the game move, are scored in one Stockfish search so the
comparison is fair. If none of them beats the game move by a mistake's margin and Stockfish's first choice isn't
among them, only an engine would find the fix: the card is set aside.
"""
from __future__ import annotations

import io
import os
import re
import shutil
import sqlite3
import statistics
import subprocess
from dataclasses import dataclass
from pathlib import Path

import chess
import chess.engine
import chess.pgn

from . import analysis, db

LEVELS = tuple(range(1100, 2000, 100))  # the Maia networks
LEVEL_ABOVE = 200      # solutions come from players about this much stronger than you
MIN_P = 0.05           # a move at least 5 % of the level's players would play is one they consider
MAX_CANDIDATES = 6
TEACH_GAP = analysis.MISTAKE  # win %: the human-best move must beat the game move by a mistake's margin
PREP_LIMIT = chess.engine.Limit(depth=16, time=2.0)


# ------------------------------------------------------------------ finding lc0 and the networks

def find_lc0() -> str | None:
    name = "lc0.exe" if os.name == "nt" else "lc0"
    for folder in db.engine_dirs():
        p = folder / "lc0" / name
        if p.is_file():
            return str(p)
    return shutil.which("lc0")


def weights_file(level: int) -> Path | None:
    for folder in db.engine_dirs():
        p = folder / "maia" / f"maia-{level}.pb.gz"
        if p.is_file():
            return p
    return None


def installed_levels() -> list[int]:
    return [lv for lv in LEVELS if weights_file(lv) is not None]


def available() -> bool:
    return find_lc0() is not None and bool(installed_levels())


def player_rating(con: sqlite3.Connection) -> int | None:
    """The median of your ratings in your last 20 games that count (scope.py)."""
    from . import scope
    cond, params = scope.where(con)
    ratings = [r[0] for r in con.execute(
        f"SELECT g.user_elo FROM games g WHERE g.user_elo > 0 AND {cond} ORDER BY g.date DESC, g.id DESC LIMIT 20",
        params)]
    return round(statistics.median(ratings)) if ratings else None


def level_for(con: sqlite3.Connection, setting: str | None = None) -> int | None:
    """The Maia level of the drill's solutions (None: Maia isn't installed): the setting (or the one given), or for
    'auto' your rating plus LEVEL_ABOVE, as the nearest installed network."""
    levels = installed_levels()
    if not levels or find_lc0() is None:
        return None
    if setting is None:
        setting = db.get("human_level", con)
    if setting.isdigit():
        want = int(setting)
    else:
        rating = player_rating(con)
        want = rating + LEVEL_ABOVE if rating else 1500
    return min(levels, key=lambda lv: (abs(lv - want), lv))


# ------------------------------------------------------------------ Maia

_STAT = re.compile(r"^\s*(\S+)\s+\(\s*\d+\s*\)\s+N:.*?\(P:\s*([\d.]+)%\)")


def parse_policy(board: chess.Board, lines: list[str]) -> dict[chess.Move, float]:
    """Move probabilities from lc0's VerboseMoveStats lines ('e2e4  (322 ) N: 0 (+ 0) (P: 23.45%) ...')."""
    out: dict[chess.Move, float] = {}
    for line in lines:
        m = _STAT.match(line)
        if not m or m.group(1) == "node":
            continue
        try:
            move = board.parse_uci(m.group(1))  # also reads lc0's king-takes-rook castling
        except ValueError:
            continue
        out[move] = float(m.group(2)) / 100
    total = sum(out.values())
    return {mv: p / total for mv, p in out.items()} if total > 0 else out


class Maia:
    """One Maia network in lc0, asked for move probabilities only (one node, no search)."""

    def __init__(self, level: int, lc0: str | None = None):
        path, weights = lc0 or find_lc0(), weights_file(level)
        if not path or weights is None:
            raise RuntimeError(f"Maia {level} isn't installed (run tools/fetch_maia.py).")
        kwargs: dict = {"stderr": subprocess.DEVNULL}  # lc0 prints a banner and its settings there
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        self.level = level
        self.engine = chess.engine.SimpleEngine.popen_uci(path, **kwargs)
        try:
            # Temperature 1: the network's own distribution (lc0's default sharpens it for play).
            self.engine.configure({"WeightsFile": str(weights), "VerboseMoveStats": True, "PolicyTemperature": "1.0",
                                   "Threads": 1})
        except Exception:
            self.engine.quit()
            raise

    def policy(self, board: chess.Board) -> dict[chess.Move, float]:
        """How likely a player of this level is to play each legal move. The board's move stack is sent
        along: the network also reads the last moves."""
        with self.engine.analysis(board, chess.engine.Limit(nodes=1)) as search:
            lines = [info["string"] for info in search if "string" in info]
        return parse_policy(board, lines)

    def quit(self) -> None:
        try:
            self.engine.quit()
        except Exception:
            pass


# ------------------------------------------------------------------ the human-best move

def candidates(board: chess.Board, policy: dict[chess.Move, float], engine_best: chess.Move | None,
               game_move: chess.Move | None) -> list[chess.Move]:
    """The moves a player of the level would consider (never the game move), most likely first, and Stockfish's
    first choice if it's a check or a capture."""
    ranked = [m for m, _p in sorted(policy.items(), key=lambda kv: -kv[1]) if m != game_move]
    picks = [m for m in ranked if policy[m] >= MIN_P][:MAX_CANDIDATES] or ranked[:1]
    if (engine_best is not None and engine_best != game_move and engine_best not in picks
            and board.is_legal(engine_best) and (board.is_capture(engine_best) or board.gives_check(engine_best))):
        picks.append(engine_best)
    return picks


@dataclass
class Solution:
    level: int
    move: chess.Move | None   # None: no human move is clearly better than the game move (the card is set aside)
    san: str = ""
    line: str = ""            # SAN from the card's position, starting with the move
    cp: int = 0               # its score, mover's view
    game_cp: int = 0          # the game move's score in the same search
    p: float = 0.0            # Maia's probability for it
    considered: str = ""      # the candidates as "uci:p" (p in %), most likely first

    @property
    def gap(self) -> float:
        return analysis.win_pct(self.cp) - analysis.win_pct(self.game_cp)


def solve(stockfish: chess.engine.SimpleEngine, maia: Maia, board: chess.Board, game_move: chess.Move,
          engine_best: chess.Move | None, limit: chess.engine.Limit = PREP_LIMIT) -> Solution:
    policy = maia.policy(board)
    cands = candidates(board, policy, engine_best, game_move)
    scores = analysis.search_moves(stockfish, board, cands + [game_move], limit)
    game_cp = scores[game_move][0]
    best = max(cands, key=lambda m: scores[m][0])
    cp, pv = scores[best]
    sol = Solution(level=maia.level, move=best, san=board.san(best), line=board.variation_san(pv[:8]), cp=cp,
                   game_cp=game_cp, p=policy.get(best, 0.0),
                   considered=",".join(f"{m.uci()}:{100 * policy.get(m, 0.0):.1f}" for m in cands))
    if sol.gap < TEACH_GAP and engine_best not in cands:  # the clearly better moves are all engine moves
        sol.move = None
    return sol


def card_board(pgn: str | None, ply: int, fen: str) -> chess.Board:
    """The card's position with the game's moves that led to it (Maia reads the last moves), or just the FEN."""
    if pgn:
        try:
            game = chess.pgn.read_game(io.StringIO(pgn))
            if game is not None:
                board = game.board()
                for i, move in enumerate(game.mainline_moves()):
                    if i == ply:
                        break
                    board.push(move)
                if board.fen() == fen:
                    return board
        except (ValueError, AssertionError):
            pass
    return chess.Board(fen)


# ------------------------------------------------------------------ storage

SET_ASIDE = ("EXISTS (SELECT 1 FROM drill_human h WHERE h.game_id = d.game_id AND h.ply = d.ply "
             "AND h.uci IS NULL)")  # SQL: drill card d is set aside


def store(con: sqlite3.Connection, game_id: int, ply: int, sol: Solution) -> None:
    con.execute("""INSERT OR REPLACE INTO drill_human(game_id, ply, level, uci, san, line, cp, game_cp, p, considered)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (game_id, ply, sol.level, sol.move.uci() if sol.move else None, sol.san, sol.line, sol.cp,
                 sol.game_cp, sol.p, sol.considered))
    con.commit()


def stored(con: sqlite3.Connection, game_id: int, ply: int, level: int) -> sqlite3.Row | None:
    return con.execute("SELECT * FROM drill_human WHERE game_id=? AND ply=? AND level=?",
                       (game_id, ply, level)).fetchone()


def forget_other_levels(con: sqlite3.Connection, level: int) -> None:
    """Solutions from another level no longer apply (the setting or your rating changed)."""
    if con.execute("DELETE FROM drill_human WHERE level != ?", (level,)).rowcount:
        con.commit()


def prepare(con: sqlite3.Connection, stockfish: chess.engine.SimpleEngine, maia: Maia, game_id: int,
            ply: int) -> Solution:
    r = con.execute("""SELECT m.fen_before, m.uci, m.best_uci, g.pgn FROM moves m JOIN games g ON g.id = m.game_id
                       WHERE m.game_id=? AND m.ply=?""", (game_id, ply)).fetchone()
    board = card_board(r["pgn"], ply, r["fen_before"])
    engine_best = chess.Move.from_uci(r["best_uci"]) if r["best_uci"] else None
    sol = solve(stockfish, maia, board, chess.Move.from_uci(r["uci"]), engine_best)
    store(con, game_id, ply, sol)
    return sol


def unprepared(con: sqlite3.Connection, level: int, game_id: int | None = None) -> list[tuple[int, int]]:
    """Drill cards without a solution for this level, the ones due first. Paused cards (their game doesn't count)
    wait until they come back."""
    from . import scope
    cond, cparams = scope.where(con)
    q = f"""SELECT d.game_id, d.ply FROM drill d JOIN games g ON g.id = d.game_id
           WHERE {cond}
             AND NOT EXISTS (SELECT 1 FROM drill_human h WHERE h.game_id = d.game_id AND h.ply = d.ply AND h.level = ?)"""
    params: list = [*cparams, level]
    if game_id is not None:
        q += " AND d.game_id = ?"
        params.append(game_id)
    return [(r[0], r[1]) for r in con.execute(q + " ORDER BY d.due, d.game_id, d.ply", params)]


def set_aside_count(con: sqlite3.Connection) -> int:
    return con.execute(f"SELECT COUNT(*) FROM drill d WHERE {SET_ASIDE}").fetchone()[0]
