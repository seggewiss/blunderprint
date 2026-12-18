"""What the Drill and the Puzzles panels show around your one move. Before it: whose turn it is and the last move, no
more. After it: the locked result (solved, sound but not the best, a mistake, or a missed puzzle) with how it was
counted, the move the card wanted and why (solution.py), and the card's category."""
from __future__ import annotations

import chess
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from ..export import move_label
from . import theme
from .board import BoardWidget
from .solution import SolutionBox

SIDE_WIDTH = 380  # the side column of the Drill and the Puzzles; the board takes the rest of the window
NO_MOVES = "No moves yet"
SOLVED_MARK = "✓"
_JUDGEMENT = {"blunder": (theme.CRITICAL_TEXT, theme.CRITICAL_SOFT), "mistake": (theme.SERIOUS, "#3a2418"),
              "inaccuracy": (theme.WARNING, "#3a2f12")}


def side_name(color: chess.Color) -> str:
    return "White" if color == chess.WHITE else "Black"


def last_move_text(board: chess.Board) -> str | None:
    """The move that led to this position, numbered ('13...f5'); 'No moves yet' at the start of a game; None when
    the board doesn't know (a position without the moves before it)."""
    if board.move_stack:
        before = board.copy()
        move = before.pop()
        return move_label(before, move)
    if board.board_fen() == chess.STARTING_BOARD_FEN and board.turn == chess.WHITE:
        return NO_MOVES
    return None


def judgement_html(judgement: str | None) -> str:
    """'blunder' as a small coloured tag, for a line of rich text."""
    j = (judgement or "").lower()
    if j not in _JUDGEMENT:
        return ""
    color, back = _JUDGEMENT[j]
    return (f"<span style='font-size: 9pt; font-weight: 600; color: {color}; background: {back};'>"
            f"&nbsp;{j}&nbsp;</span>")


def _plain(text: str = "", style: str = "") -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    if style:
        label.setStyleSheet(style)
    return label


class TurnLine(QWidget):
    """'White to play' in big letters beside a disc of that colour, and under it the last move, in SAN with its
    number and the same yellow-green as the board's last-move squares."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(18)
        top = QHBoxLayout()
        top.setSpacing(14)
        self.disc = QLabel()
        self.disc.setFixedSize(30, 30)
        self.text = _plain(style="font-size: 32px; font-weight: 700;")
        top.addWidget(self.disc)
        top.addWidget(self.text, 1)
        lay.addLayout(top)

        self.last = QFrame()
        self.last.setObjectName("lastMove")
        self.last.setStyleSheet(f"QFrame#lastMove {{ background: {theme.SURFACE_2}; border-radius: 8px; }}")
        row = QHBoxLayout(self.last)
        row.setContentsMargins(14, 12, 14, 12)
        row.setSpacing(12)
        swatch = QLabel()
        swatch.setFixedSize(22, 22)
        light, dark = theme.LAST_MOVE
        swatch.setStyleSheet(f"background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {light}, stop:0.5 {light}, "
                             f"stop:0.501 {dark}, stop:1 {dark}); border-radius: 4px;")
        caption = _plain("Last move", f"color: {theme.TEXT_2}; font-size: 15px;")
        caption.setWordWrap(False)
        self.last_move = _plain(style="font-size: 24px; font-weight: 700;")
        row.addWidget(swatch)
        row.addWidget(caption)
        row.addWidget(self.last_move, 1)
        lay.addWidget(self.last)

    def set_turn(self, color: chess.Color, last: str | None) -> None:
        """`last`: the last move as last_move_text gives it; None hides the row."""
        self._disc(color)
        self.text.setText(f"{side_name(color)} to play")
        self.last_move.setText(last or "")
        self.last.setVisible(last is not None)

    def set_waiting(self, color: chess.Color) -> None:
        """A puzzle's first moments: the opponent's move that starts it isn't on the board yet."""
        self._disc(color)
        self.text.setText(f"{side_name(color)} moves first…")
        self.last.hide()

    def _disc(self, color: chess.Color) -> None:
        fill = "#f5f5f5" if color == chess.WHITE else "#111111"
        self.disc.setStyleSheet(f"background: {fill}; border: 2px solid {theme.TEXT_2}; border-radius: 15px;")


