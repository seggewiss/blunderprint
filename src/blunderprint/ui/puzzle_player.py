"""Plays one Lichess puzzle on a BoardWidget: the opponent's opening move, your moves, the opponent's answers."""
from __future__ import annotations

import time

import chess
from PySide6.QtCore import QObject, QTimer, Signal

from .. import puzzles
from . import theme
from .board import BEST_ARROW, Arrow, BoardWidget

SETUP_DELAY = 700    # ms before the opponent's first move, so you see what changed
REPLY_DELAY = 450    # ms before the opponent answers a correct move
UNDO_DELAY = 1100    # ms a wrong move stays on the board
SOLUTION_STEP = 650  # ms between moves when the solution is shown


class PuzzlePlayer(QObject):
    feedback = Signal(str)   # rich text for the player
    finished = Signal(bool)  # True = solved without a wrong move (the Lichess rule)

    def __init__(self, board: BoardWidget, parent=None):
        super().__init__(parent)
        self.board = board
        self.solver: puzzles.Solver | None = None
        self.active = False
        self.seconds: float | None = None
        self._gen = 0
        self._t0 = 0.0
        self._busy = False

    # ------------------------------------------------------------------ public
    def load(self, row) -> None:
        self._gen += 1
        self.solver = s = puzzles.Solver(row["fen"], row["moves"], bool(row["setup"]))
        self.active, self._busy, self.seconds, self._t0 = True, True, None, 0.0
        self.board.ask_promotion = True
        self.board.interactive = False
        self.board.set_position(s.board, None, [], orientation=s.player)
        if s.setup:
            self._later(SETUP_DELAY, self._play_setup)
        else:
            self._ready()

    def stop(self) -> None:
        self._gen += 1
        self.active = False
        self.board.interactive = False

    @property
    def to_move(self) -> str:
        return "White" if self.solver and self.solver.player == chess.WHITE else "Black"

    def handle(self, move: chess.Move) -> None:
        s = self.solver
        if not self.active or self._busy or s is None:
            return
        san = s.board.san(move)
        result = s.try_move(move)
        if result == "wrong":
            wrong = s.board.copy()
            wrong.push(move)
            self.board.set_position(wrong, move, [])
            self.board.interactive = False
            self._busy = True
            self.feedback.emit(f"<span style='color:{theme.SERIOUS}'><b>{san} isn't the move.</b></span> "
                               "Try again, or press Show solution. The puzzle counts as missed.")
            self._later(UNDO_DELAY, self._undo)
            return
        self.board.set_position(s.board, move, [])
        if result == "solved":
            self._end()
            return
        self.feedback.emit(f"<span style='color:{theme.GOOD_TEXT}'><b>{san}: best move.</b></span> Keep going…")
        self.board.interactive = False
        self._busy = True
        self._later(REPLY_DELAY, self._reply)

    def show_solution(self) -> None:
        s = self.solver
        if not self.active or s is None:
            return
        self._gen += 1  # cancel a pending opponent move or undo
        if s.setup and s.i == 0:
            move = s.setup_move()
            self.board.set_position(s.board, move, [])
        elif s.board.turn != s.player and not s.done:  # a correct move whose answer hasn't been played yet
            move = s.reply()
            self.board.set_position(s.board, move, [])
        else:
            self.board.set_position(s.board, s.board.peek() if s.board.move_stack else None, [])
        s.missed = True
        self._busy = True
        self.board.interactive = False
        if not self._t0:
            self._t0 = time.monotonic()
        line = s.rest_san()
        self.feedback.emit(f"Solution: <b>{line}</b>")
        self._later(250, self._solution_step)

    # ------------------------------------------------------------------ steps
    def _later(self, ms: int, fn) -> None:
        gen = self._gen
        QTimer.singleShot(ms, lambda: gen == self._gen and fn())

    def _play_setup(self) -> None:
        move = self.solver.setup_move()
        self.board.set_position(self.solver.board, move, [])
        self._ready()

    def _ready(self) -> None:
        self._busy = False
        self.board.interactive = True
        self._t0 = time.monotonic()

    def _undo(self) -> None:
        s = self.solver
        self.board.set_position(s.board, s.board.peek() if s.board.move_stack else None, [])
        self._busy = False
        self.board.interactive = True

    def _reply(self) -> None:
        move = self.solver.reply()
        self.board.set_position(self.solver.board, move, [])
        if self.solver.done:  # a solution that ends on the opponent's move (rare)
            self._end()
            return
        self._busy = False
        self.board.interactive = True

    def _solution_step(self) -> None:
        s = self.solver
        if s.done:
            self._end()
            return
        move = s.moves[s.i]
        mine = s.board.turn == s.player
        s.board.push(move)
        s.i += 1
        self.board.set_position(s.board, move, [Arrow(move.from_square, move.to_square, BEST_ARROW)] if mine else [])
        self._later(SOLUTION_STEP, self._solution_step)

    def _end(self) -> None:
        self.active = False
        self._busy = False
        self.board.interactive = False
        self.seconds = time.monotonic() - self._t0 if self._t0 else None
        self.finished.emit(not self.solver.missed)
