"""Play it out: the positions you were clearly winning in games you didn't win, played on against Stockfish until you win or
the win is gone (the phone's Train). Stockfish answers and judges in the same search. No Qt here.

Won is checkmate, or a position so winning that Stockfish gives up. The win is gone when the score falls under SLIPPED or
the game is drawn; then the move that cost the most is named, with the better one."""
from __future__ import annotations

import dataclasses
import itertools
import sqlite3
from collections.abc import Callable
from typing import Protocol

import chess
import chess.engine

from . import analysis, board_svg, db, explain, own, stats, swings
from .phone import Spans, spans

TIME = 0.5          # s for Stockfish's move, and for its score of yours
SLIPPED = 150       # centipawns: under this the win is gone
GIVES_UP = 1000     # Stockfish gives up when you stand at least this well…
GIVES_UP_AFTER = 3  # …after this many of your moves in a row


class Player(Protocol):
    """What this needs from Stockfish (phone.engine() has it)."""

    def play(self, board: chess.Board, limit: chess.engine.Limit, *,
             info: chess.engine.Info) -> chess.engine.PlayResult: ...


@dataclasses.dataclass(frozen=True)
class Position:
    """The position to play from in one of your games."""
    game: sqlite3.Row
    ply: int
    fen: str
    score: int  # yours, in centipawns


@dataclasses.dataclass(frozen=True)
class Counts:
    total: int
    open: int  # not won yet


def positions(con: sqlite3.Connection) -> list[Position]:
    """The positions to play out, newest game first."""
    out = []
    for g in reversed(stats.user_games(con, analyzed_only=True)):
        if not g["user_result"] or swings.kept(swings.WINNING, g):
            continue
        found = swings.to_play(con, g)
        if found is not None:
            out.append(Position(g, *found))
    return out


def standing(con: sqlite3.Connection) -> dict[str, tuple[int, bool]]:
    """How often each game's position was played (by the game's hash), and whether it was won."""
    out: dict[str, tuple[int, bool]] = {}
    for r in own.attempts(con, own.PLAYOUT):
        n, won = out.get(r["game_hash"], (0, False))
        out[r["game_hash"]] = (n + 1, won or bool(r["success"]))
    return out


def counts(con: sqlite3.Connection) -> Counts:
    all_, tried = positions(con), standing(con)
    return Counts(len(all_), sum(not tried.get(p.game["hash"], (0, False))[1] for p in all_))


def following(con: sqlite3.Connection, after: Position | None = None) -> Position | None:
    """The next position not won yet, after this one in the list; any other when all are won. None when there are none."""
    all_, tried = positions(con), standing(con)
    at = next((i for i, p in enumerate(all_) if after is not None and p.game["hash"] == after.game["hash"]), -1)
    order = all_[at + 1:] + all_[:at + 1]
    return next((p for p in order if not tried.get(p.game["hash"], (0, False))[1]), order[0] if order else None)