OUTCOMES = {  # the locked card's title and colours: text, panel
    "solved": (f"{SOLVED_MARK} Solved", theme.GOOD_TEXT, theme.GOOD_SOFT),
    "sound": ("Sound, not the best", theme.WARNING, theme.WARNING_SOFT),
    "mistake": ("Mistake", theme.CRITICAL_TEXT, theme.CRITICAL_SOFT),
    "missed": ("Missed", theme.CRITICAL_TEXT, theme.CRITICAL_SOFT),
    "skipped": ("Skipped", theme.CRITICAL_TEXT, theme.CRITICAL_SOFT),
}


def outcome_color(kind: str) -> str:
    return OUTCOMES.get(kind, OUTCOMES["missed"])[1]


class ResultBox(QWidget):
    """A locked card: the outcome with your move, what it costs and how it was counted; then the move it wanted
    (SolutionBox, on `board`); then the card's category."""

    def __init__(self, board: BoardWidget, parent: QWidget | None = None, steps_below: bool = False):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        self.verdict = QFrame()
        self.verdict.setObjectName("verdict")
        v = QVBoxLayout(self.verdict)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(4)
        self.title = _plain()
        v.addWidget(self.title)
        self.note = _plain(style=f"font-size: 14px; color: {theme.TEXT};")
        v.addWidget(self.note)
        self.grade = QLabel()
        self.grade.setTextFormat(Qt.TextFormat.RichText)
        self.grade.setWordWrap(True)
        self.grade.setStyleSheet(f"font-size: 13px; color: {theme.TEXT_2};")
        v.addWidget(self.grade)
        lay.addWidget(self.verdict)

        self.solution = SolutionBox(board, steps_below=steps_below)
        lay.addWidget(self.solution)

        self.category = QFrame()
        self.category.setObjectName("cardCategory")
        self.category.setStyleSheet(f"QFrame#cardCategory {{ background: {theme.SURFACE_2}; border-radius: 8px; }}")
        c = QVBoxLayout(self.category)
        c.setContentsMargins(14, 12, 14, 12)
        c.setSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.pill = _plain(style=f"font-size: 13px; font-weight: 600; color: {theme.ACCENT_TEXT}; "
                                 f"background: {theme.ACCENT_SOFT}; border: 1px solid {theme.ACCENT_LINE}; "
                                 "border-radius: 11px; padding: 2px 10px;")
        self.pill.setWordWrap(False)
        self.pill.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.detail = _plain(style=f"font-size: 13px; color: {theme.TEXT_2};")
        row.addWidget(self.pill, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(self.detail, 1)
        c.addLayout(row)
        self.line = QLabel()
        self.line.setTextFormat(Qt.TextFormat.RichText)
        self.line.setWordWrap(True)
        self.line.setStyleSheet("font-size: 14px;")
        c.addWidget(self.line)
        lay.addWidget(self.category)

    def show_result(self, kind: str, move: str, note: str = "") -> None:
        """'✓ Solved: 9.Nb5' on green, 'Sound, not the best: 9.Na4' on amber, 'Mistake: 9.Nxd5' or 'Missed: 4...Qe7'
        on red (kind: a key of OUTCOMES), and a note under it. The move box starts hidden: show it with
        self.solution.show_line."""
        title, color, back = OUTCOMES.get(kind, OUTCOMES["missed"])
        self.verdict.setStyleSheet(f"QFrame#verdict {{ background: {back}; border-radius: 8px; }}")
        self.title.setText(f"{title}: {move}" if move else title)
        self.title.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {color};")
        self.note.setText(note)
        self.note.setVisible(bool(note))
        self.solution.hide()

    def set_category(self, name: str, detail: str = "", line: str = "") -> None:
        """The category (or a puzzle's theme) as a pill, a muted detail beside it, and a line of rich text under it."""
        self.pill.setText(name)
        self.pill.setVisible(bool(name))
        self.detail.setText(detail)
        self.line.setText(line)
        self.line.setVisible(bool(line))
        self.category.setVisible(bool(name or detail or line))

    def set_detail(self, detail: str) -> None:
        self.detail.setText(detail)

    def set_grade(self, text: str) -> None:
        """How the answer was counted, as rich text; '' hides it."""
        self.grade.setText(text)
        self.grade.setVisible(bool(text))

    def texts(self) -> str:
        """Everything the box says, for tests."""
        return " ".join([*(w.text() for w in (self.title, self.note, self.grade)), self.solution.texts(),
                         *(w.text() for w in (self.pill, self.detail, self.line))])
