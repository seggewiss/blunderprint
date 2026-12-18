"""The move a locked card wanted, on the board and in words: a green arrow for it beside your move's arrow (amber when
your move was sound, red when it was a mistake), its reason, and its line to play through on the board with the two
buttons or ← →. After a mistake a toggle plays your move's line instead."""
from __future__ import annotations

import html

import chess
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from ..explain import label
from . import theme
from .board import BEST_ARROW, Arrow, BoardWidget

MAX_PLIES = 10  # the most of a line the box shows and plays through


def playable(board: chess.Board, line: list[chess.Move]) -> list[chess.Move]:
    """The line up to its first move that isn't legal (an old stored line, a puzzle that doesn't fit)."""
    b = board.copy(stack=False)
    out = []
    for move in line[:MAX_PLIES]:
        if not b.is_legal(move):
            break
        out.append(move)
        b.push(move)
    return out


def line_html(board: chess.Board, line: list[chess.Move], current: int) -> str:
    """'9.Nb5 Nxe5 10.dxe5 …' as rich text, the move at index `current` marked (-1: none)."""
    b = board.copy(stack=False)
    parts = []
    for i, move in enumerate(line):
        text = label(b, move) if i == 0 or b.turn == chess.WHITE else b.san(move)
        text = html.escape(text)
        if i == current:
            text = (f"<span style='background: {theme.ACCENT_SOFT}; color: {theme.TEXT}; font-weight: 600;'>"
                    f"&nbsp;{text}&nbsp;</span>")
        parts.append(text)
        b.push(move)
    return "&nbsp; ".join(parts)


class SolutionBox(QFrame):
    """'The move: 9.Nb5', why, and its line on `board` (index 0: the card's position with the arrows). The step
    buttons sit on the title row, or with `steps_below` on a row of their own under the reason with a hint (Puzzles,
    which has the room)."""

    def __init__(self, board: BoardWidget, parent=None, steps_below: bool = False):
        super().__init__(parent)
        self.board = board
        self.setObjectName("solutionBox")
        self.setStyleSheet(f"QFrame#solutionBox {{ background: {theme.SURFACE_2}; border-radius: 8px; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)
        self.title = QLabel()
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setWordWrap(True)
        self.title.setStyleSheet(f"font-size: 17px; font-weight: 700; color: {theme.GOOD_TEXT};")
        self.back = QPushButton("‹")
        self.back.setToolTip("Back one move (←)")
        self.forward = QPushButton("›")
        self.forward.setToolTip("Forward one move (→)")
        for b in (self.back, self.forward):
            b.setFixedSize(34, 28)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.back.clicked.connect(lambda: self.step(-1))
        self.forward.clicked.connect(lambda: self.step(1))
        self.reason = QLabel()
        self.reason.setTextFormat(Qt.TextFormat.PlainText)
        self.reason.setWordWrap(True)
        self.reason.setStyleSheet(f"font-size: 14px; color: {theme.TEXT};")
        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(self.title, 1)
        steps = QHBoxLayout()
        steps.setSpacing(6)
        steps.addWidget(self.back)
        steps.addWidget(self.forward)
        if steps_below:
            hint = QLabel("Play it through on the board · ← →")
            hint.setStyleSheet(f"font-size: 13px; color: {theme.TEXT_2}; padding-left: 4px;")
            steps.addWidget(hint, 1)
            lay.addLayout(top)
            lay.addWidget(self.reason)
            lay.addLayout(steps)
        else:
            top.addLayout(steps)
            lay.addLayout(top)
            lay.addWidget(self.reason)

        self.toggle = QFrame()
        t = QHBoxLayout(self.toggle)
        t.setContentsMargins(0, 0, 0, 0)
        t.setSpacing(0)
        self.show_move = QPushButton("The move")
        self.show_yours = QPushButton("Your move")
        self._group = QButtonGroup(self)
        for b in (self.show_move, self.show_yours):
            b.setCheckable(True)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setObjectName("segment")
            # room for the bold text of the checked one: the size hint is measured on the regular weight
            bold = b.font()
            bold.setWeight(QFont.Weight.DemiBold)
            b.setMinimumWidth(QFontMetrics(bold).horizontalAdvance(b.text()) + 2 * 14 + 8)
            self._group.addButton(b)
            t.addWidget(b)
        t.addStretch(1)
        self.show_move.setToolTip("Play the move's line on the board")
        self.show_yours.setToolTip("Play your move's line on the board")
        self.show_move.clicked.connect(lambda: self._choose("move"))
        self.show_yours.clicked.connect(lambda: self._choose("yours"))
        lay.addWidget(self.toggle)

        self.moves = QLabel()
        self.moves.setTextFormat(Qt.TextFormat.RichText)
        self.moves.setWordWrap(True)
        self.moves.setStyleSheet(f"font-size: 14px; color: {theme.TEXT_2};")
        lay.addWidget(self.moves)

        self._start = chess.Board()
        self._last: chess.Move | None = None
        self._arrows: list[Arrow] = []
        self._lines: dict[str, list[chess.Move]] = {"move": [], "yours": []}
        self._which = "move"
        self._at = 0
        self.hide()

    def show_line(self, start: chess.Board, title: str, reason: str, line: list[chess.Move],
                  arrows: list[Arrow] | None = None, yours: list[chess.Move] | None = None, at: int = 0) -> None:
        """Show the move: `start` is the card's position (its last move, if it has one, is highlighted), `line` the
        move's line from there, `arrows` what the board shows at the start, `yours` your move's line for the toggle
        (None: no toggle), `at` how far into the line the board starts."""
        self._start = start.copy()
        self._last = start.peek() if start.move_stack else None
        self._arrows = list(arrows or [])
        self._lines = {"move": playable(start, line), "yours": playable(start, yours or [])}
        self._which = "move"
        self._at = max(0, min(at, len(self._lines["move"])))
        self.title.setText(title)
        self.reason.setText(reason)
        self.reason.setVisible(bool(reason))
        self.toggle.setVisible(bool(self._lines["yours"]))
        self.show_move.setChecked(True)
        self.show()
        self._draw()

    def step(self, delta: int) -> None:
        """One move forward (1) or back (-1) in the line on the board."""
        if self.isHidden():
            return
        line = self._lines[self._which]
        at = max(0, min(len(line), self._at + delta))
        if at != self._at:
            self._at = at
            self._draw()

    def _choose(self, which: str) -> None:
        if which != self._which:
            self._which, self._at = which, 0
            self._draw()

    def _draw(self) -> None:
        line = self._lines[self._which]
        board = self._start.copy(stack=False)
        for move in line[:self._at]:
            board.push(move)
        last = line[self._at - 1] if self._at else self._last
        self.board.set_position(board, last, self._arrows if self._at == 0 else [])
        self.moves.setText(line_html(self._start, line, max(0, self._at - 1)))  # at the start: the arrows' move
        self.back.setEnabled(self._at > 0)
        self.forward.setEnabled(self._at < len(line))

    def position(self) -> int:
        """How far into the line the board is (for tests)."""
        return self._at

    def texts(self) -> str:
        return "" if self.isHidden() else " ".join((self.title.text(), self.reason.text()))


def move_arrows(tried: chess.Move | None, best: chess.Move, color: str) -> list[Arrow]:
    """Your move's arrow in `color`, then the move's in green on top; just the green one when they're the same."""
    arrows = []
    if tried is not None and tried != best:
        arrows.append(Arrow(tried.from_square, tried.to_square, color))
    arrows.append(Arrow(best.from_square, best.to_square, BEST_ARROW))
    return arrows
