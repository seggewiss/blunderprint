"""Plays one Lichess puzzle on a BoardWidget: the opponent's opening move, your moves, the opponent's answers.
One try: the first wrong move ends the puzzle and stays on the board."""
from __future__ import annotations

import time

import chess
from PySide6.QtCore import QObject, QTimer, Signal

from .. import puzzles
from .board import BoardWidget

SETUP_DELAY = 700    # ms before the opponent's first move, so you see what changed
REPLY_DELAY = 450    # ms before the opponent answers a correct move


class PuzzlePlayer(QObject):
    feedback = Signal(str)   # rich text for the player
    turn = Signal()          # your move: the board shows the position you play from
    finished = Signal(bool)  # True = solved; False = the first wrong move (the Lichess rule)

    def __init__(self, board: BoardWidget, parent=None):
        super().__init__(parent)
        self.board = board
        self.solver: puzzles.Solver | None = None
        self.active = False
        self.seconds: float | None = None
        self.wrong: chess.Move | None = None  # the move that ended it
        self._gen = 0
        self._t0 = 0.0
        self._busy = False

    # ------------------------------------------------------------------ public
    def load(self, row) -> None:
        self._gen += 1
        self.solver = s = puzzles.Solver(row["fen"], row["moves"], bool(row["setup"]))
        self.active, self._busy, self.seconds, self._t0, self.wrong = True, True, None, 0.0, None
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

    @property
    def waiting(self) -> bool:
        """The opponent's move that starts the puzzle isn't played yet."""
        s = self.solver
        return s is not None and s.setup and s.i == 0

    def start(self) -> chess.Board:
        """The position you play from: after the opponent's first move."""
        s = self.solver
        if s is None:
            return chess.Board()
        board = s.start.copy()
        if s.setup:
            board.push(s.moves[0])
        return board

    def tried(self) -> list[chess.Move]:
        """The moves from start(): yours and the opponent's answers, the last one the wrong move if there was one."""
        s = self.solver
        if s is None:
            return []
        moves = list(s.board.move_stack[1 if s.setup else 0:])
        return moves + [self.wrong] if self.wrong is not None else moves

    def board_now(self) -> chess.Board:
        """The board as it stands, the wrong move included."""
        s = self.solver
        board = s.board.copy() if s is not None else chess.Board()
        if self.wrong is not None:
            board.push(self.wrong)
        return board

    def handle(self, move: chess.Move) -> None:
        s = self.solver
        if not self.active or self._busy or s is None:
            return
        san = s.board.san(move)
        result = s.try_move(move)
        if result == "wrong":
            self.wrong = move
            self.board.set_position(self.board_now(), move, [])
            self._end()
            return
        self.board.set_position(s.board, move, [])
        if result == "solved":
            self._end()
            return
        self.feedback.emit(f"{san} is right. Keep going.")
        self.board.interactive = False
        self._busy = True
        self._later(REPLY_DELAY, self._reply)

    # ------------------------------------------------------------------ steps
    def _later(self, ms: int, fn) -> None:
        gen = self._gen
        QTimer.singleShot(ms, lambda: gen == self._gen and fn())

    def _play_setup(self) -> None:
        s = self.solver
        if s is None:
            return
        move = s.setup_move()
        self.board.set_position(s.board, move, [])
        self._ready()

    def _ready(self) -> None:
        self._busy = False
        self.board.interactive = True
        self._t0 = time.monotonic()
        self.turn.emit()

    def _reply(self) -> None:
        s = self.solver
        if s is None:
            return
        move = s.reply()
        self.board.set_position(s.board, move, [])
        if s.done:  # a solution that ends on the opponent's move (rare)
            self._end()
            return
        self._busy = False
        self.board.interactive = True
        self.turn.emit()

    def _end(self) -> None:
        self.active = False
        self._busy = False
        self.board.interactive = False
        self.seconds = time.monotonic() - self._t0 if self._t0 else None
        self.finished.emit(self.solver is not None and not self.solver.missed)