class Attempt:
    """One attempt. state: 'player' (your move), 'thinking' (opponent() plays the answer), 'over'."""

    def __init__(self, engine: Callable[[], Player], pos: Position, on_finish: Callable[[bool], None] | None = None) -> None:
        self._engine = engine
        self._on_finish = on_finish
        self.pos = pos
        self.board = chess.Board(pos.fen)
        self.me = self.board.turn
        self.state = "player"
        self.won: bool | None = None  # None while playing, and when Stockfish failed
        self.scores = [pos.score]     # yours: at the start and after each of your moves
        self.feedback: Spans = []
        self.arrows: list[board_svg.Arrow] = []
        self.shown: chess.Board | None = None  # the position before the move that let the win go, once it's over

    @property
    def view_board(self) -> chess.Board:
        return self.shown if self.shown is not None else self.board

    def move(self, uci: str) -> bool:
        """Your move. False when it isn't legal now."""
        if self.state != "player":
            return False
        try:
            played = chess.Move.from_uci(uci)
        except ValueError:
            return False
        if played not in self.board.legal_moves:
            return False
        self.board.push(played)
        self.feedback = []
        if self.board.is_checkmate():
            self._win("Checkmate.")
        elif (why := self._draw()) is not None:
            self.scores.append(0)
            self._lose(why)
        else:
            self.state = "thinking"
        return True

    def opponent(self) -> None:
        """Stockfish's answer, and its score of your move."""
        if self.state != "thinking":
            return
        try:
            move, score = self._ask(self.board)
        except Exception:  # shown to the player: the attempt stops and isn't counted
            self.feedback = spans(("critical", "Stockfish stopped working."), " This attempt isn't counted.")
            self.state = "over"
            return
        self.scores.append(self.scores[-1] if score is None else score)
        if self.scores[-1] < SLIPPED:
            self._lose("The win is gone.", move)
            return
        last = self.scores[1:][-GIVES_UP_AFTER:]
        if len(last) == GIVES_UP_AFTER and min(last) >= GIVES_UP:
            self._win(f"Stockfish gives up: you're at {analysis.score_text(self.scores[-1])}.")
            return
        self.board.push(move)
        why = self._draw()
        if why is not None:
            self._lose(why)
        else:
            self.state = "player"

    def give_up(self) -> None:
        if self.state != "over":
            self._lose("You gave up.")

    # ------------------------------------------------------------------ internals
    def _ask(self, board: chess.Board) -> tuple[chess.Move, int | None]:
        """Stockfish's move, and the score from your side."""
        result = self._engine().play(board, chess.engine.Limit(time=TIME), info=chess.engine.INFO_SCORE)
        if result.move is None:
            raise RuntimeError("it has no move here.")
        score = result.info.get("score")
        return result.move, None if score is None else score.pov(self.me).score(mate_score=analysis.MATE)

    def _draw(self) -> str | None:
        b = self.board
        if b.is_stalemate():
            return "Stalemate: a draw."
        if b.is_insufficient_material():
            return "There isn't enough left to give mate: a draw."
        if b.is_repetition(3):
            return "The same position came up three times: a draw."
        if b.is_fifty_moves():
            return "Fifty moves without a capture or a pawn move: a draw."
        return None

    def _moves(self) -> int:
        return (len(self.board.move_stack) + 1) // 2

    def _win(self, why: str) -> None:
        n = self._moves()
        self.feedback = spans(("good b", "Won."), f" {why} You took {n} move{'' if n == 1 else 's'}.")
        self._finish(True, {})

    def _lose(self, why: str, reply: chess.Move | None = None) -> None:
        """The win is gone: name the move that cost the most, what answers it, and the better move. reply: Stockfish's
        answer to your last move, when it isn't on the board."""
        self.feedback = spans(("serious b", "Not won this time."), f" {why}")
        k = self._costliest()
        if k is None:
            self._finish(False, {})
            return
        line = [*self.board.move_stack, *([reply] if reply is not None else [])]
        before = chess.Board(self.pos.fen)
        for m in line[:2 * k]:
            before.push(m)
        played = line[2 * k]
        was, now = self.scores[k], self.scores[k + 1]
        try:
            best = self._ask(before)[0]
        except Exception:  # the move is still named, only not the better one
            best = None
        better = best if best != played else None
        self.shown = before
        self.arrows = board_svg.move_arrows(played, better, board_svg.PLAYED_ARROW)
        self.feedback += spans(
            "\nIt slipped most with ", ("b", explain.label(before, played)),
            f" ({analysis.score_text(was)} to {analysis.score_text(now)}). ",
            explain.why_miss(before, played, line[2 * k:2 * k + 2], now, better, was))
        if better is not None:
            self.feedback += spans("\nBetter was ", ("good b", explain.label(before, better)), ".")
        self._finish(False, {"slip": k})

    def _costliest(self) -> int | None:
        """Which of your moves cost the most (0 is the first); None when none of them cost a pawn or more."""
        capped = [max(-GIVES_UP, min(GIVES_UP, s)) for s in self.scores]
        drops = [a - b for a, b in itertools.pairwise(capped)]
        if not drops or max(drops) < 100:
            return None
        return drops.index(max(drops))

    def _finish(self, won: bool, data: dict) -> None:
        self.state = "over"
        self.won = won
        own.record(db.db(), own.PLAYOUT, self.pos.game["hash"], self.pos.ply, won, score=self._moves(),
                   data={**data, "moves": [m.uci() for m in self.board.move_stack]})
        if self._on_finish is not None:
            self._on_finish(won)
