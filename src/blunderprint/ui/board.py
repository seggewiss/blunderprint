"""Chess board widget: python-chess SVG rendering, click-click or drag to move."""
from __future__ import annotations

from dataclasses import dataclass

import chess
import chess.svg
from PySide6.QtCore import QByteArray, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QCursor, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QMenu, QSizePolicy, QWidget

# python-chess 2 draws any object with tail/head/color; colours are looked up as "arrow <name>".
BEST_ARROW = "green"
PLAYED_ARROW = "red"
INFO_ARROW = "blue"
SOUND_ARROW = "yellow"  # a move that gives nothing away but isn't the best

COLORS = {
    "square light": "#f0d9b5",
    "square dark": "#b58863",
    "square light lastmove": "#cdd26a",
    "square dark lastmove": "#aaa23b",
    "arrow green": "#0aac23d0",
    "arrow red": "#dc3c3dc0",
    "arrow blue": "#338cedb0",
    "arrow yellow": "#e0a020c8",
}


@dataclass(frozen=True)
class Arrow:
    tail: int
    head: int
    color: str = INFO_ARROW


class BoardWidget(QWidget):
    moveMade = Signal(object)  # chess.Move

    def __init__(self, parent=None, interactive: bool = False, follow_eboard: bool = False):
        super().__init__(parent)
        self.board = chess.Board()
        self.orientation = chess.WHITE
        self.lastmove: chess.Move | None = None
        self.arrows: list = []
        self._interactive = interactive
        self.follow_eboard = follow_eboard  # moves made on a connected electronic board go here when it's on screen
        self.ask_promotion = False  # True: a menu asks which piece to promote to (else always a queen)
        self.marks: dict[int, str] = {}  # square: fill colour, e.g. a hint; drawn on the next set_position
        self.selected: int | None = None
        self._press: int | None = None
        self._renderer = QSvgRenderer(self)
        self.setMinimumSize(260, 260)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._refresh()
        if follow_eboard:
            from .eboard_link import controller
            controller().register(self)

    def sizeHint(self) -> QSize:
        return QSize(480, 480)

    @property
    def interactive(self) -> bool:
        return self._interactive

    @interactive.setter
    def interactive(self, value: bool) -> None:
        if value != self._interactive:
            self._interactive = value
            self._eboard_changed()

    def _eboard_changed(self) -> None:
        if self.follow_eboard:
            from .eboard_link import controller
            controller().board_changed(self)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._eboard_changed()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._eboard_changed()

    def play_move(self, move: chess.Move) -> bool:
        """A move made on the electronic board: played like a mouse move (a promotion asks which piece)."""
        if not self.interactive:
            return False
        return self._try(move.from_square, move.to_square)

    def set_position(self, board: chess.Board, lastmove: chess.Move | None = None, arrows=(),
                     orientation: chess.Color | None = None) -> None:
        self.board = board.copy(stack=False)
        self.lastmove = lastmove
        self.arrows = list(arrows)
        if orientation is not None:
            self.orientation = orientation
        self.selected = None
        self._refresh()
        self._eboard_changed()

    def flip(self) -> None:
        self.orientation = not self.orientation
        self._refresh()

    # ---------------------------------------------------------------- drawing
    def _refresh(self) -> None:
        fill = dict(self.marks)
        if self.selected is not None:
            fill[self.selected] = "#338ced90"
            for move in self.board.legal_moves:
                if move.from_square == self.selected:
                    fill[move.to_square] = "#338ced45"
        check = self.board.king(self.board.turn) if self.board.is_check() else None
        svg = chess.svg.board(
            self.board,
            orientation=self.orientation,
            lastmove=self.lastmove,
            check=check,
            arrows=self.arrows,
            fill=fill,
            coordinates="inside",
            colors=COLORS,
        )
        self._renderer.load(QByteArray(svg.encode("utf-8")))
        self.update()

    def _rect(self) -> QRectF:
        side = min(self.width(), self.height())
        return QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        self._renderer.render(p, self._rect())

    # ---------------------------------------------------------------- input
    def _square_at(self, pos) -> int | None:
        r = self._rect()
        if not r.contains(pos):
            return None
        size = r.width() / 8
        col = min(7, int((pos.x() - r.x()) / size))
        row = min(7, int((pos.y() - r.y()) / size))
        if self.orientation == chess.WHITE:
            return chess.square(col, 7 - row)
        return chess.square(7 - col, row)

    def _try(self, from_sq: int, to_sq: int) -> bool:
        move = chess.Move(from_sq, to_sq)
        piece = self.board.piece_at(from_sq)
        if piece and piece.piece_type == chess.PAWN and chess.square_rank(to_sq) in (0, 7):
            move.promotion = chess.QUEEN
            if move in self.board.legal_moves and self.ask_promotion:
                move.promotion = self._choose_promotion(piece.color)
                if move.promotion is None:
                    self.selected = None
                    self._refresh()
                    return True  # handled: the player closed the menu
        if move in self.board.legal_moves:
            self.selected = None
            self._refresh()
            self.moveMade.emit(move)
            return True
        return False

    def _choose_promotion(self, color: chess.Color) -> int | None:
        menu = QMenu(self)
        symbols = {chess.QUEEN: "♕♛", chess.ROOK: "♖♜", chess.BISHOP: "♗♝", chess.KNIGHT: "♘♞"}
        actions = {}
        for piece, name in ((chess.QUEEN, "Queen"), (chess.ROOK, "Rook"), (chess.BISHOP, "Bishop"),
                            (chess.KNIGHT, "Knight")):
            actions[menu.addAction(f"{symbols[piece][0 if color == chess.WHITE else 1]}  {name}")] = piece
        chosen = menu.exec(QCursor.pos())
        return actions.get(chosen)

    def mousePressEvent(self, event) -> None:
        if not self.interactive or event.button() != Qt.LeftButton:
            return
        sq = self._square_at(event.position())
        self._press = sq
        if sq is None:
            return
        if self.selected is not None and sq != self.selected and self._try(self.selected, sq):
            return
        piece = self.board.piece_at(sq)
        self.selected = sq if piece and piece.color == self.board.turn else None
        self._refresh()

    def mouseReleaseEvent(self, event) -> None:
        if not self.interactive or self.selected is None:
            return
        sq = self._square_at(event.position())
        if sq is not None and self._press == self.selected and sq != self.selected:
            self._try(self.selected, sq)
